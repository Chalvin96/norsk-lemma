"""Provider billing may become visible after the response finishes."""

from types import SimpleNamespace

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.clients.llm.pi.openrouter import (
    fetch_openrouter_usage,
    load_openrouter_credential,
)


def test_usage_given_delayed_billing_expect_reported_cost_and_reasoning(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-placeholder")
    calls = []
    sleeps = []

    def fetch(url, **options):
        calls.append(options)
        data = {"data": {"total_cost": 0.0001, "native_tokens_reasoning": 17}}
        return SimpleNamespace(status_code=404 if len(calls) < 4 else 200, json=lambda: data)

    monkeypatch.setattr("norsk_lexicon.clients.llm.pi.openrouter.requests.get", fetch)
    monkeypatch.setattr("norsk_lexicon.clients.llm.pi.openrouter.time.sleep", sleeps.append)
    result = fetch_openrouter_usage({"response_id": "test-id", "cost": {"total": 1}}, tmp_path)
    assert result["cost"] == 0.0001
    assert result["reasoning"] == 17
    assert result["cost_source"] == "openrouter"
    assert len(calls) == 4
    assert all(call["timeout"] == 30 for call in calls)


def test_usage_given_missing_billing_expect_unknown_cost_after_bounded_polling(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-placeholder")
    calls = []

    def fetch(url, **options):
        calls.append(options)
        return SimpleNamespace(status_code=404, json=lambda: {})

    monkeypatch.setattr("norsk_lexicon.clients.llm.pi.openrouter.requests.get", fetch)
    monkeypatch.setattr("norsk_lexicon.clients.llm.pi.openrouter.time.sleep", lambda _: None)
    sleeps = []
    monkeypatch.setattr("norsk_lexicon.clients.llm.pi.openrouter.time.sleep", sleeps.append)
    result = fetch_openrouter_usage({"response_id": "test-id"}, tmp_path)
    assert result["cost"] is None
    assert sum(sleeps) <= 180
    assert sum(sleeps) >= 150


def test_usage_given_billing_visible_after_minutes_expect_reported_cost(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-placeholder")
    waited = []

    def fetch(url, **options):
        data = {"data": {"total_cost": 0.0004}}
        return SimpleNamespace(status_code=200 if sum(waited) >= 120 else 404, json=lambda: data)

    monkeypatch.setattr("norsk_lexicon.clients.llm.pi.openrouter.requests.get", fetch)
    monkeypatch.setattr("norsk_lexicon.clients.llm.pi.openrouter.time.sleep", waited.append)
    result = fetch_openrouter_usage({"response_id": "test-id"}, tmp_path)
    assert result["cost"] == 0.0004


@pytest.mark.parametrize(
    "raw",
    [
        "{",
        "[]",
        '{"openrouter": null}',
        '{"openrouter": []}',
        '{"openrouter": {"key": 42}}',
        '{"openrouter": {"access": []}}',
    ],
)
def test_credential_given_malformed_auth_expect_safe_error(tmp_path, raw):
    (tmp_path / "auth.json").write_text(raw)
    with pytest.raises(TranslatorError, match="cannot read OpenRouter credentials"):
        load_openrouter_credential(tmp_path)


def test_request_given_billing_failure_expect_paid_reply_preserved(monkeypatch, tmp_path):
    import subprocess

    from norsk_lexicon.clients.llm.pi.transport import PiTranslator
    from norsk_lexicon.domain.panel.roles import RoleSettings
    from tests.clients.llm.fakes import build_test_event_stream

    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    raw = build_test_event_stream("pi", "paid reply")
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: subprocess.CompletedProcess([], 0, raw, "")
    )

    def fail(usage):
        raise TranslatorError("pi_auth", "cannot read OpenRouter credentials")

    monkeypatch.setattr("norsk_lexicon.clients.llm.pi.transport.fetch_openrouter_usage", fail)
    adapter = PiTranslator(RoleSettings("pi", "openrouter/test", "default"))
    assert adapter.request("request", {}).content == "paid reply"
