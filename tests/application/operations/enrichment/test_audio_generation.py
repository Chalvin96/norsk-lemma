import json
from pathlib import Path

import pytest

import norsk_lexicon.application.operations.enrichment.generate_audio as generate_audio
from norsk_lexicon.application.operations.enrichment.audio import load_manifest
from norsk_lexicon.clients.tts.google_tts import K_GOOGLE_TTS_TIMEOUT, synthesize_google_mp3
from norsk_lexicon.domain.source.audio import AudioJob
from tests.application.operations.enrichment.fixtures import (
    K_AUDIO_VOICE,
    build_lemma_fixture,
    collect_audio_job,
    run_audio,
    write_article_fixture,
    write_lemma_fixture,
)


def test_generate_audio_dry_run_lists_jobs_without_google_import(tmp_path: Path, capsys) -> None:
    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    write_lemma_fixture(lemma_dir, 1, build_lemma_fixture())

    rc = run_audio(
        lemma_dir,
        audio_dir,
        tmp_path / "articles",
        dry_run=True,
        confirm_cost=False,
    )

    captured = capsys.readouterr()
    assert rc == 0
    assert "pending api calls: 1" in captured.out
    assert "estimated cost:" in captured.out
    assert "bønner" in captured.out


def test_generate_audio_retries_transient_synthesis_failure_until_success(
    tmp_path: Path, monkeypatch
) -> None:
    import norsk_lexicon.application.operations.enrichment.generate_audio as generate_audio
    from norsk_lexicon.application.operations.enrichment.audio import file_sha256

    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"
    write_lemma_fixture(lemma_dir, 1, build_lemma_fixture())
    attempts = 0

    class ServiceUnavailable(Exception):
        pass

    def flaky_synthesis(_job: object, output_path: Path) -> None:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise ServiceUnavailable("service temporarily unavailable")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"recovered audio")

    monkeypatch.setattr(generate_audio.time, "sleep", lambda _seconds: None)

    assert (
        run_audio(
            lemma_dir,
            audio_dir,
            articles_dir,
            synthesize=flaky_synthesis,
            limit=1,
            confirm_cost=False,
        )
        == 0
    )

    job = collect_audio_job(lemma_dir)
    manifest = load_manifest(audio_dir / f"manifest-google-{K_AUDIO_VOICE}")
    assert attempts == 3
    assert manifest["items"][0]["content_sha256"] == file_sha256(
        audio_dir / "lemma" / "google" / K_AUDIO_VOICE / job.filename
    )


def test_google_tts_timeout_propagates_and_outer_audio_policy_retries(
    tmp_path: Path, monkeypatch
) -> None:
    calls, DeadlineExceeded = prepare_google_tts_timeout_propagates_and_outer_audio_policy_retries(
        tmp_path, monkeypatch
    )

    direct_output = tmp_path / "direct.mp3"
    direct_job = AudioJob(
        key=("bønner", None, None),
        text="bønner",
        provider="google",
        voice=K_AUDIO_VOICE,
        language_code="nb-NO",
        filename="direct.mp3",
    )
    with pytest.raises(DeadlineExceeded, match="timed out"):
        synthesize_google_mp3(direct_job, direct_output)
    assert calls[-1]["retry"] is None
    assert calls[-1]["timeout"] == K_GOOGLE_TTS_TIMEOUT

    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"
    write_lemma_fixture(lemma_dir, 1, build_lemma_fixture())
    monkeypatch.setattr(generate_audio.time, "sleep", lambda _seconds: None)

    assert (
        run_audio(
            lemma_dir,
            audio_dir,
            articles_dir,
            synthesize=synthesize_google_mp3,
            limit=1,
            confirm_cost=False,
        )
        == 0
    )
    assert len(calls) == 4
    assert all(call["retry"] is None for call in calls)
    assert all(call["timeout"] == K_GOOGLE_TTS_TIMEOUT for call in calls)
    assert (audio_dir / "lemma" / "google" / K_AUDIO_VOICE).exists()


