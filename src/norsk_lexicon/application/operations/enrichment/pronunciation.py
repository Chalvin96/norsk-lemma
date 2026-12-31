"""Enrich articles with IPA pronunciation and pitch accent."""

import csv
import dataclasses
import re
import sys
import threading
import unicodedata
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from itertools import batched, repeat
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
        return "estimated" if source == "nb_g2p" else "known"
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
    ipa: str | None
    tone: int | None
    source: str
    prosody_trusted: bool | None = None
    needs_review: bool | None = None
    status: str | None = None

    def to_dict(self) -> dict:
        d = {"sampa": self.sampa, "ipa": self.ipa, "tone": self.tone, "source": self.source}
        d["tone_status"] = self.status or tone_status(self.source, self.tone)
        label = tone_label(self.tone)
        if label is not None:
            d["tone_label"] = label
        if self.prosody_trusted is not None:
            d["prosody_trusted"] = self.prosody_trusted
        if self.needs_review is not None:
            d["needs_review"] = self.needs_review
        return d


@dataclasses.dataclass(frozen=True)
class LexicalRow:
    entry: PronEntry
    pos: str
    features: tuple[frozenset[str], ...]
    wordform_ids: frozenset[str] = frozenset()
    links: frozenset[tuple[str, str, str]] = frozenset()
    spelling: str = ""
    order: int = 0


primary_index: dict[tuple[str, str], list[LexicalRow]] = {}
fallback_index: dict[str, list[LexicalRow]] = {}
newwords_index: dict[tuple[str, str], list[LexicalRow]] = {}
newwords_fallback_index: dict[str, list[LexicalRow]] = {}

K_CLOSED_CLASS = frozenset(
    {"DT", "PN", "PP", "KN", "SBU", "AB", "RG", "RO", "IN", "IE", "RL", "NM"}
)
K_ACCENTS = "[\u0300\u0301\u0302\u0327]"
K_GENDER = {"Masc": "MAS", "Fem": "FEM", "Neuter": "NEU"}

_g2p_lock = threading.Lock()


def pos_rank(pos: str) -> int:
    if pos.startswith("PM"):
        return 2
    return 0 if pos in K_CLOSED_CLASS else 1


def load_nst(path: Path) -> dict[str, frozenset[tuple[str, str, str]]]:
    links: dict[str, frozenset[tuple[str, str, str]]] = {}
    with path.open(encoding="utf-8") as source:
        for line in source:
            fields = line.rstrip("\r\n").split(";")
            if len(fields) < 51:
                continue
            lemma_pairs = fields[32].split("|")
            wordform_links = frozenset(
                {
                    (lemma.lower(), identity, paradigm)
                    for lemma, identity in zip(lemma_pairs[::2], lemma_pairs[1::2], strict=False)
                    for paradigm in fields[33].split("|")
                    if lemma and identity.isdecimal()
                }
            )
            if not wordform_links and fields[5] == "LEX":
                wordform_links = frozenset(
                    (fields[0].lower(), identity, "")
                    for identity in fields[28].split("|")
                    if identity.isdecimal()
                )
            for identity in fields[50].split("|"):
                if identity and wordform_links:
                    existing = links.get(identity)
                    links[identity] = (
                        wordform_links if existing is None else existing | wordform_links
                    )
    return links


def load_leksika(path: Path, nst: dict | None = None) -> None:
    nst = nst or {}
    with path.open(encoding="utf-8", newline="") as source:
        reader = csv.reader(source)
        next(reader)
        for order, row in enumerate(reader):
            if len(row) < 8 or not row[0] or not row[6]:
                continue
            wordform, pos = row[:2]
            nofabet, ipa, sampa = row[5:8]
            identities = frozenset(filter(None, row[3].split("|")))
            features = _parse_features(row[2])
            if len(identities) == 1:
                links = nst.get(row[3], frozenset())
            else:
                links = frozenset(link for identity in identities for link in nst.get(identity, ()))
            if row[3].startswith("NB") and not links and not _is_nst_canonical(pos, features):
                links = frozenset(
                    link
                    for addition in newwords_index.get((wordform.lower(), pos), [])
                    if addition.features == features
                    for link in addition.links
                )
            entry = PronEntry(
                sampa or None, normalize_leksika_ipa(ipa), extract_tone(nofabet), "nb_uttale"
            )
            lexical = LexicalRow(entry, pos, features, identities, links, wordform, order)
            primary_index.setdefault((wordform.lower(), pos), []).append(lexical)
            fallback_index.setdefault(wordform.lower(), []).append(lexical)


