"""Worked source packets, scripted replies and English renderings from six articles."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.application.operations.export.faithful import verify_norwegian
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.panel.qualifiers import K_TABLE
from norsk_lexicon.domain.source.source import build_source_lookup
from norsk_lexicon.formats.json import check_schema
from norsk_lexicon.workspace.english_store import load_whole_store
from tests.schema7.assertions import get_explanations, get_meanings
from tests.source_fixtures import admit_all
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate, generate_agreement
from tests.workflow.test_pair_generation import make_verdict

FIXTURES = Path(__file__).resolve().parents[1] / "testdata/generation"


@pytest.mark.parametrize("article_id", [112001, 28931, 26, 42755, 19849, 1203])
def test_worked_packet_response_and_export(article_id, tmp_path, monkeypatch):
    fixture = json.loads((FIXTURES / f"{article_id}.json").read_text())
    table = json.loads(K_TABLE.read_text())
    approved = json.loads((FIXTURES / "qualifiers.json").read_text())
    for row in table:
        match = next((r for r in approved if r["phrase"] == row["phrase"]), None)
        if match:
            row["english"] = match["english"]
    lookup = build_source_lookup(FIXTURES / "sources")
    raw = lookup(article_id)
    packet = build_packet(raw, lookup, table=table)
    assert json.loads(packet.json) == fixture["packet"]
    result = generate_agreement(
        [packet], "body", ScriptedTranslator([fixture["response"]]), journal=tmp_path / "generated"
    )
    actual = json.loads(json.dumps({k: asdict(v) for k, v in result.values.items()}))
    if article_id == 26:
        for id_, expected in fixture["rendered"].items():
            if expected["text"] is None:
                assert actual[id_]["text"] is None
                assert "target conflict" in actual[id_]["reason"]
            else:
                assert actual[id_] == expected
    else:
        assert actual == fixture["rendered"]
    monkeypatch.setattr("norsk_lexicon.domain.english.view.build_packet", lambda *a, **kw: packet)
    exported = build_lemma(raw, load_whole_store(tmp_path), article_id, lookup=admit_all(lookup))
    from norsk_lexicon.resources import load_resource_json

    check_schema(exported, load_resource_json("schemas/export.schema.json"))
    verify_norwegian(raw, exported)
    if article_id == 26:
        pending = get_explanations(get_meanings(get_meanings(exported)[0])[0])[0]
        assert pending["translation"] is None
        assert "target conflict" in pending["translation_reason"]
    if article_id == 28931:
        assert "social classes" in result.values[packet.slots[0].id].text
    if article_id == 1203:
        heads = generate(
            [packet],
            "headword",
            translators=tuple(ScriptedTranslator([fixture["headword_response"]]) for _ in range(2)),
            judge=ScriptedJudge([make_verdict]),
        )
        assert all(row["kind"] == "judged" for row in heads.decisions.values())
        value = next(iter(heads.values.values()))
        assert json.loads(value.headword)["gloss"] == [
            "Historical grain measure",
            "Historical volume measure",
            "Historical county subdivision",
        ]
        assert (
            json.loads(json.dumps({k: asdict(v) for k, v in heads.values.items()}))
            == fixture["headword_rendered"]
        )
