"""Corpus evidence for preserving proper-name capitals in sense labels."""

import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace

from norsk_lexicon.domain.english.validation import render_gloss

_WORD = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", re.UNICODE)


def english_texts(cells) -> Iterable[str]:
    """Use English content from every occurrence kind, excluding decision metadata."""
    for value in cells:
        if value.text:
            yield value.text
        for segment in value.segments:
            text = json.loads(segment).get("text")
            if text:
                yield text
        if value.headword:
            headword = json.loads(value.headword)
            if headword.get("literal"):
                yield headword["literal"]
            for sense in headword.get("senses", []):
                if sense.get("equivalent"):
                    yield sense["equivalent"]


_TAXON_FAMILY = re.compile(r"[A-Z][a-z]{2,}(?:idae|aceae|inae|oidea|iformes)")
_BOUNDARY = re.compile(r'[.!?;:(\n"“]')
K_MIN_NAME_PAIRS = 2


def english_labels(cells) -> Iterable[str]:
    """Headword sense labels: evidence only for capitals that sit inside a label."""
    for value in cells:
        if value.headword:
            for sense in json.loads(value.headword).get("senses", []):
                if sense.get("description"):
                    yield sense["description"]


def proper_words(texts: Iterable[str], labels: Iterable[str] = ()) -> frozenset[str]:
    """Collect words and name pairs that are mostly capitalized inside sentences.

    A capital after a sentence terminator, list/label boundary or newline supplies
    no evidence, and parenthesized labels in composed headwords cannot
    vouch for their own accidental capitals. A word is proper when its mid-sentence
    capitalized uses are at least as common as its lowercase uses, so common words
    that occasionally appear in titles are not proper. A pair such as "Old Norse"
    is stored as "Old Norse" when it recurs at least K_MIN_NAME_PAIRS times and more
    often than "old Norse", which keeps names that start with a common word.
    The sentence-initial word of a label supplies no evidence, so labels are
    passed separately from running English.
    """
    capitalized: Counter[str] = Counter()
    lowercase: Counter[str] = Counter()
    pairs: Counter[tuple[str, str]] = Counter()
    lower_pairs: Counter[tuple[str, str]] = Counter()
    for text, is_label in [(t, False) for t in texts] + [(t, True) for t in labels]:
        previous = None  # the preceding word, unless a label opener
        for word, starts in _inline_tokens(text):
            if word[0].islower():
                lowercase[word] += 1
            elif not starts:
                capitalized[word] += 1
            if previous and not starts and word[0].isupper():
                (pairs if previous[0].isupper() else lower_pairs)[(previous, word)] += 1
            previous = None if is_label and starts else word
    proper = {w for w, n in capitalized.items() if n >= lowercase[_lower_first(w)]}
    proper.update(
        f"{a} {b}"
        for (a, b), n in pairs.items()
        if n >= K_MIN_NAME_PAIRS and n > lower_pairs[(_lower_first(a), b)]
    )
    return frozenset(proper)


def store_proper_words(cells) -> frozenset[str]:
    """The proper-name evidence the release gate reads from a store's cells."""
    return proper_words(english_texts(cells), english_labels(cells))


def first_word(label: str) -> str:
    match = _WORD.match(label)
    return match.group() if match else ""


def second_word(label: str) -> str:
    matches = _WORD.findall(label)
    return matches[1] if len(matches) > 1 else ""


