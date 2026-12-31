"""Synthetic packet contracts, independent of the dictionary evidence."""

import json

import pytest

from norsk_lexicon.domain.english.validation import validate_body, validate_headword
from norsk_lexicon.domain.panel.judge import JudgeBatch, build_grouped_judge_data
from norsk_lexicon.domain.panel.packets import Slot, build_packet
from norsk_lexicon.domain.panel.policy import K_LOANWORDS
from norsk_lexicon.formats.json import canonical, digest
from tests.source_fixtures import write_published_source


def build_source(elements, *, article_id=900001):
    return {
        "article_id": article_id,
        "lemmas": [{"lemma": "oppdiktet", "paradigm_info": [{"tags": ["NOUN"]}]}],
        "body": {"definitions": [{"type_": "definition", "id": 1, "elements": elements}]},
    }


def build_explanation(text="et oppdiktet redskap", items=None):
    return {"type_": "explanation", "content": text, "items": items or []}


def build_reference():
    return {"type_": "article_ref", "article_id": 900002, "lemmas": ["fiktiv"]}


def test_headword_given_only_retained_children_expect_no_impossible_task():
    child = build_source([build_explanation()], article_id=900002)
    raw = build_source([{"type_": "sub_article", "article_id": 900002}])
    packet = build_packet(raw, lambda _: child, table=[], definition_order=[])
    assert not packet.headwords
    assert not json.loads(packet.headword_json)["slots"]


def test_headword_given_empty_explanation_expect_no_impossible_task():
    packet = build_packet(build_source([build_explanation(" ")]), lambda _: None, table=[])
    assert not packet.headwords


def test_empty_explanation_preserves_packet_hash_inputs():
    raw = build_source([build_explanation(""), build_explanation()])
    packet = build_packet(raw, lambda _: None, table=[], definition_order=[])
    assert len(packet.slots) == 1
    slot = packet.slots[0]
    assert not any(name.startswith("context:") for name, _ in slot.dependencies)
    # origin/main treats the empty explanation as an occurrence, not retained context.
    # Assert its hash inputs rather than pin a hash of unrelated policy file contents.
    expected = Slot(
        slot.id,
        "et oppdiktet redskap",
        "definition",
        dependencies=(
            ("loanwords", digest(K_LOANWORDS.read_text())),
            ("article_context", digest([["oppdiktet"], ["NOUN"]])),
        ),
    )
    assert slot.dependencies == expected.dependencies
    assert slot.hash == expected.hash
    # Headwords and articles linking here also hash this meaning context.
    for payload in (packet.json, packet.headword_json):
        assert json.loads(payload)["meanings"][0]["explanations"] == [
            "",
            "et oppdiktet redskap",
        ]


def test_headword_given_source_context_expect_same_context_as_body_and_tracked_changes():
    child = build_source([build_explanation("et annet oppdiktet redskap")], article_id=900002)
    raw = build_source(
        [
            build_explanation("$", [build_reference()]),
            {"type_": "sub_article", "article_id": 900002},
        ]
    )
    packet = build_packet(raw, lambda _: child, table=[], definition_order=[])
    head, body = json.loads(packet.headword_json), json.loads(packet.json)
    assert head["meanings"] == body["meanings"]
    assert head["target_context"][0]["target_context"][0]["definitions"] == [
        body["slots"][0]["target_context"][0]["meanings"][0]["explanations"][0]
    ]
    slot = packet.headwords[0]
    assert slot.meaning_ids == ("0",)
    assert (
        validate_headword(
            slot,
            [{"meaning_id": "0", "description": "imaginary tool", "equivalent": "widget"}],
            None,
        ).text
        == "widget"
    )
    child["body"]["definitions"][0]["elements"][0]["content"] = "et endret oppdiktet redskap"
    changed = build_packet(raw, lambda _: child, table=[], definition_order=[])
    assert changed.headwords[0].hash == slot.hash


