"""Validate reference coverage and sharing within source reference lists."""

import re
from collections import Counter

from norsk_lexicon.domain.source.reference_anchors import load_reference_frames
from norsk_lexicon.domain.source.reference_frames import normalize_frame

K_MARKER = re.compile(r"⟪([1-9][0-9]*(?:,[1-9][0-9]*)*)\|([^⟪⟫]*)⟫")


def collect_marker_ids(match):
    return tuple(int(value) for value in match[1].split(","))


def validate_markers(slot, english):
    matches = list(K_MARKER.finditer(english))
    remainder = K_MARKER.sub("", english)
    if "⟪" in remainder or "⟫" in remainder:
        raise ValueError("malformed marker")
    expected = Counter(i for m in K_MARKER.finditer(slot.text) for i in collect_marker_ids(m))
    actual = Counter(i for m in matches for i in collect_marker_ids(m))
    if expected != actual or any(n != 1 for n in actual.values()):
        raise ValueError("marker IDs must match exactly once")
    if any(not match[2].strip() for match in matches):
        raise ValueError("empty English marker")
    anchors = {marker: (role, source) for marker, role, source in slot.reference_anchors}
    lists = _collect_reference_lists(slot.text, anchors)
    observed = {}
    for match in matches:
        ids = collect_marker_ids(match)
        if len(ids) > 1:
            if any(anchors.get(i, (None,))[0] != "english_anchor" for i in ids):
                raise ValueError("grouped markers require english_anchor roles for every ID")
            if not any(set(ids) <= set(group) for group in lists):
                raise ValueError("grouped markers must belong to the same reference list")
        for marker in ids:
            if anchors.get(marker, (None,))[0] == "norwegian_anchor":
                if match[2] != anchors[marker][1]:
                    raise ValueError(f"Norwegian anchor must remain verbatim: {anchors[marker][1]}")
            observed[marker] = match
    _validate_distinct_renderings(lists, observed)


def _collect_reference_lists(text, anchors):
    lists, group, previous = [], [], None
    separators = load_reference_frames()["separators"]
    for match in K_MARKER.finditer(text):
        marker = int(match[1])
        gap = text[previous.end() : match.start()] if previous else ""
        connected = bool(previous) and (
            bool(re.fullmatch(r"[\s,/]+", gap)) or normalize_frame(gap) in separators
        )
        if anchors.get(marker, (None,))[0] != "english_anchor":
            connected = False
            if group:
                lists.append(tuple(group))
            group, previous = [], None
            continue
        if group and not connected:
            lists.append(tuple(group))
            group = []
        group.append(marker)
        previous = match
    if group:
        lists.append(tuple(group))
    return lists


def _validate_distinct_renderings(lists, observed):
    for group in lists:
        seen, matches = set(), set()
        for marker in group:
            match = observed[marker]
            if match.start() in matches:
                continue
            matches.add(match.start())
            rendering = " ".join(match[2].casefold().split())
            if rendering in seen:
                raise ValueError("repeated English rendering in reference list; merge its markers")
            seen.add(rendering)
