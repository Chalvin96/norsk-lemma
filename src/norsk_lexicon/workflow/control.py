"""Shared run stops and response-reported spending for generation workers."""

import json
import math
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import BoundedSemaphore, RLock

from norsk_lexicon.clients.llm.base import TranslatorError

K_RUN_CONTROL = ContextVar("generation_control", default=None)


@dataclass
class RunControl:
    spend_cap: float | None = None
    spent: float = 0
    stopped: TranslatorError | None = None
    pending: dict = field(default_factory=dict)
    recorded: dict = field(default_factory=dict)
    lock: RLock = field(default_factory=RLock)
    provider_slots: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.spend_cap is not None and (
            not math.isfinite(self.spend_cap) or self.spend_cap <= 0
        ):
            raise ValueError("spend cap must be finite and greater than zero")

    def configure_providers(self, adapters):
        limits = {}
        for adapter in adapters:
            settings = adapter.settings
            if settings.max_concurrency is not None:
                provider = settings.model.split("/", 1)[0]
                limits[provider] = min(
                    limits.get(provider, settings.max_concurrency), settings.max_concurrency
                )
        self.provider_slots = {
            provider: BoundedSemaphore(limit) for provider, limit in limits.items()
        }

    @contextmanager
    def request_slot(self, settings):
        semaphore = self.provider_slots.get(settings.model.split("/", 1)[0])
        if semaphore is None:
            self.check()
            yield
            return
        while not semaphore.acquire(timeout=0.1):
            self.check()
        try:
            self.check()
            yield
        finally:
            semaphore.release()

    def check(self):
        with self.lock:
            if self.stopped is not None:
                raise self.stopped

    def stop(self, error):
        with self.lock:
            if self.stopped is None:
                self.stopped = error

    def record(self, receipt, key=None):
        if dict(receipt.settings).get("provider") != "openrouter":
            return
        key = key if key is not None else id(receipt)
        usage = json.loads(receipt.usage)
        with self.lock:
            cost = usage.get("cost")
            if is_valid_reported_cost(cost):
                self.pending.pop(key, None)
                self.spent += cost - self.recorded.get(key, 0)
                self.recorded[key] = cost
            else:
                estimate = usage.get("harness_cost")
                estimate = estimate.get("total") if isinstance(estimate, dict) else estimate
                if not is_valid_reported_cost(estimate):
                    self.stop(TranslatorError("spend_cap", "OpenRouter cost and estimate unknown"))
                else:
                    self.pending[key] = estimate
            total = self.spent + sum(self.pending.values())
            if self.spend_cap is not None and total >= self.spend_cap:
                self.stop(
                    TranslatorError(
                        "spend_cap",
                        f"OpenRouter spend plus pending estimates ${total:.6f} reached cap ${self.spend_cap:.6f}",
                    )
                )
            self.check()

    def finish(self):
        with self.lock:
            if self.pending:
                self.stop(
                    TranslatorError(
                        "spend_cap", "OpenRouter costs still unknown after final refresh"
                    )
                )
            self.check()


def is_valid_reported_cost(cost):
    return type(cost) in (int, float) and math.isfinite(cost) and cost >= 0


@contextmanager
def bind_run_control(control):
    token = K_RUN_CONTROL.set(control)
    try:
        yield
    finally:
        K_RUN_CONTROL.reset(token)


def get_run_control():
    return K_RUN_CONTROL.get()
