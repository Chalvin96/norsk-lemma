"""Atomic call replay and exclusive generation runs."""

import json
import logging
import random
import time
from contextlib import nullcontext
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from threading import RLock
from weakref import WeakValueDictionary

from norsk_lexicon.clients.llm.base import (
    K_GENERATION_STOP_ERRORS,
    TranslatorError,
    parse_json_fence,
)
from norsk_lexicon.domain.english.receipts import Receipt, parse_receipt
from norsk_lexicon.domain.panel.judge import (
    K_JUDGE_SCHEMA_VERSION,
    K_JUDGE_VERSION,
    K_LITERAL_JUDGE_VERSION,
    build_judge_prompt,
    build_judge_schema,
    is_literal_row,
)
from norsk_lexicon.domain.panel.policy import (
    K_LABEL_VERSION,
    build_label_prompt,
    build_prompt,
    get_prompt_version,
)
from norsk_lexicon.domain.panel.request_format import K_REQUEST_FORMAT_VERSION
from norsk_lexicon.domain.panel.roles import build_role_identity
from norsk_lexicon.formats.json import canonical, digest, hash_text
from norsk_lexicon.formats.panel import K_SCHEMA_VERSION, response_schema
from norsk_lexicon.workflow.control import (
    bind_run_control,
    get_run_control,
    is_valid_reported_cost,
)
from norsk_lexicon.workspace.journal import write_json

K_RATE_LIMIT_BACKOFF_BASE = 10
K_RATE_LIMIT_BACKOFF_CAP = 120
K_LOGGER = logging.getLogger(__name__)


def call_path(journal, name, request, schema, prompt_version, schema_version):
    identity = digest([request, schema, prompt_version, schema_version])
    return Path(journal) / "calls" / f"{name}-{identity}.json" if journal else None


def call_with_replay(
    adapter, batch, _task, *, request, schema, prompt_version, schema_version, journal, name
):
    path = call_path(journal, name, request, schema, prompt_version, schema_version)
    key = (
        str(path) if path else f"{name}-{digest([request, schema, prompt_version, schema_version])}"
    )
    with K_CALL_LOCK_GUARD:
        lock = K_CALL_LOCKS.setdefault(key, RLock())
    with lock:
        return _request_or_replay(
            adapter, batch, request, schema, prompt_version, schema_version, path
        )


def build_call_name(adapter, role):
    return role + "-" + digest([build_role_identity(adapter.settings), K_REQUEST_FORMAT_VERSION])


def request_transport(adapter, request, schema, *, sleep=None, jitter=None):
    sleep = sleep if sleep is not None else time.sleep
    jitter = jitter if jitter is not None else lambda: random.uniform(0.5, 1.0)
    retries = {"provider_rate_limit": 0, "transport": 0}
    while True:
        control = get_run_control()
        if control:
            control.check()
        try:
            with control.request_slot(adapter.settings) if control else nullcontext():
                return adapter.request(request, schema)
        except TranslatorError as exc:
            rate_limit = exc.code == "provider_rate_limit"
            key = "provider_rate_limit" if rate_limit else "transport"
            limit = adapter.settings.rate_limit_retries if rate_limit else adapter.settings.retries
            if exc.code in K_GENERATION_STOP_ERRORS or retries[key] >= limit:
                raise
            delay = (
                min(K_RATE_LIMIT_BACKOFF_CAP, K_RATE_LIMIT_BACKOFF_BASE * 2 ** retries[key])
                * jitter()
                if rate_limit
                else 2 ** retries[key]
            )
            retries[key] += 1
            K_LOGGER.warning(
                "%s retry %s/%s for %s in %.2fs",
                exc.code,
                retries[key],
                limit,
                adapter.settings.model,
                delay,
            )
        sleep(delay)


def call_panel(adapter, batch, task, *, role, journal, only=None, errors=None, policy=None):
    request, schema, prompt_version, schema_version = build_panel_request(
        batch, task, only=only, errors=errors, policy=policy, reasons=adapter.settings.reasons
    )
    return call_with_replay(
        adapter,
        batch,
        task,
        request=request,
        schema=schema,
        prompt_version=prompt_version,
        schema_version=schema_version,
        journal=journal,
        name=build_call_name(adapter, role),
    )


def build_panel_request(batch, task, *, only=None, errors=None, policy=None, reasons="all"):
    if task == "judge":
        literal = any(is_literal_row(json.loads(p.json)) for p in batch)
        return (
            build_judge_prompt(batch, policy, only, errors, reasons=reasons),
            build_judge_schema(literal=literal, reasons=reasons),
            "judge-" + (K_LITERAL_JUDGE_VERSION if literal else K_JUDGE_VERSION),
            "judge-" + K_JUDGE_SCHEMA_VERSION,
        )
    if task == "labels":
        return (
            build_label_prompt(batch, only, errors),
            response_schema("body"),
            "label-" + K_LABEL_VERSION,
            K_SCHEMA_VERSION,
        )
    if task not in {"body", "headword"}:
        raise ValueError("unknown panel task")
    return (
        build_prompt(batch, task, only, errors),
        response_schema(task),
        get_prompt_version(task),
        K_SCHEMA_VERSION,
    )


