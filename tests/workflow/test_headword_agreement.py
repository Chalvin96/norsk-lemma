"""Headword agreement follows equivalents while preserving requested meanings."""

import json

import pytest

from norsk_lexicon.domain.panel.agreement import is_agreement
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate
from tests.workflow.test_generation import packet
from tests.workflow.test_pair_generation import make_verdict


def build_senses():
    return [
        {"meaning_id": "0", "description": "a dwelling", "equivalent": "house"},
        {"meaning_id": "1", "description": "a residence", "equivalent": "home"},
    ]


@pytest.mark.parametrize("fixed_expression", [False, True])
def test_headword_given_different_labels_expect_equivalent_agreement(fixed_expression):
    a = build_senses()
    b = [{**row, "description": "another label"} for row in a]
    assert is_agreement(a, b)
    b[0]["equivalent"] = "  A HOUSE! "
    if fixed_expression:
        a, b = [{"senses": senses, "literal": None} for senses in (a, b)]
    assert is_agreement(a, b)


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("equivalent", ["shelter", None])
def test_headword_given_changed_or_null_equivalent_expect_judgment(index, equivalent):
    a, b = build_senses(), build_senses()
    b[index]["equivalent"] = equivalent
    assert not is_agreement(a, b)
    assert not is_agreement(b, a)
    if equivalent is None:
        assert not is_agreement(b, b)


@pytest.mark.parametrize("change", ["order", "meaning_id", "missing"])
def test_headword_given_different_meanings_expect_judgment(change):
    a, b = build_senses(), build_senses()
    if change == "order":
        b.reverse()
    elif change == "meaning_id":
        b[1]["meaning_id"] = "2"
    else:
        b.pop()
    assert not is_agreement(a, b)


@pytest.mark.parametrize("literal", [None, "under another roof"])
def test_headword_given_literal_mismatch_expect_judgment(literal):
    a = {"senses": build_senses(), "literal": "under one roof"}
    assert not is_agreement(a, {**a, "literal": literal})


@pytest.mark.parametrize("invalid_label", [False, True])
def test_generation_given_matching_equivalents_expect_valid_label_preference(invalid_label):
    built = packet()
    slot = built.headwords[0]
    a = [{"meaning_id": "0", "description": "elementary particle", "equivalent": "boson"}]
    b = [{**a[0], "description": "a particle", "equivalent": "Boson!"}]
    if invalid_label:
        a[0]["description"] = "this description contains too many words"
    responses = [{"slots": [{"id": slot.id, "en": senses, "reason": None}]} for senses in (a, b)]
    judge = ScriptedJudge([])
    result = generate(
        [built],
        "headword",
        translators=(
            ScriptedTranslator([responses[0], responses[0]]),
            ScriptedTranslator([responses[1]]),
        ),
        judge=judge,
    )
    decision = result.decisions[slot.id]
    assert decision["kind"] == "agreed"
    assert decision["choice"] == ("B" if invalid_label else "A")
    assert json.loads(result.values[slot.id].headword)["senses"] == (b if invalid_label else a)
    assert not judge.calls


@pytest.mark.parametrize(
    "description,equivalent",
    [
        ("BOSON!", "boson"),
        ("the boson", "boson"),
        ("boson", "a boson"),
        ("the boson", "a boson"),
        ("ＢＯＳＯＮ", "boson"),
        ("of the boson", "boson"),
        ("the house boat", "house-boat"),
        ("boat house", "house boat"),
        ("boson boson", "boson"),
    ],
)
def test_headword_given_restatement_label_expect_invalid(description, equivalent):
    from norsk_lexicon.domain.english.validation import validate_headword

    with pytest.raises(ValueError, match="description.*equivalent"):
        validate_headword(
            packet().headwords[0],
            [{"meaning_id": "0", "description": description, "equivalent": equivalent}],
            None,
        )


@pytest.mark.parametrize(
    "description,equivalent",
    [
        ("elementary particle", "boson"),
        ("charged boson", "boson"),
        ("a particle", None),
        ("particle", "elementary particle"),
        ("not a boson", "boson"),
    ],
)
def test_headword_given_distinguishing_label_expect_valid(description, equivalent):
    from norsk_lexicon.domain.english.validation import validate_headword

    assert validate_headword(
        packet().headwords[0],
        [{"meaning_id": "0", "description": description, "equivalent": equivalent}],
        None,
    ).text


@pytest.mark.parametrize(
    "valid_a,valid_b", [(True, True), (True, False), (False, True), (False, False)]
)
def test_generation_given_restatement_labels_expect_valid_preference_or_judge(valid_a, valid_b):
    built = packet()
    slot = built.headwords[0]
    senses = [
        [{"meaning_id": "0", "description": label, "equivalent": "boson"}]
        for label in (
            "elementary particle" if valid_a else "the boson",
            "a particle" if valid_b else "a boson",
        )
    ]
    responses = [{"slots": [{"id": slot.id, "en": rows, "reason": None}]} for rows in senses]

    def reject(rows):
        assert rows[0]["available_choices"] == ["pending"]
        return make_verdict(rows, "pending")

    judge = ScriptedJudge([] if valid_a or valid_b else [reject])
    result = generate(
        [built],
        "headword",
        translators=tuple(ScriptedTranslator([response] * 2) for response in responses),
        judge=judge,
    )
    decision = result.decisions[slot.id]
    if valid_a or valid_b:
        assert decision["kind"] == "agreed"
        assert decision["choice"] == ("A" if valid_a else "B")
        assert json.loads(result.values[slot.id].headword)["senses"] == senses[0 if valid_a else 1]
        assert not judge.calls
    else:
        assert decision["kind"] == "pending"
        assert result.values[slot.id].text is None
        assert len(judge.calls) == 1
