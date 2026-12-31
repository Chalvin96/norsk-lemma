"""Generate and judge once for headword occurrences with identical source context."""

import json
from dataclasses import replace

from norsk_lexicon.formats.json import canonical


def build_headword_reuse(batch, slots):
    contexts = {}
    for packet in batch:
        context = json.loads(packet.headword_json)
        context.pop("slots", None)
        contexts[packet.article_id] = context
    representatives, sources = {}, {}
    for id_, slot in slots.items():
        article_id = json.loads(id_)[1]
        key = canonical(
            [
                contexts[article_id],
                slot.text,
                slot.meaning_ids,
                slot.dependencies,
                slot.is_fixed_expression,
            ]
        )
        sources[id_] = representatives.setdefault(key, id_)
    return sources


def expand_headword_generation(result, candidates, sources):
    expanded = replace(
        result,
        values={id_: result.values[source] for id_, source in sources.items()},
        decisions={
            id_: {
                **result.decisions[source],
                "receipt_indices": dict(result.decisions[source]["receipt_indices"]),
            }
            for id_, source in sources.items()
        },
    )
    candidates = {
        role: replace(
            value,
            values={id_: value.values[source] for id_, source in sources.items()},
            rows={id_: value.rows[source] for id_, source in sources.items()},
            attempts={id_: value.attempts[source] for id_, source in sources.items()},
        )
        for role, value in candidates.items()
    }
    return expanded, candidates
