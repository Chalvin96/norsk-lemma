import json
from pathlib import Path

from tests.source_fixtures import declare_publication, write_published_source


def test_generate_audio_enrich_only_dry_run_does_not_write_articles(tmp_path: Path) -> None:
    article_path, articles_dir, audio_dir, generate_audio, manifest_path = (
        prepare_generate_audio_enrich_only_dry_run_does_not_write_articles(tmp_path)
    )
    manifest_path.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "text": "bønner",
                        "file": "clip.mp3",
                        "source_lemma_ids": [10],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    before = article_path.read_bytes()

    assert (
        generate_audio.run(
            lemma_dir=tmp_path / "lemma",
            audio_dir=audio_dir,
            voice="nb-NO-Chirp3-HD-Aoede",
            language_code="nb-NO",
            dry_run=True,
            limit=None,
            force=False,
            confirm_cost=False,
            price_per_million_chars=30.0,
            articles_dir=articles_dir,
            enrich_only=True,
        )
        == 0
    )
    assert article_path.read_bytes() == before


def prepare_generate_audio_enrich_only_dry_run_does_not_write_articles(tmp_path):
    import norsk_lexicon.application.operations.enrichment.generate_audio as generate_audio

    articles_dir = tmp_path / "articles"
    audio_dir = tmp_path / "audio"
    articles_dir.mkdir()
    declare_publication(articles_dir)
    audio_dir.mkdir()
    article_path = articles_dir / "1.json"
    write_published_source(
        article_path,
        json.dumps(
            {
                "article_id": 1,
                "lemmas": [{"id": 10, "lemma": "bønner"}],
                "body": {"definitions": []},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest_path = audio_dir / "manifest-google-nb-NO-Chirp3-HD-Aoede.json"
    return article_path, articles_dir, audio_dir, generate_audio, manifest_path
