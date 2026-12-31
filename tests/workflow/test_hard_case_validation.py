"""Nominal source definitions keep noun phrases before candidate agreement."""

import json

import pytest

from norsk_lexicon.domain.english.validation import validate_body
from norsk_lexicon.domain.panel.packets import build_packet
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate
from tests.workflow.test_generation import boson


def nominal_packet(pos="NOUN", kind="explanation"):
    raw = boson()
    raw["lemmas"][0]["paradigm_info"] = [{"tags": [pos]}]
    raw["body"]["definitions"][0]["elements"] = [
        {"type_": kind, "content": "det å aktivere", "items": []}
    ]
    return build_packet(raw, lambda aid: None)


@pytest.mark.parametrize("english", ["to activate", " To activate ", "TO ACTIVATE"])
def test_noun_definition_rejects_infinitive(english):
    slot = nominal_packet().slots[0]
    with pytest.raises(ValueError, match="noun definition requires a noun phrase"):
        validate_body(slot, english, None)


@pytest.mark.parametrize(
    "pos, english", [("NOUN", "the act of activating"), ("VERB", "to activate")]
)
def test_nominal_guard_keeps_noun_phrases_and_other_parts_of_speech(pos, english):
    slot = nominal_packet(pos).slots[0]
    assert validate_body(slot, english, None).text == english


@pytest.mark.parametrize("repair", [True, False])
def test_shared_infinitive_retries_before_agreement(repair):
    built = nominal_packet()
    slot = built.slots[0]
    bad = {"slots": [{"id": slot.id, "en": "to activate", "reason": None}]}
    good = {"slots": [{"id": slot.id, "en": "the act of activating", "reason": None}]}
    adapters = tuple(ScriptedTranslator([bad, good if repair else bad]) for _ in range(2))
    judge = ScriptedJudge([])
    result = generate([built], "body", translators=adapters, judge=judge)
    for adapter in adapters:
        assert adapter.calls[1]["only"] == {"1.1"}
        assert "noun definition requires a noun phrase" in adapter.calls[1]["errors"]["1.1"]
    assert result.values[slot.id].text == (good["slots"][0]["en"] if repair else None)
    assert result.decisions[slot.id]["kind"] == ("agreed" if repair else "pending")
    assert not judge.calls
    assert json.loads(built.json)["pos"] == ["NOUN"]
