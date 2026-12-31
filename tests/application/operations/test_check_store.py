import json

import pytest

from norsk_lexicon.cli.arguments import build_parser
from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.workspace.english_store import write_store

K_FINGERPRINT = "0" * 64


def build_store(root):
    cells = {
        Occurrence("ordbokene", 42, "r", "headword", "lemmas", position): English(
            "word", "generated", K_FINGERPRINT
        )
        for position in range(2)
    }
    write_store(root, cells)
    return root / "2a.jsonl"


def run_check(root, *shards):
    args = build_parser().parse_args(["check-store", "--store", str(root), *map(str, shards)])
    return args.func(args)


def test_check_given_valid_store_expect_counts(tmp_path, capsys):
    shard = build_store(tmp_path)
    assert run_check(tmp_path) == 0
    assert json.loads(capsys.readouterr().out) == {"rows": 2, "shards": 128}
    assert run_check(tmp_path, shard) == 0
    assert json.loads(capsys.readouterr().out) == {"rows": 2, "shards": 1}


@pytest.mark.parametrize(
    "column,value,message",
    [
        (1, 43, "wrong shard"),
        (5, 1, "duplicate"),
        (5, 2, "not sorted"),
        (8, None, "without a fingerprint"),
        (8, "abc", "invalid freshness fingerprint"),
        (8, {"fingerprint": K_FINGERPRINT}, "invalid freshness fingerprint"),
        (12, ["broken"], "invalid English segments"),
        (12, ['"broken"'], "invalid English segments"),
        (12, ['{"type":"Text","text":"other"}'], "invalid English segments"),
    ],
)
def test_check_given_invalid_row_expect_error(tmp_path, capsys, column, value, message):
    shard = build_store(tmp_path)
    rows = [json.loads(line) for line in shard.read_text().splitlines()]
    rows[0][column] = value
    shard.write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert run_check(tmp_path) == 1
    assert message in capsys.readouterr().err


def test_check_given_missing_shard_expect_error(tmp_path, capsys):
    build_store(tmp_path).unlink()
    assert run_check(tmp_path) == 1
    assert "2a.jsonl" in capsys.readouterr().err
