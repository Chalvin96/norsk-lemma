import json

import pytest

from norsk_lexicon.domain.source import io
from norsk_lexicon.domain.source.published import load_admission
from tests.source_fixtures import write_published_source

EXPLANATION = {"type_": "explanation", "content": "et hus", "items": []}
POINTER = {
    "type_": "explanation",
    "content": "$ $",
    "items": [
        {"type_": "relation", "id": "jf"},
        {"type_": "article_ref", "article_id": 9, "lemmas": [{"lemma": "x"}]},
    ],
}
SYNONYM = {
    "type_": "explanation",
    "content": "$",
    "items": [{"type_": "article_ref", "article_id": 9, "lemmas": [{"lemma": "x"}]}],
}


def article(aid, definitions):
    return {
        "article_id": aid,
        "edit_state": "Eksisterende",
        "lemmas": [{"lemma": f"w{aid}"}],
        "body": {"pronunciation": [], "definitions": definitions},
    }


def meaning(*elements):
    return [{"type_": "definition", "elements": list(elements)}]


@pytest.mark.parametrize(
    ("definitions", "admitted"),
    [
        ([], False),
        (meaning(), False),
        (meaning({"type_": "definition", "elements": []}), False),
        (meaning(POINTER), False),
        (meaning(POINTER, POINTER), False),
        (meaning(EXPLANATION), True),
        (meaning({"type_": "example", "quote": {"content": "a", "items": []}}), True),
        (meaning({"type_": "compound_list", "items": []}), True),
        (meaning({"type_": "definition", "elements": [EXPLANATION]}), True),
        (meaning(SYNONYM), True),
        (meaning(POINTER, EXPLANATION), True),
        (meaning({"type_": "sub_article", "article_id": 7, "lemmas": ["a b"]}), True),
    ],
)
def test_admission_requires_productive_content(tmp_path, definitions, admitted):
    write_published_source(tmp_path / "1.json", json.dumps(article(1, definitions)))
    assert (1 in load_admission(tmp_path)) is admitted
    assert (1 in {aid for aid, _ in io.explode(tmp_path)}) is admitted


def test_empty_listed_article_is_not_a_reference_target(tmp_path):
    write_published_source(tmp_path / "1.json", json.dumps(article(1, meaning(EXPLANATION))))
    write_published_source(tmp_path / "2.json", json.dumps(article(2, [])))
    assert load_admission(tmp_path) == {1}
