"""IPA for multiword lemmas, built only from per-token pronunciations.

Whole-expression g2p stays refused (see docs/pronunciation-pipeline.md). An
expression gets IPA only when every token resolves through the existing sources:
NB Uttale first, nb-g2p for a single token. Tone is not combined across tokens.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from norsk_lexicon.application.operations.enrichment.pronunciation import PronEntry
from norsk_lexicon.workspace.atomic import write_text_atomically

K_SOURCE_LEXICON = "nb_uttale_tokens"
K_SOURCE_G2P = "nb_g2p_tokens"
K_TOKEN_SOURCES = frozenset({K_SOURCE_LEXICON, K_SOURCE_G2P})
K_LEXICON_SOURCES = frozenset({"nb_uttale", "nb_uttale_newwords"})
_EDGE_PUNCTUATION = ".,;:!?\"'«»()"
_UNSPEAKABLE = re.compile(r"[\d/\[\]|]")

Resolver = Callable[[str], PronEntry | None]


K_ORDINALS = (
    "første andre tredje fjerde femte sjette sjuende åttende niende tiende ellevte tolvte "
    "trettende fjortende femtende sekstende syttende attende nittende tjuende"
).split()
K_CARDINALS = (
    "en to tre fire fem seks sju åtte ni ti elleve tolv tretten fjorten femten seksten "
    "sytten atten nitten tjue"
).split()
_MIN_ALTERNATIVE_LETTERS = 3


def tokens_of(text: str) -> list[str] | None:
    """Spoken words of a lemma, or None when any word cannot be spoken from a lexicon token."""
    raw_words = [_spoken_word(word) for word in text.split()]
    if any(word is None for word in raw_words):
        return None
    words = [word.strip(_EDGE_PUNCTUATION) for word in raw_words if word is not None]
    # Dashes, ellipses and bare symbols are not spoken words.
    tokens = [word for word in words if any(char.isalpha() for char in word)]
    if not tokens or any(_UNSPEAKABLE.search(token) for token in words):
        return None
    return tokens


def build_pronunciation(text: str, resolve: Resolver) -> dict[str, Any] | None:
    """The retained pronunciation entry for a lemma, or None when a token is unresolved."""
    tokens = tokens_of(text)
    if tokens is None:
        return None
    resolved = [_resolve_token(token, resolve) for token in tokens]
    if any(item is None for item in resolved):
        return None
    entries = [entry for item in resolved if item is not None for entry in item]
    if len(entries) == 1:
        return entries[0].to_dict()
    lexical = all(entry.source in K_LEXICON_SOURCES for entry in entries)
    return PronEntry(
        sampa=None,
        ipa=" ".join(entry.ipa for entry in entries),
        tone=None,
        source=K_SOURCE_LEXICON if lexical else K_SOURCE_G2P,
        prosody_trusted=False,
        needs_review=True,
    ).to_dict()


def primary_form(text: str) -> str | None:
    """The lemma with bracket alternatives resolved to the first form, or None if unreviewed."""
    from norsk_lexicon.application.operations.export.schema7_policy import (
        PresentationReviewRequired,
        expression_forms,
    )

    text = text.strip()
    if "[" not in text:
        return text or None
    try:
        return expression_forms(text, 0)["primary_display_form"]
    except PresentationReviewRequired:
        return _first_alternative(text)


def missing_text(lemma: dict[str, Any]) -> str | None:
    """The spoken form of a raw lemma that still lacks pronunciation, else None."""
    if lemma.get("pronunciation"):
        return None
    return primary_form(str(lemma.get("lemma") or ""))


def refresh_text(lemma: dict[str, Any]) -> str | None:
    """The spoken form of a lemma whose retained IPA was joined from tokens, else None."""
    if not _is_token_entry(lemma.get("pronunciation")):
        return None
    return primary_form(str(lemma.get("lemma") or ""))


def fill_lemmas(lemmas: list[Any], resolve: Resolver, *, refresh: bool = False) -> dict[str, int]:
    """Add pronunciation to raw lemma dicts that lack it; return counts by outcome.

    With refresh, lemmas whose IPA was joined from tokens are re-resolved instead, and the
    count `refreshed` says how many entries changed.
    """
    counts: dict[str, int] = {}
    for lemma in lemmas:
        if not isinstance(lemma, dict):
            continue
        text = refresh_text(lemma) if refresh else missing_text(lemma)
        if text is None:
            continue
        entry = build_pronunciation(text, resolve)
        outcome = "unresolved" if entry is None else entry["source"]
        counts[outcome] = counts.get(outcome, 0) + 1
        if entry is None:
            continue
        if refresh and lemma["pronunciation"][0].get("ipa") != entry["ipa"]:
            counts["refreshed"] = counts.get("refreshed", 0) + 1
        lemma["pronunciation"] = [entry]
        for paradigm in lemma.get("paradigm_info", []):
            for row in paradigm.get("inflection", []):
                if row.get("word_form") != lemma.get("lemma"):
                    continue
                if not row.get("pronunciation") or (
                    refresh and _is_token_entry(row["pronunciation"])
                ):
                    row["pronunciation"] = [dict(entry)]
    return counts


def fill_editorial_entry(
    entry: dict[str, Any], resolve: Resolver, *, refresh: bool = False
) -> str | None:
    """Set the lemma's pronunciation on its base word form; return the outcome or None.

    With refresh, only a base form whose IPA was joined from tokens is re-resolved, and a
    changed entry reports `refreshed`.
    """
    base = _base_form(entry)
    if base is None:
        return None
    current = base.get("pronunciation")
    if refresh != _is_token_entry(current) or (not refresh and current):
        return None
    pronunciation = build_pronunciation(entry["lemma"], resolve)
    if pronunciation is None:
        return "unresolved"
    changed = (
        refresh
        and isinstance(current, list)
        and bool(current)
        and current[0].get("ipa") != pronunciation["ipa"]
    )
    base["pronunciation"] = [pronunciation]
    return "refreshed" if changed else pronunciation["source"]


K_G2P_CHUNK = 1000


def needed_tokens(lemma_texts) -> set[str]:
    """Distinct words across lemma texts."""
    tokens: set[str] = set()
    for text in lemma_texts:
        for token in tokens_of(text) or ():
            tokens.add(token)
            tokens.update(_hyphen_parts(token))
    return tokens


def build_resolver_table(tokens, resolve_lexical, g2p_entries, can_g2p) -> dict[str, PronEntry]:
    """Resolve every token once: lexicon first, then one batched g2p call per chunk."""
    table: dict[str, PronEntry] = {}
    unresolved: list[str] = []
    for token in sorted(tokens):
        entry = resolve_lexical(token, None)
        if entry is not None:
            table[token] = entry
        elif can_g2p(token):
            unresolved.append(token)
    for start in range(0, len(unresolved), K_G2P_CHUNK):
        table.update(g2p_entries(unresolved[start : start + K_G2P_CHUNK]))
    return table


def run(
    articles_dir: Path,
    editorial_dir: Path,
    leksika_path: Path,
    newwords_path: Path,
    *,
    dry_run: bool = False,
    refresh: bool = False,
) -> dict[str, dict[str, int]]:
    """Fill every admitted article and editorial lemma that has no pronunciation."""
    from norsk_lexicon.application.operations.enrichment import pronunciation
    from norsk_lexicon.application.operations.enrichment.pronunciation import K_OVERLAY_BATCH
    from norsk_lexicon.domain.source.io import iter_exploded
    from norsk_lexicon.workspace.pronunciation_overlay import collect_rows, write_overlay

    pronunciation.load_worker_lexica(
        pronunciation.resolve_pronunciation_path(leksika_path, kind="leksika"),
        pronunciation.resolve_pronunciation_path(newwords_path, kind="newwords"),
    )
    table = build_resolver_table(
        needed_tokens(_missing_texts(articles_dir, editorial_dir, refresh)),
        pronunciation.resolve_lexical,
        pronunciation.g2p_entries,
        pronunciation.can_g2p_wordform,
    )

    def resolve(token: str) -> PronEntry | None:
        return table.get(token)

    articles: Counter[str] = Counter()
    filled: dict[int, list] = {}
    for article_id, raw in iter_exploded(articles_dir):
        counts = fill_lemmas(raw.get("lemmas", []), resolve, refresh=refresh)
        articles.update(counts)
        if (
            not dry_run
            and counts.keys() - {"unresolved"}
            and (not refresh or "refreshed" in counts)
        ):
            filled[article_id] = collect_rows(article_id, raw)
            if len(filled) >= K_OVERLAY_BATCH:
                write_overlay(articles_dir, filled)
                filled = {}
    if filled:
        write_overlay(articles_dir, filled)
    editorial: Counter[str] = Counter()
    for path in sorted(editorial_dir.glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        outcome = fill_editorial_entry(entry, resolve, refresh=refresh)
        if outcome is None:
            continue
        editorial[outcome] += 1
        if not dry_run and outcome != "unresolved":
            write_text_atomically(path, json.dumps(entry, ensure_ascii=False, indent=2) + "\n")
    return {"articles": dict(articles), "editorial": dict(editorial)}


def _spoken_word(word: str) -> str | None:
    """A numeral spelled out, a slash alternative cut to its first form, else the word."""
    for pattern, names in ((r"(\d+)\.", K_ORDINALS), (r"(\d+)", K_CARDINALS)):
        match = re.fullmatch(pattern, word)
        if match:
            number = int(match.group(1))
            return names[number - 1] if 1 <= number <= len(names) else None
    if "/" in word:
        parts = word.split("/")
        if all(len(part) >= _MIN_ALTERNATIVE_LETTERS and part.isalpha() for part in parts):
            return parts[0]
    return word


def _hyphen_parts(token: str) -> list[str]:
    parts = [part for part in token.split("-") if part]
    return parts if len(parts) > 1 else []


def _resolve_token(token: str, resolve: Resolver) -> list[PronEntry] | None:
    """The entry for a token; a hyphenated compound the lexicon lacks whole goes per part.

    Lexical parts beat a whole-word g2p guess; parts are also the fallback when nothing
    resolves the whole.
    """
    whole = resolve(token)
    if whole is not None and whole.source in K_LEXICON_SOURCES:
        return [whole]
    raw_parts = [resolve(part) for part in _hyphen_parts(token)]
    parts = [part for part in raw_parts if part is not None]
    if (
        parts
        and len(parts) == len(raw_parts)
        and (whole is None or all(p.source in K_LEXICON_SOURCES for p in parts))
    ):
        return parts
    return None if whole is None else [whole]


def _first_alternative(text: str) -> str | None:
    """Spoken fallback for notation the presentation policy has not reviewed."""
    first = text.split(" | ")[0]
    first = re.sub(r"\[([^\[\]|/]+)(?:[|/][^\[\]]*)?\]", r"\1", first)
    first = " ".join(re.sub(r"[\[\]|]", "", first).split())
    return first or None


def _is_token_entry(pronunciation: Any) -> bool:
    return (
        bool(pronunciation)
        and isinstance(pronunciation[0], dict)
        and pronunciation[0].get("source") in K_TOKEN_SOURCES
    )


def _missing_texts(articles_dir: Path, editorial_dir: Path, refresh: bool = False):
    from norsk_lexicon.domain.source.io import iter_exploded

    for _article_id, raw in iter_exploded(articles_dir):
        for lemma in raw.get("lemmas", []):
            text = refresh_text(lemma) if refresh else missing_text(lemma)
            if isinstance(lemma, dict) and text:
                yield text
    for path in sorted(editorial_dir.glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        base = _base_form(entry)
        if base is not None and (
            _is_token_entry(base.get("pronunciation")) if refresh else not base.get("pronunciation")
        ):
            yield entry["lemma"]


def _base_form(entry: dict[str, Any]) -> dict[str, Any] | None:
    return next((f for f in entry["word_forms"] if f["word_form"] == entry["lemma"]), None)
