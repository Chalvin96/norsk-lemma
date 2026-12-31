"""Generation eligibility follows source dependencies and exports its own schema."""

import copy
import json
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.status import translation_status
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.english.view import build_article_view
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.formats.json import canonical, check_schema
from norsk_lexicon.workflow.run import plan_generation
from norsk_lexicon.workspace.english_store import load_whole_store
from tests.schema7.assertions import get_explanations, get_meanings
from tests.source_fixtures import admit_all, write_published_source
from tests.workflow.support import ScriptedTranslator, generate_agreement
from tests.workflow.test_generation import GOOD, boson, packet, reply


def saved_store(tmp_path, built=None):
    built = packet() if built is None else built
    generate_agreement(
        [built], "body", ScriptedTranslator([reply(GOOD)]), journal=tmp_path / "generated"
    )
    return EnglishStore(load_whole_store(tmp_path).cells)


def test_generated_export_validates_schema_and_keeps_english_reference_spans(tmp_path, monkeypatch):
    built = packet()
    store = saved_store(tmp_path)
    monkeypatch.setattr("norsk_lexicon.domain.english.view.build_packet", lambda *a, **kw: built)
    exported = build_lemma(boson(), store, 112001, lookup=admit_all(lambda aid: None))
    from norsk_lexicon.resources import load_resource_json

    schema = load_resource_json("schemas/export.schema.json")
    check_schema(exported, schema)
    explanation = get_explanations(get_meanings(exported)[0])[0]
    assert explanation["references"][0]["english_span"] == [29, 48]
    assert "".join(s["text"] for s in explanation["english_segments"]) == explanation["translation"]


def test_persisted_pending_reason_and_transport_receipt_survive_reload(tmp_path):
    generate_agreement(
        [packet()],
        "body",
        ScriptedTranslator([reply("bad"), reply("bad")]),
        journal=tmp_path / "generated",
    )
    store = EnglishStore(load_whole_store(tmp_path).cells)
    value = store.cells[Occurrence(*json.loads(packet().slots[0].id))]
    assert value.reason.startswith("pending:")
    audit = json.loads(next((tmp_path / "generated/audit").glob("*.json")).read_text())
    receipt = audit["receipts"][-1]
    assert receipt["model"] == "openai-codex/scripted"
    assert receipt["batch_membership"] == [112001]
    assert receipt["request_hash"] and receipt["response_hash"]
    assert receipt["usage"] == "{}"


def test_changed_qualifier_invalidates_only_dependent_cells_and_selects_stale(tmp_path):
    from norsk_lexicon.domain.panel.qualifiers import K_TABLE

    store = saved_store(tmp_path)
    table = json.loads(K_TABLE.read_text())
    for row in table:
        if row["phrase"] == "i fysikk:":
            row["english"] = "physics:"
    changed = build_packet(boson(), lambda aid: None, table=table)
    eligible = build_article_view(boson(), store, lambda aid: None, table=table)
    assert all(
        translation_status(eligible.get_value(Occurrence(*json.loads(slot.id)))) == "stale"
        for slot in changed.slots
    )
    assert plan_generation([changed], store, regenerate_stale=True)["articles"] == 1


def test_headword_policy_change_invalidates_headword_only(tmp_path):
    built = packet()
    rows = [{"meaning_id": "0", "description": "Integer spin particle", "equivalent": "boson"}]
    response = {"slots": [{"id": built.headwords[0].id, "en": rows, "reason": None}]}
    generate_agreement(
        [built], "headword", ScriptedTranslator([response]), journal=tmp_path / "generated"
    )
    store = EnglishStore(load_whole_store(tmp_path).cells)
    eligible = build_article_view(boson(), store, lambda aid: None, headword_policy="changed")
    assert (
        translation_status(eligible.get_value(Occurrence(*json.loads(built.headwords[0].id))))
        == "stale"
    )


def test_target_mutation_invalidates_body_but_not_unrelated_qualifier(tmp_path):
    target = boson()
    target["article_id"] = 12373

    def lookup(aid):
        return target if aid == 12373 else None

    from norsk_lexicon.domain.panel.qualifiers import K_TABLE

    table = json.loads(K_TABLE.read_text())
    for row in table:
        if row["phrase"] == "i fysikk:":
            row["english"] = "in physics:"
    built = build_packet(boson(), lookup, table=table)
    store = saved_store(tmp_path, built)
    changed = copy.deepcopy(target)
    changed["body"]["definitions"][0]["elements"][0]["content"] += " endret"
    eligible = build_article_view(
        boson(), store, lambda aid: changed if aid == 12373 else None, table=table
    )
    assert (
        translation_status(eligible.get_value(Occurrence(*json.loads(built.slots[0].id))))
        == "stale"
    )
    unrelated = eligible.get_value(Occurrence(*json.loads(built.slots[1].id)))
    assert unrelated.text == "in physics:"
    assert translation_status(unrelated) != "stale"


