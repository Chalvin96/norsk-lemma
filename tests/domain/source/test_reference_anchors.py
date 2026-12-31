"""Reference anchors follow the owner's lexical and metalinguistic distinction."""

import json

import pytest

from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.validation import validate_body
from norsk_lexicon.domain.english.view import is_current
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.workspace.english_store import load_whole_store
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate
from tests.workflow.test_generation import boson


def build_reference_packet(frame, *, relation=None):
    raw = boson()
    reference = raw["body"]["definitions"][0]["elements"][0]["items"][1]
    reference["lemmas"] = [{"lemma": "norskord"}]
    items = [reference]
    if relation:
        items.insert(0, {"type_": "relation", "id": relation})
    raw["body"]["definitions"][0]["elements"] = [
        {"type_": "explanation", "content": frame, "items": items}
    ]
    return build_packet(raw, lambda aid: None)


@pytest.mark.parametrize(
    "frame",
    [
        "Se: $",
        "Sjå: $",
        "forkorting for $",
        "kortform av $",
        "i ord som $",
        "eldre betegnelse for $",
        "motsatt $",
        "til forskjell fra $",
        "jamfør $",
    ],
)
def test_generation_given_word_frame_expect_norwegian_without_model_calls(frame, tmp_path):
    packet = build_reference_packet(frame)
    translators = (ScriptedTranslator([]), ScriptedTranslator([]))
    judge = ScriptedJudge([])
    result = generate(
        [packet],
        "body",
        translators=translators,
        judge=judge,
        journal=tmp_path / "generated",
        grade_all=True,
    )
    value = result.values[packet.slots[0].id]
    assert value.text.endswith("norskord")
    assert value.text != frame.replace("$", "norskord")
    assert value.text[slice(*value.spans[0])] == "norskord"
    assert result.decisions[packet.slots[0].id]["kind"] == "deterministic"
    assert not result.receipts
    replay = generate(
        [packet],
        "body",
        translators=translators,
        judge=judge,
        journal=tmp_path / "generated",
        grade_all=True,
    )
    assert replay == result
    stored = load_whole_store(tmp_path).cells[Occurrence(*json.loads(packet.slots[0].id))]
    assert stored.text == value.text
    assert is_current(stored, packet.slots[0])


@pytest.mark.parametrize("relation", ["jf", "mots", "t_forsk_f", "t_forskj_fra"])
def test_packet_given_relation_after_prose_expect_only_relation_anchor_preserved(relation):
    # Put the relation between two references rather than before both.
    raw = boson()
    ref = raw["body"]["definitions"][0]["elements"][0]["items"][1]
    raw["body"]["definitions"][0]["elements"] = [
        {
            "type_": "explanation",
            "content": "betyr $; $ $",
            "items": [ref, {"type_": "relation", "id": relation}, ref],
        }
    ]
    packet = build_packet(raw, lambda aid: None)
    rows = json.loads(packet.json)["slots"][0]["reference_anchors"]
    assert [r["role"] for r in rows] == ["english_anchor", "norwegian_anchor"]


def test_validation_given_mixed_word_frame_expect_verbatim_anchor_and_retry():
    packet = build_reference_packet("i ord som $, brukt om båter")
    slot = packet.slots[0]
    bad = "in words such as ⟪1|word⟫, used of boats"
    good = "in words such as ⟪1|norskord⟫, used of boats"
    with pytest.raises(ValueError, match="Norwegian anchor must remain verbatim"):
        validate_body(slot, bad, None)
    responses = [{"slots": [{"id": slot.id, "en": en, "reason": None}]} for en in (bad, good)]
    translators = (ScriptedTranslator(responses), ScriptedTranslator([responses[1]]))
    result = generate([packet], "body", translators=translators, judge=ScriptedJudge([]))
    assert result.values[slot.id].text == "in words such as norskord, used of boats"
    assert len(translators[0].calls) == 2
    assert "Norwegian anchor must remain verbatim" in translators[0].calls[1]["errors"]["1.1"]


@pytest.mark.parametrize(
    "frame", ["$", "1/8 $", "som gjelder $", "det å $", "person som $", "symbol for $"]
)
def test_packet_given_meaning_frame_expect_english_anchor(frame):
    packet = build_reference_packet(frame)
    rows = json.loads(packet.json)["slots"][0]["reference_anchors"]
    assert rows[0]["role"] == "english_anchor"


@pytest.mark.parametrize(
    "frame",
    [
        "kortord for $",
        "foreldet betegnelse for $",
        "eldre nemning for $",
        "flertall av $",
        "forkortet $",
    ],
)
def test_generation_given_other_lexical_frames_expect_deterministic_norwegian(frame):
    packet = build_reference_packet(frame)
    result = generate(
        [packet],
        "body",
        translators=(ScriptedTranslator([]), ScriptedTranslator([])),
        judge=ScriptedJudge([]),
    )
    assert result.values[packet.slots[0].id].text.endswith("norskord")
    assert not result.receipts


def test_plan_given_only_deterministic_slots_expect_zero_model_calls():
    from dataclasses import replace

    from norsk_lexicon.domain.english.store import EnglishStore
    from norsk_lexicon.workflow.run import plan_generation

    packet = replace(build_reference_packet("Se: $"), headwords=())
    plan = plan_generation([packet], EnglishStore({}))
    assert plan["articles"] == 1
    assert plan["calls_per_role"] == {
        "A": 0,
        "B": 0,
        "judge": {"minimum": 0, "up_to": 0},
    }


def test_generation_given_reference_list_expect_source_order_and_english_conjunction():
    raw = boson()
    references = [
        item
        for item in raw["body"]["definitions"][0]["elements"][0]["items"]
        if item["type_"] == "article_ref"
    ]
    raw["body"]["definitions"][0]["elements"] = [
        {
            "type_": "explanation",
            "content": "Se: $, $ og $",
            "items": [references[0], references[1], references[0]],
        }
    ]
    packet = build_packet(raw, lambda aid: None)
    result = generate(
        [packet],
        "body",
        translators=(ScriptedTranslator([]), ScriptedTranslator([])),
        judge=ScriptedJudge([]),
    )
    assert (
        result.values[packet.slots[0].id].text
        == "See: elementærpartikkel, fermion and elementærpartikkel"
    )
    assert len(result.values[packet.slots[0].id].spans) == 3
