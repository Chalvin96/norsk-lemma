"""Grouped markers preserve reference coverage without repeated English."""

import json
from dataclasses import replace

import pytest
from jsonschema import Draft202012Validator, ValidationError

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.english.validation import render_english, validate_body
from norsk_lexicon.domain.panel.judge import K_RUBRIC
from norsk_lexicon.domain.panel.packets import Slot, build_packet
from norsk_lexicon.domain.panel.policy import K_POLICY, get_prompt_version
from norsk_lexicon.formats.paths import K_REPO_ROOT
from norsk_lexicon.workspace.english_store import load_whole_store
from tests.schema7.assertions import get_explanations, get_meanings
from tests.source_fixtures import admit_all
from tests.workflow.support import ScriptedTranslator, generate_agreement


@pytest.fixture
def synonym_article():
    fixture = K_REPO_ROOT / "tests/testdata/generation/grouped-pass.json"
    return json.loads(fixture.read_text())["article"]


def build_list_slot(text="⟪1|greie⟫, ⟪2|klare⟫, ⟪3|stå⟫"):
    return Slot(
        "id",
        text,
        "definition",
        reference_anchors=(
            (1, "english_anchor", "greie"),
            (2, "english_anchor", "klare"),
            (3, "english_anchor", "stå"),
        ),
    )


def test_render_given_nonadjacent_group_expect_shared_spans_in_reference_order():
    assert render_english("⟪1,3|decision⟫, ⟪2|resolution⟫") == (
        "decision, resolution",
        ((0, 8), (10, 20), (0, 8)),
    )


def test_validation_given_grouped_list_expect_single_rendering_and_complete_spans():
    value = validate_body(build_list_slot(), "⟪1,2,3|pass⟫", None)
    assert value.text == "pass"
    assert value.spans == ((0, 4),) * 3


@pytest.mark.parametrize(
    "english,error",
    [
        ("⟪1,4|pass⟫, ⟪2|manage⟫", "marker IDs"),
        ("⟪1,1|pass⟫, ⟪2|manage⟫, ⟪3|stand⟫", "marker IDs"),
        ("⟪1,2|pass⟫, ⟪2,3|manage⟫", "marker IDs"),
        ("⟪1,2|pass⟫", "marker IDs"),
        ("⟪1,2,3| ⟫", "empty English marker"),
        ("⟪1,,2|pass⟫, ⟪3|stand⟫", "malformed marker"),
        ("⟪1,2,3|pass⟫⟫", "malformed marker"),
        ("⟪1|pass⟫, ⟪2|pass⟫, ⟪3|stand⟫", "repeated English rendering"),
        ("⟪1,3|pass⟫, ⟪2| PASS ⟫", "repeated English rendering"),
    ],
)
def test_validation_given_invalid_markers_expect_clear_error(english, error):
    with pytest.raises(ValueError, match=error):
        validate_body(build_list_slot(), english, None)


@pytest.mark.parametrize(
    "roles",
    [
        ("english_anchor", "norwegian_anchor", "english_anchor"),
        ("norwegian_anchor",) * 3,
        ("english_anchor",),
    ],
)
def test_validation_given_unapproved_group_roles_expect_error(roles):
    slot = build_list_slot()
    slot = replace(
        slot, reference_anchors=tuple((i, role, str(i)) for i, role in enumerate(roles, 1))
    )
    with pytest.raises(ValueError, match="grouped markers require english_anchor"):
        validate_body(slot, "⟪1,2,3|pass⟫", None)


def test_validation_given_group_crossing_prose_expect_error():
    slot = build_list_slot("⟪1|greie⟫ som ⟪2|klare⟫, ⟪3|stå⟫")
    with pytest.raises(ValueError, match="same reference list"):
        validate_body(slot, "⟪1,2,3|pass⟫", None)


def test_validation_given_separate_lists_expect_repeated_rendering_allowed():
    slot = build_list_slot("⟪1|greie⟫ som ⟪2|klare⟫, ⟪3|stå⟫")
    assert validate_body(slot, "⟪1|pass⟫ as ⟪2|pass⟫, ⟪3|stand⟫", None).text


def test_policy_given_grouping_contract_expect_distinct_alternatives_and_body_bump():
    assert "Keep every distinct alternative" in K_POLICY
    assert "never invent a distinction" in K_POLICY
    assert "⟪1,3|decision⟫" in K_POLICY
    assert "same reference list" in K_POLICY
    assert "Merging synonyms with one shared equivalent is not an omission" in K_RUBRIC
    assert "Word choice or repetition without meaning change is minor" in K_RUBRIC
    assert "a calque whose wording obscures or changes the meaning" in K_RUBRIC
    assert get_prompt_version("definition") == "11"
    assert get_prompt_version("headword") == "7"


