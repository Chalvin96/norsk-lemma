"""The frequency stage: validated ranks.csv rows land on the exact exported entries."""

import json
from argparse import Namespace

import pytest

import norsk_lexicon.application.operations.enrichment.frequency as frequency
import norsk_lexicon.cli.commands.frequency as frequency_command
import norsk_lexicon.cli.main as cli
from norsk_lexicon.workspace.settings import K_DEFAULT_RANKS_CSV

HEADER = "rank,entry_id,lemma,pos\n"


@pytest.fixture
def export_dir(tmp_path):
    directory = tmp_path / "lemma"
    directory.mkdir()
    write_article(directory, 1, [(10, "vær", "NOUN"), (11, "vær", "INTERJ")])
    write_article(directory, 2, [(20, "vær", "NOUN")])
    return directory


def test_run_given_homographs_expect_only_listed_entry_ranked(tmp_path, export_dir):
    report = frequency.run(export_dir, write_ranks(tmp_path, "713,2:20,vær,NOUN\n"))
    assert read_ranks(export_dir) == {"1:10": None, "1:11": None, "2:20": 713}
    assert (report["ranked_entries"], report["lemmas_ranked"]) == (1, 1)


def test_run_given_same_rank_for_two_entries_expect_both_ranked(tmp_path, export_dir):
    frequency.run(export_dir, write_ranks(tmp_path, "713,1:10,vær,NOUN\n713,2:20,vær,NOUN\n"))
    assert read_ranks(export_dir) == {"1:10": 713, "1:11": None, "2:20": 713}


def test_run_given_removed_row_expect_stale_rank_cleared(tmp_path, export_dir):
    frequency.run(export_dir, write_ranks(tmp_path, "713,1:10,vær,NOUN\n"))
    frequency.run(export_dir, write_ranks(tmp_path, ""))
    assert set(read_ranks(export_dir).values()) == {None}


def test_run_given_second_run_expect_no_rewrite(tmp_path, export_dir):
    ranks = write_ranks(tmp_path, "713,1:10,vær,NOUN\n")
    frequency.run(export_dir, ranks)
    before = {path: path.stat().st_mtime_ns for path in export_dir.iterdir()}
    frequency.run(export_dir, ranks)
    assert {path: path.stat().st_mtime_ns for path in export_dir.iterdir()} == before


def test_run_given_dry_run_expect_report_without_writes(tmp_path, export_dir):
    before = {path: path.read_bytes() for path in export_dir.iterdir()}
    report_path = tmp_path / "report.json"
    report = frequency.run(
        export_dir, write_ranks(tmp_path, "713,1:10,vær,NOUN\n"), report_path, dry_run=True
    )
    assert (report["mode"], report["lemmas_ranked"]) == ("dry_run", 1)
    assert not report_path.exists()
    assert {path: path.read_bytes() for path in export_dir.iterdir()} == before


def test_run_given_parallel_workers_expect_same_ranks_as_serial(tmp_path, export_dir, monkeypatch):
    monkeypatch.setattr(frequency, "K_MIN_PARALLEL_FILES", 1)
    frequency.run(export_dir, write_ranks(tmp_path, "713,2:20,vær,NOUN\n"), workers=2)
    assert read_ranks(export_dir) == {"1:10": None, "1:11": None, "2:20": 713}


@pytest.mark.parametrize(
    "rows,error",
    [
        ("1,9:90,vær,NOUN\n", r"9:90 \(vær/NOUN\) is not exported"),
        ("1,1:11,vær,NOUN\n", "1:11 is vær/INTERJ, listed as vær/NOUN"),
        ("1,1:10,være,NOUN\n", "1:10 is vær/NOUN, listed as være/NOUN"),
        ("1,1:10,vær,NOUN\n2,1:10,vær,NOUN\n", "duplicate entry '1:10'"),
        ("0,1:10,vær,NOUN\n", "rank must be a positive integer"),
        ("x,1:10,vær,NOUN\n", "rank must be a positive integer"),
        ("1,ours:1,vær,NOUN\n", "expected article_id:lemma_id"),
        ("1,1:10,vær\n", "missing or extra columns"),
        ("1,1:10,vær,NOUN,extra\n", "missing or extra columns"),
    ],
)
def test_run_given_invalid_row_expect_rejection_before_any_write(tmp_path, export_dir, rows, error):
    before = {path: path.read_bytes() for path in export_dir.iterdir()}
    with pytest.raises(ValueError, match=error):
        frequency.run(export_dir, write_ranks(tmp_path, rows))
    assert {path: path.read_bytes() for path in export_dir.iterdir()} == before


def test_run_given_wrong_header_expect_rejection(tmp_path, export_dir):
    ranks = tmp_path / "ranks.csv"
    ranks.write_text("rank,lemma,pos\n1,vær,NOUN\n")
    with pytest.raises(ValueError, match="expected columns rank,entry_id,lemma,pos"):
        frequency.run(export_dir, ranks)


@pytest.mark.parametrize("target", ["ranks.csv", "lemma/report.json"])
def test_run_given_report_over_input_or_export_expect_rejection(tmp_path, export_dir, target):
    ranks = write_ranks(tmp_path, "")
    with pytest.raises(ValueError, match="would overwrite"):
        frequency.run(export_dir, ranks, tmp_path / target)


def test_frequency_command_given_report_expect_ranks_and_report(tmp_path, export_dir, capsys):
    report_path = tmp_path / "report.json"
    frequency_command.cmd_frequency(
        Namespace(
            lemma_dir=export_dir,
            ranks_csv=write_ranks(tmp_path, "713,1:10,vær,NOUN\n"),
            report=report_path,
            dry_run=False,
        )
    )
    assert "1 lemmas ranked" in capsys.readouterr().out
    assert json.loads(report_path.read_text())["lemmas_ranked"] == 1
    assert read_ranks(export_dir)["1:10"] == 713


def test_frequency_given_cli_args_expect_dispatch(monkeypatch):
    seen = {}
    monkeypatch.setattr(frequency_command, "cmd_frequency", lambda args: seen.update(vars(args)))
    monkeypatch.setattr("sys.argv", ["lexicon", "frequency", "--dry-run"])
    cli.main()
    assert (seen["ranks_csv"], seen["dry_run"]) == (K_DEFAULT_RANKS_CSV, True)


def test_tracked_ranks_expect_contiguous_ranks_and_one_word_per_rank():
    rows = frequency.load_ranks(K_DEFAULT_RANKS_CSV).values()
    words = {}
    for row in rows:
        words.setdefault(row.rank, set()).add((row.lemma.casefold(), row.pos))
    assert list(words) == list(range(1, 6001))
    assert all(len(word) == 1 for word in words.values())


def write_article(directory, article_id, lemmas):
    payload = {
        "schema_version": 7,
        "id": {"source": "ordbokene", "value": article_id},
        "lemmas": [
            {"lemma": lemma, "pos": pos, "source_lemma_id": lemma_id}
            for lemma_id, lemma, pos in lemmas
        ],
        "definitions": [],
    }
    (directory / f"{article_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def write_ranks(tmp_path, rows):
    path = tmp_path / "ranks.csv"
    path.write_text(HEADER + rows, encoding="utf-8")
    return path


def read_ranks(directory):
    return {
        f"{payload['id']['value']}:{lemma['source_lemma_id']}": lemma["frequency_rank"]
        for path in sorted(directory.glob("*.json"))
        for payload in [json.loads(path.read_text(encoding="utf-8"))]
        for lemma in payload["lemmas"]
    }
