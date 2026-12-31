"""Supplemental headword slot for articles with no textual meaning evidence."""

from copy import deepcopy

from norsk_lexicon.domain.panel.packets import Slot
from norsk_lexicon.domain.source.model import from_json, to_json
from norsk_lexicon.formats.json import canonical

# Enrichment added after translation; it says nothing about what the word means, so a
# pronunciation or recording run must never make accepted English stale.
K_ENRICHMENT_FIELDS = ("pronunciation", "audio")


def strip_enrichment(lemmas):
    lemmas = deepcopy(lemmas)
    for lemma in lemmas or []:
        if not isinstance(lemma, dict):
            continue
        for field in K_ENRICHMENT_FIELDS:
            lemma.pop(field, None)
        for paradigm in lemma.get("paradigm_info", []):
            for row in paradigm.get("inflection", []):
                row.pop("pronunciation", None)
    return lemmas


def build_whole_word_slot(raw, key):
    # This separate slot leaves every existing packet and slot fingerprint untouched.
    raw = to_json(from_json(raw))
    context = {name: raw.get(name) for name in ("article_id", "word_class", "lemmas", "body")}
    context["lemmas"] = strip_enrichment(context["lemmas"])
    return Slot(key.id, canonical(context), "headword", (None,))
