#!/usr/bin/env python3
"""Generate and verify README.md article and pending counts from data/release-metadata.json."""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path
from typing import Any

K_REPO_ROOT = Path(__file__).resolve().parent.parent
K_DEFAULT_METADATA = K_REPO_ROOT / "data" / "release-metadata.json"
K_DEFAULT_README = K_REPO_ROOT / "README.md"
K_DEFAULT_SOURCE_PIN = K_REPO_ROOT / "data" / "source.json"
K_DEFAULT_EDITORIAL_DIR = K_REPO_ROOT / "data" / "editorial" / "words"


def load_metadata(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"release metadata must be a JSON object: {path}")
    return data


def metadata_from_manifest(
    manifest_path: Path, source_pin_path: Path, editorial_dir: Path
) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_pin = json.loads(source_pin_path.read_text(encoding="utf-8"))
    editorial_count = sum(1 for _ in editorial_dir.glob("*.json"))
    articles = manifest["coverage"]["articles"]
    fields = manifest["coverage"]["fields"]
    total_articles = int(articles["total"])
    return {
        "tag": manifest["tag"],
        "schema_version": int(manifest["schema_version"]),
        "source_fetched": source_pin["fetched"],
        "articles": {
            "total": total_articles,
            "ordbokene": total_articles - editorial_count,
            "editorial": editorial_count,
            "pending": int(articles["pending"]),
            "stale": int(articles.get("stale", 0)),
        },
        "fields": {
            "total": int(fields["total"]),
            "generated": int(fields["generated"]),
            "editorial": int(fields["editorial"]),
            "pending": int(fields["pending"]),
            "stale": int(fields.get("stale", 0)),
        },
    }


def validate_metadata_consistency(metadata: dict[str, Any]) -> list[str]:
    articles = metadata["articles"]
    if articles["ordbokene"] + articles["editorial"] == articles["total"]:
        return []
    return [
        "release metadata article counts do not add up: "
        f"{articles['ordbokene']} + {articles['editorial']} != {articles['total']}"
    ]


def _pending_sentence(pending_fields: int, pending_articles: int) -> str:
    if pending_fields == 0:
        return "No exported fields are currently pending translation."
    field_word = "field" if pending_fields == 1 else "fields"
    article_word = "article" if pending_articles == 1 else "articles"
    verb = "is" if pending_fields == 1 else "are"
    return (
        f"{pending_fields:,} {field_word} across {pending_articles:,} {article_word} "
        f"{verb} pending translation."
    )


def render_blocks(metadata: dict[str, Any]) -> dict[str, str]:
    tag = str(metadata["tag"])
    fetched = str(metadata["source_fetched"])
    articles = metadata["articles"]
    fields = metadata["fields"]
    total = int(articles["total"])
    ordbokene = int(articles["ordbokene"])
    editorial = int(articles["editorial"])
    pending_fields = int(fields["pending"])
    pending_articles = int(articles["pending"])

    summary = (
        f"**{total:,} entries in `{tag}` ({ordbokene:,} Bokmålsordboka + {editorial:,} editorial, "
        f"{fetched} freeze) · English glosses and examples · IPA and pitch accent\n"
        "· frequency ranks · CC BY 4.0 · lemma audio (separate terms)**"
    )
    pending = _pending_sentence(pending_fields, pending_articles)
    snapshot = (
        f"[Article archive](https://ord.uib.no/bm/fil/article.tar.gz) pinned {fetched}. "
        f"{ordbokene:,} Bokmålsordboka articles + {editorial:,} editorial words "
        f"({total:,} total) exported in `{tag}`."
    )
    return {
        "release-summary": summary,
        "release-pending": pending,
        "release-snapshot": snapshot,
    }


def apply_blocks(readme_text: str, blocks: dict[str, str]) -> str:
    updated = readme_text
    for name, body in blocks.items():
        pattern = re.compile(
            rf"(<!-- {re.escape(name)}:start -->)(.*?)(<!-- {re.escape(name)}:end -->)",
            re.DOTALL,
        )
        matches = pattern.findall(updated)
        if len(matches) != 1:
            raise ValueError(f"README must contain exactly one {name} marker pair")

        def _replace(match: re.Match[str], text: str = body) -> str:
            if "\n" in text:
                return f"{match.group(1)}\n{text}\n{match.group(3)}"
            return f"{match.group(1)}{text}{match.group(3)}"

        updated = pattern.sub(_replace, updated, count=1)
    return updated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, default=K_DEFAULT_METADATA)
    parser.add_argument("--readme", type=Path, default=K_DEFAULT_README)
    parser.add_argument("--source-pin", type=Path, default=K_DEFAULT_SOURCE_PIN)
    parser.add_argument("--editorial-dir", type=Path, default=K_DEFAULT_EDITORIAL_DIR)
    parser.add_argument("--from-manifest", type=Path, default=None)
    parser.add_argument("--check", action="store_true", help="Fail if README.md is out of date.")
    parser.add_argument("--write", action="store_true", help="Update README.md in place.")
    args = parser.parse_args()

    if args.from_manifest is not None:
        metadata = metadata_from_manifest(args.from_manifest, args.source_pin, args.editorial_dir)
        args.metadata.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    else:
        metadata = load_metadata(args.metadata)

    consistency_errors = validate_metadata_consistency(metadata)
    if consistency_errors:
        for err in consistency_errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    current = args.readme.read_text(encoding="utf-8")
    rendered = apply_blocks(current, render_blocks(metadata))

    if args.write:
        args.readme.write_text(rendered, encoding="utf-8")
        return 0

    if current != rendered:
        diff = difflib.unified_diff(
            current.splitlines(keepends=True),
            rendered.splitlines(keepends=True),
            fromfile=str(args.readme),
            tofile=f"{args.readme} (expected)",
        )
        sys.stderr.writelines(diff)
        print(
            "ERROR: README.md counts are out of sync with release metadata; "
            "run `uv run python scripts/sync_readme_counts.py --write`",
            file=sys.stderr,
        )
        return 1

    if args.check:
        print("README.md counts match release metadata")
    return 0


if __name__ == "__main__":
    sys.exit(main())
