import json
from dataclasses import replace

from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.domain.english.view import is_current, is_translation_needed
from norsk_lexicon.workspace.english_store import load_whole_store, write_store
from tests.workflow.support import ScriptedTranslator, generate_agreement
from tests.workflow.test_generation import GOOD, packet, reply


def test_store_rejects_retired_legacy_provenance(tmp_path):
    import pytest

    from norsk_lexicon.domain.source.errors import SourceMarkupError

    key = Occurrence("ordbokene", 42, "r", "headword", "lemmas", 0)
    write_store(tmp_path, {key: English("word", "editorial")})
    shard = tmp_path / "2a.jsonl"
    rows = [json.loads(shard.read_text())]
    rows[0][7] = "legacy-unreviewed"
    shard.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    with pytest.raises(SourceMarkupError, match="invalid English store value"):
        load_whole_store(tmp_path)


def test_generation_given_existing_shards_expect_compact_replacement_and_local_audit(tmp_path):
    slot = packet().slots[0]
    key = Occurrence(*json.loads(slot.id))
    write_store(tmp_path, {key: English("legacy", "editorial")})
    generate_agreement(
        [packet()], "body", ScriptedTranslator([reply(GOOD)]), journal=tmp_path / "generated"
    )
    value = load_whole_store(tmp_path).cells[key]
    assert value.text != "legacy"
    assert is_current(value, slot)
    assert not is_translation_needed(value, slot)
    assert not is_current(value, replace(slot, dependencies=(("changed", "hash"),)))
    assert not (tmp_path / "generated/results").exists()
    audit = list((tmp_path / "generated/audit").glob("*.json"))
    assert len(audit) == 1
    assert json.loads(audit[0].read_text())["candidates"]
    rows = [
        json.loads(line)
        for line in (tmp_path / f"{key.article_id % 128:02x}.jsonl").read_text().splitlines()
    ]
    encoded = json.dumps(rows)
    for forbidden in ("dependencies", "candidates", "receipt_indices", "judgment", "request_hash"):
        assert forbidden not in encoded
    before = {p.name: p.read_bytes() for p in tmp_path.glob("*.jsonl")}
    empty = ScriptedTranslator([])
    generate_agreement([packet()], "body", empty, journal=tmp_path / "generated")
    assert not empty.calls
    assert before == {p.name: p.read_bytes() for p in tmp_path.glob("*.jsonl")}


def test_store_given_missing_audit_expect_same_exportable_decision(tmp_path):
    generate_agreement(
        [packet()], "body", ScriptedTranslator([reply(GOOD)]), journal=tmp_path / "generated"
    )
    before = load_whole_store(tmp_path)
    assert list((tmp_path / "generated/audit").glob("*.json"))
    for p in (tmp_path / "generated/audit").glob("*.json"):
        p.unlink()
    assert load_whole_store(tmp_path).cells == before.cells


def test_replay_given_newer_current_decision_expect_no_old_model_overwrite(tmp_path):
    from norsk_lexicon.domain.panel.roles import RoleSettings
    from tests.workflow.support import generate

    built = packet()
    generate_agreement(
        [built], "body", ScriptedTranslator([reply(GOOD)]), journal=tmp_path / "generated"
    )
    newer = ScriptedTranslator(
        [reply(GOOD.replace("part of", "portion of"))],
        settings=RoleSettings("pi", "openai-codex/newer", "low", retries=0),
    )
    generate(
        [built],
        "body",
        translators=(
            newer,
            ScriptedTranslator(
                [reply(GOOD.replace("part of", "portion of"))], settings=newer.settings
            ),
        ),
        judge=ScriptedTranslator([]),
        journal=tmp_path / "generated",
    )
    before = load_whole_store(tmp_path).cells
    empty = ScriptedTranslator([])
    generate_agreement(
        [built], "body", empty, store=load_whole_store(tmp_path), journal=tmp_path / "generated"
    )
    assert load_whole_store(tmp_path).cells == before
    assert not empty.calls


def test_view_given_generated_text_without_fingerprint_expect_pending():
    from norsk_lexicon.domain.english.store import EnglishStore
    from norsk_lexicon.domain.english.view import build_article_view
    from tests.workflow.test_generation import boson

    key = Occurrence(*json.loads(packet().slots[0].id))
    view = build_article_view(
        boson(), EnglishStore({key: English("unverified", "generated")}), lambda aid: None
    )
    assert view.get_value(key).text is not None


