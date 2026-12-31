"""CLI registration for `lexicon check-data`."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from norsk_lexicon.application.operations.check_data import run_check_data
from norsk_lexicon.clients.ordbokene.pin import K_DEFAULT_SOURCE_PIN
from norsk_lexicon.domain.panel.reference_overrides import K_REFERENCE_OVERRIDES
from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE
from norsk_lexicon.workspace.settings import K_DEFAULT_EDITORIAL_WORDS_DIR


def add_parser(sub: Any) -> None:
    parser: argparse.ArgumentParser = sub.add_parser(
        "check-data",
        description=(
            "Validate tracked repository data: all 128 English store shards, "
            "editorial word schemas, source pin, and stray files in data/english/."
        ),
        help="Validate tracked English shards, editorial schemas, and source pin.",
    )
    parser.add_argument("--store", type=Path, default=K_DEFAULT_STORE)
    parser.add_argument("--editorial-words-dir", type=Path, default=K_DEFAULT_EDITORIAL_WORDS_DIR)
    parser.add_argument("--source-pin", type=Path, default=K_DEFAULT_SOURCE_PIN)
    parser.add_argument("--reference-overrides", type=Path, default=K_REFERENCE_OVERRIDES)
    parser.set_defaults(func=run_check_data)
