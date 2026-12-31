from __future__ import annotations

K_KNOWN_POS = frozenset(
    {
        "NOUN",
        "VERB",
        "ADJ",
        "ADV",
        "PREP",
        "PRON",
        "CONJ",
        "INTERJ",
        "DET",
        "NUM",
        "ABBR",
        "SYM",
        "PREFIX",
    }
)

K_UD_TAG_ALIASES: dict[str, str] = {
    "PFX": "PREFIX",
    "COMPPFX": "PREFIX",
    "CCONJ": "CONJ",
    "SCONJ": "CONJ",
    "ADP": "PREP",
    "INTJ": "INTERJ",
    "PROPN": "NOUN",
}

K_UD_UPOS: frozenset[str] = frozenset(
    {
        "ADJ",
        "ADP",
        "ADV",
        "AUX",
        "CCONJ",
        "DET",
        "INTJ",
        "NOUN",
        "NUM",
        "PART",
        "PRON",
        "PROPN",
        "PUNCT",
        "SCONJ",
        "SYM",
        "VERB",
        "X",
    }
)
