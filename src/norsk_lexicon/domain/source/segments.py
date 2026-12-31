"""Interpret ordered source items and placeholders into Norwegian segments."""

from __future__ import annotations

import json
from dataclasses import fields
from typing import Any, NoReturn

from norsk_lexicon.domain.english.status import translation_status
from norsk_lexicon.domain.source.concepts import ConceptCatalog, load_concept_catalog
from norsk_lexicon.domain.source.errors import SourceMarkupError, SourcePath
from norsk_lexicon.domain.source.model import (
    EmbeddedQuote,
    Fraction,
    LanguageTag,
    Pronunciation,
    Prose,
    Qualifier,
    Reference,
    Segment,
    Subscript,
    Superscript,
    UsageNote,
    from_json,
)

_SCOPED_TYPES: dict[str, type] = {
    "usage": UsageNote,
    "quote_inset": EmbeddedQuote,
    "pronunciation_guide": Pronunciation,
    "superscript": Superscript,
    "subscript": Subscript,
}

_CONCEPT_TYPES = frozenset({"entity", "grammar", "rhetoric", "domain", "temporal", "relation"})


def raise_source_error(location: SourcePath, message: str) -> NoReturn:
    raise SourceMarkupError(location.describe(message))


def parse_segments(
    content: Any,
    items: Any,
    location: SourcePath | None = None,
    concepts: ConceptCatalog | None = None,
) -> tuple[Segment, ...]:
    """Split ``content`` on ``$`` and interpret one item per placeholder."""
    concepts = load_concept_catalog() if concepts is None else concepts
    location = location or SourcePath(None, "")
    if not isinstance(content, str) or not isinstance(items, list):
        raise_source_error(
            location, "malformed element: content and items must be strings and a list"
        )
    fragments = content.split("$")
    if len(fragments) != len(items) + 1:
        raise_source_error(
            location,
            f"placeholder/item mismatch: {len(fragments) - 1} placeholders, {len(items)} items",
        )
    segments: list[Segment] = []
    for index, fragment in enumerate(fragments):
        if fragment:
            segments.append(Prose(fragment))
        if index < len(items):
            segments.append(
                parse_item(
                    items[index],
                    SourcePath(location.article_id, f"{location.path}>items[{index}]"),
                    concepts,
                )
            )
    return tuple(segments)


def parse_item(
    item: Any, location: SourcePath | None = None, concepts: ConceptCatalog | None = None
) -> Segment:
    """Interpret a single source item into one segment."""
    concepts = load_concept_catalog() if concepts is None else concepts
    location = location or SourcePath(None, "")
    if not isinstance(item, dict):
        raise_source_error(location, "malformed item: not an object")
    type_ = item.get("type_")
    _check_item_keys(item, location)
    if type_ == "article_ref":
        return _ref(item, location)
    if type_ == "fraction":
        return _fraction(item, location)
    if type_ == "language":
        return _language(item, location, concepts)
    if type_ in _CONCEPT_TYPES:
        return _concept_text(item, location, concepts)
    if type_ in _SCOPED_TYPES:
        return _scoped(item, location, concepts)
    raise_source_error(location, f"unknown item type: {type_!r}")


def parse_element(
    element: dict[str, Any],
    location: SourcePath | None = None,
    concepts: ConceptCatalog | None = None,
) -> tuple[Segment, ...]:
    """Interpret an element or item body (``content`` takes precedence)."""
    location = location or SourcePath(None, "")
    content = element.get("content") or element.get("text") or ""
    return parse_segments(content, element.get("items") or [], location, concepts)


def plain_inline(text):
    return {
        "text": text,
        "segments": [{"type": "Text", "text": text}] if text else [],
        "references": [],
    }


def raw_references(raw):
    for item in raw.get("items") or []:
        if item.get("type_") == "article_ref":
            yield item
        else:
            yield from raw_references(item)


def project_reference(raw):
    ref = {"article_id": raw["article_id"], "lemmas": []}
    for key in ("definition_id", "definition_order", "word_form"):
        if key in raw:
            ref[key] = raw[key]
    if "definition_id" not in raw and "target_definition_id" in raw:
        ref["definition_id"] = raw["target_definition_id"]
    for lemma in raw.get("lemmas") or []:
        lemma = {"lemma": lemma} if isinstance(lemma, str) else lemma
        output = {key: lemma[key] for key in ("lemma", "id", "hgno", "type_") if key in lemma}
        display = project_display(lemma, "lemma")
        if display is not None:
            output["display"] = display
        ref["lemmas"].append(output)
    if raw.get("word_form"):
        anchor = plain_inline(raw["word_form"])
    elif ref["lemmas"]:
        first = ref["lemmas"][0]
        anchor = first.get("display") or plain_inline(first["lemma"])
    else:
        raise ValueError("schema 7 reference has no supplied anchor")
    ref["anchor"] = anchor
    return ref


