"""Search spellings owned by Editorial and attached to stable producer identities."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any


def load_aliases(path: Path) -> list[dict[str, str]]:
    aliases = []
    seen: set[tuple[str, str]] = set()
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["alias", "target", "note"]:
            raise ValueError(f"{path}: expected columns alias, target, note")
        for line, row in enumerate(reader, start=2):
            prefix = f"{path}:{line}"
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{prefix}: missing or extra columns")
            row = {key: value.strip() for key, value in row.items()}
            if not row["alias"] or not re.fullmatch(
                r"(?:editorial|[1-9][0-9]*):[1-9][0-9]*", row["target"]
            ):
                raise ValueError(f"{prefix}: expected an alias and a producer target id")
            key = (row["alias"].casefold(), row["target"])
            if key in seen:
                raise ValueError(f"{prefix}: duplicate alias to target")
            seen.add(key)
            aliases.append(row)
    return aliases


def get_entry_id(payload: dict[str, Any], lemma: dict[str, Any]) -> str:
    identity = payload["id"]
    if identity["source"] == "editorial":
        return f"editorial:{identity['value']}"
    return f"{identity['value']}:{lemma['source_lemma_id']}"


def validate_aliases(aliases: list[dict[str, str]], payloads: list[dict[str, Any]]) -> None:
    targets = {
        get_entry_id(payload, lemma): lemma
        for payload in payloads
        for lemma in payload.get("lemmas", [])
    }
    for row in aliases:
        target = targets.get(row["target"])
        if target is None:
            raise ValueError(f"alias {row['alias']!r}: target {row['target']} does not exist")
        forms = [
            target["lemma"],
            *(form.get("word_form") for form in target.get("word_forms", [])),
            *(
                row.get("word_form")
                for paradigm in target.get("paradigms", [])
                for row in paradigm["rows"]
            ),
        ]
        if row["alias"].casefold() in {form.casefold() for form in forms if form}:
            raise ValueError(
                f"alias {row['alias']!r}: matches target lemma or word form {row['target']}"
            )


def apply_aliases(payload: dict[str, Any], aliases: list[dict[str, str]]) -> None:
    for lemma in payload.get("lemmas", []):
        entry_id = get_entry_id(payload, lemma)
        forms = [row["alias"] for row in aliases if row["target"] == entry_id]
        lemma.pop("aliases", None)
        if forms:
            lemma["aliases"] = forms
