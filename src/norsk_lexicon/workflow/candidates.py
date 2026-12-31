"""Collect and validate one blind side, retrying only failed occurrence IDs."""

import json
from dataclasses import asdict, dataclass

from jsonschema import ValidationError

from norsk_lexicon.domain.english.receipts import Receipt, parse_receipt
from norsk_lexicon.domain.english.validation import (
    InvalidHeadwordLabel,
    Validated,
    validate_body,
    validate_headword,
)
from norsk_lexicon.domain.english.view import build_fingerprint, hash_freshness
from norsk_lexicon.domain.panel.policy import K_ERROR_CHARS, K_MAX_ATTEMPTS
from norsk_lexicon.domain.panel.request_format import build_slot_aliases, restore_reply_ids
from norsk_lexicon.formats.json import check_schema
from norsk_lexicon.formats.panel import response_schema
from norsk_lexicon.workflow.replay import call_panel


@dataclass(frozen=True)
class Candidates:
    values: dict[str, Validated]
    rows: dict
    receipts: tuple[Receipt, ...]
    attempts: dict[str, int]


def request_candidates(batch, task, adapter, slots, *, journal, role, previous=None):
    values = dict(previous.values) if previous else {}
    rows = dict(previous.rows) if previous else {}
    receipts = list(previous.receipts) if previous else []
    attempts = dict(previous.attempts) if previous else {}
    errors = {}
    pending = {id_: slot for id_, slot in slots.items() if id_ not in values}
    for _attempt in range(K_MAX_ATTEMPTS):
        if not pending:
            break
        reply = call_panel(
            adapter, batch, task, role=role, journal=journal, only=set(pending), errors=errors
        )
        receipts.append(reply.receipt)
        accepted, supplied, errors = validate_reply(
            restore_reply_ids(
                reply, build_slot_aliases(batch, task), "slots", schema=response_schema(task)
            ),
            pending,
            task,
        )
        values.update(accepted)
        for id_ in pending:
            rows.pop(id_, None)
        rows.update(supplied)
        attempts.update({id_: len(receipts) - 1 for id_ in pending})
        pending = {id_: slots[id_] for id_ in errors}
    values.update({id_: Validated(None, "pending: " + error) for id_, error in errors.items()})
    for id_, value in values.items():
        if value.text is None and id_ not in rows:
            rows[id_] = {"en": None, "reason": value.reason}
    return Candidates(values, rows, tuple(receipts), attempts)


def load_candidates(path, role, slots):
    if path is None or not path.exists():
        return None
    record = json.loads(path.read_text())
    saved = record["candidates"][role]
    rows, values, attempts, receipts = {}, {}, {}, []
    indices = {}
    for id_ in slots:
        if id_ not in saved or id_ not in record["values"]:
            continue
        row = saved[id_]
        value = record["values"][id_]
        if hash_freshness(
            value["packet_hash"],
            value["dependencies"],
            value["prompt_version"],
            value["schema_version"],
        ) != build_fingerprint(slots[id_]):
            continue
        index = record["values"][id_]["receipt_indices"][role]
        if index not in indices:
            indices[index] = len(receipts)
            receipts.append(parse_receipt(record["receipts"][index]))
        attempts[id_] = indices[index]
        rows[id_] = {"en": row["en"], "reason": row["reason"]}
        value = row["validated"]
        values[id_] = Validated(
            value["text"],
            value["reason"],
            tuple(tuple(s) for s in value["spans"]),
            value["headword"],
        )
    return Candidates(values, rows, tuple(receipts), attempts)


def validate_reply(reply, slots, task):
    values, rows, errors = {}, {}, {}
    if not reply.content:
        return {}, {}, {id_: reply.raw_response[:K_ERROR_CHARS] for id_ in slots}
    try:
        parsed = json.loads(reply.content)
        check_schema(parsed, response_schema(task))
    except (ValueError, ValidationError) as exc:
        return (
            {},
            {},
            {id_: f"invalid response JSON/schema: {exc}"[:K_ERROR_CHARS] for id_ in slots},
        )
    supplied = parsed["slots"]
    ids = [r["id"] for r in supplied]
    extra = set(ids) - slots.keys()
    for id_, slot in slots.items():
        if extra or ids.count(id_) != 1:
            errors[id_] = "slot coverage must be exact; missing, extra or duplicate slot"
            continue
        row = next(r for r in supplied if r["id"] == id_)
        try:
            validator = validate_headword if task == "headword" else validate_body
            values[id_] = validator(slot, row["en"], row["reason"])
            rows[id_] = {"en": row["en"], "reason": row["reason"]}
        except InvalidHeadwordLabel as exc:
            rows[id_] = {"en": row["en"], "reason": None}
            errors[id_] = str(exc)
        except (ValueError, TypeError, KeyError) as exc:
            errors[id_] = str(exc)
    return values, rows, errors


def serialize_candidates(candidates):
    return {
        id_: {
            **candidates.rows[id_],
            "validated": asdict(value),
            "receipt_index": candidates.attempts[id_],
        }
        for id_, value in candidates.values.items()
    }
