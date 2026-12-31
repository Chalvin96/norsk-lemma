"""Generation uses source occurrences, validates replies, and renders marker offsets."""

import json
from pathlib import Path

import pytest

from norsk_lexicon.domain.panel.packets import build_packet
from tests.workflow.support import ScriptedTranslator, generate_agreement

FIXTURES = Path(__file__).resolve().parents[1] / "testdata/article_model"


def boson():
    return json.loads((FIXTURES / "112001.source.json").read_text())


def packet():
    from norsk_lexicon.domain.panel.qualifiers import K_TABLE

    table = json.loads(K_TABLE.read_text())
    for row in table:
        if row["phrase"] == "i fysikk:":
            row["english"] = "in physics:"
    return build_packet(boson(), lambda aid: None, table=table)


def reply(text):
    return {
        "slots": [
            {"id": slot.id, "en": text if i == 0 else "in physics:", "reason": None}
            for i, slot in enumerate(packet().slots)
        ]
    }


def test_packet_has_occurrence_slots_and_no_existing_english():
    raw = boson()
    raw["lemmas"][0]["en_translation"] = {"primary": "POISON"}
    built = build_packet(raw, lambda aid: None)
    assert "POISON" not in built.json
    assert "⟪1|elementærpartikkel⟫" in built.json
    assert json.loads(built.slots[0].id)[:2] == ["ordbokene", 112001]


@pytest.mark.parametrize(
    "bad", ["particle", "⟪1|particle⟫ ⟪1|particle⟫ ⟪2|fermion⟫", "⟪1|⟫ ⟪2|fermion⟫"]
)
def test_bad_markers_retry_then_pending(bad):
    adapter = ScriptedTranslator([reply(bad), reply(bad)])
    result = generate_agreement([packet()], "body", adapter)
    assert result.values[packet().slots[0].id].reason
    assert len(adapter.calls) == 2


def test_retry_then_pass_and_marker_rendering():
    good = "in physics: part of an atom, ⟪1|elementary particle⟫ with integer spin; compare ⟪2|fermion⟫"
    adapter = ScriptedTranslator(["{bad", reply(good)])
    result = generate_agreement([packet()], "body", adapter)
    value = result.values[packet().slots[0].id]
    assert value.reason is None
    assert "elementary particle" in value.text
    assert value.spans[0] == (29, 48)
    assert len(adapter.calls) == 2


GOOD = "in physics: part of an atom, ⟪1|elementary particle⟫ with integer spin; compare ⟪2|fermion⟫"


@pytest.mark.parametrize("change", ["missing", "extra", "duplicate"])
def test_exact_slot_coverage(change):
    response = reply(GOOD)
    if change == "missing":
        response["slots"].pop(0)
    elif change == "extra":
        response["slots"].append({"id": "unknown", "en": "extra", "reason": None})
    else:
        response["slots"].append(response["slots"][0])
    adapter = ScriptedTranslator([response, response])
    result = generate_agreement([packet()], "body", adapter)
    assert result.values[packet().slots[0].id].text is None


def test_retry_sends_only_failed_ids():
    initial = reply("bad")
    fixed = reply(GOOD)
    fixed["slots"] = fixed["slots"][:1]
    adapter = ScriptedTranslator([initial, fixed])
    result = generate_agreement([packet()], "body", adapter)
    assert result.values[packet().slots[0].id].reason is None
    assert adapter.calls[1]["only"] == {"1.1"}
    assert (
        packet().slots[1].id
        not in json.loads(adapter.calls[1]["request"].split("Packets: ")[1].split("\nErrors:")[0])[
            0
        ]["slots"][0]["id"]
    )


def test_crash_resume_keeps_one_receipt_per_call(tmp_path):
    adapter = ScriptedTranslator([reply("bad"), RuntimeError("crash")])
    with pytest.raises(RuntimeError, match="crash"):
        generate_agreement([packet()], "body", adapter, journal=tmp_path / "generated")
    assert len(list((tmp_path / "generated" / "calls").glob("*.json"))) == 1
    corrected = reply(GOOD)
    corrected["slots"] = corrected["slots"][:1]
    restarted = ScriptedTranslator([corrected])
    from tests.workflow.support import generate

    result = generate(
        [packet()],
        "body",
        translators=(restarted, ScriptedTranslator([reply(GOOD)])),
        judge=ScriptedTranslator([]),
        journal=tmp_path / "generated",
    )
    assert result.values[packet().slots[0].id].reason is None
    assert len(restarted.calls) == 1
    assert len(list((tmp_path / "generated" / "calls").glob("*.json"))) == 3
    assert len(list((tmp_path / "generated" / "audit").glob("*.json"))) == 1
    generate_agreement([packet()], "body", ScriptedTranslator([]), journal=tmp_path / "generated")
    assert len(list((tmp_path / "generated" / "calls").glob("*.json"))) == 3


def test_target_conflict_stays_pending():
    from norsk_lexicon.domain.english.validation import validate_body
    from norsk_lexicon.domain.panel.packets import Slot

    slot = Slot("id", "⟪1|buk⟫, ⟪2|underliv⟫", "definition")
    value = validate_body(slot, None, "pending: target conflict")
    assert value.text is None
    assert value.reason == "pending: target conflict"
    with pytest.raises(ValueError):
        validate_body(packet().slots[0], None, "pending: target conflict")


def test_numeric_quantities_are_checked():
    from norsk_lexicon.domain.english.validation import validate_body
    from norsk_lexicon.domain.panel.packets import Slot

    slot = Slot("id", "gammelt kornmål som tilsvarte 1/8 skjeppe, ca. 2,17 liter", "definition")
    with pytest.raises(ValueError, match="digits"):
        validate_body(slot, "a measure of 1/4 bushel, 2.17 liters", None)
