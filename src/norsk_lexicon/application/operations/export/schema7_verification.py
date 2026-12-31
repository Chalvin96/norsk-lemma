"""Release-only provenance and source-row bindings, outside the public Article."""

import json
from collections import Counter, deque
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from itertools import islice

import jsonschema_rs
from jsonschema import Draft202012Validator

from norsk_lexicon.application.operations.schema7_raw_oracle import verify_article
from norsk_lexicon.domain.source.io import iter_exploded
from norsk_lexicon.domain.source.published import published_list_path
from norsk_lexicon.resources import load_resource_json, read_resource_bytes

K_PROVENANCE_FIELDS = frozenset(
    {
        "status",
        "is_context",
        "usage",
        "added_norm",
        "stress_vowel",
        "markdown_lemma",
        "markdown_word_form",
        "xrefs",
        "inline",
    }
)


class _FastSchema7Validator:
    def __init__(self, schema: dict):
        self._fast = jsonschema_rs.validator_for(schema)
        self._schema = schema
        self._slow: Draft202012Validator | None = None

    def validate(self, payload):
        if self._fast.is_valid(payload):
            return
        if self._slow is None:
            self._slow = Draft202012Validator(self._schema)
        self._slow.validate(payload)


@cache
def load_verification_inputs():
    schema = load_resource_json("schemas/export.schema.json")
    return (
        _FastSchema7Validator(schema),
        load_resource_json("policy/ordbokene_concepts_bm_enriched.json"),
    )


_published_for_worker: frozenset[int] = frozenset()


def _init_verification_worker(published):
    global _published_for_worker
    _published_for_worker = published
    load_verification_inputs()


def _verify_chunk(chunk):
    return [verify_source_entry(entry) for entry in chunk]


def verify_source_entry(entry):
    raw, path, published = entry
    if published is None:
        published = _published_for_worker
    validator, concepts = load_verification_inputs()
    payload = json.loads(path.read_bytes())
    validator.validate(payload)
    verify_article(raw, payload, concepts, published=published)
    record = {
        "id": payload["id"],
        "source_annotations": collect_annotations(raw),
        "slot_bindings": collect_slot_bindings(payload),
    }
    return record, count_article(payload)


def write_release_evidence(output, files, articles_dir, *, workers=1, sources=None, published=None):
    """Validate Articles and write deterministic, separately hashed release evidence."""
    directory = output / "verification"
    directory.mkdir(exist_ok=True)
    provenance_path = directory / "source-provenance.jsonl"
    counts = Counter(files=len(files))
    sources = {
        aid: raw
        for aid, raw in (iter_exploded(articles_dir, strict=True) if sources is None else sources)
        if f"lemma/{aid}.json" in files
    }
    expected = {name for name in files if name.startswith("lemma/")}
    if expected != {f"lemma/{aid}.json" for aid in sources}:
        raise ValueError("release source/export population mismatch")
    if published is None:
        from norsk_lexicon.domain.source.published import load_admission

        published = load_admission(articles_dir)
    entry_published = published if workers == 1 else None
    entries = ((raw, files[f"lemma/{aid}.json"], entry_published) for aid, raw in sources.items())
    with provenance_path.open("w", encoding="utf-8") as provenance:
        if workers > 1:
            with ProcessPoolExecutor(
                workers, initializer=_init_verification_worker, initargs=(published,)
            ) as pool:
                in_flight: deque = deque()

                def submit_next() -> bool:
                    chunk = list(islice(entries, 64))
                    if not chunk:
                        return False
                    in_flight.append(pool.submit(_verify_chunk, chunk))
                    return True

                for _ in range(workers * 4):
                    if not submit_next():
                        break
                while in_flight:
                    future = in_flight.popleft()
                    submit_next()
                    for record, population in future.result():
                        counts.update(population)
                        provenance.write(
                            json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
                        )
        else:
            for record, population in map(verify_source_entry, entries):
                counts.update(population)
                provenance.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    validator, _ = load_verification_inputs()
    for name, path in sorted(files.items()):
        if name.startswith("editorial/"):
            payload = json.loads(path.read_bytes())
            validator.validate(payload)
            counts.update(count_article(payload))
    counts_path = directory / "counts.json"
    counts_path.write_text(json.dumps(dict(counts), sort_keys=True, indent=2) + "\n")
    packaged_support = {
        "schema7.schema.json": ("schemas/export.schema.json", directory / "schema7.schema.json"),
        "policy/schema7_presentation.json": (
            "policy/schema7_presentation.json",
            directory / "schema7_presentation.json",
        ),
        "policy/schema7_render_profile.json": (
            "policy/schema7_render_profile.json",
            directory / "schema7_render_profile.json",
        ),
        "verification/contract-examples.json": (
            "verification/contract-examples.json",
            directory / "contract-examples.json",
        ),
    }
    staged_support = {}
    for archive_name, (resource_name, destination) in packaged_support.items():
        destination.write_bytes(read_resource_bytes(resource_name))
        staged_support[archive_name] = destination
    return {
        "source/.published-list": published_list_path(articles_dir),
        "verification/source-provenance.jsonl": provenance_path,
        "verification/counts.json": counts_path,
        **staged_support,
    }


