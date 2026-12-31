"""Stored English is replaced only by accepted English, whatever its origin."""

import json
from dataclasses import replace

import pytest

from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import English, EnglishStore
from norsk_lexicon.domain.english.view import build_article_view, translation_status
from norsk_lexicon.workspace.decisions import build_cells
from norsk_lexicon.workspace.english_store import load_whole_store, merge_store, write_store
from tests.workflow.support import ScriptedTranslator, generate
from tests.workflow.test_generation import GOOD, boson, packet, reply

K_OLD_FINGERPRINT = "0" * 64


def run_panel(root, response, *, attempts=1):
    return generate(
        [packet()],
        "body",
        translators=tuple(ScriptedTranslator([reply(response)] * attempts) for _ in range(2)),
        judge=ScriptedTranslator([]),
        journal=root / "generated",
        store=load_whole_store(root),
        regenerate_stale=True,
    )


def seed_stale(root, provenance):
    """Store accepted panel English whose fingerprint no longer matches its slot."""
    run_panel(root, GOOD)
    key = Occurrence(*json.loads(packet().slots[0].id))
    stale = make_stale(load_whole_store(root).cells[key], provenance)
    merge_store(root, {key: stale})
    for audit in (root / "generated/audit").glob("*.json"):
        audit.unlink()
    for call in (root / "generated/calls").rglob("*.json"):
        call.unlink()
    return key, stale


def seed_accepted_then_undecided(root):
    """Journal an accepted result under old inputs, then an undecided one under current inputs."""
    run_panel(root, GOOD)
    key = Occurrence(*json.loads(packet().slots[0].id))
    (audit,) = (root / "generated/audit").glob("*.json")
    record = json.loads(audit.read_text())
    record["values"][key.id]["packet_hash"] = "old packet"
    audit.unlink()
    audit.with_name("older-job.json").write_text(json.dumps(record))
    for call in (root / "generated/calls").rglob("*.json"):
        call.unlink()
    accepted = build_cells(record)[key]
    merge_store(root, {key: accepted})
    run_panel(root, "bad", attempts=2)
    assert load_whole_store(root).cells[key] == accepted
    return key, accepted


def write_missing(root, key):
    cells = dict(load_whole_store(root).cells)
    del cells[key]
    merge_store(root, cells, replace=True)
    for shard in root.glob("*.jsonl"):
        if not cells:
            shard.write_text("")


def make_stale(value, provenance):
    return replace(value, provenance=provenance, fingerprint=K_OLD_FINGERPRINT)


@pytest.mark.parametrize("provenance", ["generated", "editorial"])
def test_regeneration_given_undecided_panel_expect_previous_row_unchanged(tmp_path, provenance):
    key, stale = seed_stale(tmp_path, provenance)
    result = run_panel(tmp_path, "bad", attempts=2)
    assert result.values[key.id].text is None
    assert load_whole_store(tmp_path).cells[key] == stale


@pytest.mark.parametrize("provenance", ["generated", "editorial"])
def test_regeneration_given_accepted_english_expect_stale_row_replaced(tmp_path, provenance):
    key, stale = seed_stale(tmp_path, provenance)
    run_panel(tmp_path, GOOD.replace("part of", "portion of"))
    value = load_whole_store(tmp_path).cells[key]
    assert "portion of" in value.text
    assert value.provenance == "generated"
    assert value.fingerprint != stale.fingerprint


def test_replay_given_saved_undecided_result_expect_text_kept_without_calls(tmp_path):
    key, stale = seed_stale(tmp_path, "generated")
    run_panel(tmp_path, "bad", attempts=2)
    run_panel(tmp_path, "unused", attempts=0)
    assert load_whole_store(tmp_path).cells[key] == stale


def test_merge_given_missing_english_expect_pending_reason_stored(tmp_path):
    key = Occurrence(*json.loads(packet().slots[0].id))
    write_store(tmp_path, {})
    pending = English(None, "generated", K_OLD_FINGERPRINT, reason="pending: undecided")
    merge_store(tmp_path, {key: pending})
    assert load_whole_store(tmp_path).cells[key] == pending


def test_view_given_pending_row_and_older_revision_expect_older_text_carried_forward():
    key = Occurrence(*json.loads(packet().slots[0].id))
    store = EnglishStore(
        {
            key: English(None, "generated", K_OLD_FINGERPRINT, reason="pending: undecided"),
            replace(key, revision="0" * 64): English("older text", "generated", K_OLD_FINGERPRINT),
        }
    )
    value = build_article_view(boson(), store, lambda aid: None).get_value(key)
    assert value.text == "older text"
    assert translation_status(value) == "stale"


def test_replay_given_missing_row_and_later_undecided_result_expect_accepted_text_restored(
    tmp_path,
):
    key, accepted = seed_accepted_then_undecided(tmp_path)
    write_missing(tmp_path, key)
    run_panel(tmp_path, "unused", attempts=0)
    assert load_whole_store(tmp_path).cells[key] == accepted


def test_replay_given_edited_row_and_later_undecided_result_expect_edit_kept(tmp_path):
    key, accepted = seed_accepted_then_undecided(tmp_path)
    edited = replace(accepted, text=accepted.text + " edited")
    merge_store(tmp_path, {key: edited})
    run_panel(tmp_path, "unused", attempts=0)
    assert load_whole_store(tmp_path).cells[key] == edited


def test_storeless_replay_given_later_undecided_result_expect_accepted_text_restored(tmp_path):
    key, accepted = seed_accepted_then_undecided(tmp_path)
    write_missing(tmp_path, key)
    generate(
        [packet()],
        "body",
        translators=tuple(ScriptedTranslator([]) for _ in range(2)),
        judge=ScriptedTranslator([]),
        journal=tmp_path / "generated",
        store=None,
    )
    assert load_whole_store(tmp_path).cells[key] == accepted
