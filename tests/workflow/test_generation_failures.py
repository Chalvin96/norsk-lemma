"""Transport and persisted-record failures retain actionable diagnostics."""

import json
import subprocess

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.clients.llm.pi.transport import PiTranslator
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.workflow.run import run_generation
from norsk_lexicon.workspace.english_store import load_whole_store
from tests.workflow.support import (
    ScriptedTranslator,
    generate_agreement,
    prepare_translator,
)
from tests.workflow.test_generation import GOOD, packet, reply


def test_pi_given_timeout_expect_transport_error_with_context(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(TranslatorError, match="cli_timeout"):
        PiTranslator(RoleSettings("pi", "openai-codex/gpt-6.1-sol", "low", retries=0)).request(
            "request", {}
        )


def test_run_given_failed_body_batch_expect_stop_before_headwords(tmp_path):
    fixture = json.loads(open("tests/testdata/generation/1203.json").read())
    raw = json.loads(open("tests/testdata/generation/sources/1203.json").read())
    built = build_packet(raw, lambda aid: None)
    adapter = ScriptedTranslator(
        [
            TranslatorError("pi_timeout", "batch context"),
            TranslatorError("pi_invalid_json", "stdout context"),
            fixture["headword_response"],
        ]
    )
    other = ScriptedTranslator([])
    prepare_translator(adapter, [built], "body")
    judge = ScriptedTranslator([])
    with pytest.raises(TranslatorError, match="pi_timeout"):
        run_generation(
            [built],
            EnglishStore({}),
            translators=(adapter, other),
            judge=judge,
            journal=tmp_path / "generated",
            workers=1,
        )
    assert len(adapter.calls) == 1
    assert not other.calls
    assert not judge.calls
    assert not list((tmp_path / "generated/audit").glob("*.json"))
    assert not list((tmp_path / "generated/calls").glob("*.json"))
    assert not load_whole_store(tmp_path).cells


@pytest.mark.parametrize(
    "field,value", [(6, 42), (9, [[1]]), (10, "not JSON"), (8, {"kind": "bad"})]
)
def test_store_given_malformed_saved_value_expect_error_naming_shard(tmp_path, field, value):

    from norsk_lexicon.domain.source.errors import SourceMarkupError

    generate_agreement(
        [packet()], "body", ScriptedTranslator([reply(GOOD)]), journal=tmp_path / "generated"
    )
    shard = tmp_path / f"{112001 % 128:02x}.jsonl"
    rows = [json.loads(line) for line in shard.read_text().splitlines()]
    rows[0][field] = value
    shard.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    with pytest.raises(SourceMarkupError, match=shard.name):
        load_whole_store(tmp_path)


@pytest.mark.parametrize("malformed", ["{", '{"content": 42}', None])
def test_resume_given_malformed_saved_call_expect_error_naming_file(tmp_path, malformed):
    generate_agreement(
        [packet()], "body", ScriptedTranslator([reply(GOOD)]), journal=tmp_path / "generated"
    )
    result_path = next((tmp_path / "generated/audit").glob("*.json"))
    result_path.unlink()
    path = next((tmp_path / "generated/calls").glob("*.json"))
    if malformed is None:
        record = json.loads(path.read_text())
        record["receipt"]["batch_membership"] = "bad"
        malformed = json.dumps(record)
    path.write_text(malformed)
    with pytest.raises(ValueError, match=path.name):
        generate_agreement(
            [packet()], "body", ScriptedTranslator([]), journal=tmp_path / "generated"
        )
