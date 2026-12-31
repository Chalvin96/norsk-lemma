"""Fetch, pronounce, generate occurrence English, and export the Bokmål lexicon."""

from __future__ import annotations

import logging

from norsk_lexicon.cli.arguments import build_parser
from norsk_lexicon.clients.llm.base import TranslatorError

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args()
    for field in ("batch_body_slots", "batch_headwords", "max_chars", "workers"):
        if getattr(args, field, None) is not None and getattr(args, field) <= 0:
            parser.error(f"--{field.replace('_', '-')} must be greater than zero")
    if hasattr(args, "articles_dir") and args.articles_dir is not None:
        args.articles_dir = args.articles_dir.resolve()
    if getattr(args, "lemma_dir", None) is not None:
        args.lemma_dir = args.lemma_dir.resolve()

    try:
        result = args.func(args)
        if isinstance(result, int):
            raise SystemExit(result)
    except TranslatorError as exc:
        logger.error("generation stopped; saved calls can be resumed: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
