import json

import pytest

from norsk_lexicon.application.operations.enrichment import pronunciation, tonelag_check
from norsk_lexicon.application.operations.enrichment.pronunciation import PronEntry
from norsk_lexicon.workspace.pronunciation_overlay import read_source_article

K_NOUN = PronEntry(None, "tʉˈɳeː", 1, "nb_uttale")
K_VERB = PronEntry(None, "ˈtʉːɳə", 2, "nb_uttale")
K_GUESS = PronEntry(None, "ˈtʉɳə", 2, "nb_g2p", False, True)


@pytest.fixture
def pronounce(tmp_path, monkeypatch):
    monkeypatch.setattr(tonelag_check, "load_reviewed", dict)
    monkeypatch.setattr(pronunciation, "g2p_entries", lambda words: dict.fromkeys(words, K_GUESS))

    def run(**known):
        words = {word.replace("_", "-"): entry for word, entry in known.items()}
        monkeypatch.setattr(
            pronunciation,
            "resolve_source_word",
            lambda lemma: [words[lemma["lemma"]]] if words[lemma["lemma"]] else [],
        )
        path = tmp_path / "articles" / "1.json"
        path.parent.mkdir()
        article = {"article_id": 1, "lemmas": [{"lemma": word} for word in words]}
        path.write_text(json.dumps(article), encoding="utf-8")
        pronunciation.enrich_article(path, force=True)
        lemmas = read_source_article(path)["lemmas"]
        return {lemma["lemma"]: lemma["pronunciation"][0]["ipa"] for lemma in lemmas}

    return run


def test_unaccented_spelling_takes_the_known_accented_pronunciation(pronounce):
    assert pronounce(turné=K_NOUN, turne=None)["turne"] == K_NOUN.ipa


def test_accented_spelling_beats_a_verb_with_the_unaccented_spelling(pronounce):
    assert pronounce(turne=K_VERB, turné=K_NOUN) == {"turne": K_NOUN.ipa, "turné": K_NOUN.ipa}


def test_unaccented_spelling_never_changes_the_accented_one(pronounce):
    assert pronounce(turné=None, turne=K_VERB)["turné"] == K_GUESS.ipa


def test_hyphen_and_case_variants_share_only_when_one_is_missing(pronounce):
    assert pronounce(ID_kort=K_NOUN, idkort=None)["idkort"] == K_NOUN.ipa


def test_two_known_spellings_without_accents_keep_their_own(pronounce):
    assert pronounce(id_kort=K_NOUN, idkort=K_VERB)["idkort"] == K_VERB.ipa


def test_different_letters_are_not_the_same_word(pronounce):
    assert pronounce(måle=K_NOUN, male=None)["male"] == K_GUESS.ipa


def test_reviewed_spelling_keeps_its_own_decision(pronounce, monkeypatch):
    row = {"article_id": 1, "word": "turne", "tone": 2, "reason": "Reviewed."}
    monkeypatch.setattr(tonelag_check, "load_reviewed", lambda: {(1, "turne"): row})
    assert pronounce(turné=K_NOUN, turne=None)["turne"] == K_GUESS.ipa
