"""Provider failures must never become dictionary decisions."""

import json

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.clients.llm.claude.events import parse_claude_result
from norsk_lexicon.clients.llm.opencode.events import parse_opencode_events
from norsk_lexicon.clients.llm.pi.events import parse_pi_events
from norsk_lexicon.workflow.replay import request_transport
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate
from tests.workflow.test_generation import GOOD, packet, reply
from tests.workflow.test_pair_generation import make_verdict


@pytest.mark.parametrize("harness", ["pi", "opencode", "claude"])
@pytest.mark.parametrize(
    "message,code",
    [
        ('429: {"code":"1302","message":"Rate limit reached for requests"}', "provider_rate_limit"),
        ("Too many requests", "provider_rate_limit"),
        ("rate_limit_error", "provider_rate_limit"),
        ("429 insufficient_quota", "provider_quota"),
        ("429 usage limit reached", "provider_quota"),
    ],
)
def test_events_given_provider_failure_expect_distinct_code(harness, message, code):
    if harness == "pi":
        event = {
            "type": "message_end",
            "message": {"role": "assistant", "stopReason": "error", "errorMessage": message},
        }
        parser = parse_pi_events
    elif harness == "opencode":
        event = {"type": "error", "error": {"data": {"message": message}}}
        parser = parse_opencode_events
    else:
        event = {"type": "result", "is_error": True, "result": message}
        parser = parse_claude_result
    with pytest.raises(TranslatorError) as caught:
        parser(json.dumps(event))
    assert caught.value.code == code


def test_transport_given_rate_limits_expect_capped_injected_backoff():
    failure = TranslatorError("provider_rate_limit")
    adapter = ScriptedTranslator([failure] * 5 + ["success"])
    waits = []
    result = request_transport(adapter, "request", {}, sleep=waits.append, jitter=lambda: 1)
    assert result.content
    assert len(adapter.calls) == 6
    assert waits == [10, 20, 40, 80, 120]


@pytest.mark.parametrize("role", ["translator", "judge"])
@pytest.mark.parametrize("persistent", [False, True])
def test_generation_given_rate_limit_expect_decision_or_stop_without_pending(
    monkeypatch, tmp_path, role, persistent
):
    monkeypatch.setattr("norsk_lexicon.workflow.replay.time.sleep", lambda _: None)
    error = TranslatorError("provider_rate_limit", "Too many requests")
    a = ScriptedTranslator([reply(GOOD)])
    b = ScriptedTranslator([reply(GOOD.replace("part of", "portion of"))])
    judge = ScriptedJudge([make_verdict])
    failing = a if role == "translator" else judge
    failing.script = [error] * (6 if persistent else 1) + ([] if persistent else failing.script)
    options = dict(translators=(a, b), judge=judge, journal=tmp_path / "generated")
    if persistent:
        with pytest.raises(TranslatorError, match="provider_rate_limit"):
            generate([packet()], "body", **options)
        assert not list(tmp_path.glob("generated/audit/*.json"))
        assert not list(tmp_path.glob("*.jsonl"))
        empty = ScriptedTranslator([])
        options["translators"] = (
            (ScriptedTranslator([reply(GOOD)]), b) if role == "translator" else (empty, empty)
        )
        options["judge"] = ScriptedJudge([make_verdict])
        result = generate([packet()], "body", **options)
    else:
        result = generate([packet()], "body", **options)
    assert all(value.text for value in result.values.values())
    assert all(row["kind"] != "pending" for row in result.decisions.values())


@pytest.mark.parametrize("code", ["cli_timeout", "pi_error", "provider_quota"])
def test_generation_given_exhausted_failure_expect_stop_without_pending(tmp_path, code):
    adapter = ScriptedTranslator([TranslatorError(code)])
    with pytest.raises(TranslatorError, match=code):
        generate(
            [packet()],
            "body",
            translators=(adapter, ScriptedTranslator([])),
            judge=ScriptedJudge([]),
            journal=tmp_path / "generated",
        )
    assert not list(tmp_path.glob("generated/audit/*.json"))
    assert len(adapter.calls) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_concurrency", 0),
        ("max_concurrency", True),
        ("rate_limit_retries", 6),
        ("rate_limit_retries", -1),
    ],
)
def test_role_given_invalid_retry_controls_expect_error(field, value):
    from norsk_lexicon.domain.panel.roles import RoleSettings

    with pytest.raises(ValueError, match=field):
        RoleSettings("pi", "zai/test", "default", **{field: value})


def test_transport_given_shared_provider_cap_expect_serial_calls_and_release():
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    from threading import Event

    from norsk_lexicon.clients.llm.base import TransportReply
    from norsk_lexicon.workflow.control import RunControl, bind_run_control

    entered, release, waiting = Event(), Event(), Event()
    first = ScriptedTranslator([])
    second = ScriptedTranslator([])
    first.settings = replace(first.settings, max_concurrency=1)
    second.settings = replace(second.settings, harness="opencode", max_concurrency=2)
    control = RunControl()
    control.configure_providers((first, second))

    def hold(prompt):
        entered.set()
        assert release.wait(timeout=5)
        return "first"

    first.responses = [hold]
    second.responses = ["second", "released"]

    def request(adapter):
        with bind_run_control(control):
            waiting.set()
            return request_transport(adapter, "request", {})

    with ThreadPoolExecutor(max_workers=2) as pool:
        active = pool.submit(request, first)
        assert entered.wait(timeout=5)
        assert not control.provider_slots["openai-codex"].acquire(blocking=False)
        waiting.clear()
        queued = pool.submit(request, second)
        assert waiting.wait(timeout=5)
        assert not second.calls
        release.set()
        assert active.result(timeout=5) == TransportReply("first", {}, "first")
        assert queued.result(timeout=5).content == "second"
    assert request(second).content == "released"


@pytest.mark.parametrize("code", ["provider_quota", "provider_auth"])
def test_transport_given_terminal_error_and_retries_expect_no_wait(code):
    from dataclasses import replace

    adapter = ScriptedTranslator([TranslatorError(code)])
    adapter.settings = replace(adapter.settings, retries=5)
    waits = []
    with pytest.raises(TranslatorError, match=code):
        request_transport(adapter, "request", {}, sleep=waits.append)
    assert len(adapter.calls) == 1
    assert waits == []


@pytest.mark.parametrize("retries", [0, 2])
def test_transport_given_configured_rate_retries_expect_bounded_attempts(retries):
    from dataclasses import replace

    adapter = ScriptedTranslator([TranslatorError("provider_rate_limit")] * (retries + 1))
    adapter.settings = replace(adapter.settings, rate_limit_retries=retries)
    waits = []
    with pytest.raises(TranslatorError, match="provider_rate_limit"):
        request_transport(adapter, "request", {}, sleep=waits.append, jitter=lambda: 0.5)
    assert len(adapter.calls) == retries + 1
    assert waits == ([] if retries == 0 else [5, 10])
