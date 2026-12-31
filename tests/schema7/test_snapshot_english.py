import copy
import json
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.occurrences import Occurrence, collect_article_occurrences
from norsk_lexicon.domain.english.store import English, EnglishStore
from norsk_lexicon.domain.english.view import build_fingerprint
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.source.source import build_source_lookup
from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE, load_article_store
from tests.source_fixtures import admit_all


def article(article_id, elements):
    return {
        "article_id": article_id,
        "lemmas": [{"lemma": "på huset"}],
        "body": {"definitions": [{"type_": "definition", "id": 1, "elements": elements}]},
    }


def snapshot(payload):
    return payload["definitions"][0]["elements"][0]["display_article"]


@pytest.mark.parametrize("difference", [None, "text", "segments", "missing_child"])
def test_snapshot_joins_only_identical_child_fields(difference):
    child = article(
        2,
        [
            {"type_": "explanation", "content": "på arbeidsplassen"},
            {
                "type_": "example",
                "quote": {"content": "på huset"},
                "explanation": {"content": "på jobb"},
            },
            {
                "type_": "definition",
                "sub_definition": True,
                "elements": [{"type_": "explanation", "content": "på jobb"}],
            },
            {
                "type_": "explanation",
                "content": "$",
                "items": [{"type_": "article_ref", "article_id": 3, "word_form": "jobb"}],
            },
        ],
    )
    local = copy.deepcopy(child)
    if difference == "text":
        local["body"]["definitions"][0]["elements"][0]["content"] = "hjemme"
    elif difference == "segments":
        local["body"]["definitions"][0]["elements"][0].update(
            content="$", items=[{"type_": "superscript", "content": "på arbeidsplassen"}]
        )
    # Even identical leaves have different article revisions in the local copy.
    local["updated"] = "local"
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    lookup = {1: parent, 2: child}.get
    packet = build_packet(child, lookup)
    cells = {
        Occurrence(*json.loads(slot.id)): English(
            "English " + slot.kind,
            "generated",
            build_fingerprint(slot),
            spans=((0, 7),) if slot.reference_anchors else (),
            segments=(json.dumps({"type": "text", "text": "English " + slot.kind}),),
        )
        for slot in packet.slots
    }
    headword = collect_article_occurrences(child).get_occurrence("headword", "lemmas", 0)
    cells[headword.key] = English(
        "at work",
        "editorial",
        headword=json.dumps(
            {"senses": [{"meaning_id": "0", "equivalent": "at work", "description": None}]}
        ),
    )
    store = EnglishStore(cells)
    standalone = build_lemma(child, store, 2, lookup=admit_all(lookup))
    payload = build_lemma(
        parent,
        store,
        1,
        lookup=admit_all(lookup) if difference != "missing_child" else admit_all(lambda aid: None),
    )
    display = snapshot(payload)
    elements = display["definitions"][0]["elements"]
    expected = standalone["definitions"][0]["elements"]
    if difference is None:
        assert elements == expected
        assert display["lemmas"][0]["headword"] == standalone["lemmas"][0]["headword"]
    else:
        assert elements[0]["content"]["translation"] is None
        assert elements[0]["content"]["translation_status"] == "pending"
        if difference != "missing_child":
            assert elements[1:] == expected[1:]
    assert dict(store.cells) == cells


def test_snapshot_stays_a_source_copy_without_the_childs_pronunciation_and_audio():
    clip = {"text": "på huset", "file": "a.mp3"}
    ipa = {"ipa": "ˈpoː ˈhʉːsə", "source": "nb_uttale_tokens"}
    child = article(2, [{"type_": "explanation", "content": "på arbeidsplassen"}])
    child["lemmas"][0].update(pronunciation=[ipa], audio={"lemma": [clip]})
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": article(2, [])}])
    lookup = admit_all({1: parent, 2: child}.get)
    display = snapshot(build_lemma(parent, EnglishStore({}), 1, lookup=lookup))
    assert display["lemmas"][0]["pronunciation"] == []
    assert "audio" not in display["lemmas"][0]


