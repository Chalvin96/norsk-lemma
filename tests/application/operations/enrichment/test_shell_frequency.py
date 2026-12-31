import json

import pytest

from norsk_lexicon.application.operations.enrichment.frequency import run


@pytest.mark.parametrize("is_dry_run", [False, True])
def test_frequency_given_shell_parents_expect_lowest_rank_handover(
    is_dry_run, shell_frequency_files
):
    directory, csv, names = shell_frequency_files
    before = {path: path.read_bytes() for path in directory.glob("*.json")}
    report = run(directory, csv, dry_run=is_dry_run)
    assert report["lemmas_ranked"] == 5
    if is_dry_run:
        assert {path: path.read_bytes() for path in directory.glob("*.json")} == before
        return
    ranks = {
        aid: json.loads((directory / f"{aid}.json").read_text())["lemmas"][0]["frequency_rank"]
        for aid in names
    }
    assert ranks == {1: 30, 2: 20, 3: 20, 4: 10, 5: None, 6: None, 7: 20}
    contents = {path: path.read_bytes() for path in directory.glob("*.json")}
    run(directory, csv)
    assert {path: path.read_bytes() for path in directory.glob("*.json")} == contents


@pytest.mark.parametrize("reverse", [False, True])
def test_frequency_given_nested_cycle_expect_stable_ranks_and_no_missing_targets(
    shell_frequency_files, reverse
):
    directory, csv, _ = shell_frequency_files
    child = directory / "3.json"
    data = json.loads(child.read_text())
    data["points_to"] = [
        {"article_id": 2, "lemma": "other"},
        {"article_id": 5, "lemma": "normal"},
        {"article_id": 999, "lemma": "missing"},
    ]
    child.write_text(json.dumps(data))
    if reverse:
        for path in list(directory.glob("*.json")):
            path.rename(path.with_name(f"{100 - int(path.stem)}.json"))
    report = run(directory, csv)
    by_id = {
        data["id"]["value"]: data
        for path in directory.glob("*.json")
        if (data := json.loads(path.read_text()))
    }
    assert report["lemmas_ranked"] == 6
    assert by_id[5]["lemmas"][0]["frequency_rank"] == 20
    csv.write_text("rank,entry_id,lemma,pos\n")
    run(directory, csv)
    assert all(
        lemma["frequency_rank"] is None
        for path in directory.glob("*.json")
        for lemma in json.loads(path.read_text())["lemmas"]
    )


def test_frequency_given_child_sibling_and_same_spelling_expect_only_pointed_lemma_ranked(
    shell_frequency_files,
):
    directory, csv, _ = shell_frequency_files
    normal = directory / "5.json"
    data = json.loads(normal.read_text())
    data["lemmas"][0]["lemma"] = "child"
    normal.write_text(json.dumps(data))
    child = directory / "3.json"
    data = json.loads(child.read_text())
    data["lemmas"].append({"lemma": "sibling", "pos": "VERB", "source_lemma_id": 99})
    child.write_text(json.dumps(data))
    run(directory, csv)
    targeted, sibling = json.loads(child.read_text())["lemmas"]
    unrelated = json.loads(normal.read_text())["lemmas"][0]
    assert targeted["frequency_rank"] == 20
    assert sibling["frequency_rank"] is None
    assert unrelated["frequency_rank"] is None


@pytest.fixture
def shell_frequency_files(tmp_path):
    directory = tmp_path / "lemma"
    directory.mkdir()
    names = {
        1: "parent",
        2: "other",
        3: "child",
        4: "better",
        5: "normal",
        6: "unranked",
        7: "new child",
    }
    for aid, name in names.items():
        data = {
            "schema_version": 7,
            "id": {"source": "ordbokene", "value": aid},
            "lemmas": [{"lemma": name, "pos": "VERB", "source_lemma_id": aid}],
            "definitions": [],
        }
        if aid in (1, 2, 6):
            data["points_to"] = [
                {"article_id": target, "lemma": names[target]} for target in (3, 4, 7)
            ]
        (directory / f"{aid}.json").write_text(json.dumps(data))
    csv = tmp_path / "ranks.csv"
    csv.write_text(
        "rank,entry_id,lemma,pos\n"
        "30,1:1,parent,VERB\n20,2:2,other,VERB\n40,3:3,child,VERB\n10,4:4,better,VERB\n"
    )
    return directory, csv, names
