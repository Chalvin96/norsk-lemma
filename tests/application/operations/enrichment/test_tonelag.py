import json
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.enrichment import pronunciation
from norsk_lexicon.application.operations.export.run import attach_audio, index_audio
from norsk_lexicon.workspace.pronunciation_overlay import load_overlay, read_source_article

K_FIXTURE = Path(__file__).resolve().parents[3] / "fixtures" / "nb_uttale"


@pytest.fixture(params=[False, True], ids=["file-order", "reversed"])
def lexicon(request, tmp_path):
    fixture = K_FIXTURE
    if request.param:
        fixture = tmp_path / "lexicon"
        fixture.mkdir()
        for path in K_FIXTURE.iterdir():
            if path.suffix in {".csv", ".pron"}:
                lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
                ordered = (
                    [lines[0], *reversed(lines[1:])] if path.suffix == ".csv" else reversed(lines)
                )
                (fixture / path.name).write_text("".join(ordered), encoding="utf-8")
    pronunciation.load_worker_lexica(
        fixture / "e_written_pronunciation_lexicon.csv", fixture / "newwords_2022.csv"
    )
    yield
    for index in (
        pronunciation.primary_index,
        pronunciation.fallback_index,
        pronunciation.newwords_index,
        pronunciation.newwords_fallback_index,
    ):
        index.clear()


def build_lemma(word, pos="NOUN", gender="Masc", forms=None):
    forms = forms or [(word, ["Sing", "Ind"] if pos == "NOUN" else ["Inf"])]
    return {
        "lemma": word,
        "paradigm_info": [
            {
                "tags": [pos, gender] if pos == "NOUN" else [pos],
                "inflection": [{"word_form": form, "tags": tags} for form, tags in forms],
            }
        ],
    }


def enrich_lemmas(tmp_path, lemmas):
    articles = tmp_path / "articles"
    articles.mkdir(exist_ok=True)
    path = articles / "8505.json"
    path.write_text(json.dumps({"article_id": 8505, "lemmas": lemmas}), encoding="utf-8")
    pronunciation.enrich_article(path, force=True)
    return read_source_article(path)["lemmas"]


def test_real_source_word_tones_survive_without_base_row_pronunciation(lexicon, tmp_path):
    expected = {
        "tank": {1},
        "tanke": {2},
        "lov": {1},
        "love": {2},
        "kokk": {1},
        "kokke": {2},
        "far": {1},
        "fare": {2},
        "bønn": {1},
        "bønne": {2},
        "and": {1},
        "ånd": {1},
        "ånde": {2},
        "hund": {1},
        "banke": {2},
        "bil": {1},
        "affære": {1, 2},
    }
    lemmas = [build_lemma(word) for word in expected]
    result = enrich_lemmas(tmp_path, lemmas)
    assert {
        lemma["lemma"]: {p["tone"] for p in lemma["pronunciation"]} for lemma in result
    } == expected
    assert all(path.count("/") == 3 for path in load_overlay(tmp_path / "articles")[8505])


def test_same_spelling_with_other_lemma_does_not_win(lexicon, tmp_path):
    klaver = build_lemma("klaver", gender="Neuter")
    [lemma] = enrich_lemmas(tmp_path, [klaver])
    assert [(p["tone"], p["ipa"]) for p in lemma["pronunciation"]] == [(1, "klɑˈveːr")]


def test_same_spelling_lemmas_keep_distinct_tones_and_vowels(lexicon, tmp_path):
    noun, verb = enrich_lemmas(tmp_path, [build_lemma("premiere"), build_lemma("premiere", "VERB")])
    assert [(p["tone"], p["ipa"]) for p in noun["pronunciation"]] == [(2, "prəmɪˈæːrə")]
    assert [(p["tone"], p["ipa"]) for p in verb["pronunciation"]] == [(1, "prəmɪˈeːrə")]


def test_cross_pos_tone_is_only_an_estimate(lexicon, tmp_path):
    [lemma] = enrich_lemmas(tmp_path, [build_lemma("hund", "VERB")])
    assert [(p["tone"], p["tone_status"]) for p in lemma["pronunciation"]] == [(1, "estimated")]


