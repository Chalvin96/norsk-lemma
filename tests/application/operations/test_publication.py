import copy

import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.application.operations.export.publication import remove_excluded_references
from norsk_lexicon.domain.english.store import EnglishStore
from tests.schema7.assertions import get_explanations, get_meanings
from tests.source_fixtures import admitting


def test_unpublished_reference_becomes_text_and_pointer_becomes_content():
    ref = {
        "article_id": 2,
        "lemmas": [{"lemma": "borte"}],
        "anchor": {
            "text": "borte",
            "segments": [{"type": "Text", "text": "borte"}],
            "references": [],
        },
        "start": 3,
        "end": 8,
        "english_span": [4, 9],
    }
    payload = {
        "type": "Explanation",
        "role": "pointer",
        "pointer": {"relation": "see", "target_joins": []},
        "content": {
            "text": "se borte",
            "segments": [
                {"type": "Text", "text": "se "},
                {"type": "Reference", "reference_index": 0},
            ],
            "references": [ref],
            "translation": "see borte",
            "translation_status": "generated",
        },
    }
    before = copy.deepcopy(payload)
    remove_excluded_references(payload, frozenset({1}))
    assert payload["content"]["text"] == before["content"]["text"]
    assert payload["content"]["translation"] == before["content"]["translation"]
    assert payload["content"]["references"] == []
    assert payload["content"]["segments"][-1] == {"type": "Text", "text": "borte"}
    assert payload["role"] == "content" and "pointer" not in payload


def test_compound_unpublished_member_keeps_its_anchor_in_place():
    anchor = {"text": "borte", "segments": [{"type": "Text", "text": "borte"}], "references": []}
    payload = {
        "type": "CompoundList",
        "references": [
            {"article_id": 2, "lemmas": [{"lemma": "borte"}], "anchor": anchor},
            {"article_id": 1, "lemmas": [{"lemma": "her"}], "anchor": {"text": "her"}},
        ],
    }
    remove_excluded_references(payload, frozenset({1}))
    assert payload["references"][0] == anchor
    assert payload["references"][1]["article_id"] == 1


def test_every_export_removes_references_to_articles_outside_the_admitted_set():
    raw = _linking_article()
    kept = build_lemma(raw, EnglishStore({}), 19849, lookup=admitting({19849: raw}, 19849, 31481))
    dropped = build_lemma(raw, EnglishStore({}), 19849, lookup=admitting({19849: raw}, 19849))
    assert len(_explanation(kept)["references"]) == 1
    assert _explanation(dropped)["references"] == []
    assert _explanation(dropped)["text"] == _explanation(kept)["text"]


def test_export_requires_a_typed_lookup_with_admitted_ids():
    raw = _linking_article()
    with pytest.raises(AttributeError, match="admitted_ids"):
        build_lemma(raw, EnglishStore({}), 19849, lookup={19849: raw}.get)


def _linking_article():
    return {
        "article_id": 19849,
        "lemmas": [{"id": 1, "lemma": "gjennomse"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 1,
                    "elements": [
                        {
                            "type_": "explanation",
                            "content": "se gjennom for å $",
                            "items": [
                                {
                                    "type_": "article_ref",
                                    "article_id": 31481,
                                    "lemmas": [{"lemma": "kontrollere"}],
                                }
                            ],
                        }
                    ],
                }
            ]
        },
    }


def _explanation(payload):
    return get_explanations(get_meanings(payload)[0])[0]
