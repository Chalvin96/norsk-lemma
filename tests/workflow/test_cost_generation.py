"""Cost changes preserve source context, accepted decisions and call replay."""

import json
from dataclasses import replace

import pytest

from norsk_lexicon.domain.english.validation import Validated
from norsk_lexicon.domain.panel.judge import build_judge_prompt, build_judge_rows
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.panel.policy import K_POLICY, build_prompt
from norsk_lexicon.formats.json import canonical
from norsk_lexicon.workflow.candidates import Candidates
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate
from tests.workflow.test_generation import GOOD, boson, packet, reply
from tests.workflow.test_pair_generation import make_verdict


def test_prompt_given_occurrences_expect_short_aliases_without_bookkeeping_hashes():
    built = packet()
    prompt = build_prompt([built], "body")
    packets = json.loads(prompt.split("\nPackets: ")[1].split("\nErrors: ")[0])
    assert packets[0]["slots"][0]["id"] == "1.1"
    assert built.slots[0].id not in prompt
    assert "source_hash" not in prompt


def test_judge_prompt_given_shared_article_expect_lossless_context_once():
    built = packet()
    slot = built.slots[0]
    second = replace(slot, id=slot.id.replace('"definition"', '"example"'))
    payload = json.loads(built.json)
    payload["slots"] = [payload["slots"][0], {**payload["slots"][0], "id": second.id}]
    built = replace(built, slots=(slot, second), json=canonical(payload))
    rows = {s.id: {"en": GOOD, "reason": None} for s in built.slots}
    candidates = Candidates({id_: Validated(GOOD) for id_ in rows}, rows, (), {})
    batches, _ = build_judge_rows(
        [built], "body", {"A": candidates, "B": candidates}, {s.id: s for s in built.slots}, rows
    )
    prompt = build_judge_prompt(batches, K_POLICY)
    data = json.loads(prompt.split("\nRows: ")[1].split("\nErrors: ")[0])
    assert len(data["articles"]) == 1
    assert data["articles"][0]["context"]["meanings"] == payload["meanings"]
    assert len(data["articles"][0]["rows"]) == 2
    assert "allOf" not in prompt
    assert built.slots[0].id not in prompt


def test_replay_given_judge_or_grade_all_change_expect_zero_translation_calls(tmp_path):
    built = packet()
    generate(
        [built],
        "body",
        translators=(ScriptedTranslator([reply(GOOD)]), ScriptedTranslator([reply(GOOD)])),
        judge=ScriptedJudge([]),
        journal=tmp_path / "generated",
    )
    empty = ScriptedTranslator([])
    judge = ScriptedJudge([make_verdict])
    result = generate(
        [built],
        "body",
        translators=(empty, empty),
        judge=judge,
        grade_all=True,
        journal=tmp_path / "generated",
    )
    assert all(value.text for value in result.values.values())
    assert empty.calls == []
    assert len(judge.calls) == 1


def test_qualifier_given_approved_label_expect_deterministic_without_calls():
    built = packet()
    label = next(s for s in built.slots if s.kind == "qualifier")
    assert label.deterministic == "in physics:"
    built = replace(built, slots=(label,), headwords=())
    empty = ScriptedTranslator([])
    result = generate([built], "body", translators=(empty, empty), judge=empty, grade_all=True)
    assert result.values[label.id].text == "in physics:"
    assert result.decisions[label.id]["kind"] == "deterministic"
    assert empty.calls == []


def test_headwords_given_identical_packet_expect_one_result_with_per_occurrence_receipts():
    raw = boson()
    raw["lemmas"].append({**raw["lemmas"][0], "lemma": "bosonet"})
    built = build_packet(raw, lambda aid: None)
    senses = [
        {"meaning_id": mid, "description": "a particle", "equivalent": "boson"}
        for mid in built.headwords[0].meaning_ids
    ]
    response = {"slots": [{"id": built.headwords[0].id, "en": senses, "reason": None}]}
    a, b = ScriptedTranslator([response]), ScriptedTranslator([response])
    judge = ScriptedJudge([make_verdict])
    result = generate([built], "headword", translators=(a, b), judge=judge, grade_all=True)
    assert len(a.calls) == 1
    assert len(a.calls[0]["only"]) == 1
    assert len(judge.calls[0]["rows"]) == 1
    assert len(result.values) == 2
    assert len({value.headword for value in result.values.values()}) == 1
    assert all(
        set(row["receipt_indices"]) == {"A", "B", "judge"} for row in result.decisions.values()
    )


