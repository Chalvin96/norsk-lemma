"""Provider failures retain safe, actionable diagnostics."""

import json

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.clients.llm.opencode.events import parse_opencode_events
from norsk_lexicon.clients.llm.pi.events import parse_pi_events


@pytest.mark.parametrize("parser", [parse_opencode_events, parse_pi_events])
@pytest.mark.parametrize("status", [401, 403, 500])
def test_provider_error_given_structured_failure_expect_safe_detail(parser, status):
    event = {
        "type": "error",
        "error": {
            "name": "APIError",
            "data": {
                "statusCode": status,
                "message": "This API key has expired. Authorization: Bearer test-private-value",
                "headers": {"secret": "test-private-header"},
                "body": "test-private-body",
            },
        },
    }
    with pytest.raises(TranslatorError) as caught:
        parser(json.dumps(event))
    assert caught.value.code == (
        "provider_auth" if status in {401, 403} else parser.__name__[6:-7] + "_error"
    )
    detail = str(caught.value)
    assert "APIError" in detail and str(status) in detail and "expired" in detail
    assert "test-private" not in detail
    assert len(detail) < 700


def test_pi_given_assistant_auth_message_expect_stop():
    event = {
        "type": "message_end",
        "message": {
            "role": "assistant",
            "stopReason": "error",
            "errorMessage": "401 This API key has expired",
        },
    }
    with pytest.raises(TranslatorError, match="provider_auth.*expired"):
        parse_pi_events(json.dumps(event))


@pytest.mark.parametrize(
    "message",
    [
        "Unauthorized",
        "Forbidden",
        "Invalid API key",
        "API key not found",
        "Encountered invalidated oauth token for user, failing request",
        "OAuth token has expired",
    ],
)
def test_pi_given_plain_auth_failure_expect_auth_stop(message):
    event = {
        "type": "agent_end",
        "messages": [{"role": "assistant", "stopReason": "error", "errorMessage": message}],
    }
    with pytest.raises(TranslatorError, match="provider_auth"):
        parse_pi_events(json.dumps(event))


def test_opencode_given_long_message_expect_bounded_redacted_detail():
    event = {
        "type": "error",
        "error": {
            "name": "APIError",
            "data": {"message": "Failed sk-test-private-value " + "x" * 1000},
        },
    }
    with pytest.raises(TranslatorError) as caught:
        parse_opencode_events(json.dumps(event))
    assert "sk-test-private-value" not in str(caught.value)
    assert len(caught.value.detail) < 450


@pytest.mark.parametrize("parser", [parse_opencode_events, parse_pi_events])
@pytest.mark.parametrize(
    "error",
    [
        {
            "statusCode": 429,
            "message": "You exceeded your current quota, please check your plan and billing details",
        },
        {"statusCode": 429, "code": "insufficient_quota", "message": "Request failed"},
        {"statusCode": 429, "type": "insufficient_quota", "message": "Request failed"},
        {"statusCode": 429, "message": "Quota reached, too many requests"},
    ],
)
def test_provider_error_given_quota_with_429_expect_immediate_quota_stop(parser, error):
    with pytest.raises(TranslatorError, match="provider_quota"):
        parser(json.dumps({"type": "error", "error": {"data": error}}))


@pytest.mark.parametrize("parser", [parse_opencode_events, parse_pi_events])
def test_provider_error_given_http429_without_message_expect_rate_limit(parser):
    with pytest.raises(TranslatorError, match="provider_rate_limit"):
        parser(json.dumps({"type": "error", "error": {"data": {"statusCode": 429}}}))


@pytest.mark.parametrize("signal", ["rate_limit_exceeded", "RateLimitError", "rate_limit_error"])
def test_provider_error_given_structured_rate_limit_signal_expect_rate_limit(signal):
    with pytest.raises(TranslatorError, match="provider_rate_limit"):
        parse_opencode_events(
            json.dumps(
                {"type": "error", "error": {"name": signal, "data": {"message": "Request failed"}}}
            )
        )
