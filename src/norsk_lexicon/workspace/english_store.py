from __future__ import annotations

import json
from pathlib import Path

from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import English, EnglishStore
from norsk_lexicon.domain.source.errors import SourceMarkupError
from norsk_lexicon.formats.paths import K_REPO_ROOT
from norsk_lexicon.workspace.atomic import file_lock, write_text_atomically

K_DEFAULT_STORE = K_REPO_ROOT / "data/english"
K_SHARD_COUNT = 128


def load_article_store(root: Path, article_id: int) -> EnglishStore:
    return EnglishStore(_load_shard(root, article_id % K_SHARD_COUNT))


def load_whole_store(root: Path) -> EnglishStore:
    return EnglishStore(
        {
            key: value
            for shard in range(K_SHARD_COUNT)
            for key, value in _load_shard(root, shard).items()
        }
    )


def with_editorial_words(store: EnglishStore, words_dir: Path | None) -> EnglishStore:
    """Add the authored editorial-word cells that export reads next to the store."""
    from norsk_lexicon.domain.english.store import import_editorial

    authored = {}
    if words_dir is not None:
        for path in sorted(words_dir.glob("*.json")):
            entry = json.loads(path.read_bytes())
            if all("sense" in row for row in entry["definitions"]):
                authored.update(import_editorial(entry))
    return EnglishStore({**store.cells, **authored})


def write_store(root: Path, cells: dict[Occurrence, English]) -> None:
    with _hold_store_lock(root):
        if any(path.name != ".store.lock" for path in root.iterdir()):
            raise ValueError("English import destination must be empty")
        _write_shards(root, cells, range(K_SHARD_COUNT))


def merge_store(
    root: Path, cells: dict[Occurrence, English], *, replace=False, build_cells=None
) -> None:
    """Merge cells by key; a cell without English never replaces one that has it."""
    with _hold_store_lock(root):
        shards = sorted({key.article_id % K_SHARD_COUNT for key in cells})
        existing = (
            {}
            if replace
            else {key: value for shard in shards for key, value in _load_shard(root, shard).items()}
        )
        if build_cells is not None:
            cells = build_cells(EnglishStore(existing))
        existing.update(
            {
                key: value
                for key, value in cells.items()
                if value.text is not None or key not in existing or existing[key].text is None
            }
        )
        if not any(root.glob("*.jsonl")):
            shards = list(range(K_SHARD_COUNT))
        _write_shards(root, existing, shards)


def parse_store_row(row):
    if len(row) != 13:
        raise ValueError("compact store row must contain 13 fields")
    key = Occurrence(*row[:6])
    return key, English(
        row[6], row[7], row[8], tuple(tuple(s) for s in row[9]), row[10], row[11], tuple(row[12])
    )


def load_shard_file(path: Path) -> dict[Occurrence, English]:
    cells = {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                key, value = parse_store_row(row)
                if key in cells:
                    raise SourceMarkupError(
                        f"article {key.article_id} path {key.path} duplicate store cell"
                    )
                cells[key] = value
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise SourceMarkupError(f"invalid English store shard {path}: {exc}") from exc
    return cells


def prune_articles(root: Path, namespace: str, allowed_ids: set[int] | frozenset[int]) -> int:
    """Remove excluded article cells through the deterministic, atomic shard writer."""
    with _hold_store_lock(root):
        cells = load_whole_store(root).cells
        kept = {
            key: value
            for key, value in cells.items()
            if key.namespace != namespace or key.article_id in allowed_ids
        }
        _write_shards(root, kept, range(K_SHARD_COUNT))
        return len(cells) - len(kept)


def _hold_store_lock(root: Path):
    return file_lock(root / ".store.lock")


def _write_shards(root, cells, shards):
    rows_by_shard = {index: [] for index in shards}
    for key, value in cells.items():
        rows_by_shard[key.article_id % K_SHARD_COUNT].append(
            [
                *vars(key).values(),
                value.text,
                value.provenance,
                value.fingerprint,
                value.spans,
                value.headword,
                value.reason,
                value.segments,
            ]
        )
    for index, rows in rows_by_shard.items():
        text = "".join(
            json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
            for row in sorted(rows, key=lambda r: r[:6])
        )
        path = root / f"{index:02x}.jsonl"
        if path.exists() and path.read_text(encoding="utf-8") == text:
            continue
        write_text_atomically(path, text)


def _load_shard(root: Path, shard: int):
    path = root / f"{shard:02x}.jsonl"
    if not path.exists():
        if any(root.glob("*.jsonl")):
            raise SourceMarkupError(f"English store shard missing: {path}")
        return {}
    return load_shard_file(path)
