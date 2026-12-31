from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from norsk_lexicon.domain.source.constants import K_KNOWN_POS, K_UD_UPOS
from norsk_lexicon.domain.source.pronunciation_overlay import apply_overlay, load_overlay
from norsk_lexicon.domain.source.published import load_admission

logger = logging.getLogger(__name__)

ExplodedEntry = tuple[int, dict[str, Any]]

# Word-class tags the export can derive a POS from; UD variants such as ADP
# normalize downstream. Transported on inherited lemmas until then.
K_INHERITED_POS_TAGS = K_KNOWN_POS | K_UD_UPOS | {"EXPR"}
# Private key carrying an inline sub-article's word class through inheritance.
K_SUB_ARTICLE_WORD_CLASS = "_sub_article_word_class"


def _iter_raw_articles(
    articles_dir: Path,
    *,
    strict: bool,
    published: frozenset[int],
    sort_numeric: bool = False,
) -> Iterator[tuple[Path, dict[str, Any]]]:
    paths = (
        (path for path in articles_dir.iterdir() if path.suffix == ".json")
        if strict
        else articles_dir.glob("*.json")
    )
    key = (lambda p: int(p.stem) if p.stem.isdigit() else p.stem) if sort_numeric else None
    for file_path in sorted(paths, key=key):
        if file_path.stem.isdigit() and int(file_path.stem) not in published:
            continue
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            if strict:
                raise ValueError(f"cannot read source article {file_path}") from exc
            logger.warning("Skipping %s: %s", file_path.name, exc)
            continue
        if strict and (not isinstance(data, dict) or type(data.get("article_id")) is not int):
            raise ValueError(f"invalid source article: {file_path}")
        if not isinstance(data, dict):
            continue
        yield file_path, data


def _finalize_article(
    data: dict[str, Any],
    inherited: dict[int, tuple[int, list[dict], str | None]],
    overlay: dict[int, dict[str, tuple[str | None, Any]]],
    articles_dir: Path,
) -> Iterator[ExplodedEntry]:
    article_id = data.get("article_id")
    if article_id is None:
        return
    if not data.get("lemmas") and article_id in inherited:
        parent_id, lemmas, word_class = inherited[article_id]
        data = {**data, "lemmas": lemmas, "_parent_article_id": parent_id}
        if word_class and not data.get("word_class"):
            data = {**data, "word_class": word_class}
    if not data.get("lemmas"):
        logger.warning("Withholding lemmaless article %s: no verified child name", article_id)
    data = apply_overlay(article_id, data, overlay)
    yield article_id, data
    yield from _iter_inline_articles(data, articles_dir, article_id, overlay)


def iter_exploded(
    articles_dir: Path,
    *,
    strict: bool = False,
    published: frozenset[int] | None = None,
) -> Iterator[ExplodedEntry]:
    """Stream articles/*.json one file at a time, exploding inline sub-articles.

    Lazy: holds only the current article in memory, so callers that process
    per-file over the full corpus retain only compact
    parent lemma metadata instead of materializing ~100k article dicts at once.
    """
    if strict and not articles_dir.is_dir():
        raise ValueError(f"source directory is missing or unusable: {articles_dir}")
    published = load_admission(articles_dir) if published is None else published
    overlay = load_overlay(articles_dir)
    inherited = collect_inherited_lemmas(articles_dir, strict=strict, published=published)
    for _, data in _iter_raw_articles(
        articles_dir, strict=strict, published=published, sort_numeric=True
    ):
        yield from _finalize_article(data, inherited, overlay, articles_dir)


def explode(
    articles_dir: Path,
    *,
    strict: bool = False,
    published: frozenset[int] | None = None,
) -> list[ExplodedEntry]:
    """Materialize :func:`iter_exploded` into a list with a single disk read per file."""
    if strict and not articles_dir.is_dir():
        raise ValueError(f"source directory is missing or unusable: {articles_dir}")
    published = load_admission(articles_dir) if published is None else published
    overlay = load_overlay(articles_dir)
    loaded: list[tuple[Path, dict[str, Any]]] = []
    candidates: dict[int, dict[str, tuple[int, dict]]] = {}
    for file_path, data in _iter_raw_articles(articles_dir, strict=strict, published=published):
        _collect_candidates_from_raw(data, overlay, candidates)
        loaded.append((file_path, data))
    inherited = {target: _inherited_payload(options) for target, options in candidates.items()}
    loaded.sort(key=lambda item: int(item[0].stem) if item[0].stem.isdigit() else item[0].stem)
    return [
        entry
        for _, data in loaded
        for entry in _finalize_article(data, inherited, overlay, articles_dir)
    ]


def _collect_candidates_from_raw(
    raw: dict[str, Any],
    overlay: dict[int, dict[str, tuple[str | None, Any]]],
    candidates: dict[int, dict[str, tuple[int, dict]]],
) -> None:
    needs_overlay = bool(raw.get("referers")) or any(
        element.get("type_") == "sub_article"
        for element in _walk_elements(raw.get("body", {}).get("definitions", []))
    )
    if type(raw.get("article_id")) is int and needs_overlay:
        raw = apply_overlay(raw["article_id"], raw, overlay)
    parent_id = raw.get("article_id")
    if parent_id is None:
        return
    parent_lemmas = [lm for lm in raw.get("lemmas", []) if isinstance(lm, dict)]
    refs = list(raw.get("referers", []))
    for element in _walk_elements(raw.get("body", {}).get("definitions", [])):
        if element.get("type_") == "sub_article":
            article = element.get("article") or element
            for lemma in _build_inherited_lemmas(
                article.get("lemmas") or element.get("lemmas", [])
            ):
                refs.append(
                    {
                        **lemma,
                        "article_id": article.get("article_id"),
                        K_SUB_ARTICLE_WORD_CLASS: _inline_sub_article_word_class(article),
                    }
                )
    for ref in refs:
        target_id, spelling = ref.get("article_id"), ref.get("lemma")
        if type(target_id) is int and spelling:
            lemma = {key: value for key, value in ref.items() if key != "article_id"}
            if K_SUB_ARTICLE_WORD_CLASS not in lemma and "paradigm_info" not in lemma:
                tags = _referer_pos_tags(parent_lemmas, ref.get("hgno"), spelling)
                if tags:
                    lemma["paradigm_info"] = [{"tags": tags}]
            candidates.setdefault(target_id, {})[spelling] = (parent_id, lemma)


