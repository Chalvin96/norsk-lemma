"""Pronunciation kept beside the source articles instead of inside them.

The article cache holds Ordbøkene's files exactly as fetched. Pronunciation lives in
`<articles_dir>/../pronunciation/<hh>.jsonl`: one row per pronunciation list,
`[article_id, json_pointer, form, pronunciation]`, sharded by article ID modulo 128.
`form` is the word form or lemma the list belongs to; a row applies only while the
article still has that form at that place, so an upstream change cannot attach a
pronunciation to a different word. Rows survive a re-fetch where the form is unchanged,
which is the result pronounce would compute again from the same lexica.
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

K_OVERLAY_SHARDS = 128
K_FIELD = "pronunciation"

Overlay = dict[int, dict[str, tuple[str | None, Any]]]

_cache: dict[Path, tuple[tuple, Overlay]] = {}


def overlay_root(articles_dir: Path) -> Path:
    return articles_dir.parent / "pronunciation"


def _form(parent: dict[str, Any]) -> str | None:
    value = parent.get("word_form", parent.get("lemma"))
    return value if isinstance(value, str) else None


def _walk(value: Any, pointer: str) -> Iterator[tuple[str, dict[str, Any]]]:
    if isinstance(value, dict):
        if K_FIELD in value:
            yield f"{pointer}/{K_FIELD}", value
        for key, child in value.items():
            if key != K_FIELD:
                yield from _walk(child, f"{pointer}/{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, f"{pointer}/{index}")


def collect_rows(article_id: int, data: dict[str, Any]) -> list[list[Any]]:
    """Every pronunciation list in the article, with the form it belongs to."""
    rows = [
        [article_id, pointer, _form(parent), parent[K_FIELD]] for pointer, parent in _walk(data, "")
    ]
    return sorted(rows, key=lambda row: row[1])


def _signature(root: Path) -> tuple:
    if not root.is_dir():
        return ()
    entries = []
    with os.scandir(root) as directory:
        for entry in directory:
            if entry.name.endswith(".jsonl") and entry.is_file():
                stat = entry.stat()
                entries.append((entry.name, stat.st_mtime_ns, stat.st_size))
    return tuple(sorted(entries))


def load_overlay(articles_dir: Path, *, revalidate: bool = True) -> Overlay:
    """Load the overlay, reusing the cached copy while its shards are unchanged.

    revalidate=False skips the per-call file check; callers use it only when concurrent
    writes cannot touch the articles they read (each pronounce worker owns its articles).
    """
    root = overlay_root(articles_dir)
    cached = _cache.get(root)
    if cached and not revalidate:
        return cached[1]
    signature = _signature(root) if root.is_dir() else ()
    if cached and cached[0] == signature:
        return cached[1]
    overlay: Overlay = {}
    for shard in sorted(root.glob("*.jsonl")) if root.is_dir() else ():
        for line in shard.read_text(encoding="utf-8").split("\n"):
            if line:
                article_id, pointer, form, value = json.loads(line)
                overlay.setdefault(article_id, {})[pointer] = (form, value)
    _cache[root] = (signature, overlay)
    return overlay


def apply_overlay(article_id: int, data: dict[str, Any], overlay: Overlay) -> dict[str, Any]:
    """Return a copy of the article with every still-valid pronunciation row applied."""
    rows = overlay.get(article_id)
    if not rows:
        return data
    result = data
    for pointer, (form, value) in rows.items():
        parent = _parent(result, pointer)
        if parent is not None and _form(parent) == form:
            result = _copy_on_write_set(result, pointer, copy.deepcopy(value))
    return result


def _copy_on_write_set(data: Any, pointer: str, value: Any) -> Any:
    """Set one JSON-pointer value while copying only its container path."""
    parts = pointer.split("/")[1:]
    if not parts:
        return value

    def update(node: Any, index: int) -> Any:
        if isinstance(node, dict):
            key = parts[index]
            result = dict(node)
            if index == len(parts) - 1:
                result[key] = value
            elif key in node:
                result[key] = update(node[key], index + 1)
            else:
                return node
            return result
        if isinstance(node, list) and parts[index].isdigit():
            position = int(parts[index])
            if position >= len(node):
                return node
            updated = list(node)
            if index == len(parts) - 1:
                updated[position] = value
            else:
                updated[position] = update(node[position], index + 1)
            return updated
        return node

    return update(data, 0)


def _parent(data: Any, pointer: str) -> dict[str, Any] | None:
    parts = pointer.split("/")[1:-1]
    node = data
    for part in parts:
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return None
    return node if isinstance(node, dict) else None


def read_source_article(
    path: Path, overlay: Overlay | None = None, *, revalidate: bool = True
) -> dict[str, Any]:
    """Read a cached article file with its pronunciation overlay applied."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and type(data.get("article_id")) is int:
        overlay = load_overlay(path.parent, revalidate=revalidate) if overlay is None else overlay
        return apply_overlay(data["article_id"], data, overlay)
    return data


def invalidate(articles_dir: Path) -> None:
    _cache.pop(overlay_root(articles_dir), None)
