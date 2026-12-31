"""Load immutable concepts with frozen renderer expansions and upstream classes."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from types import MappingProxyType

from norsk_lexicon.domain.source.errors import SourceMarkupError
from norsk_lexicon.resources import resource

K_CONCEPTS_PATH = resource("policy/ordbokene_concepts_bm_enriched.json")


@dataclass(frozen=True)
class Concept:
    id: str
    expansion: str
    concept_class: str | None


class ConceptCatalog:
    """Immutable lookup from concept id to expansion and class."""

    def __init__(self, concepts: dict[str, Concept]) -> None:
        self._concepts = MappingProxyType(dict(concepts))

    def __contains__(self, concept_id: object) -> bool:
        return concept_id in self._concepts

    def __len__(self) -> int:
        return len(self._concepts)

    def concept(self, concept_id: object) -> Concept:
        try:
            return self._concepts[concept_id]  # type: ignore[index]
        except (KeyError, TypeError) as exc:
            raise SourceMarkupError(f"unknown concept id: {concept_id!r}") from exc

    def expansion(self, concept_id: object) -> str:
        return self.concept(concept_id).expansion


@cache
def load_concept_catalog() -> ConceptCatalog:
    """Load the enriched table once per process."""
    return _load_table()


def _load_table() -> ConceptCatalog:
    try:
        entries = json.loads(K_CONCEPTS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SourceMarkupError(f"cannot load concept catalog: {exc}") from exc
    if not isinstance(entries, dict):
        raise SourceMarkupError("concept catalog must be an object")
    concepts: dict[str, Concept] = {}
    classes = {None, "entity", "grammar", "rhetoric", "domain", "temporal", "relation", "language"}
    for concept_id, entry in entries.items():
        if not isinstance(concept_id, str) or not isinstance(entry, dict):
            raise SourceMarkupError(f"malformed concept entry: {concept_id!r}")
        if set(entry) != {"class", "expansion"} or not isinstance(entry["expansion"], str):
            raise SourceMarkupError(f"malformed concept entry: {concept_id!r}")
        concept_class = entry["class"]
        if not isinstance(concept_class, (str, type(None))) or concept_class not in classes:
            raise SourceMarkupError(f"malformed concept class: {concept_id!r}")
        concepts[concept_id] = Concept(concept_id, entry["expansion"], concept_class)
    return ConceptCatalog(concepts)
