from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from jsonschema.exceptions import ValidationError

from norsk_lexicon.application.operations.export.build import build_headword
from norsk_lexicon.application.operations.export.schema7_policy import expression_forms
from norsk_lexicon.domain.english.occurrences import collect_editorial_occurrences
from norsk_lexicon.domain.english.status import translation_status
from norsk_lexicon.domain.english.store import EnglishStore, import_editorial
from norsk_lexicon.domain.english.view import build_article_view
from norsk_lexicon.domain.source.pronunciation_overlay import get_editorial_pronunciation
from norsk_lexicon.domain.source.segments import project_inline
from norsk_lexicon.formats.json import check_schema
from norsk_lexicon.resources import load_resource_json
from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE, load_article_store
from norsk_lexicon.workspace.exports import write_lemma

K_EDITORIAL_SOURCE = "editorial"


def load_editorial_words(source_dir: Path, *, store=None) -> list[dict[str, Any]]:
    """Validate every data/editorial/words file and return export payloads keyed by editorial_id."""
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Editorial words directory missing: {source_dir}")
    schema = load_resource_json("schemas/editorial-word.schema.json")
    entries: dict[int, tuple[Path, dict[str, Any]]] = {}
    for path in sorted(source_dir.glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        try:
            check_schema(entry, schema)
        except ValidationError as exc:
            raise ValueError(f"{path}: {exc.message}") from exc
        editorial_id = entry["editorial_id"]
        if type(editorial_id) is not int:
            raise ValueError(f"{path}: editorial_id must be a JSON integer")
        if editorial_id in entries:
            raise ValueError(
                f"{path}: duplicate editorial_id {editorial_id} (also {entries[editorial_id][0]})"
            )
        if entry["lemma"] not in [form["word_form"] for form in entry["word_forms"]]:
            raise ValueError(f"{path}: word_forms must include the lemma itself")
        _validate_place_translations(path, entry)
        entries[editorial_id] = (path, entry)
    for path, entry in entries.values():
        _validate_editorial_cross_reference(path, entry, entries)
    return [_build_payload(entry, store) for _, entry in entries.values()]


def write_editorial_words(
    payloads: list[dict[str, Any]], editorial_dir: Path, *, force: bool = False
) -> int:
    """Write data/export/editorial/<editorial_id>.json."""
    written = 0
    for payload in payloads:
        payload = copy.deepcopy(payload)
        path = editorial_dir / f"{payload['id']['value']}.json"
        old = json.loads(path.read_text()) if path.exists() else {}
        if force or old != payload:
            write_lemma(editorial_dir, payload["id"]["value"], payload)
            written += 1
    return written


def _build_payload(entry, store):
    store = load_article_store(K_DEFAULT_STORE, entry["editorial_id"]) if store is None else store
    article_cells = store.get_article_cells(K_EDITORIAL_SOURCE, entry["editorial_id"])
    if all("sense" in row for row in entry["definitions"]):
        article_cells = {**article_cells, **import_editorial(entry)}
    store = EnglishStore(article_cells)
    occurrences = collect_editorial_occurrences(entry)
    view = build_article_view(entry, store, None, occurrences=occurrences)
    english = view.get_value(occurrences.get_occurrence("headword", "lemmas", 0).key)
    lemma = {
        "lemma": entry["lemma"],
        "hgno": entry.get("hgno", 1),
        "pos": entry["pos"],
        "is_sub_article": entry.get("is_sub_article", False),
        "headword": build_headword(english),
        "translation_status": translation_status(english),
        "source_lemma_id": None,
        "pronunciation": _lemma_pronunciation(entry),
        "paradigms": [
            {
                "path": "word_forms",
                "paradigm_id": None,
                "tags": [],
                "rows": [
                    {
                        "path": f"word_forms/{index}",
                        "word_form": form["word_form"],
                        "tags": form["tags_json"],
                    }
                    for index, form in enumerate(entry["word_forms"])
                ],
            }
        ],
    }
    if lemma["is_sub_article"]:
        lemma.update(expression_forms(entry["lemma"], entry["editorial_id"]))
    payload = {
        "schema_version": 7,
        "id": {"source": K_EDITORIAL_SOURCE, "value": entry["editorial_id"]},
        "presentation": {"inflection_tables": []},
        "etymology": [],
        "lemmas": [lemma],
        "definitions": [
            _editorial_meaning(row, index, view) for index, row in enumerate(entry["definitions"])
        ],
    }

    if entry.get("cross_reference"):
        payload["cross_reference"] = entry["cross_reference"]
    return payload


def _lemma_pronunciation(entry):
    return [
        {**pron, "tone_status": "estimated"}
        if pron.get("source") == "nb_g2p" and pron.get("tone") in (1, 2)
        else pron
        for pron in get_editorial_pronunciation(entry)
    ]


def _editorial_meaning(row, index, view):
    def translated(kind, position, text):
        occurrence = view.occurrences.get_occurrence(kind, str(index), position)
        return project_inline(
            {"content": text}, segments=occurrence.segments, english=view.get_value(occurrence.key)
        )

    elements = [
        {
            "type": "Explanation",
            "path": f"{index}/0",
            "role": "content",
            "content": translated("definition", 0, row["text"]),
        }
    ]
    for position, example in enumerate(row.get("examples", []), 1):
        elements.append(
            {
                "type": "Example",
                "path": f"{index}/{position}",
                "quote": translated("example", position, example["no"]),
            }
        )
    return {
        "type": "Meaning",
        "source_id": row.get("source_id"),
        "path": str(index),
        "elements": elements,
    }


def _validate_editorial_cross_reference(
    path: Path, entry: dict[str, Any], entries: dict[int, tuple[Path, dict[str, Any]]]
) -> None:
    reference = entry.get("cross_reference") or {}
    if "editorial_id" not in reference:
        return
    target = entries.get(reference["editorial_id"])
    if target is None:
        raise ValueError(
            f"{path}: cross_reference names no Editorial word {reference['editorial_id']}"
        )
    if target[1]["lemma"] != reference["lemma"]:
        raise ValueError(
            f"{path}: cross_reference lemma {reference['lemma']!r} does not match "
            f"Editorial word {reference['editorial_id']} ({target[1]['lemma']!r})"
        )


def _validate_place_translations(path: Path, entry: dict[str, Any]) -> None:
    if not any("prop" in form["tags_json"] for form in entry["word_forms"]):
        return
    prefix = f"{entry['primary_translation']}, "
    for definition in entry["definitions"]:
        translation = definition["translation"]
        if not translation.startswith(prefix) or not translation[len(prefix) :].strip():
            raise ValueError(
                f"{path}: place-name translation {translation!r} must start with the "
                f"English name, then the description: '{prefix}<description>'"
            )
