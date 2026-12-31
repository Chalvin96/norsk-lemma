"""Enrich articles with IPA pronunciation and pitch accent."""

import bisect
import csv
import dataclasses
import re
import sys
import threading
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import nb_g2p
from nb_g2p import utils as g2p_utils

from norsk_lexicon.workspace.pronunciation_overlay import (
    collect_rows,
    load_overlay,
    read_source_article,
    write_overlay,
)
from norsk_lexicon.workspace.settings import K_DEFAULT_WORKERS

# ---------------------------------------------------------------------------
# NoFAbet → IPA
# ---------------------------------------------------------------------------
# Based on the X-SAMPA–IPA–NoFAbet equivalence table published by
# Nasjonalbiblioteket (National Library of Norway):
# https://github.com/NationalLibraryOfNorway/sprakbanken-nb-g2p#transcription-standard
# NoFAbet was designed by Nate Young for NB's NoFA forced aligner.
# Stress/tone numbers: 0 = unstressed, 1 = tone 1, 2 = tone 2, 3 = secondary stress.

K_NOFABET_TO_IPA_MAP = {
    "S": "s",
    "H": "h",
    "J": "j",
    "V": "ʋ",
    "W": "w",  # V = ʋ (labio-dental approximant)
    "NG": "ŋ",
    "K": "k",
    "P": "p",
    "T": "t",
    "B": "b",
    "D": "d",
    "G": "g",
    "RD": "ɖ",
    "RT": "ʈ",
    "F": "f",
    "SJ": "ʃ",
    "KJ": "ç",
    "RS": "ʂ",
    "L": "l",
    "R": "r",
    "RL": "ɭ",
    "M": "m",
    "N": "n",
    "RN": "ɳ",
    "AA": "ɑː",
    "AE": "æː",
    "EE": "eː",
    "II": "iː",  # II = iː (not ɪː)
    "OO": "uː",
    "OA": "oː",
    "OE": "øː",
    "UU": "ʉː",
    "YY": "yː",
    "AEH": "æ",
    "AH": "ɑ",
    "AX": "ə",
    "EH": "ɛ",
    "IH": "ɪ",
    "OAH": "ɔ",
    "OEH": "œ",
    "OH": "u",
    "UH": "ʉ",
    "YH": "ʏ",  # OH = u (not ʊ)
    "AEJ": "æ͡ɪ",
    "AEW": "æ͡ʉ",
    "AJ": "ɑ͡ɪ",
    "OEJ": "œ͡ʏ",
    "OAJ": "ɔ͡ʏ",
    "OJ": "ɔ͡ʏ",
    "OU": "o͡ʊ",
    "LX": "l̩",
    "MX": "m̩",
    "NX": "n̩",
    "RLX": "ɭ̩",
    "RNX": "ɳ̩",
    "RX": "r̩",
    "SX": "s̩",
    "0": "",
    "1": "ˈ",
    "2": "ˈ",
    "3": "ˌ",
    "_": " ",
    "$": ".",
}

_NUC_RE = re.compile(r"^([A-Z]+)([0-3])$")
_TONE_RE = re.compile(r"[A-Z]+([12])")


def tone_label(tone: int | None) -> str | None:
    if tone == 1:
        return "Accent 1"
    if tone == 2:
        return "Accent 2"
    return None


def tone_status(source: str | None, tone: int | None) -> str:
    if tone in (1, 2):
        return "known"
    if source in {"nb_uttale", "nb_uttale_newwords"}:
        return "none"
    return "unknown"


def nofabet_to_ipa(transcription: str) -> str:
    tokens = transcription.split()
    parts = []
    for tok in tokens:
        m = _NUC_RE.match(tok)
        if m:
            stress = K_NOFABET_TO_IPA_MAP.get(m.group(2), "")
            vowel = K_NOFABET_TO_IPA_MAP.get(m.group(1), tok)
            parts.append(stress + vowel)
        else:
            parts.append(K_NOFABET_TO_IPA_MAP.get(tok, tok))
    return "".join(parts)


