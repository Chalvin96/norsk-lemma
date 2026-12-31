import json
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.export.schema7_meanings import (
    normalize_placement,
    project_meanings,
)
from norsk_lexicon.application.operations.export.schema7_policy import (
    PresentationReviewRequired,
    compound_intro_english,
    explanation_role,
    load_policy,
)
from norsk_lexicon.domain.source.segments import project_inline

ROOT = Path(__file__).parents[2]


def reference(aid=1):
    return {"type_": "article_ref", "article_id": aid, "lemmas": [{"lemma": "ord"}]}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ({"content": "$", "items": [reference()]}, {"role": "content"}),
        (
            {"content": "Se: $", "items": [reference()]},
            {"role": "pointer", "pointer": {"relation": "see", "target_joins": []}},
        ),
        (
            {"content": "jamfør $ og/eller $;", "items": [reference(), reference(2)]},
            {"role": "pointer", "pointer": {"relation": "compare", "target_joins": ["and_or"]}},
        ),
        (
            {"content": "til forskjell fra $", "items": [reference()]},
            {"role": "pointer", "pointer": {"relation": "contrast", "target_joins": []}},
        ),
        (
            {"content": "motsatt $", "items": [reference()]},
            {"role": "pointer", "pointer": {"relation": "opposite", "target_joins": []}},
        ),
        ({"content": "eldre betegnelse for $", "items": [reference()]}, {"role": "content"}),
        ({"content": "X; jamfør $", "items": [reference()]}, {"role": "content"}),
        ({"content": "se $; jamfør $", "items": [reference(), reference(2)]}, {"role": "content"}),
        ({"content": "se $ i dag", "items": [reference()]}, {"role": "content"}),
        (
            {
                "content": "se $",
                "items": [{"type_": "usage", "content": "$", "items": [reference()]}],
            },
            {"role": "content"},
        ),
        ({"content": "$", "items": [{"type_": "domain", "id": "i_mat"}]}, {"role": "context"}),
        ({"content": "assertion", "is_context": "yes"}, {"role": "context"}),
    ],
)
def test_role_is_a_whole_line_decision(raw, expected):
    assert explanation_role(raw, project_inline(raw)) == expected


def test_new_separator_and_label_signatures_require_review():
    raw = {"content": "se $ samt $", "items": [reference(), reference(2)]}
    with pytest.raises(PresentationReviewRequired, match="separators"):
        explanation_role(raw, project_inline(raw))
    raw = {"content": "unreviewed:"}
    with pytest.raises(PresentationReviewRequired, match="colon"):
        explanation_role(raw, project_inline(raw))
    policy = load_policy()
    for row in policy["labels"]:
        for evidence in row["signatures"]:
            source = evidence["source"]
            assert explanation_role(source, project_inline(source)) == {"role": "label"}
    for text in policy["content_colon_exceptions"]:
        assert explanation_role({"content": text}, project_inline({"content": text})) == {
            "role": "content"
        }


def test_compound_intro_english_is_exact_policy_and_never_a_model_call():
    for row in load_policy()["compound_intros"]:
        assert compound_intro_english(row["source"]) == {
            "translation": row["english"],
            "translation_status": "editorial",
        }
    with pytest.raises(PresentationReviewRequired, match="compound intro"):
        compound_intro_english({"content": "new intro"})


def test_order_empty_wrappers_quotes_and_separate_clarification_survive():
    raw = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": None,
                    "sub_definition": False,
                    "elements": [
                        {
                            "type_": "example",
                            "quote": {"content": ""},
                            "explanation": {"content": ""},
                        },
                        {"type_": "explanation", "content": "meaning"},
                        {"type_": "definition", "sub_definition": None, "elements": []},
                        {"type_": "example", "quote": {"content": "q"}, "explanation": "c"},
                    ],
                }
            ]
        }
    }
    result = project_meanings(raw)
    meaning = result[0]
    assert meaning["sub_definition"] is False and meaning["source_id"] is None
    assert [row["type"] for row in meaning["elements"]] == [
        "Example",
        "Explanation",
        "Meaning",
        "Example",
    ]
    assert [row["path"] for row in meaning["elements"]] == ["0/0", "0/1", "0/2", "0/3"]
    assert meaning["elements"][0]["quote"]["segments"] == []
    assert "clarification" not in meaning["elements"][0]
    assert meaning["elements"][2] == {
        "type": "Meaning",
        "source_id": None,
        "path": "0/2",
        "sub_definition": None,
        "elements": [],
    }
    assert meaning["elements"][3]["clarification"]["text"] == "c"
    with pytest.raises(ValueError, match="unknown"):
        project_meanings({"body": {"definitions": [{"type_": "mystery"}]}})