def project_inline(raw, *, segments=None, english=None):
    parsed = parse_element(raw) if segments is None else segments
    source_references = list(raw_references(raw))
    if english is not None and english.spans and len(english.spans) != len(source_references):
        raise ValueError("schema 7 English reference span cardinality mismatch")
    references = iter(source_references)
    output_refs = []
    offset = 0

    def convert(children):
        nonlocal offset
        result, text = [], []
        for segment in children:
            if isinstance(segment, Reference):
                try:
                    source = next(references)
                except StopIteration as exc:
                    raise ValueError("schema 7 raw/reference traversal mismatch") from exc
                ref = project_reference(source)
                if ref["article_id"] != segment.article_id:
                    raise ValueError("schema 7 raw/reference target mismatch")
                anchor = ref["anchor"]["text"]
                ref.update(start=offset, end=offset + len(anchor))
                index = len(output_refs)
                if english is not None:
                    ref["english_span"] = list(english.spans[index]) if english.spans else None
                output_refs.append(ref)
                result.append({"type": "Reference", "reference_index": index})
                text.append(anchor)
                offset += len(anchor)
            elif isinstance(segment, (Prose, Fraction, LanguageTag)):
                row = {"type": "Text" if isinstance(segment, Prose) else type(segment).__name__}
                row.update(
                    {
                        field.name: getattr(segment, field.name)
                        for field in fields(segment)
                        if getattr(segment, field.name) is not None
                    }
                )
                result.append(row)
                text.append(segment.text)
                offset += len(segment.text)
            elif type(segment).__name__ in {
                "UsageNote",
                "EmbeddedQuote",
                "Superscript",
                "Subscript",
                "Qualifier",
            }:
                nested, lexical = convert(segment.segments)
                row = {"type": type(segment).__name__, "segments": nested}
                if isinstance(segment, Qualifier):
                    row.update(concept_ids=list(segment.concept_ids), frame=segment.frame)
                result.append(row)
                text.append(lexical)
            else:
                raise ValueError(f"unsupported schema 7 inline segment: {type(segment).__name__}")
        return result, "".join(text)

    converted, text = convert(parsed)
    if next(references, None) is not None:
        raise ValueError("schema 7 unused raw reference")
    inline = {"text": text, "segments": converted, "references": output_refs}
    if english is not None:
        if english.spans and len(english.spans) != len(output_refs):
            raise ValueError("schema 7 English reference span cardinality mismatch")
        inline.update(
            translation=english.text,
            translation_status=translation_status(english),
        )
        if english.reason:
            inline["translation_reason"] = english.reason
        if english.segments:
            inline["english_segments"] = [json.loads(segment) for segment in english.segments]
    return inline


def project_display(source, field):
    import re

    spelling = source.get(field)
    if spelling is None:
        return None
    annotation = source.get(f"annotated_{field}")
    markdown = source.get(f"markdown_{field}")
    if annotation is not None:
        display = project_inline(annotation)
    elif markdown is not None:
        parts, cursor = [], 0
        for match in re.finditer(r"([_^])([^_^]+)\1", markdown):
            parts.append({"type": "Text", "text": markdown[cursor : match.start()]})
            parts.append(
                {
                    "type": "Subscript" if match[1] == "_" else "Superscript",
                    "segments": [{"type": "Text", "text": match[2]}],
                }
            )
            cursor = match.end()
        suffix = markdown[cursor:]
        if any(char in suffix for char in "_^"):
            raise ValueError(f"unreviewed source markdown: {markdown!r}")
        parts.append({"type": "Text", "text": suffix})
        display = {
            "text": "".join(
                row.get("text", row.get("segments", [{}])[0].get("text", "")) for row in parts
            ),
            "segments": [row for row in parts if row.get("text") or row.get("segments")],
            "references": [],
        }
    else:
        return None
    if display == plain_inline(spelling):
        return None
    return display


