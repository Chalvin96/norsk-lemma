import json

from norsk_lexicon.application.operations.enrichment import pronunciation
from norsk_lexicon.workspace.pronunciation_overlay import read_source_article


def test_enrich_article_updates_legacy_model_metadata_and_resolves_missing_lemmas(
    tmp_path, monkeypatch
):
    path = tmp_path / "article.json"
    existing = {"ipa": "ˈɑ", "tone": 1, "source": "nb_g2p", "tone_status": "known"}
    path.write_text(
        json.dumps(
            {
                "article_id": 1,
                "lemmas": [{"lemma": "a", "pronunciation": [existing]}, {"lemma": "mangler"}],
            }
        ),
        encoding="utf-8",
    )

    def transcribe(words):
        assert words == ["mangler"]
        return [(words[0], ["M", "AH2", "NG", "L", "AX0", "R"])]

    monkeypatch.setattr(pronunciation.nb_g2p, "transcribe_words", transcribe)
    pronunciation.enrich_article(path, force=False)
    known, generated = read_source_article(path)["lemmas"]

    assert known["pronunciation"] == [
        {**existing, "tone_status": "estimated", "tone_label": "Accent 1"}
    ]
    [entry] = generated["pronunciation"]
    assert entry["tone"] == 2
    assert entry["tone_label"] == "Accent 2"
    assert entry["tone_status"] == "estimated"
    assert entry["prosody_trusted"] is False


def test_resolve_skips_nb_g2p_for_multiword_or_bracket_forms(monkeypatch):
    def fail_transcribe(_words):
        raise AssertionError("nb-g2p should not run for expressions")

    monkeypatch.setattr(pronunciation.nb_g2p, "transcribe_words", fail_transcribe)

    assert pronunciation.resolve("ta høyde for", None) is None
    assert pronunciation.resolve("[fikse|ordne] biffen", None) is None