def test_local_placement_is_projected_once_and_never_replaced_by_a_child_lookup():
    raw = json.loads((ROOT / "tests/testdata/schema7/raw/41643.json").read_bytes())
    calls = []

    def snapshot(local, coordinate):
        calls.append(local)
        return {"local_text": local["body"]["definitions"][0]["elements"][0]["content"]}

    result = project_meanings(raw, project_snapshot=snapshot)

    def walk(rows):
        for row in rows:
            yield row
            yield from walk(row.get("elements", []))

    placement = next(row for row in walk(result) if row.get("article_id") == 105799)
    assert placement["display_article"] == {"local_text": "dum"}
    assert sum(row["article_id"] == 105799 for row in calls) == 1
    raw = json.loads((ROOT / "tests/testdata/schema7/raw/49368.json").read_bytes())
    placement = raw["body"]["definitions"][0]["elements"][0]
    local = normalize_placement(placement)
    assert local["article_id"] == 104702
    assert local["lemmas"][0]["lemma"] == "være på rømmen"
    assert (
        local["body"]["definitions"][0]["elements"][0]["content"] == "være rømt, særlig fra fengsel"
    )
    assert local["body"].get("type_") != "article"
    assert placement["article"]["body"]["type_"] == "article"


def test_meaning_projection_joins_existing_occurrence_english_without_new_identities():
    from types import SimpleNamespace

    from norsk_lexicon.domain.english.occurrences import collect_article_occurrences
    from norsk_lexicon.domain.english.store import English

    raw = {
        "article_id": 1,
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [
                        {
                            "type_": "explanation",
                            "content": "$",
                            "items": [{"type_": "domain", "id": "i_mat"}],
                        },
                        {
                            "type_": "example",
                            "quote": {"content": "q"},
                            "explanation": {"content": "c"},
                        },
                    ],
                }
            ]
        },
    }
    occurrences = collect_article_occurrences(raw)
    values = {o.key: English(f"English {o.key.kind}", "generated") for o in occurrences.items}
    view = SimpleNamespace(occurrences=occurrences, get_value=values.__getitem__)
    result = project_meanings(raw, view=view)[0]["elements"]
    assert result[0]["content"]["translation"] == "English definition"
    assert result[1]["quote"]["translation"] == "English example"
    assert result[1]["clarification"]["translation"] == "English clarification"
    assert result[0]["role"] == "context"
    assert collect_article_occurrences(raw) == occurrences


def test_compound_intro_and_links_keep_independent_source_order():
    intro = load_policy()["compound_intros"][0]["source"]
    raw = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [
                        {
                            "type_": "compound_list",
                            "intro": intro,
                            "list_type": None,
                            "elements": [reference(2), reference(1)],
                        }
                    ],
                }
            ]
        }
    }
    row = project_meanings(raw)[0]["elements"][0]
    assert row["intro"]["translation_status"] == "editorial"
    assert [r["article_id"] for r in row["references"]] == [2, 1]
    assert row["list_type"] is None


def test_two_relation_clauses_with_comma_are_content_not_an_unknown_separator():
    raw = {
        "content": "motsatt $, til forskjell fra $ og $",
        "items": [reference(), reference(2), reference(3)],
    }
    assert explanation_role(raw, project_inline(raw)) == {"role": "content"}


def test_empty_source_fields_have_no_translation_occurrence():
    from types import SimpleNamespace

    from norsk_lexicon.application.operations.export.completeness import has_definition_content
    from norsk_lexicon.domain.english.occurrences import collect_article_occurrences
    from norsk_lexicon.domain.english.store import English

    raw = {
        "article_id": 1,
        "lemmas": [{"lemma": "ord"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [
                        {"type_": "explanation", "content": "  ", "items": []},
                        {"type_": "explanation", "content": "betydning"},
                        {
                            "type_": "example",
                            "quote": {"content": "eksempel"},
                            "explanation": {"content": " "},
                        },
                        {
                            "type_": "example",
                            "quote": {"content": "annet"},
                            "explanation": {"content": "forklaring"},
                        },
                    ],
                }
            ]
        },
    }
    occurrences = collect_article_occurrences(raw)
    assert [(o.key.kind, o.key.position) for o in occurrences.items] == [
        ("headword", 0),
        ("definition", 1),
        ("example", 2),
        ("example", 3),
        ("clarification", 3),
    ]
    view = SimpleNamespace(
        occurrences=occurrences, get_value=lambda key: English(None, "generated")
    )
    meanings = project_meanings(raw, view=view)
    empty, nonempty, example, other = meanings[0]["elements"]
    assert "translation_status" not in empty["content"]
    assert nonempty["content"]["translation_status"] == "pending"
    assert "clarification" not in example
    assert other["clarification"]["translation_status"] == "pending"
    assert not has_definition_content([empty])
