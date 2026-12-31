from norsk_lexicon.application.operations.enrichment.expression_pronunciation import (
    build_pronunciation,
    fill_lemmas,
    missing_text,
    needed_tokens,
    tokens_of,
)
from norsk_lexicon.application.operations.enrichment.pronunciation import PronEntry

LEXICON = {
    "fra": PronEntry(None, "ˈfrɑː", 1, "nb_uttale"),
    "a": PronEntry(None, "ˈɑː", 1, "nb_uttale"),
    "til": PronEntry(None, "ˈtɪl", None, "nb_uttale_newwords"),
}
G2P = {"å": PronEntry(None, "ˈoː", 1, "nb_g2p", prosody_trusted=False, needs_review=True)}


def resolve(token):
    return LEXICON.get(token.lower()) or G2P.get(token.lower())


def test_tokens_drop_edge_punctuation_and_reject_digits_or_slashes():
    assert tokens_of("fra A til Å,") == ["fra", "A", "til", "Å"]
    assert tokens_of("17. mai-feiring") == ["syttende", "mai-feiring"]
    assert tokens_of("1. mai") == ["første", "mai"]
    assert tokens_of("tonem 1") == ["tonem", "en"]
    assert tokens_of("tonem 2") == ["tonem", "to"]
    assert tokens_of("tonem 99") is None
    assert tokens_of("ha ermet/bakhånd") == ["ha", "ermet"]
    assert tokens_of("km/t") is None
    assert tokens_of("") is None
    assert tokens_of("fra … til") == ["fra", "til"]
    assert tokens_of("…") is None


def test_expression_joins_token_ipa_and_is_marked_for_review():
    entry = build_pronunciation("fra a til", resolve)
    assert entry["ipa"] == "ˈfrɑː ˈɑː ˈtɪl"
    assert entry["source"] == "nb_uttale_tokens"
    assert entry["tone"] is None and entry["tone_status"] == "unknown"
    assert entry["needs_review"] is True and entry["prosody_trusted"] is False


def test_expression_with_a_g2p_token_names_the_g2p_source():
    assert build_pronunciation("fra A til Å", resolve)["source"] == "nb_g2p_tokens"


def test_expression_with_an_unresolved_token_gets_no_ipa():
    assert build_pronunciation("fra A til Zzz", resolve) is None


def test_single_token_keeps_its_own_entry():
    assert build_pronunciation("fra", resolve)["source"] == "nb_uttale"


def test_bracket_alternatives_use_the_primary_display_form():
    assert missing_text({"lemma": "fra [a|å] til"}) == "fra a til"
    assert missing_text({"lemma": "fra a", "pronunciation": [{"ipa": "x", "source": "s"}]}) is None


def test_fill_lemmas_sets_lemma_and_base_row_and_counts_outcomes():
    lemmas = [
        {
            "lemma": "fra a til",
            "paradigm_info": [{"inflection": [{"word_form": "fra a til", "pronunciation": []}]}],
        },
        {"lemma": "fra Zzz"},
    ]
    counts = fill_lemmas(lemmas, resolve)
    assert counts == {"nb_uttale_tokens": 1, "unresolved": 1}
    assert lemmas[0]["pronunciation"][0]["ipa"] == "ˈfrɑː ˈɑː ˈtɪl"
    assert (
        lemmas[0]["paradigm_info"][0]["inflection"][0]["pronunciation"]
        == lemmas[0]["pronunciation"]
    )
    assert "pronunciation" not in lemmas[1]


def test_resolver_table_batches_g2p_for_tokens_the_lexicon_lacks():
    from norsk_lexicon.application.operations.enrichment.expression_pronunciation import (
        build_resolver_table,
    )

    calls = []

    def g2p(words):
        calls.append(list(words))
        return {word: G2P["å"] for word in words}

    table = build_resolver_table(
        {"fra", "Å", "tall17", "x y"},
        lambda token, pos: LEXICON.get(token.lower()),
        g2p,
        lambda token: token.isalpha(),
    )
    assert calls == [["Å"]]
    assert set(table) == {"fra", "Å"}


def test_hyphenated_token_resolves_per_part_unless_the_whole_is_lexical():
    lexicon = {
        "mai": PronEntry(None, "ˈmɑɪ", None, "nb_uttale"),
        "feiring": PronEntry(None, "ˈfɛɪrɪŋ", None, "nb_uttale"),
        "e-post": PronEntry(None, "ˈeːpɔst", None, "nb_uttale"),
        "e": PronEntry(None, "ˈeː", None, "nb_uttale"),
        "post": PronEntry(None, "ˈpɔst", None, "nb_uttale"),
    }
    assert (
        build_pronunciation(
            "mai-feiring dag",
            lambda t: (
                lexicon.get(t)
                or (PronEntry(None, "ˈdɑːg", None, "nb_uttale") if t == "dag" else None)
            ),
        )["ipa"]
        == "ˈmɑɪ ˈfɛɪrɪŋ ˈdɑːg"
    )
    assert build_pronunciation("e-post", lexicon.get)["ipa"] == "ˈeːpɔst"
    guess = PronEntry(None, "gjetning", None, "nb_g2p", prosody_trusted=False)
    assert (
        build_pronunciation(
            "mai-feiring", lambda t: guess if t == "mai-feiring" else lexicon.get(t)
        )["ipa"]
        == "ˈmɑɪ ˈfɛɪrɪŋ"
    )
    assert needed_tokens(["17. mai-feiring"]) >= {"syttende", "mai-feiring", "mai", "feiring"}


def test_refresh_replaces_token_entries_and_their_base_row_only():
    old = {"ipa": "gammel", "source": "nb_uttale_tokens"}
    keep = {"ipa": "ˈfrɑː", "source": "nb_uttale"}
    lemmas = [
        {
            "lemma": "fra a til",
            "pronunciation": [old],
            "paradigm_info": [{"inflection": [{"word_form": "fra a til", "pronunciation": [old]}]}],
        },
        {"lemma": "fra", "pronunciation": [keep]},
    ]
    counts = fill_lemmas(lemmas, resolve, refresh=True)
    assert counts == {"nb_uttale_tokens": 1, "refreshed": 1}
    new = lemmas[0]["pronunciation"]
    assert new[0]["ipa"] == "ˈfrɑː ˈɑː ˈtɪl"
    assert lemmas[0]["paradigm_info"][0]["inflection"][0]["pronunciation"] == new
    assert lemmas[1]["pronunciation"] == [keep]


def test_editorial_pronunciation_write_failure_preserves_original(tmp_path, monkeypatch):
    import json

    import pytest

    from norsk_lexicon.application.operations.enrichment import (
        expression_pronunciation,
        pronunciation,
    )
    from tests.atomic_failure import fail_write_midway

    articles, words = tmp_path / "articles", tmp_path / "words"
    articles.mkdir()
    words.mkdir()
    (articles / ".published-list").write_text('[[1, "x", 1, "t"]]')
    path = words / "word.json"
    path.write_text(json.dumps({"lemma": "fra", "word_forms": [{"word_form": "fra"}]}))
    original = path.read_bytes()
    monkeypatch.setattr(pronunciation, "load_worker_lexica", lambda *args: None)
    monkeypatch.setattr(
        expression_pronunciation, "build_resolver_table", lambda *args: {"fra": LEXICON["fra"]}
    )
    fail_write_midway(monkeypatch, path)
    with pytest.raises(OSError, match="interrupted write"):
        expression_pronunciation.run(articles, words, tmp_path, tmp_path)
    assert path.read_bytes() == original
