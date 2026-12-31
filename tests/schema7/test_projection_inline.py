import json
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.export.schema7_policy import (
    PresentationReviewRequired,
    expression_forms,
)
from norsk_lexicon.application.operations.schema7_raw_oracle import (
    compare_tokens,
    inline_tokens,
    raw_tokens,
)
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.domain.source.segments import (
    plain_inline,
    project_display,
    project_etymology,
    project_inline,
    project_reference,
)

ROOT = Path(__file__).parents[2]


def test_nested_reference_typography_metadata_and_english_join_by_ordinal():
    a = {
        "type_": "article_ref",
        "article_id": 7,
        "definition_order": 0,
        "lemmas": [
            {
                "lemma": "CO2",
                "annotated_lemma": {
                    "content": "CO$",
                    "items": [{"type_": "subscript", "text": "2"}],
                },
            }
        ],
    }
    b = {
        "type_": "article_ref",
        "article_id": 7,
        "definition_id": None,
        "word_form": None,
        "lemmas": [{"lemma": "x"}],
    }
    raw = {"content": "$ + $", "items": [{"type_": "usage", "content": "$", "items": [a]}, b]}
    english = English(
        "x and carbon dioxide",
        "generated",
        spans=((6, 20), (0, 1)),
        segments=(
            json.dumps({"type": "Reference", "text": "x", "reference_indices": [1]}),
            json.dumps({"type": "Text", "text": " and "}),
            json.dumps({"type": "Reference", "text": "carbon dioxide", "reference_indices": [0]}),
        ),
    )
    result = project_inline(raw, english=english)
    assert result["text"] == "CO2 + x"
    first, second = result["references"]
    assert (first["start"], first["end"]) == (0, 3)
    assert first["english_span"] == [6, 20]
    assert second["english_span"] == [0, 1]
    assert first["definition_order"] == 0
    assert "definition_id" not in first and "word_form" not in first
    assert second["definition_id"] is None
    assert first["lemmas"][0]["display"]["segments"][1]["type"] == "Subscript"
    assert "hgno" not in first["lemmas"][0] and "id" not in first["lemmas"][0]
    assert result["english_segments"] == [json.loads(s) for s in english.segments]
    compare_tokens(raw_tokens(raw, {}), inline_tokens(result), "example")
    assert "occurrence_id" not in json.dumps(result)


def test_reference_anchor_uses_word_form_then_first_supplied_lemma():
    ref = {"article_id": 1, "lemmas": [{"lemma": "a"}, {"lemma": "b"}]}
    assert project_reference(ref)["anchor"] == plain_inline("a")
    ref["word_form"] = " c "
    assert project_reference(ref)["anchor"]["text"] == " c "
    ref["word_form"] = ""
    assert project_reference(ref)["word_form"] == ""
    assert project_reference(ref)["anchor"]["text"] == "a"


def test_equal_lexical_characters_still_preserve_source_subscript():
    raw = json.loads((ROOT / "tests/testdata/schema7/raw/107165.json").read_bytes())
    display = project_display(raw["lemmas"][0], "lemma")
    assert display["text"] == "CO2"
    assert display["segments"][1] == {
        "type": "Subscript",
        "segments": [{"type": "Text", "text": "2"}],
    }
    row = raw["lemmas"][0]["paradigm_info"][0]["inflection"][1]
    assert project_display(row, "word_form")["text"] == "CO2-en"
    assert project_display({"lemma": "plain", "markdown_lemma": "plain"}, "lemma") is None


def test_etymology_is_norwegian_only_with_complete_source_path():
    result = project_etymology(
        {
            "body": {
                "etymology": [
                    {
                        "type_": "etymology_language",
                        "content": "fra $",
                        "items": [{"type_": "language", "id": "eng."}],
                    }
                ]
            }
        }
    )
    assert result[0]["path"] == "body/etymology/0"
    assert result[0]["content"]["text"] == "fra engelsk"
    assert "translation" not in result[0]["content"]


@pytest.mark.parametrize(
    ("lemma", "aid", "forms"),
    [
        ("være [uvenn|uvenner] med", 137056, ["være uvenn med", "være uvenner med"]),
        ("like [bort i | borti] hogget", 102818, ["like bort i hogget", "like borti hogget"]),
        ("[i alt vesentlig] | [i det vesentlige]", 106291, ["i alt vesentlig", "i det vesentlige"]),
        ("pipa får en annen [låt/lyd]", 104388, ["pipa får en annen låt", "pipa får en annen lyd"]),
        ("[a|b] [c|d]", 1, ["a c", "a d", "b c", "b d"]),
        ("noen gjør noe", 1, ["noen gjør noe"]),
        ("[e\u0301|é]", 1, ["é"]),
    ],
)
def test_expression_forms_follow_source_order_and_nfc(lemma, aid, forms):
    assert expression_forms(lemma, aid) == {
        "primary_display_form": forms[0],
        "alternative_forms": forms[1:],
    }


@pytest.mark.parametrize("lemma", ["[x", "x]", "x|y", "[x/y]", "[[x|y]|z]", "[x|]", "[x]"])
def test_unreviewed_expression_notation_fails(lemma):
    with pytest.raises(PresentationReviewRequired):
        expression_forms(lemma, 1)
