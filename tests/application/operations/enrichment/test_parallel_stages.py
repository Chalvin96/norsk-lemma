import csv
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

import norsk_lexicon.application.operations.enrichment.pronunciation as enrich_pronunciation
import norsk_lexicon.application.operations.export.run as export_command_module
import norsk_lexicon.cli.arguments as arguments_module
from norsk_lexicon.workspace.pronunciation_overlay import overlay_root, read_source_article
from tests.source_fixtures import write_published_source


@pytest.mark.parametrize("stage", ["pronounce", "export", "build"])
def test_cpu_stages_default_to_cpu_count(stage):
    args = arguments_module.build_parser().parse_args([stage])
    assert args.workers == (os.cpu_count() or 1)


@pytest.fixture
def g2p_model(tmp_path, monkeypatch):
    import nb_g2p.utils

    package = tmp_path / "stub" / "nb_g2p"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(
        "def transcribe_words(words):\n"
        "    return [(word, ['T', 'EH1', 'S', 'T']) for word in words]\n"
    )
    model = package / "utils.py"
    model.write_text(
        "from pathlib import Path\ndef download_g2p_model():\n    return Path(__file__)\n"
    )
    monkeypatch.syspath_prepend(str(package.parent))
    monkeypatch.setattr(nb_g2p, "transcribe_words", fake_transcribe_words)
    monkeypatch.setattr(nb_g2p.utils, "download_g2p_model", lambda: model)
    return model


def fake_transcribe_words(words):
    return [(word, ["T", "EH1", "S", "T"]) for word in words]


@pytest.fixture
def pronunciation_lexica(tmp_path, g2p_model):
    leksika = tmp_path / "leksika.csv"
    newwords = tmp_path / "newwords.csv"
    with leksika.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(range(8))
        writer.writerow(["hus", "NN", "", "", "", "H UU1 S", "'hʉːs", "h}:s"])
    with newwords.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(range(3))
        writer.writerow(["nyord", "N YY1 OAH0 RD", "NN"])
    (tmp_path / "nor030224NST_utf8.pron").touch()
    return leksika, newwords


def write_articles(directory: Path):
    directory.mkdir(parents=True)
    for article_id, word in enumerate(["hus", "nyord", "testord", "to ord"], 1):
        raw = {
            "article_id": article_id,
            "lemmas": [
                {
                    "id": article_id,
                    "lemma": word,
                    "primary_translation": "house",
                    "paradigm_info": [
                        {
                            "tags": ["NOUN"],
                            "inflection": [
                                {"word_form": word, "tags": ["Sing", "Ind"]},
                                {"word_form": None, "tags": []},
                            ],
                        }
                    ],
                }
            ],
            "body": {
                "definitions": [
                    {
                        "type_": "definition",
                        "id": 1,
                        "elements": [
                            {"type_": "explanation", "content": "et hus", "translation": "a house"},
                        ],
                    }
                ]
            },
        }
        write_published_source(directory / f"{article_id}.json", json.dumps(raw), encoding="utf-8")


def read_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.json")}


def read_overlay_files(articles_dir):
    return {path.name: path.read_bytes() for path in overlay_root(articles_dir).glob("*.jsonl")}


@pytest.mark.parametrize("force", [False, True])
def test_pronounce_parallel_matches_serial_and_honours_workers(
    tmp_path, pronunciation_lexica, monkeypatch, force
):
    serial = tmp_path / "serial" / "articles"
    parallel = tmp_path / "parallel" / "articles"
    write_articles(serial)
    write_articles(parallel)
    source_files = read_files(parallel)
    pools = []

    class RecordingPool(ProcessPoolExecutor):
        def __init__(self, max_workers, **kwargs):
            pools.append(max_workers)
            super().__init__(max_workers=max_workers, **kwargs)

    monkeypatch.setattr(enrich_pronunciation, "ProcessPoolExecutor", RecordingPool, raising=False)
    enrich_pronunciation.run(serial, *pronunciation_lexica, workers=1, force=force)
    assert pools == []
    enrich_pronunciation.run(parallel, *pronunciation_lexica, workers=2, force=force)
    assert pools == [2]
    assert read_files(serial) == read_files(parallel) == source_files
    assert read_overlay_files(serial) == read_overlay_files(parallel)
    assert read_overlay_files(parallel)
    data = read_source_article(parallel / "1.json")
    assert data["lemmas"][0]["pronunciation"][0]["source"] == "nb_uttale"
    assert data["lemmas"][0]["pronunciation"][0]["ipa"] == "ˈhʉːs"
    assert (
        read_source_article(parallel / "2.json")["lemmas"][0]["pronunciation"][0]["source"]
        == "nb_uttale_newwords"
    )
    assert (
        read_source_article(parallel / "3.json")["lemmas"][0]["pronunciation"][0]["source"]
        == "nb_g2p"
    )
    assert sorted(path.name for path in parallel.iterdir()) == sorted(
        [*read_files(parallel), ".published-list"]
    )
    before = read_files(parallel)
    enrich_pronunciation.run(parallel, *pronunciation_lexica, workers=2)
    assert read_files(parallel) == before


