import json
from pathlib import Path

from norsk_lexicon.domain.source.audio import AudioJob
from tests.source_fixtures import PRODUCTIVE_BODY, declare_publication, write_published_source


def write_lemma_fixture(
    lemma_dir: Path,
    article_id: int,
    *lemmas: dict,
) -> None:
    lemma_dir.mkdir(parents=True, exist_ok=True)
    (lemma_dir / f"{article_id}.json").write_text(
        json.dumps(
            {
                "schema_version": 7,
                "id": {"source": "ordbokene", "value": article_id},
                "lemmas": list(lemmas),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def build_lemma_fixture(
    text: str = "bønner",
    source_lemma_id: int = 10,
    *,
    pronunciation: list[dict] | None = None,
    is_sub_article: bool = False,
) -> dict:
    return {
        "lemma": text,
        "source_lemma_id": source_lemma_id,
        "is_sub_article": is_sub_article,
        "word_forms": []
        if pronunciation is None
        else [{"word_form": text, "pronunciation": pronunciation}],
    }


def write_article_fixture(articles_dir: Path, article_id: int, source_lemma_id: int) -> None:
    articles_dir.mkdir(parents=True, exist_ok=True)
    write_published_source(
        articles_dir / f"{article_id}.json",
        json.dumps(
            {
                "article_id": article_id,
                "lemmas": [{"lemma": "bønner", "id": source_lemma_id}],
                "body": PRODUCTIVE_BODY,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def collect_audio_job(lemma_dir: Path):
    from norsk_lexicon.application.operations.enrichment.audio import collect_audio_jobs

    return collect_audio_jobs(
        lemma_dir,
        provider="google",
        voice=K_AUDIO_VOICE,
        language_code="nb-NO",
    )[0]


def run_audio(
    lemma_dir: Path,
    audio_dir: Path,
    articles_dir: Path,
    *,
    synthesize=None,
    limit: int | None = None,
    force: bool = False,
    confirm_cost: bool = True,
    **kwargs: object,
) -> int:
    import norsk_lexicon.application.operations.enrichment.generate_audio as generate_audio

    declare_publication(articles_dir)
    options = {
        "lemma_dir": lemma_dir,
        "audio_dir": audio_dir,
        "voice": K_AUDIO_VOICE,
        "language_code": "nb-NO",
        "dry_run": False,
        "limit": limit,
        "force": force,
        "confirm_cost": confirm_cost,
        "price_per_million_chars": 30.0,
        "articles_dir": articles_dir,
    }
    if synthesize is not None:
        options["synthesize"] = synthesize
    options.update(kwargs)
    return generate_audio.run(**options)


def build_article_with_pos(pos_tag: str) -> dict:
    return {
        "article_id": 1,
        "lemmas": [
            {
                "id": 1,
                "lemma": "test",
                "hgno": 1,
                "paradigm_info": [{"tags": [pos_tag], "inflection": []}],
            }
        ],
        "body": PRODUCTIVE_BODY,
    }


def build_article_with_definitions(*contents: str) -> dict:
    return {
        "article_id": 1,
        "lemmas": [
            {
                "id": 1,
                "lemma": "test",
                "hgno": 1,
                "paradigm_info": [{"tags": ["NOUN"], "inflection": []}],
            },
        ],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 100 + i,
                    "elements": [{"type_": "explanation", "content": c, "items": []}],
                }
                for i, c in enumerate(contents)
            ]
        },
    }


K_AUDIO_VOICE = "nb-NO-Chirp3-HD-Aoede"


def build_audio_article(article_id: int, lemma_id: int) -> dict:
    return {
        "article_id": article_id,
        "lemmas": [
            {
                "lemma": "coulomb",
                "hgno": 0,
                "id": lemma_id,
                "paradigm_info": [],
                "pronunciation": [{"tone": 1, "tone_status": "known", "source": "nb_uttale"}],
            }
        ],
        "body": PRODUCTIVE_BODY,
    }


def build_audio_job(article_id: int, lemma_id: int) -> AudioJob:
    return AudioJob(
        key=("coulomb", None, 1),
        text="coulomb",
        provider="google",
        voice="nb-NO-Chirp3-HD-Aoede",
        language_code="nb-NO",
        filename="62eb544244cd.mp3",
        article_ids=[article_id],
        source_lemma_ids=[lemma_id],
        tone_status=None,
        tone=1,
        content_sha256="deadbeef",
    )
