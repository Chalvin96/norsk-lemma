"""Frequency ranks for exported lemmas.

Reads ``data/frequency/ranks.csv``, which names the exact entry behind each rank,
and writes ``frequency_rank`` onto the exported lemmas in place. The list is our own
ranking of the dictionary by the National Library of Norway's CC0 word counts; see
``data/frequency/README.md`` for its sources and method.

Every listed entry must exist in the export with the same spelling and POS, so a
dictionary update that moves or drops an entry stops the stage before any write.
Shell ``points_to`` targets inherit the lowest parent rank; a child keeps a better one.
"""

from __future__ import annotations

import csv
import json
import logging
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from norsk_lexicon.application.operations.export.editorial import K_EDITORIAL_SOURCE
from norsk_lexicon.workspace.atomic import write_text_atomically

logger = logging.getLogger(__name__)

EntryId = tuple[int, int] | tuple[str, int]
K_RANK_FIELDS = ["rank", "entry_id", "lemma", "pos"]
K_SOURCE = "National Library of Norway n-grams 2026 (books and newspapers), CC0 1.0"
K_CHUNK_SIZE = 256
K_MIN_PARALLEL_FILES = 500
K_MAX_LISTED_PROBLEMS = 20


@dataclass(frozen=True)
class RankRow:
    rank: int
    lemma: str
    pos: str


@dataclass(frozen=True)
class ExportedLemma:
    identity: EntryId | None
    lemma: str
    pos: str
    has_rank: bool
    rank: int | None


@dataclass(frozen=True)
class ExportedArticle:
    path: Path
    source: str
    article_id: int
    lemmas: tuple[ExportedLemma, ...]
    points_to: tuple[tuple[int, str], ...]


def find_entry_identity(payload: dict[str, Any], lemma: dict[str, Any]) -> EntryId | None:
    """The ranks.csv identity of one exported lemma, or None when its ids are missing."""
    identity = payload["id"]
    if identity["source"] == K_EDITORIAL_SOURCE:
        editorial_id = identity["value"]
        return (K_EDITORIAL_SOURCE, editorial_id) if type(editorial_id) is int else None
    article_id, lemma_id = identity["value"], lemma.get("source_lemma_id")
    return (article_id, lemma_id) if type(article_id) is int and type(lemma_id) is int else None


def format_entry_id(identity: EntryId) -> str:
    return f"{identity[0]}:{identity[1]}"


def parse_entry_id(token: str) -> EntryId | None:
    parts = token.split(":")
    if len(parts) != 2 or not (parts[1].isascii() and parts[1].isdigit()):
        return None
    if parts[0] == K_EDITORIAL_SOURCE:
        return (K_EDITORIAL_SOURCE, int(parts[1])) if int(parts[1]) > 0 else None
    if parts[0].isascii() and parts[0].isdigit():
        return int(parts[0]), int(parts[1])
    return None


def load_ranks(path: Path) -> dict[EntryId, RankRow]:
    """Read and validate ``ranks.csv``; entries of one word may share a rank."""
    ranks: dict[EntryId, RankRow] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != K_RANK_FIELDS:
            raise ValueError(f"{path}: expected columns {','.join(K_RANK_FIELDS)}")
        for line, row in enumerate(reader, start=2):
            prefix = f"{path}:{line}"
            if None in row or any(not value for value in row.values()):
                raise ValueError(f"{prefix}: missing or extra columns")
            if not (row["rank"].isascii() and row["rank"].isdigit()) or int(row["rank"]) < 1:
                raise ValueError(f"{prefix}: rank must be a positive integer, got {row['rank']!r}")
            identity = parse_entry_id(row["entry_id"])
            if identity is None:
                raise ValueError(
                    f"{prefix}: expected article_id:lemma_id or editorial:<editorial_id>, "
                    f"got {row['entry_id']!r}"
                )
            if identity in ranks:
                raise ValueError(f"{prefix}: duplicate entry {row['entry_id']!r}")
            ranks[identity] = RankRow(int(row["rank"]), row["lemma"], row["pos"])
    return ranks


