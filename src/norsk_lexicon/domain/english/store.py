"""Editorial and generated English addressed by source occurrence."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from norsk_lexicon.domain.english.occurrences import (
    Occurrence,
    collect_editorial_occurrences,
)
from norsk_lexicon.domain.source.errors import SourceMarkupError

K_PROVENANCES = frozenset({"editorial", "generated"})
K_FINGERPRINT_PATTERN = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class English:
    text: str | None
    provenance: str
    fingerprint: str | None = None
    spans: tuple[tuple[int, int], ...] = ()
    headword: str | None = None
    reason: str | None = None
    segments: tuple[str, ...] = ()

    def __post_init__(self):
        if (
            (self.text is not None and not isinstance(self.text, str))
            or (self.reason is not None and not isinstance(self.reason, str))
            or self.text == ""
            or (self.text is None and self.provenance != "generated")
            or self.provenance not in K_PROVENANCES
        ):
            raise SourceMarkupError("invalid English store value")
        if self.fingerprint is not None and (
            not isinstance(self.fingerprint, str)
            or not K_FINGERPRINT_PATTERN.fullmatch(self.fingerprint)
        ):
            raise SourceMarkupError("invalid freshness fingerprint")
        if any(
            len(span) != 2
            or any(type(v) is not int for v in span)
            or not 0 <= span[0] < span[1] <= len(self.text or "")
            for span in self.spans
        ):
            raise ValueError("invalid English reference spans")
        if self.headword is not None:
            if not isinstance(self.headword, str) or not isinstance(
                json.loads(self.headword), dict
            ):
                raise ValueError("headword must encode an object")


@dataclass(frozen=True)
class EnglishStore:
    cells: Mapping[Occurrence, English]
    articles: Mapping = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "cells", MappingProxyType(dict(self.cells)))
        articles = {}
        for key, value in self.cells.items():
            articles.setdefault((key.namespace, key.article_id), {})[key] = value
        object.__setattr__(
            self,
            "articles",
            MappingProxyType({k: MappingProxyType(v) for k, v in articles.items()}),
        )

    def __reduce__(self):
        return type(self), (dict(self.cells),)

    def get_article_cells(self, namespace: str, article_id: int):
        return self.articles.get((namespace, article_id), {})


def import_editorial(entry):
    occurrences = collect_editorial_occurrences(entry)
    cells = {}
    for occurrence in occurrences.items:
        key = occurrence.key
        if key.kind == "headword":
            text = entry["primary_translation"]
        else:
            definition = entry["definitions"][int(key.path)]
            text = (
                definition["translation"]
                if key.kind == "definition"
                else definition["examples"][key.position - 1]["en"]
            )
        if text and occurrence.is_translatable:
            cells[key] = English(text, "editorial")
    if all("sense" in row for row in entry["definitions"]):
        key = occurrences.get_occurrence("headword", "lemmas", 0).key
        senses = [
            {
                "meaning_id": str(i),
                "equivalent": entry["primary_translation"],
                "description": row["sense"],
            }
            for i, row in enumerate(entry["definitions"])
        ]
        cells[key] = English(
            entry["primary_translation"],
            "editorial",
            headword=json.dumps({"senses": senses}, ensure_ascii=False),
        )
    return cells
