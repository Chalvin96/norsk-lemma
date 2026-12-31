import json
from dataclasses import replace

import pytest

from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import English, EnglishStore
from norsk_lexicon.domain.english.view import (
    K_STALE_REASON,
    build_article_view,
    is_translation_needed,
    translation_status,
)
from norsk_lexicon.domain.source.errors import SourceMarkupError
from norsk_lexicon.resources import load_resource_json
from norsk_lexicon.workflow.run import plan_generation
from tests.workflow.test_generation import boson, packet


def body_key():
    return Occurrence(*json.loads(packet().slots[0].id))


def older(key):
    return replace(key, revision="0" * 64)


def test_view_given_non_current_generated_text_expect_text_kept_as_stale():
    key = body_key()
    view = build_article_view(
        boson(), EnglishStore({key: English("reviewed text", "generated")}), lambda aid: None
    )
    value = view.get_value(key)
    assert value.text == "reviewed text"
    assert value.reason == K_STALE_REASON
    assert translation_status(value) == "stale"


def test_view_given_row_only_under_older_revision_expect_text_carried_forward_as_stale():
    key = body_key()
    view = build_article_view(
        boson(),
        EnglishStore({older(key): English("old revision text", "editorial")}),
        lambda a: None,
    )
    value = view.get_value(key)
    assert value.text == "old revision text"
    assert translation_status(value) == "stale"


def test_view_given_no_row_at_address_expect_pending():
    key = body_key()
    view = build_article_view(boson(), EnglishStore({}), lambda aid: None)
    assert view.get_value(key).text is None
    assert translation_status(view.get_value(key)) == "pending"


def test_status_given_current_values_expect_their_provenance():
    assert translation_status(English("x", "editorial")) == "editorial"
    assert translation_status(English("x", "generated")) == "generated"


def test_selection_given_stale_or_carried_text_expect_skipped_unless_regenerate_stale():
    slot = packet().slots[0]
    stale = English("reviewed text", "generated", reason=K_STALE_REASON)
    carried = English("old revision text", "editorial")
    assert not is_translation_needed(stale, slot)
    assert is_translation_needed(stale, slot, regenerate_stale=True)
    assert not is_translation_needed(None, slot, carried=carried)
    assert is_translation_needed(None, slot, carried=carried, regenerate_stale=True)
    assert is_translation_needed(None, slot)


def test_selection_given_noncurrent_editorial_decision_expect_regeneration_when_requested():
    slot = packet().slots[0]
    value = English(
        "old editorial text",
        "editorial",
        "0" * 64,
    )
    assert not is_translation_needed(value, slot)
    assert is_translation_needed(value, slot, regenerate_stale=True)


@pytest.mark.parametrize("regenerate_stale, expected", [(False, 0), (True, 1)])
def test_plan_given_only_older_revision_row_expect_selection_follows_flag(
    regenerate_stale, expected
):
    built = packet()
    store = EnglishStore(
        {
            older(Occurrence(*json.loads(slot.id))): English("old revision text", "editorial")
            for slot in (*built.slots, *built.headwords)
        }
    )
    plan = plan_generation([built], store, regenerate_stale=regenerate_stale)
    assert plan["articles"] == expected


def test_store_given_stale_provenance_expect_rejected():
    with pytest.raises(SourceMarkupError):
        English("text", "stale")


def test_schema_given_translation_status_enums_expect_stale_listed_once():
    found = []

    def walk(node):
        if isinstance(node, dict):
            if "translation_status" in node and isinstance(node["translation_status"], dict):
                found.append(node["translation_status"].get("enum"))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(load_resource_json("schemas/export.schema.json"))
    enums = [enum for enum in found if enum]
    assert enums
    for enum in enums:
        assert enum.count("stale") == 1 and len(enum) == len(set(enum))


def test_view_given_older_row_with_reference_spans_expect_pending_not_carried():
    key = body_key()
    with_spans = English("see b", "generated", spans=((4, 5),))
    view = build_article_view(boson(), EnglishStore({older(key): with_spans}), lambda aid: None)
    assert view.get_value(key).text is None
    assert translation_status(view.get_value(key)) == "pending"


def test_selection_given_only_non_plain_older_row_expect_selected_by_default():
    slot = packet().slots[0]
    key = Occurrence(*json.loads(slot.id))
    store = EnglishStore({older(key): English("see b", "generated", spans=((4, 5),))})
    plan = plan_generation([packet()], store)
    assert plan["articles"] == 1
