"""Classify reference occurrences and render approved link-only frames."""

import json
import re
from functools import cache

from norsk_lexicon.domain.source.model import Prose, Reference, render_norwegian
from norsk_lexicon.domain.source.reference_frames import flatten_segments, normalize_frame
from norsk_lexicon.resources import resource

K_TABLE = resource("policy/reference_frames.json")
K_MARKER = re.compile(r"⟪([1-9][0-9]*)\|([^⟪⟫]*)⟫")


@cache
def load_reference_frames():
    return json.loads(K_TABLE.read_text())


def collect_reference_anchors(segments):
    table = load_reference_frames()
    frames = {r["phrase"]: r for r in table["frames"]}
    anchors, prefix, relation_ids = [], "", []
    previous_role = "english_anchor"
    for segment in flatten_segments(segments):
        if not isinstance(segment, Reference):
            prefix += render_norwegian((segment,)).text
            if isinstance(segment, Prose) and segment.concept_id in table["relations"]:
                relation_ids.append(segment.concept_id)
            continue
        frame = normalize_frame(prefix)
        role = "english_anchor"
        if relation_ids or any(
            re.search(r"(?<!\w)" + re.escape(phrase) + r"$", frame) for phrase in frames
        ):
            role = "norwegian_anchor"
        elif anchors and _is_separator(prefix, table):
            role = previous_role
        anchors.append({"marker": len(anchors) + 1, "role": role, "source": segment.text})
        previous_role, prefix, relation_ids = role, "", []
    return tuple(anchors)


def render_link_only(text, anchors):
    if not anchors or any(r["role"] != "norwegian_anchor" for r in anchors):
        return None
    table = load_reference_frames()
    translations = {r["phrase"]: r["english"] for r in table["frames"]}
    translations.update(table["separators"])
    parts, cursor = [], 0
    for match in K_MARKER.finditer(text):
        translated = _translate_gap(text[cursor : match.start()], translations)
        if translated is None:
            return None
        parts.extend((translated, match[0]))
        cursor = match.end()
    tail = text[cursor:]
    if any(c.isalnum() for c in tail):
        return None
    return "".join(parts) + tail


def _is_separator(text, table):
    return not any(c.isalnum() for c in text) or normalize_frame(text) in table["separators"]


def _translate_gap(text, translations):
    stripped = text.strip()
    if not any(c.isalnum() for c in stripped):
        return text
    translated = translations.get(normalize_frame(stripped))
    if translated is None:
        return None
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    return text[:start] + translated + text[end:]
