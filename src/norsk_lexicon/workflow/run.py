"""Generate two blind candidates and persist agreements or supplied judge choices."""

import json
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, replace
from functools import partial
from pathlib import Path

from norsk_lexicon.domain.english.label_case import lowercase_headword_labels
from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.receipts import Receipt, parse_receipt
from norsk_lexicon.domain.english.validation import Validated, validate_body
from norsk_lexicon.domain.english.view import carried_forward, is_current, is_translation_needed
from norsk_lexicon.domain.panel.agreement import is_agreement
from norsk_lexicon.domain.panel.headword_reuse import (
    build_headword_reuse,
    expand_headword_generation,
)
from norsk_lexicon.domain.panel.judge import build_judge_prompt, build_judge_rows, group_judge_rows
from norsk_lexicon.domain.panel.packets import group_body_batches, group_headword_batches
from norsk_lexicon.domain.panel.policy import (
    K_BATCH_BODY_SLOTS,
    K_BATCH_HEADWORDS,
    K_MAX_ATTEMPTS,
    K_MAX_CHARS,
    K_POLICY,
    build_prompt,
    get_prompt_version,
)
from norsk_lexicon.domain.panel.request_format import K_REQUEST_FORMAT_VERSION
from norsk_lexicon.domain.panel.roles import build_role_identity
from norsk_lexicon.formats.json import digest
from norsk_lexicon.formats.panel import K_SCHEMA_VERSION
from norsk_lexicon.workflow.candidates import (
    load_candidates,
    request_candidates,
    serialize_candidates,
)
from norsk_lexicon.workflow.control import RunControl, bind_run_control
from norsk_lexicon.workflow.judgment import judge_rows
from norsk_lexicon.workflow.replay import (
    build_call_name,
    build_panel_request,
    call_path,
    load_call,
    refresh_run_billing,
)
from norsk_lexicon.workspace.decisions import (
    SavedDecisions,
    load_saved_decisions,
    merge_audit_decisions,
    restore_cells,
)
from norsk_lexicon.workspace.journal import K_RESULT_LOCK, hold_run_lock, next_sequence, write_json


@dataclass(frozen=True)
class Generation:
    values: dict[str, Validated]
    receipts: tuple[Receipt, ...]
    decisions: dict


def generate(
    batch,
    task,
    *,
    translators,
    judge,
    journal=None,
    store=None,
    grade_all=False,
    regenerate_stale=False,
    max_chars=K_MAX_CHARS,
    result_sequence=None,
    label_proper=None,
):
    """Translate one batch; `label_proper` lowercases headword labels before they are stored."""
    if task not in {"body", "headword"}:
        raise ValueError("unknown translation task")
    if len(translators) != 2:
        raise ValueError("exactly two blind translators required")
    slots = _task_slots(batch, task)
    job = _build_job_hash(batch, task, translators, judge, grade_all, max_chars)
    path = Path(journal) / "audit" / f"{job}.json" if journal else None
    previous, record = _load_result(path) if path and path.exists() else (None, None)
    if previous:
        if store is None:
            merge_audit_decisions(Path(journal).parent, record, replay_path=path)
            return previous
        saved = load_saved_decisions(path.parent, set(slots))
        satisfied = {
            id_
            for id_, slot in slots.items()
            if (value := saved.latest.get(Occurrence(*json.loads(id_)))) is not None
            and is_current(value, slot)
        }
        needed = {id_ for id_ in satisfied if _needs(store, slots[id_], regenerate_stale)}
        with K_RESULT_LOCK:
            restore_cells(
                Path(journal).parent,
                SavedDecisions(
                    *(
                        {
                            key: _lowercase_labels(value, label_proper)
                            for key, value in cells.items()
                            if key.id in needed
                        }
                        for cells in (saved.latest, saved.accepted)
                    )
                ),
            )
        slots = {id_: slot for id_, slot in slots.items() if id_ not in satisfied}
    if store is not None and not grade_all:
        slots = {id_: slot for id_, slot in slots.items() if _needs(store, slot, regenerate_stale)}
    if not slots:
        return previous or Generation({}, (), {})
    result, candidates = _generate_slots(
        batch, task, translators, judge, slots, journal, path, grade_all, max_chars
    )
    result = _merge_result(previous, _lowercase_result(result, label_proper))
    if path:
        with K_RESULT_LOCK:
            saved_record = _save_result(path, result, slots, candidates, result_sequence)
            merge_audit_decisions(Path(journal).parent, saved_record, ids=slots)
    return result


def _lowercase_labels(value, proper):
    return value if proper is None else lowercase_headword_labels(value, proper)


def _lowercase_result(result, proper):
    if proper is None:
        return result
    return replace(
        result,
        values={id_: lowercase_headword_labels(v, proper) for id_, v in result.values.items()},
    )


