"""Pair decisions preserve supplied candidates and replay all completed work."""

import json

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.english.view import build_article_view, is_current
from norsk_lexicon.domain.panel.agreement import is_agreement
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.workspace.english_store import load_whole_store
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate
from tests.workflow.test_generation import GOOD, boson, packet, reply


def test_agreement_given_marker_difference_expect_disagreement_and_case_agreement():
    assert is_agreement(" a  ⟪1|particle⟫ ", "a ⟪1|particle⟫")
    assert not is_agreement("⟪1|a⟫ ⟪2|b⟫", "⟪2|a⟫ ⟪1|b⟫")
    assert is_agreement("Particle", "particle")
    assert not is_agreement(None, None)


def test_agreement_given_headwords_expect_senses_and_equivalents_compared():
    rows = [{"meaning_id": "1", "description": "a particle", "equivalent": None}]
    assert not is_agreement(rows, [{**rows[0], "description": "a  particle"}])
    assert not is_agreement(rows, [{**rows[0], "equivalent": "particle"}])


def test_pair_given_agreement_expect_both_receipts_and_zero_resume_calls(tmp_path):
    a = ScriptedTranslator([reply(GOOD)])
    b = ScriptedTranslator([reply(GOOD.replace("part of", "part  of"))])
    result = generate(
        [packet()],
        "body",
        translators=(a, b),
        judge=ScriptedTranslator([]),
        journal=tmp_path / "generated",
    )
    assert all(row["kind"] in {"agreed", "deterministic"} for row in result.decisions.values())
    assert len(result.receipts) == 2
    resumed = ScriptedTranslator([])
    again = generate(
        [packet()],
        "body",
        translators=(resumed, resumed),
        judge=resumed,
        journal=tmp_path / "generated",
    )
    assert again.values == result.values
    assert resumed.calls == []


def make_verdict(rows, choice="x"):
    return {
        "rows": [
            {
                "id": row["id"],
                "choice": choice,
                "severity": {
                    label: "correct" if row[label]["en"] is not None else "wrong"
                    for label in ("x", "y")
                },
                "reason": "Supported by source",
            }
            for row in rows
        ]
    }


@pytest.mark.parametrize("choice", ["x", "y", "pending"])
def test_disagreement_given_judge_choice_expect_exact_supplied_candidate(tmp_path, choice):
    other = GOOD.replace("part of an atom", "a constituent of an atom")
    judge = ScriptedJudge([lambda rows: make_verdict(rows, choice)])
    result = generate(
        [packet()],
        "body",
        translators=(ScriptedTranslator([reply(GOOD)]), ScriptedTranslator([reply(other)])),
        judge=judge,
        journal=tmp_path / "generated",
    )
    id_ = packet().slots[0].id
    decision = result.decisions[id_]
    assert decision["mapping"] in ({"x": "A", "y": "B"}, {"x": "B", "y": "A"})
    assert "mapping" not in judge.calls[0]["request"]
    assert len(judge.calls[0]["rows"]) == 1
    value = result.values[id_]
    if choice == "pending":
        assert value.text is None
        assert decision["kind"] == "pending"
    else:
        selected = judge.calls[0]["rows"][0][choice]["en"]
        assert value.text == selected.replace("⟪1|", "").replace("⟪2|", "").replace("⟫", "")
        assert decision["kind"] == "judged"
        assert decision["choice"] == decision["mapping"][choice]
    cell = load_whole_store(tmp_path).cells[Occurrence(*json.loads(id_))]
    assert cell.text == value.text
    assert is_current(cell, packet().slots[0])


