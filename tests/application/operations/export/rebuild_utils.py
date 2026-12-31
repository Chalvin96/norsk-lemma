"""Shared source-snapshot fixtures for rebuild regression tests."""

import json
from pathlib import Path

from tests.source_fixtures import write_published_source


def build_explanation(content: str, translation: str = "", *items: dict) -> dict:
    element = {"type_": "explanation", "content": content, "items": list(items)}
    if translation:
        element["translation"] = translation
    return element


def build_alias(translation: str = "", **target: int | None) -> dict:
    ref = {"type_": "article_ref", "lemmas": [{"lemma": "mål"}], **target}
    return build_explanation("$", translation, ref)


def build_article(aid: int, *definitions: list[dict], primary: str = "") -> dict:
    lemma = {"id": aid, "lemma": f"ord{aid}", "paradigm_info": [{"tags": ["NOUN"]}]}
    if primary:
        lemma["primary_translation"] = primary
    return {
        "article_id": aid,
        "lemmas": [lemma],
        "body": {
            "definitions": [
                {"type_": "definition", "id": index + 2, "elements": elements}
                for index, elements in enumerate(definitions)
            ]
        },
    }


def write_source_article(directory: Path, raw: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    write_published_source(
        directory / f"{raw['article_id']}.json", json.dumps(raw), encoding="utf-8"
    )


def load_article(directory: Path, aid: int) -> dict:
    return json.loads((directory / f"{aid}.json").read_text(encoding="utf-8"))
