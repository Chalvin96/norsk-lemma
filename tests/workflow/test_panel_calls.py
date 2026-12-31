"""Calls preserve paid responses while recovering delayed billing on resume."""

import json
from dataclasses import replace

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError, TransportReply
from norsk_lexicon.clients.llm.pi.transport import PiTranslator
from norsk_lexicon.domain.panel.judge import JudgeBatch
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.workflow.control import RunControl, bind_run_control
from norsk_lexicon.workflow.replay import call_panel
from tests.workflow.support import ScriptedTranslator


def test_call_given_openrouter_failure_expect_stop_without_billing(tmp_path):
    adapter = ScriptedTranslator([TranslatorError("cli_timeout")])
    adapter.settings = RoleSettings("pi", "openrouter/scripted", "default", retries=0)
    control = RunControl(spend_cap=0.1)
    with bind_run_control(control), pytest.raises(TranslatorError, match="cli_timeout"):
        call_panel(adapter, [JudgeBatch(1, '{"id":"1"}')], "labels", role="A", journal=tmp_path)
    assert control.spent == 0
    assert control.stopped.code == "cli_timeout"
    assert not list(tmp_path.glob("calls/*.json"))
    assert len(list(tmp_path.glob("errors/*.json"))) == 1


@pytest.mark.parametrize("cost", [None, "unknown", -1, float("nan"), True])
def test_call_given_unknown_saved_billing_expect_refresh_without_second_model_call(
    monkeypatch, tmp_path, cost
):
    adapter = PiTranslator(RoleSettings("pi", "openrouter/scripted", "default", retries=0))
    calls = []

    def request(self, prompt, schema):
        calls.append(prompt)
        return TransportReply('{"slots":[]}', {"cost": cost, "response_id": "test-id"}, "response")

    monkeypatch.setattr(PiTranslator, "request", request)
    batch = [JudgeBatch(1, '{"id":"1"}')]
    with (
        bind_run_control(RunControl(spend_cap=0.1)),
        pytest.raises(TranslatorError, match="spend_cap"),
    ):
        call_panel(adapter, batch, "labels", role="A", journal=tmp_path)
    monkeypatch.setattr(
        "norsk_lexicon.clients.llm.pi.transport.fetch_openrouter_usage",
        lambda usage: {**usage, "cost": 0.01, "cost_source": "openrouter"},
    )
    control = RunControl(spend_cap=0.1)
    with bind_run_control(control):
        reply = call_panel(adapter, batch, "labels", role="A", journal=tmp_path)
    assert len(calls) == 1
    assert json.loads(reply.receipt.usage)["cost"] == 0.01
    assert control.spent == 0.01
    with bind_run_control(RunControl(spend_cap=0.1)):
        assert call_panel(adapter, batch, "labels", role="A", journal=tmp_path) == reply
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["prompt", "schema", "model", "harness", "reasoning"])
def test_call_given_changed_sent_request_expect_new_call_with_matching_replay(
    monkeypatch, tmp_path, change
):
    adapter = ScriptedTranslator(["first", "second"])
    batch = [JudgeBatch(1, '{"id":"1"}')]
    first = call_panel(adapter, batch, "labels", role="judge", journal=tmp_path)
    assert call_panel(adapter, batch, "labels", role="judge", journal=tmp_path) == first
    if change == "prompt":
        batch = [JudgeBatch(1, '{"id":"1","samples":["new source"]}')]
    elif change == "schema":
        from norsk_lexicon.workflow.replay import build_panel_request

        request, schema, version, schema_version = build_panel_request(batch, "labels")
        monkeypatch.setattr(
            "norsk_lexicon.workflow.replay.build_panel_request",
            lambda *a, **kw: (
                request,
                {**schema, "description": "new schema"},
                version,
                schema_version,
            ),
        )
    else:
        adapter.settings = replace(
            adapter.settings,
            **{
                change: {"model": "openai-codex/other", "harness": "opencode", "reasoning": "high"}[
                    change
                ],
                **({"model": "openai/test"} if change == "harness" else {}),
            },
        )
    second = call_panel(adapter, batch, "labels", role="judge", journal=tmp_path)
    assert second.content == "second"
    assert call_panel(adapter, batch, "labels", role="judge", journal=tmp_path) == second
    assert len(adapter.calls) == 2
    assert len(list(tmp_path.glob("calls/*.json"))) == 2


@pytest.mark.parametrize("refresh_failed", [False, True])
@pytest.mark.parametrize("reported", [None, -1, True, "unknown"])
def test_replay_given_unresolved_billing_expect_stop_without_model_call(
    monkeypatch, tmp_path, reported, refresh_failed
):
    adapter = PiTranslator(RoleSettings("pi", "openrouter/scripted", "default", retries=0))
    calls = []

    def request(self, prompt, schema):
        calls.append(prompt)
        return TransportReply("{}", {"cost": reported}, "saved")

    monkeypatch.setattr(PiTranslator, "request", request)

    def refresh(usage):
        if refresh_failed:
            raise TranslatorError("pi_auth", "cannot read OpenRouter credentials")
        return dict(usage)

    monkeypatch.setattr("norsk_lexicon.clients.llm.pi.transport.fetch_openrouter_usage", refresh)
    for _ in range(2):
        with (
            bind_run_control(RunControl(spend_cap=0.1)),
            pytest.raises(TranslatorError, match="spend_cap"),
        ):
            call_panel(adapter, [JudgeBatch(1, "{}")], "labels", role="A", journal=tmp_path)
    assert len(calls) == 1
    saved = json.loads(next(tmp_path.glob("calls/*.json")).read_text())
    assert saved["content"] == "{}"


def test_call_given_auth_stop_expect_safe_failure_receipt_without_replay(tmp_path):
    adapter = ScriptedTranslator(
        [
            TranslatorError(
                "provider_auth",
                "pi provider entry openrouter: APIError 401: expired; run pi auth login",
            )
        ]
    )
    with pytest.raises(TranslatorError, match="provider_auth"):
        call_panel(adapter, [JudgeBatch(1, "{}")], "labels", role="A", journal=tmp_path)
    assert not list(tmp_path.glob("calls/*.json"))
    saved = json.loads(next(tmp_path.glob("errors/*.json")).read_text())
    usage = json.loads(saved["receipt"]["usage"])
    assert usage["error"] == "provider_auth"
    assert "401" in usage["detail"] and "auth login" in usage["detail"]