def run(
    lemma_dir: Path,
    ranks_csv: Path,
    report_path: Path | None = None,
    dry_run: bool = False,
    editorial_dir: Path | None = None,
    workers: int = 1,
) -> dict[str, Any]:
    """Annotate every lemma under ``lemma_dir`` and ``editorial_dir`` with ``frequency_rank``.

    Unranked lemmas get an explicit null, so removed rows leave no stale rank.
    """
    _validate_report_path(report_path, ranks_csv, lemma_dir, editorial_dir)
    ranks = load_ranks(ranks_csv)
    items = [(path, False) for path in sorted(lemma_dir.glob("*.json"))]
    if editorial_dir is not None:
        items += [(path, True) for path in sorted(editorial_dir.glob("*.json"))]
    logger.info("frequency — %d ranked entries, %d lemma files", len(ranks), len(items))

    articles = _map_chunks(_scan_article, items, workers)
    _validate_entries(ranks, articles)
    final = _build_final_ranks(ranks, articles)
    changed = [
        (article.path, article_ranks)
        for article, article_ranks in zip(articles, final, strict=True)
        if any(
            not lemma.has_rank or lemma.rank != rank
            for lemma, rank in zip(article.lemmas, article_ranks, strict=True)
        )
    ]
    if not dry_run:
        _map_chunks(_write_ranks, changed, workers)

    report = {
        "source": K_SOURCE,
        "ranked_entries": len(ranks),
        "lemmas_ranked": sum(rank is not None for row in final for rank in row),
        "mode": "dry_run" if dry_run else "annotate",
    }
    logger.info("frequency — %d lemmas ranked", report["lemmas_ranked"])
    if report_path is not None and not dry_run:
        write_text_atomically(report_path, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


def _map_chunks(function, items: list, workers: int) -> list:
    if workers <= 1 or len(items) <= K_MIN_PARALLEL_FILES:
        return [function(item) for item in items]
    chunks = [items[i : i + K_CHUNK_SIZE] for i in range(0, len(items), K_CHUNK_SIZE)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return [row for rows in pool.map(partial(_run_chunk, function), chunks) for row in rows]


def _run_chunk(function, chunk: list) -> list:
    return [function(item) for item in chunk]


def _scan_article(item: tuple[Path, bool]) -> ExportedArticle:
    path, is_editorial_dir = item
    payload = json.loads(path.read_text(encoding="utf-8"))
    source = payload["id"]["source"]
    if (source == K_EDITORIAL_SOURCE) != is_editorial_dir:
        expected = "export/editorial" if source == K_EDITORIAL_SOURCE else "export/lemma"
        raise ValueError(f"{path}: source {source!r} belongs in {expected}")
    return ExportedArticle(
        path=path,
        source=source,
        article_id=payload["id"]["value"],
        lemmas=tuple(
            ExportedLemma(
                identity=find_entry_identity(payload, lemma),
                lemma=lemma.get("lemma") or "",
                pos=lemma.get("pos") or "",
                has_rank="frequency_rank" in lemma,
                rank=lemma.get("frequency_rank"),
            )
            for lemma in payload.get("lemmas", [])
        ),
        points_to=tuple(
            (pointer["article_id"], pointer["lemma"]) for pointer in payload.get("points_to", [])
        ),
    )


def _validate_entries(ranks: dict[EntryId, RankRow], articles: list[ExportedArticle]) -> None:
    exported: dict[EntryId, ExportedLemma] = {}
    for article in articles:
        for lemma in article.lemmas:
            if lemma.identity is None:
                continue
            if lemma.identity in exported:
                raise ValueError(f"duplicate export article/lemma identity {lemma.identity!r}")
            exported[lemma.identity] = lemma
    problems = []
    for identity, row in ranks.items():
        found = exported.get(identity)
        if found is None:
            problems.append(f"{format_entry_id(identity)} ({row.lemma}/{row.pos}) is not exported")
        elif (found.lemma, found.pos) != (row.lemma, row.pos):
            problems.append(
                f"{format_entry_id(identity)} is {found.lemma}/{found.pos}, "
                f"listed as {row.lemma}/{row.pos}"
            )
    if problems:
        shown = "; ".join(problems[:K_MAX_LISTED_PROBLEMS])
        raise ValueError(f"{len(problems)} ranked entries do not match the export: {shown}")


def _build_final_ranks(
    ranks: dict[EntryId, RankRow], articles: list[ExportedArticle]
) -> list[tuple[int | None, ...]]:
    """One rank or None per lemma, after shells hand their rank to their targets."""

    def get_listed_rank(lemma: ExportedLemma) -> int | None:
        row = ranks.get(lemma.identity) if lemma.identity is not None else None
        return row.rank if row is not None else None

    sources = [article for article in articles if article.source != K_EDITORIAL_SOURCE]
    best = {}
    for article in sources:
        listed = [rank for lemma in article.lemmas if (rank := get_listed_rank(lemma)) is not None]
        if listed:
            best[article.article_id] = min(listed)
    targets = {(article.article_id, lemma.lemma) for article in sources for lemma in article.lemmas}
    edges = [
        (article.article_id, target)
        for article in sources
        for target in article.points_to
        if target in targets
    ]
    inherited = _build_inherited_ranks(best, edges)
    return [
        tuple(
            min(
                (
                    rank
                    for rank in (
                        get_listed_rank(lemma),
                        inherited.get((article.article_id, lemma.lemma))
                        if article.source != K_EDITORIAL_SOURCE
                        else None,
                    )
                    if rank is not None
                ),
                default=None,
            )
            for lemma in article.lemmas
        )
        for article in articles
    ]


def _build_inherited_ranks(
    best: dict[int, int], edges: list[tuple[int, tuple[int, str]]]
) -> dict[tuple[int, str], int]:
    """Follow shell pointers until no target improves; chains and cycles settle."""
    article_ranks = dict(best)
    inherited: dict[tuple[int, str], int] = {}
    is_changed = True
    while is_changed:
        is_changed = False
        for parent_id, target in edges:
            rank = article_ranks.get(parent_id)
            if rank is None or rank >= inherited.get(target, rank + 1):
                continue
            inherited[target] = rank
            article_ranks[target[0]] = min(rank, article_ranks.get(target[0], rank))
            is_changed = True
    return inherited


def _write_ranks(item: tuple[Path, tuple[int | None, ...]]) -> None:
    path, ranks = item
    payload = json.loads(path.read_text(encoding="utf-8"))
    annotated = {
        **payload,
        "lemmas": [
            {**lemma, "frequency_rank": rank}
            for lemma, rank in zip(payload.get("lemmas", []), ranks, strict=True)
        ],
    }
    write_text_atomically(
        path, json.dumps(annotated, ensure_ascii=False, indent=2) + "\n", sync=False
    )


def _validate_report_path(report_path, ranks_csv, lemma_dir, editorial_dir) -> None:
    if report_path is None:
        return
    report = report_path.resolve()
    export_dirs = [path.resolve() for path in (lemma_dir, editorial_dir) if path is not None]
    if report == ranks_csv.resolve() or any(report.is_relative_to(path) for path in export_dirs):
        raise ValueError(f"frequency report path {report} would overwrite an input or export")
