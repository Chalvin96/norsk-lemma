import copy

import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.application.operations.export.run import export_article
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.source.errors import SourceMarkupError
from norsk_lexicon.formats.json import check_schema
from tests.application.operations.export.fixtures import build_cells
from tests.schema7.assertions import get_explanations, get_meanings
from tests.source_fixtures import admit_all


def test_duplicate_text_uses_positions_and_export_ignores_embedded_english():
    raw = {
        "article_id": 42,
        "lemmas": [{"id": 7, "lemma": "ord"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 1,
                    "elements": [
                        {"type_": "explanation", "content": "ord", "items": []},
                        {"type_": "explanation", "content": "ord", "items": []},
                    ],
                }
            ]
        },
    }
    baseline = {
        "lemmas": [{"source_lemma_id": 7, "primary_translation": "word"}],
        "definitions": [
            {
                "source_id": 1,
                "path": "0",
                "position": 0,
                "explanations": [
                    {"position": 0, "text": "ord", "translation": "first"},
                    {"position": 1, "text": "ord", "translation": "second"},
                ],
                "examples": [],
                "definitions": [],
            }
        ],
    }
    store = EnglishStore(build_cells(raw, baseline))
    result = build_lemma(raw, store, 42, lookup=admit_all({42: raw}.get))
    assert [e["translation"] for e in get_explanations(get_meanings(result)[0])] == [
        "first",
        "second",
    ]
    assert result["lemmas"][0]["headword"]["senses"] == [
        {"meaning_id": None, "translation": "word"}
    ]
    poisoned = copy.deepcopy(raw)
    poisoned["body"]["definitions"][0]["elements"][0]["translation"] = "poison"
    assert build_lemma(poisoned, store, 42, lookup=admit_all({42: poisoned}.get)) == result
    poisoned["body"]["definitions"][0]["elements"][0]["content"] = "nytt"
    pending = build_lemma(poisoned, store, 42, lookup=admit_all({42: poisoned}.get))
    assert get_explanations(get_meanings(pending)[0])[0]["translation"] == "first"
    assert get_explanations(get_meanings(pending)[0])[0]["translation_status"] == "stale"
    assert "kind" not in get_explanations(get_meanings(result)[0])[0]
    assert "cross_reference" not in result and "see_also" not in result


def test_headwords_use_lemma_positions_even_when_source_ids_are_missing_or_equal():
    raw = {
        "article_id": 42,
        "lemmas": [
            {"lemma": "a"},
            {"lemma": "b"},
            {"id": 7, "lemma": "c"},
            {"id": 7, "lemma": "d"},
        ],
        "body": {},
    }
    baseline = {
        "lemmas": [
            {"source_lemma_id": row.get("id"), "primary_translation": text}
            for row, text in zip(raw["lemmas"], ["A", "B", "C", "D"], strict=True)
        ],
        "definitions": [],
    }
    cells = build_cells(raw, baseline)
    assert {(key.path, key.position) for key in cells} == {("lemmas", i) for i in range(4)}
    result = build_lemma(raw, EnglishStore(cells), 42, lookup=admit_all({42: raw}.get))
    assert [row["headword"]["senses"][0]["translation"] for row in result["lemmas"]] == [
        "A",
        "B",
        "C",
        "D",
    ]


