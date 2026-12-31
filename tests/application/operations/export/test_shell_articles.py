import copy

import jsonschema
import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.occurrences import collect_article_occurrences
from norsk_lexicon.domain.english.store import English, EnglishStore
from norsk_lexicon.domain.english.view import build_fingerprint
from norsk_lexicon.domain.panel.whole_word import build_whole_word_slot
from norsk_lexicon.formats.json import canonical
from tests.source_fixtures import admit_all


def build_shell_source():
    return {
        "article_id": 10,
        "lemmas": [
            {
                "id": 1,
                "lemma": "motsette",
                "paradigm_info": [
                    {"tags": ["VERB"], "inflection": [{"word_form": "motsatte", "tags": ["Past"]}]}
                ],
            }
        ],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [
                        {"type_": "sub_article", "article_id": 20, "lemmas": ["motsette seg"]},
                        {
                            "type_": "definition",
                            "elements": [
                                {
                                    "type_": "sub_article",
                                    "article_id": 30,
                                    "lemmas": [{"lemma": "sette imot"}],
                                }
                            ],
                        },
                    ],
                }
            ]
        },
    }


@pytest.mark.parametrize("provenance", ["editorial"])
def test_shell_export_given_stored_headword_expect_pointers_forms_and_translation(provenance):
    raw = build_shell_source()
    key = collect_article_occurrences(raw).items[0].key
    store = EnglishStore({key: English("oppose", provenance)})
    payload = build_lemma(raw, store, 10, lookup=admit_all(lambda aid: None))
    assert payload["points_to"] == [
        {"article_id": 20, "lemma": "motsette seg"},
        {"article_id": 30, "lemma": "sette imot"},
    ]
    lemma = payload["lemmas"][0]
    assert "headword" not in lemma
    assert "translation_status" not in lemma
    assert [row["word_form"] for row in lemma["paradigms"][0]["rows"]] == ["motsatte"]
    assert lemma["lemma"] == "motsette"
    from norsk_lexicon.resources import load_resource_json

    schema = load_resource_json("schemas/export.schema.json")
    jsonschema.validate(payload, schema)
    invalid = copy.deepcopy(payload)
    invalid["points_to"][0]["article_id"] = "20"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(invalid, schema)
    invalid = copy.deepcopy(payload)
    del invalid["lemmas"][0]["paradigms"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(invalid, schema)


def test_shell_export_given_panel_filled_whole_word_expect_fresh_generated_headword():
    raw = build_shell_source()
    key = collect_article_occurrences(raw).items[0].key
    fingerprint = build_fingerprint(build_whole_word_slot(raw, key))
    headword = canonical(
        {"senses": [{"meaning_id": None, "equivalent": "oppose", "description": None}]}
    )
    store = EnglishStore({key: English("oppose", "generated", fingerprint, headword=headword)})
    payload = build_lemma(raw, store, 10, lookup=admit_all(lambda aid: None))
    assert payload["points_to"]
    lemma = payload["lemmas"][0]
    assert "headword" not in lemma
    assert "translation_status" not in lemma


def test_shell_export_given_no_english_expect_pointers_and_pending_headword():
    raw = build_shell_source()
    payload = build_lemma(raw, EnglishStore({}), 10, lookup=admit_all(lambda aid: None))
    assert payload["points_to"]
    assert "headword" not in payload["lemmas"][0]
    assert "translation_status" not in payload["lemmas"][0]
    from norsk_lexicon.resources import load_resource_json

    jsonschema.validate(payload, load_resource_json("schemas/export.schema.json"))


@pytest.mark.parametrize(
    "evidence",
    [
        {"type_": "explanation", "content": "sette seg imot", "items": []},
        {"type_": "example", "quote": {"content": "han motsatte seg det", "items": []}},
    ],
)
def test_export_given_own_meaning_and_sub_articles_expect_normal_headword(evidence):
    raw = build_shell_source()
    raw["body"]["definitions"][0]["elements"].append(evidence)
    payload = build_lemma(raw, EnglishStore({}), 10, lookup=admit_all(lambda aid: None))
    assert "points_to" not in payload
    assert payload["lemmas"][0]["headword"] is None
    assert payload["lemmas"][0]["translation_status"] == "pending"
    from norsk_lexicon.resources import load_resource_json

    jsonschema.validate(payload, load_resource_json("schemas/export.schema.json"))


def test_export_given_no_meanings_or_children_expect_normal_pending_headword():
    raw = build_shell_source()
    raw["body"]["definitions"] = []
    payload = build_lemma(raw, EnglishStore({}), 10, lookup=admit_all(lambda aid: None))
    assert "points_to" not in payload
    assert payload["lemmas"][0]["headword"] is None


def test_export_given_inline_child_expect_pointer_without_descendant_pointers():
    raw = build_shell_source()
    retained = raw["body"]["definitions"][0]["elements"][0]
    retained.clear()
    retained.update(
        {
            "type_": "sub_article",
            "article": {
                "article_id": 20,
                "lemmas": [{"lemma": "motsette seg"}],
                "body": build_shell_source()["body"],
            },
        }
    )
    payload = build_lemma(raw, EnglishStore({}), 10, lookup=admit_all(lambda aid: None))
    assert payload["points_to"] == [
        {"article_id": 20, "lemma": "motsette seg"},
        {"article_id": 30, "lemma": "sette imot"},
    ]


def test_export_given_interleaved_children_expect_source_order_and_deduplication():
    raw = build_shell_source()
    elements = raw["body"]["definitions"][0]["elements"]
    elements.append({"type_": "sub_article", "article_id": 40, "lemmas": ["last"]})
    elements.append(elements[0].copy())
    payload = build_lemma(raw, EnglishStore({}), 10, lookup=admit_all(lambda aid: None))
    assert payload["points_to"] == [
        {"article_id": 20, "lemma": "motsette seg"},
        {"article_id": 30, "lemma": "sette imot"},
        {"article_id": 40, "lemma": "last"},
    ]