def test_other_lemma_only_does_not_supply_a_tone(lexicon, tmp_path, monkeypatch):
    monkeypatch.setattr(pronunciation, "g2p_entries", lambda _: {})
    [lemma] = enrich_lemmas(tmp_path, [build_lemma("bacheloren")])
    assert [(p["tone"], p["tone_status"]) for p in lemma["pronunciation"]] == [(None, "ambiguous")]


def test_standalone_nst_word_retains_both_attested_pronunciations(lexicon):
    entries = pronunciation.resolve_source_word(build_lemma("aceton", gender="Neuter"))
    assert {(entry.tone, entry.ipa) for entry in entries} == {
        (1, "ɑsəˈtuːn"),
        (2, "ˈɑsəˌtuːn"),
    }


def test_audio_stays_attached_after_a_tone_change():
    manifest = {
        "provider": "google",
        "items": [
            {
                "text": "klaver",
                "tone": 2,
                "tone_status": "known",
                "source_lemma_ids": [5],
                "file": "existing.mp3",
            }
        ],
    }
    lemma = {
        "source_lemma_id": 5,
        "lemma": "klaver",
        "pronunciation": [{"tone": 1, "tone_status": "known"}],
    }
    attach_audio(
        {"id": {"source": "ordbokene", "value": 4}, "lemmas": [lemma]}, index_audio(manifest)
    )
    [clip] = lemma["audio"]["lemma"]
    assert clip["file"] == "existing.mp3"
    assert clip["tone_verified"] is False


def test_same_spelling_selects_its_own_lemma_and_vowel(lexicon):
    cases = [("tank", 1, "ˈtɑŋkən"), ("tanke", 2, "ˈtɑːŋkən")]
    for word, tone, ipa in cases:
        lemma = build_lemma(word, forms=[("tanken", ["Sing", "Def"])])
        [entry] = pronunciation.resolve_source_word(lemma, wordform="tanken")
        assert (entry.tone, entry.ipa) == (tone, ipa)


def test_linked_participle_keeps_its_stress(lexicon):
    lemma = build_lemma("maltraktere", "VERB", forms=[("maltraktert", ["<PerfPart>"])])
    [entry] = pronunciation.resolve_source_word(lemma, wordform="maltraktert")
    assert (entry.tone, entry.ipa) == (2, "ˈmɑːltrɑkˌteːʈ")


def test_documented_tones_match_the_source_rows(lexicon):
    path = K_FIXTURE.parents[2] / "docs/pronunciation-pipeline.md"
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| `"):
            continue
        form, word, expected = line.strip("| ").replace("`", "").split(" | ")
        tags = ["Sing", "Ind" if form == word else "Def"]
        lemma = build_lemma(word, forms=[(form, tags)])
        entries = pronunciation.resolve_source_word(lemma, wordform=form)
        assert {entry.tone for entry in entries} == {int(tone) for tone in expected.split(", ")}


def test_verbal_noun_keeps_the_tone_nst_files_under_its_verb(lexicon):
    [entry] = pronunciation.resolve_source_word(build_lemma("demring"))
    assert (entry.tone, entry.to_dict()["tone_status"]) == (2, "known")


@pytest.mark.parametrize("lexicon", [False], indirect=True)
@pytest.mark.parametrize(("word", "ipa"), [("antenne", "ɑnˈtɛnə"), ("vegtavle", "ˈvæ͡ɪˌtɑvlə")])
def test_first_variant_follows_the_source_order(lexicon, word, ipa):
    entries = pronunciation.resolve_source_word(build_lemma(word))
    assert len(entries) == 2
    assert entries[0].ipa == ipa


@pytest.mark.parametrize("lexicon", [False], indirect=True)
def test_phrase_word_with_ipa_variants_stays_lexical(lexicon):
    entry = pronunciation.resolve_lexical("mot", None)
    assert (entry.source, entry.ipa, entry.needs_review) == ("nb_uttale", "ˈmʊt", True)


def test_function_word_reading_comes_before_other_parts_of_speech(lexicon):
    entries = pronunciation.resolve_source_word(build_lemma("annen", "DET"))
    assert [entry.ipa for entry in entries] == ["ˈɑnn̩", "ˈɑːnn̩"]
