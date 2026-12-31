"""CI smoke test: extract and execute the README.md Python quickstart against a built archive."""

from __future__ import annotations

import json
from pathlib import Path

from norsk_lexicon.application.operations.quickstart_smoke import (
    K_DEFAULT_README,
    extract_readme_quickstart,
    run_quickstart_on_archive,
)
from norsk_lexicon.domain.english.occurrences import collect_article_occurrences
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.workspace.english_store import merge_store
from tests.application.operations.test_release import build_release_args


def test_readme_quickstart_runs_against_fixture_release_archive(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "subprocess.check_output", lambda command, **kw: "" if "status" in command else "a" * 40
    )
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.release._existing_release_tags", lambda: set()
    )
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.release.validate_completeness", lambda files: {}
    )

    args = build_release_args(tmp_path)
    child = {
        "article_id": 43,
        "lemmas": [{"id": 2, "lemma": "på huset"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 2,
                    "elements": [
                        {"type_": "explanation", "content": "på arbeidsplassen"},
                        {"type_": "example", "quote": {"content": "hun er på huset"}},
                    ],
                }
            ]
        },
    }
    parent = {
        "article_id": 42,
        "lemmas": [{"id": 1, "lemma": "ord", "paradigm_info": [{"tags": ["NOUN"]}]}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 1,
                    "elements": [
                        {"type_": "explanation", "content": "språklig enhet"},
                        {"type_": "example", "quote": {"content": "et godt ord"}},
                        {
                            "type_": "sub_article",
                            "article_id": 43,
                            "lemmas": ["på huset"],
                            "article": child,
                        },
                    ],
                }
            ]
        },
    }
    (args.articles_dir / "42.json").write_text(json.dumps(parent), encoding="utf-8")
    (args.articles_dir / "43.json").write_text(json.dumps(child), encoding="utf-8")

    cells = {}
    for raw, mapping in (
        (
            parent,
            {
                "ord": "word",
                "språklig enhet": "linguistic unit",
                "et godt ord": "a good word",
            },
        ),
        (
            child,
            {
                "på huset": "at work",
                "på arbeidsplassen": "at the workplace",
                "hun er på huset": "she is at work",
            },
        ),
    ):
        for occ in collect_article_occurrences(raw).items:
            if occ.text in mapping:
                cells[occ.key] = English(mapping[occ.text], "editorial")
    merge_store(args.store, cells)

    result = args.func(args)
    tarball = Path(result["tarball"])

    snippet = extract_readme_quickstart(K_DEFAULT_README)
    assert "def show_article(" in snippet

    output = run_quickstart_on_archive(
        tarball, K_DEFAULT_README, sample_member="lemma/42.json", use_subprocess=True
    )
    assert "ord NOUN ['word']" in output
    assert "- språklig enhet = linguistic unit" in output
    assert "- et godt ord = a good word" in output
    assert "på huset EXPR ['at work']" in output
    assert "- på arbeidsplassen = at the workplace" in output
    assert "- hun er på huset = she is at work" in output
