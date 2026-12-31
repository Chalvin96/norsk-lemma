"""Pronunciation and audio enrichment commands."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from norsk_lexicon.cli.enrichment_arguments import (
    K_DEFAULT_AUDIO_DIR,
    K_LEKSIKA_PATH,
    K_NEWWORDS_PATH,
    add_audio_args,
    add_dir_args,
    add_pronunciation_args,
    add_run_args,
)
from norsk_lexicon.workspace.settings import K_DEFAULT_ARTICLES_DIR, K_DEFAULT_EDITORIAL_WORDS_DIR

logger = logging.getLogger(__name__)


def cmd_pronounce(args: argparse.Namespace) -> None:
    if getattr(args, "dry_run", False):
        logger.info("dry-run — skipping pronounce")
        return
    if getattr(args, "check", False):
        from norsk_lexicon.application.operations.enrichment.tonelag_check import check_tonelag

        check_tonelag(
            args.articles_dir.absolute(),
            previous_overlay=args.compare_overlay,
            editorial_dir=args.editorial_words_dir,
        )
        return
    from norsk_lexicon.application.operations.enrichment.pronunciation import run

    run(
        args.articles_dir.absolute(),
        Path(args.leksika),
        Path(args.newwords),
        workers=args.workers,
        force=args.force,
        limit=args.limit,
    )


def cmd_pronounce_gaps(args: argparse.Namespace) -> None:
    from norsk_lexicon.application.operations.enrichment.expression_pronunciation import run

    result = run(
        args.articles_dir.absolute(),
        args.editorial_words_dir.resolve(),
        Path(args.leksika),
        Path(args.newwords),
        dry_run=args.dry_run,
        refresh=args.refresh,
    )
    print(json.dumps(result, sort_keys=True))


def cmd_audio(args: argparse.Namespace) -> None:
    from norsk_lexicon.application.operations.enrichment import generate_audio

    generate_audio.run(
        lemma_dir=args.lemma_dir.resolve(),
        articles_dir=args.articles_dir.resolve(),
        audio_dir=args.audio_dir.resolve(),
        voice=args.voice,
        language_code=args.language_code,
        dry_run=args.dry_run,
        limit=args.limit,
        force=args.force,
        enrich_only=args.enrich_only,
        confirm_cost=args.confirm_cost,
        price_per_million_chars=args.price_per_million_chars,
        list_voices=args.list_voices,
        workers=args.workers,
    )


def cmd_audio_gaps(args: argparse.Namespace) -> None:
    from norsk_lexicon.application.operations.enrichment.audio import manifest_path
    from norsk_lexicon.application.operations.enrichment.audio_gaps import K_VOICE, run

    existing = args.existing_manifest or manifest_path(args.audio_dir, K_VOICE)
    result = run(
        args.articles_dir.resolve(),
        args.editorial_words_dir.resolve(),
        args.audio_dir.resolve(),
        existing.resolve(),
        dry_run=args.dry_run,
        confirm_cost=args.confirm_cost,
        workers=args.workers,
    )
    print(json.dumps(result, sort_keys=True))


def cmd_upload_audio(args: argparse.Namespace) -> int:
    from norsk_lexicon.application.operations.enrichment.upload_audio import (
        K_CACHE_CONTROL,
        K_CONTENT_TYPE,
        K_REPO_ROOT,
        load_items,
        make_client,
        upload_items,
    )
    from norsk_lexicon.domain.source.audio import K_AUDIO_BASE_URL

    load_dotenv(K_REPO_ROOT / ".env")
    items = load_items(args.manifest)
    if args.limit:
        items = items[: args.limit]
    client = bucket = None
    extra_args = {"ContentType": K_CONTENT_TYPE, "CacheControl": K_CACHE_CONTROL}
    if acl := os.environ.get("S3_OBJECT_ACL"):
        extra_args["ACL"] = acl
    if not args.dry_run:
        bucket = os.environ.get("S3_BUCKET")
        if not bucket:
            sys.exit("error: missing env var: S3_BUCKET (see .env.example)")
        client = make_client()
    uploaded, skipped, missing_local, bad_key = upload_items(
        items, args, client, bucket, extra_args
    )
    verb = "would upload" if args.dry_run else "uploaded"
    print(
        f"\n{verb}: {uploaded}  skipped (already present): {skipped}  "
        f"missing local: {missing_local}  unsafe keys: {bad_key}"
    )
    if uploaded and not args.dry_run:
        print(f"public base: {K_AUDIO_BASE_URL}/<path>")
    return 0


def add_parsers(sub) -> None:
    from norsk_lexicon.application.operations.enrichment.upload_audio import K_DEFAULT_MANIFEST

    p_pr = sub.add_parser(
        "pronounce",
        description="Enrich articles with IPA pronunciation.",
        help="Enrich articles with IPA pronunciation.",
    )
    add_dir_args(p_pr)
    add_run_args(p_pr)
    add_pronunciation_args(p_pr)
    p_pr.add_argument("--check", action="store_true", help="Run the tonelag release check.")
    p_pr.add_argument(
        "--compare-overlay",
        type=Path,
        help="With --check, print changed tones against these shards.",
    )
    p_pr.set_defaults(func=cmd_pronounce)

    p_pg = sub.add_parser(
        "pronounce-gaps",
        description="Fill lemmas without IPA: single words, and multiword lemmas from their tokens.",
        help="Fill lemmas without IPA from per-token pronunciations.",
    )
    p_pg.add_argument("--articles-dir", type=Path, default=K_DEFAULT_ARTICLES_DIR)
    p_pg.add_argument("--editorial-words-dir", type=Path, default=K_DEFAULT_EDITORIAL_WORDS_DIR)
    p_pg.add_argument("--leksika", default=str(K_LEKSIKA_PATH))
    p_pg.add_argument("--newwords", default=str(K_NEWWORDS_PATH))
    p_pg.add_argument(
        "--refresh",
        action="store_true",
        help="Re-resolve existing token-joined IPA instead of filling gaps.",
    )
    p_pg.add_argument("--dry-run", action="store_true")
    p_pg.set_defaults(func=cmd_pronounce_gaps)

    p_audio = sub.add_parser(
        "audio",
        description="Generate lemma audio with Google Cloud Text-to-Speech.",
        help="Generate lemma audio with Google Cloud Text-to-Speech.",
    )
    add_dir_args(p_audio)
    add_run_args(p_audio)
    add_audio_args(p_audio)
    p_audio.set_defaults(func=cmd_audio)

    p_ag = sub.add_parser(
        "audio-gaps",
        description="Synthesize local MP3s for lemmas and editorial words without a recording.",
        help="Synthesize local MP3s for lemmas without audio (never uploads).",
    )
    p_ag.add_argument("--articles-dir", type=Path, default=K_DEFAULT_ARTICLES_DIR)
    p_ag.add_argument("--editorial-words-dir", type=Path, default=K_DEFAULT_EDITORIAL_WORDS_DIR)
    p_ag.add_argument("--audio-dir", type=Path, default=K_DEFAULT_AUDIO_DIR)
    p_ag.add_argument("--existing-manifest", type=Path, default=None)
    p_ag.add_argument("--workers", type=int, default=8)
    p_ag.add_argument("--confirm-cost", action="store_true")
    p_ag.add_argument("--dry-run", action="store_true")
    p_ag.set_defaults(func=cmd_audio_gaps)

    p_up = sub.add_parser(
        "upload-audio",
        description="Upload generated audio to S3-compatible object storage.",
        help="Upload generated audio to S3-compatible object storage.",
    )
    p_up.set_defaults(func=cmd_upload_audio, parser=p_up)
    p_up.add_argument("--manifest", type=Path, default=K_DEFAULT_MANIFEST)
    p_up.add_argument("--dry-run", action="store_true", help="list actions without uploading")
    p_up.add_argument("--force", action="store_true", help="re-upload even if the object exists")
    p_up.add_argument("--limit", type=int, default=0, help="upload at most N files (0 = all)")