def count_article(payload):
    counts = Counter()

    def walk(value, snapshot=False):
        if isinstance(value, dict):
            prefix = "snapshot:" if snapshot else ""
            if value.get("type") == "Explanation":
                counts[prefix + value["role"]] += 1
            if value.get("headword"):
                senses = value["headword"]["senses"]
                counts[prefix + "headword_senses"] += len(senses)
                counts[prefix + "whole_word_headwords"] += int(
                    any(s["meaning_id"] is None for s in senses)
                )
            for key, child in value.items():
                walk(child, snapshot or key == "display_article")
        elif isinstance(value, list):
            for child in value:
                walk(child, snapshot)

    walk(payload)
    return counts


def collect_annotations(raw):
    annotations = {}

    def walk(value, path):
        if isinstance(value, dict):
            fields = {
                key: child
                for key, child in value.items()
                if key in K_PROVENANCE_FIELDS or key.startswith("markdown_")
            }
            if fields:
                annotations[path] = fields
            for key, child in value.items():
                walk(child, f"{path}/{key}" if path else key)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{path}/{index}")

    walk(raw, "")
    return annotations


def collect_slot_bindings(payload):
    bindings = {}

    def article(value, prefix):
        for group in value["presentation"]["inflection_tables"]:
            index = group["lemma_index"]
            rows = [
                row for paradigm in value["lemmas"][index]["paradigms"] for row in paradigm["rows"]
            ]
            for t, table in enumerate(group["tables"]):
                for r, row in enumerate(table["rows"]):
                    for c, cell in enumerate(row["cells"]):
                        for a, alternative in enumerate(cell["alternatives"]):
                            source = _source_text(alternative["segments"])
                            if not source:
                                continue
                            matches = [
                                candidate["path"]
                                for candidate in rows
                                if candidate.get("display", {}).get("text", candidate["word_form"])
                                == source
                            ]
                            if not matches:
                                raise ValueError(
                                    f"unbound table source token {value['id']}: {source!r}"
                                )
                            coordinate = f"{prefix}lemmas/{index}/tables/{t}/rows/{r}/cells/{c}/alternatives/{a}"
                            bindings[coordinate] = matches
        walk(value["definitions"], prefix + "definitions/")

    def walk(value, prefix):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "display_article":
                    article(child, prefix + "display_article/")
                else:
                    walk(child, prefix + key + "/")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, prefix + str(index) + "/")

    article(payload, "")
    return bindings


def _source_text(segments):
    return "".join(
        ""
        if segment.get("origin") == "render_rule"
        else _source_text(segment["segments"])
        if "segments" in segment
        else segment.get("text", "")
        for segment in segments
    )
