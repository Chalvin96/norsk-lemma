"""Reviewed target-context corrections, keyed by source occurrence and marker."""

import json
from dataclasses import replace

from norsk_lexicon.formats.paths import editorial_file

K_REFERENCE_OVERRIDES = editorial_file("reference-overrides.json")


def load_reference_overrides():
    stat = K_REFERENCE_OVERRIDES.stat()
    key = (stat.st_mtime_ns, stat.st_size)
    cached = getattr(load_reference_overrides, "_cache", None)
    if cached and cached[0] == key:
        return cached[1]
    value = validate_reference_overrides(json.loads(K_REFERENCE_OVERRIDES.read_text()))
    load_reference_overrides._cache = (key, value)
    return value


def validate_reference_overrides(rows):
    if not isinstance(rows, list):
        raise ValueError("reference overrides must be an array")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {
            "occurrence_id",
            "marker",
            "expected",
            "target",
            "reviewer",
            "reason",
        }:
            raise ValueError("reference override requires occurrence, marker, targets and review")
        key = (row["occurrence_id"], row["marker"])
        if key in seen or type(row["marker"]) is not int or row["marker"] < 1:
            raise ValueError("duplicate or invalid reference override marker")
        seen.add(key)
        if not all(
            isinstance(row[name], str) and row[name].strip()
            for name in ("occurrence_id", "reviewer", "reason")
        ):
            raise ValueError("reference override requires nonempty identity, reviewer and reason")
        for name in ("expected", "target"):
            target = row[name]
            if not isinstance(target, dict) or set(target) != {"article_id", "definition_id"}:
                raise ValueError("reference override target requires article_id and definition_id")
            if type(target["article_id"]) is not int or target["article_id"] < 1:
                raise ValueError("reference override article_id must be positive")
            if target["definition_id"] is not None and type(target["definition_id"]) is not int:
                raise ValueError("reference override definition_id must be integer or null")
    return rows


def resolve_reference_target(reference, occurrence_id, marker, overrides):
    override = next(
        (
            row
            for row in overrides
            if (row["occurrence_id"], row["marker"]) == (occurrence_id, marker)
        ),
        None,
    )
    if override is None:
        return reference, None
    actual = {"article_id": reference.article_id, "definition_id": reference.definition_id}
    if actual != override["expected"]:
        raise ValueError("reference override expected target differs from source")
    return replace(reference, **override["target"]), override
