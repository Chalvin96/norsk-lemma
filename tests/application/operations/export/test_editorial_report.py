import json
from argparse import Namespace

import norsk_lexicon.cli.commands.editorial_report as editorial_report_module
import norsk_lexicon.cli.main as cli
from norsk_lexicon.application.operations.export.editorial_report import build_editorial_report
from tests.source_fixtures import write_published_source

RANKS_HEADER = "rank,entry_id,lemma,pos\n"


def editorial_word(lemma, pos, editorial_id):
    return {
        "editorial_id": editorial_id,
        "lemma": lemma,
        "pos": pos,
        "primary_translation": "China",
        "word_forms": [{"word_form": lemma, "tags_json": ["prop", "Sing"]}],
        "definitions": [
            {"text": "land i Øst-Asia", "translation": "China, a country in East Asia"}
        ],
    }


def export(lemma_dir, article_id, lemma_id, lemma, pos):
    lemma_dir.mkdir(exist_ok=True)
    payload = {
        "schema_version": 7,
        "id": {"source": "ordbokene", "value": article_id},
        "lemmas": [{"lemma": lemma, "pos": pos, "source_lemma_id": lemma_id}],
        "definitions": [],
    }
    (lemma_dir / f"{article_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def editorial_export(editorial_dir, editorial_id, lemma, pos):
    editorial_dir.mkdir(exist_ok=True)
    payload = {
        "schema_version": 7,
        "id": {"source": "editorial", "value": editorial_id},
        "lemmas": [{"lemma": lemma, "pos": pos}],
        "definitions": [],
    }
    (editorial_dir / f"{editorial_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def article(articles_dir, article_id, definition_ids):
    articles_dir.mkdir(exist_ok=True)
    definitions = [
        {
            "type_": "definition",
            "id": source_id,
            "elements": [{"type_": "explanation", "content": f"meaning {source_id}", "items": []}],
        }
        for source_id in definition_ids
    ]
    payload = {
        "article_id": article_id,
        "lemmas": [{"id": 1}],
        "body": {"definitions": definitions},
    }
    write_published_source(
        articles_dir / f"{article_id}.json", json.dumps(payload), encoding="utf-8"
    )


def setup(tmp_path, ranks_rows="", definition_order_rows=""):
    words = tmp_path / "words"
    words.mkdir()
    (words / "kina.json").write_text(json.dumps(editorial_word("Kina", "NOUN", 1)))
    (words / "italia.json").write_text(json.dumps(editorial_word("Italia", "NOUN", 2)))
    lemma_dir = tmp_path / "lemma"
    editorial_export(tmp_path / "editorial", 1, "Kina", "NOUN")
    editorial_export(tmp_path / "editorial", 2, "Italia", "NOUN")
    export(lemma_dir, 41861, 48948, "og", "CONJ")
    ranks = tmp_path / "ranks.csv"
    ranks.write_text(RANKS_HEADER + ranks_rows, encoding="utf-8")
    definition_order = tmp_path / "definition-order.csv"
    definition_order.write_text("article_id,source_ids\n" + definition_order_rows)
    aliases = tmp_path / "aliases.csv"
    aliases.write_text("alias,target,note\n")
    return Namespace(
        aliases_path=aliases,
        lemma_dir=lemma_dir,
        editorial_words_dir=words,
        ranks_csv=ranks,
        definition_order_csv=definition_order,
        articles_dir=tmp_path / "articles",
    )


def report(args):
    return build_editorial_report(
        lemma_dir=args.lemma_dir,
        editorial_export_dir=args.lemma_dir.parent / "editorial",
        editorial_words_dir=args.editorial_words_dir,
        ranks_csv=args.ranks_csv,
        definition_order_path=args.definition_order_csv,
        articles_dir=args.articles_dir,
    )


def snapshot(root):
    return {path: path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def test_report_given_clean_inputs_expect_no_findings(tmp_path):
    args = setup(tmp_path, ranks_rows="2,41861:48948,og,CONJ\n")
    assert report(args) == {
        "missing_alias_targets": [],
        "editorial_words_in_ordbokene": [],
        "missing_entry_ids": [],
        "definition_order_problems": [],
    }


def test_report_given_ordbokene_adds_same_spelling_and_pos_expect_listed(tmp_path):
    args = setup(tmp_path)
    export(args.lemma_dir, 136990, 3095300, "Kina", "NOUN")
    export(args.lemma_dir, 136991, 3095301, "Italia", "ADJ")
    export(args.lemma_dir, 136992, 3095302, "italia", "NOUN")
    assert report(args)["editorial_words_in_ordbokene"] == [
        {
            "editorial_id": 1,
            "lemma": "Kina",
            "pos": "NOUN",
            "ordbokene_entry_ids": ["136990:3095300"],
        }
    ]


def test_report_given_ranked_ids_missing_from_export_expect_listed(tmp_path):
    rows = (
        "2,41861:48948,og,CONJ\n"
        "2,41861:1,og,CONJ\n"
        "1097,editorial:1,Kina,NOUN\n"
        "1444,editorial:3,Italia,NOUN\n"
        "5,9918:11645,det,DET\n"
    )
    args = setup(tmp_path, ranks_rows=rows)
    assert report(args)["missing_entry_ids"] == [
        {"line": 3, "lemma": "og", "pos": "CONJ", "entry_id": "41861:1"},
        {"line": 5, "lemma": "Italia", "pos": "NOUN", "entry_id": "editorial:3"},
        {"line": 6, "lemma": "det", "pos": "DET", "entry_id": "9918:11645"},
    ]


def test_report_given_definition_order_ids_gone_expect_listed(tmp_path):
    args = setup(tmp_path, definition_order_rows="7,4 9\n8,1\n")
    article(args.articles_dir, 7, [2, 4, 5])
    assert report(args)["definition_order_problems"] == [
        {"article_id": 7, "unknown_definition_ids": [9]},
        {"article_id": 8, "missing_article": True},
    ]


def test_editorial_report_command_given_findings_expect_json_and_no_writes(tmp_path, capsys):
    args = setup(tmp_path, ranks_rows="5,9918:11645,det,DET\n")
    export(args.lemma_dir, 136990, 3095300, "Kina", "NOUN")
    before = snapshot(tmp_path)
    editorial_report_module.cmd_editorial_report(args)
    printed = json.loads(capsys.readouterr().out)
    assert len(printed["editorial_words_in_ordbokene"]) == 1
    assert len(printed["missing_entry_ids"]) == 1
    assert snapshot(tmp_path) == before


def test_editorial_report_given_cli_args_expect_dispatch(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(
        editorial_report_module, "cmd_editorial_report", lambda args: seen.update(vars(args))
    )
    monkeypatch.setattr("sys.argv", ["lexicon", "editorial-report", "--lemma-dir", str(tmp_path)])
    cli.main()
    assert seen["lemma_dir"] == tmp_path
