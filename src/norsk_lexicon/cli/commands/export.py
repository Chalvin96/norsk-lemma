"""Export, release, qualifier, and verification commands."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from norsk_lexicon.application.operations.approve_qualifiers import generate as generate_qualifiers
from norsk_lexicon.application.operations.export.run import run_export
from norsk_lexicon.application.operations.export.verify_faithful_export import (
    run as run_verify_faithful,
)
from norsk_lexicon.application.operations.release import run_release
from norsk_lexicon.cli.enrichment_arguments import add_dir_args, add_run_args
from norsk_lexicon.cli.panel_options import add_panel_arguments, build_panel_options
from norsk_lexicon.domain.panel.qualifiers import K_TABLE
from norsk_lexicon.domain.source.reference_frames import collect_frame_inventory
from norsk_lexicon.workspace.atomic import write_text_atomically
from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE
from norsk_lexicon.workspace.settings import (
    K_DEFAULT_AUDIO_DIR,
    K_DEFAULT_RANKS_CSV,
    K_DEFAULT_WORKERS,
)


def _run_qualifiers(args) -> None:
    if args.command == "generate":
        result = generate_qualifiers(args.articles_dir, args.output)
    else:
        from norsk_lexicon.application.operations.approve_qualifiers import approve_labels
        from norsk_lexicon.clients.llm.base import TranslatorError

        try:
            result = approve_labels(
                args.articles_dir,
                args.output,
                args.journal,
                args.evidence,
                panel=build_panel_options(args),
            )
        except (TranslatorError, ValueError) as exc:
            args.parser.exit(2, str(exc) + "\n")
    print(json.dumps(result))


def _run_reference_frames(args) -> None:
    inventory = collect_frame_inventory(args.articles_dir)
    write_text_atomically(args.output, json.dumps(inventory, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps({"article_refs": inventory["article_refs"], "frames": len(inventory["frames"])})
    )


def add_parsers(sub) -> None:
    p_ex = sub.add_parser(
        "export",
        description="Build lemma/ from enriched articles.",
        help="Build lemma/ from enriched articles.",
    )
    add_dir_args(p_ex)
    p_ex.add_argument("--audio-dir", type=Path, default=K_DEFAULT_AUDIO_DIR)
    add_run_args(p_ex)
    p_ex.add_argument("--store", type=Path, default=K_DEFAULT_STORE)
    p_ex.add_argument(
        "--source-pin", type=Path, default=None, help="Source pin file (default data/source.json)."
    )
    p_ex.add_argument("--workers", type=int, default=K_DEFAULT_WORKERS)
    p_ex.set_defaults(func=run_export)

    p_rel = sub.add_parser(
        "release", help="Build export and frequency, then publish a full snapshot."
    )
    add_dir_args(p_rel)
    p_rel.add_argument("--audio-dir", type=Path, default=K_DEFAULT_AUDIO_DIR)
    p_rel.add_argument(
        "--release-date",
        type=date.fromisoformat,
        help="Snapshot date for a reproducible rebuild (YYYY-MM-DD).",
    )
    p_rel.add_argument("--store", type=Path, default=K_DEFAULT_STORE)
    p_rel.add_argument(
        "--source-pin", type=Path, default=None, help="Source pin file (default data/source.json)."
    )
    p_rel.add_argument("--ranks-csv", type=Path, default=K_DEFAULT_RANKS_CSV)
    p_rel.add_argument("--output-dir", type=Path, default=Path("dist/release"))
    p_rel.add_argument("--workers", type=int, default=K_DEFAULT_WORKERS)
    p_rel.add_argument(
        "--dry-run", action="store_true", help="Build local artifacts without publishing."
    )
    p_rel.add_argument(
        "--resume-public",
        metavar="TAG",
        help="Finish publishing TAG publicly from its artifacts in --output-dir.",
    )
    p_rel.set_defaults(func=run_release)

    p_qual = sub.add_parser(
        "qualifiers",
        description="Collect dictionary qualifiers or approve their English labels.",
        help="Collect dictionary qualifiers or approve their English labels.",
    )
    p_qual.set_defaults(func=_run_qualifiers, parser=p_qual)
    commands = p_qual.add_subparsers(dest="command", required=True)
    for command in ("generate", "approve"):
        subparser = commands.add_parser(command)
        subparser.add_argument("--articles-dir", required=True, type=Path)
        subparser.add_argument(
            "--output",
            type=Path,
            required=command == "generate",
            default=K_TABLE if isinstance(K_TABLE, Path) else None,
        )
        if command == "approve":
            subparser.add_argument("--journal", type=Path, required=True)
            subparser.add_argument("--evidence", type=Path, required=True)
            add_panel_arguments(subparser)

    p_rf = sub.add_parser(
        "reference-frames",
        description="Inventory reference anchor frames in source articles.",
        help="Inventory reference anchor frames in source articles.",
    )
    p_rf.set_defaults(func=_run_reference_frames, parser=p_rf)
    p_rf.add_argument("--articles-dir", required=True, type=Path)
    p_rf.add_argument("--output", required=True, type=Path)

    p_vf = sub.add_parser(
        "verify-faithful-export",
        description="Verify Norwegian source fidelity and retained English.",
        help="Verify Norwegian source fidelity and retained English.",
    )
    p_vf.set_defaults(func=run_verify_faithful, parser=p_vf)
    p_vf.add_argument("--articles-dir", required=True, type=Path)
    p_vf.add_argument("--lemma-dir", required=True, type=Path)
    p_vf.add_argument("--previous-export", required=True, type=Path)
    p_vf.add_argument("--output-dir", required=True, type=Path)
