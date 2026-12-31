import json
from argparse import Namespace

import pytest

import norsk_lexicon.application.operations.export.run as export_command_module
from norsk_lexicon.domain.source.definition_order import load_definition_order
from norsk_lexicon.domain.source.meanings import explanation_rows
from tests.source_fixtures import write_published_source

HEADER = "article_id,source_ids\n"


def definition(source_id, text):
    return {
        "type_": "definition",
        "id": source_id,
        "elements": [
            {"type_": "explanation", "content": text, "items": [], "translation": f"{text} EN"}
        ],
    }


def write_article(articles_dir, article_id=7, definitions=None):
    articles_dir.mkdir(exist_ok=True)
    article = {
        "article_id": article_id,
        "lemmas": [{"id": 70, "lemma": "spy", "paradigm_info": [{"tags": ["VERB"]}]}],
        "body": {
            "definitions": definitions
            or [definition(2, "spytte"), definition(4, "kaste opp"), definition(5, "sprute")]
        },
    }
    write_published_source(
        articles_dir / f"{article_id}.json", json.dumps(article), encoding="utf-8"
    )


def export_args(tmp_path, rows=""):
    words = tmp_path / "words"
    words.mkdir(exist_ok=True)
    definition_order = tmp_path / "definition-order.csv"
    definition_order.write_text(HEADER + rows, encoding="utf-8")
    aliases = tmp_path / "aliases.csv"
    aliases.write_text("alias,target,note\n")
    return Namespace(
        aliases_path=aliases,
        audio_dir=tmp_path / "audio",
        articles_dir=tmp_path / "articles",
        lemma_dir=tmp_path / "lemma",
        editorial_words_dir=words,
        definition_order_csv=definition_order,
        dry_run=False,
        force=False,
        limit=None,
        store=tmp_path / "english",
    )


def exported_texts(args, article_id=7):
    payload = json.loads((args.lemma_dir / f"{article_id}.json").read_text())
    return [item["text"] for item in explanation_rows(payload)]


def test_export_given_no_definition_order_row_expect_article_order(tmp_path):
    args = export_args(tmp_path)
    write_article(args.articles_dir)
    export_command_module.run_export(args)
    assert exported_texts(args) == ["spytte", "kaste opp", "sprute"]


def test_export_given_incomplete_definition_order_expect_rejection(tmp_path):
    args = export_args(tmp_path, "7,4\n")
    write_article(args.articles_dir)
    with pytest.raises(ValueError, match="every source ID"):
        export_command_module.run_export(args)
    assert not args.lemma_dir.exists()


def test_export_given_full_definition_order_expect_exact_order(tmp_path):
    args = export_args(tmp_path, "7,5 2 4\n")
    write_article(args.articles_dir)
    export_command_module.run_export(args)
    assert exported_texts(args) == ["spytte", "kaste opp", "sprute"]
    assert json.loads((args.lemma_dir / "7.json").read_text())["enrichments"][
        "curated_sense_order"
    ] == ["2", "0", "1"]


def test_export_given_shared_source_id_expect_source_order_with_display_metadata(tmp_path):
    args = export_args(tmp_path, "7,4 2\n")
    definitions = [definition(2, "a"), definition(4, "b1"), definition(4, "b2")]
    write_article(args.articles_dir, definitions=definitions)
    with pytest.raises(ValueError, match="ambiguous"):
        export_command_module.run_export(args)
    assert not args.lemma_dir.exists()


def test_export_given_unknown_definition_id_expect_error_before_writes(tmp_path):
    args = export_args(tmp_path, "7,4 99\n")
    write_article(args.articles_dir)
    write_article(args.articles_dir, article_id=6)
    with pytest.raises(ValueError, match="every source ID"):
        export_command_module.run_export(args)
    assert not args.lemma_dir.exists()


@pytest.mark.parametrize(
    "rows",
    [
        "7,\n",
        "7,4 x\n",
        "seven,4\n",
        "7,4 4\n",
        "7,4\n7,2\n",
        "7\n",
        "7,4,extra\n",
    ],
)
def test_load_definition_order_given_invalid_row_expect_rejection(tmp_path, rows):
    path = tmp_path / "definition-order.csv"
    path.write_text(HEADER + rows, encoding="utf-8")
    with pytest.raises(ValueError):
        load_definition_order(path)


def test_load_definition_order_given_wrong_header_expect_rejection(tmp_path):
    path = tmp_path / "definition-order.csv"
    path.write_text("article,ids\n", encoding="utf-8")
    with pytest.raises(ValueError, match="columns"):
        load_definition_order(path)