@pytest.mark.parametrize("workers", [1, 2])
def test_pronounce_invalid_lexicon_fails_instead_of_reporting_success(
    tmp_path, pronunciation_lexica, workers
):
    from concurrent.futures.process import BrokenProcessPool

    articles = tmp_path / "articles"
    write_articles(articles)
    leksika, newwords = pronunciation_lexica
    leksika.write_text("")
    before = read_files(articles)
    with pytest.raises((StopIteration, BrokenProcessPool)):
        enrich_pronunciation.run(articles, leksika, newwords, workers=workers)
    assert read_files(articles) == before


@pytest.mark.parametrize("workers", [0, -1])
def test_pronounce_rejects_nonpositive_worker_count(tmp_path, pronunciation_lexica, workers):
    with pytest.raises(ValueError, match="workers must be greater than zero"):
        enrich_pronunciation.run(tmp_path, *pronunciation_lexica, workers=workers)


def test_pronounce_prepares_shared_g2p_model_before_starting_workers(
    tmp_path, pronunciation_lexica, monkeypatch
):
    import nb_g2p.utils

    articles = tmp_path / "articles"
    write_articles(articles)
    prepared = []
    download_model = nb_g2p.utils.download_g2p_model

    def prepare_model(*args, **kwargs):
        prepared.append(os.getpid())
        return download_model(*args, **kwargs)

    class CheckingPool(ProcessPoolExecutor):
        def __init__(self, **kwargs):
            assert prepared == [os.getpid()]
            super().__init__(**kwargs)

    monkeypatch.setattr(nb_g2p.utils, "download_g2p_model", prepare_model)
    monkeypatch.setattr(enrich_pronunciation, "ProcessPoolExecutor", CheckingPool)
    enrich_pronunciation.run(articles, *pronunciation_lexica, workers=2)


def test_pronounce_unavailable_model_fails_before_starting_workers(
    tmp_path, pronunciation_lexica, monkeypatch
):
    import nb_g2p.utils

    articles = tmp_path / "articles"
    write_articles(articles)
    before = read_files(articles)
    monkeypatch.setattr(nb_g2p.utils, "download_g2p_model", lambda: tmp_path / "missing.fst")
    with pytest.raises(RuntimeError, match="G2P model could not be prepared"):
        enrich_pronunciation.run(articles, *pronunciation_lexica, workers=2)
    assert read_files(articles) == before


def test_export_parallel_matches_serial_and_repeated_export_is_identical(tmp_path, english_store):
    aliases = tmp_path / "aliases.csv"
    aliases.write_text("alias,target,note\n")
    for workers in (1, 2):
        root = tmp_path / str(workers)
        root.mkdir()
        articles, lemmas = root / "articles", root / "lemma"
        write_articles(articles)
        args = arguments_module.build_parser().parse_args(
            [
                "export",
                "--store",
                str(english_store),
                "--aliases-path",
                str(aliases),
                "--articles-dir",
                str(articles),
                "--lemma-dir",
                str(lemmas),
                "--workers",
                str(workers),
            ]
        )
        export_command_module.run_export(args)
        before = read_files(lemmas)
        assert len(before) == 4
        export_command_module.run_export(args)
        assert read_files(lemmas) == before
    assert read_files(tmp_path / "1/lemma") == read_files(tmp_path / "2/lemma")
