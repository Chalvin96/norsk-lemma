"""CLI command that validates the English store format."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from norsk_lexicon.application.operations.check_store import check_store
from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE


def cmd_check_store(args) -> int:
    try:
        result = check_store(args.store, tuple(args.shards))
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


def add_parser(sub) -> None:
    help_text = "Validate the format of the English store shards."
    parser = sub.add_parser("check-store", description=help_text, help=help_text)
    parser.add_argument("--store", type=Path, default=K_DEFAULT_STORE)
    parser.add_argument("shards", nargs="*", type=Path, help="shard files; default: all")
    parser.set_defaults(func=cmd_check_store)
