"""Declare publication explicitly when writing synthetic source fixtures."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from norsk_lexicon.domain.source.source import SourceLookup

PRODUCTIVE_BODY = {
    "definitions": [
        {"type_": "definition", "elements": [{"type_": "explanation", "content": "x", "items": []}]}
    ]
}
"""Minimal body an article needs to be admitted: one explanation."""


def write_published_source(path, content, **kwargs):
    result = path.write_text(content, **kwargs)
    raw = json.loads(content)
    if not isinstance(raw, dict) or type(raw.get("article_id")) is not int:
        return result
    list_path = path.parent / ".published-list"
    entries = json.loads(list_path.read_bytes()) if list_path.exists() else []
    ids = {row[0] for row in entries}
    ids.add(raw["article_id"])
    list_path.write_text(json.dumps([[aid, "fixture", 1, "t"] for aid in sorted(ids)]))
    return result


def declare_publication(directory):
    directory.mkdir(parents=True, exist_ok=True)
    ids = {1}
    for path in directory.glob("*.json"):
        raw = json.loads(path.read_bytes())
        if isinstance(raw, dict) and type(raw.get("article_id")) is int:
            ids.add(raw["article_id"])
    (directory / ".published-list").write_text(
        json.dumps([[aid, "fixture", 1, "t"] for aid in sorted(ids)])
    )


class EveryId(frozenset):
    def __contains__(self, item):
        return True


@dataclass(frozen=True)
class FakeLookup(SourceLookup):
    """A typed lookup over in-memory articles."""

    articles: Callable[[int], dict | None] = lambda article_id: None

    def __call__(self, article_id):
        return self.articles(article_id)


def admitting(articles, *admitted_ids):
    """Wrap a callable or mapping into a typed lookup that admits exactly the given ids."""
    getter = articles.get if hasattr(articles, "get") else articles
    return FakeLookup(Path("."), {}, admitted_ids=frozenset(admitted_ids), articles=getter)


def admit_all(articles):
    """Wrap an in-memory lookup so every referenced article counts as admitted."""
    if hasattr(articles, "admitted_ids"):
        return articles
    getter = articles.get if hasattr(articles, "get") else articles
    return FakeLookup(Path("."), {}, admitted_ids=EveryId(), articles=getter)