@pytest.mark.real_english_store
def test_snapshot_pa_huset_real_store_regression():
    root = Path(__file__).parents[2] / "tests/testdata/schema7/pa_huset"
    lookup = build_source_lookup(root)
    parent = lookup(24627)
    store = load_article_store(K_DEFAULT_STORE, 24627)
    child_store = load_article_store(K_DEFAULT_STORE, 102921)
    store = EnglishStore({**store.cells, **child_store.cells})
    payload = build_lemma(parent, store, 24627, lookup=admit_all(lookup))

    def find(value):
        if isinstance(value, dict):
            if value.get("type") == "FixedExpression" and value["article_id"] == 102921:
                yield value["display_article"]
            else:
                for child in value.values():
                    yield from find(child)
        elif isinstance(value, list):
            for child in value:
                yield from find(child)

    display = next(find(payload))
    content = display["definitions"][0]["elements"][0]["elements"][0]["content"]
    assert content["text"] == "på arbeidsplassen"
    assert content["translation"] == "at the workplace, at work"
    assert content["translation_status"] == "generated"


@pytest.mark.parametrize("divergent", [False, True])
def test_snapshot_joins_policy_english_only_for_identical_intro(divergent):
    child = article(
        2,
        [
            {
                "type_": "compound_list",
                "intro": {"content": "i ord som", "items": []},
                "elements": [],
            }
        ],
    )
    local = copy.deepcopy(child)
    if divergent:
        local["body"]["definitions"][0]["elements"][0]["intro"]["content"] = (
            "som etterledd i ord som"
        )
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    lookup = {1: parent, 2: child}.get
    store = EnglishStore({})
    standalone = build_lemma(child, store, 2, lookup=admit_all(lookup))
    display = snapshot(build_lemma(parent, store, 1, lookup=admit_all(lookup)))
    intro = display["definitions"][0]["elements"][0]["intro"]
    if divergent:
        assert intro["translation"] is None
        assert intro["translation_status"] == "pending"
    else:
        assert intro == standalone["definitions"][0]["elements"][0]["intro"]


def test_snapshot_english_serialization_is_stable_across_hash_seeds():
    import os
    import subprocess

    script = """
import json
from norsk_lexicon.application.operations.export.schema7_snapshots import populate_snapshot_english
from tests.source_fixtures import admit_all
source = {"text": "ord", "segments": [{"type": "Text", "text": "ord"}], "references": []}
local = {**source, "translation": None, "translation_status": "pending"}
child = {**source, "translation": "word", "translation_status": "editorial",
         "translation_reason": "reviewed", "english_segments": [{"type": "Text", "text": "word"}]}
populate_snapshot_english(local, child)
print(json.dumps(local))
"""
    outputs = {
        subprocess.check_output(
            ["uv", "run", "python", "-c", script],
            env={**os.environ, "PYTHONHASHSEED": str(seed)},
        )
        for seed in range(1, 5)
    }
    assert len(outputs) == 1


@pytest.mark.parametrize("relocation", ["inserted", "nested", "ambiguous"])
def test_export_snapshot_joins_relocated_child_english(tmp_path, relocation):
    from norsk_lexicon.application.operations.export.run import run_export
    from norsk_lexicon.cli.arguments import build_parser
    from norsk_lexicon.workspace.english_store import write_store
    from tests.source_fixtures import declare_publication

    explanation = {"type_": "explanation", "content": "på arbeidsplassen"}
    example = {"type_": "example", "quote": {"content": "hun er på huset"}}
    local = article(2, [explanation, example])
    if relocation == "nested":
        child = article(
            2,
            [{"type_": "definition", "id": 2, "elements": [explanation, example]}],
        )
    else:
        elements = [{"type_": "explanation", "content": "hjemme"}, explanation, example]
        if relocation == "ambiguous":
            elements.append(copy.deepcopy(explanation))
        child = article(2, elements)
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    articles = tmp_path / "articles"
    articles.mkdir()
    for raw in (parent, child):
        (articles / f"{raw['article_id']}.json").write_text(json.dumps(raw))
    declare_publication(articles)
    cells = {}
    for occurrence in collect_article_occurrences(child).items:
        text = {
            "på arbeidsplassen": "at the workplace",
            "hun er på huset": "she is at work",
        }.get(occurrence.text, "at home")
        if relocation == "ambiguous" and occurrence.key.position == 3:
            text = "on the premises"
        cells[occurrence.key] = English(text, "editorial")
    store = tmp_path / "store"
    write_store(store, cells)
    words = tmp_path / "words"
    words.mkdir()
    (tmp_path / "aliases.csv").write_text("alias,target,note\n")
    (tmp_path / "order.csv").write_text("article_id,source_ids\n")
    args = build_parser().parse_args(
        [
            "export",
            "--articles-dir",
            str(articles),
            "--lemma-dir",
            str(tmp_path / "export" / "lemma"),
            "--editorial-words-dir",
            str(words),
            "--aliases-path",
            str(tmp_path / "aliases.csv"),
            "--definition-order-csv",
            str(tmp_path / "order.csv"),
            "--audio-dir",
            str(tmp_path / "audio"),
            "--store",
            str(store),
            "--workers",
            "1",
        ]
    )
    run_export(args)
    standalone = json.loads((args.lemma_dir / "2.json").read_text())
    display = snapshot(json.loads((args.lemma_dir / "1.json").read_text()))
    elements = display["definitions"][0]["elements"]
    assert elements[0]["content"]["text"] == "på arbeidsplassen"
    assert elements[1]["quote"]["text"] == "hun er på huset"
    if relocation == "ambiguous":
        assert elements[0]["content"]["translation"] is None
        assert elements[0]["content"]["translation_status"] == "pending"
    else:
        current = standalone["definitions"][0]["elements"]
        expected = current[0]["elements"][0] if relocation == "nested" else current[1]
        assert expected["content"]["translation"] == "at the workplace"
        assert elements[0]["content"] == expected["content"]
    assert elements[1]["quote"]["translation"] == "she is at work"


