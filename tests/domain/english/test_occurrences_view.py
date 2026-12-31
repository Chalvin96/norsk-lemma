"""Contracts for occurrence enumeration and resolved article English."""

import json

import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.english.validation import validate_body
from norsk_lexicon.domain.panel.packets import Slot, build_packet
from tests.schema7.assertions import get_explanations, get_meanings
from tests.source_fixtures import admit_all


def test_empty_source_given_export_and_packet_expect_preserved_source_without_slot():
    from norsk_lexicon.domain.english.occurrences import collect_article_occurrences

    raw = {
        "article_id": 42,
        "lemmas": [{"lemma": "ord"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 1,
                    "elements": [
                        {"type_": "explanation", "content": "", "items": []},
                        {"type_": "explanation", "content": " ", "items": []},
                    ],
                }
            ]
        },
    }
    occurrences = collect_article_occurrences(raw)
    assert [(o.key.kind, o.key.position, o.text) for o in occurrences.items] == [
        ("headword", 0, "ord"),
    ]
    packet = build_packet(raw, lambda aid: None)
    assert not packet.slots
    payload = build_lemma(raw, EnglishStore({}), 42, lookup=admit_all(lambda aid: None))
    rows = get_explanations(get_meanings(payload)[0])
    assert rows[0]["text"] == ""
    assert "translation" not in rows[0]
    assert "occurrence_id" not in rows[0]
    assert payload["definitions"][0]["elements"][0]["path"] == "0/0"


def test_qualifiers_given_two_labels_expect_approved_english_in_source_order():
    slot = Slot(
        "id",
        "i fysikk: i kjemi: stoff",
        "definition",
        qualifiers=(("i fysikk:", "in physics:"), ("i kjemi:", "in chemistry:")),
    )
    text = "in physics: in chemistry: substance"
    assert validate_body(slot, text, None).text == text
    with pytest.raises(ValueError, match="qualifier"):
        validate_body(slot, "in chemistry: in physics: substance", None)


@pytest.mark.parametrize(
    "text",
    ["in physics: in chemistry: see ⟪1|substance⟫", "see ⟪1|substance⟫; in physics: in chemistry:"],
)
def test_export_given_two_qualifiers_and_reference_expect_lossless_segments(text, tmp_path):
    from norsk_lexicon.domain.english.occurrences import (
        ArticleOccurrence,
        ArticleOccurrences,
        Occurrence,
    )
    from norsk_lexicon.domain.english.rendering import export_text
    from norsk_lexicon.domain.english.view import ArticleView
    from norsk_lexicon.domain.panel.packets import Packet
    from norsk_lexicon.domain.source.model import Prose, Reference
    from norsk_lexicon.workspace.english_store import load_whole_store
    from tests.workflow.support import ScriptedTranslator, generate_agreement

    key = Occurrence("ordbokene", 1, "revision", "definition", "0", 0)
    slot = Slot(
        key.id,
        "i fysikk: i kjemi: se ⟪1|stoff⟫",
        "definition",
        qualifiers=(("i fysikk:", "in physics:"), ("i kjemi:", "in chemistry:")),
    )
    packet = Packet(
        1, json.dumps({"slots": [{"id": key.id, "text": slot.text}]}), (slot,), (), '{"slots": []}'
    )
    adapter = ScriptedTranslator([{"slots": [{"id": key.id, "en": text, "reason": None}]}])
    generate_agreement([packet], "body", adapter, journal=tmp_path / "generated")
    english = load_whole_store(tmp_path).cells[key]
    occurrence = ArticleOccurrence(key, (Prose("se "), Reference(2, None, (), None, "stoff")))
    view = ArticleView(
        ArticleOccurrences(None, ("ordbokene", 1, "revision"), (occurrence,)), {key: english}
    )
    row = export_text(occurrence, view)
    assert "".join(s["text"] for s in row["english_segments"]) == row["translation"]
    assert [s["text"] for s in row["english_segments"] if s["type"] == "Qualifier"] == [
        "in physics:",
        "in chemistry:",
    ]
