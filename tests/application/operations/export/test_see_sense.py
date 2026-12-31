"""Reference sense context and unavailable judge choices."""

import json

import pytest

from norsk_lexicon.domain.panel.judge import JudgeBatch, build_judge_prompt
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.panel.policy import build_prompt
from norsk_lexicon.formats.json import canonical, check_schema
from tests.workflow.support import ScriptedJudge, judge_rows
from tests.workflow.test_generation import boson


@pytest.mark.parametrize(
    ("headword", "anchor", "frame"),
    [
        ("i skogen", "skog", "Se: $"),
        ("alle i flokk", "flokk", "Se: $"),
        ("gå ut", "gå", "Sjå: $"),
        ("gammelt mål", "kar", "tilsvarte 1/8 $"),
    ],
)
def test_prompt_given_reference_shapes_expect_word_equivalent_and_english_anchor(
    headword, anchor, frame
):
    raw, target = boson(), boson()
    raw["lemmas"][0]["lemma"] = headword
    target["lemmas"][0]["lemma"] = anchor
    explanation = raw["body"]["definitions"][0]["elements"][0]
    reference = explanation["items"][1]
    reference["lemmas"][0]["lemma"] = anchor
    explanation.update(content=frame, items=[reference])
    packet = build_packet(raw, lambda aid: target)
    source = json.loads(packet.json)["slots"][0]
    assert source["text"] == frame.replace("$", f"⟪1|{anchor}⟫")
    assert source["target_context"][0]["headword"] == [anchor]
    prompt = " ".join(build_prompt([packet], "body").split())
    assert (
        "Inflect the anchor or shift its part of speech when English grammar requires it" in prompt
    )
    assert "Never substitute the whole expression's meaning" in prompt
    assert "Copy the source anchor verbatim, with no translation" in prompt
    assert "This applies to prose only; an english_anchor marker still takes its English" in prompt
    assert "Translate every other Norwegian word in prose" in prompt


def test_judge_policy_given_reference_errors_expect_wrong_grade():
    prompt = build_judge_prompt([JudgeBatch(26, canonical(build_article_26_row()))], "policy")
    prompt = " ".join(prompt.split())
    assert (
        "Substituting the whole expression's meaning or a neighbouring concept is wrong" in prompt
    )
    assert "Translating a norwegian_anchor is wrong" in prompt
    assert "part-of-speech shift" in prompt
    assert "Norwegian left untranslated in prose, except a cited form" in prompt


def build_article_26_row(available="x"):
    unavailable = "y" if available == "x" else "x"
    return {
        "id": '["ordbokene",26,"revision","definition","0/0",0]',
        "task": "body",
        "packet": {},
        "norwegian": "⟪1|buk⟫, ⟪2|underliv⟫",
        available: {"en": "⟪1|belly⟫, ⟪2|lower abdomen⟫", "reason": None},
        unavailable: {"en": None, "reason": "pending: target conflict"},
    }


@pytest.mark.parametrize("available", ["x", "y"])
def test_judge_schema_given_article_26_expect_choices_in_rows_and_enforced_in_code(available):
    source = build_article_26_row(available)
    prompt = build_judge_prompt([JudgeBatch(26, canonical(source))], "policy")
    schema = json.loads(prompt.split("\nSchema: ")[1].split("\nRows: ")[0])
    unavailable = "y" if available == "x" else "x"
    verdict = {
        "id": source["id"],
        "choice": unavailable,
        "severity": {available: "correct", unavailable: "wrong"},
        "reason": "source supports the available candidate",
    }
    assert "allOf" not in canonical(schema)
    data = json.loads(prompt.split("\nRows: ")[1].split("\nErrors: ")[0])
    assert data["articles"][0]["rows"][0]["available_choices"] == [available, "pending"]
    check_schema({"rows": [verdict]}, schema)
    for choice in (available, "pending"):
        check_schema({"rows": [{**verdict, "choice": choice}]}, schema)


@pytest.mark.parametrize("available", ["x", "y"])
def test_judge_given_unavailable_selection_expect_retry_error_then_merits(available):
    source = build_article_26_row(available)
    unavailable = "y" if available == "x" else "x"
    verdict = {
        "id": source["id"],
        "choice": unavailable,
        "severity": {available: "correct", unavailable: "wrong"},
        "reason": "source supports belly and lower abdomen",
    }
    judge = ScriptedJudge([{"rows": [verdict]}, {"rows": [{**verdict, "choice": available}]}])
    values, receipts, _ = judge_rows(
        [JudgeBatch(26, canonical(source))], judge, policy="policy", journal=None
    )
    assert values[source["id"]]["choice"] == available
    assert len(receipts) == 2
    assert "unavailable" in judge.calls[1]["errors"]["1.1"]
    assert "pending: target conflict" in judge.calls[0]["request"]


def test_target_context_given_oversized_parent_expect_meanings_within_cap():
    target = boson()
    parent = target["body"]["definitions"][0]
    parent["elements"].extend(
        {"type_": "example", "quote": {"content": "norsk eksempel " * 100}} for _ in range(20)
    )
    source = boson()
    packet = build_packet(source, lambda aid: target)
    for slot in json.loads(packet.json)["slots"]:
        for context in slot.get("target_context", []):
            assert context["meanings"]
            assert len(canonical(context["meanings"])) <= 8000
            assert context["meanings"][0]["explanations"]
            assert context["capped"]


def test_target_given_retained_expression_expect_meaning_and_etymology_context():
    target = boson()
    child = boson()
    child["article_id"] = 123
    parent = target["body"]["definitions"][0]
    parent["elements"] = [
        {"type_": "sub_article", "article_id": 123, "lemmas": ["uttrykk"], "article": child}
    ]
    target["body"]["etymology"] = [
        {"type_": "etymology_language", "content": "av dansk ‘holde nede’", "items": []}
    ]
    packet = build_packet(boson(), lambda aid: child if aid == 123 else target)
    context = json.loads(packet.json)["slots"][0]["target_context"][0]
    assert "holde nede" in canonical(context["etymology"])
    retained = context["meanings"][0]["read_only"][0]
    assert retained["article_id"] == 123
    assert retained["meanings"][0]["explanations"]
