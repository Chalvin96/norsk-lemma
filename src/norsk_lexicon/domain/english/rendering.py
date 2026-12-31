"""Serialize Norwegian segments and attach occurrence-addressed English."""

import json
from dataclasses import fields

from norsk_lexicon.domain.english.status import translation_status
from norsk_lexicon.domain.source.model import (
    Prose,
    export_links,
    export_quotes,
    render_norwegian,
    to_json,
)


def export_text(occurrence, view):
    key, segments = occurrence.key, occurrence.segments
    rendering = render_norwegian(segments)
    english = view.get_value(occurrence.key)
    result = {
        "occurrence_id": key.id,
        "text": rendering.text,
        "translation": english.text,
        "translation_status": translation_status(english),
        "segments": [export_segment(segment) for segment in segments],
    }
    if english.text is not None and english.provenance == "generated":
        result["english_segments"] = [json.loads(s) for s in english.segments]
    if english.reason:
        result["translation_reason"] = english.reason
    if rendering.references:
        result["references"] = [
            dict(
                ref,
                occurrence_id=f"{key.id}#reference/{index}",
                english_span=list(english.spans[index]) if english.spans else None,
            )
            for index, ref in enumerate(export_links(rendering))
        ]
    if rendering.insets:
        result["quote_insets"] = export_quotes(rendering)
    return result


def export_segment(segment):
    result = {"type": "Text" if isinstance(segment, Prose) else type(segment).__name__}
    for field in fields(segment):
        value = getattr(segment, field.name)
        if field.name == "segments":
            result[field.name] = [export_segment(child) for child in value]
        else:
            result[field.name] = to_json(value)
    result["text"] = render_norwegian((segment,)).text
    return result


def build_english_segments(english, labels=()):
    references = {}
    for index, span in enumerate(english.spans):
        references.setdefault(span, []).append(index)
    ranges = [
        (
            start,
            end,
            {
                "type": "Reference",
                "text": english.text[start:end],
                "reference_indices": indices,
            },
        )
        for (start, end), indices in references.items()
    ]
    cursor = 0
    for _, approved in labels:
        if not approved:
            continue
        start = english.text.find(approved, cursor)
        if start < 0:
            continue
        cursor = start + len(approved)
        if not any(start < end and cursor > begin for begin, end in english.spans):
            ranges.append((start, cursor, {"type": "Qualifier", "text": approved}))
    parts, cursor = [], 0
    for start, end, segment in sorted(ranges, key=lambda row: row[:2]):
        if start > cursor:
            parts.append({"type": "Text", "text": english.text[cursor:start]})
        parts.append(segment)
        cursor = end
    if cursor < len(english.text):
        parts.append({"type": "Text", "text": english.text[cursor:]})
    return parts
