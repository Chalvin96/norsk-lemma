"""Tests for `lexicon check-data` dataset integrity checks."""

from __future__ import annotations

import json
from pathlib import Path

from norsk_lexicon.application.operations.check_data import check_data
from norsk_lexicon.cli.arguments import build_parser
from norsk_lexicon.clients.ordbokene.pin import SourcePin, write_source_pin
from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.workspace.english_store import write_store


def _valid_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    store = tmp_path / "english"
    store.mkdir()
    write_store(
        store,
        {Occurrence("ordbokene", 42, "rev1", "definition", "0", 0): English("word", "editorial")},
    )
    (store / "README.md").write_text("# store\n", encoding="utf-8")

    words = tmp_path / "words"
    words.mkdir()
    (words / "test.json").write_text(
        json.dumps(
            {
                "editorial_id": 1,
                "lemma": "test",
                "pos": "NOUN",
                "primary_translation": "test",
                "word_forms": [{"word_form": "test", "tags_json": ["Sing"]}],
                "definitions": [{"text": "prøve", "translation": "trial"}],
            }
        ),
        encoding="utf-8",
    )

    pin = tmp_path / "source.json"
    write_source_pin(
        pin,
        SourcePin("a" * 64, 100, "b" * 64, 50, "lexicon-2026.12.03", fetched="2026-12-03"),
    )

    overrides = tmp_path / "reference-overrides.json"
    overrides.write_text("[]\n", encoding="utf-8")
    return store, words, pin, overrides


def test_check_data_given_valid_fixture_expect_ok(tmp_path: Path) -> None:
    store, words, pin, overrides = _valid_fixture(tmp_path)
    summary, errors = check_data(
        store_dir=store,
        editorial_words_dir=words,
        source_pin_path=pin,
        reference_overrides_path=overrides,
    )
    assert errors == []
    assert summary["ok"] is True
    assert summary["english_store"] == {"shards": 128, "rows": 1}
    assert summary["editorial_words"] == 1
    assert summary["source_pin"]["release_tag"] == "lexicon-2026.12.03"


def test_check_data_given_unexpected_file_in_english_dir_expect_error(tmp_path: Path) -> None:
    store, words, pin, overrides = _valid_fixture(tmp_path)
    (store / ".7f.json.gz.r4elfwcf").write_text("stray\n", encoding="utf-8")
    summary, errors = check_data(
        store_dir=store,
        editorial_words_dir=words,
        source_pin_path=pin,
        reference_overrides_path=overrides,
    )
    assert summary["ok"] is False
    assert any("unexpected entry" in err and ".7f.json.gz.r4elfwcf" in err for err in errors)


def test_check_data_given_missing_shard_expect_error(tmp_path: Path) -> None:
    store, words, pin, overrides = _valid_fixture(tmp_path)
    (store / "00.jsonl").unlink()
    summary, errors = check_data(
        store_dir=store,
        editorial_words_dir=words,
        source_pin_path=pin,
        reference_overrides_path=overrides,
    )
    assert summary["ok"] is False
    assert any("missing English store shard: 00.jsonl" in err for err in errors)


def test_check_data_given_misrouted_row_expect_error(tmp_path: Path) -> None:
    store, words, pin, overrides = _valid_fixture(tmp_path)
    # Article 42 belongs in 2a.jsonl; put a copy in 00.jsonl.
    row_line = (store / "2a.jsonl").read_text(encoding="utf-8")
    (store / "00.jsonl").write_text(row_line, encoding="utf-8")
    summary, errors = check_data(
        store_dir=store,
        editorial_words_dir=words,
        source_pin_path=pin,
        reference_overrides_path=overrides,
    )
    assert summary["ok"] is False
    assert any("belongs in shard 2a.jsonl" in err for err in errors)


def test_check_data_given_invalid_editorial_word_expect_error(tmp_path: Path) -> None:
    store, words, pin, overrides = _valid_fixture(tmp_path)
    (words / "bad.json").write_text(json.dumps({"editorial_id": 2}), encoding="utf-8")
    summary, errors = check_data(
        store_dir=store,
        editorial_words_dir=words,
        source_pin_path=pin,
        reference_overrides_path=overrides,
    )
    assert summary["ok"] is False
    assert any("editorial words validation failed" in err for err in errors)


def test_check_data_given_missing_source_pin_expect_error(tmp_path: Path) -> None:
    store, words, pin, overrides = _valid_fixture(tmp_path)
    pin.unlink()
    summary, errors = check_data(
        store_dir=store,
        editorial_words_dir=words,
        source_pin_path=pin,
        reference_overrides_path=overrides,
    )
    assert summary["ok"] is False
    assert any("source pin missing" in err for err in errors)


def test_check_data_cli_returns_zero_on_valid_fixture(tmp_path: Path, capsys) -> None:
    store, words, pin, overrides = _valid_fixture(tmp_path)
    args = build_parser().parse_args(
        [
            "check-data",
            "--store",
            str(store),
            "--editorial-words-dir",
            str(words),
            "--source-pin",
            str(pin),
            "--reference-overrides",
            str(overrides),
        ]
    )
    assert args.func(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
