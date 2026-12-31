import json

import pytest

from norsk_lexicon.application.operations.export.run import export_article
from norsk_lexicon.cli.arguments import build_parser
from norsk_lexicon.domain.english.store import EnglishStore
from tests.application.operations.export.rebuild_utils import build_article, build_explanation
from tests.source_fixtures import admit_all


def test_export_does_not_reuse_previous_audio_or_frequency(tmp_path):
    raw = build_article(1, [build_explanation("betydning", "meaning")])
    old = {
        "id": {"source": "ordbokene", "value": 1},
        "lemmas": [
            {
                "lemma": raw["lemmas"][0]["lemma"],
                "pos": "NOUN",
                "hgno": None,
                "source_lemma_id": raw["lemmas"][0].get("id"),
                "audio": {"lemma": [{"file": "stale.mp3"}]},
                "frequency_rank": 10,
            }
        ],
    }
    (tmp_path / "1.json").write_text(json.dumps(old))
    export_article(
        ((1, raw), EnglishStore({})),
        lemma_dir=tmp_path,
        force=False,
        lookup=admit_all({1: raw}.get),
    )
    lemma = json.loads((tmp_path / "1.json").read_text())["lemmas"][0]
    assert "audio" not in lemma
    assert "frequency_rank" not in lemma


def test_export_attaches_manifest_audio_only_for_matching_lemma(tmp_path, caplog):
    from norsk_lexicon.application.operations.export.run import run_export
    from tests.application.operations.export.rebuild_utils import write_source_article

    raw = build_article(1, [build_explanation("betydning", "meaning")])
    raw["lemmas"][0].update(
        lemma="-ord/tekst", pronunciation=[{"tone_status": "verified", "tone": 1}]
    )
    articles = tmp_path / "articles"
    write_source_article(articles, raw)
    editorial = tmp_path / "words"
    editorial.mkdir()
    (tmp_path / "aliases.csv").write_text("alias,target,note\n")
    (tmp_path / "missing.csv").write_text("article_id,source_ids\n")
    audio = tmp_path / "audio"
    audio.mkdir()
    clip = {
        "text": "ord tekst",
        "tone_status": "verified",
        "tone": 1,
        "file": "clip.mp3",
        "path": "audio/clip.mp3",
        "url": "https://example.test/clip.mp3",
        "source_lemma_ids": [1],
    }
    from norsk_lexicon.application.operations.enrichment.audio import save_manifest

    save_manifest(
        audio / "manifest-google-nb-NO-Chirp3-HD-Aoede",
        {
            "provider": "google",
            "voice": "nb-NO-Chirp3-HD-Aoede",
            "language_code": "nb-NO",
            "items": [clip],
        },
    )
    args = build_parser().parse_args(
        [
            "export",
            "--articles-dir",
            str(articles),
            "--lemma-dir",
            str(tmp_path / "elsewhere" / "lemma"),
            "--editorial-words-dir",
            str(editorial),
            "--aliases-path",
            str(tmp_path / "aliases.csv"),
            "--audio-dir",
            str(audio),
            "--store",
            str(tmp_path / "store"),
            "--definition-order-csv",
            str(tmp_path / "missing.csv"),
        ]
    )
    run_export(args)
    result = json.loads((args.lemma_dir / "1.json").read_text())["lemmas"][0]
    assert result["audio"]["lemma"][0]["file"] == "clip.mp3"
    raw["lemmas"][0]["id"] = 2
    write_source_article(articles, raw)
    run_export(args)
    result = json.loads((args.lemma_dir / "1.json").read_text())["lemmas"][0]
    assert "audio" not in result
    raw["lemmas"][0]["id"] = 1
    raw["lemmas"][0]["pronunciation"][0]["tone"] = 2
    write_source_article(articles, raw)
    run_export(args)
    result = json.loads((args.lemma_dir / "1.json").read_text())["lemmas"][0]
    assert result["audio"]["lemma"][0]["file"] == "clip.mp3"
    assert result["audio"]["lemma"][0]["tone_verified"] is False
    manifest = audio / "manifest-google-nb-NO-Chirp3-HD-Aoede"
    import shutil

    shutil.rmtree(manifest)
    run_export(args)
    assert str(manifest) in caplog.text


def test_release_rejects_missing_audio_manifest(tmp_path):
    from norsk_lexicon.application.operations.release import run_release
    from tests.application.operations.export.rebuild_utils import write_source_article

    articles = tmp_path / "articles"
    write_source_article(articles, build_article(1, [build_explanation("ord")]))
    audio = tmp_path / "audio"
    args = build_parser().parse_args(
        [
            "release",
            "--articles-dir",
            str(articles),
            "--audio-dir",
            str(audio),
            "--dry-run",
            "--store",
            str(tmp_path / "store"),
            "--lemma-dir",
            str(tmp_path / "lemma"),
            "--editorial-words-dir",
            str(tmp_path / "words"),
            "--aliases-path",
            str(tmp_path / "aliases.csv"),
            "--definition-order-csv",
            str(tmp_path / "missing.csv"),
            "--output-dir",
            str(tmp_path / "dist"),
        ]
    )
    with pytest.raises(ValueError, match="audio manifest.*manifest-google"):
        run_release(args)


