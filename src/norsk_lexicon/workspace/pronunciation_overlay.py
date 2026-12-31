"""Writes for the pronunciation overlay; reading lives in domain.source.pronunciation_overlay."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from norsk_lexicon.domain.source.pronunciation_overlay import (
    K_OVERLAY_SHARDS,
    apply_overlay,
    collect_rows,
    invalidate,
    load_overlay,
    overlay_root,
    read_source_article,
)
from norsk_lexicon.workspace.atomic import file_lock, write_text_atomically

__all__ = [
    "K_OVERLAY_SHARDS",
    "apply_overlay",
    "collect_rows",
    "load_overlay",
    "overlay_root",
    "read_source_article",
    "write_overlay",
]


def write_overlay(articles_dir: Path, rows_by_article: dict[int, list[list[Any]]]) -> None:
    """Replace the overlay rows of the given articles; other articles keep theirs."""
    root = overlay_root(articles_dir)
    with file_lock(root / ".lock"):
        shards = {article_id % K_OVERLAY_SHARDS for article_id in rows_by_article}
        if not any(root.glob("*.jsonl")):
            shards = set(range(K_OVERLAY_SHARDS))
        for index in sorted(shards):
            path = root / f"{index:02x}.jsonl"
            kept = [
                line
                for line in (path.read_text(encoding="utf-8").split("\n") if path.exists() else ())
                if line and json.loads(line)[0] not in rows_by_article
            ]
            fresh = [
                json.dumps(row, ensure_ascii=False, separators=(",", ":"))
                for article_id, rows in rows_by_article.items()
                if article_id % K_OVERLAY_SHARDS == index
                for row in rows
            ]
            ordered = sorted(kept + fresh, key=lambda line: tuple(json.loads(line)[:2]))
            write_text_atomically(path, "".join(f"{line}\n" for line in ordered))
        invalidate(articles_dir)