def extract_tone(nofabet: str) -> int | None:
    m = _TONE_RE.search(nofabet)
    return int(m.group(1)) if m else None


def normalize_leksika_ipa(raw: str) -> str:
    # ' = tone-1 stress, " = tone-2 stress in NB Uttale house convention — both → ˈ
    # tone is stored separately in the `tone` integer field
    return raw.replace("'", "ˈ").replace('"', "ˈ").replace(".", "")


# ---------------------------------------------------------------------------
# POS mapping
# ---------------------------------------------------------------------------

K_POS_MAP = {
    "NOUN": "NN",
    "ADJ": "JJ",
    "VERB": "VB",
    "ADV": "AB",
    "PRON": "PN",
    "ADP": "PP",
    "NUM": "RG",
    "INTJ": "IN",
    "CCONJ": "KN",
    "SCONJ": "KN",
}

# ---------------------------------------------------------------------------
# PronEntry
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class PronEntry:
    sampa: str | None
    ipa: str
    tone: int | None
    source: str
    prosody_trusted: bool | None = None
    needs_review: bool | None = None

    def to_dict(self) -> dict:
        d = {"sampa": self.sampa, "ipa": self.ipa, "tone": self.tone, "source": self.source}
        d["tone_status"] = tone_status(self.source, self.tone)
        label = tone_label(self.tone)
        if label is not None:
            d["tone_label"] = label
        if self.prosody_trusted is not None:
            d["prosody_trusted"] = self.prosody_trusted
        if self.needs_review is not None:
            d["needs_review"] = self.needs_review
        return d


# ---------------------------------------------------------------------------
# Global indexes (populated at startup, read-only during processing)
# ---------------------------------------------------------------------------

primary_index: dict[tuple[str, str], list[PronEntry]] = {}
fallback_index: dict[str, list[PronEntry]] = {}
newwords_index: dict[tuple[str, str], list[PronEntry]] = {}
newwords_fallback_index: dict[str, list[PronEntry]] = {}
# Rank of each fallback_index row, parallel to its list, so the POS-less pick is deterministic.
fallback_ranks: dict[str, list[int]] = {}
K_CLOSED_CLASS = frozenset(
    {"DT", "PN", "PP", "KN", "SBU", "AB", "RG", "RO", "IN", "IE", "RL", "NM"}
)
K_RANK_CLOSED, K_RANK_OPEN, K_RANK_NAME = 0, 1, 2
# Phonetisaurus (used by nb-g2p) is not thread-safe; single lock for all G2P calls.
_g2p_lock = threading.Lock()


def pos_rank(pos: str) -> int:
    """Closed-class words first, open-class next, proper names (PM) last."""
    if pos.startswith("PM"):
        return K_RANK_NAME
    return K_RANK_CLOSED if pos in K_CLOSED_CLASS else K_RANK_OPEN


def load_leksika(path: Path) -> None:
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        next(reader)  # skip header
        for row in reader:
            if len(row) < 8:
                continue
            wordform, pos = row[0], row[1]
            nofabet, ipa_raw, sampa = row[5], row[6], row[7]
            if not wordform or not ipa_raw:
                continue
            tone = extract_tone(nofabet)
            ipa = normalize_leksika_ipa(ipa_raw)
            entry = PronEntry(sampa=sampa or None, ipa=ipa, tone=tone, source="nb_uttale")
            key = (wordform.lower(), pos)
            primary_index.setdefault(key, []).append(entry)
            _add_fallback(wordform.lower(), pos, entry)


def load_newwords(path: Path) -> None:
    nb_convert = _load_nb_convert(path)
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        next(reader)  # skip header
        for row in reader:
            if len(row) < 3:
                continue
            token, transcription, pos = row[0], row[1], row[2]
            if not token or not transcription:
                continue
            try:
                tone = extract_tone(transcription)
                if nb_convert is not None:
                    ipa = normalize_leksika_ipa(nb_convert(transcription, to="ipa"))
                else:
                    ipa = nofabet_to_ipa(transcription)
            except Exception:
                continue
            entry = PronEntry(sampa=None, ipa=ipa, tone=tone, source="nb_uttale_newwords")
            key = (token.lower(), pos)
            newwords_index.setdefault(key, []).append(entry)
            newwords_fallback_index.setdefault(token.lower(), []).append(entry)