def test_one_side_invalid_given_judge_expect_only_valid_candidate_selectable():
    judge = ScriptedJudge(
        [
            lambda rows: make_verdict(
                rows, next(label for label in ("x", "y") if rows[0][label]["en"])
            )
        ]
    )
    result = generate(
        [packet()],
        "body",
        translators=(
            ScriptedTranslator([reply("bad"), reply("bad")]),
            ScriptedTranslator([reply(GOOD)]),
        ),
        judge=judge,
    )
    id_ = packet().slots[0].id
    assert result.decisions[id_]["choice"] == "B"
    assert result.values[id_].text
    assert len(judge.calls) == 1


def test_both_invalid_expect_pending_without_fallback(tmp_path):
    result = generate(
        [packet()],
        "body",
        translators=(
            ScriptedTranslator([reply("bad"), reply("bad")]),
            ScriptedTranslator([reply("bad"), reply("bad")]),
        ),
        judge=ScriptedJudge([]),
        journal=tmp_path / "generated",
    )
    id_ = packet().slots[0].id
    key = Occurrence(*json.loads(id_))
    store = load_whole_store(tmp_path)
    assert result.decisions[id_]["kind"] == "pending"
    view = build_article_view(boson(), store, lambda aid: None)
    assert view.get_value(key).text is None
    assert view.get_value(key).reason


@pytest.mark.parametrize(
    "bad", ["not JSON", {"rows": []}, {"rows": [{"id": "unknown"}]}, "bad_choice"]
)
def test_judge_invalid_given_failed_retry_expect_pending(tmp_path, bad):
    def response(rows):
        if bad == "bad_choice":
            value = make_verdict(rows)
            value["rows"][0]["choice"] = "rewrite"
            return value
        return bad

    judge = ScriptedJudge([response, response])
    result = generate(
        [packet()],
        "body",
        translators=(
            ScriptedTranslator([reply(GOOD)]),
            ScriptedTranslator([reply(GOOD.replace("part of", "portion of"))]),
        ),
        judge=judge,
        journal=tmp_path / "generated",
    )
    assert result.values[packet().slots[0].id].text is None
    assert len(judge.calls) == 2
    assert judge.calls[1]["only"] == {"1.1"}


def test_grade_all_given_shared_wrong_grade_expect_agreement_unchanged(tmp_path):
    def grade(rows):
        verdict = make_verdict(rows, "pending")
        for row in verdict["rows"]:
            row["severity"] = {"x": "wrong", "y": "wrong"}
        return verdict

    judge = ScriptedJudge([grade])
    result = generate(
        [packet()],
        "body",
        translators=(ScriptedTranslator([reply(GOOD)]), ScriptedTranslator([reply(GOOD)])),
        judge=judge,
        grade_all=True,
        journal=tmp_path / "generated",
    )
    assert all(row["kind"] in {"agreed", "deterministic"} for row in result.decisions.values())
    assert all(value.text for value in result.values.values())
    assert all(
        row["judgment"]["severity"]["x"] == "wrong"
        for row in result.decisions.values()
        if row["kind"] != "deterministic"
    )


def test_quota_given_interruption_expect_no_retry_and_resume(tmp_path):
    a = ScriptedTranslator([reply(GOOD)])
    b = ScriptedTranslator([TranslatorError("provider_quota", "usage limit")])
    with pytest.raises(TranslatorError, match="provider_quota"):
        generate(
            [packet()],
            "body",
            translators=(a, b),
            judge=ScriptedJudge([]),
            journal=tmp_path / "generated",
        )
    assert len(b.calls) == 1
    empty = ScriptedTranslator([])
    result = generate(
        [packet()],
        "body",
        translators=(empty, ScriptedTranslator([reply(GOOD)])),
        judge=ScriptedJudge([]),
        journal=tmp_path / "generated",
    )
    assert all(value.text for value in result.values.values())
    assert empty.calls == []


