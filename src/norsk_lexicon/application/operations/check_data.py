"""Validate tracked dataset integrity: English shards, editorial schemas, and source pin."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import ValidationError

from norsk_lexicon.application.operations.export.editorial import load_editorial_words
from norsk_lexicon.application.operations.export.schema7_policy import load_policy
from norsk_lexicon.application.operations.export.schema7_verification import (
    load_verification_inputs,
)
from norsk_lexicon.clients.ordbokene.pin import K_DEFAULT_SOURCE_PIN, load_source_pin
from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import English, EnglishStore
from norsk_lexicon.domain.panel.reference_overrides import (
    K_REFERENCE_OVERRIDES,
    validate_reference_overrides,
)
from norsk_lexicon.domain.panel.roles import load_roles
from norsk_lexicon.domain.source.concepts import load_concept_catalog
from norsk_lexicon.domain.source.errors import SourceMarkupError
from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE, parse_store_row
from norsk_lexicon.workspace.settings import K_DEFAULT_EDITORIAL_WORDS_DIR

K_SHARD_COUNT = 128
K_EXPECTED_SHARDS: frozenset[str] = frozenset(
    f"{index:02x}.jsonl" for index in range(K_SHARD_COUNT)
)
K_ALLOWED_STORE_ENTRIES: frozenset[str] = K_EXPECTED_SHARDS | frozenset(
    {"README.md", ".store.lock", "generated"}
)


def check_english_store(store_dir: Path) -> tuple[EnglishStore, dict[str, int], list[str]]:
    """Validate all 128 English shards, row invariants, shard routing, and stray files."""
    errors: list[str] = []
    cells: dict[Occurrence, English] = {}
    if not store_dir.is_dir():
        return EnglishStore({}), {"shards": 0, "rows": 0}, [f"English store missing: {store_dir}"]

    entries = sorted(store_dir.iterdir(), key=lambda p: p.name)
    for entry in entries:
        if entry.name not in K_ALLOWED_STORE_ENTRIES:
            errors.append(f"unexpected entry in {store_dir}: {entry.name}")

    present_shards = 0
    for index in range(K_SHARD_COUNT):
        shard_path = store_dir / f"{index:02x}.jsonl"
        if not shard_path.is_file():
            errors.append(f"missing English store shard: {shard_path.name}")
            continue
        present_shards += 1
        shard_errors = _validate_shard_file(shard_path, index, cells)
        errors.extend(shard_errors)

    return EnglishStore(cells), {"shards": present_shards, "rows": len(cells)}, errors


def _validate_shard_file(
    shard_path: Path, shard_index: int, cells: dict[Occurrence, English]
) -> list[str]:
    errors: list[str] = []
    seen_in_shard: set[Occurrence] = set()
    try:
        with shard_path.open("r", encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    key, value = parse_store_row(row)
                except (ValueError, TypeError, KeyError, IndexError, SourceMarkupError) as exc:
                    errors.append(f"{shard_path.name}:{line_no}: {exc}")
                    continue
                expected_shard = key.article_id % K_SHARD_COUNT
                if expected_shard != shard_index:
                    errors.append(
                        f"{shard_path.name}:{line_no}: article {key.article_id} belongs in "
                        f"shard {expected_shard:02x}.jsonl"
                    )
                if key in seen_in_shard:
                    errors.append(
                        f"{shard_path.name}:{line_no}: duplicate store cell for article "
                        f"{key.article_id} path {key.path}"
                    )
                    continue
                seen_in_shard.add(key)
                cells[key] = value
    except OSError as exc:
        errors.append(f"{shard_path.name}: {exc}")
    return errors


def check_editorial(
    editorial_words_dir: Path,
    store: EnglishStore,
    reference_overrides_path: Path | None = None,
) -> tuple[int, list[str]]:
    """Validate all editorial words against editorial and export schemas."""
    errors: list[str] = []
    try:
        payloads = load_editorial_words(editorial_words_dir, store=store)
    except (OSError, ValueError, SourceMarkupError) as exc:
        return 0, [f"editorial words validation failed: {exc}"]

    validator, _ = load_verification_inputs()
    for payload in payloads:
        try:
            validator.validate(payload)
        except ValidationError as exc:
            editorial_id = payload.get("id", {}).get("value")
            errors.append(f"editorial/{editorial_id}.json failed export schema: {exc.message}")

    if reference_overrides_path is not None:
        if not reference_overrides_path.is_file():
            errors.append(f"reference overrides missing: {reference_overrides_path}")
        else:
            try:
                validate_reference_overrides(
                    json.loads(reference_overrides_path.read_text(encoding="utf-8"))
                )
            except (OSError, ValueError) as exc:
                errors.append(f"reference overrides invalid: {exc}")

    return len(payloads), errors


def check_source_pin(source_pin_path: Path) -> tuple[dict[str, Any] | None, list[str]]:
    """Validate data/source.json pin presence and structure."""
    try:
        pin = load_source_pin(source_pin_path)
    except (OSError, ValueError) as exc:
        return None, [str(exc)]
    if pin is None:
        return None, [f"source pin missing: {source_pin_path}"]
    return {
        "release_tag": pin.release_tag,
        "release_download": pin.release_download,
        "fetched": pin.fetched,
        "archive_sha256": pin.archive_sha256,
        "list_sha256": pin.list_sha256,
    }, []


def check_packaged_resources() -> list[str]:
    """Ensure packaged schemas, policy tables, and roles load cleanly."""
    errors: list[str] = []
    for label, loader in (
        ("roles", load_roles),
        ("concepts", load_concept_catalog),
        ("schema7_presentation", load_policy),
        ("verification_inputs", load_verification_inputs),
    ):
        try:
            loader()
        except Exception as exc:
            errors.append(f"packaged resource {label} failed to load: {exc}")
    return errors


def check_data(
    *,
    store_dir: Path = K_DEFAULT_STORE,
    editorial_words_dir: Path = K_DEFAULT_EDITORIAL_WORDS_DIR,
    source_pin_path: Path = K_DEFAULT_SOURCE_PIN,
    reference_overrides_path: Path | None = K_REFERENCE_OVERRIDES,
) -> tuple[dict[str, Any], list[str]]:
    """Run all tracked-data integrity checks and return (summary, errors)."""
    errors: list[str] = []
    errors.extend(check_packaged_resources())

    store, store_summary, store_errors = check_english_store(store_dir)
    errors.extend(store_errors)

    editorial_count, editorial_errors = check_editorial(
        editorial_words_dir, store, reference_overrides_path
    )
    errors.extend(editorial_errors)

    pin_summary, pin_errors = check_source_pin(source_pin_path)
    errors.extend(pin_errors)

    summary = {
        "ok": not errors,
        "english_store": store_summary,
        "editorial_words": editorial_count,
        "source_pin": pin_summary,
        "errors": len(errors),
    }
    return summary, errors


def run_check_data(args: Any) -> int:
    """CLI handler for `lexicon check-data`."""
    summary, errors = check_data(
        store_dir=args.store,
        editorial_words_dir=args.editorial_words_dir,
        source_pin_path=args.source_pin,
        reference_overrides_path=args.reference_overrides,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0
