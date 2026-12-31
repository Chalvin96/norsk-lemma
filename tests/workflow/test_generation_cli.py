"""CLI generation plans and persistence use the same occurrence store as export."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import norsk_lexicon.cli.arguments as arguments_module
import norsk_lexicon.cli.commands.build as build_module
import norsk_lexicon.cli.commands.generate as generate_module
import norsk_lexicon.cli.main as cli
from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.formats.paths import K_REPO_ROOT
from norsk_lexicon.workspace.english_store import load_whole_store, write_store
from tests.workflow.support import ScriptedTranslator, build_call_trace
from tests.workflow.test_pair_generation import make_verdict

FIXTURES = Path(__file__).resolve().parents[1] / "testdata/generation"


def test_generate_dry_run_dispatch_makes_no_calls_or_writes(tmp_path, monkeypatch, capsys):
    ids = tmp_path / "ids.json"
    ids.write_text(json.dumps([112001, 28931, 26]))
    store = tmp_path / "english"

    def unexpected_call(*args, **kwargs):
        pytest.fail("dry-run called the translator")

    monkeypatch.setattr(
        "norsk_lexicon.clients.llm.pi.transport.PiTranslator.request", unexpected_call
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "lexicon",
            "generate",
            "--articles-dir",
            str(FIXTURES / "sources"),
            "--store",
            str(store),
            "--article-ids-file",
            str(ids),
            "--dry-run",
        ],
    )
    cli.main()
    plan = json.loads(capsys.readouterr().out)
    assert plan["articles"] == 3
    assert plan["batches"] == 2
    assert plan["batches_by_task"] == {"body": 1, "headword": 1}
    assert plan["batch_budgets"] == {"body_slots": 130, "headwords": 12, "max_chars": 100000}
    assert plan["calls_per_role"]["A"] == plan["calls_per_role"]["B"] == 2
    assert plan["calls_per_role"]["judge"]["minimum"] == 0
    assert not store.exists()


def test_generate_saves_scripted_results_for_store_loading(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("norsk_lexicon.domain.panel.packets.K_TABLE", FIXTURES / "qualifiers.json")
    fixture = json.loads((FIXTURES / "1203.json").read_text())
    adapter = ScriptedTranslator([fixture["response"], fixture["headword_response"]])
    other = ScriptedTranslator([fixture["response"], fixture["headword_response"]])
    from norsk_lexicon.domain.panel.packets import build_packet
    from norsk_lexicon.domain.source.source import build_source_lookup
    from tests.workflow.support import prepare_translator

    lookup = build_source_lookup(FIXTURES / "sources")
    batch = [build_packet(lookup(1203), lookup)]
    prepare_translator(adapter, batch, "body")
    prepare_translator(other, batch, "body")
    judge = ScriptedTranslator(
        [lambda prompt: json.dumps(make_verdict(build_call_trace(prompt)["rows"]))]
    )
    adapters = iter((adapter, other, judge))
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.generate.build_translator",
        lambda *args: next(adapters),
    )
    ids = tmp_path / "ids.json"
    ids.write_text("[1203]")
    store = tmp_path / "english"
    args = arguments_module.build_parser().parse_args(
        [
            "generate",
            "--workers",
            "1",
            "--articles-dir",
            str(FIXTURES / "sources"),
            "--store",
            str(store),
            "--article-ids-file",
            str(ids),
        ]
    )
    generate_module.cmd_generate(args)
    assert json.loads(capsys.readouterr().out) == {"tasks": 2}
    assert len(adapter.calls) == 2
    assert len(judge.calls) == 1
    assert load_whole_store(store).cells
    assert all(value.provenance == "generated" for value in load_whole_store(store).cells.values())


def test_whole_store_loads_all_frozen_shards(tmp_path):
    cells = {
        Occurrence("ordbokene", aid, "rev", "definition", "0", 0): English(
            f"meaning {aid}", "editorial"
        )
        for aid in (1, 2, 128)
    }
    write_store(tmp_path / "english", cells)
    assert load_whole_store(tmp_path / "english").cells == cells


def test_module_entrypoint_dispatches_generate(tmp_path):
    ids = tmp_path / "ids.json"
    ids.write_text("[112001, 28931, 26]")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "norsk_lexicon.cli.main",
            "generate",
            "--articles-dir",
            str(FIXTURES / "sources"),
            "--store",
            str(tmp_path / "english"),
            "--article-ids-file",
            str(ids),
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        cwd=K_REPO_ROOT / "scripts",
    )
    assert result.returncode == 0, result.stderr
    plan = json.loads(result.stdout)
    assert plan["articles"] == 3
    assert plan["calls_per_role"]["A"] == plan["calls_per_role"]["B"] == 2


def test_build_runs_fetch_pronounce_export_in_order(monkeypatch):
    stages = []
    for name in ("cmd_fetch", "cmd_pronounce", "run_export"):
        monkeypatch.setattr(build_module, name, lambda args, name=name: stages.append(name))
    build_module.cmd_build(arguments_module.build_parser().parse_args(["build"]))
    assert stages == ["cmd_fetch", "cmd_pronounce", "run_export"]


def test_llm_error_str_with_and_without_detail():
    from norsk_lexicon.clients.llm.base import TranslatorError

    assert str(TranslatorError("http_404")) == "http_404"
    assert str(TranslatorError("http_404", "nope")) == "http_404: nope"
    assert TranslatorError("provider_quota", "limit").code == "provider_quota"


def test_generate_panel_given_no_overrides_expect_committed_roles():
    from norsk_lexicon.cli.panel_options import build_panel_options
    from norsk_lexicon.domain.panel.roles import load_roles

    args = arguments_module.build_parser().parse_args(
        ["generate", "--article-ids-file", "ids.json"]
    )
    assert build_panel_options(args) == load_roles()


def test_headword_policy_bump_regenerates_completed_job(tmp_path, monkeypatch, capsys):
    from norsk_lexicon.domain.english.view import is_translation_needed
    from norsk_lexicon.domain.panel import policy
    from norsk_lexicon.domain.panel.packets import build_packet
    from norsk_lexicon.domain.source.source import build_source_lookup

    monkeypatch.setattr("norsk_lexicon.domain.panel.packets.K_TABLE", FIXTURES / "qualifiers.json")
    fixture = json.loads((FIXTURES / "1203.json").read_text())
    lookup = build_source_lookup(FIXTURES / "sources")
    packet = build_packet(lookup(1203), lookup)
    ids = tmp_path / "ids.json"
    ids.write_text("[1203]")
    store = tmp_path / "english"
    args = arguments_module.build_parser().parse_args(
        [
            "generate",
            "--workers",
            "1",
            "--articles-dir",
            str(FIXTURES / "sources"),
            "--store",
            str(store),
            "--article-ids-file",
            str(ids),
        ]
    )

    def run(headword_only=False):
        return _run_policy_bump_generation(
            args, packet, fixture, monkeypatch, capsys, headword_only
        )

    run()
    monkeypatch.setattr(policy, "K_HEADWORD_PROMPT_VERSION", "next")
    args.dry_run = True
    plan, _ = run()
    assert plan["batches_by_task"] == {"body": 0, "headword": 0}
    args.regenerate_stale = True
    plan, _ = run()
    assert plan["batches_by_task"] == {"body": 0, "headword": 1}
    assert plan["calls_per_role"]["A"] == plan["calls_per_role"]["B"] == 1
    args.dry_run = False
    _, calls = run(headword_only=True)
    assert calls == 2
    cells = load_whole_store(store).cells
    assert all(
        not is_translation_needed(
            cells.get(Occurrence(*json.loads(slot.id))), slot, regenerate_stale=True
        )
        for slot in packet.headwords
    )


def test_dry_run_counts_new_and_replayed_translator_calls(tmp_path, monkeypatch, capsys):
    from tests.source_fixtures import write_published_source
    from tests.workflow.test_generation import boson

    source = tmp_path / "sources"
    source.mkdir()
    raw = boson()
    raw["body"] = {
        "definitions": [
            {
                "type_": "definition",
                "elements": [{"type_": "explanation", "content": "væske", "items": []}],
            }
        ]
    }
    write_published_source(source / "112001.json", json.dumps(raw))
    ids = tmp_path / "ids.json"
    ids.write_text("[112001]")
    args = arguments_module.build_parser().parse_args(
        [
            "generate",
            "--workers",
            "1",
            "--articles-dir",
            str(source),
            "--store",
            str(tmp_path / "english"),
            "--article-ids-file",
            str(ids),
        ]
    )

    def respond(prompt):
        packets = json.loads(prompt.split("\nPackets: ")[1].split("\nErrors: ")[0])
        return json.dumps(
            {
                "slots": [
                    {
                        "id": slot["id"],
                        "en": (
                            [
                                {
                                    "meaning_id": "0",
                                    "description": "Integer spin particle",
                                    "equivalent": "boson",
                                }
                            ]
                            if "meaning_ids" in slot
                            else "liquid"
                        ),
                        "reason": None,
                    }
                    for packet in packets
                    for slot in packet["slots"]
                ]
            }
        )

    def adapters(interrupt=False):
        a = ScriptedTranslator([respond] * 4)
        b = ScriptedTranslator([RuntimeError("interrupted")] if interrupt else [respond] * 4)
        judge = ScriptedTranslator(
            [lambda p: json.dumps(make_verdict(build_call_trace(p)["rows"]))] * 4
        )
        selected = iter((a, b, judge))
        monkeypatch.setattr(
            "norsk_lexicon.application.operations.generate.build_translator",
            lambda *unused: next(selected),
        )
        return a, b, judge

    a, _, _ = adapters(interrupt=True)
    with pytest.raises(RuntimeError, match="interrupted"):
        generate_module.cmd_generate(args)
    assert len(a.calls) == 1
    args.dry_run = True
    adapters()
    generate_module.cmd_generate(args)
    plan = json.loads(capsys.readouterr().out)
    args.dry_run = False
    a, b, judge = adapters()
    generate_module.cmd_generate(args)
    capsys.readouterr()
    assert len(a.calls) == 1 and len(b.calls) == 2
    assert plan["calls_per_role"]["A"] == len(a.calls)
    assert plan["calls_per_role"]["B"] == len(b.calls)
    assert plan["replayed_calls_per_role"] == {"A": 1, "B": 0}
    assert len(judge.calls) <= plan["calls_per_role"]["judge"]["up_to"]


def test_dry_run_counts_snapshot_translator_calls(tmp_path, monkeypatch, capsys):
    from tests.schema7.test_snapshot_english import article
    from tests.source_fixtures import write_published_source

    source = tmp_path / "sources"
    source.mkdir()
    child = article(2, [{"type_": "explanation", "content": "ny"}])
    local = article(2, [{"type_": "explanation", "content": "gammel"}])
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    for raw in (parent, child):
        write_published_source(source / f"{raw['article_id']}.json", json.dumps(raw))
    ids = tmp_path / "ids.json"
    ids.write_text("[1]")
    args = arguments_module.build_parser().parse_args(
        [
            "generate",
            "--workers",
            "1",
            "--articles-dir",
            str(source),
            "--store",
            str(tmp_path / "english"),
            "--article-ids-file",
            str(ids),
            "--dry-run",
        ]
    )

    def respond(prompt):
        packets = json.loads(prompt.split("\nPackets: ")[1].split("\nErrors: ")[0])
        return json.dumps(
            {
                "slots": [
                    {"id": slot["id"], "en": "old", "reason": None}
                    for packet in packets
                    for slot in packet["slots"]
                ]
            }
        )

    def adapters():
        a, b = ScriptedTranslator([respond] * 4), ScriptedTranslator([respond] * 4)
        judge = ScriptedTranslator(
            [lambda p: json.dumps(make_verdict(build_call_trace(p)["rows"]))] * 4
        )
        selected = iter((a, b, judge))
        monkeypatch.setattr(
            "norsk_lexicon.application.operations.generate.build_translator",
            lambda *unused: next(selected),
        )
        return a, b

    adapters()
    generate_module.cmd_generate(args)
    plan = json.loads(capsys.readouterr().out)
    assert plan["calls_per_role"]["A"] == plan["calls_per_role"]["B"] == 1
    args.dry_run = False
    a, b = adapters()
    generate_module.cmd_generate(args)
    assert plan["calls_per_role"]["A"] == len(a.calls)
    assert plan["calls_per_role"]["B"] == len(b.calls)


def _run_policy_bump_generation(args, packet, fixture, monkeypatch, capsys, headword_only=False):
    from tests.workflow.support import prepare_translator

    responses = (
        [fixture["headword_response"]]
        if headword_only
        else [fixture["response"], fixture["headword_response"]]
    )
    adapters = [ScriptedTranslator(responses) for _ in range(2)]
    for adapter in adapters:
        prepare_translator(adapter, [packet], "body")
    judge = ScriptedTranslator(
        [lambda p: json.dumps(make_verdict(build_call_trace(p)["rows"]))] * 4
    )
    selected = iter((*adapters, judge))
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.generate.build_translator",
        lambda *unused: next(selected),
    )
    generate_module.cmd_generate(args)
    result = json.loads(capsys.readouterr().out)
    return result, sum(len(adapter.calls) for adapter in adapters)