def find_inline_sub_articles(data: dict[str, Any]) -> list[dict[str, Any]]:
    sub_articles: list[dict[str, Any]] = []

    def walk(elements: list[Any]) -> None:
        for element in elements:
            if not isinstance(element, dict):
                continue
            if element.get("type_") == "sub_article":
                article = element.get("article")
                if isinstance(article, dict):
                    sub_articles.append(article)
                continue
            walk(element.get("elements", []))

    walk(data.get("body", {}).get("definitions", []))
    return sub_articles


def build_sub_article(parent_article_id: int, sub_article: dict[str, Any]) -> dict[str, Any]:
    return {
        "article_id": sub_article.get("article_id"),
        "_parent_article_id": parent_article_id,
        "lemmas": sub_article.get("lemmas", []),
        "body": sub_article.get("body", {}),
        "edit_state": (sub_article.get("properties") or {}).get("edit_state", "Eksisterende"),
        "article_type": sub_article.get("article_type", "SUB_ARTICLE"),
        "word_class": sub_article.get("word_class", ""),
    }


def collect_inherited_lemmas(
    articles_dir: Path, *, strict: bool = False, published: frozenset[int] | None = None
) -> dict[int, tuple[int, list[dict], str | None]]:
    published = load_admission(articles_dir) if published is None else published
    overlay = load_overlay(articles_dir)
    candidates: dict[int, dict[str, tuple[int, dict]]] = {}
    for _, raw in _iter_raw_articles(articles_dir, strict=strict, published=published):
        _collect_candidates_from_raw(raw, overlay, candidates)
    return {target: _inherited_payload(options) for target, options in candidates.items()}


def _inherited_payload(
    options: dict[str, tuple[int, dict]],
) -> tuple[int, list[dict], str | None]:
    parent_id = next(iter(options.values()))[0]
    lemmas: list[dict] = []
    word_classes: set[str] = set()
    for _, lemma in options.values():
        word_class = lemma.pop(K_SUB_ARTICLE_WORD_CLASS, None)
        if isinstance(word_class, str) and word_class:
            word_classes.add(word_class)
        lemmas.append(lemma)
    return parent_id, lemmas, (word_classes.pop() if len(word_classes) == 1 else None)


def _inline_sub_article_word_class(article: dict[str, Any]) -> str:
    # Across the freeze every inline sub_article that states a word class is
    # EXPR except 9 ADV and 1 ADP (all stated explicitly), and every
    # word-class-less inline sub_article that names a lemma is a multi-word
    # expression, so EXPR is the evidence-backed default when the element
    # carries no word class at all.
    word_class = article.get("word_class")
    return word_class if isinstance(word_class, str) and word_class else "EXPR"


def _referer_pos_tags(parent_lemmas: list[dict], hgno: Any, spelling: str) -> list[str]:
    """POS evidence for a plain referer, judged by its spelling.

    A referer relation says the parent mentions this spelling, not that they
    share a word class. In the current release 96% of exported multi-word
    headwords are EXPR (10,206 of ~10,600 lemma rows; the exceptions are
    mostly foreign loan phrases such as "de facto", "crème fraîche", "quo
    vadis"), so a spelling containing whitespace is an expression. A
    single-word spelling keeps the parent homonym's word-class tags.
    """
    if any(char.isspace() for char in spelling):
        return ["EXPR"]
    return _homonym_pos_tags(parent_lemmas, hgno)


def _homonym_pos_tags(parent_lemmas: list[dict], hgno: Any) -> list[str]:
    """Word-class tags of the parent homonym a referer attaches to.

    Referer hgno values follow the citing article's homonym numbering and can
    miss the parent's homonyms; a parent with a single homonym is unambiguous.
    """
    matching = [lemma for lemma in parent_lemmas if lemma.get("hgno") == hgno]
    if not matching and len({lemma.get("hgno") for lemma in parent_lemmas}) == 1:
        matching = parent_lemmas
    tags: list[str] = []
    for lemma in matching:
        for paradigm in lemma.get("paradigm_info") or []:
            for tag in paradigm.get("tags", []):
                if tag in K_INHERITED_POS_TAGS and tag not in tags:
                    tags.append(tag)
    return tags


def _walk_elements(elements: list) -> Iterator[dict]:
    for element in elements:
        if isinstance(element, dict):
            yield element
            yield from _walk_elements(element.get("elements", []))


def _build_inherited_lemmas(lemmas: list) -> list[dict]:
    return [dict(lemma) if isinstance(lemma, dict) else {"lemma": str(lemma)} for lemma in lemmas]


def _iter_inline_articles(data, articles_dir, article_id, overlay=None):
    overlay = load_overlay(articles_dir) if overlay is None else overlay
    for sub_article in find_inline_sub_articles(data):
        sub_id = sub_article.get("article_id")
        if sub_id is None:
            continue
        if (articles_dir / f"{sub_id}.json").exists():
            continue
        child = apply_overlay(sub_id, build_sub_article(article_id, sub_article), overlay)
        yield sub_id, child
        yield from _iter_inline_articles(child, articles_dir, sub_id, overlay)
