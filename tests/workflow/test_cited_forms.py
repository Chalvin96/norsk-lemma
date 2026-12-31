"""Cited grammatical examples retain source forms without freezing meaning glosses."""

from dataclasses import replace

import pytest

from norsk_lexicon.domain.english.validation import validate_body
from norsk_lexicon.domain.panel.packets import Slot
from norsk_lexicon.formats.json import canonical
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate
from tests.workflow.test_generation import packet


@pytest.mark.parametrize("quotes", [("‘", "’"), ("«", "»"), ("'", "'"), ('"', '"')])
def test_validation_given_article_98_citation_lost_expect_rejection(quotes):
    opening, closing = quotes
    source = f"{opening}skjønnhet{closing} er et abstrakt substantiv"
    slot = Slot("citation", source, "example")
    with pytest.raises(ValueError, match="cited form must remain verbatim: skjønnhet"):
        validate_body(slot, "'beauty' is an abstract noun", None)
    english = "'skjønnhet' (beauty) is an abstract noun"
    assert validate_body(slot, english, None).text == english


def test_validation_given_quoted_meaning_after_grammar_frame_expect_translation():
    slot = Slot(
        "gloss",
        "‘sigarett’ var opprinnelig et diminutiv som betydde ‘liten sigar’",
        "example",
    )
    english = "'sigarett' (cigarette) was originally a diminutive meaning 'small cigar'"
    assert validate_body(slot, english, None).text == english
    etymology = Slot("origin", "fra latin ‘liten sigar’", "definition")
    assert validate_body(etymology, "from Latin 'small cigar'", None).text


def test_validation_given_grammar_only_inside_quote_expect_no_preservation():
    slot = Slot("speech", "hun sa ‘et substantiv’", "example")
    assert validate_body(slot, "she said 'a noun'", None).text


@pytest.mark.parametrize("is_repaired", [True, False])
def test_generation_given_shared_citation_loss_expect_retry_before_agreement(is_repaired):
    built = packet()
    first = replace(
        built.slots[0],
        text="‘skjønnhet’ er et abstrakt substantiv",
        kind="example",
        qualifiers=(),
        reference_anchors=(),
    )
    built = replace(built, slots=(first,))
    bad = {"slots": [{"id": first.id, "en": "'beauty' is an abstract noun", "reason": None}]}
    good = {
        "slots": [
            {"id": first.id, "en": "'skjønnhet' (beauty) is an abstract noun", "reason": None}
        ]
    }
    payload = {"slots": [{"id": first.id, "text": first.text}]}
    built = replace(built, json=canonical(payload))
    a = ScriptedTranslator([bad, good if is_repaired else bad])
    b = ScriptedTranslator([bad, good if is_repaired else bad])
    judge = ScriptedJudge([])
    result = generate([built], "body", translators=(a, b), judge=judge)
    for adapter in (a, b):
        assert len(adapter.calls) == 2
        assert adapter.calls[1]["only"] == {"1.1"}
        assert "cited form must remain verbatim: skjønnhet" in adapter.calls[1]["errors"]["1.1"]
    assert result.decisions[first.id]["kind"] == ("agreed" if is_repaired else "pending")
    assert result.values[first.id].text == (good["slots"][0]["en"] if is_repaired else None)
    assert judge.calls == []


@pytest.mark.parametrize("changed", ["Skjønnhet", "skjønnhet".replace("ø", "o")])
def test_validation_given_changed_cited_spelling_expect_rejection(changed):
    slot = Slot("citation", "‘skjønnhet’ er et abstrakt substantiv", "example")
    with pytest.raises(ValueError, match="cited form must remain verbatim"):
        validate_body(slot, f"'{changed}' (beauty) is an abstract noun", None)


def test_validation_given_cited_marker_anchor_expect_rendered_source_preserved():
    slot = Slot("citation", "‘⟪1|skjønnhet⟫’ er et abstrakt substantiv", "example")
    english = "'skjønnhet' (⟪1|beauty⟫) is an abstract noun"
    value = validate_body(slot, english, None)
    assert value.text == "'skjønnhet' (beauty) is an abstract noun"
    assert value.text[slice(*value.spans[0])] == "beauty"


def test_store_given_receipt_without_citation_policy_expect_stale_example(tmp_path):
    import json

    from norsk_lexicon.domain.english.occurrences import Occurrence
    from norsk_lexicon.domain.english.view import is_current
    from norsk_lexicon.domain.panel.packets import build_packet
    from norsk_lexicon.workspace.english_store import load_whole_store
    from tests.workflow.test_generation import boson

    raw = boson()
    raw["body"]["definitions"][0]["elements"].append(
        {
            "type_": "example",
            "quote": {"content": "‘skjønnhet’ er et abstrakt substantiv", "items": []},
            "explanation": {"content": "", "items": []},
        }
    )
    built = build_packet(raw, lambda aid: None)
    current = next(slot for slot in built.slots if slot.kind == "example")
    previous = replace(
        current,
        dependencies=tuple(pair for pair in current.dependencies if pair[0] != "cited_forms"),
    )
    built = replace(built, slots=(previous,))
    response = {
        "slots": [
            {"id": current.id, "en": "'skjønnhet' (beauty) is an abstract noun", "reason": None}
        ]
    }
    generate(
        [built],
        "body",
        translators=(ScriptedTranslator([response]), ScriptedTranslator([response])),
        judge=ScriptedJudge([]),
        journal=tmp_path / "generated",
    )
    value = load_whole_store(tmp_path).cells[Occurrence(*json.loads(current.id))]
    assert is_current(value, previous)
    assert not is_current(value, current)
