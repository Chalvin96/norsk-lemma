"""Request-local identifiers and lossless model-facing context serialization."""

import json
from dataclasses import replace

from jsonschema import ValidationError

from norsk_lexicon.formats.json import canonical, check_schema

K_REQUEST_FORMAT_VERSION = "1"


def build_slot_aliases(batch, task):
    return {
        slot.id: f"{article}.{position}"
        for article, packet in enumerate(batch, 1)
        for position, slot in enumerate(packet.headwords if task == "headword" else packet.slots, 1)
    }


def build_row_aliases(batch):
    articles, positions, aliases = {}, {}, {}
    for row in batch:
        article = articles.setdefault(row.article_id, len(articles) + 1)
        positions[article] = positions.get(article, 0) + 1
        aliases[json.loads(row.json)["id"]] = f"{article}.{positions[article]}"
    return aliases


def strip_bookkeeping(value):
    if isinstance(value, list):
        return [strip_bookkeeping(item) for item in value]
    if isinstance(value, dict):
        return {key: strip_bookkeeping(item) for key, item in value.items() if key != "source_hash"}
    return value


def restore_reply_ids(reply, aliases, field, *, schema=None):
    try:
        parsed = json.loads(reply.content)
        if schema is not None:
            check_schema(parsed, schema)
        rows = parsed[field]
        inverse = {alias: id_ for id_, alias in aliases.items()}
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                row["id"] = inverse.get(row["id"], "unknown alias: " + row["id"])
        return replace(reply, content=canonical(parsed))
    except (ValueError, TypeError, KeyError, ValidationError):
        return reply


def build_aliased_errors(errors, aliases):
    return {aliases[id_]: error for id_, error in (errors or {}).items() if id_ in aliases}
