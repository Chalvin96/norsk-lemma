import json
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.store import EnglishStore
from tests.schema7.test_contract import validator
from tests.source_fixtures import admit_all

ROOT = Path(__file__).parents[2] / "tests/testdata/schema7/raw"


@pytest.mark.parametrize("path", sorted(ROOT.glob("*.json")))
def test_public_export_given_captured_article_expect_complete_v7_contract(path):
    if path.name == "manifest.json":
        return
    raw = json.loads(path.read_bytes())
    payload = build_lemma(
        raw, EnglishStore({}), raw["article_id"], lookup=admit_all(lambda aid: None)
    )
    validator("Article").validate(payload)
    assert payload["id"] == {"source": "ordbokene", "value": raw["article_id"]}
    assert "source_article_id" not in payload
    assert all("word_forms" not in lemma for lemma in payload["lemmas"])


def test_editorial_export_given_authored_word_expect_v7_article(tmp_path):
    from norsk_lexicon.application.operations.export.editorial import load_editorial_words
    from norsk_lexicon.domain.english.store import import_editorial

    entry = {
        "editorial_id": 1,
        "lemma": "test",
        "pos": "NOUN",
        "primary_translation": "test",
        "word_forms": [{"word_form": "test", "tags_json": ["Sing"]}],
        "definitions": [
            {
                "text": "prøve",
                "translation": "trial",
                "examples": [{"no": "en prøve", "en": "a trial"}],
            }
        ],
    }
    (tmp_path / "test.json").write_text(json.dumps(entry))
    payload = load_editorial_words(tmp_path, store=EnglishStore(import_editorial(entry)))[0]
    validator("Article").validate(payload)
    assert payload["id"] == {"source": "editorial", "value": 1}
    explanation = payload["definitions"][0]["elements"][0]
    assert explanation["role"] == "content"
    assert explanation["content"]["translation"] == "trial"


def test_fidelity_given_corrupted_meaning_path_expect_failure():
    from norsk_lexicon.application.operations.schema7_raw_oracle import OracleError, verify_article

    raw = json.loads((ROOT / "98.json").read_bytes())
    payload = build_lemma(raw, EnglishStore({}), 98, lookup=admit_all(lambda aid: None))
    from norsk_lexicon.resources import load_resource_json

    concepts = load_resource_json("policy/ordbokene_concepts_bm_enriched.json")
    verify_article(raw, payload, concepts)
    payload["definitions"][0]["path"] = "wrong"
    with pytest.raises(OracleError, match="path"):
        verify_article(raw, payload, concepts)


@pytest.mark.parametrize("mutation", ["definition_order", "lemma_id", "sub_definition_presence"])
def test_fidelity_detects_nonrendering_source_metadata_loss(mutation):
    from norsk_lexicon.application.operations.schema7_raw_oracle import OracleError, verify_article

    raw = {
        "article_id": 42,
        "lemmas": [{"lemma": "ord"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 1,
                    "elements": [
                        {
                            "type_": "explanation",
                            "content": "$",
                            "items": [
                                {
                                    "type_": "article_ref",
                                    "article_id": 43,
                                    "definition_order": 0,
                                    "lemmas": [{"lemma": "ord", "id": 5}],
                                }
                            ],
                        }
                    ],
                }
            ]
        },
    }
    payload = build_lemma(raw, EnglishStore({}), 42, lookup=admit_all(lambda aid: None))
    verify_article(raw, payload, {})
    reference = payload["definitions"][0]["elements"][0]["content"]["references"][0]
    if mutation == "definition_order":
        del reference["definition_order"]
    elif mutation == "lemma_id":
        del reference["lemmas"][0]["id"]
    else:
        payload["definitions"][0]["sub_definition"] = None
    with pytest.raises(OracleError):
        verify_article(raw, payload, {})
