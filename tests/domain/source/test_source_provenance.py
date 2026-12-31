import copy

import pytest

from norsk_lexicon.application.operations.export.faithful import verify_norwegian
from tests.application.operations.export.fixtures import build_with_english
from tests.regression_fixtures import load_regression_fixture


def source():
    return load_regression_fixture("test_source_provenance_source_1.json")


def test_source_occurrences_positions_references_and_annotations_survive():
    root = build_with_english(source(), 1)["definitions"][0]
    first, second, explanation = root["elements"]
    assert (root["path"], first["path"], second["path"]) == ("0", "0/0", "0/1")
    assert explanation["path"] == "0/2"
    assert first["sub_definition"] is True
    content = first["elements"][0]["content"]
    assert content["text"] == "ordet og sitat"
    reference = content["references"][0]
    assert reference["article_id"] == 9
    assert reference["definition_id"] == 2
    assert reference["anchor"]["text"] == "ordet"
    assert (reference["start"], reference["end"]) == (0, 5)
    assert content["segments"][2] == {
        "type": "EmbeddedQuote",
        "segments": [{"type": "Text", "text": "sitat"}],
    }
    example = first["elements"][1]
    assert example["path"] == "0/0/1"
    assert example["quote"]["translation"] == "a word"
    assert example["clarification"]["text"] == "merknad"
    assert example["clarification"]["translation"] == "note"
    assert "clarification" not in second["elements"][0]


def test_schema7_source_verification_rejects_changed_norwegian_text():
    raw = source()
    raw["article_id"] = 1
    exported = build_with_english(raw, 1)
    verify_norwegian(raw, exported)
    broken = copy.deepcopy(exported)
    broken["definitions"][0]["elements"][0]["elements"][0]["content"]["text"] = "rewritten"
    with pytest.raises(ValueError, match="source"):
        verify_norwegian(raw, broken)


@pytest.mark.parametrize(
    "mutation", ["swap_examples", "drop_example", "change_position", "change_headword"]
)
def test_english_verifier_rejects_changed_occurrence_or_metadata(mutation):
    from norsk_lexicon.application.operations.export.verify_faithful_export import (
        verify_english_retention,
    )

    raw = source()
    raw["lemmas"] = [{"lemma": "ord", "primary_translation": "word"}]
    baseline = build_with_english(raw, 1)
    changed = copy.deepcopy(baseline)
    first, second, _ = changed["definitions"][0]["elements"]
    one, two = first["elements"][1], second["elements"][0]
    if mutation == "swap_examples":
        one["quote"]["translation"], two["quote"]["translation"] = (
            two["quote"]["translation"],
            one["quote"]["translation"],
        )
    elif mutation == "drop_example":
        first["elements"].pop()
    elif mutation == "change_position":
        one["path"] = "0/0/2"
    else:
        changed["lemmas"][0]["headword"]["senses"][0]["translation"] = "wrong"
    with pytest.raises(ValueError):
        verify_english_retention(baseline, changed)
