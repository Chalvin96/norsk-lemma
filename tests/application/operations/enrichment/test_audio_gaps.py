import json
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.enrichment import audio_gaps
from norsk_lexicon.application.operations.enrichment.audio import audio_filename, load_manifest
from tests.source_fixtures import PRODUCTIVE_BODY, write_published_source


def article(article_id, *lemmas):
    return {"article_id": article_id, "body": PRODUCTIVE_BODY, "lemmas": list(lemmas)}


def lemma(text, lemma_id, **extra):
    return {"id": lemma_id, "lemma": text, **extra}


def audio_block(text):
    return {"lemma": [{"text": text, "file": "x.mp3"}]}


def editorial(path, lemma_text, **extra):
    path.write_text(
        json.dumps(
            {
                "editorial_id": 1,
                "lemma": lemma_text,
                "pos": "NOUN",
                "primary_translation": "x",
                "word_forms": [{"word_form": lemma_text, "tags_json": []}],
                "definitions": [],
                **extra,
            },
            ensure_ascii=False,
        )
    )


@pytest.fixture
def workspace(tmp_path):
    articles, words, audio = tmp_path / "articles", tmp_path / "words", tmp_path / "audio"
    for directory in (articles, words, audio):
        directory.mkdir()
    return articles, words, audio


def write(articles, *raws):
    for raw in raws:
        write_published_source(articles / f"{raw['article_id']}.json", json.dumps(raw))


def fake_synthesize(job, path):
    path.write_bytes(f"mp3:{job.text}".encode())


def test_spoken_text_resolves_alternatives_and_drops_affix_hyphens():
    assert audio_gaps.spoken_text("[stekke|klippe] vingene på") == "stekke vingene på"
    assert audio_gaps.spoken_text("-fold") == "fold"
    assert audio_gaps.spoken_text("a-") == "a"
    assert audio_gaps.spoken_text("km/t") == "km t"
    assert audio_gaps.spoken_text("  fra  A til Å ") == "fra A til Å"
    assert audio_gaps.spoken_text("-") is None


def test_plan_covers_every_lemma_without_audio_and_skips_those_with_it(workspace):
    articles, words, _ = workspace
    write(
        articles,
        article(1, lemma("A", 11), lemma("hus", 12, audio=audio_block("hus"))),
        article(2, lemma("fra A til Å", 21, is_sub_article=True)),
    )
    editorial(words / "ord.json", "Kina")
    plan, _ = audio_gaps.plan_gaps(articles, words, {})
    assert sorted(job.text for job in plan.jobs.values()) == ["A", "Kina", "fra A til Å", "hus"]
    assert len(plan.lemma_jobs) == 4


def test_tone_and_text_key_the_clip_and_existing_files_are_reused(workspace):
    articles, words, _ = workspace
    pron = [{"tone_status": "unknown", "tone": None, "source": "nb_g2p_tokens"}]
    write(
        articles,
        article(1, lemma("ad acta", 1, pronunciation=pron)),
        article(2, lemma("ad acta", 2, pronunciation=pron)),
    )
    name = audio_filename("google", audio_gaps.K_VOICE, "nb-NO", "ad acta", "unknown", None)
    plan, _ = audio_gaps.plan_gaps(articles, words, {name: {"content_sha256": "abc"}})
    (job,) = plan.jobs.values()
    assert job.filename == name and job.article_ids == [1, 2]
    assert plan.pending == [] and job.content_sha256 == "abc"


def test_dry_run_reports_characters_and_cost_without_writing(workspace):
    articles, words, audio = workspace
    write(articles, article(1, lemma("hund", 1)))
    manifest = audio / "manifest.json"
    manifest.write_text(json.dumps({"items": []}))
    report = audio_gaps.run(articles, words, audio, manifest, dry_run=True)
    assert report["files"] == 1 and report["characters"] == 4
    assert report["estimated_cost_usd"] == pytest.approx(0.00012)
    assert list(audio.glob("lemma/**/*.mp3")) == []