def test_generate_audio_rejects_synthesis_without_output(tmp_path: Path) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import output_path_for_job

    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"
    write_lemma_fixture(lemma_dir, 1, build_lemma_fixture())
    output_path = output_path_for_job(audio_dir, collect_audio_job(lemma_dir))
    output_path.parent.mkdir(parents=True)
    output_path.write_bytes(b"previous audio")

    with pytest.raises(RuntimeError, match="without creating nonempty output"):
        run_audio(
            lemma_dir,
            audio_dir,
            articles_dir,
            synthesize=lambda _job, _path: None,
            limit=1,
            force=True,
            confirm_cost=False,
        )

    assert output_path.read_bytes() == b"previous audio"
    assert not list(output_path.parent.glob(".*.pending"))
    assert load_manifest(audio_dir / f"manifest-google-{K_AUDIO_VOICE}")["items"] == []


def test_generate_audio_exhaustion_raises_without_hashing_or_manifest_update(
    tmp_path: Path, monkeypatch
) -> None:
    (
        articles_dir,
        audio_dir,
        generate_audio,
        lemma_dir,
        manifest_path,
        output_before,
        output_path,
    ) = prepare_exhausted_audio(tmp_path, monkeypatch)
    attempts = 0
    hash_calls = 0

    class ResourceExhausted(Exception):
        pass

    def exhausted_synthesis(_job: object, _output_path: Path) -> None:
        nonlocal attempts
        attempts += 1
        raise ResourceExhausted("quota remains exhausted")

    real_file_sha256 = generate_audio.file_sha256

    def track_hash(path: Path) -> str:
        nonlocal hash_calls
        hash_calls += 1
        return real_file_sha256(path)

    monkeypatch.setattr(generate_audio.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(generate_audio, "file_sha256", track_hash)

    with pytest.raises(ResourceExhausted, match="quota remains exhausted"):
        run_audio(
            lemma_dir,
            audio_dir,
            articles_dir,
            synthesize=exhausted_synthesis,
            limit=1,
            force=True,
            confirm_cost=False,
        )

    assert attempts == 6
    assert hash_calls == 0
    assert output_path.read_bytes() == output_before
    assert load_manifest(manifest_path.with_suffix(""))["items"] == []


def test_generate_audio_no_pending_jobs_retains_valid_manifest_entries(tmp_path: Path) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import (
        file_sha256,
        output_path_for_job,
        write_manifest,
    )

    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"
    articles_dir.mkdir()
    write_lemma_fixture(
        lemma_dir,
        1,
        build_lemma_fixture(
            pronunciation=[{"source": "nb_uttale", "tone": 2, "tone_status": "known"}]
        ),
    )
    job = collect_audio_job(lemma_dir)
    output_path = output_path_for_job(audio_dir, job)
    output_path.parent.mkdir(parents=True)
    output_path.write_bytes(b"existing audio")
    job.content_sha256 = file_sha256(output_path)
    write_manifest(audio_dir, "google", job.voice, job.language_code, [job])

    def fail_synthesis(_job: object, _output_path: Path) -> None:
        raise AssertionError("valid existing audio should not be synthesized")

    assert run_audio(lemma_dir, audio_dir, articles_dir, synthesize=fail_synthesis) == 0

    manifest = load_manifest(audio_dir / "manifest-google-nb-NO-Chirp3-HD-Aoede")
    assert manifest["items"] == [
        {
            "text": "bønner",
            "file": job.filename,
            "path": job.relative_path,
            "url": job.public_url,
            "article_ids": [1],
            "source_lemma_ids": [10],
            "pronunciation_source": "nb_uttale",
            "tone_status": "known",
            "tone": 2,
            "content_sha256": job.content_sha256,
        }
    ]


def test_generate_audio_reconciles_current_associations_for_retained_job(tmp_path: Path) -> None:
    from dataclasses import replace

    from norsk_lexicon.application.operations.enrichment.audio import (
        file_sha256,
        output_path_for_job,
        write_manifest,
    )

    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"
    articles_dir.mkdir()
    write_lemma_fixture(lemma_dir, 2, build_lemma_fixture(source_lemma_id=20))
    current_job = collect_audio_job(lemma_dir)
    output_path = output_path_for_job(audio_dir, current_job)
    output_path.parent.mkdir(parents=True)
    output_path.write_bytes(b"existing audio")
    current_job.content_sha256 = file_sha256(output_path)
    old_job = replace(current_job, article_ids=[1], source_lemma_ids=[10])
    write_manifest(audio_dir, "google", current_job.voice, current_job.language_code, [old_job])

    def fail_synthesis(_job: object, _output_path: Path) -> None:
        raise AssertionError("valid existing audio should not be synthesized")

    assert run_audio(lemma_dir, audio_dir, articles_dir, synthesize=fail_synthesis) == 0

    manifest = load_manifest(audio_dir / "manifest-google-nb-NO-Chirp3-HD-Aoede")
    assert manifest["items"][0]["article_ids"] == [1, 2]
    assert manifest["items"][0]["source_lemma_ids"] == [10, 20]


def test_generate_audio_reconstructs_manifest_for_existing_mp3_without_tts(
    tmp_path: Path,
) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import (
        file_sha256,
        output_path_for_job,
    )

    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"
    articles_dir.mkdir()
    write_lemma_fixture(lemma_dir, 1, build_lemma_fixture())
    job = collect_audio_job(lemma_dir)
    output_path = output_path_for_job(audio_dir, job)
    output_path.parent.mkdir(parents=True)
    output_path.write_bytes(b"interrupted audio")
    expected_checksum = file_sha256(output_path)

    def fail_synthesis(_job: object, _output_path: Path) -> None:
        raise AssertionError("an existing MP3 without a manifest should be recovered")

    assert run_audio(lemma_dir, audio_dir, articles_dir, synthesize=fail_synthesis) == 0

    manifest = load_manifest(audio_dir / "manifest-google-nb-NO-Chirp3-HD-Aoede")
    assert manifest["items"][0]["file"] == job.filename
    assert manifest["items"][0]["content_sha256"] == expected_checksum
    assert manifest["items"][0]["source_lemma_ids"] == [10]


def test_generate_audio_limited_resumed_runs_retain_previous_manifest_entries(
    tmp_path: Path,
) -> None:
    articles_dir, audio_dir, existing_job, lemma_dir = (
        prepare_generate_audio_limited_resumed_runs_retain_previous_manifest_entries(tmp_path)
    )

    def fake_synthesis(job: object, output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(f"synthesized {job.text}".encode())

    for _ in range(2):
        assert (
            run_audio(
                lemma_dir,
                audio_dir,
                articles_dir,
                limit=1,
                confirm_cost=False,
                synthesize=fake_synthesis,
            )
            == 0
        )

    manifest = load_manifest(audio_dir / "manifest-google-nb-NO-Chirp3-HD-Aoede")
    assert {item["text"] for item in manifest["items"]} == {"bønner", "fisk", "gå"}
    preserved = next(item for item in manifest["items"] if item["text"] == "bønner")
    assert preserved["content_sha256"] == existing_job.content_sha256
    assert preserved["source_lemma_ids"] == [10]


def test_generate_audio_with_fake_synthesizer_writes_manifest(
    tmp_path: Path,
) -> None:
    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"
    write_lemma_fixture(lemma_dir, 1, build_lemma_fixture())
    write_article_fixture(articles_dir, 1, 10)

    def fake_synthesize(_job, output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake mp3")

    rc = run_audio(
        lemma_dir,
        audio_dir,
        articles_dir,
        limit=1,
        confirm_cost=False,
        synthesize=fake_synthesize,
    )

    assert rc == 0
    manifest = load_manifest(audio_dir / "manifest-google-nb-NO-Chirp3-HD-Aoede")
    item = manifest["items"][0]
    assert item["file"].endswith(".mp3")
    assert item["path"] == f"audio/lemma/google/nb-NO-Chirp3-HD-Aoede/{item['file']}"
    assert item["content_sha256"]
    assert "audio" not in json.loads((articles_dir / "1.json").read_text())["lemmas"][0]


def test_generate_audio_manifest_tracks_all_articles_for_shared_audio(tmp_path: Path) -> None:
    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"

    for article_id, source_lemma_id in [(1, 10), (2, 20)]:
        write_lemma_fixture(
            lemma_dir,
            article_id,
            build_lemma_fixture(source_lemma_id=source_lemma_id),
        )
        write_article_fixture(articles_dir, article_id, source_lemma_id)

    def fake_synthesize(_job, output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake mp3")

    rc = run_audio(
        lemma_dir,
        audio_dir,
        articles_dir,
        limit=2,
        confirm_cost=False,
        synthesize=fake_synthesize,
    )

    assert rc == 0
    manifest = load_manifest(audio_dir / "manifest-google-nb-NO-Chirp3-HD-Aoede")
    assert len(manifest["items"]) == 1
    item = manifest["items"][0]
    assert item["article_ids"] == [1, 2]
    assert item["source_lemma_ids"] == [10, 20]


def prepare_generate_audio_limited_resumed_runs_retain_previous_manifest_entries(tmp_path):
    from norsk_lexicon.application.operations.enrichment.audio import (
        collect_audio_jobs,
        file_sha256,
        output_path_for_job,
        write_manifest,
    )

    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"
    articles_dir.mkdir()
    write_lemma_fixture(
        lemma_dir,
        1,
        *[
            build_lemma_fixture(text, source_lemma_id)
            for source_lemma_id, text in [(10, "bønner"), (20, "fisk"), (30, "gå")]
        ],
    )
    jobs = collect_audio_jobs(
        lemma_dir, provider="google", voice=K_AUDIO_VOICE, language_code="nb-NO"
    )
    existing_job = jobs[0]
    existing_path = output_path_for_job(audio_dir, existing_job)
    existing_path.parent.mkdir(parents=True)
    existing_path.write_bytes(b"existing audio")
    existing_job.content_sha256 = file_sha256(existing_path)
    write_manifest(
        audio_dir, "google", existing_job.voice, existing_job.language_code, [existing_job]
    )
    return articles_dir, audio_dir, existing_job, lemma_dir


def prepare_exhausted_audio(tmp_path, monkeypatch):
    import norsk_lexicon.application.operations.enrichment.generate_audio as generate_audio
    from norsk_lexicon.application.operations.enrichment.audio import output_path_for_job

    lemma_dir = tmp_path / "lemma"
    audio_dir = tmp_path / "audio"
    articles_dir = tmp_path / "articles"
    write_lemma_fixture(lemma_dir, 1, build_lemma_fixture())
    job = collect_audio_job(lemma_dir)
    output_path = output_path_for_job(audio_dir, job)
    output_path.parent.mkdir(parents=True)
    output_path.write_bytes(b"previous audio")
    manifest_path = audio_dir / f"manifest-google-{K_AUDIO_VOICE}"
    output_before = output_path.read_bytes()
    return (
        articles_dir,
        audio_dir,
        generate_audio,
        lemma_dir,
        manifest_path,
        output_before,
        output_path,
    )


def prepare_google_tts_timeout_propagates_and_outer_audio_policy_retries(tmp_path, monkeypatch):
    import sys
    from types import ModuleType, SimpleNamespace

    calls: list[dict[str, object]] = []

    class DeadlineExceeded(Exception):
        pass

    class FakeClient:
        def synthesize_speech(self, **kwargs: object) -> object:
            calls.append(kwargs)
            if len(calls) <= 3:
                raise DeadlineExceeded("request timed out")
            return SimpleNamespace(audio_content=b"recovered audio")

    def build_message(**kwargs: object) -> dict[str, object]:
        return kwargs

    class FakeTextToSpeech:
        AudioEncoding = SimpleNamespace(MP3="MP3")
        AudioConfig = staticmethod(build_message)
        SynthesisInput = staticmethod(build_message)
        VoiceSelectionParams = staticmethod(build_message)
        TextToSpeechClient = FakeClient

    google_module = ModuleType("google")
    cloud_module = ModuleType("google.cloud")
    cloud_module.texttospeech = FakeTextToSpeech
    google_module.cloud = cloud_module
    monkeypatch.setitem(sys.modules, "google", google_module)
    monkeypatch.setitem(sys.modules, "google.cloud", cloud_module)
    return calls, DeadlineExceeded


def test_synthesis_failure_stops_queue_and_writes_manifest(tmp_path: Path) -> None:
    jobs = [
        AudioJob((str(i), None, None), str(i), "google", K_AUDIO_VOICE, "nb-NO", f"{i}.mp3")
        for i in range(250)
    ]
    calls = []

    def synthesize(job, path):
        calls.append(job.text)
        if job.text == "1":
            raise ValueError("failed clip")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"audio")

    with pytest.raises(ValueError, match="failed clip"):
        generate_audio.synthesize_pending_audio(
            jobs, [], tmp_path, K_AUDIO_VOICE, "nb-NO", None, 1, synthesize
        )
    manifest = load_manifest(tmp_path / f"manifest-google-{K_AUDIO_VOICE}")
    assert len(calls) < 250
    assert len(manifest["items"]) == len(list(tmp_path.rglob("*.mp3"))) == 1


def test_audio_reuses_remote_manifest_and_preserves_source(tmp_path: Path) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import write_manifest

    lemma_dir, audio_dir, articles = tmp_path / "lemma", tmp_path / "audio", tmp_path / "articles"
    write_lemma_fixture(
        lemma_dir,
        1,
        build_lemma_fixture(pronunciation=[{"tone_status": "known", "tone": 2}]),
        build_lemma_fixture("hund", 11),
    )
    write_article_fixture(articles, 1, 10)
    original = (articles / "1.json").read_bytes()
    job = collect_audio_job(lemma_dir)
    job.content_sha256 = "abc"
    job.filename = "historical.mp3"
    write_manifest(audio_dir, "google", K_AUDIO_VOICE, "nb-NO", [job])
    calls = []

    def synthesize(job, path):
        calls.append(job.text)
        path.write_bytes(b"audio")

    run_audio(lemma_dir, audio_dir, articles, synthesize=synthesize)
    run_audio(lemma_dir, audio_dir, articles, synthesize=synthesize)
    assert calls == ["hund"]
    assert (articles / "1.json").read_bytes() == original


def test_merge_manifest_jobs_does_not_duplicate_lemma_across_same_text_clips() -> None:
    from norsk_lexicon.application.operations.enrichment.generate_audio import _merge_manifest_jobs

    def job(filename: str, lemma_id: int) -> AudioJob:
        return AudioJob(
            key=("same", "known", 1),
            text="same",
            provider="google",
            voice=K_AUDIO_VOICE,
            language_code="nb-NO",
            filename=filename,
            source_lemma_ids=[lemma_id],
            content_sha256=filename,
        )

    merged = _merge_manifest_jobs([job("a.mp3", 1), job("b.mp3", 2)], [job("a.mp3", 2)])

    assert [item.source_lemma_ids for item in merged] == [[1], [2]]


def test_write_manifest_rejects_lemma_mapped_to_multiple_clips(tmp_path: Path) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import write_manifest

    first = AudioJob(
        key=("same", "known", 1),
        text="same",
        provider="google",
        voice=K_AUDIO_VOICE,
        language_code="nb-NO",
        filename="a.mp3",
        source_lemma_ids=[1],
    )
    second = AudioJob(
        key=first.key,
        text=first.text,
        provider=first.provider,
        voice=first.voice,
        language_code=first.language_code,
        filename="b.mp3",
        source_lemma_ids=[1],
    )

    with pytest.raises(ValueError, match="source_lemma_id 1.*multiple clips"):
        write_manifest(tmp_path, "google", K_AUDIO_VOICE, "nb-NO", [first, second])


def _clip(filename: str, lemma_ids: list[int], text: str = "mikro", tone: int = 1) -> AudioJob:
    return AudioJob(
        key=(text, "known", tone),
        text=text,
        provider="google",
        voice=K_AUDIO_VOICE,
        language_code="nb-NO",
        filename=filename,
        source_lemma_ids=lemma_ids,
        tone_status="known",
        tone=tone,
        content_sha256=filename,
    )


def test_merge_manifest_jobs_given_one_clip_for_lemmas_with_own_clips_expect_each_keeps_its_clip() -> (
    None
):
    from norsk_lexicon.application.operations.enrichment.generate_audio import _merge_manifest_jobs

    existing = [_clip("a.mp3", [1]), _clip("b.mp3", [2])]

    merged = _merge_manifest_jobs(existing, [_clip("a.mp3", [1, 2])])

    assert {job.filename: job.source_lemma_ids for job in merged} == {"a.mp3": [1], "b.mp3": [2]}
    assert [job.source_lemma_ids for job in existing] == [[1], [2]]


def test_merge_manifest_jobs_given_lemma_with_two_readings_expect_both_clips_kept() -> None:
    from norsk_lexicon.application.operations.enrichment.generate_audio import _merge_manifest_jobs

    existing = [_clip("t2.mp3", [1], text="der", tone=2)]

    merged = _merge_manifest_jobs(existing, [_clip("t1.mp3", [1], text="der", tone=1)])

    assert {job.filename: job.source_lemma_ids for job in merged} == {
        "t2.mp3": [1],
        "t1.mp3": [1],
    }


def test_write_manifest_given_lemma_with_two_readings_expect_accepted(tmp_path: Path) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import write_manifest

    jobs = [_clip("t2.mp3", [1], text="der", tone=2), _clip("t1.mp3", [1], text="der", tone=1)]

    write_manifest(tmp_path, "google", K_AUDIO_VOICE, "nb-NO", jobs)