def test_audio_gaps_preserves_existing_lemma_clips_on_export(tmp_path):
    from norsk_lexicon.application.operations.enrichment import audio_gaps
    from norsk_lexicon.application.operations.enrichment.audio import audio_filename, load_manifest
    from norsk_lexicon.application.operations.export.run import article_audio_index, index_audio
    from tests.application.operations.export.rebuild_utils import write_source_article

    articles, words, audio, output = (
        tmp_path / name for name in ("articles", "words", "audio", "out")
    )
    for directory in (articles, words, audio, output):
        directory.mkdir()
    raws = []
    for aid, text, identity in ((10576, "dom", 12369), (10577, "dom", 12368), (10578, "-dom", 73)):
        raw = build_article(aid, [build_explanation("meaning")])
        raw["lemmas"][0].update(
            id=identity, lemma=text, pronunciation=[{"tone_status": "known", "tone": 1}]
        )
        write_source_article(articles, raw)
        raws.append(raw)
    canonical = audio_filename("google", audio_gaps.K_VOICE, "nb-NO", "dom", "known", 1)
    manifest = audio / f"manifest-google-{audio_gaps.K_VOICE}.json"
    manifest.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "text": "dom",
                        "tone_status": "known",
                        "tone": 1,
                        "file": "705c93a40718.mp3",
                        "content_sha256": "a",
                        "source_lemma_ids": [12369, 12368],
                    },
                    {
                        "text": "dom",
                        "tone_status": "known",
                        "tone": 1,
                        "file": canonical,
                        "content_sha256": "b",
                        "source_lemma_ids": [73],
                    },
                ]
            }
        )
    )
    audio_gaps.run(articles, words, audio, manifest, confirm_cost=True)
    index = index_audio(load_manifest(manifest.with_suffix("")))
    for raw, expected in zip(
        raws, ("705c93a40718.mp3", "705c93a40718.mp3", canonical), strict=True
    ):
        aid = raw["article_id"]
        export_article(
            ((aid, raw), EnglishStore({})),
            lemma_dir=output,
            force=False,
            lookup=admit_all({aid: raw}.get),
            audio_index=article_audio_index(raw, index),
        )
        result = json.loads((output / f"{aid}.json").read_text())["lemmas"][0]
        assert result["audio"]["lemma"][0]["file"] == expected


def test_audio_gaps_preserves_article_association_for_null_id(tmp_path):
    from norsk_lexicon.application.operations.enrichment import audio_gaps
    from norsk_lexicon.application.operations.enrichment.audio import audio_filename, load_manifest
    from norsk_lexicon.application.operations.export.run import article_audio_index, index_audio
    from tests.application.operations.export.rebuild_utils import write_source_article

    articles, words, audio, output = (tmp_path / n for n in ("articles", "words", "audio", "out"))
    for directory in (articles, words, audio, output):
        directory.mkdir()
    raw = build_article(1, [build_explanation("meaning")])
    raw["lemmas"] = [
        {
            **raw["lemmas"][0],
            "id": identity,
            "lemma": "dom",
            "pronunciation": [{"tone_status": "known", "tone": 1}],
        }
        for identity in (None, 42)
    ]
    write_source_article(articles, raw)
    canonical = audio_filename("google", audio_gaps.K_VOICE, "nb-NO", "dom", "known", 1)
    manifest = audio / f"manifest-google-{audio_gaps.K_VOICE}.json"
    manifest.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "text": "dom",
                        "tone_status": "known",
                        "tone": 1,
                        "file": name,
                        "content_sha256": "abc",
                        "article_ids": [aid],
                    }
                    for name, aid in (("historical.mp3", 1), (canonical, 2))
                ]
            }
        )
    )
    report = audio_gaps.run(articles, words, audio, manifest, confirm_cost=True)
    index = index_audio(load_manifest(manifest.with_suffix("")))
    export_article(
        ((1, raw), EnglishStore({})),
        lemma_dir=output,
        force=False,
        lookup=admit_all({1: raw}.get),
        audio_index=article_audio_index(raw, index),
    )
    lemmas = json.loads((output / "1.json").read_text())["lemmas"]
    assert report["lemmas_without_audio"] == 0
    assert lemmas[0]["audio"]["lemma"][0]["file"] == "historical.mp3"
    assert lemmas[1]["audio"]["lemma"][0]["file"] == canonical


def test_export_null_lemma_id_matches_audio_by_article(tmp_path):
    from norsk_lexicon.application.operations.export.run import article_audio_index, index_audio

    raw = build_article(134445, [build_explanation("meaning")])
    raw["lemmas"][0].update(id=None, lemma="v")
    clip = {"text": "v", "file": "v.mp3", "article_ids": [134445]}
    other = {"text": "v", "file": "other.mp3", "article_ids": [999]}
    index = index_audio({"items": [clip, other]})
    export_article(
        ((134445, raw), EnglishStore({})),
        lemma_dir=tmp_path,
        force=False,
        lookup=admit_all({134445: raw}.get),
        audio_index=article_audio_index(raw, index),
    )
    result = json.loads((tmp_path / "134445.json").read_text())["lemmas"][0]
    assert result["audio"]["lemma"][0]["file"] == "v.mp3"
    index = index_audio({"items": [other]})
    export_article(
        ((134445, raw), EnglishStore({})),
        lemma_dir=tmp_path,
        force=False,
        lookup=admit_all({134445: raw}.get),
        audio_index=article_audio_index(raw, index),
    )
    assert "audio" not in json.loads((tmp_path / "134445.json").read_text())["lemmas"][0]
