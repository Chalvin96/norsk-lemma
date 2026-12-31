from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from norsk_lexicon.domain.source.io import iter_exploded
from norsk_lexicon.domain.source.pronunciation_overlay import read_source_article

K_ARTICLE_CACHE_SIZE = 4096


@dataclass(frozen=True)
class SourceLookup:
    root: Path
    inline: dict
    fixed_expression_ids: frozenset[int] = frozenset()
    ambiguous_lemmas: frozenset[str] = frozenset()
    admitted_ids: frozenset[int] = frozenset()
    revalidate_overlay: bool = True
    _article_cache: dict[int, dict] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _target_cache: dict[tuple[int, int | None], dict] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def __reduce__(self):
        return (
            SourceLookup,
            (
                self.root,
                self.inline,
                self.fixed_expression_ids,
                self.ambiguous_lemmas,
                self.admitted_ids,
                self.revalidate_overlay,
            ),
        )

    def __call__(self, article_id):
        if article_id not in self.admitted_ids:
            return None
        if not self.revalidate_overlay and article_id in self._article_cache:
            raw = self._article_cache[article_id]
        else:
            path = self.root / f"{article_id}.json"
            if not path.exists():
                raw = None
            elif not self.revalidate_overlay:
                raw = read_source_article(path, revalidate=False)
            else:
                raw = read_source_article(path)
            if not self.revalidate_overlay:
                _cache_put(self._article_cache, article_id, raw, K_ARTICLE_CACHE_SIZE)
        return raw if raw and raw.get("lemmas") else self.inline.get(article_id, raw)


def _cache_put(cache: dict, key, value, limit: int) -> None:
    if len(cache) >= limit:
        cache.pop(next(iter(cache)))
    cache[key] = value


def build_source_lookup(root: Path) -> SourceLookup:
    admitted = _load_admission(root)
    exploded = iter_exploded(root, strict=True, published=admitted)
    return build_source_lookup_from_exploded(root, exploded, admitted)


def build_source_lookup_from_exploded(
    root: Path,
    exploded,
    admitted_ids: frozenset[int],
    *,
    revalidate_overlay: bool = True,
) -> SourceLookup:
    inline: dict[int, dict[str, Any]] = {}
    fixed_expression_ids: set[int] = set()
    lemma_articles: dict[str, set[int]] = {}
    for aid, source in exploded:
        if (
            not (root / f"{aid}.json").exists()
            or not source.get("lemmas")
            or "_parent_article_id" in source
        ):
            inline[aid] = source
        for lemma in source.get("lemmas", []):
            lemma_articles.setdefault(lemma["lemma"], set()).add(aid)
        fixed_expression_ids.update(collect_fixed_expression_ids(source.get("body", {})))
    ambiguous = frozenset(lemma for lemma, ids in lemma_articles.items() if len(ids) > 1)
    return SourceLookup(
        root,
        inline,
        frozenset(fixed_expression_ids),
        ambiguous,
        admitted_ids,
        revalidate_overlay,
    )


def _load_admission(root: Path) -> frozenset[int]:
    from norsk_lexicon.domain.source.published import load_admission

    return load_admission(root)


def collect_fixed_expression_ids(value):
    if isinstance(value, list):
        for child in value:
            yield from collect_fixed_expression_ids(child)
    elif isinstance(value, dict):
        if value.get("type_") == "sub_article":
            yield value["article_id"]
        for key, child in value.items():
            if key != "article":
                yield from collect_fixed_expression_ids(child)