def test_export_ignores_poisoned_previous_english(tmp_path, monkeypatch):
    import json

    import norsk_lexicon.application.operations.export.build as builder

    raw = {
        "article_id": 42,
        "lemmas": [{"id": 7, "lemma": "ord"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 1,
                    "elements": [{"type_": "explanation", "content": "ord", "items": []}],
                }
            ]
        },
    }
    baseline = {
        "lemmas": [{"source_lemma_id": 7, "primary_translation": "word"}],
        "definitions": [
            {
                "source_id": 1,
                "path": "0",
                "position": 0,
                "explanations": [{"position": 0, "text": "ord", "translation": "meaning"}],
                "examples": [],
                "definitions": [],
            }
        ],
    }
    store = EnglishStore(build_cells(raw, baseline))
    monkeypatch.setattr(builder, "load_article_store", lambda *args: store)
    assert (
        export_article(
            ((42, raw), store), lemma_dir=tmp_path, force=False, lookup=admit_all({42: raw}.get)
        )
        == 1
    )
    path = tmp_path / "42.json"
    expected = path.read_bytes()
    poisoned = json.loads(expected)
    poisoned["lemmas"][0]["headword"]["senses"][0]["translation"] = "poisoned headword"
    get_explanations(get_meanings(poisoned)[0])[0]["translation"] = "poisoned definition"
    path.write_text(json.dumps(poisoned))
    assert (
        export_article(
            ((42, raw), store), lemma_dir=tmp_path, force=False, lookup=admit_all({42: raw}.get)
        )
        == 1
    )
    assert path.read_bytes() == expected


def test_store_roundtrip_preserves_namespaces_and_is_immutable(tmp_path):
    from dataclasses import FrozenInstanceError

    import pytest

    from norsk_lexicon.domain.english.occurrences import Occurrence
    from norsk_lexicon.domain.english.store import English
    from norsk_lexicon.workspace.english_store import load_article_store, write_store

    cells = {
        Occurrence(namespace, 42, "revision", kind, "0", 0): English("word", provenance)
        for namespace, provenance in [
            ("ordbokene", "editorial"),
            ("editorial", "editorial"),
        ]
        for kind in ["headword", "definition", "example", "clarification", "etymology"]
    }
    write_store(tmp_path, cells)
    loaded = load_article_store(tmp_path, 42)
    assert dict(loaded.cells) == cells
    key = next(iter(cells))
    with pytest.raises(TypeError):
        loaded.cells[key] = cells[key]
    with pytest.raises(FrozenInstanceError):
        cells[key].text = "changed"
    with pytest.raises(ValueError, match="empty"):
        write_store(tmp_path, cells)


def test_missing_shard_given_partial_store_expect_error_naming_path(tmp_path):
    import pytest

    from norsk_lexicon.domain.english.occurrences import Occurrence
    from norsk_lexicon.domain.english.store import English
    from norsk_lexicon.workspace.english_store import (
        load_article_store,
        load_whole_store,
        write_store,
    )

    key = Occurrence("ordbokene", 42, "revision", "definition", "0", 0)
    write_store(tmp_path, {key: English("word", "editorial")})
    (tmp_path / "2a.jsonl").unlink()
    with pytest.raises(SourceMarkupError, match="2a.jsonl"):
        load_article_store(tmp_path, 42)
    with pytest.raises(SourceMarkupError, match="2a.jsonl"):
        load_whole_store(tmp_path)


def test_fresh_store_root_without_shards_loads_empty(tmp_path):
    from norsk_lexicon.workspace.english_store import load_whole_store

    root = tmp_path / "english"
    assert not load_whole_store(root).cells
    (root / "generated" / "audit").mkdir(parents=True)
    assert not load_whole_store(root).cells


def test_schema_rejects_headword_with_removed_gloss_field():
    from norsk_lexicon.resources import load_resource_json

    schema = load_resource_json("schemas/export.schema.json")
    raw = {"article_id": 42, "lemmas": [{"lemma": "ord"}], "body": {}}
    payload = build_lemma(raw, EnglishStore({}), 42, lookup=admit_all({42: raw}.get))
    check_schema(payload, schema)
    assert payload["lemmas"][0]["headword"] is None
    payload["lemmas"][0]["headword"] = {"gloss": ["word"]}
    from jsonschema import ValidationError

    with pytest.raises(ValidationError):
        check_schema(payload, schema)


def test_partial_numeric_qualifier_frame_stays_prose():
    from norsk_lexicon.domain.panel.qualifiers import candidate

    assert candidate("1. $:", [{"type_": "grammar", "id": "ent"}]) is None