def test_packet_targets_only_divergent_snapshot_fields(tmp_path):
    child = article(2, [{"type_": "explanation", "content": "lik"}])
    local = article(
        2,
        [
            {"type_": "explanation", "content": "ulik"},
            {"type_": "example", "quote": {"content": "gammelt eksempel"}},
            {"type_": "explanation", "content": "lik"},
        ],
    )
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    lookup = admit_all({1: parent, 2: child}.get)
    packet = build_packet(parent, lookup)
    assert {slot.text for slot in packet.slots} == {"ulik", "gammelt eksempel"}
    assert not packet.headwords
    assert all(json.loads(slot.id)[1] == 1 for slot in packet.slots)


def test_packet_targets_snapshot_when_child_changes(tmp_path):
    child = article(2, [{"type_": "explanation", "content": "opprinnelig"}])
    parent = article(
        1, [{"type_": "sub_article", "article_id": 2, "article": copy.deepcopy(child)}]
    )
    lookup = admit_all({1: parent, 2: child}.get)
    assert not build_packet(parent, lookup).slots
    child["body"]["definitions"][0]["elements"][0]["content"] = "nytt"
    assert [slot.text for slot in build_packet(parent, lookup).slots] == ["opprinnelig"]


def test_packet_slots_only_matches_full_packet_for_snapshot_with_reference():
    target = article(3, [{"type_": "explanation", "content": "målord"}])
    child = article(
        2,
        [
            {
                "type_": "explanation",
                "content": "opprinnelig se $",
                "items": [{"type_": "article_ref", "article_id": 3, "word_form": "målord"}],
            }
        ],
    )
    local = copy.deepcopy(child)
    local["body"]["definitions"][0]["elements"][0]["content"] = "lokal se $"
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    lookup = admit_all({1: parent, 2: child, 3: target}.get)

    full = build_packet(parent, lookup)
    slots_only = build_packet(parent, lookup, slots_only=True)

    assert slots_only.slots == full.slots
    assert slots_only.headwords == full.headwords


def test_snapshot_exports_generated_copy_and_identical_child_english(tmp_path):
    child = article(2, [{"type_": "explanation", "content": "lik"}])
    local = article(
        2,
        [
            {"type_": "explanation", "content": "gammel"},
            {"type_": "example", "quote": {"content": "gammelt eksempel"}},
            {"type_": "explanation", "content": "lik"},
        ],
    )
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    lookup = admit_all({1: parent, 2: child}.get)
    packet = build_packet(parent, lookup)
    answers = {"gammel": "old", "gammelt eksempel": "old example"}
    cells = {
        Occurrence(*json.loads(slot.id)): English(
            answers[slot.text],
            "generated",
            build_fingerprint(slot),
        )
        for slot in packet.slots
    }
    child_occurrence = next(
        o for o in collect_article_occurrences(child).items if o.key.kind == "definition"
    )
    cells[child_occurrence.key] = English("same", "editorial")
    display = snapshot(build_lemma(parent, EnglishStore(cells), 1, lookup=lookup))
    elements = display["definitions"][0]["elements"]
    assert elements[0]["content"]["translation"] == "old"
    assert elements[0]["content"]["translation_status"] == "generated"
    assert elements[1]["quote"]["translation"] == "old example"
    assert elements[2]["content"]["translation"] == "same"


