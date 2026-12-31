"""Validate slot content and derive English character spans from paired markers."""

import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import cache

from norsk_lexicon.domain.english.markers import K_MARKER, collect_marker_ids, validate_markers
from norsk_lexicon.domain.english.quantities import validate_quantities
from norsk_lexicon.domain.source.concepts import K_CONCEPTS_PATH
from norsk_lexicon.formats.json import digest
from norsk_lexicon.formats.panel import K_MAX_EQUIVALENT_CHARS, K_MAX_LITERAL_CHARS

K_MAX_GLOSS_ITEMS = 4
K_CITED_QUOTES = re.compile(r'''‘([^‘’\n]+)’|«([^«»\n]+)»|(?<!\w)'([^'\n]+)'(?!\w)|"([^"\n]+)"''')


class InvalidHeadwordLabel(ValueError):
    pass


@dataclass(frozen=True)
class Validated:
    text: str | None
    reason: str | None = None
    spans: tuple[tuple[int, int], ...] = ()
    headword: str | None = None


def render_english(marked):
    parts, spans, cursor, length = [], {}, 0, 0
    for match in K_MARKER.finditer(marked):
        prefix = marked[cursor : match.start()]
        parts.extend((prefix, match[2]))
        start = length + len(prefix)
        for marker in collect_marker_ids(match):
            spans[marker] = (start, start + len(match[2]))
        length = start + len(match[2])
        cursor = match.end()
    parts.append(marked[cursor:])
    return "".join(parts), tuple(spans[k] for k in sorted(spans))


def collect_cited_forms(source, kind):
    if kind != "example":
        return ()
    matches = list(K_CITED_QUOTES.finditer(source))
    unquoted = K_CITED_QUOTES.sub(lambda m: " " * len(m[0]), source)
    frame = _build_grammar_pattern().search(unquoted)
    if frame is None:
        return ()
    return tuple(
        next(group for group in match.groups() if group is not None)
        for match in matches
        if match.end() <= frame.start() and any(c.isalpha() for c in match[0])
    )


def build_citation_policy_hash():
    return digest(
        [
            "example_before_first_grammar_v1",
            K_CITED_QUOTES.pattern,
            _build_grammar_pattern().pattern,
        ]
    )


def validate_body(slot, english, reason):
    if english is None:
        if reason == "pending: target conflict" and _is_link_only(slot.text):
            return Validated(None, reason)
        raise ValueError("null requires a link-only target conflict")
    if reason is not None or not english.strip():
        raise ValueError("English must be nonempty and reason null")
    validate_markers(slot, english)
    text, spans = render_english(english)
    _validate_content(slot.text, english)
    original, _ = render_english(slot.text)
    _validate_nominal_definition(slot, original, text)
    for form in collect_cited_forms(original, slot.kind):
        if form not in text:
            raise ValueError(f"cited form must remain verbatim: {form}")
    cursor = 0
    for phrase, approved in slot.qualifiers:
        if slot.kind == "qualifier":
            if approved is not None and text != approved:
                raise ValueError("qualifier must equal approved whole-label English")
            continue
        position = text.find(approved, cursor) if approved else -1
        if position < 0:
            raise ValueError(f"qualifier requires approved whole-label English: {phrase}")
        cursor = position + len(approved)
    return Validated(text, spans=spans)


