"""Generated headword labels are lowercased by the rule the release gate enforces."""

import json
from pathlib import Path

from norsk_lexicon.application.operations import generate as generate_operation
from norsk_lexicon.application.operations.export.build import compose_translation
from norsk_lexicon.application.operations.release import validate_headword_descriptions
from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.panel.roles import load_roles
from norsk_lexicon.domain.source.source import build_source_lookup
from norsk_lexicon.workspace.english_store import load_whole_store, write_store
from tests.workflow.support import ScriptedTranslator, build_call_trace, prepare_translator
from tests.workflow.test_pair_generation import make_verdict

FIXTURES = Path(__file__).resolve().parents[1] / "testdata/generation"
LABELS = ("Historical grain measure", "NATO unit", "Historical county subdivision")


def run_generate(tmp_path, monkeypatch, labels, *, store_cells=None):
    monkeypatch.setattr("norsk_lexicon.domain.panel.packets.K_TABLE", FIXTURES / "qualifiers.json")
    fixture = json.loads((FIXTURES / "1203.json").read_text())
    senses = fixture["headword_response"]["slots"][0]["en"]
    headword = {
        **fixture["headword_response"],
        "slots": [
            {
                **fixture["headword_response"]["slots"][0],
                "en": [
                    {**s, "description": label} for s, label in zip(senses, labels, strict=True)
                ],
            }
        ],
    }
    adapters = [ScriptedTranslator([fixture["response"], headword]) for _ in range(2)]
    lookup = build_source_lookup(FIXTURES / "sources")
    batch = [build_packet(lookup(1203), lookup)]
    for adapter in adapters:
        prepare_translator(adapter, batch, "body")
    judge = ScriptedTranslator(
        [lambda prompt: json.dumps(make_verdict(build_call_trace(prompt)["rows"]))]
    )
    panel = iter((*adapters, judge))
    monkeypatch.setattr(generate_operation, "build_translator", lambda *args: next(panel))
    store = tmp_path / "english"
    if store_cells:
        write_store(store, store_cells)
    ids = tmp_path / "ids.json"
    ids.write_text("[1203]")
    generate_operation.generate(
        article_ids_file=ids,
        articles_dir=FIXTURES / "sources",
        store_path=store,
        panel=load_roles(),
        body_slots=130,
        headwords=12,
        max_chars=100000,
        dry_run=False,
        grade_all=False,
        workers=1,
        spend_cap=None,
    )
    return store


def stored_labels(store):
    return [
        sense["description"]
        for key, value in load_whole_store(store).cells.items()
        if key.kind == "headword" and value.headword
        for sense in json.loads(value.headword)["senses"]
    ]


def test_generate_given_capitalized_labels_expect_stored_lowercase_or_proper(tmp_path, monkeypatch):
    store = run_generate(tmp_path, monkeypatch, LABELS)
    assert stored_labels(store) == [
        "historical grain measure",
        "NATO unit",
        "historical county subdivision",
    ]


def test_generate_given_capitalized_labels_expect_gloss_text_follows_label(tmp_path, monkeypatch):
    store = run_generate(tmp_path, monkeypatch, LABELS)
    (value,) = [
        v for k, v in load_whole_store(store).cells.items() if k.kind == "headword" and v.headword
    ]
    assert value.text == "; ".join(json.loads(value.headword)["gloss"])
    assert value.text == "historical grain measure; NATO unit; historical county subdivision"


def test_generate_given_label_in_store_evidence_expect_proper_name_kept(tmp_path, monkeypatch):
    other = Occurrence("ordbokene", 5, "rev", "example", "0", 0)
    evidence = {other: English("He studied Historical Linguistics there.", "editorial")}
    store = run_generate(tmp_path, monkeypatch, LABELS, store_cells=evidence)
    assert stored_labels(store) == [
        "Historical grain measure",
        "NATO unit",
        "Historical county subdivision",
    ]


def test_generated_store_passes_release_label_gate(tmp_path, monkeypatch):
    store = run_generate(tmp_path, monkeypatch, LABELS)
    exported = tmp_path / "1203.json"
    cells = load_whole_store(store).cells
    senses = [json.loads(v.headword)["senses"] for k, v in cells.items() if k.kind == "headword"][0]
    payload = {
        "id": {"source": "ordbokene", "value": 1203},
        "lemmas": [
            {
                "headword": {
                    "senses": [
                        {
                            "meaning_id": s["meaning_id"],
                            "translation": compose_translation(s),
                        }
                        for s in senses
                    ]
                }
            }
        ],
    }
    exported.write_text(json.dumps(payload))
    validate_headword_descriptions({"1203.json": exported}, store)
