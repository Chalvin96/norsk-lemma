"""Fixed expressions retain an optional literal image through generation and export."""

import json

import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.english.validation import validate_headword
from norsk_lexicon.domain.panel.agreement import is_agreement
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.source.source import build_source_lookup
from norsk_lexicon.formats.json import check_schema
from norsk_lexicon.workspace.english_store import load_whole_store
from tests.source_fixtures import admit_all, write_published_source
from tests.workflow.support import ScriptedJudge, ScriptedTranslator, generate, generate_agreement
from tests.workflow.test_generation import boson


def build_expression(tmp_path):
    child = boson()
    child["lemmas"][0]["lemma"] = "eksperimentere seg fram"
    parent = boson()
    parent["article_id"] = 99
    parent["body"]["definitions"][0]["elements"].append(
        {"type_": "sub_article", "article_id": child["article_id"], "lemmas": []}
    )
    for raw in (parent, child):
        write_published_source(tmp_path / f"{raw['article_id']}.json", json.dumps(raw))
    lookup = build_source_lookup(tmp_path)
    return child, lookup, build_packet(child, lookup)


def build_english(literal="experiment oneself forward"):
    return {
        "senses": [
            {
                "meaning_id": "0",
                "description": "discover through experimentation",
                "equivalent": "trial and error",
            }
        ],
        "literal": literal,
    }


def test_packet_given_incoming_subarticle_expect_fixed_expression_on_every_slot(tmp_path):
    raw, lookup, packet = build_expression(tmp_path)
    assert json.loads(packet.json)["is_fixed_expression"] is True
    assert json.loads(packet.headword_json)["is_fixed_expression"] is True
    assert all(slot.is_fixed_expression for slot in (*packet.slots, *packet.headwords))
    ordinary = build_packet(raw, lambda aid: None)
    assert all(not slot.is_fixed_expression for slot in (*ordinary.slots, *ordinary.headwords))
    assert packet.slots[0].hash != ordinary.slots[0].hash
    assert packet.headwords[0].hash != ordinary.headwords[0].hash
    assert lookup(raw["article_id"])["body"] == raw["body"]


@pytest.mark.parametrize("literal", ["", "  ", " TRIAL   and ERROR ", "x" * 501])
def test_validation_given_invalid_literal_expect_rejection(tmp_path, literal):
    _, _, packet = build_expression(tmp_path)
    with pytest.raises(ValueError, match="literal"):
        validate_headword(packet.headwords[0], build_english(literal), None)


def test_validation_given_ordinary_article_expect_literal_not_requested(tmp_path):
    raw, _, _ = build_expression(tmp_path)
    ordinary = build_packet(raw, lambda aid: None)
    with pytest.raises(ValueError):
        validate_headword(ordinary.headwords[0], build_english(), None)


@pytest.mark.parametrize("literal", [None, "experiment oneself forward"])
def test_generation_given_literal_expect_store_replay_and_separate_export_field(tmp_path, literal):
    source = tmp_path / "source"
    source.mkdir()
    raw, lookup, packet = build_expression(source)
    english = build_english(literal)
    response = {"slots": [{"id": packet.headwords[0].id, "en": english, "reason": None}]}
    verdict = {
        "rows": [
            {
                "id": packet.headwords[0].id,
                "choice": "x",
                "severity": {"x": "correct", "y": "correct"},
                "literal": "accept",
                "reason": "Faithful image.",
            }
        ]
    }
    generate(
        [packet],
        "headword",
        translators=(ScriptedTranslator([response]), ScriptedTranslator([response])),
        judge=ScriptedJudge([verdict]),
        journal=tmp_path / "generated",
    )
    store = EnglishStore(load_whole_store(tmp_path).cells)
    exported = build_lemma(raw, store, raw["article_id"], lookup=admit_all(lookup))
    headword = exported["lemmas"][0]["headword"]
    assert headword["literal"] == literal
    assert headword["senses"] == [
        {"meaning_id": "0", "translation": "trial and error (discover through experimentation)"}
    ]
    from norsk_lexicon.resources import load_resource_json

    check_schema(exported, load_resource_json("schemas/export.schema.json"))
    resumed = ScriptedTranslator([])
    replay = generate(
        [packet],
        "headword",
        translators=(resumed, resumed),
        judge=resumed,
        journal=tmp_path / "generated",
    )
    assert json.loads(replay.values[packet.headwords[0].id].headword)["literal"] == literal
    assert resumed.calls == []
    stale = build_lemma(raw, store, raw["article_id"], lookup=admit_all(lambda aid: None))
    assert (
        stale["lemmas"][0]["headword"]["senses"][0]["translation"]
        == "trial and error (discover through experimentation)"
    )
    assert stale["lemmas"][0]["translation_status"] == "stale"
    assert not is_agreement(english, {**english, "literal": "experiment forward"})
    assert is_agreement(english, english)


def test_headword_given_established_long_idiom_expect_complete_equivalent(tmp_path):
    _, _, packet = build_expression(tmp_path)
    english = build_english()
    english["senses"][0]["equivalent"] = "arrive at by trial and error"
    value = validate_headword(packet.headwords[0], english, None)
    assert value.text == "arrive at by trial and error"


