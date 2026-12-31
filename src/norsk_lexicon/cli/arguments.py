"""Register every lexicon command with one argparse dispatcher."""

import argparse

from norsk_lexicon.application.operations import import_cache
from norsk_lexicon.cli.commands import (
    build,
    check_data,
    check_store,
    editorial_report,
    enrichment,
    export,
    fetch,
    frequency,
    generate,
)


def build_parser():
    root = argparse.ArgumentParser(prog="lexicon", description="Bokmål lexicon data pipeline.")
    sub = root.add_subparsers(dest="command", required=True)
    check_data.add_parser(sub)
    check_store.add_parser(sub)
    editorial_report.add_parser(sub)
    fetch.add_parser(sub)
    enrichment.add_parsers(sub)
    frequency.add_parser(sub)
    build.add_parser(sub)
    generate.add_parser(sub)
    export.add_parsers(sub)
    import_cache.add_parser(sub)
    return root