def test_replay_given_saved_audit_before_merge_crash_expect_new_decision_recovered(
    tmp_path, monkeypatch
):
    import pytest

    import norsk_lexicon.workflow.run as workflow
    from norsk_lexicon.domain.panel.roles import RoleSettings
    from tests.workflow.support import generate

    built = packet()
    generate_agreement(
        [built], "body", ScriptedTranslator([reply(GOOD)]), journal=tmp_path / "generated"
    )
    settings = RoleSettings("pi", "openai-codex/newer", "low", retries=0)
    merge = workflow.merge_audit_decisions

    def crash(*args, **kwargs):
        raise RuntimeError("merge crash")

    monkeypatch.setattr(workflow, "merge_audit_decisions", crash)
    with pytest.raises(RuntimeError, match="merge crash"):
        generate(
            [built],
            "body",
            translators=tuple(
                ScriptedTranslator(
                    [reply(GOOD.replace("part of", "portion of"))], settings=settings
                )
                for _ in range(2)
            ),
            judge=ScriptedTranslator([]),
            journal=tmp_path / "generated",
        )
    monkeypatch.setattr(workflow, "merge_audit_decisions", merge)
    empty = ScriptedTranslator([], settings=settings)
    result = generate(
        [built],
        "body",
        translators=(empty, empty),
        judge=ScriptedTranslator([]),
        journal=tmp_path / "generated",
    )
    key = Occurrence(*json.loads(built.slots[0].id))
    assert load_whole_store(tmp_path).cells[key].text == result.values[built.slots[0].id].text
    assert "portion of" in load_whole_store(tmp_path).cells[key].text
    assert empty.calls == []


def test_prune_articles_removes_cells_including_an_entire_shard(tmp_path):
    from norsk_lexicon.domain.english.occurrences import Occurrence
    from norsk_lexicon.domain.english.store import English
    from norsk_lexicon.workspace.english_store import load_whole_store, prune_articles, write_store

    cells = {
        Occurrence("ordbokene", 1, "r", "headword", "lemmas", 0): English("one", "editorial"),
        Occurrence("ordbokene", 2, "r", "headword", "lemmas", 0): English("two", "generated"),
        Occurrence("editorial", 2, "r", "headword", "lemmas", 0): English("ours", "editorial"),
    }
    write_store(tmp_path, cells)
    assert prune_articles(tmp_path, "ordbokene", {1}) == 1
    assert set(load_whole_store(tmp_path).cells) == {
        k for k in cells if k.namespace != "ordbokene" or k.article_id == 1
    }
    assert prune_articles(tmp_path, "ordbokene", {1}) == 0


def test_merge_store_under_two_journal_locks_keeps_both_rows(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, current_thread

    from norsk_lexicon.workspace import english_store
    from norsk_lexicon.workspace.journal import hold_run_lock

    root = tmp_path / "english"
    write_store(root, {})
    phase_key = Occurrence("ordbokene", 256, 1, "headword", "lemmas", 0)
    generate_key = Occurrence("ordbokene", 128, 1, "definition", "0", 0)
    loaded, release = Event(), Event()
    real_write = english_store._write_shards

    def delayed_write(root, cells, shards):
        if current_thread().name.startswith("phase"):
            loaded.set()
            assert release.wait(5)
        real_write(root, cells, shards)

    def merge(journal, key):
        with hold_run_lock(journal):
            english_store.merge_store(root, {key: English("value", "editorial")})

    monkeypatch.setattr(english_store, "_write_shards", delayed_write)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="phase") as pool:
        phase = pool.submit(merge, tmp_path / "phase-journal", phase_key)
        assert loaded.wait(5)
        with ThreadPoolExecutor(max_workers=1) as other:
            generate = other.submit(merge, root / "generated", generate_key)
            try:
                generate.result(timeout=0.5)
            except TimeoutError:
                pass
            finally:
                release.set()
            generate.result(timeout=5)
        phase.result(timeout=5)
    assert set(load_whole_store(root).cells) == {phase_key, generate_key}