def _task_slots(batch, task):
    return {s.id: s for p in batch for s in (p.headwords if task == "headword" else p.slots)}


def build_deterministic_generation(slots):
    values = {id_: validate_body(slot, slot.deterministic, None) for id_, slot in slots.items()}
    decisions = {
        id_: {
            "kind": "deterministic",
            "choice": None,
            "reason": None,
            "receipt_indices": {},
            "judgment": None,
            "mapping": None,
        }
        for id_ in slots
    }
    return Generation(values, (), decisions)


def plan_generation(
    packets,
    store,
    *,
    c1=(),
    body_slots=K_BATCH_BODY_SLOTS,
    headwords=K_BATCH_HEADWORDS,
    max_chars=K_MAX_CHARS,
    grade_all=False,
    regenerate_stale=False,
    translators=(),
    judge=None,
    journal=None,
):
    c1_set = set(c1)
    ordered = sorted(packets, key=lambda p: (p.article_id not in c1_set, p.article_id))
    if grade_all:
        store = None
    tasks = [
        job
        for job in _build_jobs(ordered, body_slots, headwords, max_chars)
        if _has_pending_slots(job, store, regenerate_stale)
    ]
    model_tasks = _collect_model_tasks(tasks, store, regenerate_stale)
    calls = {"A": 0, "B": 0}
    replayed = {"A": 0, "B": 0}
    judge_slots = 0
    for batch, task in model_tasks:
        slots = {
            id_: s
            for id_, s in _task_slots(batch, task).items()
            if s.deterministic is None and (store is None or _needs(store, s, regenerate_stale))
        }
        path = None
        if journal and translators:
            job = _build_job_hash(batch, task, translators, judge, grade_all, max_chars)
            path = Path(journal) / "audit" / f"{job}.json"
            if path.exists():
                latest = load_saved_decisions(path.parent, set(slots)).latest
                slots = {
                    id_: s
                    for id_, s in slots.items()
                    if (value := latest.get(Occurrence(*json.loads(id_)))) is None
                    or not is_current(value, s)
                }
        sources = build_headword_reuse(batch, slots) if task == "headword" else {}
        if sources:
            slots = {id_: slots[id_] for id_ in dict.fromkeys(sources.values())}
        judge_slots += len(slots)
        for index, role in enumerate(("A", "B")):
            previous = load_candidates(path, role, slots)
            pending = set(slots) - (previous.values.keys() if previous else set())
            if not pending:
                continue
            if journal and translators:
                adapter = translators[index]
                request, schema, prompt_version, schema_version = build_panel_request(
                    batch, task, only=pending, errors={}, reasons=adapter.settings.reasons
                )
                call = call_path(
                    journal,
                    build_call_name(adapter, role),
                    request,
                    schema,
                    prompt_version,
                    schema_version,
                )
                if call.exists() and load_call(call, request) is not None:
                    replayed[role] += 1
                    continue
            calls[role] += 1
    return {
        "articles": _count_selected_articles(tasks, store, regenerate_stale),
        "batches": len(tasks),
        "batches_by_task": {
            task: sum(t == task for _, t in tasks) for task in ("body", "headword")
        },
        "batch_budgets": {"body_slots": body_slots, "headwords": headwords, "max_chars": max_chars},
        "calls_per_role": {
            "A": calls["A"],
            "B": calls["B"],
            "judge": {
                "minimum": 0,
                "up_to": judge_slots * K_MAX_ATTEMPTS,
            },
        },
        "replayed_calls_per_role": replayed,
        "retry_calls_per_role_max": {
            "A": len(model_tasks),
            "B": len(model_tasks),
            "judge": judge_slots,
        },
    }


def run_generation(
    packets,
    store,
    *,
    translators,
    judge,
    journal,
    c1=(),
    body_slots=K_BATCH_BODY_SLOTS,
    headwords=K_BATCH_HEADWORDS,
    max_chars=K_MAX_CHARS,
    grade_all=False,
    regenerate_stale=False,
    workers=6,
    spend_cap=None,
    label_proper=None,
    control=None,
):
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be greater than zero")
    control = control or RunControl(spend_cap)
    control.configure_providers((*translators, judge))
    with hold_run_lock(journal):
        c1_set = set(c1)
        ordered = sorted(packets, key=lambda p: (p.article_id not in c1_set, p.article_id))
        jobs = _build_jobs(ordered, body_slots, headwords, max_chars)
        start = next_sequence(Path(journal) / "audit")
        run = partial(
            _run_job,
            control=control,
            translators=translators,
            judge=judge,
            journal=journal,
            store=store,
            grade_all=grade_all,
            regenerate_stale=regenerate_stale,
            max_chars=max_chars,
            label_proper=label_proper,
        )
        results = _run_jobs(jobs, run, workers, start, control)
        return refresh_run_billing(journal, (*translators, judge), results, control)