def load_newwords(path: Path) -> None:
    nb_convert = _load_nb_convert(path)
    with path.open(encoding="utf-8", newline="") as source:
        reader = csv.reader(source)
        next(reader)
        for order, row in enumerate(reader):
            if len(row) < 3 or not row[0] or not row[1]:
                continue
            token, transcription, pos = row[:3]
            if nb_convert is not None:
                ipa = normalize_leksika_ipa(nb_convert(transcription, to="ipa"))
            else:
                ipa = nofabet_to_ipa(transcription)
            features = _parse_features(row[3]) if len(row) > 3 else ()
            links = (
                frozenset({(row[9].lower(), "", "")}) if len(row) > 9 and row[9] else frozenset()
            )
            entry = PronEntry(None, ipa, extract_tone(transcription), "nb_uttale_newwords")
            lexical = LexicalRow(entry, pos, features, links=links, spelling=token, order=order)
            newwords_index.setdefault((token.lower(), pos), []).append(lexical)
            newwords_fallback_index.setdefault(token.lower(), []).append(lexical)


def resolve_source_word(lemma: dict, *, wordform: str | None = None) -> list[PronEntry]:
    wordform = wordform or lemma["lemma"]
    spelling = wordform.lower()
    pos = K_POS_MAP.get(get_lemma_pos(lemma) or "")
    if pos is not None:
        same_pos = primary_index.get((spelling, pos)) or newwords_index.get((spelling, pos))
        if same_pos:
            return _resolve_same_pos(same_pos, lemma, spelling, pos)
    rows = fallback_index.get(spelling) or newwords_fallback_index.get(spelling)
    if not rows:
        return []
    ipa_rows = [row for row in rows if row.spelling == wordform] or rows
    return _resolve_agreement(rows, estimated=True, ipa_rows=ipa_rows)


def resolve_lexical(wordform: str, nst_pos: str | None) -> PronEntry | None:
    """Return NB Uttale's first variant for a token without source-word context."""
    spelling = wordform.lower()
    rows = None
    if nst_pos is not None:
        rows = primary_index.get((spelling, nst_pos)) or newwords_index.get((spelling, nst_pos))
    estimated = not rows
    if not rows:
        rows = fallback_index.get(spelling) or newwords_fallback_index.get(spelling)
        if not rows:
            return None
        rank = min(pos_rank(row.pos) for row in rows)
        rows = [row for row in rows if pos_rank(row.pos) == rank]
    entries = _resolve_agreement(rows, estimated=estimated)
    return entries[0] if entries[0].ipa else None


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


def get_lemma_pronunciation(lemma: dict) -> list[dict]:
    return lemma.get("pronunciation") or []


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
    counts, rows = enrich_article_batch((article_path,), force)
    return counts, (next(iter(rows)), next(iter(rows.values())))


def enrich_article_batch(paths: tuple[Path, ...], force: bool) -> tuple[Counter, dict[int, list]]:
    counts: Counter = Counter()
    pending_g2p: list[tuple[dict, dict, list[PronEntry]]] = []
    articles = []
    for path in paths:
        data = read_source_article(
            path, {} if force else load_overlay(path.parent, revalidate=False)
        )
        if not isinstance(data, dict) or type(data.get("article_id")) is not int:
            raise ValueError(f"invalid article: {path}")
        articles.append(data)
        _enrich_source_words(data, force, pending_g2p, counts)
    g2p_by_wordform = g2p_entries([lemma["lemma"] for _, lemma, _ in pending_g2p])
    for data, lemma, entries in pending_g2p:
        word = lemma["lemma"]
        entry = g2p_by_wordform.get(word)
        if entry is not None:
            entries = [
                dataclasses.replace(entry, tone=None, status="ambiguous") if entries else entry
            ]
        _store_pronunciation(data, lemma, entries, counts)
    for data in articles:
        _share_spelling_variants(data)
    return counts, dict(_overlay_rows(data) for data in articles)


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
        resolve_pronunciation_path(newwords_path.with_name("nor030224NST_utf8.pron"), kind="NST")
    except FileNotFoundError as exc:
        sys.exit(f"{exc}\nSee docs/pipeline.md#install for download instructions.")

    articles = sorted(input_dir.glob("*.json"))
    if limit:
        articles = articles[:limit]

    total_counts = _enrich_articles(articles, workers, force, leksika_path, newwords_path)
    done = len(articles)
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
    load_newwords(newwords_path)
    load_leksika(leksika_path, load_nst(newwords_path.with_name("nor030224NST_utf8.pron")))


