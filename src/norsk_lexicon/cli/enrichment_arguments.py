from __future__ import annotations

import argparse
from pathlib import Path

from norsk_lexicon.workspace.settings import (
    K_DEFAULT_ALIASES_PATH,
    K_DEFAULT_ARTICLES_DIR,
    K_DEFAULT_AUDIO_DIR,
    K_DEFAULT_DEFINITION_ORDER_PATH,
    K_DEFAULT_EDITORIAL_WORDS_DIR,
    K_DEFAULT_LEMMA_DIR,
    K_DEFAULT_WORKERS,
    K_REPO_ROOT,
)

K_DEFAULT_GOOGLE_VOICE = "nb-NO-Chirp3-HD-Aoede"
K_DEFAULT_LANGUAGE_CODE = "nb-NO"
K_DEFAULT_PRICE_PER_MILLION_CHARS = 30.0
K_LEKSIKA_PATH = K_REPO_ROOT / "data/nb_uttale_leksika/e_written_pronunciation_lexicon.csv"
K_NEWWORDS_PATH = K_REPO_ROOT / "data/nb_uttale_tillegg/newwords_2022.csv"


def add_audio_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--audio-dir", type=Path, default=K_DEFAULT_AUDIO_DIR)
    parser.add_argument("--voice", default=K_DEFAULT_GOOGLE_VOICE)
    parser.add_argument("--language-code", default=K_DEFAULT_LANGUAGE_CODE)
    parser.add_argument(
        "--enrich-only",
        action="store_true",
        help="Skip synthesis; refresh metadata in the existing manifest.",
    )
    parser.add_argument("--confirm-cost", action="store_true")
    parser.add_argument(
        "--price-per-million-chars", type=float, default=K_DEFAULT_PRICE_PER_MILLION_CHARS
    )
    parser.add_argument("--list-voices", action="store_true")
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Worker count: CPU count for --enrich-only, 8 concurrent TTS requests otherwise.",
    )


def add_pronunciation_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--leksika", default=str(K_LEKSIKA_PATH))
    parser.add_argument("--newwords", default=str(K_NEWWORDS_PATH))
    parser.add_argument("--workers", type=int, default=K_DEFAULT_WORKERS)


def add_dir_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--articles-dir", type=Path, default=K_DEFAULT_ARTICLES_DIR)
    p.add_argument("--lemma-dir", type=Path, default=K_DEFAULT_LEMMA_DIR)
    p.add_argument("--aliases-path", type=Path, default=K_DEFAULT_ALIASES_PATH)
    p.add_argument("--editorial-words-dir", type=Path, default=K_DEFAULT_EDITORIAL_WORDS_DIR)
    p.add_argument(
        "--editorial-export-dir",
        type=Path,
        default=None,
        help="Editorial word export directory (default: editorial/ beside --lemma-dir).",
    )
    p.add_argument(
        "--definition-order-csv",
        type=Path,
        default=K_DEFAULT_DEFINITION_ORDER_PATH,
        help="Curated article_id,source_ids CSV; emits definition_order only.",
    )


def add_run_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--limit", type=int)
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true")
