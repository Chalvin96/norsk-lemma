"""Generation ordering, replay and shared spending across concurrent jobs."""

import json
from dataclasses import dataclass, field, replace
from threading import Barrier

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError, TransportReply
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.formats.json import canonical
from norsk_lexicon.workflow.run import run_generation
from tests.workflow.test_generation import GOOD, boson


@dataclass
class Adapter:
    barrier: Barrier | None = None
    cost: float = 0
    calls: list = field(default_factory=list)
    settings: RoleSettings = RoleSettings("pi", "openrouter/scripted", "default", retries=0)

    def request(self, prompt, schema):
        if "\nRows: " in prompt:
            grouped = json.loads(prompt.split("\nRows: ")[1].split("\nErrors: ")[0])
            rows = [row for article in grouped["articles"] for row in article["rows"]]
            content = {
                "rows": [
                    {
                        "id": row["id"],
                        "choice": "x",
                        "severity": {"x": "correct", "y": "correct"},
                        "reason": "faithful",
                    }
                    for row in rows
                ]
            }
            membership = tuple(
                article["context"].get("article_id") for article in grouped["articles"]
            )
            task = "judge"
        else:
            packets = json.loads(prompt.split("\nPackets: ")[1].split("\nErrors: ")[0])
            content = {
                "slots": [
                    {"id": slot["id"], "en": GOOD, "reason": None}
                    for p in packets
                    for slot in p["slots"]
                ]
            }
            membership = tuple(p["article_id"] for p in packets)
            task = "body"
        self.calls.append((membership, task))
        if self.barrier:
            self.barrier.wait(timeout=5)
        raw = canonical(content)
        return TransportReply(raw, {"cost": self.cost}, raw)


def build_packets():
    packets = []
    for aid in (1, 2, 3, 4):
        raw = boson()
        raw["article_id"] = aid
        packets.append(replace(build_packet(raw, lambda aid: None), headwords=()))
    return packets


def run_jobs(path, adapters, **options):
    return run_generation(
        build_packets(),
        EnglishStore({}),
        translators=adapters[:2],
        judge=adapters[2],
        journal=path,
        body_slots=1,
        headwords=1,
        grade_all=True,
        **options,
    )


def test_generation_given_parallel_roles_expect_ordered_results_and_identical_replay(tmp_path):
    sequential = run_jobs(tmp_path / "serial", [Adapter() for _ in range(3)], workers=1)
    adapters = [Adapter(Barrier(2)) for _ in range(3)]
    parallel = run_jobs(tmp_path / "parallel", adapters, workers=2)
    assert parallel == sequential
    for directory in ("audit", "calls"):
        serial_files = {
            p.name: p.read_bytes() for p in (tmp_path / "serial" / directory).glob("*.json")
        }
        parallel_files = {
            p.name: p.read_bytes() for p in (tmp_path / "parallel" / directory).glob("*.json")
        }
        assert parallel_files == serial_files
    assert all(len(a.calls) == 4 for a in adapters)
    records = [json.loads(p.read_text()) for p in (tmp_path / "parallel/audit").glob("*.json")]
    assert len({r["sequence"] for r in records}) == 4
    empty = [Adapter() for _ in range(3)]
    assert run_jobs(tmp_path / "parallel", empty, workers=3) == parallel
    assert all(not a.calls for a in empty)


def test_generation_given_spend_cap_expect_saved_response_and_zero_cost_replay(tmp_path):
    adapters = [Adapter(cost=0.006), Adapter(cost=0.006), Adapter()]
    with pytest.raises(TranslatorError, match="spend_cap"):
        run_jobs(tmp_path, adapters, workers=1, spend_cap=0.01)
    assert sum(len(a.calls) for a in adapters) == 2
    assert len(list((tmp_path / "calls").glob("*.json"))) == 2
    resumed = [Adapter() for _ in range(3)]
    result = run_jobs(tmp_path, resumed, workers=1, spend_cap=0.001)
    assert result[0].values
    assert resumed[0].calls[0][0] == (2,)
    assert resumed[1].calls[0][0] == (2,)


