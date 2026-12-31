import json

from norsk_lexicon.application.operations.export.run import run_export
from norsk_lexicon.cli.arguments import build_parser
from norsk_lexicon.domain.source.meanings import explanation_rows
from tests.application.operations.export.fixtures import build_with_english as build_lemma
from tests.schema7.assertions import get_examples, get_explanations, get_meanings
from tests.source_fixtures import write_published_source


def article():
    return {
        "article_id": 1,
        "lemmas": [{"id": 1, "lemma": " x  y ", "primary_translation": "word"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 2,
                    "elements": [
                        {
                            "type_": "explanation",
                            "content": "  main\n text; motsatt $",
                            "items": [
                                {
                                    "type_": "article_ref",
                                    "article_id": 9,
                                    "lemmas": [{"lemma": "a"}, {"lemma": "b"}],
                                }
                            ],
                        },
                        {
                            "type_": "explanation",
                            "content": "Se: $",
                            "items": [
                                {
                                    "type_": "article_ref",
                                    "article_id": 9,
                                    "lemmas": [{"lemma": "a"}, {"lemma": "b"}],
                                }
                            ],
                        },
                        {"type_": "explanation", "content": "motsatt lys"},
                        {"type_": "explanation", "content": "forkorting for cirka"},
                        {
                            "type_": "definition",
                            "id": 3,
                            "sub_definition": True,
                            "elements": [
                                {"type_": "explanation", "content": "brukt som adverb:"},
                                {"type_": "example", "quote": {"content": "  x\n y ", "items": []}},
                            ],
                        },
                    ],
                }
            ]
        },
    }


def test_every_explanation_retains_text_order_parent_and_own_examples():
    raw = article()
    result = build_lemma(raw, 1)
    definitions = list(explanation_rows(result))
    assert [d["text"] for d in definitions] == [
        "  main\n text; motsatt a",
        "Se: a",
        "motsatt lys",
        "forkorting for cirka",
        "brukt som adverb:",
    ]
    assert get_meanings(get_meanings(result)[0])[0]["source_id"] == 3
    assert [{"no": e["text"], "en": e["translation"]} for e in get_examples(definitions[-1])] == [
        {"no": "  x\n y ", "en": None}
    ]
    assert all(not get_examples(d) for d in definitions[:-1])
    assert result["lemmas"][0]["lemma"] == " x  y "
    assert result["lemmas"][0]["paradigms"] == []


def test_definition_order_csv_emits_separate_order(tmp_path, english_store):
    aliases = tmp_path / "aliases.csv"
    aliases.write_text("alias,target,note\n")
    articles = tmp_path / "articles"
    articles.mkdir()
    write_published_source(articles / "1.json", json.dumps(article()))
    order = tmp_path / "order.csv"
    order.write_text('article_id,source_ids\n1,"2"\n')
    output = tmp_path / "export"
    args = build_parser().parse_args(
        [
            "export",
            "--store",
            str(english_store),
            "--articles-dir",
            str(articles),
            "--lemma-dir",
            str(output),
            "--aliases-path",
            str(aliases),
            "--definition-order-csv",
            str(order),
            "--workers",
            "1",
        ]
    )
    run_export(args)
    result = json.loads((output / "1.json").read_text())
    assert result["enrichments"]["curated_sense_order"] == ["0"]
    assert [d["source_id"] for d in get_meanings(result)] == [2]


def test_source_audit_rejects_changed_norwegian():
    import pytest

    from norsk_lexicon.application.operations.export.faithful import verify_norwegian

    raw = article()
    result = build_lemma(raw, 1)
    verify_norwegian(raw, result)
    get_explanations(get_meanings(result)[0])[0]["text"] = "rewritten"
    with pytest.raises(ValueError, match="definition"):
        verify_norwegian(raw, result)


