from __future__ import annotations

import argparse
import json
from pathlib import Path

from norsk_lexicon.application.operations.export.editorial_report import build_editorial_report
from norsk_lexicon.application.operations.export.run import build_editorial_export_dir
from norsk_lexicon.cli.enrichment_arguments import (
    add_dir_args,
)
from norsk_lexicon.workspace.settings import (
    K_DEFAULT_RANKS_CSV,
)


def cmd_editorial_report(args: argparse.Namespace) -> None:
    report = build_editorial_report(
        lemma_dir=args.lemma_dir.resolve(),
        editorial_export_dir=build_editorial_export_dir(args),
        aliases_path=args.aliases_path,
        editorial_words_dir=args.editorial_words_dir,
        ranks_csv=args.ranks_csv,
        definition_order_path=args.definition_order_csv,
        articles_dir=args.articles_dir.resolve(),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


def add_parser(sub):
    p_editorial_report = sub.add_parser(
        "editorial-report",
        description="List Editorial words now in Ordbøkene and stale frequency/definition-order ids (read-only).",
        help="List Editorial words now in Ordbøkene and stale frequency/definition-order ids (read-only).",
    )
    add_dir_args(p_editorial_report)
    p_editorial_report.add_argument("--ranks-csv", type=Path, default=K_DEFAULT_RANKS_CSV)
    p_editorial_report.set_defaults(func=cmd_editorial_report)
