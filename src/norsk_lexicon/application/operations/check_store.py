"""Validate the persisted format of English store shards."""

from __future__ import annotations

import json
import re
from pathlib import Path

from norsk_lexicon.domain.source.errors import SourceMarkupError
from norsk_lexicon.workspace.english_store import K_SHARD_COUNT, load_shard_file

K_SHARD_NAME = re.compile(r"[0-9a-f]{2}\.jsonl")


def check_store(store_path: Path, shards: tuple[Path, ...] = ()) -> dict[str, int]:
    """Check the given shard files, or every shard of the store when none are given."""
    paths = shards or _list_store_shards(store_path)
    return {"shards": len(paths), "rows": sum(_check_shard(path) for path in paths)}


def _list_store_shards(store_path: Path) -> tuple[Path, ...]:
    expected = {f"{index:02x}.jsonl" for index in range(K_SHARD_COUNT)}
    found = {path.name for path in store_path.glob("*.jsonl")}
    if expected != found:
        raise SourceMarkupError(
            f"English store {store_path} has missing or unexpected shards: "
            f"{', '.join(sorted(expected ^ found))}"
        )
    return tuple(store_path / name for name in sorted(expected))


def _check_shard(path: Path) -> int:
    if not K_SHARD_NAME.fullmatch(path.name) or int(path.stem, 16) >= K_SHARD_COUNT:
        raise SourceMarkupError(f"invalid English store shard name: {path}")
    cells = load_shard_file(path)
    previous = None
    for key, value in cells.items():
        order = tuple(vars(key).values())
        if key.article_id % K_SHARD_COUNT != int(path.stem, 16):
            raise SourceMarkupError(f"{path}: article {key.article_id} is in the wrong shard")
        if previous is not None and order <= previous:
            raise SourceMarkupError(f"{path}: article {key.article_id} rows are not sorted")
        if value.provenance == "generated" and value.fingerprint is None:
            raise SourceMarkupError(
                f"{path}: article {key.article_id} has generated English without a fingerprint"
            )
        if value.segments and (
            value.text is None or _read_segment_text(value.segments) != value.text
        ):
            raise SourceMarkupError(
                f"{path}: article {key.article_id} has invalid English segments"
            )
        previous = order
    return len(cells)


def _read_segment_text(segments: tuple[str, ...]) -> str | None:
    """Join the text of the stored segments, or None when one cannot be read."""
    try:
        return "".join(json.loads(segment)["text"] for segment in segments)
    except (ValueError, TypeError, KeyError):
        return None
