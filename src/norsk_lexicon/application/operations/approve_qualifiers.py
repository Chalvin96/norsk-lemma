"""Approve complete dictionary labels with blind translators and a selection judge."""

import json
from dataclasses import asdict
from pathlib import Path

from jsonschema import ValidationError

from norsk_lexicon.clients.llm.registry import build_translator
from norsk_lexicon.domain.panel.judge import JudgeBatch
from norsk_lexicon.domain.panel.policy import K_LABEL_POLICY, K_LABEL_VERSION
from norsk_lexicon.domain.panel.qualifier_reviews import apply_review, load_reviews
from norsk_lexicon.domain.panel.qualifiers import collect_labels
from norsk_lexicon.domain.panel.roles import load_roles
from norsk_lexicon.formats.json import canonical, check_schema, digest
from norsk_lexicon.formats.panel import response_schema
from norsk_lexicon.resources import resource
from norsk_lexicon.workflow.judgment import judge_rows
from norsk_lexicon.workflow.replay import call_panel
from norsk_lexicon.workspace.atomic import write_text_atomically
from norsk_lexicon.workspace.journal import hold_run_lock, write_json

K_LABEL_BATCH_SIZE = 24
K_REVIEWS = resource("policy/ordbokene_qualifier_reviews.json")


def approve_labels(articles_dir: Path, output: Path, journal: Path, evidence: Path, *, panel=None):
    panel = panel or load_roles()
    labels = collect_labels(articles_dir)
    corrections = load_reviews(K_REVIEWS, labels)
    translators = {
        "A": build_translator(panel.translator_a),
        "B": build_translator(panel.translator_b),
    }
    judge = build_translator(panel.label_judge)
    table, reviews = [], []
    with hold_run_lock(journal):
        for start in range(0, len(labels), K_LABEL_BATCH_SIZE):
            batch_labels = labels[start : start + K_LABEL_BATCH_SIZE]
            batch = tuple(
                JudgeBatch(
                    i,
                    canonical(
                        {
                            "id": digest([r["phrase"], r["concept_ids"], r["frame"]]),
                            **{k: v for k, v in r.items() if k != "english"},
                        }
                    ),
                )
                for i, r in enumerate(batch_labels, start)
            )
            candidates = {
                role: request_labels(batch, adapter, journal=journal, role=role)
                for role, adapter in translators.items()
            }
            judgments, judge_receipts, mappings = select_labels(batch, candidates, journal, judge)
            for packet, label in zip(batch, batch_labels, strict=True):
                row, review = build_approval(
                    label, packet, candidates, judgments, judge_receipts, mappings
                )
                apply_review(row, review, corrections)
                table.append(row)
                reviews.append(review)
            print(f"labels {len(table)}/{len(labels)}", flush=True)
        write_approvals(table, reviews, output, evidence)
    approved = sum(row["english"] is not None for row in table)
    return {"labels": len(table), "approved": approved, "pending": len(table) - approved}


def write_approvals(table, reviews, output, evidence):
    write_text_atomically(output, json.dumps(table, ensure_ascii=False, indent=2) + "\n")
    write_json(evidence, reviews)


def request_labels(batch, adapter, *, journal, role):
    pending = {json.loads(p.json)["id"] for p in batch}
    values, receipts, errors = {}, {}, {}
    for _attempt in range(2):
        if not pending:
            break
        reply = call_panel(
            adapter,
            batch,
            "labels",
            role="labels-" + role,
            journal=journal,
            only=pending,
            errors=errors,
        )
        accepted, errors = validate_labels(reply.content, pending)
        receipt = asdict(reply.receipt)
        for id_, row in accepted.items():
            values[id_] = row
            receipts.setdefault(id_, []).append(receipt)
        for id_ in errors:
            receipts.setdefault(id_, []).append(receipt)
        pending = set(errors)
    for id_, reason in errors.items():
        values[id_] = {"en": None, "reason": reason}
    return values, receipts