def test_empty_clarification_does_not_produce_empty_english():
    from norsk_lexicon.domain.english.validation import validate_body
    from norsk_lexicon.domain.panel.packets import Slot

    with pytest.raises(ValueError):
        validate_body(Slot("id", "", "clarification"), "", None)


def test_readonly_children_use_standalone_source_and_markers():
    raw = json.loads(Path("tests/testdata/article_model/77.source.json").read_text())
    child = json.loads(Path("tests/testdata/article_model/112001.source.json").read_text())
    child["article_id"] = 100590
    built = build_packet(raw, lambda aid: child if aid == 100590 else None)
    body = json.loads(built.json)
    assert "⟪1|elementærpartikkel⟫" in json.dumps(body, ensure_ascii=False)
    assert "read_only" in built.headword_json
    assert "type_" not in built.json


@pytest.mark.parametrize("is_compound_list", [True, False])
def test_retained_article_references_build_marked_context_and_track_anchor_changes(
    is_compound_list,
):
    raw = json.loads(Path("tests/testdata/generation/sources/3145.json").read_text())
    elements = raw["body"]["definitions"][0]["elements"][0]["elements"]
    compound = elements[-1]
    if not is_compound_list:
        elements[-1:] = compound["elements"]
    built = build_packet(raw, lambda aid: None)
    retained = json.loads(built.json)["meanings"][0]["meanings"][0]["read_only"]
    references = retained[0]["elements"] if is_compound_list else retained
    assert references == [
        {"article_id": 11607, "text": "⟪1|dåpsattest⟫"},
        {"article_id": 23050, "text": "⟪1|helseattest⟫"},
        {"article_id": 45454, "text": "⟪1|politiattest⟫"},
        {"article_id": 66166, "text": "⟪1|vaksinasjonsattest⟫"},
    ]
    compound["elements"][0]["lemmas"][0]["lemma"] = "endret"
    changed = build_packet(raw, lambda aid: None)
    assert "⟪1|endret⟫" in changed.json
    assert [slot.text for slot in built.slots] == [slot.text for slot in changed.slots]
    assert built.slots[0].dependencies != changed.slots[0].dependencies


def test_c1_selects_only_requested_articles_without_translation(tmp_path):
    from norsk_lexicon.workflow.run import plan_generation

    adapter = ScriptedTranslator([])
    result = plan_generation([packet()], EnglishStore({}), c1=[112001])
    assert result["articles"] == 1
    assert result["batches"] == 2
    assert result["calls_per_role"]["A"] == result["calls_per_role"]["B"] == 2
    assert adapter.calls == []
    assert not list(tmp_path.iterdir())


def test_batches_obey_slot_and_character_budgets():
    from norsk_lexicon.domain.panel.packets import group_body_batches, group_headword_batches

    built = packet()
    assert [len(b) for b in group_body_batches([built] * 13, body_slots=2)] == [1] * 13
    assert [len(b) for b in group_body_batches([built] * 3, body_slots=4)] == [2, 1]
    assert [len(b) for b in group_headword_batches([built] * 13, headwords=1)] == [1] * 13
    assert [len(b) for b in group_headword_batches([built] * 5, headwords=2)] == [2, 2, 1]
    assert [len(b) for b in group_body_batches([built] * 2, max_chars=len(built.json))] == [1, 1]
    with pytest.raises(ValueError, match="character cap"):
        list(group_body_batches([built], max_chars=1))
    with pytest.raises(ValueError, match="positive"):
        list(group_headword_batches([built], headwords=0))