def build_literal_verdict(slot_id, literal):
    return {
        "rows": [
            {
                "id": slot_id,
                "choice": "x",
                "severity": {"x": "correct", "y": "correct"},
                "literal": literal,
                "reason": "Senses correct; assess the image separately.",
            }
        ]
    }


@pytest.mark.parametrize(
    ("left_literal", "right_literal", "verdict"),
    [
        ("experiment oneself forward", "experiment forward", "null"),
        (None, "experiment forward", "accept"),
        ("experiment oneself forward", "experiment oneself forward", "null"),
    ],
)
def test_generation_given_literal_objection_expect_judged_senses_kept(
    tmp_path, left_literal, right_literal, verdict
):
    raw, lookup, packet = build_expression(tmp_path)
    slot_id = packet.headwords[0].id

    def build_response(literal):
        return {"slots": [{"id": slot_id, "en": build_english(literal), "reason": None}]}

    judge = ScriptedJudge([lambda rows: build_literal_verdict(slot_id, verdict)])
    result = generate(
        [packet],
        "headword",
        translators=(
            ScriptedTranslator([build_response(left_literal)]),
            ScriptedTranslator([build_response(right_literal)]),
        ),
        judge=judge,
        journal=tmp_path / "generated",
    )
    assert result.decisions[slot_id]["kind"] == "judged"
    chosen = judge.calls[0]["rows"][0]["x"]["en"]
    expected = chosen["literal"] if verdict == "accept" else None
    headword = json.loads(result.values[slot_id].headword)
    assert headword["senses"] == build_english()["senses"]
    assert headword["literal"] == expected
    exported = build_lemma(
        raw,
        EnglishStore(load_whole_store(tmp_path).cells),
        raw["article_id"],
        lookup=admit_all(lookup),
    )
    assert exported["lemmas"][0]["headword"] == {
        "senses": [
            {"meaning_id": "0", "translation": "trial and error (discover through experimentation)"}
        ],
        "literal": headword["literal"],
    }
    replay = generate(
        [packet],
        "headword",
        translators=(ScriptedTranslator([]),) * 2,
        judge=ScriptedJudge([]),
        journal=tmp_path / "generated",
    )
    assert replay.values[slot_id] == result.values[slot_id]


def test_replay_given_new_literal_policy_expect_body_replayed_headword_recalled(
    tmp_path, monkeypatch
):
    import norsk_lexicon.domain.panel.policy as generation_policy
    from tests.workflow.test_generation import GOOD, reply
    from tests.workflow.test_generation import packet as build_test_packet

    packet = build_test_packet()
    body = reply(GOOD)
    headword = {
        "slots": [
            {"id": packet.headwords[0].id, "en": build_english(None)["senses"], "reason": None}
        ]
    }
    for task, response in (("body", body), ("headword", headword)):
        generate_agreement(
            [packet], task, ScriptedTranslator([response]), journal=tmp_path / "generated"
        )
    monkeypatch.setattr(generation_policy, "K_LITERAL_POLICY", "Revised literal policy")
    replay = ScriptedTranslator([])
    generate_agreement([packet], "body", replay, journal=tmp_path / "generated")
    assert replay.calls == []
    fresh = ScriptedTranslator([headword])
    result = generate_agreement([packet], "headword", fresh, journal=tmp_path / "generated")
    assert len(fresh.calls) == 1
    assert (
        json.loads(result.values[packet.headwords[0].id].headword)["senses"]
        == headword["slots"][0]["en"]
    )


@pytest.mark.parametrize("literal_verdict", [None, "replacement", "accept"])
def test_judgment_given_invalid_literal_verdict_expect_only_row_retried(tmp_path, literal_verdict):
    from norsk_lexicon.domain.panel.judge import JudgeBatch
    from norsk_lexicon.formats.json import canonical
    from tests.workflow.support import judge_rows

    _, _, packet = build_expression(tmp_path)
    supplied = JudgeBatch(
        packet.article_id,
        canonical(
            {
                "id": "row",
                "task": "headword",
                "packet": {"is_fixed_expression": True},
                "x": {"en": build_english()},
                "y": {"en": build_english()},
            }
        ),
    )
    verdict = {
        "id": "row",
        "choice": "pending",
        "severity": {"x": "wrong", "y": "wrong"},
        "reason": "Senses fail.",
    }
    invalid = dict(verdict)
    if literal_verdict is not None:
        invalid["literal"] = literal_verdict
    judge = ScriptedJudge([{"rows": [invalid]}, {"rows": [{**verdict, "literal": "null"}]}])
    result, _, _ = judge_rows([supplied], judge, policy="test", journal=None)
    assert len(judge.calls) == 2
    assert judge.calls[1]["only"] == {"1.1"}
    assert result["row"]["choice"] == "pending"
    assert result["row"]["literal"] == "null"


def test_prompt_given_task_expect_literal_policy_only_in_headword_prompt(tmp_path):
    from norsk_lexicon.domain.panel.policy import build_prompt

    _, _, packet = build_expression(tmp_path)
    body = build_prompt([packet], "body").split("\nTask: ")[0]
    headword = " ".join(build_prompt([packet], "headword").split())
    assert "Fixed-expression headwords" not in body
    assert "literal=null" not in body
    assert "Headword en is {senses, literal}" in headword
    assert "reflexive or grammatical patterns such as seg fram or seg ut" in headword
    assert "Literal policy v6 overrides" not in headword
