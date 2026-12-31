"""The frozen publication list and its recursive embedded-article closure.

Publication means membership in ordbokene's frozen article list. The owner also
excludes On-hold articles as not ready / not wanted. It also excludes listed articles
that give no productive information: ordbokene shows "yet to be defined" for them, or
their only content is a see/compare pointer. Admission starts with the remaining listed
articles and includes their inline ``sub_article`` bodies, recursively. The shared source loader decides both rules here. Export renders links to excluded targets
as plain text while preserving the original source and English occurrences.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any


def published_list_path(articles_dir: Path) -> Path:
    """The published list is part of the article cache snapshot."""
    return articles_dir / ".published-list"


def parse_published_list(entries: Any) -> frozenset[int]:
    """Article ids of ordbokene's list: ``[[article_id, lemma, revision, timestamp], ...]``."""
    if not isinstance(entries, list) or not entries:
        raise ValueError("published article list must be a non-empty JSON array")
    ids = set()
    for entry in entries:
        if (
            not isinstance(entry, list)
            or len(entry) != 4
            or type(entry[0]) is not int
            or entry[0] <= 0
            or not isinstance(entry[1], str)
            or type(entry[2]) is not int
            or not isinstance(entry[3], str)
        ):
            raise ValueError(f"malformed published article list entry: {entry!r}")
        ids.add(entry[0])
    return frozenset(ids)


def embedded_article_ids(value: Any) -> Iterator[int]:
    """Ids of every ``sub_article`` element inside value, at any depth."""
    if isinstance(value, list):
        for child in value:
            yield from embedded_article_ids(child)
    elif isinstance(value, dict):
        if value.get("type_") == "sub_article" and isinstance(value.get("article"), dict):
            article_id = value.get("article_id")
            if type(article_id) is not int:
                article_id = (value.get("article") or {}).get("article_id")
            if type(article_id) is int:
                yield article_id
        for child in value.values():
            yield from embedded_article_ids(child)


def published_closure(listed: frozenset[int], articles: dict[int, Any] | Any) -> frozenset[int]:
    """Listed ids plus every id reachable through inline ``sub_article`` embedding.

    ``articles`` maps a standalone article id to its loaded JSON (or a callable
    ``id -> JSON | None``); embedded ids without a standalone file still count.
    """
    load = articles if callable(articles) else articles.get
    published: set[int] = set()
    queue = sorted(listed)
    while queue:
        article_id = queue.pop()
        if article_id in published:
            continue
        published.add(article_id)
        data = load(article_id)
        if data is not None:
            queue.extend(i for i in embedded_article_ids(data) if i not in published)
    return frozenset(published)


def reference_targets(value: Any) -> Iterator[int]:
    """Every ``article_ref`` target id inside value."""
    if isinstance(value, list):
        for child in value:
            yield from reference_targets(child)
    elif isinstance(value, dict):
        if value.get("type_") == "article_ref" and type(value.get("article_id")) is int:
            yield value["article_id"]
        for child in value.values():
            yield from reference_targets(child)


def load_published_list(path: Path) -> frozenset[int]:
    try:
        return parse_published_list(json.loads(path.read_bytes()))
    except (OSError, ValueError) as exc:
        raise ValueError(f"missing or malformed published article list: {path}") from exc


K_PRODUCTIVE_ELEMENTS = frozenset({"explanation", "example", "compound_list", "sub_article"})
_PLACEHOLDER_OR_SEPARATOR = frozenset("$ \t\n,;")


def has_productive_content(raw: dict) -> bool:
    """Whether an article gives a learner something beyond an empty or pointer-only entry."""
    elements = [
        element
        for element in _content_elements((raw.get("body") or {}).get("definitions"))
        if element.get("type_") in K_PRODUCTIVE_ELEMENTS
    ]
    return any(not _is_pointer_only(element) for element in elements)


K_ON_HOLD_REASON = "on_hold"
K_NO_CONTENT_REASON = "no_productive_content"


def load_admission(articles_dir: Path) -> frozenset[int]:
    """Decide admission here: publication, the On-hold exclusion and productive content."""
    return admission_with_reasons(articles_dir)[0]


def admission_with_reasons(articles_dir: Path) -> tuple[frozenset[int], dict[int, str]]:
    """Admitted ids, and why each listed root was excluded (On hold or no productive content).

    An id that is neither admitted nor in the reasons was not published.
    """
    listed = load_published_list(published_list_path(articles_dir))
    excluded: dict[int, str] = {}
    embedded_by_id: dict[int, tuple[int, ...]] = {}

    def load(article_id):
        path = articles_dir / f"{article_id}.json"
        return json.loads(path.read_bytes()) if path.is_file() else None

    def is_root(article_id):
        raw = load(article_id)
        if raw is None:
            return True
        if raw.get("edit_state") == "På vent":
            excluded[article_id] = K_ON_HOLD_REASON
        elif not has_productive_content(raw):
            excluded[article_id] = K_NO_CONTENT_REASON
        else:
            embedded_by_id[article_id] = tuple(embedded_article_ids(raw))
        return article_id not in excluded

    roots = frozenset(aid for aid in listed if is_root(aid))
    published: set[int] = set()
    queue = sorted(roots)
    while queue:
        article_id = queue.pop()
        if article_id in published:
            continue
        published.add(article_id)
        children = embedded_by_id.get(article_id)
        if children is None:
            raw = load(article_id)
            children = tuple(embedded_article_ids(raw)) if raw is not None else ()
        queue.extend(child for child in children if child not in published)
    return frozenset(published), excluded


def _content_elements(definitions: Any) -> Iterator[dict]:
    for definition in definitions or []:
        for element in definition.get("elements", []):
            if element.get("type_") == "definition":
                yield from _content_elements([element])
            else:
                yield element
        yield from _content_elements(definition.get("definitions"))


def _is_pointer_only(element: dict) -> bool:
    items = element.get("items") or []
    return (
        element.get("type_") == "explanation"
        and any(item.get("type_") == "relation" for item in items)
        and all(item.get("type_") in {"relation", "article_ref"} for item in items)
        and set(element.get("content", "")) <= _PLACEHOLDER_OR_SEPARATOR
    )