def validate_headword(slot, english, reason):
    literal = None
    if slot.is_fixed_expression:
        if not isinstance(english, dict) or set(english) != {"senses", "literal"}:
            raise ValueError("fixed-expression headword requires senses and literal")
        literal, english = english["literal"], english["senses"]
    if reason is not None or not isinstance(english, list) or not english:
        raise ValueError("headword must contain meanings")
    if [row["meaning_id"] for row in english] != list(slot.meaning_ids):
        raise ValueError("headword meaning coverage/order differs")
    for row in english:
        equivalent = row["equivalent"]
        if equivalent is not None and (
            not equivalent.strip() or len(equivalent) > K_MAX_EQUIVALENT_CHARS
        ):
            raise ValueError(
                f"equivalent must be nonempty and at most {K_MAX_EQUIVALENT_CHARS} characters or null"
            )
        if equivalent is not None and ";" in equivalent:
            raise ValueError("equivalent must be a single term, not a ';' list")
    gloss = render_gloss(english)
    headword = {"senses": english, "gloss": gloss}
    if slot.is_fixed_expression:
        _validate_literal(literal, gloss)
        headword["literal"] = literal
    for row in english:
        description, equivalent = row["description"], row["equivalent"]
        if description != description.strip() or not 1 <= len(description.split()) <= 4:
            raise InvalidHeadwordLabel("description must contain 1–4 words")
        if equivalent is not None and is_restatement(description, equivalent):
            raise InvalidHeadwordLabel("description must distinguish the sense from its equivalent")
    return Validated("; ".join(gloss), headword=json.dumps(headword, ensure_ascii=False))


def render_gloss(senses):
    entries = []
    for row in senses:
        if row["equivalent"] is None:
            entries.append((row["description"], None, row["description"]))
            continue
        terms = [term.strip() for term in row["equivalent"].split(";") if term.strip()]
        entries.extend((term, term.casefold(), row["description"]) for term in terms)
    labels = {(key, description.casefold()) for _, key, description in entries}
    counts = Counter(key for key, _ in labels if key is not None)
    gloss = []
    for term, key, description in entries:
        item = f"{term} ({description})" if counts.get(key, 0) > 1 else term
        if item.casefold() not in [seen.casefold() for seen in gloss]:
            gloss.append(item)
    return gloss[:K_MAX_GLOSS_ITEMS]


def is_restatement(description, equivalent):
    labels, words = [
        set(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))
        for text in (description, equivalent)
    ]
    stop_words = {"a", "an", "the", "of", "to", "for", "in", "on", "at", "by", "with", "and", "or"}
    return bool(words) and labels - stop_words == words - stop_words


def _validate_nominal_definition(slot, source, english):
    if (
        slot.kind == "definition"
        and "NOUN" in slot.pos
        and re.match(r"det\s+å\s+", source.strip(), re.I)
        and re.match(r"to\s+", english.strip(), re.I)
    ):
        raise ValueError("noun definition requires a noun phrase, not an infinitive")


def _validate_literal(literal, gloss):
    if literal is None:
        return
    if not isinstance(literal, str) or not literal.strip() or len(literal) > K_MAX_LITERAL_CHARS:
        raise ValueError(f"literal must be nonempty and at most {K_MAX_LITERAL_CHARS} characters")
    normalized = " ".join(literal.casefold().split())
    if any(normalized == " ".join(item.casefold().split()) for item in gloss):
        raise ValueError("literal must differ from every gloss item")


def _is_link_only(text):
    return not any(c.isalpha() for c in K_MARKER.sub("", text)) and bool(K_MARKER.search(text))


def _validate_content(source, english):
    original, _ = render_english(source)
    text, _ = render_english(english)
    prose_length = len(K_MARKER.sub("", source))
    references = list(K_MARKER.finditer(source))
    rendered_references = len(list(K_MARKER.finditer(english)))
    minimum = prose_length + rendered_references
    maximum = prose_length + sum(
        max(16, min(len(variant.strip()) for variant in match[2].split("/")))
        for match in references
    )
    length = len(K_MARKER.sub("", english)) + sum(
        min(len(variant.strip()) for variant in match[2].split("/"))
        for match in K_MARKER.finditer(english)
    )
    if length < 0.15 * minimum or length > 8 * max(1, maximum):
        raise ValueError("length ratio outside bounds")
    validate_quantities(original, text)


@cache
def _build_grammar_pattern():
    catalog = json.loads(K_CONCEPTS_PATH.read_text())
    terms = sorted({row["expansion"] for row in catalog.values() if row["class"] == "grammar"})
    return re.compile(
        r"(?<!\w)(?:" + "|".join(re.escape(term) for term in terms) + r")(?!\w)", re.I
    )