def test_export_given_retry_to_grouped_decision_expect_one_segment(synonym_article, tmp_path):
    packet = build_packet(synonym_article, lambda aid: None)
    slot = packet.slots[0]
    responses = [
        {"slots": [{"id": slot.id, "en": text, "reason": None}]}
        for text in (
            "⟪1|pass⟫, ⟪2|pass⟫, ⟪3|pass⟫",
            "⟪1,2,3|pass⟫",
        )
    ]
    adapter = ScriptedTranslator(responses)
    generate_agreement([packet], "body", adapter, journal=tmp_path / "generated")
    assert len(adapter.calls) == 2
    assert "repeated English rendering" in adapter.calls[1]["errors"]["1.1"]
    payload = build_lemma(
        synonym_article,
        EnglishStore(load_whole_store(tmp_path).cells),
        5578,
        lookup=admit_all(lambda aid: None),
    )
    row = get_explanations(get_meanings(payload)[0])[0]
    assert payload["schema_version"] == 7
    assert row["translation"] == "pass"
    assert row["english_segments"] == [
        {"type": "Reference", "text": "pass", "reference_indices": [0, 1, 2]}
    ]
    assert [ref["english_span"] for ref in row["references"]] == [[0, 4]] * 3
    from norsk_lexicon.resources import load_resource_json

    schema = load_resource_json("schemas/export.schema.json")
    Draft202012Validator(schema).validate(payload)


@pytest.mark.parametrize(
    "segment",
    [
        {"type": "Reference", "text": "pass", "reference_indices": [0, 1, 2]},
        {"type": "Reference", "text": "pass", "reference_indices": [0]},
    ],
)
def test_schema_given_reference_indices_expect_valid_segment(segment):
    from norsk_lexicon.resources import load_resource_json

    schema = load_resource_json("schemas/export.schema.json")
    Draft202012Validator(schema["$defs"]["EnglishSegment"]).validate(segment)
    assert schema["$defs"]["Article"]["properties"]["schema_version"]["const"] == 7


@pytest.mark.parametrize(
    "segment",
    [
        {"type": "Reference", "text": "pass", "reference_index": 0},
        {"type": "Reference", "text": "pass"},
        {"type": "Reference", "text": "pass", "reference_indices": [-1]},
        {"type": "Text", "text": "pass", "reference_indices": [0]},
    ],
)
def test_schema_given_invalid_reference_segment_expect_rejection(segment):
    from norsk_lexicon.resources import load_resource_json

    schema = load_resource_json("schemas/export.schema.json")
    with pytest.raises(ValidationError):
        Draft202012Validator(schema["$defs"]["EnglishSegment"]).validate(segment)


def test_freshness_given_body_version_ten_expect_pending_without_fallback(synonym_article):
    from norsk_lexicon.domain.english.occurrences import Occurrence
    from norsk_lexicon.domain.english.store import English
    from norsk_lexicon.domain.english.view import build_article_view, hash_freshness, is_current
    from norsk_lexicon.formats.panel import K_SCHEMA_VERSION

    packet = build_packet(synonym_article, lambda aid: None)
    body, head = packet.slots[0], packet.headwords[0]
    cells = {}
    for slot, text, version in ((body, "pass, pass, pass", "10"), (head, "pass", "7")):
        fingerprint = hash_freshness(slot.hash, slot.dependencies, version, K_SCHEMA_VERSION)
        cells[Occurrence(*json.loads(slot.id))] = English(text, "generated", fingerprint)
    assert not is_current(cells[Occurrence(*json.loads(body.id))], body)
    assert is_current(cells[Occurrence(*json.loads(head.id))], head)
    key = Occurrence(*json.loads(body.id))
    view = build_article_view(synonym_article, EnglishStore(cells), lambda aid: None)
    value = view.get_value(key)
    assert value.reason == "stale: dependencies or packet"
    assert value.text == "pass, pass, pass"
    assert value.spans == ()
    assert view.get_value(Occurrence(*json.loads(head.id))).text == "pass"


def test_validation_given_short_grouped_equivalent_expect_no_false_length_failure():
    slot = Slot(
        "id",
        "⟪1|hvis / viss⟫, ⟪2|i fall⟫",
        "definition",
        reference_anchors=(
            (1, "english_anchor", "hvis / viss"),
            (2, "english_anchor", "i fall"),
        ),
    )
    assert validate_body(slot, "⟪1,2|if⟫", None).text == "if"


def test_validation_given_grouping_and_lost_prose_expect_length_failure():
    slot = build_list_slot("en lang forklaring med mange ord " * 10 + build_list_slot().text)
    with pytest.raises(ValueError, match="length ratio"):
        validate_body(slot, "⟪1,2,3|if⟫", None)
