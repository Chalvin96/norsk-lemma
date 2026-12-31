from __future__ import annotations

import argparse
from pathlib import Path

import norsk_lexicon.application.operations.enrichment.frequency as frequency
from norsk_lexicon.application.operations.export.run import build_editorial_export_dir
from norsk_lexicon.cli.enrichment_arguments import (
    add_dir_args,
)
from norsk_lexicon.workspace.settings import (
    K_DEFAULT_RANKS_CSV,
)


def cmd_frequency(args: argparse.Namespace) -> None:
    report = frequency.run(
        args.lemma_dir.resolve(),
        args.ranks_csv.resolve(),
        args.report.resolve() if args.report is not None else None,
        dry_run=args.dry_run,
        editorial_dir=build_editorial_export_dir(args),
    )
    print(
        f"frequency done: {report['ranked_entries']} ranked entries, "
        f"{report['lemmas_ranked']} lemmas ranked"
    )


def add_parser(sub):
    p_freq = sub.add_parser(
        "frequency",
        description="Annotate lemma/ and editorial/ with frequency_rank (post-export, in place).",
        help="Annotate lemma/ and editorial/ with frequency_rank (post-export, in place).",
    )
    add_dir_args(p_freq)
    p_freq.add_argument("--ranks-csv", type=Path, default=K_DEFAULT_RANKS_CSV)
    p_freq.add_argument("--report", type=Path, help="Write a local JSON report to PATH.")
    p_freq.add_argument("--dry-run", action="store_true")
    p_freq.set_defaults(func=cmd_frequency)
