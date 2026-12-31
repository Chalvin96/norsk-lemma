"""Read-only refresh report: what an Ordbøkene update means for data/editorial and ranks.csv."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from norsk_lexicon.application.operations.export.editorial import load_editorial_words
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.source.definition_order import (
    collect_unknown_definition_ids,
    load_definition_order,
)
from norsk_lexicon.domain.source.io import explode
from norsk_lexicon.domain.source.spelling_aliases import load_aliases


def build_editorial_report(
    *,
    lemma_dir: Path,
    editorial_export_dir: Path,
    editorial_words_dir: Path,
    ranks_csv: Path,
    definition_order_path: Path,
    articles_dir: Path,
    aliases_path: Path | None = None,
) -> dict[str, list[dict[str, Any]]]:
    export_ids, ordbokene_by_key = _read_ordbokene_exports(lemma_dir)
    export_ids |= _read_editorial_export_ids(editorial_export_dir)
    aliases = load_aliases(aliases_path) if aliases_path is not None else []
    return {
        "missing_alias_targets": [row for row in aliases if row["target"] not in export_ids],
        "editorial_words_in_ordbokene": _collect_editorial_words_in_ordbokene(
            load_editorial_words(editorial_words_dir, store=EnglishStore({})), ordbokene_by_key
        ),
        "missing_entry_ids": _load_missing_entry_ids(ranks_csv, export_ids),
        "definition_order_problems": _load_definition_order_problems(
            load_definition_order(definition_order_path), articles_dir
        ),
    }


def _read_ordbokene_exports(lemma_dir: Path) -> tuple[set[str], dict[tuple[str, str], list[str]]]:
    export_ids: set[str] = set()
    ordbokene_by_key: dict[tuple[str, str], list[str]] = {}
    for path in sorted(lemma_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        article_id = payload["id"]["value"]
        for lemma in payload.get("lemmas", []):
            entry_id = f"{article_id}:{lemma['source_lemma_id']}"
            export_ids.add(entry_id)
            key = (lemma.get("lemma"), lemma.get("pos"))
            ordbokene_by_key.setdefault(key, []).append(entry_id)
    return export_ids, ordbokene_by_key


def _read_editorial_export_ids(editorial_export_dir: Path) -> set[str]:
    return {
        f"editorial:{json.loads(path.read_text(encoding='utf-8'))['id']['value']}"
        for path in editorial_export_dir.glob("*.json")
    }


def _collect_editorial_words_in_ordbokene(
    editorial_words: list[dict[str, Any]], ordbokene_by_key: dict[tuple[str, str], list[str]]
) -> list[dict[str, Any]]:
    findings = []
    for payload in editorial_words:
        lemma = payload["lemmas"][0]
        matches = ordbokene_by_key.get((lemma["lemma"], lemma["pos"]))
        if matches:
            findings.append(
                {
                    "editorial_id": payload["id"]["value"],
                    "lemma": lemma["lemma"],
                    "pos": lemma["pos"],
                    "ordbokene_entry_ids": matches,
                }
            )
    return findings


def _load_missing_entry_ids(ranks_csv: Path, export_ids: set[str]) -> list[dict[str, Any]]:
    findings = []
    with ranks_csv.open(encoding="utf-8", newline="") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            if row["entry_id"] not in export_ids:
                findings.append(
                    {
                        "line": line,
                        "lemma": row["lemma"],
                        "pos": row["pos"],
                        "entry_id": row["entry_id"],
                    }
                )
    return findings


def _load_definition_order_problems(
    definition_order: dict[int, list[int]], articles_dir: Path
) -> list[dict[str, Any]]:
    if not definition_order:
        return []
    articles = {
        article_id: raw
        for article_id, raw in explode(articles_dir)
        if article_id in definition_order
    }
    findings: list[dict[str, Any]] = []
    for article_id, order in definition_order.items():
        raw = articles.get(article_id)
        if raw is None:
            findings.append({"article_id": article_id, "missing_article": True})
            continue
        unknown = collect_unknown_definition_ids(raw, order)
        if unknown:
            findings.append({"article_id": article_id, "unknown_definition_ids": unknown})
    return findings