def _count_selected_articles(tasks, store, regenerate_stale=False):
    return len(
        {
            packet.article_id
            for batch, task in tasks
            for packet in batch
            if _has_pending_slots(((packet,), task), store, regenerate_stale)
        }
    )


def _build_jobs(ordered, body_slots, headwords, max_chars):
    return [
        (batch, task)
        for task, batches in (
            ("body", group_body_batches(ordered, body_slots, max_chars)),
            ("headword", group_headword_batches(ordered, headwords, max_chars)),
        )
        for batch in batches
    ]


def _needs(store, slot, regenerate_stale):
    key = Occurrence(*json.loads(slot.id))
    value = store.cells.get(key)
    carried = (
        carried_forward(store.get_article_cells(key.namespace, key.article_id), key)
        if value is None or value.text is None
        else None
    )
    return is_translation_needed(value, slot, regenerate_stale=regenerate_stale, carried=carried)


def _has_pending_slots(job, store, regenerate_stale=False):
    batch, task = job
    return any(
        store is None or _needs(store, s, regenerate_stale)
        for s in _task_slots(batch, task).values()
    )


def _collect_model_tasks(tasks, store, regenerate_stale=False):
    return [
        (batch, task)
        for batch, task in tasks
        if any(
            s.deterministic is None and (store is None or _needs(store, s, regenerate_stale))
            for s in _task_slots(batch, task).values()
        )
    ]


def _generate_slots(batch, task, translators, judge, slots, journal, path, grade_all, max_chars):
    deterministic = {id_: slot for id_, slot in slots.items() if slot.deterministic is not None}
    model_slots = {id_: slot for id_, slot in slots.items() if id_ not in deterministic}
    fixed = build_deterministic_generation(deterministic)
    sources = build_headword_reuse(batch, model_slots) if task == "headword" else {}
    if sources:
        model_slots = {id_: model_slots[id_] for id_ in dict.fromkeys(sources.values())}
    candidates, receipts = _request_pair(batch, task, translators, model_slots, journal, path)
    decisions = _judge_candidates(
        batch, task, candidates, model_slots, judge, receipts, journal, grade_all, max_chars
    )
    model = Generation(_build_values(decisions, candidates), tuple(receipts), decisions)
    if sources:
        model, candidates = expand_headword_generation(model, candidates, sources)
    return _merge_result(fixed, model), candidates


def _request_pair(batch, task, translators, slots, journal, path):
    candidates, receipts = {}, []
    for role, adapter in zip(("A", "B"), translators, strict=True):
        candidates[role] = request_candidates(
            batch,
            task,
            adapter,
            slots,
            journal=journal,
            role=role,
            previous=load_candidates(path, role, slots),
        )
        receipts.extend(candidates[role].receipts)
    return candidates, receipts


def _judge_candidates(
    batch, task, candidates, slots, judge, receipts, journal, grade_all, max_chars
):
    decisions = _build_decisions(candidates, slots)
    ids = [
        id_
        for id_, row in decisions.items()
        if row["kind"] == "judged" or (grade_all and row["kind"] == "agreed")
    ]
    rows, mapping = build_judge_rows(batch, task, candidates, slots, ids)
    _populate_judgments(
        rows,
        judge,
        decisions,
        receipts,
        mapping,
        journal=journal,
        max_chars=max_chars,
    )
    return decisions


def _build_job_hash(batch, task, translators, judge, grade_all, max_chars):
    return digest(
        [
            task,
            [[p.json, p.headword_json, [s.hash for s in (*p.slots, *p.headwords)]] for p in batch],
            [build_role_identity(a.settings) for a in (*translators, judge)],
            grade_all,
            max_chars,
            get_prompt_version(task),
            K_SCHEMA_VERSION,
            K_REQUEST_FORMAT_VERSION,
            build_prompt(batch, task),
            build_judge_prompt([], K_POLICY),
        ]
    )


def _build_decisions(candidates, slots):
    decisions = {}
    offset = len(candidates["A"].receipts)
    for id_ in slots:
        a, b = [candidates[role].rows[id_]["en"] for role in ("A", "B")]
        choice = next(
            (role for role in ("A", "B") if candidates[role].values[id_].text is not None), None
        )
        agreed = (
            choice is not None
            and is_agreement(a, b)
            and not (
                slots[id_].is_fixed_expression
                and any(
                    isinstance(value, dict) and value.get("literal") is not None for value in (a, b)
                )
            )
        )
        kind = "agreed" if agreed else "judged" if a is not None or b is not None else "pending"
        decisions[id_] = {
            "kind": kind,
            "choice": choice if agreed else None,
            "reason": None
            if kind != "pending"
            else f"pending: both candidates unavailable: A: {candidates['A'].values[id_].reason}; B: {candidates['B'].values[id_].reason}",
            "receipt_indices": {
                "A": candidates["A"].attempts[id_],
                "B": offset + candidates["B"].attempts[id_],
            },
            "judgment": None,
            "mapping": None,
        }
    return decisions