# ---------------------------------------------------------------------------
# Resolve
# ---------------------------------------------------------------------------


def resolve_lexical(wordform: str, nst_pos: str | None) -> PronEntry | None:
    wf_lower = wordform.lower()

    # a. NB Uttale leksika — manually curated, most accurate.
    entry = _lookup(wf_lower, nst_pos)
    if entry:
        return entry

    # b. NB Uttale newwords — lexical data, prefer over model inference.
    key = (wf_lower, nst_pos)
    if key in newwords_index:
        return newwords_index[key][0]
    if wf_lower in newwords_fallback_index:
        return newwords_fallback_index[wf_lower][0]

    return None


def resolve(wordform: str, nst_pos: str | None) -> PronEntry | None:
    entry = resolve_lexical(wordform, nst_pos)
    if entry:
        return entry

    if not can_g2p_wordform(wordform):
        return None

    return g2p_entries([wordform]).get(wordform)


def g2p_entries(wordforms: list[str]) -> dict[str, PronEntry]:
    if not wordforms:
        return {}

    # c. nb-g2p — NB's own G2P model trained on NB Uttale. Handles Norwegian
    #    morphology (inflection, compounds, tone) without requiring a separate
    #    morphological service.
    #    Source: https://github.com/NationalLibraryOfNorway/sprakbanken-nb-g2p
    unique_wordforms = list(dict.fromkeys(wordforms))
    entries: dict[str, PronEntry] = {}
    try:
        with _g2p_lock:
            results = list(nb_g2p.transcribe_words(unique_wordforms))
        for input_word, (_result_word, nofabet_tokens) in zip(
            unique_wordforms, results, strict=False
        ):
            nofabet = " ".join(nofabet_tokens)
            tone = extract_tone(nofabet)
            ipa = nofabet_to_ipa(nofabet)
            if ipa:
                entries[input_word] = PronEntry(
                    sampa=None,
                    ipa=ipa,
                    tone=tone,
                    source="nb_g2p",
                    prosody_trusted=False,
                    needs_review=True,
                )
    except Exception:
        return {}

    return entries


def can_g2p_wordform(wordform: str) -> bool:
    return not re.search(r"\s|[\[\]|]", wordform)


# ---------------------------------------------------------------------------
# Lemma helpers
# ---------------------------------------------------------------------------


def get_lemma_pos(lemma: dict) -> str | None:
    for pi in lemma.get("paradigm_info", []):
        for tag in pi.get("tags", []):
            if tag in K_POS_MAP:
                return tag
    return None


def get_base_form_pronunciation(lemma: dict) -> list:
    pos_tag = get_lemma_pos(lemma)
    for pi in lemma.get("paradigm_info", []):
        for inf in pi.get("inflection", []):
            tags = set(inf.get("tags", []))
            pron = inf.get("pronunciation", [])
            if not pron:
                continue
            if pos_tag == "NOUN" and "Sing" in tags and "Ind" in tags:
                return pron
            if pos_tag == "VERB" and tags == {"Inf"}:
                return pron
            if pos_tag == "ADJ" and {"Pos", "Sing", "Ind", "Masc/Fem"} <= tags:
                return pron
    # fallback: first inflection with pronunciation
    for pi in lemma.get("paradigm_info", []):
        for inf in pi.get("inflection", []):
            pron = inf.get("pronunciation", [])
            if pron:
                return pron
    return []


def all_non_null_enriched(data: dict) -> bool:
    for lemma in data.get("lemmas", []):
        for pi in lemma.get("paradigm_info", []):
            for inf in pi.get("inflection", []):
                if inf.get("word_form") is not None and not inf.get("pronunciation"):
                    return False
    return True