def test_retry_given_schema_failure_expect_no_expanded_ids_in_diagnostics():
    a = ScriptedTranslator(
        [
            '{"slots":[{"id":"1.1","reason":null}]}',
            canonical({"slots": [{"id": "1.1", "en": GOOD, "reason": None}]}),
        ]
    )
    result = generate(
        [packet()],
        "body",
        translators=(a, ScriptedTranslator([reply(GOOD)])),
        judge=ScriptedJudge([]),
    )
    assert result.values[packet().slots[0].id].text
    assert json.loads(packet().slots[0].id)[2] not in a.calls[1]["request"]


def test_replay_given_changed_judge_model_expect_zero_translator_calls(tmp_path):
    from norsk_lexicon.domain.panel.roles import RoleSettings

    built = packet()
    other = GOOD.replace("part of", "portion of")
    for model in ("judge-first", "judge-second"):
        judge = ScriptedJudge([make_verdict])
        judge.settings = RoleSettings("pi", "openai-codex/" + model, "high", retries=0)
        a, b = ScriptedTranslator([reply(GOOD)]), ScriptedTranslator([reply(other)])
        generate([built], "body", translators=(a, b), judge=judge, journal=tmp_path / "generated")
        assert len(a.calls) == (1 if model == "judge-first" else 0)
        assert len(b.calls) == (1 if model == "judge-first" else 0)


@pytest.mark.parametrize("role", ["translator", "judge"])
@pytest.mark.parametrize("error", ["missing", "duplicate", "unknown"])
def test_aliases_given_invalid_wire_coverage_expect_retry_only_failures(role, error):
    translator_row = {"id": "1.1", "en": GOOD, "reason": None}
    judge_row = {
        "id": "1.1",
        "choice": "x",
        "severity": {"x": "correct", "y": "correct"},
        "reason": "faithful",
    }
    row = translator_row if role == "translator" else judge_row
    rows = (
        []
        if error == "missing"
        else [row, row]
        if error == "duplicate"
        else [{**row, "id": "99.99"}]
    )
    field = "slots" if role == "translator" else "rows"
    adapter = (
        ScriptedTranslator([canonical({field: rows}), canonical({field: [row]})])
        if role == "translator"
        else ScriptedJudge([canonical({field: rows}), canonical({field: [row]})])
    )
    translators = (
        (adapter, ScriptedTranslator([reply(GOOD)]))
        if role == "translator"
        else (ScriptedTranslator([reply(GOOD)]), ScriptedTranslator([reply(GOOD)]))
    )
    result = generate(
        [packet()],
        "body",
        translators=translators,
        judge=adapter if role == "judge" else ScriptedJudge([]),
        grade_all=True if role == "judge" else False,
    )
    assert len(adapter.calls) == 2
    assert result.values[packet().slots[0].id].text
    assert adapter.calls[1]["only"] == {"1.1"}


def test_headwords_given_different_context_expect_independent_requests():
    raw = boson()
    raw["lemmas"].append({**raw["lemmas"][0], "lemma": "bosonet"})
    built = build_packet(raw, lambda aid: None)
    built = replace(
        built,
        headwords=(
            built.headwords[0],
            replace(built.headwords[1], text=built.headwords[1].text + " "),
        ),
    )
    senses = [
        {"meaning_id": mid, "description": "a particle", "equivalent": "boson"}
        for mid in built.headwords[0].meaning_ids
    ]
    response = {
        "slots": [{"id": slot.id, "en": senses, "reason": None} for slot in built.headwords]
    }
    a, b = ScriptedTranslator([response]), ScriptedTranslator([response])
    result = generate([built], "headword", translators=(a, b), judge=ScriptedJudge([]))
    assert len(a.calls[0]["only"]) == 2
    assert all(value.headword for value in result.values.values())