def test_run_requires_cost_confirmation_and_caps_the_estimate(workspace):
    articles, words, audio = workspace
    write(articles, article(1, lemma("hund", 1)))
    manifest = audio / "manifest.json"
    manifest.write_text(json.dumps({"items": []}))
    with pytest.raises(SystemExit, match="confirm-cost"):
        audio_gaps.run(articles, words, audio, manifest, synthesize=fake_synthesize)
    write(articles, article(2, lemma("x" * 600_000, 2)))
    with pytest.raises(SystemExit, match="exceeds"):
        audio_gaps.run(
            articles, words, audio, manifest, confirm_cost=True, synthesize=fake_synthesize
        )


def test_run_synthesizes_embeds_and_writes_a_new_only_upload_manifest(workspace):
    articles, words, audio = workspace
    write(articles, article(1, lemma("fra A til Å", 1, is_sub_article=True), lemma("hund", 2)))
    editorial(words / "kina.json", "Kina")
    manifest = audio / "existing.json"
    manifest.write_text(json.dumps({"items": []}))
    report = audio_gaps.run(
        articles, words, audio, manifest, confirm_cost=True, synthesize=fake_synthesize
    )
    assert report["synthesized"] == 3 and report["upload_files"] == 3
    upload = json.loads((audio / report["upload_manifest"].rsplit("/", 1)[1]).read_text())
    assert sorted(item["text"] for item in upload["items"]) == ["Kina", "fra A til Å", "hund"]
    assert all(
        (audio / item["path"].removeprefix("audio/")).stat().st_size > 0 for item in upload["items"]
    )
    again = audio_gaps.run(
        articles, words, audio, audio / "manifest-google-nb-NO-Chirp3-HD-Aoede.json", dry_run=True
    )
    assert again["files"] == 0


def test_rerun_after_an_interrupted_run_synthesizes_only_what_is_missing(workspace):
    articles, words, audio = workspace
    write(articles, article(1, lemma("hund", 1), lemma("katt", 2), lemma("ku", 3)))
    manifest = audio / "existing.json"
    manifest.write_text(json.dumps({"items": []}))
    calls = []

    def flaky(job, path):
        calls.append(job.text)
        if job.text == "katt":
            raise RuntimeError("quota")
        fake_synthesize(job, path)

    with pytest.raises(RuntimeError):
        audio_gaps.run(
            articles, words, audio, manifest, confirm_cost=True, workers=1, synthesize=flaky
        )
    calls.clear()
    report = audio_gaps.run(
        articles, words, audio, manifest, confirm_cost=True, workers=1, synthesize=fake_synthesize
    )
    assert report["already_synthesized_locally"] + report["synthesized"] == 3
    assert report["upload_files"] == 3 and report["synthesized"] < 3


