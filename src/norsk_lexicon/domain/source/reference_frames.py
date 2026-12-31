"""Inventory explanation prefixes before their first article reference."""

from collections import Counter

from norsk_lexicon.domain.source.io import iter_exploded
from norsk_lexicon.domain.source.model import Prose, Reference, render_norwegian
from norsk_lexicon.domain.source.segments import parse_segments


def flatten_segments(segments):
    for segment in segments:
        if hasattr(segment, "segments"):
            yield from flatten_segments(segment.segments)
        else:
            yield segment


def normalize_frame(text):
    return " ".join(text.casefold().split())


def collect_frame_inventory(articles_dir):
    rows, relations, references = {}, Counter(), 0
    for article_id, raw in iter_exploded(articles_dir, strict=True):
        for element in collect_explanations(raw.get("body", {}).get("definitions", [])):
            segments = tuple(
                flatten_segments(
                    parse_segments(element.get("content", ""), element.get("items", []))
                )
            )
            refs = [s for s in segments if isinstance(s, Reference)]
            if not refs:
                continue
            references += len(refs)
            prefix, ids = [], []
            for segment in segments:
                if isinstance(segment, Prose) and segment.concept_class == "relation":
                    relations[segment.concept_id] += 1
                if not prefix or prefix[-1] is not None:
                    if isinstance(segment, Reference):
                        prefix.append(None)
                    else:
                        prefix.append(render_norwegian((segment,)).text)
                        if isinstance(segment, Prose) and segment.concept_id:
                            ids.append(segment.concept_id)
            phrase = "".join(p for p in prefix if p is not None)
            key = normalize_frame(phrase)
            row = rows.setdefault(key, {"phrase": key, "occurrences": 0, "examples": []})
            row["occurrences"] += 1
            if len(row["examples"]) < 5:
                row["examples"].append(
                    {
                        "article_id": article_id,
                        "definition": render_norwegian(segments).text,
                        "concept_ids": ids,
                    }
                )
    return {
        "article_refs": references,
        "relation_items": dict(relations),
        "frames": sorted(rows.values(), key=lambda r: (-r["occurrences"], r["phrase"])),
    }


def collect_explanations(elements):
    for element in elements:
        if element.get("type_") == "explanation":
            yield element
        if element.get("type_") == "definition":
            yield from collect_explanations(element.get("elements", []))
