import json
from dataclasses import replace

from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.workspace.english_store import load_whole_store, merge_store
from tests.workflow.support import ScriptedTranslator, generate
from tests.workflow.test_generation import GOOD, packet, reply


def run_batch(root, store):
    return generate(
        [packet()],
        "body",
        translators=(ScriptedTranslator([reply(GOOD)]), ScriptedTranslator([reply(GOOD)])),
        judge=ScriptedTranslator([]),
        journal=root / "generated",
        store=store,
    )


def test_replay_preserves_current_store_edit(tmp_path):
    run_batch(tmp_path, load_whole_store(tmp_path))
    store = load_whole_store(tmp_path)
    key = Occurrence(*json.loads(packet().slots[0].id))
    edited = replace(store.cells[key], text=store.cells[key].text + " edited")
    merge_store(tmp_path, {key: edited})
    run_batch(tmp_path, load_whole_store(tmp_path))
    assert load_whole_store(tmp_path).cells[key] == edited


def test_replay_restores_missing_store_cell(tmp_path):
    run_batch(tmp_path, load_whole_store(tmp_path))
    cells = dict(load_whole_store(tmp_path).cells)
    key = Occurrence(*json.loads(packet().slots[0].id))
    original = cells.pop(key)
    merge_store(tmp_path, cells, replace=True)
    run_batch(tmp_path, load_whole_store(tmp_path))
    assert load_whole_store(tmp_path).cells[key] == original


def test_completed_job_generates_slot_absent_from_record(tmp_path):
    from norsk_lexicon.domain.english.view import is_translation_needed
    from norsk_lexicon.workflow.run import plan_generation

    run_batch(tmp_path, load_whole_store(tmp_path))
    audit = next((tmp_path / "generated" / "audit").glob("*.json"))
    record = json.loads(audit.read_text())
    slot = packet().slots[0]
    del record["values"][slot.id]
    for rows in record["candidates"].values():
        rows.pop(slot.id, None)
    audit.write_text(json.dumps(record))
    cells = dict(load_whole_store(tmp_path).cells)
    cells.pop(Occurrence(*json.loads(slot.id)))
    merge_store(tmp_path, cells, replace=True)
    store = load_whole_store(tmp_path)
    plan = plan_generation([packet()], store)
    a, b = ScriptedTranslator([reply(GOOD)]), ScriptedTranslator([reply(GOOD)])
    generate(
        [packet()],
        "body",
        translators=(a, b),
        judge=ScriptedTranslator([]),
        journal=tmp_path / "generated",
        store=store,
    )
    assert not is_translation_needed(
        load_whole_store(tmp_path).cells.get(Occurrence(*json.loads(slot.id))), slot
    )
    assert plan["batches_by_task"]["body"] == 1
    assert len(a.calls) == len(b.calls) == 0  # matching paid requests replay


def test_completed_job_regenerates_only_slots_with_stale_policy(tmp_path):
    from norsk_lexicon.domain.english.view import hash_freshness, is_translation_needed
    from norsk_lexicon.domain.panel.packets import build_packet
    from norsk_lexicon.domain.panel.request_format import build_slot_aliases
    from norsk_lexicon.formats.panel import K_SCHEMA_VERSION
    from tests.workflow.test_generation import boson

    raw = boson()
    raw["body"] = {
        "definitions": [
            {
                "type_": "definition",
                "elements": [{"type_": "explanation", "content": "væske", "items": []}],
            }
            for _ in range(3)
        ]
    }
    built = build_packet(raw, lambda aid: None)
    assert len(built.slots) == 3

    def respond(prompt):
        packets = json.loads(prompt.split("\nPackets: ")[1].split("\nErrors: ")[0])
        return json.dumps(
            {
                "slots": [
                    {"id": slot["id"], "en": "liquid", "reason": None}
                    for packet in packets
                    for slot in packet["slots"]
                ]
            }
        )

    def run(adapters, regenerate_stale=False):
        return generate(
            [built],
            "body",
            translators=adapters,
            judge=ScriptedTranslator([]),
            journal=tmp_path / "generated",
            store=load_whole_store(tmp_path),
            regenerate_stale=regenerate_stale,
        )

    initial = tuple(ScriptedTranslator([respond]) for _ in range(2))
    run(initial)
    assert all(len(adapter.calls) == 1 for adapter in initial)
    cells = dict(load_whole_store(tmp_path).cells)
    assert all(
        not is_translation_needed(cells[Occurrence(*json.loads(s.id))], s) for s in built.slots
    )
    current_key = Occurrence(*json.loads(built.slots[1].id))
    current = cells[current_key]
    stale = (built.slots[0], built.slots[2])
    audit = next((tmp_path / "generated" / "audit").glob("*.json"))
    record = json.loads(audit.read_text())
    for slot in stale:
        record["values"][slot.id]["prompt_version"] = "previous-policy"
        key = Occurrence(*json.loads(slot.id))
        cells[key] = replace(
            cells[key],
            fingerprint=hash_freshness(
                slot.hash, slot.dependencies, "previous-policy", K_SCHEMA_VERSION
            ),
        )
    audit.write_text(json.dumps(record))
    merge_store(tmp_path, cells, replace=True)
    assert not any(
        is_translation_needed(cells[Occurrence(*json.loads(s.id))], s) for s in built.slots
    )
    assert {
        s.id
        for s in built.slots
        if is_translation_needed(cells[Occurrence(*json.loads(s.id))], s, regenerate_stale=True)
    } == {s.id for s in stale}

    untouched = tuple(ScriptedTranslator([]) for _ in range(2))
    run(untouched)
    assert all(adapter.calls == [] for adapter in untouched)
    adapters = tuple(ScriptedTranslator([respond]) for _ in range(2))
    run(adapters, regenerate_stale=True)
    aliases = build_slot_aliases([built], "body")
    for adapter in adapters:
        assert len(adapter.calls) == 1
        assert adapter.calls[0]["only"] == {aliases[s.id] for s in stale}
        assert adapter.calls[0]["errors"] == {}
    refreshed = load_whole_store(tmp_path).cells
    assert refreshed[current_key] == current
    assert all(
        not is_translation_needed(
            refreshed[Occurrence(*json.loads(s.id))], s, regenerate_stale=True
        )
        for s in built.slots
    )
    replay = tuple(ScriptedTranslator([]) for _ in range(2))
    run(replay, regenerate_stale=True)
    assert all(adapter.calls == [] for adapter in replay)