def test_grade_all_given_current_store_expect_fresh_pair_grades(tmp_path):
    generate(
        [packet()],
        "body",
        translators=(ScriptedTranslator([reply(GOOD)]), ScriptedTranslator([reply(GOOD)])),
        judge=ScriptedJudge([]),
        journal=tmp_path / "generated",
    )
    store = EnglishStore(load_whole_store(tmp_path).cells)
    judge = ScriptedJudge([make_verdict])
    result = generate(
        [packet()],
        "body",
        translators=(ScriptedTranslator([reply(GOOD)]), ScriptedTranslator([reply(GOOD)])),
        judge=judge,
        store=store,
        grade_all=True,
        journal=tmp_path / "generated",
    )
    assert len(judge.calls) == 1
    assert all(
        row["judgment"] for row in result.decisions.values() if row["kind"] != "deterministic"
    )


def test_judge_given_missing_row_expect_retry_only_missing_row():
    other = reply(GOOD.replace("part of", "portion of"))
    other["slots"][1]["en"] = "in physics: "  # Valid whole-label text must stay exact.
    # Use two independently valid prose rows to exercise selective retry.
    from dataclasses import replace

    built = packet()
    first = built.slots[0]
    second = replace(first, id=first.id.replace('"definition"', '"example"'))
    payload = json.loads(built.json)
    payload["slots"] = [payload["slots"][0], {**payload["slots"][0], "id": second.id}]
    built = replace(built, slots=(first, second), json=json.dumps(payload))
    a = {"slots": [{"id": slot.id, "en": GOOD, "reason": None} for slot in built.slots]}
    b = {
        "slots": [
            {"id": slot.id, "en": GOOD.replace("part of", "portion of"), "reason": None}
            for slot in built.slots
        ]
    }

    def omit(rows):
        return {"rows": make_verdict(rows)["rows"][:1]}

    judge = ScriptedJudge([omit, make_verdict])
    result = generate(
        [built], "body", translators=(ScriptedTranslator([a]), ScriptedTranslator([b])), judge=judge
    )
    assert all(value.text for value in result.values.values())
    assert len(judge.calls[1]["only"]) == 1
    assert judge.calls[1]["only"] < judge.calls[0]["only"]


def test_judge_given_crash_expect_completed_translators_replayed(tmp_path):
    translators = (
        ScriptedTranslator([reply(GOOD)]),
        ScriptedTranslator([reply(GOOD.replace("part of", "portion of"))]),
    )
    with pytest.raises(RuntimeError, match="crash"):
        generate(
            [packet()],
            "body",
            translators=translators,
            judge=ScriptedJudge([RuntimeError("crash")]),
            journal=tmp_path / "generated",
        )
    empty = ScriptedTranslator([])
    judge = ScriptedJudge([make_verdict])
    result = generate(
        [packet()], "body", translators=(empty, empty), judge=judge, journal=tmp_path / "generated"
    )
    assert result.values[packet().slots[0].id].text
    assert empty.calls == []
    assert len(judge.calls) == 1
    generate(
        [packet()],
        "body",
        translators=(empty, empty),
        judge=ScriptedJudge([]),
        journal=tmp_path / "generated",
    )


def test_quota_given_long_pi_failure_expect_stop_before_retry(monkeypatch, tmp_path):
    import subprocess

    from norsk_lexicon.clients.llm.pi.transport import PiTranslator

    calls = []

    def fail(*args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(
            args[0],
            1,
            json.dumps(
                {
                    "type": "agent_end",
                    "messages": [
                        {
                            "role": "assistant",
                            "stopReason": "error",
                            "errorMessage": "Usage limit reached",
                        }
                    ],
                }
            ),
            "",
        )

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(TranslatorError, match="provider_quota"):
        generate(
            [packet()],
            "body",
            translators=(
                PiTranslator(RoleSettings("pi", "openai-codex/gpt-6.1-terra", "high", retries=0)),
                PiTranslator(RoleSettings("pi", "openai-codex/gpt-6.1-sol", "low", retries=0)),
            ),
            judge=ScriptedJudge([]),
            journal=tmp_path / "generated",
        )
    assert len(calls) == 1