def add_missing_tone_metadata(data: dict) -> bool:
    changed = False
    for lemma in data.get("lemmas", []):
        for pron in lemma.get("pronunciation") or []:
            changed = _add_tone_metadata(pron) or changed
        for pi in lemma.get("paradigm_info", []):
            for inf in pi.get("inflection", []):
                for pron in inf.get("pronunciation") or []:
                    changed = _add_tone_metadata(pron) or changed
    return changed


# ---------------------------------------------------------------------------
# Per-article processing
# ---------------------------------------------------------------------------


def enrich_article(article_path: Path, force: bool) -> Counter:
    """Enrich one cached article and store its pronunciation in the overlay."""
    counts, rows = enrich_article_rows(article_path, force)
    if rows is not None:
        write_overlay(article_path.parent, {rows[0]: rows[1]})
    return counts


def enrich_article_rows(article_path: Path, force: bool) -> tuple[Counter, tuple | None]:
    """Return the counts and (article_id, overlay rows) to store, or None when unchanged.

    The cached article file is never modified; pronunciation goes to the overlay.
    """
    try:
        data = read_source_article(
            article_path, load_overlay(article_path.parent, revalidate=False)
        )
    except Exception:
        return Counter(), None
    if not isinstance(data, dict) or type(data.get("article_id")) is not int:
        return Counter(), None
    schema_changed = add_missing_tone_metadata(data)
    if not force and all_non_null_enriched(data):
        if schema_changed:
            return Counter(), _overlay_rows(data)
        return Counter(), None
    counts: Counter = Counter()
    pending_g2p: list[tuple[dict, str]] = []

    for lemma in data.get("lemmas", []):
        pos_tag = get_lemma_pos(lemma)
        nst_pos = K_POS_MAP.get(pos_tag) if pos_tag else None

        for pi in lemma.get("paradigm_info", []):
            for inf in pi.get("inflection", []):
                wf = inf.get("word_form")
                if wf is None:
                    continue
                if not force and inf.get("pronunciation"):
                    continue
                entry = resolve_lexical(wf, nst_pos)
                if entry is None and can_g2p_wordform(wf):
                    pending_g2p.append((inf, wf))
                    continue
                inf["pronunciation"] = [entry.to_dict()] if entry else []
                counts[entry.source if entry else "null"] += 1

    g2p_by_wordform = g2p_entries([wf for _, wf in pending_g2p])
    for inf, wf in pending_g2p:
        entry = g2p_by_wordform.get(wf)
        inf["pronunciation"] = [entry.to_dict()] if entry else []
        counts[entry.source if entry else "null"] += 1

    for lemma in data.get("lemmas", []):
        lemma["pronunciation"] = get_base_form_pronunciation(lemma)

    return counts, _overlay_rows(data)


def _overlay_rows(data: dict) -> tuple:
    return data["article_id"], collect_rows(data["article_id"], data)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def resolve_pronunciation_path(path: Path, *, kind: str) -> Path:
    """Return the NB Uttale file in the flat download layout."""
    if path.exists():
        return path
    raise FileNotFoundError(f"{kind} not found at {path}")


def run(
    input_dir: Path,
    leksika_path: Path,
    newwords_path: Path,
    *,
    workers: int = K_DEFAULT_WORKERS,
    force: bool = False,
    limit: int | None = None,
) -> None:
    """Enrich article JSONs using the pronunciation indexes and G2P fallback."""
    if workers < 1:
        raise ValueError("workers must be greater than zero")
    try:
        leksika_path = resolve_pronunciation_path(leksika_path, kind="leksika")
        newwords_path = resolve_pronunciation_path(newwords_path, kind="newwords")
    except FileNotFoundError as exc:
        sys.exit(f"{exc}\nSee docs/pipeline.md#install for download instructions.")

    articles = sorted(input_dir.glob("*.json"))
    if limit:
        articles = articles[:limit]

    total_counts: Counter = Counter()
    done = 0

    total_counts, done = _enrich_articles(
        articles, workers, force, leksika_path, newwords_path, total_counts, done
    )
    print(f"\r  {done}/{len(articles)} articles — done")

    total = sum(total_counts.values())
    print("\nCoverage report:")
    for source in ["nb_uttale", "nb_uttale_newwords", "nb_g2p", "null"]:
        n = total_counts.get(source, 0)
        pct = 100 * n / total if total else 0
        print(f"  {source:<24} {n:>8,}  ({pct:.1f}%)")
    print(f"  {'total':<24} {total:>8,}")