def test_body_given_relaxed_anchor_grammar_expect_no_new_dependency():
    raw = build_source([build_explanation("det å $", [build_reference()]), build_explanation()])
    packet = build_packet(raw, lambda _: None, table=[], definition_order=[])
    assert "reference_grammar" not in dict(packet.slots[0].dependencies)
    assert "reference_grammar" not in dict(packet.slots[1].dependencies)


def test_length_given_generated_spelling_variants_expect_one_fair_reference():
    for count in range(2, 35):
        text = "⟪1|" + " / ".join("oppdiktet" + "x" * n for n in range(count)) + "⟫"
        assert validate_body(Slot("id", text, "definition"), "⟪1|tool⟫", None).text == "tool"
    with pytest.raises(ValueError, match="length"):
        validate_body(Slot("id", "lang tekst " * 100 + "⟪1|ord⟫", "definition"), "⟪1|tool⟫", None)


def test_judge_given_validated_headword_expect_verified_constraints():
    senses = [{"meaning_id": "0", "description": "a small imaginary tool", "equivalent": "widget"}]
    row = {
        "id": "id",
        "task": "headword",
        "packet": {},
        "x": {"en": senses, "reason": None},
        "y": {"en": None, "reason": "invalid"},
    }
    result = build_grouped_judge_data([JudgeBatch(900001, canonical(row))])["articles"][0]["rows"][
        0
    ]
    assert result["verified_constraints"]["x"]["description_word_counts"] == [4]
    assert result["verified_constraints"]["x"]["status"] == "passed"
    assert result["verified_constraints"]["y"]["status"] == "unavailable"


def test_reference_given_editorial_override_expect_explicit_target_precedence():
    raw = build_source([build_explanation("$", [build_reference()])])
    target = build_source([build_explanation("et rettet oppdiktet redskap")], article_id=900003)
    original = build_packet(raw, lambda _: None, table=[], definition_order=[])
    override = {
        "occurrence_id": original.slots[0].id,
        "marker": 1,
        "expected": {"article_id": 900002, "definition_id": None},
        "target": {"article_id": 900003, "definition_id": 1},
        "reviewer": "test editor",
        "reason": "synthetic pointer correction",
    }
    corrected = build_packet(
        raw,
        lambda aid: target if aid == 900003 else None,
        table=[],
        definition_order=[],
        reference_overrides=[override],
    )
    context = json.loads(corrected.json)["slots"][0]["target_context"][0]
    assert context["article_id"] == 900003
    assert context["editorial_override"] == override
    assert corrected.slots[0].hash != original.slots[0].hash
    assert corrected.headwords[0].hash != original.headwords[0].hash
    override["expected"]["article_id"] = 900004
    with pytest.raises(ValueError, match="expected target"):
        build_packet(raw, lambda _: target, table=[], reference_overrides=[override])


def test_headword_given_reference_context_expect_source_addresses_and_anchor_roles():
    raw = build_source([build_explanation("$", [build_reference()])])
    packet = build_packet(raw, lambda _: None, table=[], definition_order=[])
    context = json.loads(packet.headword_json)["target_context"][0]
    assert context["text"] == json.loads(packet.json)["slots"][0]["text"]
    assert context["meaning_id"] == "0"
    assert context["kind"] == "definition"
    assert context["position"] == 0
    assert context["reference_anchors"][0]["role"] == "english_anchor"


def test_freshness_given_no_added_context_or_english_anchor_expect_identical_slots():
    from norsk_lexicon.domain.english.view import build_fingerprint

    raw = build_source([build_explanation()])
    packet = build_packet(raw, lambda _: None, table=[], definition_order=[])
    # Changing only unused lookup data must not affect a translation task.
    changed = build_packet(raw, lambda _: build_source([]), table=[], definition_order=[])
    for before, after in zip(
        (*packet.slots, *packet.headwords), (*changed.slots, *changed.headwords), strict=True
    ):
        assert build_fingerprint(before) == build_fingerprint(after)


