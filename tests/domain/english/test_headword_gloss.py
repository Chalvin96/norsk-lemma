import json

import pytest

from norsk_lexicon.application.operations.export.build import build_headword
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.domain.english.validation import render_gloss, validate_headword
from norsk_lexicon.domain.panel.packets import Slot


def senses(*pairs):
    return [
        {"meaning_id": f"0/{i}", "description": description, "equivalent": equivalent}
        for i, (description, equivalent) in enumerate(pairs)
    ]


def slot_for(rows):
    return Slot("id", "grad", "headword", meaning_ids=tuple(r["meaning_id"] for r in rows))


def test_validate_headword_given_packed_equivalent_expect_rejection():
    rows = senses(("Military level", "rank; degree"))
    with pytest.raises(ValueError, match="single term"):
        validate_headword(slot_for(rows), rows, None)


def test_render_gloss_given_repeated_equivalent_expect_labels():
    rows = senses(("Academic title", "degree"), ("Angle unit", "Degree"), ("Extent", "extent"))
    assert render_gloss(rows) == ["degree (Academic title)", "Degree (Angle unit)", "extent"]


def test_render_gloss_given_unique_terms_expect_bare():
    rows = senses(("Fish", "cod"), ("Verb", "gut"))
    assert render_gloss(rows) == ["cod", "gut"]


def test_render_gloss_given_stored_packed_equivalent_expect_split_and_labelled():
    rows = senses(("Military level", "rank; degree"), ("Academic title", "degree"))
    assert render_gloss(rows) == [
        "rank",
        "degree (Military level)",
        "degree (Academic title)",
    ]


def test_render_gloss_given_repeat_with_identical_labels_expect_bare_deduped():
    rows = senses(("Same label", "degree"), ("Same label", "degree"), ("Other", "rank"))
    assert render_gloss(rows) == ["degree", "rank"]


def test_render_gloss_given_label_shared_by_packed_terms_expect_deduped():
    rows = senses(("Level", "rank; degree"), ("Title", "degree"), ("Title", "Degree"))
    assert render_gloss(rows) == ["rank", "degree (Level)", "degree (Title)"]


def test_render_gloss_given_many_terms_expect_cap_of_four():
    rows = senses(*[(f"Label {i}", f"term{i}") for i in range(6)])
    assert render_gloss(rows) == ["term0", "term1", "term2", "term3"]


def test_render_gloss_given_null_equivalent_expect_description():
    rows = senses(("Historical grain measure", None), ("Volume", "volume"))
    assert render_gloss(rows) == ["Historical grain measure", "volume"]


def test_validate_headword_given_repeated_equivalent_expect_labelled_gloss():
    rows = senses(("Academic title", "degree"), ("Angle unit", "degree"))
    result = validate_headword(slot_for(rows), rows, None)
    assert json.loads(result.headword)["gloss"] == [
        "degree (Academic title)",
        "degree (Angle unit)",
    ]
    assert result.text == "degree (Academic title); degree (Angle unit)"


def test_build_headword_given_stored_senses_expect_recomputed_gloss():
    stored = {
        "senses": senses(("Military level", "rank; degree"), ("Academic title", "degree")),
        "gloss": ["rank", "degree"],
    }
    english = English("rank; degree", "generated", headword=json.dumps(stored))
    assert build_headword(english) == {
        "senses": [
            {"meaning_id": "0/0", "translation": "rank; degree (Military level)"},
            {"meaning_id": "0/1", "translation": "degree (Academic title)"},
        ],
    }


def test_build_headword_given_no_senses_expect_text_gloss():
    assert build_headword(English("fish", "editorial")) == {
        "senses": [{"meaning_id": None, "translation": "fish"}]
    }
