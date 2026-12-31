import csv
import json
from argparse import Namespace
from pathlib import Path

import norsk_lexicon.application.operations.enrichment.frequency as frequency
import norsk_lexicon.application.operations.export.run as export_command_module
from norsk_lexicon.workspace.settings import K_DEFAULT_RANKS_CSV, K_REPO_ROOT


def test_export_given_ranked_editorial_words_expect_ranked_entries_and_stable_rebuild(
    tmp_path: Path,
) -> None:
    args, editorial_dir, expected, ranks = (
        prepare_export_given_ranked_editorial_words_expect_ranked_entries_and_stable_rebuild(
            tmp_path
        )
    )
    frequency.run(args.lemma_dir, ranks, editorial_dir=editorial_dir)
    assert not args.lemma_dir.exists()
    payloads = [json.loads(path.read_text()) for path in editorial_dir.glob("*.json")]
    assert all("source_article_id" not in payload for payload in payloads)
    ranked = {
        lemma["lemma"]: lemma["frequency_rank"]
        for payload in payloads
        for lemma in payload["lemmas"]
        if lemma.get("frequency_rank") is not None
    }
    assert ranked == expected
    by_lemma = {payload["lemmas"][0]["lemma"]: payload for payload in payloads}
    assert by_lemma["svineinfluensa"]["lemmas"][0]["pos"] == "NOUN"
    assert by_lemma["sentralbyrå"]["lemmas"][0]["pos"] == "NOUN"
    assert by_lemma["Sverige"]["lemmas"][0]["paradigms"][0]["rows"][0]["tags"] == ["prop", "Sing"]
    assert by_lemma["Kristelig Folkeparti"]["lemmas"][0].get("frequency_rank") is None
    abbreviations = [
        payload
        for payload in payloads
        if payload["id"]["value"] <= 86 and payload["lemmas"][0]["pos"] == "UNKNOWN"
    ]
    assert len(abbreviations) == 9
    for payload in abbreviations:
        assert payload["lemmas"][0]["paradigms"][0]["rows"][0]["tags"] == ["ABBR"]
        reference = payload["cross_reference"]
        _assert_reference_source(reference, payload, args, editorial_dir)
    assert by_lemma["KrF"]["cross_reference"] == {
        "editorial_id": 31,
        "lemma": "Kristelig Folkeparti",
    }
    before = {path.name: path.read_bytes() for path in editorial_dir.glob("*.json")}
    args.force = True
    export_command_module.run_export(args)
    frequency.run(args.lemma_dir, ranks, editorial_dir=editorial_dir)
    assert {path.name: path.read_bytes() for path in editorial_dir.glob("*.json")} == before


def test_tracked_editorial_words_given_former_reserved_ids_expect_editorial_ids_in_same_order() -> (
    None
):
    by_id = {
        entry["editorial_id"]: entry["lemma"]
        for entry in (
            json.loads(path.read_text())
            for path in (K_REPO_ROOT / "data/editorial/words").glob("*.json")
        )
    }
    assert sorted(by_id) == list(range(1, 172))
    assert [by_id[1], by_id[2], by_id[4], by_id[11], by_id[31], by_id[86]] == [
        "Kina",
        "tlf.",
        "KrF",
        "Italia",
        "Kristelig Folkeparti",
        "arbeidssak",
    ]


def test_export_given_editorial_words_expect_editorial_dir(tmp_path):
    args, _, _, _ = (
        prepare_export_given_ranked_editorial_words_expect_ranked_entries_and_stable_rebuild(
            tmp_path
        )
    )
    export = args.lemma_dir.parent
    assert sorted(path.name for path in (export / "lemma").glob("20000000*.json")) == []
    assert len(list((export / "editorial").glob("*.json"))) == 171


def test_tracked_place_names_given_source_expect_english_name_then_description() -> None:
    entries = {
        entry["lemma"]: entry
        for entry in (
            json.loads(path.read_text())
            for path in (K_REPO_ROOT / "data/editorial/words").glob("*.json")
        )
    }
    assert entries["Italia"]["primary_translation"] == "Italy"
    assert [item["translation"] for item in entries["Italia"]["definitions"]] == [
        "Italy, a country in southern Europe"
    ]
    assert entries["Amerika"]["primary_translation"] == "America"
    assert [item["translation"] for item in entries["Amerika"]["definitions"]] == [
        "America, North and South America together",
        "America, in everyday speech the USA",
    ]


def prepare_export_given_ranked_editorial_words_expect_ranked_entries_and_stable_rebuild(tmp_path):
    aliases = tmp_path / "aliases.csv"
    aliases.write_text("alias,target,note\n")
    args = Namespace(
        aliases_path=aliases,
        audio_dir=tmp_path / "audio",
        articles_dir=tmp_path / "articles",
        lemma_dir=tmp_path / "lemma",
        editorial_words_dir=K_REPO_ROOT / "data/editorial/words",
        definition_order_csv=K_REPO_ROOT / "data/editorial/definition-order.csv",
        dry_run=False,
        force=False,
        limit=None,
        store=tmp_path / "english",
    )
    args.articles_dir.mkdir()
    from tests.source_fixtures import declare_publication

    declare_publication(args.articles_dir)
    export_command_module.run_export(args)
    editorial_dir = tmp_path / "editorial"
    with K_DEFAULT_RANKS_CSV.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        selections = [row for row in reader if row["entry_id"].startswith("editorial:")]
        fields = reader.fieldnames
    expected = {row["lemma"]: int(row["rank"]) for row in selections}
    assert expected
    ranks = tmp_path / "ranks.csv"
    with ranks.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(selections)
    return args, editorial_dir, expected, ranks


def _assert_reference_source(reference, payload, args, editorial_dir):
    if "editorial_id" in reference:
        target = editorial_dir / f"{reference['editorial_id']}.json"
        assert reference["lemma"] in {
            lemma["lemma"] for lemma in json.loads(target.read_text())["lemmas"]
        }
        return
    sources = [json.loads(path.read_text()) for path in args.editorial_words_dir.glob("*.json")]
    source = next(row for row in sources if row["editorial_id"] == payload["id"]["value"])
    assert reference == source["cross_reference"]
