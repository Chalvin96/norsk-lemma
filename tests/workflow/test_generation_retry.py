"""Transport failures remain retryable; completed decisions replay by content."""

import subprocess

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.clients.llm.pi.transport import PiTranslator
from norsk_lexicon.domain.panel.judge import JudgeBatch
from norsk_lexicon.domain.panel.policy import K_POLICY, build_prompt
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.formats.json import canonical
from norsk_lexicon.workflow.replay import call_with_replay
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate, judge_rows
from tests.workflow.test_generation import GOOD, packet, reply
from tests.workflow.test_pair_generation import make_verdict


@pytest.mark.parametrize("code", ["pi_timeout", "pi_exit", "pi_invalid_json", "provider_429"])
def test_resume_given_transport_stop_expect_fresh_calls(tmp_path, code):
    failed = ScriptedTranslator([TranslatorError(code)] * 4)
    with pytest.raises(TranslatorError, match=code):
        generate(
            [packet()],
            "body",
            translators=(failed, failed),
            judge=ScriptedJudge([]),
            journal=tmp_path / "generated",
        )
    assert not list((tmp_path / "generated/audit").glob("*.json"))
    assert not list((tmp_path / "generated/calls").glob("*.json"))
    working = ScriptedTranslator([reply(GOOD)])
    result = generate(
        [packet()],
        "body",
        translators=(working, ScriptedTranslator([reply(GOOD)])),
        judge=ScriptedJudge([]),
        journal=tmp_path / "generated",
    )
    assert all(value.text for value in result.values.values())
    assert len(working.calls) == 1


@pytest.mark.parametrize("pending", ["validation", "judge"])
def test_resume_given_completed_pending_expect_zero_calls(tmp_path, pending):
    a = reply("invalid") if pending == "validation" else reply(GOOD)
    b = (
        reply("invalid")
        if pending == "validation"
        else reply(GOOD.replace("part of", "portion of"))
    )
    result = generate(
        [packet()],
        "body",
        translators=(ScriptedTranslator([a, a]), ScriptedTranslator([b, b])),
        judge=ScriptedJudge([lambda rows: make_verdict(rows, "pending")]),
        journal=tmp_path / "generated",
    )
    empty = ScriptedTranslator([])
    again = generate(
        [packet()], "body", translators=(empty, empty), judge=empty, journal=tmp_path / "generated"
    )
    assert again.values == result.values
    assert empty.calls == []


@pytest.mark.parametrize("change", ["policy", "mapping", "errors"])
def test_replay_given_changed_request_expect_new_call(tmp_path, monkeypatch, change):
    import norsk_lexicon.domain.panel.policy as generation_policy

    adapter = ScriptedTranslator([reply(GOOD), reply(GOOD)])
    from norsk_lexicon.formats.panel import response_schema
    from tests.workflow.support import prepare_translator

    prepare_translator(adapter, [packet()], "body")
    options = dict(
        journal=tmp_path / "generated",
        name="same",
        schema=response_schema("body"),
        prompt_version="10",
        schema_version="2",
    )
    request = build_prompt([packet()], "body")
    call_with_replay(adapter, [packet()], "body", request=request, **options)
    if change == "policy":
        monkeypatch.setattr(
            generation_policy, "K_POLICY", generation_policy.K_POLICY + "\nNew policy"
        )
        request = build_prompt([packet()], "body")
    elif change == "mapping":
        request = canonical({"id": packet().slots[0].id, "x": "changed candidate", "y": GOOD})
    else:
        request = build_prompt([packet()], "body", errors={packet().slots[0].id: "new error"})
    call_with_replay(adapter, [packet()], "body", request=request, **options)
    assert len(adapter.calls) == 2


@pytest.mark.parametrize("returncode", [0, 1])
def test_pi_given_quota_in_model_output_expect_no_quota_stop(monkeypatch, returncode):
    event = {
        "type": "agent_end",
        "messages": [
            {
                "role": "assistant",
                "stopReason": "stop",
                "content": [{"type": "text", "text": "quota"}],
            }
        ],
    }
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], returncode, canonical(event), ""),
    )
    if returncode:
        with pytest.raises(TranslatorError) as caught:
            PiTranslator(RoleSettings("pi", "openai-codex/gpt-6.1-sol", "low", retries=0)).request(
                "request", (1,)
            )
        assert caught.value.code == "pi_exit"
    else:
        assert (
            PiTranslator(RoleSettings("pi", "openai-codex/gpt-6.1-sol", "low", retries=0))
            .request("request", (1,))
            .content
            == "quota"
        )


def test_judge_given_unknown_alias_expect_all_rows_retried():
    rows = [
        JudgeBatch(1, canonical({"id": id_, "x": {"en": "a"}, "y": {"en": "b"}}))
        for id_ in ("first", "second")
    ]

    def partial(batch):
        valid = make_verdict(batch)["rows"][0]
        return {"rows": [valid, {**valid, "id": "unknown"}]}

    adapter = ScriptedJudge([partial, make_verdict])
    values, _, _ = judge_rows(rows, adapter, policy=K_POLICY, journal=None)
    assert all(value["choice"] == "x" for value in values.values())
    assert adapter.calls[1]["only"] == {"1.1", "1.2"}


def test_mapping_given_subset_expect_same_per_row_order():
    from norsk_lexicon.domain.panel.judge import build_judge_rows
    from norsk_lexicon.domain.panel.request_format import build_slot_aliases
    from norsk_lexicon.workflow.candidates import request_candidates
    from tests.workflow.support import build_canned_response

    built = packet()
    slots = {s.id: s for s in built.slots if s.deterministic is None}
    candidates = {
        role: request_candidates(
            [built],
            "body",
            ScriptedTranslator(
                [
                    build_canned_response(
                        reply(GOOD),
                        build_slot_aliases([built], "body"),
                        deterministic={s.id for s in built.slots if s.deterministic is not None},
                    )
                ]
            ),
            slots,
            journal=None,
            role=role,
        )
        for role in ("A", "B")
    }
    _, together = build_judge_rows([built], "body", candidates, slots, slots)
    for id_ in slots:
        assert build_judge_rows([built], "body", candidates, slots, [id_])[1][id_] == together[id_]


