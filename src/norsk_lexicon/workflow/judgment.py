import json

from norsk_lexicon.domain.panel.judge import validate_judgment
from norsk_lexicon.domain.panel.policy import (
    K_MAX_ATTEMPTS,
)
from norsk_lexicon.domain.panel.request_format import (
    build_row_aliases,
    restore_reply_ids,
)
from norsk_lexicon.workflow.replay import call_panel


def judge_rows(rows, adapter, *, policy, journal):
    values, receipts, attempts, errors = {}, [], {}, {}
    pending = {json.loads(row.json)["id"]: row for row in rows}
    for attempt in range(K_MAX_ATTEMPTS):
        if not pending:
            break
        batch = list(pending.values())
        reply = call_panel(
            adapter,
            batch,
            "judge",
            role="judge",
            journal=journal,
            only=set(pending),
            errors=errors,
            policy=policy,
        )
        receipts.append(reply.receipt)
        accepted, errors = validate_judgment(
            restore_reply_ids(reply, build_row_aliases(batch), "rows"),
            pending,
            reasons=adapter.settings.reasons,
        )
        values.update(accepted)
        attempts.update({id_: attempt for id_ in pending})
        pending = {id_: pending[id_] for id_ in errors}
    values.update(
        {
            id_: {"choice": "pending", "severity": None, "reason": error}
            for id_, error in errors.items()
        }
    )
    return values, receipts, attempts