def validate_labels(content, pending):
    try:
        parsed = json.loads(content)
        check_schema(parsed, response_schema("body"))
    except (ValueError, ValidationError) as exc:
        return {}, {id_: f"invalid label response: {str(exc)[:300]}" for id_ in pending}
    supplied = parsed["slots"]
    ids = [r["id"] for r in supplied]
    values, errors = {}, {}
    for id_ in pending:
        if ids.count(id_) != 1 or set(ids) - pending:
            errors[id_] = "label coverage differs"
            continue
        row = supplied[ids.index(id_)]
        english = row["en"]
        if english is None and isinstance(row["reason"], str) and row["reason"].strip():
            values[id_] = row
        elif (
            isinstance(english, str)
            and english.strip() == english
            and english.endswith(":")
            and len(english) > 1
            and english[0].islower()
            and row["reason"] is None
        ):
            values[id_] = row
        else:
            errors[id_] = "label must have lowercase initial, final colon and null reason"
    return values, errors


def select_labels(batch, candidates, journal, judge):
    rows, mappings = [], {}
    for packet in batch:
        context = json.loads(packet.json)
        id_ = context["id"]
        values = {role: candidates[role][0][id_] for role in ("A", "B")}
        if values["A"]["en"] is not None and values["A"]["en"] == values["B"]["en"]:
            continue
        if all(value["en"] is None for value in values.values()):
            continue
        order = ["A", "B"]
        if int(digest([id_, values]), 16) % 2:
            order.reverse()
        mapping = dict(zip(("x", "y"), order, strict=True))
        mappings[id_] = mapping
        rows.append(
            JudgeBatch(
                packet.article_id,
                canonical(
                    {
                        "id": id_,
                        "task": "whole dictionary label",
                        "norwegian": context["phrase"],
                        "packet": context,
                        **{key: values[role] for key, role in mapping.items()},
                    }
                ),
            )
        )
    if not rows:
        return {}, [], mappings
    judgments, receipts, _ = judge_rows(rows, judge, policy=K_LABEL_POLICY, journal=journal)
    return judgments, [asdict(r) for r in receipts], mappings


def build_approval(label, packet, candidates, judgments, judge_receipts, mappings):
    judge_receipts = [
        receipt for receipt in judge_receipts if packet.article_id in receipt["batch_membership"]
    ]
    id_ = json.loads(packet.json)["id"]
    values = {role: candidates[role][0][id_] for role in ("A", "B")}
    judgment = judgments.get(id_)
    mapping = mappings.get(id_, {})
    selected = (
        "A" if values["A"]["en"] is not None and values["A"]["en"] == values["B"]["en"] else None
    )
    if judgment and judgment["choice"] != "pending":
        selected = mapping[judgment["choice"]]
    approved = values[selected]["en"] if selected else None
    receipts = {role: candidates[role][1][id_] for role in ("A", "B")}
    provenance = {
        "decision": "agreed" if not judgment and selected else "judged" if selected else "pending",
        "receipts": receipts,
        "judge_receipts": judge_receipts if judgment else [],
        "mapping": mapping,
        "judgment": judgment,
        "label_prompt_version": K_LABEL_VERSION,
    }
    reason = (
        None
        if approved
        else (judgment or {}).get(
            "reason", "; ".join(f"{role}: {value['reason']}" for role, value in values.items())
        )
    )
    review = {
        **label,
        **values,
        "judge": judgment,
        "mapping": mapping,
        "approved": approved,
        "pending_reason": reason,
        "provenance": provenance,
    }
    return build_table_row(review), review


def build_table_row(review):
    provenance = review["provenance"]
    row = {key: review[key] for key in ("phrase", "concept_ids", "frame", "occurrences")}
    row.update(
        english=review["approved"],
        provenance={
            "decision": provenance["decision"],
            "label_prompt_version": K_LABEL_VERSION,
            "receipts": {
                role: [build_receipt_reference(r) for r in history]
                for role, history in provenance["receipts"].items()
            },
            "judge_receipts": [build_receipt_reference(r) for r in provenance["judge_receipts"]],
        },
    )
    if review["pending_reason"]:
        row["pending_reason"] = review["pending_reason"]
    return row


def build_receipt_reference(receipt):
    return {key: receipt[key] for key in ("model", "settings", "request_hash", "response_hash")}


def generate(articles_dir: Path, output: Path):
    rows = [
        {k: v for k, v in row.items() if k != "samples"} for row in collect_labels(articles_dir)
    ]
    write_text_atomically(output, json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    return {"keys": len(rows), "occurrences": sum(row["occurrences"] for row in rows)}
