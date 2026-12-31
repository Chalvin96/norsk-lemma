"""Compare lexical tones with the frozen Ordbøkene pronunciation marks."""

import json
from collections import Counter
from dataclasses import replace
from functools import cache
from pathlib import Path

from norsk_lexicon.domain.source.io import iter_exploded
from norsk_lexicon.domain.source.pronunciation_overlay import is_source_word_pointer, overlay_root
from norsk_lexicon.resources import load_resource_json

K_MARKS = {"ˊ": 1, "ˋ": 2}
K_COVERAGE_LIMITS = {"ambiguous": 17, "missing": 10576}


@cache
def load_reviewed() -> dict[tuple[int, str], dict]:
    rows = load_resource_json("policy/tonelag-exceptions.json")
    for row in rows:
        has_correction = row.get("tone") in (1, 2) or row.get("ipa") or row.get("unstressed")
        if not row["reason"] or not has_correction:
            raise ValueError(f"invalid tonelag exception: {row}")
    return {(row["article_id"], row["word"]): row for row in rows}


def get_dictionary_tones(article: dict) -> frozenset[int]:
    notes = (article.get("body") or {}).get("pronunciation") or []
    if len({lemma["lemma"] for lemma in article.get("lemmas", [])}) != 1:
        return frozenset()
    return frozenset(
        K_MARKS[char]
        for note in notes
        if _is_headword_note(note)
        for char in note.get("content", "")
        if char in K_MARKS
    )


def apply_review(article: dict, word: str, entries: list) -> list:
    """Put a reviewed tone first, or set it when NB Uttale lacks it; replace a reviewed IPA.

    An unstressed function word has no tone, which differs from an unknown one.
    """
    row = load_reviewed().get((article["article_id"], word), {})
    tone, ipa = row.get("tone"), row.get("ipa")
    if row.get("unstressed"):
        entries = [replace(entry, tone=None, status="none") for entry in entries]
    if tone and any(entry.tone == tone for entry in entries):
        entries = sorted(entries, key=lambda entry: entry.tone != tone)
    elif tone:
        entries = [
            replace(
                entry,
                tone=tone,
                status="estimated" if entry.source == "nb_g2p" else "known",
                sampa=None,
                needs_review=True,
            )
            for entry in entries
        ]
    return [replace(entries[0], ipa=ipa, sampa=None)] if ipa and entries else entries


def check_tonelag(
    articles_dir: Path,
    *,
    previous_overlay: Path | None = None,
    editorial_dir: Path | None = None,
    sources=None,
) -> dict[str, int]:
    """Check the stored source-word pronunciations before packaging a release."""
    counts: Counter[str] = Counter()
    current = {}
    problems = []
    for article_id, pointer, word, entries in _read_overlay_rows(overlay_root(articles_dir)):
        if not is_source_word_pointer(pointer):
            problems.append(f"{article_id}{pointer}: pronunciation outside a source word")
            continue
        if _has_known_model_tone(entries):
            problems.append(f"{article_id} {word}: nb-g2p tone is marked known")
        current[article_id, pointer, word] = _tones(entries)
    if previous_overlay is not None:
        _print_changes(previous_overlay, current)
    if editorial_dir is not None:
        _check_editorial(editorial_dir, problems)
    if sources is None:
        sources = iter_exploded(articles_dir, strict=True)
    for article_id, article in sources:
        marks = get_dictionary_tones(article)
        for lemma in article.get("lemmas", []):
            entries = lemma.get("pronunciation") or []
            tones = _tones(entries)
            if _has_inflected_pronunciation(lemma):
                problems.append(f"{article_id} {lemma['lemma']}: pronunciation on an inflection")
            if marks and tones and marks.isdisjoint(tones):
                _record_contradiction(problems, article_id, lemma["lemma"], tones, marks)
            if any(entry.get("tone_status") == "ambiguous" for entry in entries):
                counts["ambiguous"] += 1
            elif not tones:
                counts["missing"] += 1
            else:
                counts["with_tone"] += 1
    for kind, maximum in K_COVERAGE_LIMITS.items():
        if counts[kind] > maximum:
            problems.append(f"{kind} tone count {counts[kind]} exceeds {maximum}")
    print(f"Tonelag coverage: {dict(sorted(counts.items()))}")
    if problems:
        raise ValueError("tonelag release check failed:\n" + "\n".join(problems))
    return dict(counts)


def _is_headword_note(note: dict) -> bool:
    items = note.get("items") or []
    return note.get("content", "").count("$") == len(items) and all(
        item.get("type_") == "relation" and item.get("id") == "el" for item in items
    )


def _check_editorial(directory: Path, problems: list[str]) -> None:
    for path in sorted(directory.glob("*.json")):
        entry = json.loads(path.read_bytes())
        if any("pronunciation" in row for row in entry.get("word_forms", [])):
            problems.append(f"{path}: pronunciation outside a source word")
        if _has_known_model_tone(entry.get("pronunciation") or []):
            problems.append(f"{path}: nb-g2p tone is marked known")


def _has_known_model_tone(entries: list[dict]) -> bool:
    return any(
        entry.get("source") == "nb_g2p" and entry.get("tone_status") == "known" for entry in entries
    )


def _has_inflected_pronunciation(lemma: dict) -> bool:
    return any(
        "pronunciation" in row
        for paradigm in lemma.get("paradigm_info", [])
        for row in paradigm.get("inflection", [])
    )


def _read_overlay_rows(root: Path):
    for shard in sorted(root.glob("*.jsonl")):
        with shard.open(encoding="utf-8") as source:
            for line in source:
                yield json.loads(line)


def _tones(entries: list[dict]) -> frozenset[int]:
    return frozenset(entry["tone"] for entry in entries or [] if entry.get("tone") in (1, 2))


def _print_changes(previous_overlay: Path, current: dict) -> None:
    if not any(previous_overlay.glob("*.jsonl")):
        raise ValueError(f"no previous pronunciation shards at {previous_overlay}")
    before = {
        (article_id, pointer, word): _tones(entries)
        for article_id, pointer, word, entries in _read_overlay_rows(previous_overlay)
        if is_source_word_pointer(pointer)
    }
    print("Changed tones (article, source word, pronunciation path, old tones, new tones):")
    for key in sorted(before.keys() | current.keys()):
        old = before.get(key, frozenset())
        new = current.get(key, frozenset())
        if old != new:
            article, pointer, word = key
            print(f"{article}\t{word}\t{pointer}\t{sorted(old)}\t{sorted(new)}")


def _record_contradiction(problems: list[str], article: int, word: str, tones, marks) -> None:
    if load_reviewed().get((article, word), {}).get("tone") not in tones:
        problems.append(
            f"{article} {word}: source {sorted(tones)} disagrees with Ordbøkene {sorted(marks)}"
        )