K_OVERLAY_BATCH = 10_000


def _enrich_articles(articles, workers, force, leksika_path, newwords_path):
    if not articles:
        return Counter()
    batch_size = min(1000, (len(articles) + workers - 1) // workers)
    batches = list(batched(articles, batch_size))
    if workers == 1:
        load_worker_lexica(leksika_path, newwords_path)
        results = (enrich_article_batch(batch, force) for batch in batches)
        return _write_batches(articles, results)
    model_path = g2p_utils.download_g2p_model()
    if not model_path.is_file() or model_path.stat().st_size == 0:
        raise RuntimeError(f"G2P model could not be prepared: {model_path}")
    with ProcessPoolExecutor(
        max_workers=min(workers, len(batches)),
        initializer=load_worker_lexica,
        initargs=(leksika_path, newwords_path),
    ) as pool:
        return _write_batches(articles, pool.map(enrich_article_batch, batches, repeat(force)))


def _write_batches(articles, results) -> Counter:
    total: Counter = Counter()
    pending = {}
    done = 0
    for counts, rows in results:
        pending.update(rows)
        total += counts
        done += len(rows)
        if len(pending) >= K_OVERLAY_BATCH or done == len(articles):
            write_overlay(articles[0].parent, pending)
            pending.clear()
        print(f"\r  {done}/{len(articles)} articles", end="", flush=True)
    return total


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


def _add_tone_metadata(pron: dict) -> bool:
    if not isinstance(pron, dict):
        return False
    changed = False
    if not pron.get("tone_status") or (
        pron.get("source") == "nb_g2p" and pron.get("tone_status") == "known"
    ):
        pron["tone_status"] = tone_status(pron.get("source"), pron.get("tone"))
        changed = True
    if not pron.get("tone_label"):
        label = tone_label(pron.get("tone"))
        if label is not None:
            pron["tone_label"] = label
            changed = True
    return changed


@cache
def _parse_features(value: str) -> tuple[frozenset[str], ...]:
    return tuple(frozenset(filter(None, field.split("-"))) for field in value.split("|"))


def _is_nst_canonical(pos: str, features: tuple[frozenset[str], ...]) -> bool:
    tags = set().union(*features)
    return (pos == "NN" and {"SIN", "IND"} <= tags) or (pos == "VB" and "INF" in tags)


def _matches_features(row: LexicalRow, paradigm: list[str], inflection: list[str]) -> bool:
    if not any(row.features):
        return True
    features = set().union(*row.features)
    wanted = {
        "Sing": "SIN",
        "Plur": "PLU",
        "Ind": "IND",
        "Def": "DEF",
        "Pos": "POS",
        "Cmp": "KOM",
        "Sup": "SUV",
        "Inf": "INF",
        "Pres": "PRS",
        "Past": "PRT",
        "Imp": "IMP",
        "<PresPart>": "PS",
    }
    constraints = (
        {"SIN", "PLU"},
        {"IND", "DEF"},
        {"POS", "KOM", "SUV"},
        {"INF", "PRS", "PRT", "IMP", "PF", "SUP", "PS"},
    )
    requested = {wanted[tag] for tag in inflection if tag in wanted}
    if any(
        features & group and requested & group and not features & requested & group
        for group in constraints
    ):
        return False
    if "<PerfPart>" in inflection and features & constraints[-1] and not features & {"PF", "SUP"}:
        return False
    if row.pos == "VB" and ("PAS" in features or "AKT" in features):
        if ("PAS" in features) != bool({"Pass", "<SPass>"}.intersection(inflection)):
            return False
    gender = {K_GENDER[tag] for tag in paradigm if tag in K_GENDER}
    return not (gender and features.intersection(K_GENDER.values()) and not features & gender)


def _matches_lemma_form(row: LexicalRow, lemma: dict, spelling: str) -> bool:
    paradigms = lemma.get("paradigm_info") or []
    forms = [
        (paradigm.get("tags", []), form.get("tags", []))
        for paradigm in paradigms
        for form in paradigm.get("inflection", [])
        if (form.get("word_form") or "").lower() == spelling
    ]
    if spelling == lemma["lemma"].lower() and forms:
        canonical = [pair for pair in forms if _is_base_form(*pair)]
        forms = canonical or forms
    return not forms or any(_matches_features(row, *pair) for pair in forms)


def _is_base_form(paradigm: list[str], inflection: list[str]) -> bool:
    tags = set(inflection)
    return (
        not tags
        or ("NOUN" in paradigm and {"Sing", "Ind"} <= tags)
        or ("VERB" in paradigm and tags == {"Inf"})
        or ("ADJ" in paradigm and {"Pos", "Sing", "Ind", "Masc/Fem"} <= tags)
    )


def _resolve_same_pos(
    rows: list[LexicalRow], lemma: dict, spelling: str, pos: str
) -> list[PronEntry]:
    word = lemma["lemma"].lower()
    linked = [row for row in rows if any(link[0] == word for link in row.links)]
    matches = [row for row in linked if _matches_lemma_form(row, lemma, spelling)]
    if len({row.entry.tone for row in matches}) > 1:
        best = _supported_paradigms(lemma, pos)
        supported = [row for row in matches if row.links & best]
        matches = supported or matches
    if matches and (len({row.entry.tone for row in matches}) == 1 or _has_linked_variants(matches)):
        entries = _collect_pronunciations(matches)
        if len({entry.ipa for entry in entries}) > 1:
            return [dataclasses.replace(entry, needs_review=True) for entry in entries]
        return entries
    if matches:
        return _resolve_agreement(matches)
    if not linked and all(row.links for row in rows) and not _is_verbal_noun(rows, spelling, pos):
        return _ambiguous(rows, allow_ipa_variants=False)
    return _resolve_agreement(rows)


def _is_verbal_noun(rows: list[LexicalRow], spelling: str, pos: str) -> bool:
    """NST files nouns such as `demring` under their verb, `demre`, not under themselves."""
    return (
        pos == "NN"
        and spelling.endswith("ing")
        and all((link[0], "VB") in primary_index for row in rows for link in row.links)
    )


def _supported_paradigms(lemma: dict, pos: str) -> set[tuple[str, str, str]]:
    word = lemma["lemma"].lower()
    support: Counter[tuple[str, str, str]] = Counter()
    for paradigm in lemma.get("paradigm_info", []):
        for form in paradigm.get("inflection", []):
            spelling = (form.get("word_form") or "").lower()
            rows = primary_index.get((spelling, pos), [])
            support.update(
                {
                    link
                    for row in rows
                    if _matches_features(row, paradigm.get("tags", []), form.get("tags", []))
                    for link in row.links
                    if link[0] == word
                }
            )
    highest = max(support.values(), default=0)
    return {link for link, count in support.items() if count == highest}


def _has_linked_variants(rows: list[LexicalRow]) -> bool:
    return any(
        one.entry.tone == 1 and two.entry.tone == 2 and one.wordform_ids & two.wordform_ids
        for one in rows
        for two in rows
    )


def _display_order(row: LexicalRow) -> tuple[int, int]:
    """Function words first, then NB Uttale's own order; consumers show the first variant."""
    return pos_rank(row.pos), row.order


def _collect_pronunciations(rows: list[LexicalRow]) -> list[PronEntry]:
    entries: dict[tuple[int | None, str | None], PronEntry] = {}
    for row in sorted(rows, key=_display_order):
        entries.setdefault((row.entry.tone, row.entry.ipa), row.entry)
    return list(entries.values())


def _resolve_agreement(
    rows: list[LexicalRow], *, estimated: bool = False, ipa_rows: list[LexicalRow] | None = None
) -> list[PronEntry]:
    entries = _collect_pronunciations(rows)
    tones = {entry.tone for entry in entries}
    if len(tones) != 1:
        return _ambiguous(ipa_rows or rows)
    if estimated:
        return [
            dataclasses.replace(
                entry,
                status="estimated" if entry.tone else "unknown",
                prosody_trusted=False,
                needs_review=True,
            )
            for entry in (_collect_pronunciations(ipa_rows) if ipa_rows is not None else entries)
        ]
    if len(entries) > 1:
        return [dataclasses.replace(entry, needs_review=True) for entry in entries]
    return entries


def _ambiguous(rows: list[LexicalRow], *, allow_ipa_variants: bool = True) -> list[PronEntry]:
    ordered = sorted(rows, key=_display_order)
    ipas = list(dict.fromkeys(row.entry.ipa for row in ordered if row.entry.ipa))
    candidates: list[str | None] = [*ipas] if allow_ipa_variants or len(ipas) == 1 else []
    return [
        PronEntry(None, ipa, None, rows[0].entry.source, False, True, "ambiguous")
        for ipa in candidates or [None]
    ]


def _enrich_source_words(
    data: dict, force: bool, pending_g2p: list[tuple[dict, dict, list[PronEntry]]], counts: Counter
) -> None:
    for lemma in data.get("lemmas", []):
        existing = get_lemma_pronunciation(lemma)
        if not force and existing:
            for entry in existing:
                _add_tone_metadata(entry)
            continue
        word = lemma["lemma"]
        entries = resolve_source_word(lemma)
        if not any(entry.ipa for entry in entries) and can_g2p_wordform(word):
            pending_g2p.append((data, lemma, entries))
            continue
        _store_pronunciation(data, lemma, entries, counts)


def _store_pronunciation(
    data: dict, lemma: dict, entries: list[PronEntry], counts: Counter
) -> None:
    from norsk_lexicon.application.operations.enrichment.tonelag_check import apply_review

    entries = apply_review(data, lemma["lemma"], entries)
    lemma["pronunciation"] = [entry.to_dict() for entry in entries]
    counts[entries[0].source if entries else "null"] += 1


def _share_spelling_variants(data: dict) -> None:
    """Give `turne` the pronunciation of `turné` when one article lists both spellings.

    The accented spelling is the safer one to look up: `turne` alone also matches a verb.
    """
    from norsk_lexicon.application.operations.enrichment.tonelag_check import load_reviewed

    lemmas = data.get("lemmas", [])
    donors = [lemma for lemma in lemmas if _has_known_source_tone(lemma)]
    for lemma in lemmas:
        if (data["article_id"], lemma["lemma"]) in load_reviewed():
            continue
        donor = next((other for other in donors if _is_better_spelling(other, lemma)), None)
        if donor is not None:
            lemma["pronunciation"] = [dict(entry) for entry in donor["pronunciation"]]


def _is_better_spelling(donor: dict, lemma: dict) -> bool:
    ours, theirs = (_strip_accents(row["lemma"].lower()) for row in (lemma, donor))
    if ours.replace("-", "") != theirs.replace("-", ""):
        return False
    has_accent, donor_has_accent = (
        _strip_accents(row["lemma"]) != unicodedata.normalize("NFC", row["lemma"])
        for row in (lemma, donor)
    )
    if has_accent != donor_has_accent:
        return donor_has_accent
    return not _has_known_source_tone(lemma)


def _strip_accents(word: str) -> str:
    decomposed = unicodedata.normalize("NFD", word)
    return unicodedata.normalize("NFC", re.sub(K_ACCENTS, "", decomposed))


def _has_known_source_tone(lemma: dict) -> bool:
    entries = get_lemma_pronunciation(lemma)
    return bool(entries) and all(
        entry["source"] == "nb_uttale" and entry.get("tone_status") == "known" for entry in entries
    )


def _overlay_rows(data: dict) -> tuple:
    return data["article_id"], collect_rows(data["article_id"], data)
