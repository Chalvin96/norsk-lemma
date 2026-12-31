"""Interpret an article's meaning tree and validate its pass-through markup."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from norsk_lexicon.domain.source.concepts import ConceptCatalog, load_concept_catalog
from norsk_lexicon.domain.source.model import (
    Article,
    Example,
    Explanation,
    Meaning,
    Prose,
    Segment,
    SourceContext,
    from_json,
    render_norwegian,
)
from norsk_lexicon.domain.source.segments import (
    SourceMarkupError,
    SourcePath,
    parse_element,
    parse_item,
    parse_segments,
    raise_source_error,
)

__all__ = [
    "SourceMarkupError",
    "SourcePath",
    "parse_article",
    "parse_element",
    "parse_item",
    "parse_segments",
]


def parse_article(raw: dict[str, Any], concepts: ConceptCatalog | None = None) -> Article:
    """Interpret one article body into the model."""
    concepts = load_concept_catalog() if concepts is None else concepts
    article_id = raw.get("article_id") if isinstance(raw, dict) else None
    if type(article_id) is not int:
        article_id = None
    body = raw.get("body", {}) if isinstance(raw, dict) else {}
    definitions = body.get("definitions", []) or [] if isinstance(body, dict) else []
    _validate_projection(body, article_id, concepts)
    return Article(article_id, _meanings(definitions, article_id, "", concepts))


def normalize_placement(placement):
    """Normalize only a copied display snapshot, never the translation input."""
    local = deepcopy(placement.get("article") or {})
    if local.get("body", {}).get("type_") == "article":
        nested = local.pop("body")
        for key in ("lemmas", "word_class"):
            if key in nested:
                local[key] = nested.pop(key)
        nested.pop("type_", None)
        local["body"] = nested
    target_id = placement.get("article_id", local.get("article_id"))
    local.setdefault("article_id", target_id)
    if local["article_id"] != target_id:
        raise ValueError("schema 7 local placement target mismatch")
    if not local.get("lemmas"):
        local["lemmas"] = [
            {"lemma": word} if isinstance(word, str) else word
            for word in placement.get("lemmas", [])
        ]
    return local


def _meanings(
    elements: list[Any], article_id: int | None, parent_path: str, concepts: ConceptCatalog
) -> tuple[Meaning, ...]:
    meanings = []
    for position, element in enumerate(elements):
        if not isinstance(element, dict):
            raise_source_error(
                SourcePath(article_id, parent_path or "definitions"), "malformed element"
            )
        if element.get("type_") != "definition":
            if element.get("type_") in {"explanation", "example"}:
                if not parent_path:
                    location = SourcePath(article_id, f"definitions/{position}")
                    if element["type_"] == "explanation":
                        parse_element(element, location, concepts)
                    else:
                        _example(element, location, concepts, position, None)
                continue
            _validate_retained(
                element, SourcePath(article_id, parent_path or "definitions"), concepts
            )
            continue
        path = f"{parent_path}/{position}" if parent_path else str(position)
        meanings.append(_meaning(element, article_id, path, position, concepts))
    return tuple(meanings)


def _meaning(
    element: dict[str, Any],
    article_id: int | None,
    path: str,
    position: int,
    concepts: ConceptCatalog,
) -> Meaning:
    contents = element.get("elements", []) or []
    explanations: list[Explanation] = []
    examples: list[Example] = []
    retained: list[SourceContext] = []
    for item_position, item in enumerate(contents):
        if not isinstance(item, dict):
            continue
        location = SourcePath(article_id, f"{path}/{item_position}")
        type_ = item.get("type_")
        if type_ == "explanation":
            explanations.append(_explanation(item, location, concepts, item_position))
        elif type_ == "example":
            example = _example(
                item,
                location,
                concepts,
                item_position,
                len(explanations) - 1 if explanations else None,
            )
            if example is None:
                retained.append(SourceContext(item_position, from_json(item)))
            else:
                examples.append(example)
        elif type_ != "definition":
            _validate_retained(item, location, concepts)
            retained.append(SourceContext(item_position, from_json(item)))
    return Meaning(
        source_id=element.get("id"),
        path=path,
        position=position,
        sub_definition=element.get("sub_definition"),
        has_sub_definition="sub_definition" in element,
        explanations=tuple(explanations),
        examples=tuple(examples),
        retained=tuple(retained),
        definitions=_meanings(contents, article_id, path, concepts),
    )


def _example(
    item: dict[str, Any],
    location: SourcePath,
    concepts: ConceptCatalog,
    position: int,
    explanation_index: int | None,
) -> Example | None:
    raw_quote = item.get("quote")
    quote: dict[str, Any] = raw_quote if isinstance(raw_quote, dict) else {}
    content = quote.get("content", "")
    segments = parse_segments(content, quote.get("items") or [], location, concepts)
    clarification = item.get("explanation")
    clarification_segments: tuple[Segment, ...] | None = None
    if isinstance(clarification, dict):
        clarification_segments = parse_segments(
            clarification.get("content", ""),
            clarification.get("items") or [],
            SourcePath(location.article_id, f"{location.path}>explanation"),
            concepts,
        )
    elif clarification:
        clarification_segments = (Prose(str(clarification)),)
    if (
        clarification_segments is not None
        and not render_norwegian(clarification_segments).text.strip()
    ):
        clarification_segments = None
    for index, ref in enumerate(item.get("xrefs") or []):
        parse_item(
            ref, SourcePath(location.article_id, f"{location.path}>xrefs[{index}]"), concepts
        )
    if not render_norwegian(segments).text:
        return None
    return Example(
        segments,
        clarification_segments,
        position,
        explanation_index,
        from_json(item.get("xrefs")),
    )


def _is_context(item: dict) -> bool:
    return bool(item.get("is_context")) or (
        item.get("content", "").strip() == "$"
        and bool(item.get("items"))
        and all(
            part.get("type_") in {"domain", "grammar", "temporal", "language"}
            for part in item["items"]
        )
    )


def _validate_retained(item: dict, location: SourcePath, concepts: ConceptCatalog) -> None:
    kind = item.get("type_")
    if kind == "article_ref":
        parse_item(item, location, concepts)
    elif kind == "compound_list":
        intro = item.get("intro")
        if isinstance(intro, dict):
            parse_element(intro, location, concepts)
        for index, child in enumerate(item.get("elements", [])):
            _validate_retained(
                child,
                SourcePath(location.article_id, f"{location.path}/elements/{index}"),
                concepts,
            )
    elif kind != "sub_article":
        raise_source_error(location, f"unknown element type: {kind!r}")


def _explanation(
    item: dict, location: SourcePath, concepts: ConceptCatalog, position: int
) -> Explanation:
    from norsk_lexicon.domain.panel.qualifiers import scope

    segments = parse_element(item, location, concepts)
    return Explanation(
        scope(item.get("content", ""), item.get("items", []), segments, location, concepts),
        position,
        _is_context(item),
        from_json(item["usage"]) if "usage" in item else None,
        "usage" in item,
    )


def _validate_projection(body: dict, article_id: int | None, concepts: ConceptCatalog) -> None:
    containers = {
        "etymology": {"etymology_language", "etymology_litt", "etymology_reference"},
        "pronunciation": {"pronunciation"},
    }
    for container, kinds in containers.items():
        for index, element in enumerate(body.get(container, []) or []):
            location = SourcePath(article_id, f"{container}/{index}")
            if not isinstance(element, dict) or element.get("type_") not in kinds:
                raise_source_error(location, f"unknown {container} element")
            parse_element(element, location, concepts)