@pytest.mark.parametrize("rows", [{}, [None], [{"marker": 1}]])
def test_reference_given_malformed_override_file_expect_value_error(rows):
    from norsk_lexicon.domain.panel.reference_overrides import validate_reference_overrides

    with pytest.raises(ValueError, match="reference override"):
        validate_reference_overrides(rows)


def test_length_given_many_norwegian_spelling_variants_expect_verbatim_anchor_valid():
    for count in range(20, 50):
        anchor = " / ".join("oppdiktet" + "x" * n for n in range(count))
        text = "⟪1|" + anchor + "⟫"
        slot = Slot("id", text, "definition", reference_anchors=((1, "norwegian_anchor", anchor),))
        assert validate_body(slot, text, None).text == anchor


def test_headword_given_unambiguous_prose_link_expect_original_task_and_fingerprint():
    from norsk_lexicon.domain.english.view import build_fingerprint

    raw = build_source([build_explanation("et redskap med $", [build_reference()])])
    target = build_source([build_explanation()], article_id=900002)
    target["body"]["etymology"] = [
        {"type_": "etymology_language", "content": "opphav", "items": []}
    ]
    packet = build_packet(raw, lambda _: target, table=[], definition_order=[])
    head = json.loads(packet.headwords[0].text)
    assert "target_context" not in head
    assert "etymology" not in head
    target["body"]["definitions"][0]["elements"][0]["content"] = "endret redskap"
    changed = build_packet(raw, lambda _: target, table=[], definition_order=[])
    assert packet.headwords[0].text == changed.headwords[0].text
    assert build_fingerprint(packet.headwords[0]) == build_fingerprint(changed.headwords[0])


def test_headword_given_link_only_sense_expect_short_target_definition_only():
    raw = build_source([build_explanation("$", [build_reference()])])
    target = build_source(
        [build_explanation(), {"type_": "example", "quote": {"content": "eksempel", "items": []}}],
        article_id=900002,
    )
    packet = build_packet(raw, lambda _: target, table=[], definition_order=[])
    context = json.loads(packet.headword_json)["target_context"][0]["target_context"][0]
    assert context["definitions"] == ["et oppdiktet redskap"]
    assert "meanings" not in context
    assert "etymology" not in context
    assert "source_hash" not in context


def test_headword_given_homograph_in_prose_expect_addressed_short_definition(tmp_path):
    from norsk_lexicon.domain.source.source import build_source_lookup

    target = build_source([build_explanation()], article_id=900002)
    other = build_source([build_explanation("en annen betydning")], article_id=900003)
    target["lemmas"][0]["lemma"] = "fiktiv"
    other["lemmas"][0]["lemma"] = "fiktiv"
    for article in (target, other):
        write_published_source(tmp_path / f"{article['article_id']}.json", json.dumps(article))
    raw = build_source([build_explanation("et redskap med $", [build_reference()])])
    packet = build_packet(raw, build_source_lookup(tmp_path), table=[], definition_order=[])
    context = json.loads(packet.headword_json)["target_context"][0]["target_context"][0]
    assert context["article_id"] == 900002
    assert context["definitions"] == ["et oppdiktet redskap"]


def test_headword_given_addressed_link_expect_only_selected_definition_and_freshness():
    from norsk_lexicon.domain.english.view import build_fingerprint

    reference = dict(build_reference(), definition_id=2)
    raw = build_source([build_explanation("$", [reference])])
    target = build_source([build_explanation("uvedkommende betydning")], article_id=900002)
    target["body"]["definitions"].append(
        {"type_": "definition", "id": 2, "elements": [build_explanation("valgt betydning")]}
    )
    packet = build_packet(raw, lambda _: target, table=[], definition_order=[])
    linked = json.loads(packet.headword_json)["target_context"][0]["target_context"][0]
    assert linked["definitions"] == ["valgt betydning"]
    target["body"]["definitions"][0]["elements"][0]["content"] = "endret uvedkommende betydning"
    target["body"]["etymology"] = [
        {"type_": "etymology_language", "content": "opphav", "items": []}
    ]
    target["body"]["definitions"][1]["elements"].append(
        {"type_": "example", "quote": {"content": "eksempel", "items": []}}
    )
    changed = build_packet(raw, lambda _: target, table=[], definition_order=[])
    assert build_fingerprint(packet.headwords[0]) == build_fingerprint(changed.headwords[0])
    target["body"]["definitions"][1]["elements"][0]["content"] = "endret valgt betydning"
    changed = build_packet(raw, lambda _: target, table=[], definition_order=[])
    assert build_fingerprint(packet.headwords[0]) == build_fingerprint(changed.headwords[0])
    assert packet.headword_json != changed.headword_json


