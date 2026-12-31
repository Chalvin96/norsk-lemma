from norsk_lexicon.clients.llm.base import (
    TranslatorError,
    load_jsonl_events,
)
from norsk_lexicon.clients.llm.provider_errors import raise_provider_error


def parse_pi_events(stdout, *, returncode=0, provider="unknown"):
    try:
        return _parse_pi_events(stdout, returncode=returncode, provider=provider)
    except (TypeError, KeyError, AttributeError):
        raise TranslatorError("pi_invalid_json", "malformed event envelope") from None


def _parse_pi_events(stdout, *, returncode=0, provider="unknown"):
    events = load_jsonl_events(stdout, "pi_invalid_json")
    for event in events:
        if event.get("type") in {"error", "agent_end", "message_end"}:
            _check_provider_error(event, provider)
    if returncode:
        raise TranslatorError("pi_exit", f"exit {returncode}")
    ends = [event for event in events if event.get("type") == "agent_end"]
    if not ends:
        raise TranslatorError("pi_missing_agent_end")
    messages = [m for m in ends[-1].get("messages", []) if m.get("role") == "assistant"]
    if not messages or messages[-1].get("stopReason") in {"error", "aborted"}:
        raise TranslatorError("pi_missing_final_assistant")
    final = messages[-1]
    content = "".join(
        part.get("text", "") for part in final.get("content", []) if part.get("type") == "text"
    )
    if not content.strip():
        raise TranslatorError("pi_empty_response")
    usage = final.get("usage", {})
    if not isinstance(usage, dict):
        raise TranslatorError("pi_invalid_usage")
    if final.get("responseId"):
        usage = {**usage, "response_id": final["responseId"]}
    return content, usage


def _check_provider_error(event, provider):
    messages = (
        event.get("messages", [])
        if event.get("type") == "agent_end"
        else [event.get("message", event)]
    )
    for message in messages:
        if message.get("role") not in {None, "assistant"}:
            continue
        if message.get("stopReason") not in {"error", "aborted"} and event.get("type") != "error":
            continue
        detail = message.get("errorMessage", event.get("error", ""))
        raise_provider_error(detail, harness="pi", provider=provider)
