import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.source.source import SourceLookup


@pytest.mark.parametrize(
    ("spelling", "tags", "inflection_class", "expected"),
    [
        ("bl.a.", ["ABBR"], None, "ABBR"),
        ("$", ["SYM"], None, "SYM"),
        ("u-", ["PFX"], None, "PREFIX"),
        ("arbeids-", ["COMPPFX"], None, "PREFIX"),
        ("piggene [ut|ute]", ["false"], None, "EXPR"),
        ("[ut|ute]", ["false"], None, "EXPR"),
        ("ha harehjerte", [], None, "EXPR"),
        ("jern- og metallindustri", ["Masc"], "m1", "NOUN"),
        ("ord", [], "f1", "NOUN"),
        ("ord", [], "n1", "NOUN"),
        ("ord", [], "a1", "ADJ"),
        ("ord", [], "v1", "VERB"),
        ("ord", [], None, "UNKNOWN"),
    ],
)
def test_export_pos_from_source_evidence(tmp_path, spelling, tags, inflection_class, expected):
    raw = {
        "article_id": 1,
        "lemmas": [
            {
                "id": 1,
                "lemma": spelling,
                "inflection_class": inflection_class,
                "paradigm_info": [{"tags": tags, "inflection": []}],
            }
        ],
        "body": {"definitions": []},
    }
    result = build_lemma(
        raw, EnglishStore({}), 1, lookup=SourceLookup(tmp_path, {}, admitted_ids=frozenset({1}))
    )
    assert result["lemmas"][0]["pos"] == expected


@pytest.mark.parametrize(
    ("spelling", "group", "expected"),
    [("pine", "ADV", "ADV"), ("poff", "INTJ", "INTERJ"), ("my", "SYM", "SYM")],
)
def test_export_pos_from_paradigm_group(tmp_path, spelling, group, expected):
    raw = {
        "article_id": 1,
        "lemmas": [{"id": 1, "lemma": spelling, "paradigm_info": [{"inflection_group": group}]}],
        "body": {"definitions": []},
    }
    result = build_lemma(
        raw, EnglishStore({}), 1, lookup=SourceLookup(tmp_path, {}, admitted_ids=frozenset({1}))
    )
    assert result["lemmas"][0]["pos"] == expected


def test_paradigm_group_is_last_pos_fallback(tmp_path):
    raw = {
        "article_id": 1,
        "lemmas": [
            {
                "id": 1,
                "lemma": "ord",
                "inflection_class": "m1",
                "paradigm_info": [{"inflection_group": "ADV"}],
            },
            {"id": 2, "lemma": "to ord", "paradigm_info": [{"inflection_group": "ADV"}]},
            {"id": 3, "lemma": "ord", "paradigm_info": [{"inflection_group": "unrecognized"}]},
        ],
        "body": {"definitions": []},
    }
    result = build_lemma(
        raw, EnglishStore({}), 1, lookup=SourceLookup(tmp_path, {}, admitted_ids=frozenset({1}))
    )
    assert [lemma["pos"] for lemma in result["lemmas"]] == ["NOUN", "EXPR", "UNKNOWN"]