def test_headword_given_unambiguous_alias_expect_no_context_despite_other_homograph(tmp_path):
    from norsk_lexicon.domain.source.source import build_source_lookup

    target = build_source([build_explanation()], article_id=900002)
    target["lemmas"] = [{"lemma": "fiktiv", "hgno": 1}, {"lemma": "oppdiktet"}]
    other = build_source([build_explanation()], article_id=900003)
    for article in (target, other):
        write_published_source(tmp_path / f"{article['article_id']}.json", json.dumps(article))
    raw = build_source([build_explanation("et redskap med $", [build_reference()])])
    packet = build_packet(raw, build_source_lookup(tmp_path), table=[], definition_order=[])
    assert "target_context" not in json.loads(packet.headword_json)


def test_headword_given_oversized_target_definition_expect_batch_with_bounded_context():
    from norsk_lexicon.domain.panel.packets import group_headword_batches

    raw = build_source([build_explanation("$", [build_reference()])])
    target = build_source([build_explanation("lang forklaring " * 9000)], article_id=900002)
    packet = build_packet(raw, lambda _: target, table=[], definition_order=[])
    assert list(group_headword_batches([packet])) == [(packet,)]
    assert len(packet.headword_json) < 9000


def test_headword_given_advisory_context_expect_baseline_source_and_fingerprint():
    from dataclasses import replace

    from norsk_lexicon.domain.english.view import build_fingerprint

    raw = build_source([build_explanation("$", [build_reference()])])
    target = build_source([build_explanation()], article_id=900002)
    packet = build_packet(raw, lambda _: target, table=[], definition_order=[])
    baseline_source = {
        "article_id": 900001,
        "headword": ["oppdiktet"],
        "pos": ["NOUN"],
        "is_fixed_expression": False,
        "meanings": [
            {
                "meaning_id": "0",
                "definition_id": 1,
                "explanations": ["⟪1|fiktiv⟫"],
                "examples": [],
                "meanings": [],
            }
        ],
    }
    baseline = replace(packet.headwords[0], text=canonical(baseline_source))
    assert packet.headwords[0].text == baseline.text
    assert build_fingerprint(packet.headwords[0]) == build_fingerprint(baseline)
    assert json.loads(packet.headword_json)["target_context"]


def test_headword_given_word_form_only_homograph_expect_short_context(tmp_path):
    from norsk_lexicon.domain.source.source import build_source_lookup

    for article_id in (900002, 900003):
        target = build_source([build_explanation()], article_id=article_id)
        write_published_source(tmp_path / f"{article_id}.json", json.dumps(target))
    reference = {"type_": "article_ref", "article_id": 900002, "word_form": "oppdiktede"}
    raw = build_source([build_explanation("et redskap med $", [reference])])
    packet = build_packet(raw, build_source_lookup(tmp_path), table=[], definition_order=[])
    assert json.loads(packet.headword_json)["target_context"]


def test_headword_given_structured_homograph_without_index_expect_short_context():
    reference = dict(build_reference(), lemmas=[{"lemma": "fiktiv", "hgno": 2}])
    raw = build_source([build_explanation("et redskap med $", [reference])])
    target = build_source([build_explanation()], article_id=900002)
    packet = build_packet(raw, lambda _: target, table=[], definition_order=[])
    assert json.loads(packet.headword_json)["target_context"]
