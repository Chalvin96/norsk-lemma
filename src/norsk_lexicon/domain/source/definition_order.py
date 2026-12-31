"""Read editorial display order without changing published definition order."""

import csv
from pathlib import Path
from typing import Any

from norsk_lexicon.domain.source.interpret import parse_article
from norsk_lexicon.domain.source.model import render_norwegian


def load_definition_order(path: Path) -> dict[int, list[int]]:
    orders = {}
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["article_id", "source_ids"]:
            raise ValueError("definition order CSV requires article_id,source_ids columns")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("definition order CSV has missing or extra columns")
            article_id = int(row["article_id"])
            source_ids = [int(value) for value in row["source_ids"].split()]
            if (
                article_id <= 0
                or article_id in orders
                or not source_ids
                or len(source_ids) != len(set(source_ids))
                or any(value <= 0 for value in source_ids)
            ):
                raise ValueError(f"invalid definition order for article {article_id}")
            orders[article_id] = source_ids
    return orders


def validate_definition_orders(orders: dict[int, list[int]], articles: list[tuple]) -> None:
    available = dict(articles)
    for article_id, source_ids in orders.items():
        if article_id not in available:
            raise ValueError(f"unknown definition order article {article_id}")
        nodes = list(_collect_display_meanings(parse_article(available[article_id]).definitions))
        if len({node.source_id for node in nodes}) != len(nodes):
            raise ValueError(f"ambiguous source IDs in definition order for article {article_id}")
        actual = {meaning.source_id for meaning in nodes}
        if set(source_ids) != actual:
            raise ValueError(
                f"definition order must include every source ID for article {article_id}"
            )


def collect_unknown_definition_ids(raw_article: dict[str, Any], order: list[int]) -> list[int]:
    known = {
        meaning.source_id
        for meaning in _collect_display_meanings(parse_article(raw_article).definitions)
    }
    return [source_id for source_id in order if source_id not in known]


def _collect_display_meanings(meanings):
    for meaning in meanings:
        if (
            any(render_norwegian(e.segments).text.strip() for e in meaning.explanations)
            or meaning.examples
        ):
            yield meaning
        else:
            yield from _collect_display_meanings(meaning.definitions)
