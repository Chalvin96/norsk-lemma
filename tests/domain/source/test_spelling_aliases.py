import json

import pytest

import norsk_lexicon.application.operations.export.run as export_command_module
from norsk_lexicon.application.operations.export.editorial_report import build_editorial_report
from norsk_lexicon.domain.source.meanings import explanation_rows
from norsk_lexicon.domain.source.spelling_aliases import (
    apply_aliases,
    load_aliases,
    validate_aliases,
)
from tests.application.operations.export.test_editorial_report import setup
from tests.application.operations.export.test_editorial_words import export_args, write_source
from tests.source_fixtures import write_published_source


def payloads():
    return [
        {
            "schema_version": 7,
            "id": {"source": "ordbokene", "value": 1},
            "lemmas": [
                {"source_lemma_id": 2, "lemma": "i dag", "word_forms": [{"word_form": "i dag"}]}
            ],
        },
        {
            "schema_version": 7,
            "id": {"source": "editorial", "value": 3},
            "lemmas": [{"lemma": "test", "word_forms": [{"word_form": "tester"}]}],
        },
    ]


def write_aliases(tmp_path, rows):
    path = tmp_path / "aliases.csv"
    path.write_text("alias,target,note\n" + rows)
    return path


def test_aliases_given_both_sources_expect_targeted_export(tmp_path):
    aliases = load_aliases(write_aliases(tmp_path, "idag,1:2,joined\ntestt,editorial:3,typo\n"))
    data = payloads()
    validate_aliases(aliases, data)
    for payload in data:
        apply_aliases(payload, aliases)
    assert data[0]["lemmas"][0]["aliases"] == ["idag"]
    assert data[1]["lemmas"][0]["aliases"] == ["testt"]
    apply_aliases(data[0], [])
    assert "aliases" not in data[0]["lemmas"][0]


@pytest.mark.parametrize(
    "row",
    [
        "idag,9:2,missing\n",
        "I DAG,1:2,canonical\n",
        "TESTER,editorial:3,form\n",
        "idag,1:2,one\nIDAG,1:2,two\n",
        "x,bad,bad\n",
        ",1:2,blank\n",
    ],
)
def test_aliases_given_invalid_rows_expect_rejection(tmp_path, row):
    with pytest.raises(ValueError):
        aliases = load_aliases(write_aliases(tmp_path, row))
        validate_aliases(aliases, payloads())


def test_export_given_editorial_alias_expect_written_and_removed(tmp_path):
    entry = {
        "editorial_id": 3,
        "lemma": "test",
        "pos": "NOUN",
        "primary_translation": "test",
        "word_forms": [{"word_form": "test", "tags_json": []}],
        "definitions": [{"text": "test", "translation": "test"}],
    }
    source = write_source(tmp_path, entry)
    path = write_aliases(tmp_path, "testt,editorial:3,typo\n")
    args = export_args(tmp_path, source, aliases_path=path)
    export_command_module.run_export(args)
    output = tmp_path / "editorial/3.json"
    assert json.loads(output.read_text())["lemmas"][0]["aliases"] == ["testt"]
    path.write_text("alias,target,note\n")
    export_command_module.run_export(args)
    assert "aliases" not in json.loads(output.read_text())["lemmas"][0]


def test_report_given_vanished_alias_targets_expect_listed_without_writes(tmp_path):
    args = setup(tmp_path)
    path = write_aliases(tmp_path, "idag,99:2,gone\nx,editorial:99,gone\nogg,41861:48948,exists\n")
    result = build_editorial_report(
        lemma_dir=args.lemma_dir,
        editorial_export_dir=tmp_path / "editorial",
        editorial_words_dir=args.editorial_words_dir,
        ranks_csv=args.ranks_csv,
        definition_order_path=args.definition_order_csv,
        articles_dir=args.articles_dir,
        aliases_path=path,
    )
    assert [(row["alias"], row["target"]) for row in result["missing_alias_targets"]] == [
        ("idag", "99:2"),
        ("x", "editorial:99"),
    ]


def test_export_given_ordbokene_alias_expect_written_and_validated_before_writes(tmp_path):
    from tests.domain.source.test_definition_order import export_args, write_article

    args = export_args(tmp_path)
    write_article(args.articles_dir)
    args.aliases_path.write_text("alias,target,note\nspyy,7:70,typo\n")
    export_command_module.run_export(args)
    output = args.lemma_dir / "7.json"
    before = output.read_bytes()
    assert json.loads(before)["lemmas"][0]["aliases"] == ["spyy"]
    args.aliases_path.write_text("alias,target,note\nspyy,7:999,gone\n")
    for dry_run in (True, False):
        args.dry_run = dry_run
        with pytest.raises(ValueError, match="does not exist"):
            export_command_module.run_export(args)
        assert output.read_bytes() == before


def test_export_given_untranslated_ordbokene_alias_target_expect_parallel_export(tmp_path):
    words = tmp_path / "words"
    words.mkdir()
    args = export_args(tmp_path, words)
    args.workers = 2
    args.aliases_path = write_aliases(tmp_path, "idag,1:2,joined spelling\n")
    raw = {
        "article_id": 1,
        "lemmas": [{"id": 2, "lemma": "i dag"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 3,
                    "elements": [{"type_": "explanation", "content": "denne dagen"}],
                }
            ]
        },
    }
    write_published_source(args.articles_dir / "1.json", json.dumps(raw))
    export_command_module.run_export(args)
    exported = json.loads((args.lemma_dir / "1.json").read_text())
    assert exported["lemmas"][0]["aliases"] == ["idag"]
    assert ((exported["lemmas"][0].get("headword") or {}).get("gloss") or [None])[0] is None
    assert [definition["text"] for definition in explanation_rows(exported)] == ["denne dagen"]
