import pytest

from norsk_lexicon.application.operations.enrichment import pronunciation, tonelag_check
from norsk_lexicon.application.operations.enrichment.pronunciation import PronEntry
from norsk_lexicon.application.operations.enrichment.tonelag_check import check_tonelag
from norsk_lexicon.workspace.pronunciation_overlay import read_source_article, write_overlay


def test_check_rejects_new_mark_contradictions_model_claims_and_legacy_rows(tmp_path):
    articles = tmp_path / "articles"
    entry = {"source": "nb_g2p", "tone": 1, "tone_status": "known"}
    article = {
        "article_id": 1,
        "body": {"pronunciation": [{"content": "ordˋet"}]},
        "lemmas": [
            {
                "lemma": "ordet",
                "pronunciation": [entry],
                "paradigm_info": [{"inflection": [{"pronunciation": [entry]}]}],
            }
        ],
    }
    rows = [
        [1, "/lemmas/0/pronunciation", "ordet", [entry]],
        [1, "/lemmas/0/paradigm_info/0/inflection/0/pronunciation", "ordet", [entry]],
    ]
    write_overlay(articles, {1: rows})
    with pytest.raises(ValueError) as exc:
        check_tonelag(articles, sources=[(1, article)])
    message = str(exc.value)
    assert "nb-g2p tone is marked known" in message
    assert "pronunciation outside a source word" in message
    assert "ordet: pronunciation on an inflection" in message
    assert "source [1] disagrees with Ordbøkene [2]" in message


@pytest.fixture
def reviewed(monkeypatch):
    def set_row(**row):
        monkeypatch.setattr(tonelag_check, "load_reviewed", lambda: {(1, "ord"): row})

    return set_row


def apply(*entries):
    return tonelag_check.apply_review({"article_id": 1}, "ord", list(entries))


def test_reviewed_tone_the_source_lists_comes_first_and_keeps_the_other(reviewed):
    reviewed(tone=2)
    one, two = (PronEntry(None, "ˈɔrd", tone, "nb_uttale") for tone in (1, 2))
    assert apply(one, two) == [two, one]


def test_reviewed_tone_the_source_lacks_asks_for_review(reviewed):
    reviewed(tone=2)
    [entry] = apply(PronEntry("s", "ˈɔrd", 1, "nb_uttale"))
    assert (entry.tone, entry.status, entry.needs_review, entry.sampa) == (2, "known", True, None)


def test_reviewed_ipa_replaces_a_source_typo_and_keeps_the_tone(reviewed):
    reviewed(ipa="ˈɔrdɪŋ")
    [entry] = apply(PronEntry("s", "ˈɔrdɪnk", 1, "nb_uttale"))
    assert (entry.tone, entry.ipa, entry.sampa) == (1, "ˈɔrdɪŋ", None)


def test_reviewed_unstressed_word_has_no_tone_instead_of_an_unclear_one(reviewed):
    reviewed(unstressed=True, ipa="ən")
    unclear = [PronEntry(None, ipa, None, "nb_uttale", False, True, "ambiguous") for ipa in "ab"]
    [entry] = apply(*unclear)
    assert (entry.tone, entry.status, entry.ipa) == (None, "none", "ən")


@pytest.mark.parametrize(("tone", "is_settled"), [(1, True), (2, False)])
def test_review_settles_a_contradiction_only_for_the_stored_tone(
    reviewed, tmp_path, tone, is_settled
):
    reviewed(tone=tone)
    stored = [{"source": "nb_uttale", "tone": 1, "tone_status": "known"}]
    article = {
        "article_id": 1,
        "body": {"pronunciation": [{"content": "orˋd"}]},
        "lemmas": [{"lemma": "ord", "pronunciation": stored}],
    }
    articles = tmp_path / "articles"
    write_overlay(articles, {1: [[1, "/lemmas/0/pronunciation", "ord", stored]]})
    if is_settled:
        assert check_tonelag(articles, sources=[(1, article)])["with_tone"] == 1
        return
    with pytest.raises(ValueError, match="disagrees with Ordbøkene"):
        check_tonelag(articles, sources=[(1, article)])


def test_reviewed_tone_reaches_a_word_only_the_model_can_pronounce(reviewed, tmp_path, monkeypatch):
    reviewed(tone=2)
    model = PronEntry(None, "ˈuːrd", 1, "nb_g2p", False, True)
    monkeypatch.setattr(pronunciation, "g2p_entries", lambda words: dict.fromkeys(words, model))
    path = tmp_path / "articles" / "1.json"
    path.parent.mkdir()
    path.write_text('{"article_id": 1, "lemmas": [{"lemma": "ord"}]}', encoding="utf-8")
    pronunciation.enrich_article(path, force=True)
    [entry] = read_source_article(path)["lemmas"][0]["pronunciation"]
    assert (entry["tone"], entry["tone_status"]) == (2, "estimated")
