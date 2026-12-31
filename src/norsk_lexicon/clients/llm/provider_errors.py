"""Bounded diagnostics from provider error fields, never response envelopes."""

import re

from norsk_lexicon.clients.llm.base import K_USAGE_LIMIT_ERRORS, TranslatorError


def build_safe_provider_message(message):
    if not isinstance(message, str):
        return ""
    # Providers sometimes append request headers or bodies to their message.
    message = re.split(
        r"(?i)\b(?:authorization|headers?|body|request|response)[\"']?\s*[:=]", message
    )[0]
    message = re.sub(
        r"(?i)\b(?:bearer\s+\S+|sk-[\w-]+|(?:api[_ -]?key|token|secret)\s*[:=]\s*\S+)",
        "[redacted]",
        message,
    )
    message = re.sub(r"[A-Za-z0-9_+/=.-]{24,}", "[redacted]", message)
    return " ".join(message.split())[:300]


def raise_provider_error(error, *, harness, provider):
    structured = error if isinstance(error, dict) else {}
    data = structured.get("data", structured)
    if not isinstance(data, dict):
        raise TranslatorError(harness + "_invalid_json", "malformed provider error")
    message = data.get("message", "") if structured else error
    message = build_safe_provider_message(message)
    status = data.get("statusCode", data.get("status", data.get("code")))
    status = str(status) if isinstance(status, (int, str)) else ""
    status = status if re.fullmatch(r"[1-5][0-9]{2}", status) else ""
    name = structured.get("name", "")
    name = (
        name
        if isinstance(name, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name)
        else "ProviderError"
    )
    signals = " ".join(
        value
        for value in (message, name, data.get("code"), data.get("type"))
        if isinstance(value, str)
    ).casefold()
    quota = (
        status == "402"
        or any(token in signals for token in K_USAGE_LIMIT_ERRORS)
        or bool(
            re.search(
                r"\b(?:exceeded|exhausted|insufficient|out of|no remaining)\b.{0,40}\b(?:quota|credits)\b|\bquota\b.{0,40}\b(?:reached|exceeded|exhausted)\b",
                signals,
            )
        )
    )
    auth = (
        status in {"401", "403"}
        or not status
        and bool(
            re.search(
                r"\b(?:401|403|unauthorized|forbidden)\b|\b(?:invalid|expired|missing) api key\b|\b(?:api key|authentication|oauth token)\b.*\b(?:expired|invalid|required|failed|not found)\b"
                r"|\b(?:invalidated|invalid|expired|revoked) oauth token\b",
                message,
                re.I,
            )
        )
    )
    rate_limit = status == "429" or bool(
        re.search(
            r"\b429\b|\brate[ _-]?limit(?:ed|ing|[ _-]?(?:error|exceeded|reached))?\b|\btoo many requests\b",
            signals,
            re.I,
        )
    )
    code = (
        "provider_auth"
        if auth
        else "provider_quota"
        if quota
        else "provider_rate_limit"
        if rate_limit
        else harness + "_error"
    )
    detail = f"{harness} provider entry {provider}: {name} {status}: {message}"
    if auth:
        detail += f"; run `{harness} auth login` for {provider}"
    raise TranslatorError(code, detail)
