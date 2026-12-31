from pathlib import Path

from tests.application.operations.enrichment.fixtures import (
    build_lemma_fixture,
    write_lemma_fixture,
)


def test_audio_jobs_dedupe_by_text_and_tone_and_skip_expressions(tmp_path: Path) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import collect_audio_jobs

    lemma_dir = tmp_path / "lemma"
    write_lemma_fixture(
        lemma_dir,
        1,
        build_lemma_fixture(
            pronunciation=[{"source": "nb_uttale", "tone": 2, "tone_status": "known"}]
        ),
        build_lemma_fixture("ta høyde for", 11, is_sub_article=True),
    )
    write_lemma_fixture(
        lemma_dir,
        2,
        build_lemma_fixture(
            source_lemma_id=12,
            pronunciation=[{"source": "nb_uttale", "tone": 2, "tone_status": "known"}],
        ),
    )

    jobs = collect_audio_jobs(
        lemma_dir, provider="google", voice="nb-NO-Chirp3-HD-Aoede", language_code="nb-NO"
    )

    assert [job.text for job in jobs] == ["bønner"]
    assert jobs[0].key == ("bønner", "known", 2)
    assert jobs[0].article_ids == [1, 2]
    assert jobs[0].source_lemma_ids == [10, 12]
    assert jobs[0].filename.endswith(".mp3")
    assert "/" not in jobs[0].filename


def test_audio_jobs_keep_tonal_homographs_separate(tmp_path: Path) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import collect_audio_jobs

    lemma_dir = tmp_path / "lemma"
    write_lemma_fixture(
        lemma_dir,
        1,
        build_lemma_fixture("tanken", 1, pronunciation=[{"tone": 1, "tone_status": "known"}]),
        build_lemma_fixture("tanken", 2, pronunciation=[{"tone": 2, "tone_status": "known"}]),
    )

    jobs = collect_audio_jobs(
        lemma_dir, provider="google", voice="nb-NO-Chirp3-HD-Aoede", language_code="nb-NO"
    )

    assert [(job.text, job.tone) for job in jobs] == [("tanken", 1), ("tanken", 2)]
    assert jobs[0].filename != jobs[1].filename


def test_manifest_checksum_index_preserves_first_duplicate() -> None:
    from norsk_lexicon.application.operations.enrichment.audio import manifest_checksum_index

    manifest = {
        "items": [
            {"file": "duplicate.mp3", "content_sha256": "first"},
            {"file": "duplicate.mp3", "content_sha256": "last"},
        ]
    }

    assert manifest_checksum_index(manifest)["duplicate.mp3"] == "first"


def test_audio_jobs_read_lemma_pronunciation(tmp_path: Path) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import collect_audio_jobs

    lemma_dir = tmp_path / "lemma"
    write_lemma_fixture(
        lemma_dir,
        1,
        {
            "lemma": "hund",
            "source_lemma_id": 1,
            "pronunciation": [{"tone_status": "known", "tone": 2}],
        },
    )
    jobs = collect_audio_jobs(lemma_dir, provider="google", voice="voice", language_code="nb-NO")
    assert jobs[0].key == ("hund", "known", 2)
