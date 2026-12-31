import json

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.clients.llm.provider_errors import raise_provider_error
from norsk_lexicon.formats.json import canonical

K_PROVIDER = "anthropic"
K_QUOTA_SIGNALS = frozenset(
    {
        "usage_limit_reached",
        "extra_usage_out_of_credits",
        "credits_required",
    }
)
K_QUOTA_PREFIX = "You've hit your limit"
K_AUTH_MESSAGE = "not logged in"


def parse_claude_result(stdout, *, returncode=0):
    try:
        return _parse_claude_result(stdout, returncode)
    except (TypeError, KeyError, AttributeError):
        raise TranslatorError("claude_invalid_json", "malformed result envelope") from None


def _parse_claude_result(stdout, returncode):
    try:
        result = json.loads(stdout)
    except ValueError:
        raise TranslatorError("claude_invalid_json", "malformed result") from None
    if not isinstance(result, dict) or result.get("type") != "result":
        raise TranslatorError("claude_invalid_json", "expected a result object")
    if type(result.get("is_error")) is not bool:
        raise TranslatorError("claude_invalid_json", "missing error status")
    if result["is_error"]:
        _raise_result_error(result)
    if returncode:
        raise TranslatorError("claude_exit", f"exit {returncode}")
    usage = result.get("usage")
    if not isinstance(usage, dict):
        raise TranslatorError("claude_invalid_json", "missing usage")
    _reject_tool_use(result, usage)
    content = _read_content(result)
    return content, {"usage": usage, "total_cost_usd": result.get("total_cost_usd")}


def _read_content(result):
    structured = result.get("structured_output")
    content = canonical(structured) if isinstance(structured, dict) else result.get("result")
    if not isinstance(content, str) or not content.strip():
        raise TranslatorError("claude_empty_response")
    return content


def _reject_tool_use(result, usage):
    server_tools = usage.get("server_tool_use", {})
    if not isinstance(server_tools, dict):
        raise TranslatorError("claude_invalid_json", "malformed tool usage")
    if result.get("permission_denials") or any(server_tools.values()):
        raise TranslatorError("claude_tool_use")


def _raise_result_error(result):
    status = result.get("api_error_status")
    message = result.get("result")
    message = message if isinstance(message, str) else ""
    signal = result.get("api_error", result.get("api_error_code"))
    if signal in K_QUOTA_SIGNALS or message.startswith(K_QUOTA_PREFIX):
        raise TranslatorError("provider_quota", f"claude provider entry {K_PROVIDER}: usage limit")
    if status is None and K_AUTH_MESSAGE in message.casefold():
        status = 401
    raise_provider_error(
        {"data": {"statusCode": status, "message": message, "code": signal}},
        harness="claude",
        provider=K_PROVIDER,
    )
