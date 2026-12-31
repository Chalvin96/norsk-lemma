from __future__ import annotations

import argparse
import hashlib
import logging
from pathlib import Path

from norsk_lexicon.cli.enrichment_arguments import (
    add_dir_args,
)
from norsk_lexicon.clients.ordbokene.source import ensure_articles_dir

logger = logging.getLogger(__name__)


def cmd_fetch(args: argparse.Namespace) -> None:
    from norsk_lexicon.clients.ordbokene.pin import load_source_pin

    articles_dir = args.articles_dir.resolve()
    pin_path = getattr(args, "source_pin", None)
    if getattr(args, "dry_run", False):
        existing = sum(1 for _ in articles_dir.glob("*.json")) if articles_dir.exists() else 0
        action = "re-download" if args.force or args.update_pin else "download if empty"
        logger.info("dry-run — would %s articles (%d currently present)", action, existing)
        return
    if getattr(args, "update_pin", False):
        _update_pin(articles_dir, pin_path)
    else:
        ensure_articles_dir(articles_dir, force=args.force, pin=load_source_pin(pin_path))
    count = sum(1 for _ in articles_dir.glob("*.json"))
    logger.info("fetch done — %d articles in %s", count, articles_dir)


def _update_pin(articles_dir: Path, pin_path: Path | None) -> None:
    """Fetch the current upstream snapshot and record it as the new pin."""
    from dataclasses import replace
    from datetime import UTC, datetime

    from norsk_lexicon.clients.ordbokene.pin import (
        K_ARCHIVE_COPY,
        K_DEFAULT_SOURCE_PIN,
        K_MARKER,
        SourcePin,
        load_source_pin,
        write_source_pin,
    )
    from norsk_lexicon.clients.ordbokene.source import _fetch_published_list
    from norsk_lexicon.domain.source.published import published_list_path

    ensure_articles_dir(articles_dir, force=True)
    listing = published_list_path(articles_dir).read_bytes()
    if _fetch_published_list().encode("utf-8") != listing:
        raise ValueError(
            "the Ordbøkene published list changed during the fetch; run `lexicon fetch --update-pin` again"
        )
    pin = SourcePin(
        (articles_dir / K_MARKER).read_text(encoding="utf-8").strip(),
        (articles_dir / K_ARCHIVE_COPY).stat().st_size,
        hashlib.sha256(listing).hexdigest(),
        len(listing),
        fetched=datetime.now(UTC).date().isoformat(),
    )
    path = pin_path or K_DEFAULT_SOURCE_PIN
    previous = load_source_pin(path)
    if previous is not None:
        pin = replace(pin, release_download=previous.release_download)
    write_source_pin(path, pin)
    logger.info("pinned source archive %s in %s", pin.archive_sha256, path)


def add_parser(sub):
    p_fetch = sub.add_parser(
        "fetch",
        description=(
            "Download the pinned Ordbøkene snapshot: from the GitHub release named in the pin, "
            "else from Ordbøkene, checked against the pin either way."
        ),
        help="Download the pinned Ordbøkene snapshot.",
    )
    add_dir_args(p_fetch)
    p_fetch.add_argument("--force", action="store_true", help="Re-download even if articles exist.")
    p_fetch.add_argument("--dry-run", action="store_true")
    p_fetch.add_argument(
        "--source-pin", type=Path, default=None, help="Source pin file (default data/source.json)."
    )
    p_fetch.add_argument(
        "--update-pin",
        action="store_true",
        help=(
            "Refresh from Ordbøkene today and record it as the new pin (rare, about once a "
            "semester). Clears release_tag until a release carries the new snapshot."
        ),
    )
    p_fetch.set_defaults(func=cmd_fetch)