def test_resume_given_judge_transport_failure_expect_candidate_calls_reused(tmp_path):
    with pytest.raises(TranslatorError, match="pi_timeout"):
        generate(
            [packet()],
            "body",
            translators=(
                ScriptedTranslator([reply(GOOD)]),
                ScriptedTranslator([reply(GOOD.replace("part of", "portion of"))]),
            ),
            judge=ScriptedJudge([TranslatorError("pi_timeout")]),
            journal=tmp_path / "generated",
        )
    assert not list((tmp_path / "generated/audit").glob("*.json"))
    empty = ScriptedTranslator([])
    judge = ScriptedJudge([make_verdict])
    again = generate(
        [packet()], "body", translators=(empty, empty), judge=judge, journal=tmp_path / "generated"
    )
    assert all(value.text for value in again.values.values())
    assert not empty.calls
    assert len(judge.calls) == 1


@pytest.mark.parametrize("event_type", ["agent_end", "message_end", "error"])
def test_pi_given_structured_limit_expect_quota_stop(monkeypatch, event_type):
    message = {"role": "assistant", "stopReason": "error", "errorMessage": "usage_limit_reached"}
    event = {"type": event_type}
    event.update({"messages": [message]} if event_type == "agent_end" else {"message": message})
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 1, canonical(event), ""),
    )
    with pytest.raises(TranslatorError) as caught:
        PiTranslator(RoleSettings("pi", "openai-codex/gpt-6.1-sol", "low", retries=0)).request(
            "request", (1,)
        )
    assert caught.value.code == "provider_quota"


def test_resume_given_mixed_rows_expect_only_transport_rows_requested(tmp_path):
    import json
    from dataclasses import replace

    from norsk_lexicon.domain.english.occurrences import Occurrence
    from norsk_lexicon.workspace.english_store import load_whole_store

    built = packet()
    first = built.slots[0]
    second = replace(first, id=first.id.replace('"definition"', '"example"'))
    payload = json.loads(built.json)
    payload["slots"] = [payload["slots"][0], {**payload["slots"][0], "id": second.id}]
    built = replace(built, slots=(first, second), json=canonical(payload))
    a = {"slots": [{"id": first.id, "en": GOOD, "reason": None}]}
    with pytest.raises(TranslatorError, match="pi_timeout"):
        generate(
            [built],
            "body",
            translators=(
                ScriptedTranslator([a, TranslatorError("pi_timeout")]),
                ScriptedTranslator([]),
            ),
            judge=ScriptedJudge([]),
            journal=tmp_path / "generated",
        )
    assert not list((tmp_path / "generated/audit").glob("*.json"))
    retry = {"slots": [{"id": second.id, "en": GOOD, "reason": None}]}
    complete = {"slots": [{"id": s.id, "en": GOOD, "reason": None} for s in built.slots]}
    working = ScriptedTranslator([retry])
    again = generate(
        [built],
        "body",
        translators=(working, ScriptedTranslator([complete])),
        judge=ScriptedJudge([]),
        journal=tmp_path / "generated",
    )
    assert working.calls[0]["only"] == {"1.2"}
    assert all(value.text for value in again.values.values())
    loaded = load_whole_store(tmp_path).cells
    assert all(loaded[Occurrence(*json.loads(s.id))].text for s in built.slots)
    empty = ScriptedTranslator([])
    assert (
        generate(
            [built], "body", translators=(empty, empty), judge=empty, journal=tmp_path / "generated"
        ).values
        == again.values
    )
    assert not empty.calls


def test_result_given_policy_change_expect_fresh_translation(tmp_path, monkeypatch):
    import norsk_lexicon.domain.panel.policy as generation_policy

    for suffix in ("", "\nChanged policy"):
        monkeypatch.setattr(generation_policy, "K_POLICY", generation_policy.K_POLICY + suffix)
        working = ScriptedTranslator([reply(GOOD)])
        generate(
            [packet()],
            "body",
            translators=(working, ScriptedTranslator([reply(GOOD)])),
            judge=ScriptedJudge([]),
            journal=tmp_path / "generated",
        )
        assert len(working.calls) == 1


def test_judge_replay_given_swapped_candidates_expect_fresh_verdict(tmp_path):
    from dataclasses import replace

    row = JudgeBatch(1, canonical({"id": "row", "x": {"en": "a"}, "y": {"en": "b"}}))
    adapter = ScriptedJudge([make_verdict, make_verdict])
    judge_rows([row], adapter, policy=K_POLICY, journal=tmp_path / "generated")
    swapped = replace(row, json=canonical({"id": "row", "x": {"en": "b"}, "y": {"en": "a"}}))
    judge_rows([swapped], adapter, policy=K_POLICY, journal=tmp_path / "generated")
    assert len(adapter.calls) == 2
    assert adapter.calls[1]["rows"][0]["x"]["en"] == "b"


def test_pi_given_exit_diagnostics_expect_transient_error_with_context(monkeypatch):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(
            a[0], 1, "", "provider 429, retry later; prompt mentioned quota"
        ),
    )
    with pytest.raises(TranslatorError) as caught:
        PiTranslator(RoleSettings("pi", "openai-codex/gpt-6.1-sol", "low", retries=0)).request(
            "request", (1,)
        )
    assert caught.value.code == "pi_exit"
    assert caught.value.detail == "exit 1"
