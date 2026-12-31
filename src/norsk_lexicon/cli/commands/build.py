from __future__ import annotations

import argparse
from pathlib import Path

from norsk_lexicon.application.operations.export.run import run_export
from norsk_lexicon.cli.commands.enrichment import cmd_pronounce
from norsk_lexicon.cli.commands.fetch import cmd_fetch
from norsk_lexicon.cli.enrichment_arguments import (
    K_DEFAULT_AUDIO_DIR,
    add_dir_args,
    add_pronunciation_args,
    add_run_args,
)


def cmd_build(args: argparse.Namespace) -> None:
    cmd_fetch(args)
    cmd_pronounce(args)
    run_export(args)


def add_parser(sub):
    p_build = sub.add_parser(
        "build",
        description="Run fetch → pronounce → export.",
        help="Run fetch → pronounce → export.",
    )
    add_dir_args(p_build)
    p_build.add_argument("--audio-dir", type=Path, default=K_DEFAULT_AUDIO_DIR)
    add_run_args(p_build)
    add_pronunciation_args(p_build)
    p_build.set_defaults(func=cmd_build)