def _populate_judgments(rows, judge, decisions, receipts, mapping, *, journal, max_chars):
    for batch in group_judge_rows(rows, max_chars):
        verdicts, calls, attempts = judge_rows(batch, judge, policy=K_POLICY, journal=journal)
        offset = len(receipts)
        receipts.extend(calls)
        for id_, verdict in verdicts.items():
            decision = decisions[id_]
            decision.update(judgment=verdict, mapping=mapping[id_])
            decision["receipt_indices"]["judge"] = offset + attempts[id_]
            if decision["kind"] == "agreed":
                continue
            choice = verdict["choice"]
            decision["choice"] = mapping[id_][choice] if choice in mapping[id_] else None
            decision["reason"] = verdict["reason"]
            if choice == "pending":
                decision["kind"] = "pending"


def _build_values(decisions, candidates):
    values = {}
    for id_, row in decisions.items():
        if not row["choice"]:
            reason = row["reason"]
            values[id_] = Validated(
                None, reason if reason.startswith("pending:") else "pending: " + reason
            )
            continue
        value = candidates[row["choice"]].values[id_]
        judgment = row["judgment"]
        if value.headword and judgment and judgment.get("literal") == "null":
            headword = json.loads(value.headword)
            if "literal" in headword:
                headword["literal"] = None
                value = replace(value, headword=json.dumps(headword, ensure_ascii=False))
        values[id_] = value
    return values


def _merge_result(previous, current):
    if previous is None:
        return current
    offset = len(previous.receipts)
    decisions = {
        id_: {
            **row,
            "receipt_indices": {
                role: index + offset for role, index in row["receipt_indices"].items()
            },
        }
        for id_, row in current.decisions.items()
    }
    return Generation(
        {**previous.values, **current.values},
        previous.receipts + current.receipts,
        {**previous.decisions, **decisions},
    )


def _save_result(path, result, slots, candidates, sequence):
    previous = json.loads(path.read_text()) if path.exists() else {}
    sequence = sequence if sequence is not None else next_sequence(path.parent)
    record = {
        "sequence": sequence,
        "receipts": [asdict(r) for r in result.receipts],
        "candidates": {
            role: {
                **previous.get("candidates", {}).get(role, {}),
                **serialize_candidates(value),
            }
            for role, value in candidates.items()
        },
        "values": {
            **{
                id_: {"sequence": previous["sequence"], **row}
                for id_, row in previous.get("values", {}).items()
            },
            **{
                id_: {
                    **asdict(value),
                    **result.decisions[id_],
                    "sequence": sequence,
                    "reason": value.reason,
                    "decision_reason": result.decisions[id_]["reason"],
                    "packet_hash": slots[id_].hash,
                    "qualifiers": slots[id_].qualifiers,
                    "dependencies": slots[id_].dependencies,
                    "prompt_version": get_prompt_version(slots[id_].kind),
                    "schema_version": K_SCHEMA_VERSION,
                }
                for id_, value in result.values.items()
                if id_ in slots
            },
        },
    }
    write_json(path, record)
    return record


def _load_result(path):
    try:
        record = json.loads(path.read_text())
        values = {
            id_: Validated(
                row["text"],
                row["reason"] if row["text"] is None else None,
                tuple(tuple(s) for s in row["spans"]),
                row["headword"],
            )
            for id_, row in record["values"].items()
        }
        decisions = {
            id_: {
                key: row["decision_reason"] if key == "reason" else row[key]
                for key in (
                    "kind",
                    "choice",
                    "reason",
                    "receipt_indices",
                    "judgment",
                    "mapping",
                )
            }
            for id_, row in record["values"].items()
        }
        return (
            Generation(values, tuple(parse_receipt(r) for r in record["receipts"]), decisions),
            record,
        )
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ValueError(f"invalid saved result {path}: {exc}") from exc


def _run_job(batch, task, *, control, **options):
    with bind_run_control(control):
        control.check()
        return generate(batch, task, **options)


def _run_jobs(jobs, run, workers, start, control):
    results = [None] * len(jobs)
    pending = iter(enumerate(jobs))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        active = {}
        for _ in range(min(workers, len(jobs))):
            index, (batch, task) = next(pending)
            active[pool.submit(run, batch, task, result_sequence=start + index)] = index
        try:
            while active:
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in done:
                    results[active.pop(future)] = future.result()
                control.check()
                for _ in done:
                    job = next(pending, None)
                    if job is not None:
                        index, (batch, task) = job
                        active[pool.submit(run, batch, task, result_sequence=start + index)] = index
        except BaseException:
            for future in active:
                future.cancel()
            raise
    return results
