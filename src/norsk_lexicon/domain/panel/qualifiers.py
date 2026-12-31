"""Identify and scope recurring source qualifiers."""

import json
from functools import cache
from pathlib import Path

from norsk_lexicon.domain.source.model import Qualifier, render_norwegian
from norsk_lexicon.resources import resource

K_TABLE = resource("policy/ordbokene_qualifiers.json")
K_CONCEPT_TYPES = {"entity", "domain", "grammar", "temporal", "rhetoric", "language", "relation"}


def candidate(content, items):
    prefix, colon, _ = content.partition(":")
    count = prefix.count("$")
    selected = items[:count]
    if not colon or not prefix.strip() or any(char.isdigit() for char in prefix):
        return None
    if prefix.lstrip()[0].isupper():
        return None
    if len(selected) != count or any(item.get("type_") not in K_CONCEPT_TYPES for item in selected):
        return None
    return prefix + ":", tuple(item["id"] for item in selected), count


@cache
def keys():
    return frozenset(
        (row["phrase"], tuple(row["concept_ids"]), row["frame"])
        for row in json.loads(K_TABLE.read_text())
    )


def scope(content, items, segments, location=None, concepts=None):
    found = candidate(content, items)
    if found is None:
        return segments
    prefix, ids, count = found
    from norsk_lexicon.domain.source.segments import parse_segments

    leading = parse_segments(prefix, items[:count], location, concepts)
    key = (render_norwegian(leading).text.strip(), ids, prefix.strip())
    if key not in keys():
        return segments
    remainder = content[len(prefix) :]
    return (
        Qualifier(ids, prefix.strip(), leading),
        *parse_segments(remainder, items[count:], location, concepts),
    )


def collect_labels(articles_dir: Path):
    from norsk_lexicon.domain.source.io import iter_exploded
    from norsk_lexicon.domain.source.segments import parse_segments

    labels: dict[tuple[str, tuple[str, ...], str], dict] = {}
    for article_id, raw in iter_exploded(articles_dir, strict=True):
        for element in _explanations(raw.get("body", {}).get("definitions", [])):
            items = element.get("items", [])
            found = candidate(element.get("content", ""), items)
            if found is None:
                continue
            prefix, ids, count = found
            phrase = render_norwegian(parse_segments(prefix, items[:count])).text.strip()
            row = labels.setdefault(
                (phrase, ids, prefix.strip()),
                {
                    "phrase": phrase,
                    "concept_ids": ids,
                    "frame": prefix.strip(),
                    "occurrences": 0,
                    "english": None,
                    "samples": [],
                },
            )
            row["occurrences"] += 1
            if len(row["samples"]) < 5:
                row["samples"].append(
                    {
                        "article_id": article_id,
                        "definition": render_norwegian(
                            parse_segments(element["content"], items)
                        ).text,
                    }
                )
    return [row for _, row in sorted(labels.items()) if row["occurrences"] > 1]


def _explanations(elements):
    for element in elements:
        if element.get("type_") == "explanation":
            yield element
        if element.get("type_") == "definition":
            yield from _explanations(element.get("elements", []))