def refresh_replay_billing(adapter, reply, path):
    usage = json.loads(reply.receipt.usage)
    try:
        refreshed = getattr(adapter, "refresh_usage", lambda _: None)(usage)
    except TranslatorError:
        refreshed = usage
    if refreshed is None:
        return reply
    receipt = replace(reply.receipt, usage=canonical(refreshed))
    reply = replace(reply, receipt=receipt)
    write_json(path, {**asdict(reply), "request_hash": receipt.request_hash})
    control = get_run_control()
    if control:
        control.record(receipt, str(path) if path else None)
    return reply


def load_call(path, request):
    try:
        saved = json.loads(path.read_text())
        receipt = parse_receipt(saved["receipt"])
        expected = hash_text(request)
        if (
            saved["request_hash"] != expected
            or receipt.request_hash != expected
            or saved["raw_request"] != request
        ):
            return None
        return Reply(saved["content"], receipt, saved["raw_request"], saved["raw_response"])
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ValueError(f"invalid saved call {path}: {exc}") from exc


def _request_or_replay(adapter, batch, request, schema, prompt_version, schema_version, path):
    if path and path.exists():
        reply = load_call(path, request)
        if reply is not None:
            return refresh_replay_billing(adapter, reply, path)
    control = get_run_control()
    if control:
        control.check()
    failure = None
    try:
        transported = request_transport(adapter, request, schema)
    except TranslatorError as exc:
        transported, failure = None, exc
    reply = _build_reply(
        adapter, batch, request, prompt_version, schema_version, transported, failure
    )
    if failure:
        if path:
            write_json(path.parent.parent / "errors" / path.name, asdict(reply))
        if control:
            control.stop(failure)
        raise failure
    if path:
        write_json(path, {**asdict(reply), "request_hash": hash_text(request)})
    if control:
        control.record(reply.receipt, str(path) if path else None)
    return reply


def _build_reply(adapter, batch, request, prompt_version, schema_version, transported, failure):
    error = failure.code if failure else None
    content = parse_json_fence(transported.content) if transported else ""
    raw = transported.raw_response if transported else error
    usage = transported.usage if transported else {"error": error, "detail": failure.detail}
    settings = adapter.settings
    receipt = Receipt(
        settings.model,
        tuple((key, str(value)) for key, value in asdict(settings).items() if key != "model")
        + (("provider", settings.model.split("/", 1)[0]),),
        tuple(p.article_id for p in batch),
        hash_text(request),
        hash_text(raw),
        canonical(usage),
        prompt_version,
        schema_version,
    )
    return Reply(content, receipt, request, raw, transport_error=error)


K_CALL_LOCKS: WeakValueDictionary[str, RLock] = WeakValueDictionary()


K_CALL_LOCK_GUARD = RLock()


@dataclass(frozen=True)
class Reply:
    content: str
    receipt: Receipt
    raw_request: str = ""
    raw_response: str = ""
    transport_error: str | None = None

    def __post_init__(self):
        if not all(isinstance(v, str) for v in (self.content, self.raw_request, self.raw_response)):
            raise ValueError("reply content and raw strings must be strings")


def refresh_run_billing(journal, adapters, results, control):
    """Settle delayed billing without repeating paid model requests."""
    by_settings = {adapter.settings: adapter for adapter in adapters}
    refreshed = {}
    with bind_run_control(control):
        for path in (Path(journal) / "calls").glob("*.json"):
            saved = json.loads(path.read_text())
            receipt = parse_receipt(saved["receipt"])
            if dict(receipt.settings).get("provider") != "openrouter":
                continue
            if is_valid_reported_cost(json.loads(receipt.usage).get("cost")):
                continue
            adapter = next(
                (
                    a
                    for settings, a in by_settings.items()
                    if settings.model == receipt.model
                    and all(
                        str(value) == dict(receipt.settings).get(key)
                        for key, value in asdict(settings).items()
                        if key != "model"
                    )
                ),
                None,
            )
            if adapter is None:
                continue
            reply = Reply(saved["content"], receipt, saved["raw_request"], saved["raw_response"])
            updated = refresh_replay_billing(adapter, reply, path)
            refreshed[receipt] = updated.receipt
    for path in (Path(journal) / "audit").glob("*.json"):
        saved = json.loads(path.read_text())
        receipts = [parse_receipt(r) for r in saved["receipts"]]
        if any(r in refreshed for r in receipts):
            saved["receipts"] = [asdict(refreshed.get(r, r)) for r in receipts]
            write_json(path, saved)
    control.finish()
    return [
        replace(result, receipts=tuple(refreshed.get(r, r) for r in result.receipts))
        for result in results
    ]