def project_etymology(raw):
    result = []
    for index, entry in enumerate(raw.get("body", {}).get("etymology") or []):
        if entry.get("type_") not in {
            "etymology_language",
            "etymology_reference",
            "etymology_litt",
        }:
            raise ValueError(f"unknown schema 7 etymology: {entry!r}")
        result.append(
            {
                "path": f"body/etymology/{index}",
                "kind": entry["type_"],
                "content": project_inline(entry),
            }
        )
    return result


def _scoped(item: dict[str, Any], location: SourcePath, concepts: ConceptCatalog) -> Segment:
    content = item.get("text") or item.get("content") or ""
    segments = parse_segments(content, item.get("items") or [], location, concepts)
    return _SCOPED_TYPES[item["type_"]](segments)


def _ref(item: dict[str, Any], location: SourcePath) -> Reference:
    article_id = item.get("article_id")
    if type(article_id) is not int or article_id <= 0:
        raise_source_error(location, "missing target: article_ref without an integer article_id")
    definition_id = item.get("definition_id", item.get("target_definition_id"))
    if definition_id is not None and type(definition_id) is not int:
        raise_source_error(location, f"invalid definition id: {definition_id!r}")
    word_form = item.get("word_form")
    if word_form is not None and not isinstance(word_form, str):
        raise_source_error(location, f"invalid word form: {word_form!r}")
    lemmas = item.get("lemmas") or []
    if not isinstance(lemmas, list) or any(
        not isinstance(lemma, (dict, str))
        or (isinstance(lemma, dict) and not isinstance(lemma.get("lemma", ""), str))
        for lemma in lemmas
    ):
        raise_source_error(location, "malformed reference lemmas")
    if word_form:
        text = word_form
    elif lemmas:
        text = " / ".join(
            lemma.get("lemma", "") if isinstance(lemma, dict) else str(lemma) for lemma in lemmas
        )
    else:
        raise_source_error(location, "reference without an anchor (word_form or lemmas)")
    return Reference(
        article_id=article_id,
        definition_id=definition_id,
        lemmas=tuple(from_json(lemma) for lemma in (lemmas or [])),
        word_form=word_form,
        text=text,
    )


def _fraction(item: dict[str, Any], location: SourcePath) -> Fraction:
    if item.get("items"):
        raise_source_error(location, "fraction with unused nested items")
    numerator = _number(item.get("numerator"), location, "numerator")
    denominator = _number(item.get("denominator"), location, "denominator")
    if int(denominator) == 0:
        raise_source_error(location, f"zero denominator: {numerator}/{denominator}")
    return Fraction(numerator, denominator, f"{numerator}/{denominator}")


def _number(value: Any, location: SourcePath, role: str) -> int | str:
    if isinstance(value, bool) or not (
        isinstance(value, int) or (isinstance(value, str) and value.isdecimal())
    ):
        raise_source_error(location, f"malformed fraction {role}: {value!r}")
    return value


def _language(item: dict[str, Any], location: SourcePath, concepts: ConceptCatalog) -> LanguageTag:
    concept_id = item.get("id")
    if not isinstance(concept_id, str):
        raise_source_error(location, f"malformed language item: {item!r}")
    try:
        expansion = concepts.expansion(concept_id)
    except SourceMarkupError as exc:
        raise_source_error(location, str(exc))
    return LanguageTag(concept_id, expansion)


def _concept_text(item: dict[str, Any], location: SourcePath, concepts: ConceptCatalog) -> Prose:
    concept_id = item.get("id")
    if not isinstance(concept_id, str):
        raise_source_error(location, f"malformed concept item: {item!r}")
    try:
        concept = concepts.concept(concept_id)
        return Prose(concept.expansion, concept.id, concept.concept_class)
    except SourceMarkupError as exc:
        raise_source_error(location, str(exc))


def _check_item_keys(item: dict, location: SourcePath) -> None:
    kind = item.get("type_")
    if kind in _CONCEPT_TYPES or kind == "language":
        allowed = {"type_", "id"}
    elif kind == "fraction":
        allowed = {"type_", "numerator", "denominator", "items"}
    elif kind in _SCOPED_TYPES:
        allowed = {"type_", "content", "text", "items"}
    elif kind == "article_ref":
        allowed = {
            "type_",
            "article_id",
            "definition_id",
            "target_definition_id",
            "lemmas",
            "word_form",
            "definition_order",
            "inline",
        }
    else:
        raise_source_error(location, f"unknown item type: {kind!r}")
    unexpected = item.keys() - allowed
    if unexpected:
        raise_source_error(location, f"unsupported {kind} item keys: {sorted(unexpected)}")
