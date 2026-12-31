"""Canned transports and fixture preparation for offline generation tests."""

import json
from dataclasses import dataclass, field

from norsk_lexicon.clients.llm.base import TransportReply
from norsk_lexicon.domain.panel.request_format import build_row_aliases, build_slot_aliases
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.formats.json import canonical


@dataclass
class ScriptedTranslator:
    responses: list
    calls: list = field(default_factory=list, compare=False)
    settings: RoleSettings = RoleSettings("pi", "openai-codex/scripted", "low", retries=0)

    def __post_init__(self):
        self.script = list(self.responses)

    def request(self, prompt, schema):
        self.calls.append(build_call_trace(prompt))
        response = self.responses[len(self.calls) - 1]
        if isinstance(response, Exception):
            raise response
        content = response(prompt) if callable(response) else response
        return TransportReply(content, {}, content)


class ScriptedJudge(ScriptedTranslator):
    pass


def build_call_trace(prompt):
    errors = json.loads(prompt.split("\nErrors: ")[-1]) if "\nErrors: " in prompt else {}
    if "\nRows: " in prompt:
        grouped = json.loads(prompt.split("\nRows: ")[1].split("\nErrors: ")[0])
        rows = [row for article in grouped["articles"] for row in article["rows"]]
        return {"request": prompt, "rows": rows, "only": {r["id"] for r in rows}, "errors": errors}
    packets = (
        json.loads(prompt.split("\nPackets: ")[1].split("\nErrors: ")[0])
        if "\nPackets: " in prompt
        else []
    )
    return {
        "request": prompt,
        "only": {s["id"] for p in packets for s in p["slots"]},
        "errors": errors,
    }


def build_canned_response(response, aliases, *, deterministic=frozenset()):
    if isinstance(response, (str, Exception)) or callable(response):
        return response
    field = "rows" if "rows" in response else "slots"
    return canonical(
        {
            **response,
            field: [
                {**row, "id": aliases.get(row["id"], row["id"])}
                if isinstance(row, dict) and "id" in row
                else row
                for row in response.get(field, [])
                if not isinstance(row, dict) or row.get("id") not in deterministic
            ],
        }
    )


def prepare_translator(adapter, batch, task):
    if not isinstance(adapter, ScriptedTranslator):
        return
    aliases = {**build_slot_aliases(batch, "body"), **build_slot_aliases(batch, "headword")}
    deterministic = {s.id for p in batch for s in p.slots if s.deterministic is not None}
    adapter.responses = [
        build_canned_response(r, aliases, deterministic=deterministic) for r in adapter.script
    ]


def prepare_judge(adapter, aliases):
    if not isinstance(adapter, ScriptedTranslator):
        return

    def build_responder(response):
        if not callable(response):
            return build_canned_response(response, aliases)

        def respond(prompt):
            rows = build_call_trace(prompt)["rows"]
            return build_canned_response(response(rows), aliases)

        return respond

    adapter.responses = [build_responder(r) for r in adapter.script]


def generate(batch, task, *, translators, judge, **options):
    from norsk_lexicon.domain.panel.judge import JudgeBatch
    from norsk_lexicon.workflow.run import generate as generate_real

    for adapter in translators:
        prepare_translator(adapter, batch, task)
    slots = sorted(
        (
            s
            for p in batch
            for s in (p.headwords if task == "headword" else p.slots)
            if s.deterministic is None
        ),
        key=lambda s: s.id,
    )
    rows = [JudgeBatch(json.loads(s.id)[1], canonical({"id": s.id})) for s in slots]
    prepare_judge(judge, build_row_aliases(rows))
    return generate_real(batch, task, translators=translators, judge=judge, **options)


def judge_rows(rows, adapter, **options):
    from norsk_lexicon.workflow.judgment import judge_rows as judge_real

    prepare_judge(adapter, build_row_aliases(rows))
    return judge_real(rows, adapter, **options)


def generate_agreement(batch, task, adapter, **options):
    return generate(
        batch,
        task,
        translators=(adapter, ScriptedTranslator(list(adapter.responses))),
        judge=ScriptedTranslator([]),
        **options,
    )


def run_agreement(packets, store, *, adapter, **options):
    from norsk_lexicon.workflow.run import run_generation

    for task in ("body", "headword"):
        prepare_translator(adapter, packets, task)
    return run_generation(
        packets,
        store,
        translators=(adapter, ScriptedTranslator(list(adapter.responses))),
        judge=ScriptedTranslator([]),
        **options,
    )