# Names with no usable mid-sentence evidence in the stored English, found by
# reviewing every lowercased first word: demonyms and peoples whose lowercase
# form never occurs, genera, and names that are also common words (Apple, Polish).
K_REVIEWED_WORDS = frozenset(
    """
    Afghan Algerian Andean Athenian Bolshevik Brahmin Carib Carthaginian Chilean Fijian
    Florentine Galician Haitian Indonesian Jamaican Kantian Madagascan Malaysian
    Mauritian Moldovan Moravian Mormon Nubian Paraguayan Parisian Pauline Rastafarian
    Samoyed Serb Swazi Tajik Tigrinya Walloon Wagnerian Nietzschean Falklands Pentateuch
    Indic Birgittine Soroptimist Tysvaer Trondelag Polish Apple Creole Anno Mogul
    Quisling Birkebeiner Polaris Calvin's Hegel's Kant's Stalin's Earth Earth's Earth-centered
    Moon Moon's Sun-centered Araneus Arion Artemisia Fannia Gammarus Hippeastrum
    Lophius Musca Mya Myrmica Phaseolus Vipera Brassica Ascaris
    """.split()
)
K_REVIEWED_COMPOUND_BASES = frozenset(
    "Afghan Biedermeier Bokmål Fosbury Gotham Husbanken Oppland Pisces Sagittarius Sherpa".split()
)
K_REVIEWED_PAIRS = frozenset(
    {
        "Royal Guard",
        "Anno Domini",
        "Beat Generation",
        "Eastern Christianity",
        "Eastern Catholic",
        "Vitamin C",
        "Middle Stone",
        "Master of",
        "Bachelor of",
    }
)
_OF_NAME_OPENERS = frozenset("Church House Kingdom Republic Feast Order Book Age Day".split())
_SEGMENT_END = re.compile(r"[-–/]|['’]s?$")
_COMPASS = frozenset(
    "North South East West Northern Southern Eastern Western Central "
    "Northeast Southeast Northwest Southwest".split()
)


def third_word(label: str) -> str:
    matches = _WORD.findall(label)
    return matches[2] if len(matches) > 2 else ""


def capital_reason(label: str, proper: frozenset[str]) -> str | None:
    """Explain an initial capital, or return None when it should be lowered."""
    word = first_word(label)
    if not word or not label[0].isupper():
        return None
    if word in {"I", "I'm", "I’m"}:
        return "first_person"
    if word.isupper() and len(word) > 1:
        return "acronym"
    if any(c.isupper() for c in word[1:]):
        return "internal_capital"
    if _TAXON_FAMILY.fullmatch(word):
        return "taxon"
    if word in proper:
        return "corpus"
    if word in K_REVIEWED_WORDS:
        return "reviewed"
    if (
        _SEGMENT_END.search(word)
        and _SEGMENT_END.split(word)[0] in proper | K_REVIEWED_COMPOUND_BASES
    ):
        return "compound"
    if word in _COMPASS and second_word(label) in proper:
        return "region"
    if f"{word} {second_word(label)}" in K_REVIEWED_PAIRS:
        return "reviewed"
    if word in _OF_NAME_OPENERS and second_word(label) == "of" and third_word(label) in proper:
        return "of_name"
    if f"{word} {second_word(label)}" in proper:
        return "corpus_name"
    return None


def lowercase_label(label: str | None, proper: frozenset[str]) -> str | None:
    if label and label[0].isupper() and capital_reason(label, proper) is None:
        return label[0].lower() + label[1:]
    return label


def lowercase_sense_labels(senses: list[dict], proper: frozenset[str]) -> list[dict]:
    """Apply the release gate's label rule to each sense; return new rows."""
    return [
        {**sense, "description": lowercase_label(sense["description"], proper)}
        if sense.get("description")
        else sense
        for sense in senses
    ]


def lowercase_headword_labels(value, proper: frozenset[str]):
    """Return `value` with sense labels lowercased by the release gate's rule.

    `value` is any record with `text` and a JSON `headword`. A validated headword's gloss
    and text embed labels, so both follow the labels when the headword carries a gloss.
    """
    if not value.headword:
        return value
    headword = json.loads(value.headword)
    senses = lowercase_sense_labels(headword["senses"], proper)
    if senses == headword["senses"]:
        return value
    headword = {**headword, "senses": senses}
    text = value.text
    if "gloss" in headword:
        headword["gloss"] = render_gloss(senses)
        text = "; ".join(headword["gloss"])
    return replace(value, text=text, headword=json.dumps(headword, ensure_ascii=False))


def _inline_tokens(text: str):
    """Yield (word, starts_sentence) for each word of the text."""
    previous = None
    for word in _WORD.finditer(text):
        starts = previous is None or bool(_BOUNDARY.search(text[previous.end() : word.start()]))
        yield word.group(), starts
        previous = word


def _lower_first(word: str) -> str:
    return word[0].lower() + word[1:]
