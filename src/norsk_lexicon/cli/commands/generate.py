import argparse
import json
from pathlib import Path

from norsk_lexicon.application.operations.generate import generate
from norsk_lexicon.cli.panel_options import build_panel_options
from norsk_lexicon.domain.panel.policy import K_BATCH_BODY_SLOTS, K_BATCH_HEADWORDS, K_MAX_CHARS
from norsk_lexicon.workspace.settings import (
    K_DEFAULT_ARTICLES_DIR,
)


def cmd_generate(args: argparse.Namespace) -> None:
    if args.article_ids_file is None:
        raise ValueError("--article-ids-file is required for ordinary generation")
    result = generate(
        article_ids_file=args.article_ids_file,
        articles_dir=args.articles_dir,
        store_path=args.store,
        panel=build_panel_options(args),
        body_slots=args.batch_body_slots,
        headwords=args.batch_headwords,
        max_chars=args.max_chars,
        dry_run=args.dry_run,
        grade_all=args.grade_all,
        regenerate_stale=args.regenerate_stale,
        workers=args.workers,
        spend_cap=args.spend_cap,
    )
    print(json.dumps(result))


def add_parser(sub):
    from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE

    parser = sub.add_parser(
        "generate",
        description="Generate occurrence English through the translator.",
        help="Generate occurrence English through the translator.",
    )
    parser.add_argument("--articles-dir", type=Path, default=K_DEFAULT_ARTICLES_DIR)
    parser.add_argument("--store", type=Path, default=K_DEFAULT_STORE)
    parser.add_argument("--article-ids-file", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--spend-cap",
        type=float,
        default=None,
        help="Stop at reported OpenRouter spend in USD; in-flight calls may exceed it.",
    )
    parser.add_argument(
        "--batch-body-slots",
        type=int,
        default=K_BATCH_BODY_SLOTS,
        help="Close a body batch before the next article would exceed this many body slots.",
    )
    parser.add_argument(
        "--batch-headwords",
        type=int,
        default=K_BATCH_HEADWORDS,
        help="Close a headword batch before the next article would exceed this many headwords.",
    )
    parser.add_argument("--max-chars", type=int, default=K_MAX_CHARS)
    from norsk_lexicon.cli.panel_options import add_panel_arguments

    add_panel_arguments(parser)
    parser.add_argument("--grade-all", action="store_true")
    parser.add_argument(
        "--regenerate-stale",
        action="store_true",
        help="Also regenerate English kept as stale (default: only missing English).",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.set_defaults(func=cmd_generate)