def load_worker_lexica(leksika_path: Path, newwords_path: Path) -> None:
    for index in (primary_index, fallback_index, newwords_index, newwords_fallback_index):
        index.clear()
    fallback_ranks.clear()
    load_leksika(leksika_path)
    load_newwords(newwords_path)


K_OVERLAY_BATCH = 10_000


def _enrich_articles(articles, workers, force, leksika_path, newwords_path, total_counts, done):
    pending: dict[int, list] = {}

    def record(counts, rows, articles_dir):
        nonlocal total_counts, done
        total_counts += counts
        if rows is not None:
            pending[rows[0]] = rows[1]
        done += 1
        if len(pending) >= K_OVERLAY_BATCH or done == len(articles):
            if pending:
                write_overlay(articles_dir, dict(pending))
                pending.clear()
        if done % 1000 == 0 or done == len(articles):
            print(f"\r  {done}/{len(articles)} articles", end="", flush=True)

    try:
        if workers == 1:
            load_worker_lexica(leksika_path, newwords_path)
            for path in articles:
                try:
                    counts, rows = enrich_article_rows(path, force)
                except Exception as exc:
                    print(f"\nERROR {path.name}: {exc}", file=sys.stderr)
                    counts, rows = Counter(), None
                record(counts, rows, path.parent)
        elif articles:
            model_path = g2p_utils.download_g2p_model()
            if not model_path.is_file() or model_path.stat().st_size == 0:
                raise RuntimeError(f"G2P model could not be prepared: {model_path}")
            with ProcessPoolExecutor(
                max_workers=min(workers, len(articles)),
                initializer=load_worker_lexica,
                initargs=(leksika_path, newwords_path),
            ) as pool:
                futures = {pool.submit(enrich_article_rows, p, force): p for p in articles}
                for fut in as_completed(futures):
                    try:
                        counts, rows = fut.result()
                    except BrokenProcessPool:
                        raise
                    except Exception as exc:
                        print(f"\nERROR {futures[fut].name}: {exc}", file=sys.stderr)
                        counts, rows = Counter(), None
                    record(counts, rows, futures[fut].parent)
    finally:
        if pending and articles:
            write_overlay(articles[0].parent, dict(pending))

    return total_counts, done


def _add_fallback(word: str, pos: str, entry: PronEntry) -> None:
    ranks = fallback_ranks.setdefault(word, [])
    at = bisect.bisect_right(ranks, pos_rank(pos))
    ranks.insert(at, pos_rank(pos))
    fallback_index.setdefault(word, []).insert(at, entry)


def _load_nb_convert(newwords_path: Path):
    """Dynamically import NB's authoritative convert_nofabet from the tillegg dir."""
    import importlib.util

    conv_path = newwords_path.parent / "conversion.py"
    if not conv_path.exists():
        return None
    spec = importlib.util.spec_from_file_location("nb_uttale_conversion", conv_path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "convert_nofabet", None)


def _lookup(wf_lower: str, nst_pos: str | None) -> PronEntry | None:
    key = (wf_lower, nst_pos)
    if key in primary_index:
        return primary_index[key][0]
    if wf_lower in fallback_index:
        return fallback_index[wf_lower][0]
    return None


def _add_tone_metadata(pron: dict) -> bool:
    if not isinstance(pron, dict):
        return False
    changed = False
    if not pron.get("tone_status"):
        pron["tone_status"] = tone_status(pron.get("source"), pron.get("tone"))
        changed = True
    if not pron.get("tone_label"):
        label = tone_label(pron.get("tone"))
        if label is not None:
            pron["tone_label"] = label
            changed = True
    return changed
