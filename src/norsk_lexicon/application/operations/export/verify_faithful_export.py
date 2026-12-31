"""Verify Norwegian rendering and occurrence-addressed English without changing source."""

import json

from norsk_lexicon.application.operations.export.faithful import verify_norwegian
from norsk_lexicon.domain.source.io import iter_exploded
from norsk_lexicon.domain.source.published import load_admission
from norsk_lexicon.workspace.atomic import write_text_atomically


def collect_english_occurrences(payload):
    values = {}
    for index, lemma in enumerate(payload.get("lemmas", [])):
        senses = (lemma.get("headword") or {}).get("senses", [])
        english = "; ".join(sense["translation"] for sense in senses)
        if english:
            values[("headword", "lemmas", index)] = english

    def walk(meanings):
        for meaning in meanings:
            for element in meaning["elements"]:
                kind = element["type"]
                if kind == "Meaning":
                    walk([element])
                for field, occurrence_kind in (
                    ("content", "definition"),
                    ("quote", "example"),
                    ("clarification", "clarification"),
                ):
                    inline = element.get(field) if kind in {"Explanation", "Example"} else None
                    if inline and inline.get("translation"):
                        values[
                            (
                                occurrence_kind,
                                meaning["path"],
                                int(element["path"].rsplit("/", 1)[1]),
                            )
                        ] = inline["translation"]

    walk(payload["definitions"])
    return values


def verify_english_retention(previous, exported):
    expected = collect_english_occurrences(previous)
    actual = collect_english_occurrences(exported)
    if any(actual.get(key) != value for key, value in expected.items()):
        raise ValueError("existing English lost or changed at its source occurrence")


def run(args):
    seen = set()
    admitted = load_admission(args.articles_dir)
    for aid, raw in iter_exploded(args.articles_dir, strict=True):
        if not raw.get("lemmas"):
            continue
        exported = json.loads((args.lemma_dir / f"{aid}.json").read_bytes())
        verify_norwegian(raw, exported, published=admitted)
        previous = args.previous_export / f"{aid}.json"
        if previous.exists():
            verify_english_retention(json.loads(previous.read_bytes()), exported)
        seen.add(f"{aid}.json")
    if seen != {path.name for path in args.lemma_dir.glob("*.json")}:
        raise ValueError("exported article set differs from source")
    report = {
        "articles": len(seen),
        "source_rendering_verified": True,
    }
    write_text_atomically(
        args.output_dir / "verification.json", json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report))