def test_snapshot_exports_editorial_copy_english_without_generated_parent_cells():
    child = article(2, [{"type_": "explanation", "content": "lik"}])
    local = article(
        2,
        [
            {"type_": "explanation", "content": "gammel"},
            {"type_": "explanation", "content": "lik"},
        ],
    )
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    lookup = admit_all({1: parent, 2: child}.get)
    (copy_slot,) = build_packet(parent, lookup).slots
    child_occurrence = next(
        o for o in collect_article_occurrences(child).items if o.key.kind == "definition"
    )
    cells = {
        Occurrence(*json.loads(copy_slot.id)): English("old", "editorial"),
        child_occurrence.key: English("same", "editorial"),
    }
    display = snapshot(build_lemma(parent, EnglishStore(cells), 1, lookup=lookup))
    elements = display["definitions"][0]["elements"]
    assert elements[0]["content"]["translation"] == "old"
    assert elements[0]["content"]["translation_status"] == "editorial"
    assert elements[1]["content"]["translation"] == "same"


def test_snapshot_headword_packet_uses_copy_context_and_parent_identity():
    child = article(2, [{"type_": "explanation", "content": "ny betydning"}])
    local = article(2, [{"type_": "explanation", "content": "gammel betydning"}])
    local["lemmas"][0]["lemma"] = "gammelt uttrykk"
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    packet = build_packet(parent, admit_all({1: parent, 2: child}.get))
    assert len(packet.headwords) == 1
    key = json.loads(packet.headwords[0].id)
    assert key[1] == 1 and key[4].endswith("/lemmas")
    row = json.loads(packet.headword_json)["slots"][0]
    assert row["copy_context"]["headword"] == ["gammelt uttrykk"]
    assert row["copy_context"]["meanings"][0]["explanations"] == ["gammel betydning"]
    assert json.loads(packet.headword_json)["headword"] == ["på huset"]


def test_snapshot_own_english_precedes_child_after_child_changes():
    child = article(2, [{"type_": "explanation", "content": "ny"}])
    local = article(2, [{"type_": "explanation", "content": "gammel"}])
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    lookup = admit_all({1: parent, 2: child}.get)
    slot = build_packet(parent, lookup).slots[0]
    own = English("old", "generated", build_fingerprint(slot))
    child["body"]["definitions"][0]["elements"][0]["content"] = "gammel"
    child_key = next(
        o.key for o in collect_article_occurrences(child).items if o.key.kind == "definition"
    )
    store = EnglishStore(
        {Occurrence(*json.loads(slot.id)): own, child_key: English("former", "editorial")}
    )
    display = snapshot(build_lemma(parent, store, 1, lookup=lookup))
    assert display["definitions"][0]["elements"][0]["content"]["translation"] == "old"
    assert not build_packet(parent, lookup).slots


def test_snapshot_exports_own_generated_headword():
    child = article(2, [{"type_": "explanation", "content": "betydning"}])
    local = copy.deepcopy(child)
    local["lemmas"][0]["lemma"] = "gammelt uttrykk"
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    lookup = admit_all({1: parent, 2: child}.get)
    slot = build_packet(parent, lookup).headwords[0]
    own = English(
        "old expression",
        "generated",
        build_fingerprint(slot),
        headword=json.dumps(
            {"senses": [{"meaning_id": "0", "equivalent": "old expression", "description": None}]}
        ),
    )
    display = snapshot(
        build_lemma(parent, EnglishStore({Occurrence(*json.loads(slot.id)): own}), 1, lookup=lookup)
    )
    assert display["lemmas"][0]["headword"]["senses"][0]["translation"] == "old expression"
    assert display["lemmas"][0]["translation_status"] == "generated"


def test_snapshot_headword_keeps_parent_whole_word_english():
    from norsk_lexicon.domain.panel.whole_word import build_whole_word_slot

    child = article(2, [{"type_": "explanation", "content": "betydning"}])
    local = copy.deepcopy(child)
    local["lemmas"][0]["lemma"] = "gammelt uttrykk"
    parent = article(1, [{"type_": "sub_article", "article_id": 2, "article": local}])
    lookup = admit_all({1: parent, 2: child}.get)
    key = collect_article_occurrences(parent).get_occurrence("headword", "lemmas", 0).key
    whole_word = build_whole_word_slot(parent, key)
    value = English(
        "at work",
        "generated",
        build_fingerprint(whole_word),
        headword=json.dumps(
            {"senses": [{"meaning_id": None, "equivalent": "at work", "description": None}]}
        ),
    )
    result = build_lemma(parent, EnglishStore({key: value}), 1, lookup=lookup)
    assert "headword" not in result["lemmas"][0]
    assert "translation_status" not in result["lemmas"][0]