def test_quote_inset_keeps_its_source_content():
    raw = article()
    raw["body"]["definitions"][0]["elements"] = [
        {
            "type_": "explanation",
            "content": "$ ord",
            "items": [{"type_": "quote_inset", "content": "eller", "items": []}],
        }
    ]
    assert get_explanations(get_meanings(build_lemma(raw, 1))[0])[0]["text"] == "eller ord"


def test_example_only_root_keeps_source_node_without_inventing_text():
    from norsk_lexicon.application.operations.export.faithful import verify_norwegian

    raw = article()
    raw["body"]["definitions"] = [
        {
            "type_": "definition",
            "id": 2,
            "elements": [
                {"type_": "example", "quote": {"content": "et halvkvalt akk"}},
            ],
        }
    ]
    result = build_lemma(raw, 1)
    meaning = result["definitions"][0]
    assert meaning["path"] == "0" and meaning["source_id"] == 2
    assert [node["type"] for node in meaning["elements"]] == ["Example"]
    assert meaning["elements"][0]["quote"]["text"] == "et halvkvalt akk"
    verify_norwegian(raw, result)


def test_invalid_definition_order_does_not_write_exports(tmp_path, english_store):
    import pytest

    articles = tmp_path / "articles"
    articles.mkdir()
    write_published_source(articles / "1.json", json.dumps(article()))
    output = tmp_path / "export"
    output.mkdir()
    sentinel = output / "1.json"
    sentinel.write_text("untouched")
    order = tmp_path / "order.csv"
    for row in ["1,2 3", "1,2 3 3", "1,2 9", "9,2 3", "1,2 3\n1,3 2"]:
        order.write_text("article_id,source_ids\n" + row + "\n")
        args = build_parser().parse_args(
            [
                "export",
                "--store",
                str(english_store),
                "--articles-dir",
                str(articles),
                "--lemma-dir",
                str(output),
                "--definition-order-csv",
                str(order),
                "--workers",
                "1",
            ]
        )
        with pytest.raises(ValueError):
            run_export(args)
        assert sentinel.read_text() == "untouched"


def test_english_audit_distinguishes_same_text_at_different_occurrences():
    import copy

    import pytest

    from norsk_lexicon.application.operations.export.verify_faithful_export import (
        verify_english_retention,
    )

    previous = {
        "schema_version": 7,
        "lemmas": [],
        "definitions": [
            {
                "type": "Meaning",
                "path": str(index),
                "elements": [
                    {
                        "type": "Explanation",
                        "path": f"{index}/0",
                        "content": {"text": "det å dissosiere", "translation": english},
                    }
                ],
            }
            for index, (sid, english) in enumerate(
                [(6, "psychological dissociation"), (5, "chemical dissociation")]
            )
        ],
    }
    exported = copy.deepcopy(previous)
    verify_english_retention(previous, exported)
    get_explanations(get_meanings(exported)[1])[0]["translation"] = None
    with pytest.raises(ValueError, match="English lost"):
        verify_english_retention(previous, exported)


def test_faithful_export_accepts_text_of_excluded_reference(tmp_path):
    from types import SimpleNamespace

    from norsk_lexicon.application.operations.export.build import build_lemma as build_schema7
    from norsk_lexicon.application.operations.export.verify_faithful_export import run
    from norsk_lexicon.domain.english.store import EnglishStore
    from tests.source_fixtures import admitting

    raw = article()
    sources = tmp_path / "articles"
    sources.mkdir()
    write_published_source(sources / "1.json", json.dumps(raw))
    output = tmp_path / "lemma"
    output.mkdir()
    payload = build_schema7(raw, EnglishStore({}), 1, lookup=admitting({1: raw}, 1))
    (output / "1.json").write_text(json.dumps(payload))
    previous = tmp_path / "previous"
    previous.mkdir()
    report = tmp_path / "report"
    report.mkdir()
    run(
        SimpleNamespace(
            articles_dir=sources, lemma_dir=output, previous_export=previous, output_dir=report
        )
    )
    assert json.loads((report / "verification.json").read_text())["articles"] == 1
