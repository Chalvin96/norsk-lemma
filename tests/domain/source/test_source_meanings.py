"""Meanings Ordbøkene marks up like labels but that learners need as definitions.

Fixtures copy the element shapes of real Bokmålsordboka articles (named per test).
"""

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.source.meanings import explanation_rows
from tests.schema7.assertions import get_examples
from tests.source_fixtures import admit_all


def test_keeps_phrase_built_from_linked_words() -> None:
    # anode 2018: "$ $" = positiv + elektrode
    raw = _article(
        _explanation("$ $", _ref("positiv"), _ref("elektrode")),
        _explanation("motsatt $", _ref("katode")),
        _example("anionene går til anoden"),
    )

    definitions = list(
        explanation_rows(
            build_lemma(
                raw, EnglishStore({}), raw["article_id"], lookup=admit_all(lambda aid: None)
            )
        )
    )

    assert [d["text"] for d in definitions] == ["positiv elektrode", "motsatt katode"]
    assert [e["no"] for e in get_examples(definitions[0])] == ["anionene går til anoden"]


def test_keeps_linked_word_alternatives_joined_by_relation() -> None:
    # granat 20638: "$ $ $" = granateple eller granattre
    raw = _article(
        _explanation("$ $ $", _ref("granateple"), {"type_": "relation", "id": "el"}, _ref("x"))
    )

    assert len(_texts(raw)) == 1


def test_keeps_labelled_meaning_whose_meaning_is_a_linked_word() -> None:
    # agn 374: "$: $" = i overført betydning: lokkemiddel
    raw = _article(
        _explanation("$: $", {"type_": "rhetoric", "id": "overf"}, _ref("lokkemiddel")),
        _example("publikum bet ikke så lett på det agnet"),
    )

    definitions = list(
        explanation_rows(
            build_lemma(
                raw, EnglishStore({}), raw["article_id"], lookup=admit_all(lambda aid: None)
            )
        )
    )

    assert len(definitions) == 1
    assert definitions[0]["text"].endswith(": lokkemiddel")
    assert [e["no"] for e in get_examples(definitions[0])] == [
        "publikum bet ikke så lett på det agnet"
    ]


def test_keeps_definition_that_ends_with_a_colon_before_its_examples() -> None:
    # besteforelder 5527: the article's only meaning
    raw = _article(
        _explanation(
            "hver av foreldrene til far $ mor, særlig i flertall:",
            {"type_": "relation", "id": "el"},
        ),
        _example("besøke besteforeldrene"),
    )

    assert len(_texts(raw)) == 1


def test_retains_grammar_and_contrast_labels() -> None:
    raw = _article(
        _explanation("som $:", {"type_": "grammar", "id": "adv"}),
        _explanation("$:", {"type_": "rhetoric", "id": "overf"}),
        _explanation("$ $", {"type_": "relation", "id": "mots"}, _ref("passiv")),
        _explanation("real meaning"),
    )

    assert _texts(raw) == ["som adverb:", "i overført betydning:", "motsatt passiv", "real meaning"]


def test_promotes_sub_definition_that_states_a_meaning() -> None:
    # ane 1732: sub-definition "ha mistanke om" with its own example
    raw = _article(
        _explanation("ha en følelse av"),
        _example("han aner ingenting"),
        _sub_definition(3, _explanation("ha mistanke om"), _example("det ante meg")),
    )

    definitions = list(
        explanation_rows(
            build_lemma(
                raw, EnglishStore({}), raw["article_id"], lookup=admit_all(lambda aid: None)
            )
        )
    )

    assert [
        (d["source_id"], d["text"], [e["no"] for e in get_examples(d)]) for d in definitions
    ] == [
        (2, "ha en følelse av", ["han aner ingenting"]),
        (3, "ha mistanke om", ["det ante meg"]),
    ]


def test_promotes_sub_definition_with_context_and_meaning() -> None:
    # bra 7217: "brukt som gradsadverb: $" = temmelig
    raw = _article(
        _explanation("temmelig stor"),
        _sub_definition(5, _explanation("brukt som gradsadverb: $", _ref("temmelig"))),
    )

    assert _texts(raw) == ["temmelig stor", "brukt som gradsadverb: temmelig"]


def test_retains_sub_definition_that_only_points_elsewhere() -> None:
    # voksen-like 68949: "brukt som substantiv: jamfør $"
    raw = _article(
        _explanation("main meaning"),
        _sub_definition(7, _explanation("brukt som substantiv: jamfør $", _ref("voksen"))),
    )

    assert _texts(raw) == ["main meaning", "brukt som substantiv: jamfør voksen"]


def test_keeps_usage_label_sub_definition_examples_on_own_definition() -> None:
    # bra 7217: "brukt som adverb:" only introduces examples
    raw = _article(
        _explanation("som har tilfredsstillende egenskaper"),
        _sub_definition(4, _explanation("brukt som adverb:"), _example("det gikk bra")),
        _sub_definition(6, _explanation("brukt som adverb"), _example("ha det bra")),
    )

    definitions = list(
        explanation_rows(
            build_lemma(
                raw, EnglishStore({}), raw["article_id"], lookup=admit_all(lambda aid: None)
            )
        )
    )

    assert [(d["source_id"], [e["no"] for e in get_examples(d)]) for d in definitions] == [
        (2, []),
        (4, ["det gikk bra"]),
        (6, ["ha det bra"]),
    ]


def test_article_made_only_of_sub_definitions_keeps_its_meanings() -> None:
    # tankeklar 131504
    raw = _article(
        _explanation("som viser evne til å tenke klart"),
        _explanation("som bygger på klare tanker"),
        _example("en tankeklar redegjørelse"),
        sub_definition=True,
    )

    assert _texts(raw) == ["som viser evne til å tenke klart", "som bygger på klare tanker"]


def _ref(lemma: str, article_id: int = 900) -> dict:
    return {"type_": "article_ref", "article_id": article_id, "lemmas": [{"lemma": lemma}]}


def _article(*elements: dict, sub_definition: bool | None = None) -> dict:
    definition = {"type_": "definition", "id": 2, "elements": list(elements)}
    if sub_definition is not None:
        definition["sub_definition"] = sub_definition
    return {"article_id": 1, "lemmas": [{"lemma": "x"}], "body": {"definitions": [definition]}}


def _explanation(content: str, *items: dict) -> dict:
    return {"type_": "explanation", "content": content, "items": list(items)}


def _example(text: str) -> dict:
    return {"type_": "example", "quote": {"content": text, "items": []}}


def _sub_definition(definition_id: int, *elements: dict) -> dict:
    return {
        "type_": "definition",
        "id": definition_id,
        "sub_definition": True,
        "elements": list(elements),
    }


def _texts(raw: dict) -> list[str]:
    return [
        definition["text"]
        for definition in list(
            explanation_rows(
                build_lemma(
                    raw, EnglishStore({}), raw["article_id"], lookup=admit_all(lambda aid: None)
                )
            )
        )
    ]