def test_replay_recovers_newer_panel_decision_after_audit_save(tmp_path):
    journal = tmp_path / "generated"
    generate(
        [packet()],
        "body",
        translators=tuple(ScriptedTranslator([reply("bad"), reply("bad")]) for _ in range(2)),
        judge=ScriptedTranslator([]),
        journal=journal,
        store=load_whole_store(tmp_path),
    )
    before_merge = dict(load_whole_store(tmp_path).cells)
    key = Occurrence(*json.loads(packet().slots[0].id))
    assert before_merge[key].text is None
    other_panel = tuple(ScriptedTranslator([reply(GOOD)]) for _ in range(2))
    for adapter in other_panel:
        adapter.settings = replace(adapter.settings, model="openai-codex/other-panel")
    generate(
        [packet()],
        "body",
        translators=other_panel,
        judge=ScriptedTranslator([]),
        journal=journal,
        store=load_whole_store(tmp_path),
    )
    accepted = load_whole_store(tmp_path).cells[key]
    assert accepted.text is not None
    # Restore the disk state at the interruption between audit save and store merge.
    merge_store(tmp_path, before_merge, replace=True)
    run_batch(tmp_path, load_whole_store(tmp_path))
    assert load_whole_store(tmp_path).cells[key] == accepted


def test_partial_completion_does_not_promote_untouched_decisions(tmp_path):
    from norsk_lexicon.domain.english.store import EnglishStore
    from norsk_lexicon.domain.panel.packets import build_packet
    from tests.workflow.test_generation import boson

    raw = boson()
    raw["body"] = {
        "definitions": [
            {
                "type_": "definition",
                "elements": [{"type_": "explanation", "content": "væske", "items": []}],
            }
            for _ in range(2)
        ]
    }
    built = build_packet(raw, lambda aid: None)
    journal = tmp_path / "generated"

    def run(batch, adapters, store):
        return generate(
            batch,
            "body",
            translators=adapters,
            judge=ScriptedTranslator([]),
            journal=journal,
            store=store,
        )

    initial = {"slots": [{"id": s.id, "en": "liquid", "reason": None} for s in built.slots]}
    run([built], tuple(ScriptedTranslator([initial]) for _ in range(2)), EnglishStore({}))
    audit = next((journal / "audit").glob("*.json"))
    first, missing = built.slots
    corrected = {"slots": [{"id": first.id, "en": "fluid", "reason": None}]}
    other_panel = tuple(ScriptedTranslator([corrected]) for _ in range(2))
    for adapter in other_panel:
        adapter.settings = replace(adapter.settings, model="openai-codex/other-panel")
    run([replace(built, slots=(first,))], other_panel, EnglishStore({}))
    record = json.loads(audit.read_text())
    del record["values"][missing.id]
    audit.write_text(json.dumps(record))

    def clear_store():
        for shard in tmp_path.glob("*.jsonl"):
            shard.write_text("")

    clear_store()
    completion = {"slots": [{"id": missing.id, "en": "liquid", "reason": None}]}
    replay = tuple(ScriptedTranslator([completion]) for _ in range(2))
    run([built], replay, load_whole_store(tmp_path))
    calls = [len(adapter.calls) for adapter in replay]
    clear_store()
    run([built], replay, load_whole_store(tmp_path))
    assert load_whole_store(tmp_path).cells[Occurrence(*json.loads(first.id))].text == "fluid"
    assert [len(adapter.calls) for adapter in replay] == calls
