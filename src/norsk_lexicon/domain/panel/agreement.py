"""Agreement on validated body text and per-meaning headword equivalents."""

import re
import unicodedata

from norsk_lexicon.domain.english.markers import K_MARKER, collect_marker_ids
from norsk_lexicon.formats.json import canonical


def is_agreement(a, b):
    if a is None or b is None:
        return False
    if isinstance(a, str) and isinstance(b, str):
        return _normalize_body(a) == _normalize_body(b)
    normalized = _normalize_headword(a)
    return normalized is not None and normalized == _normalize_headword(b)


def _normalize_body(text):
    items, parts, start = [], [], 0
    for match in K_MARKER.finditer(text):
        parts.append(text[start : match.start()])
        parts.append((tuple(sorted(collect_marker_ids(match))), _normalize_text(match[2])))
        start = match.end()
    parts.append(text[start:])
    item = []
    for part in parts:
        if isinstance(part, tuple):
            item.append(part)
            continue
        chunks = re.split(r"[,;]", part)
        for index, chunk in enumerate(chunks):
            if index:
                items.append(_normalize_item(item))
                item = []
            normalized = _normalize_text(chunk, leading=False)
            if normalized:
                item.append(normalized)
    items.append(_normalize_item(item))
    return sorted(item for item in items if item != "[]")


def _normalize_item(parts):
    if parts and isinstance(parts[0], str):
        first = parts[0]
        if len(parts) > 1 and first in {"a", "an", "the", "to"}:
            parts = parts[1:]
        else:
            parts = [re.sub(r"^(?:a|an|the|to) ", "", first), *parts[1:]]
    return canonical(parts)


def _normalize_text(text, *, leading=True):
    text = "".join(
        char for char in text.casefold() if not unicodedata.category(char).startswith("P")
    )
    text = " ".join(text.split())
    return re.sub(r"^(?:a|an|the|to) ", "", text) if leading else text


def _normalize_headword(value):
    senses = value["senses"] if isinstance(value, dict) else value
    if not senses or any(
        not row.get("meaning_id") or row.get("equivalent") is None for row in senses
    ):
        return None
    normalized = [(row["meaning_id"], _normalize_body(row["equivalent"])) for row in senses]
    if isinstance(value, dict):
        literal = value["literal"]
        return {"senses": normalized, "literal": _normalize_body(literal) if literal else None}
    return normalized