def test_body_and_headword_tasks_group_separately_within_budgets():
    from norsk_lexicon.domain.panel.packets import group_body_batches, group_headword_batches
    from norsk_lexicon.domain.panel.policy import K_BATCH_BODY_SLOTS, K_BATCH_HEADWORDS

    built = packet()
    packets = [built] * 30
    body = list(group_body_batches(packets))
    headwords = list(group_headword_batches(packets))
    assert [len(b) for b in body] == [30]
    assert [len(b) for b in headwords] == [12, 12, 6]
    assert all(sum(len(p.slots) for p in b) <= K_BATCH_BODY_SLOTS for b in body)
    assert all(sum(len(p.headwords) for p in b) <= K_BATCH_HEADWORDS for b in headwords)


def test_packets_without_task_slots_join_no_batch():
    from dataclasses import replace

    from norsk_lexicon.domain.panel.packets import group_body_batches, group_headword_batches

    built = packet()
    assert [
        len(b) for b in group_headword_batches([replace(built, headwords=())] * 5 + [built])
    ] == [1]
    assert [len(b) for b in group_body_batches([replace(built, slots=())] * 5 + [built])] == [1]


def build_scripted_panel(prompt):
    packets = json.loads(prompt.split("\nPackets: ")[1].split("\nErrors: ")[0])
    if "\nTask: headword" in prompt:
        return canonical(
            {
                "slots": [
                    {
                        "id": slot["id"],
                        "en": [
                            {
                                "meaning_id": meaning_id,
                                "description": "Integer spin particle",
                                "equivalent": "boson",
                            }
                            for meaning_id in slot["meaning_ids"]
                        ],
                        "reason": None,
                    }
                    for p in packets
                    for slot in p["slots"]
                ]
            }
        )
    return canonical(
        {
            "slots": [
                {"id": slot["id"], "en": GOOD, "reason": None}
                for p in packets
                for slot in p["slots"]
            ]
        }
    )


def test_regrouping_finished_batches_keeps_decisions_fresh_without_calls(tmp_path):
    from norsk_lexicon.domain.english.store import EnglishStore
    from norsk_lexicon.workspace.english_store import load_whole_store
    from tests.workflow.support import ScriptedTranslator, run_agreement

    raw = boson()
    raw["article_id"] = 200000
    articles = [packet(), build_packet(raw, lambda aid: None)]
    adapter = ScriptedTranslator([build_scripted_panel] * 8)
    narrow = run_agreement(
        articles,
        EnglishStore({}),
        adapter=adapter,
        journal=tmp_path / "narrow" / "generated",
        body_slots=1,
        headwords=1,
    )
    assert all(result.values for result in narrow)
    assert sorted(r.receipts[0].batch_membership for r in narrow) == [
        (112001,),
        (112001,),
        (200000,),
        (200000,),
    ]
    store = EnglishStore(load_whole_store(tmp_path / "narrow").cells)
    before = dict(store.cells)
    assert plan_generation(articles, store)["articles"] == 0
    replayed = run_agreement(
        articles,
        store,
        adapter=ScriptedTranslator([]),
        journal=tmp_path / "wide" / "generated",
        body_slots=100,
        headwords=100,
    )
    assert all(result.values == {} and not result.receipts for result in replayed)
    assert EnglishStore(load_whole_store(tmp_path / "narrow").cells).cells == before
    assert not list((tmp_path / "wide" / "generated" / "audit").glob("*.json"))
    assert plan_generation(articles, store)["articles"] == 0


def test_editorial_order_change_invalidates_headword_without_rekeying_body(tmp_path):
    raw = json.loads(Path("tests/testdata/generation/sources/1203.json").read_text())
    built = build_packet(raw, lambda aid: None, definition_order=[])
    rows = [
        {"meaning_id": path, "description": "Historical measure", "equivalent": None}
        for path in built.headwords[0].meaning_ids
    ]
    response = {"slots": [{"id": built.headwords[0].id, "en": rows, "reason": None}]}
    from tests.workflow.support import ScriptedJudge, generate
    from tests.workflow.test_pair_generation import make_verdict

    generate(
        [built],
        "headword",
        translators=tuple(ScriptedTranslator([response]) for _ in range(2)),
        judge=ScriptedJudge([make_verdict]),
        journal=tmp_path / "generated",
    )
    store = EnglishStore(load_whole_store(tmp_path).cells)
    reversed_order = [4, 2, 3]
    changed = build_packet(raw, lambda aid: None, definition_order=reversed_order)
    assert changed.headwords[0].meaning_ids != built.headwords[0].meaning_ids
    eligible = build_article_view(raw, store, lambda aid: None, definition_order=reversed_order)
    assert (
        translation_status(eligible.get_value(Occurrence(*json.loads(built.headwords[0].id))))
        == "stale"
    )
    assert [s.id for s in changed.slots] == [s.id for s in built.slots]


