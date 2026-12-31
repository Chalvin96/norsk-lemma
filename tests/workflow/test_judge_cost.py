import json
from dataclasses import replace

import pytest

from norsk_lexicon.domain.panel.agreement import is_agreement
from norsk_lexicon.domain.panel.judge import JudgeBatch
from norsk_lexicon.domain.panel.policy import K_POLICY
from norsk_lexicon.workflow.judgment import judge_rows
from tests.workflow.support import ScriptedTranslator


@pytest.mark.parametrize(
    "a,b",
    [
        ("A HOUSE!", "house"),
        ("An apple", "apple"),
        ("the   house", "HOUSE"),
        ("to walk", "walk"),
        ("red, blue; green", "Green; red, BLUE!"),
        ("⟪1,2|A house⟫; shelter", "Shelter, ⟪1,2|house⟫"),
        ("a well-known person", "wellknown person"),
    ],
)
def test_body_given_cosmetic_difference_expect_agreement(a, b):
    assert is_agreement(a, b)


@pytest.mark.parametrize(
    "a,b",
    [
        ("⟪1|house⟫", "⟪2|house⟫"),
        ("⟪1|house⟫; ⟪2|home⟫", "⟪2|house⟫; ⟪1|home⟫"),
        ("red, red", "red"),
        ("a house", "houses"),
        (None, None),
        ([{"description": "A house"}], [{"description": "house"}]),
        ([{"equivalent": "House"}], [{"equivalent": "house"}]),
    ],
)
def test_agreement_given_meaning_or_headword_difference_expect_judgment(a, b):
    assert not is_agreement(a, b)


@pytest.mark.parametrize(
    "choice,reason,valid",
    [
        ("x", "", True),
        ("pending", "both wrong", True),
        ("x", "extra", False),
        ("pending", "", False),
    ],
)
def test_judge_given_rejects_only_expect_reasons_only_for_pending(tmp_path, choice, reason, valid):
    row = JudgeBatch(
        1,
        json.dumps(
            {"id": "row", "task": "body", "packet": {}, "x": {"en": "house"}, "y": {"en": "home"}}
        ),
    )
    response = json.dumps(
        {
            "rows": [
                {
                    "id": "1.1",
                    "choice": choice,
                    "severity": {"x": "correct" if choice == "x" else "wrong", "y": "wrong"},
                    "reason": reason,
                }
            ]
        }
    )
    adapter = ScriptedTranslator([response, response])
    adapter.settings = replace(adapter.settings, reasons="rejects-only")
    values, receipts, _ = judge_rows([row], adapter, policy=K_POLICY, journal=tmp_path)
    assert (values["row"].get("severity") is not None) == valid
    assert len(receipts) == (1 if valid else 2)
    assert "only when" in adapter.calls[0]["request"]


def test_body_given_leading_article_before_reference_expect_agreement():
    assert is_agreement("a ⟪1|house⟫", "⟪1|house⟫")


def test_body_given_internal_article_after_reference_expect_difference():
    assert not is_agreement("⟪1|house⟫ the owner", "⟪1|house⟫ owner")


def test_pair_given_normalized_agreement_expect_original_a_without_judge(tmp_path):
    from tests.workflow.support import generate
    from tests.workflow.test_generation import GOOD, packet, reply

    result = generate(
        [packet()],
        "body",
        translators=(
            ScriptedTranslator([reply(GOOD)]),
            ScriptedTranslator([reply(GOOD.replace("part of", "PART OF") + ".")]),
        ),
        judge=ScriptedTranslator([]),
        journal=tmp_path / "generated",
    )
    row = result.decisions[packet().slots[0].id]
    assert row["kind"] == "agreed" and row["choice"] == "A"
    assert (
        result.values[packet().slots[0].id].text
        == "in physics: part of an atom, elementary particle with integer spin; compare fermion"
    )
    assert len(result.receipts) == 2


@pytest.mark.parametrize(
    "a,b", [("red,", "red"), ("red; blue;", "BLUE, RED"), ("⟪1|house⟫,", "⟪1|House⟫")]
)
def test_body_given_trailing_punctuation_expect_agreement(a, b):
    assert is_agreement(a, b)
