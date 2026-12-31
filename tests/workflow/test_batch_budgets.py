"""Task budgets and dry-run reporting use independent batch memberships."""

from dataclasses import replace

import pytest

from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.panel.packets import (
    build_packet,
    group_body_batches,
    group_headword_batches,
)
from norsk_lexicon.workflow.run import plan_generation
from tests.workflow.test_generation import boson, packet


def test_plan_reports_each_task_budget_and_batch_count():
    packets = [
        build_packet({**boson(), "article_id": aid}, lambda aid: None) for aid in range(1, 31)
    ]
    plan = plan_generation(packets, EnglishStore({}))
    assert plan["batch_budgets"] == {"body_slots": 130, "headwords": 12, "max_chars": 100000}
    assert plan["batches_by_task"] == {"body": 1, "headword": 3}
    assert plan["batches"] == 4
    assert plan["calls_per_role"]["A"] == plan["calls_per_role"]["B"] == 4


@pytest.mark.parametrize(
    "group,field", [(group_body_batches, "slots"), (group_headword_batches, "headwords")]
)
def test_oversized_article_stays_alone_and_task_character_caps_are_independent(group, field):
    built = packet()
    oversized = replace(built, **{field: getattr(built, field) * 200})
    assert [len(batch) for batch in group([built, oversized, built])] == [1, 1, 1]
    other_payload = "headword_json" if field == "slots" else "json"
    built = replace(built, **{other_payload: "x" * 100001})
    assert list(group([built])) == [(built,)]


def test_regrouping_changes_new_call_identity_but_preserves_slot_fingerprints(tmp_path):
    from tests.workflow.support import ScriptedTranslator, run_agreement
    from tests.workflow.test_generation_dependencies import build_scripted_panel

    packets = [
        build_packet({**boson(), "article_id": aid}, lambda aid: None) for aid in (112001, 200000)
    ]
    fingerprints = [slot.hash for built in packets for slot in (*built.slots, *built.headwords)]
    narrow = run_agreement(
        packets,
        EnglishStore({}),
        adapter=ScriptedTranslator([build_scripted_panel] * 8),
        journal=tmp_path / "narrow",
        body_slots=1,
        headwords=1,
    )
    wide = run_agreement(
        packets,
        EnglishStore({}),
        adapter=ScriptedTranslator([build_scripted_panel] * 4),
        journal=tmp_path / "wide",
        body_slots=130,
        headwords=12,
    )
    assert len(narrow) == 4 and len(wide) == 2
    assert {r.receipts[0].batch_membership for r in narrow} == {(112001,), (200000,)}
    assert {r.receipts[0].batch_membership for r in wide} == {(112001, 200000)}
    assert {p.name for p in (tmp_path / "narrow" / "audit").glob("*.json")}.isdisjoint(
        p.name for p in (tmp_path / "wide" / "audit").glob("*.json")
    )
    assert {id_: value for r in narrow for id_, value in r.values.items()} == {
        id_: value for r in wide for id_, value in r.values.items()
    }
    assert [
        slot.hash for built in packets for slot in (*built.slots, *built.headwords)
    ] == fingerprints