def test_journal_retains_raw_request_and_response_hashes(tmp_path):
    from norsk_lexicon.formats.json import hash_text

    generate_agreement(
        [packet()], "body", ScriptedTranslator([reply(GOOD)]), journal=tmp_path / "generated"
    )
    call = json.loads(next((tmp_path / "generated" / "calls").glob("*.json")).read_text())
    assert hash_text(call["raw_request"]) == call["receipt"]["request_hash"]
    assert hash_text(call["raw_response"]) == call["receipt"]["response_hash"]
    result = json.loads(next((tmp_path / "generated" / "audit").glob("*.json")).read_text())
    assert all(
        value["receipt_indices"] == ({} if value["kind"] == "deterministic" else {"A": 0, "B": 1})
        for value in result["values"].values()
    )


def test_approved_qualifier_slot_rejects_different_label():
    from norsk_lexicon.domain.english.validation import validate_body

    with pytest.raises(ValueError, match="approved"):
        validate_body(packet().slots[1], "in chemistry:", None)


def test_changed_standalone_context_changes_body_receipts():
    raw = json.loads(Path("tests/testdata/article_model/77.source.json").read_text())
    child = boson()
    child["article_id"] = 100590
    before = build_packet(raw, lambda aid: child if aid == 100590 else None)
    child["body"]["definitions"][0]["elements"][0]["content"] += " endret"
    after = build_packet(raw, lambda aid: child if aid == 100590 else None)
    assert before.slots[0].hash != after.slots[0].hash
    assert before.headwords[0].hash == after.headwords[0].hash
    assert before.headword_json != after.headword_json


def test_source_lookup_uses_inline_child_and_standalone_precedence(tmp_path):
    from norsk_lexicon.domain.source.source import build_source_lookup

    raw = json.loads(Path("tests/testdata/article_model/77.source.json").read_text())
    write_published_source(tmp_path / "77.json", json.dumps(raw))
    lookup = build_source_lookup(tmp_path)
    assert lookup(100590)["article_id"] == 100590
    standalone = boson()
    standalone["article_id"] = 100590
    write_published_source(tmp_path / "100590.json", json.dumps(standalone))
    assert lookup(100590)["lemmas"][0]["lemma"] == "boson"


def test_resend_priority_places_c1_first(tmp_path):
    from tests.workflow.support import run_agreement

    ordinary = packet()
    raw = boson()
    raw["article_id"] = 200000
    selected = build_packet(raw, lambda aid: None)
    results = run_agreement(
        [ordinary, selected],
        EnglishStore({}),
        adapter=ScriptedTranslator(["invalid JSON"] * 8),
        journal=tmp_path / "generated",
        c1={200000},
        body_slots=1,
        headwords=1,
    )
    assert [result.receipts[0].batch_membership for result in results] == [
        (200000,),
        (112001,),
        (200000,),
        (112001,),
    ]


@pytest.mark.parametrize("description", [" particle", "particle ", "particle\n"])
def test_headword_rejects_descriptions_that_would_fail_export_schema(description):
    from norsk_lexicon.domain.english.validation import validate_headword

    with pytest.raises(ValueError):
        validate_headword(
            packet().headwords[0],
            [{"meaning_id": "0", "description": description, "equivalent": None}],
            None,
        )


def test_reordered_markers_keep_original_reference_identity(tmp_path, monkeypatch):
    built = packet()
    text = "in physics: compare ⟪2|fermion⟫; part of an atom, an ⟪1|elementary particle⟫ with integer spin"
    generate_agreement(
        [built], "body", ScriptedTranslator([reply(text)]), journal=tmp_path / "generated"
    )
    monkeypatch.setattr("norsk_lexicon.domain.english.view.build_packet", lambda *a, **kw: built)
    export = build_lemma(
        boson(),
        EnglishStore(load_whole_store(tmp_path).cells),
        112001,
        lookup=admit_all(lambda aid: None),
    )
    row = get_explanations(get_meanings(export)[0])[0]
    assert [
        s["reference_indices"] for s in row["english_segments"] if s["type"] == "Reference"
    ] == [
        [1],
        [0],
    ]
    for reference, expected in zip(
        row["references"], ["elementary particle", "fermion"], strict=True
    ):
        start, end = reference["english_span"]
        assert row["translation"][start:end] == expected
