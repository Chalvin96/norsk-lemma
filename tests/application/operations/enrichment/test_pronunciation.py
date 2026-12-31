import json

from norsk_lexicon.workspace.pronunciation_overlay import read_source_article


def test_pronunciation_tone_metadata_is_learner_facing() -> None:
    from norsk_lexicon.application.operations.enrichment.pronunciation import PronEntry

    tone_1 = PronEntry(sampa=None, ipa="ˈɑ", tone=1, source="nb_g2p").to_dict()
    tone_2 = PronEntry(sampa=None, ipa="ˈɑ", tone=2, source="nb_g2p").to_dict()
    no_tone = PronEntry(sampa=None, ipa="ɑ", tone=None, source="nb_g2p").to_dict()
    trusted_no_tone = PronEntry(sampa=None, ipa="ɑ", tone=None, source="nb_uttale").to_dict()

    assert tone_1["tone_label"] == "Accent 1"
    assert tone_1["tone_status"] == "known"
    assert tone_2["tone_label"] == "Accent 2"
    assert tone_2["tone_status"] == "known"
    assert "tone_label" not in no_tone
    assert no_tone["tone_status"] == "unknown"
    assert trusted_no_tone["tone_status"] == "none"


def test_pronunciation_skip_check_backfills_tone_metadata() -> None:
    from norsk_lexicon.application.operations.enrichment.pronunciation import (
        add_missing_tone_metadata,
        all_non_null_enriched,
    )

    article = {
        "lemmas": [
            {
                "pronunciation": [{"ipa": "ˈɑ", "tone": 1, "source": "nb_uttale"}],
                "paradigm_info": [
                    {
                        "inflection": [
                            {
                                "word_form": "test",
                                "pronunciation": [{"ipa": "ɑ", "tone": None, "source": "nb_g2p"}],
                            }
                        ]
                    }
                ],
            }
        ]
    }

    assert all_non_null_enriched(article) is True
    assert add_missing_tone_metadata(article) is True
    assert article["lemmas"][0]["pronunciation"][0]["tone_label"] == "Accent 1"
    assert article["lemmas"][0]["pronunciation"][0]["tone_status"] == "known"
    inf_pron = article["lemmas"][0]["paradigm_info"][0]["inflection"][0]["pronunciation"][0]
    assert "tone_label" not in inf_pron
    assert inf_pron["tone_status"] == "unknown"
    assert add_missing_tone_metadata(article) is False


def test_enrich_article_backfills_tone_label_without_reresolving(tmp_path, monkeypatch) -> None:
    import norsk_lexicon.application.operations.enrichment.pronunciation as enrich_pronunciation

    article_path = tmp_path / "article.json"
    article_path.write_text(
        json.dumps(
            {
                "article_id": 1,
                "lemmas": [
                    {
                        "lemma": "test",
                        "pronunciation": [{"ipa": "ˈɑ", "tone": 1, "source": "nb_uttale"}],
                        "paradigm_info": [
                            {
                                "inflection": [
                                    {
                                        "word_form": "test",
                                        "pronunciation": [
                                            {"ipa": "ˈɑ", "tone": 2, "source": "nb_uttale"}
                                        ],
                                    }
                                ]
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    def fail_resolve(*_args):
        raise AssertionError("resolve should not run for schema-only backfill")

    monkeypatch.setattr(enrich_pronunciation, "resolve", fail_resolve)

    counts = enrich_pronunciation.enrich_article(article_path, force=False)
    data = read_source_article(article_path)

    assert counts == {}
    assert data["lemmas"][0]["pronunciation"][0]["tone_label"] == "Accent 1"
    assert data["lemmas"][0]["pronunciation"][0]["tone_status"] == "known"
    inf_pron = data["lemmas"][0]["paradigm_info"][0]["inflection"][0]["pronunciation"][0]
    assert inf_pron["tone_label"] == "Accent 2"
    assert inf_pron["tone_status"] == "known"


def test_enrich_article_only_resolves_missing_pronunciations(tmp_path, monkeypatch) -> None:
    article_path, enrich_pronunciation, g2p_calls = (
        prepare_enrich_article_only_resolves_missing_pronunciations(tmp_path, monkeypatch)
    )

    def fake_g2p_entries(wordforms):
        g2p_calls.append(wordforms)
        return {
            "missing": enrich_pronunciation.PronEntry(
                sampa=None,
                ipa="ˈmɪsɪŋ",
                tone=2,
                source="nb_g2p",
                prosody_trusted=False,
                needs_review=True,
            )
        }

    monkeypatch.setattr(enrich_pronunciation, "g2p_entries", fake_g2p_entries)

    counts = enrich_pronunciation.enrich_article(article_path, force=False)
    data = read_source_article(article_path)
    forms = {
        inf["word_form"]: inf["pronunciation"][0]
        for inf in data["lemmas"][0]["paradigm_info"][0]["inflection"]
    }

    assert g2p_calls == [["missing"]]
    assert counts["nb_g2p"] == 1
    assert forms["known"]["source"] == "nb_uttale"
    assert forms["known"]["tone_label"] == "Accent 1"
    assert forms["known"]["tone_status"] == "known"
    assert forms["missing"]["source"] == "nb_g2p"
    assert forms["missing"]["tone_label"] == "Accent 2"
    assert forms["missing"]["tone_status"] == "known"


def test_resolve_skips_nb_g2p_for_multiword_or_bracket_forms(monkeypatch) -> None:
    import norsk_lexicon.application.operations.enrichment.pronunciation as enrich_pronunciation

    def fail_transcribe(_words):
        raise AssertionError("nb-g2p should not run for expression wordforms")

    monkeypatch.setattr(enrich_pronunciation.nb_g2p, "transcribe_words", fail_transcribe)

    assert enrich_pronunciation.resolve("ta høyde for", None) is None
    assert enrich_pronunciation.resolve("[fikse|ordne] biffen", None) is None


def prepare_enrich_article_only_resolves_missing_pronunciations(tmp_path, monkeypatch):
    import norsk_lexicon.application.operations.enrichment.pronunciation as enrich_pronunciation

    article_path = tmp_path / "article.json"
    existing = {"ipa": "ˈɑ", "tone": 1, "source": "nb_uttale"}
    article_path.write_text(
        json.dumps(
            {
                "article_id": 1,
                "lemmas": [
                    {
                        "lemma": "test",
                        "paradigm_info": [
                            {
                                "tags": ["NOUN"],
                                "inflection": [
                                    {"word_form": "known", "pronunciation": [existing]},
                                    {"word_form": "missing", "pronunciation": []},
                                ],
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    g2p_calls = []
    return article_path, enrich_pronunciation, g2p_calls
