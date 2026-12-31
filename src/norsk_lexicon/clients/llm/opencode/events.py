from norsk_lexicon.clients.llm.base import (
    TranslatorError,
    load_jsonl_events,
)
from norsk_lexicon.clients.llm.provider_errors import raise_provider_error


def parse_opencode_events(stdout, *, returncode=0, provider="unknown"):
    try:
        return _parse_opencode_events(stdout, returncode=returncode, provider=provider)
    except (TypeError, KeyError, AttributeError):
        raise TranslatorError("opencode_invalid_json", "malformed event envelope") from None


def _parse_opencode_events(stdout, *, returncode=0, provider="unknown"):
    events = load_jsonl_events(stdout, "opencode_invalid_json")
    for event in events:
        if event.get("type") == "error":
            raise_provider_error(event.get("error", {}), harness="opencode", provider=provider)
        if event.get("type") in {"tool_use", "tool", "permission"}:
            raise TranslatorError("opencode_tool_use")
    if returncode:
        raise TranslatorError("opencode_exit", f"exit {returncode}")
    finishes = [event["part"] for event in events if event.get("type") == "step_finish"]
    if len(finishes) != 1 or finishes[0].get("reason") != "stop":
        raise TranslatorError("opencode_missing_final")
    content = "".join(
        event.get("part", {}).get("text", "") for event in events if event.get("type") == "text"
    )
    if not content.strip():
        raise TranslatorError("opencode_empty_response")
    part = finishes[0]
    return content, {
        "tokens": part.get("tokens", {}),
        "cost": part.get("cost"),
        "cost_source": "opencode",
    }