@pytest.mark.parametrize(
    "options",
    [{"workers": 0}, {"spend_cap": 0}, {"spend_cap": float("nan")}, {"spend_cap": float("inf")}],
)
def test_generation_given_invalid_limits_expect_no_calls(tmp_path, options):
    adapters = [Adapter() for _ in range(3)]
    with pytest.raises(ValueError):
        run_jobs(tmp_path, adapters, **options)
    assert all(not a.calls for a in adapters)


def test_generation_given_concurrent_cap_stop_expect_inflight_calls_saved_and_no_later_roles(
    tmp_path,
):
    adapters = [Adapter(Barrier(2), cost=0.02), Adapter(), Adapter()]
    with pytest.raises(TranslatorError, match="spend_cap"):
        run_jobs(tmp_path, adapters, workers=2, spend_cap=0.01)
    assert len(adapters[0].calls) == 2
    assert not adapters[1].calls and not adapters[2].calls
    assert len(list((tmp_path / "calls").glob("*.json"))) == 2


@pytest.mark.parametrize("settled", [True, False])
def test_generation_given_pending_billing_expect_continue_then_refresh(
    monkeypatch, tmp_path, settled
):
    original = Adapter.request
    refreshes = []

    def request(self, prompt, schema):
        reply = original(self, prompt, schema)
        return replace(reply, usage={"cost": None, "harness_cost": {"total": 0.001}})

    def refresh(self, usage):
        refreshes.append(usage)
        return {**usage, "cost": 0.002 if settled else None}

    monkeypatch.setattr(Adapter, "request", request)
    monkeypatch.setattr(Adapter, "refresh_usage", refresh, raising=False)
    adapters = [Adapter() for _ in range(3)]
    if settled:
        results = run_jobs(tmp_path, adapters, workers=1, spend_cap=0.1)
        assert all(
            json.loads(r.usage)["cost"] == 0.002 for result in results for r in result.receipts
        )
    else:
        with pytest.raises(TranslatorError, match="spend_cap.*unknown"):
            run_jobs(tmp_path, adapters, workers=1, spend_cap=0.1)
    assert sum(len(a.calls) for a in adapters) == 12
    assert len(refreshes) == 12
    saved = [json.loads(p.read_text()) for p in tmp_path.glob("calls/*.json")]
    assert len(saved) == 12
    assert all(
        json.loads(r["receipt"]["usage"])["cost"] == (0.002 if settled else None) for r in saved
    )


def test_generation_given_auth_failure_expect_no_retry_or_judge(monkeypatch, tmp_path):
    adapters = [Adapter() for _ in range(3)]
    adapters[0].settings = replace(adapters[0].settings, retries=3)
    calls = []

    def request(self, prompt, schema):
        calls.append(prompt)
        raise TranslatorError("provider_auth", "APIError 401 expired")

    monkeypatch.setattr(Adapter, "request", request)
    with pytest.raises(TranslatorError, match="provider_auth"):
        run_jobs(tmp_path, adapters, workers=1)
    assert len(calls) == 1


def test_generation_given_persistent_rate_limit_expect_stop_and_replay_on_resume(
    monkeypatch, tmp_path
):
    tmp_path = tmp_path / "generated"
    monkeypatch.setattr("norsk_lexicon.workflow.replay.time.sleep", lambda _: None)
    original = Adapter.request
    calls = []

    def request(self, prompt, schema):
        if "\nRows: " in prompt:
            calls.append(prompt)
            raise TranslatorError("provider_rate_limit")
        return original(self, prompt, schema)

    adapters = [Adapter() for _ in range(3)]
    monkeypatch.setattr(Adapter, "request", request)
    with pytest.raises(TranslatorError, match="provider_rate_limit"):
        run_jobs(tmp_path, adapters, workers=2)
    assert 6 <= len(calls) <= 12
    assert not list(tmp_path.glob("audit/*.json"))
    assert not list(tmp_path.parent.glob("*.jsonl"))
    assert list(tmp_path.glob("calls/*.json"))
    assert not list(tmp_path.glob("calls/judge-*.json"))
    monkeypatch.setattr(Adapter, "request", original)
    resumed = [Adapter() for _ in range(3)]
    result = run_jobs(tmp_path, resumed, workers=2)
    assert all(value.text for batch in result for value in batch.values.values())
    assert all(row["kind"] != "pending" for batch in result for row in batch.decisions.values())
    assert len(resumed[0].calls) < 4
    assert len(resumed[1].calls) < 4
