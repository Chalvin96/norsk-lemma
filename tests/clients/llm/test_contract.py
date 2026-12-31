"""Every harness obeys the same panel-facing success and failure contract."""

import json
import subprocess

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError, TransportReply
from norsk_lexicon.clients.llm.registry import build_translator
from norsk_lexicon.domain.panel.judge import JudgeBatch
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.workflow.replay import call_panel
from tests.clients.llm.fakes import build_test_event_stream
from tests.workflow.support import ScriptedTranslator


@pytest.fixture(params=["pi", "opencode", "claude", "scripted"])
def harness_factory(request, monkeypatch, tmp_path):
    harness = request.param
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr("norsk_lexicon.workflow.replay.time.sleep", lambda _: None)

    def build(outcomes, *, retries=0):
        if harness == "scripted":
            return ScriptedTranslator(
                outcomes, settings=RoleSettings("pi", "openai-codex/test", "low", retries=retries)
            )
        script = iter(outcomes)

        def run(argv, **options):
            outcome = next(script)
            if isinstance(outcome, TranslatorError):
                if outcome.code == "cli_timeout":
                    raise subprocess.TimeoutExpired(argv, options["timeout"])
                event = build_quota_event(harness)
                return subprocess.CompletedProcess(argv, 1, json.dumps(event), "private diagnostic")
            raw = build_test_event_stream(harness, outcome)
            return subprocess.CompletedProcess(argv, 0, raw, "")

        monkeypatch.setattr(subprocess, "run", run)
        model = {"pi": "openai-codex/test", "claude": "anthropic/test"}.get(harness, "openai/test")
        return build_translator(RoleSettings(harness, model, "low", retries=retries))

    return build


def build_quota_event(harness):
    if harness == "claude":
        return {
            "type": "result",
            "is_error": True,
            "api_error_status": 429,
            "result": "You've hit your limit",
        }
    if harness == "pi":
        return {"type": "error", "error": "insufficient_quota"}
    return {"type": "error", "error": {"data": {"statusCode": 402}}}


def test_contract_given_success_expect_text_usage_and_role_settings(harness_factory):
    adapter = harness_factory(['{"slots":[]}'])
    reply = adapter.request("prompt", {"type": "object"})
    assert isinstance(reply, TransportReply)
    assert reply.content == '{"slots":[]}'
    assert isinstance(reply.usage, dict)
    assert isinstance(reply.raw_response, str)
    assert adapter.settings.reasoning == "low"


@pytest.mark.parametrize("code", ["cli_timeout", "provider_quota"])
def test_contract_given_failure_expect_safe_translator_error(harness_factory, code):
    adapter = harness_factory([TranslatorError(code)])
    with pytest.raises(TranslatorError) as caught:
        adapter.request("prompt", {})
    assert caught.value.code == code
    assert "private diagnostic" not in str(caught.value)


def test_contract_given_timeout_then_success_expect_retry_and_exact_replay(
    harness_factory, tmp_path
):
    adapter = harness_factory([TranslatorError("cli_timeout"), '{"slots":[]}'], retries=1)
    batch = [JudgeBatch(1, '{"id":"1"}')]
    first = call_panel(adapter, batch, "labels", role="A", journal=tmp_path)
    assert first.content == '{"slots":[]}'
    assert first.transport_error is None
    assert call_panel(adapter, batch, "labels", role="A", journal=tmp_path) == first
    assert len(list(tmp_path.glob("calls/*.json"))) == 1


def test_contract_given_quota_expect_immediate_stop_without_saved_call(harness_factory, tmp_path):
    adapter = harness_factory([TranslatorError("provider_quota")], retries=2)
    with pytest.raises(TranslatorError, match="provider_quota"):
        call_panel(adapter, [JudgeBatch(1, '{"id":"1"}')], "labels", role="A", journal=tmp_path)
    assert not list(tmp_path.glob("calls/*.json"))
