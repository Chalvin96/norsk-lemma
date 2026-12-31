import copy
import json

import pytest
from jsonschema import Draft202012Validator, ValidationError

from norsk_lexicon.resources import load_resource_json


def validator(kind):
    schema = load_resource_json("schemas/export.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator({**schema, "$ref": f"#/$defs/{kind}"})


def test_explanation_requires_role_and_conditional_pointer():
    row = {
        "type": "Explanation",
        "path": "0/0",
        "content": {"text": "", "segments": [], "references": []},
    }
    check = validator("Explanation")
    with pytest.raises(ValidationError):
        check.validate(row)
    row["role"] = "unknown"
    with pytest.raises(ValidationError):
        check.validate(row)
    row["role"] = "content"
    check.validate(row)
    row["pointer"] = {"relation": "see", "target_joins": []}
    with pytest.raises(ValidationError):
        check.validate(row)
    row["role"] = "pointer"
    with pytest.raises(ValidationError):
        check.validate(row)
    row["content"]["references"] = [
        {
            "article_id": 1,
            "lemmas": [{"lemma": "a"}],
            "anchor": {"text": "a", "segments": [{"type": "Text", "text": "a"}], "references": []},
        }
    ]
    check.validate(row)


def test_expression_and_snapshot_lemmas_require_complete_forms():
    row = {
        "lemma": "a",
        "source_lemma_id": None,
        "hgno": None,
        "pos": "EXPR",
        "is_sub_article": False,
        "paradigms": [],
        "pronunciation": [],
    }
    check = validator("Lemma")
    with pytest.raises(ValidationError):
        check.validate(row)
    row.update(primary_display_form="a", alternative_forms=[])
    check.validate(row)
    row["frequency_ambiguous"] = True
    with pytest.raises(ValidationError):
        check.validate(row)


def test_policy_contains_reviewed_inventories_and_raw_signatures():
    policy = load_resource_json("policy/schema7_presentation.json")
    assert len(policy["labels"]) == 125
    assert sum(len(label["signatures"]) for label in policy["labels"]) == 142
    assert len(policy["compound_intros"]) == 29
    assert len({row["source"]["content"] for row in policy["compound_intros"]}) == 28
    assert len(policy["content_colon_exceptions"]) == 14
    assert len(policy["expression_exceptions"]) == 2
    assert all(row["fixture"]["source_line"] == 1 for row in policy["compound_intros"])
    assert policy["pointer_frames"]["jamfør"] == "compare"
    altered = copy.deepcopy(policy)
    altered["compound_intros"][0]["english"] = "changed outside translation policy"
    assert altered != policy


def test_headword_contract_uses_composed_translation_and_nullable_identity():
    check = validator("HeadwordEnglish")
    check.validate({"senses": [{"meaning_id": None, "translation": "person from Frosta"}]})
    for obsolete in ("gloss", "equivalent", "description"):
        with pytest.raises(ValidationError):
            check.validate({"senses": [{"meaning_id": "0", "translation": "water"}], obsolete: []})


@pytest.mark.parametrize(
    ("kind", "payload"),
    [
        (
            "Lemma",
            {
                "lemma": "ord",
                "source_lemma_id": 1,
                "hgno": 0,
                "pos": "NOUN",
                "is_sub_article": False,
                "paradigms": [],
                "pronunciation": [],
            },
        ),
        (
            "TranslatedInline",
            {"text": "ord", "segments": [], "references": [], "translation": "word"},
        ),
    ],
)
def test_schema7_rejects_retired_legacy_english(tmp_path, kind, payload):
    path = tmp_path / "export.json"
    payload["translation_status"] = "editorial"
    path.write_text(json.dumps(payload))
    check = validator(kind)
    check.validate(json.loads(path.read_text()))
    payload["translation_status"] = "legacy-unreviewed"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValidationError, match="legacy-unreviewed"):
        check.validate(json.loads(path.read_text()))