def test_audio_gaps_interrupted_after_upload_manifest_keeps_main_manifest(workspace, monkeypatch):
    articles, words, audio = workspace
    write(articles, article(1, lemma("hund", 1)))
    main = audio / f"manifest-google-{audio_gaps.K_VOICE}.json"
    main.write_text(json.dumps({"items": []}))
    real_write = audio_gaps.write_manifest
    calls = 0

    def interrupted(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise KeyboardInterrupt
        return real_write(*args, **kwargs)

    monkeypatch.setattr(audio_gaps, "write_manifest", interrupted)
    with pytest.raises(KeyboardInterrupt):
        audio_gaps.run(articles, words, audio, main, confirm_cost=True, synthesize=fake_synthesize)
    assert main.with_suffix("").is_dir()
    assert load_manifest(main.with_suffix(""))["items"]


def test_audio_gaps_rebuild_uses_manifest_and_preserves_sources(workspace):
    articles, words, audio = workspace
    write(articles, article(1, lemma("hund", 1, audio=audio_block("stale")), lemma("katt", 2)))
    editorial(words / "word.json", "katt", audio=[{"file": "stale.mp3"}])
    sources = [articles / "1.json", words / "word.json"]
    before = [p.read_bytes() for p in sources]
    manifest = audio / f"manifest-google-{audio_gaps.K_VOICE}.json"
    manifest.write_text(json.dumps({"items": []}))
    calls = []

    def synthesize(job, path):
        calls.append(job.text)
        fake_synthesize(job, path)

    audio_gaps.run(articles, words, audio, manifest, confirm_cost=True, synthesize=synthesize)
    audio_gaps.run(articles, words, audio, manifest, confirm_cost=True, synthesize=synthesize)
    assert sorted(calls) == ["hund", "katt"]
    assert [p.read_bytes() for p in sources] == before


def test_audio_gaps_reuses_remote_historical_filename(workspace):
    articles, words, audio = workspace
    write(
        articles, article(1, lemma("hund", 1, pronunciation=[{"tone_status": "known", "tone": 2}]))
    )
    manifest = audio / f"manifest-google-{audio_gaps.K_VOICE}.json"
    manifest.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "text": "hund",
                        "file": "old.mp3",
                        "url": "https://example.com/old.mp3",
                        "content_sha256": "abc",
                        "tone_status": "known",
                        "tone": 2,
                        "source_lemma_ids": [1],
                    }
                ]
            }
        )
    )
    calls = []

    def synthesize(job, path):
        calls.append(job.text)
        fake_synthesize(job, path)

    audio_gaps.run(articles, words, audio, manifest, confirm_cost=True, synthesize=synthesize)
    assert calls == []


def test_retry_keeps_interrupted_clips_in_upload_manifest(workspace):
    articles, words, audio = workspace
    write(articles, article(1, lemma("hund", 1), lemma("katt", 2)))
    main = audio / f"manifest-google-{audio_gaps.K_VOICE}.json"
    main.write_text(json.dumps({"items": []}))

    def flaky(job, path):
        if job.text == "katt":
            raise RuntimeError("quota")
        fake_synthesize(job, path)

    with pytest.raises(RuntimeError, match="quota"):
        audio_gaps.run(articles, words, audio, main, confirm_cost=True, workers=1, synthesize=flaky)
    report = audio_gaps.run(
        articles, words, audio, main, confirm_cost=True, workers=1, synthesize=fake_synthesize
    )
    upload = json.loads(Path(report["upload_manifest"]).read_text())
    assert sorted(item["text"] for item in upload["items"]) == ["hund", "katt"]
    assert sorted(item["text"] for item in load_manifest(main.with_suffix(""))["items"]) == [
        "hund",
        "katt",
    ]


def test_held_lemmas_with_noncanonical_clips_need_no_synthesis(workspace):
    articles, words, audio = workspace
    pron = [{"tone_status": "known", "tone": 1}]
    write(
        articles,
        article(1, lemma("dom", 1, pronunciation=pron), lemma("dom", 2, pronunciation=pron)),
    )
    manifest = audio / f"manifest-google-{audio_gaps.K_VOICE}.json"
    manifest.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "text": "dom",
                        "file": f"old-{identity}.mp3",
                        "content_sha256": "abc",
                        "tone_status": "known",
                        "tone": 1,
                        "source_lemma_ids": [identity],
                    }
                    for identity in (1, 2)
                ]
            }
        )
    )
    calls = []

    def synthesize(job, path):
        calls.append(job.text)
        fake_synthesize(job, path)

    report = audio_gaps.run(articles, words, audio, manifest, dry_run=True)
    assert report["lemmas_without_audio"] == 0
    assert report["files"] == 0
    audio_gaps.run(articles, words, audio, manifest, confirm_cost=True, synthesize=synthesize)
    assert calls == []
    assert len(load_manifest(manifest.with_suffix(""))["items"]) == 2
