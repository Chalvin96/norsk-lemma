"""Source explanations and examples retain their Norwegian identity during export."""

import json
from pathlib import Path

from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.english.view import build_article_view
from norsk_lexicon.domain.source.meanings import build_meanings, explanation_rows
from tests.application.operations.export.fixtures import build_with_english as build_lemma
from tests.regression_fixtures import load_regression_fixture
from tests.schema7.assertions import get_examples, get_explanations, get_meanings

ARTICLE_1 = json.loads(
    (Path(__file__).resolve().parents[2] / "testdata/article_1.json").read_text()
)


def source_rows(raw):
    return list(
        explanation_rows(
            {
                "definitions": build_meanings(
                    build_article_view({"article_id": 1, **raw}, EnglishStore({}), lambda aid: None)
                )
            }
        )
    )


def test_article_1_source_ids_and_example_associations():
    from norsk_lexicon.domain.source.meanings import iter_meanings

    meanings = list(
        iter_meanings(
            build_meanings(build_article_view(ARTICLE_1, EnglishStore({}), lambda aid: None))
        )
    )
    assert [(m["source_id"], len(get_explanations(m)), len(get_examples(m))) for m in meanings] == [
        (3, 0, 0),
        (2, 1, 3),
        (4, 2, 1),
        (5, 1, 2),
        (6, 1, 1),
        (7, 0, 0),
    ]
    assert get_examples(meanings[2])[0]["explanation_index"] == 1


def test_core_same_source_id_siblings_preserve_order() -> None:
    """Two defs sharing a source_id must yield cores in document order.

    Uses a synthetic article so the invariant is pinned deterministically rather
    than depending on the live Ordbokene article 1, which can lose this shape.
    """

    raw = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 4,
                    "elements": [
                        {"type_": "explanation", "content": "(note for) sjette tone", "items": []},
                    ],
                },
                {
                    "type_": "definition",
                    "id": 4,
                    "elements": [
                        {"type_": "explanation", "content": "jamfør A-dur og a-moll", "items": []},
                    ],
                },
            ]
        }
    }
    cores = source_rows(raw)
    sid4 = [c for c in cores if c["source_id"] == 4]
    assert len(sid4) == 2
    assert sid4[0]["text"].startswith("(")  # first in document order
    assert "jamfør" in sid4[1]["text"]


def test_core_retains_sub_definition_and_own_examples() -> None:
    """Subdefinitions retain their own examples."""

    raw = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [
                        {
                            "type_": "definition",
                            "id": 2,
                            "elements": [
                                {"type_": "explanation", "content": "main", "items": []},
                                {"type_": "example", "quote": {"content": "first"}},
                                {
                                    "type_": "definition",
                                    "id": 1,
                                    "sub_definition": True,
                                    "elements": [
                                        {"type_": "explanation", "content": "brukt som adverb:"},
                                        {"type_": "example", "quote": {"content": "sub"}},
                                    ],
                                },
                            ],
                        },
                    ],
                }
            ]
        }
    }
    cores = source_rows(raw)
    assert len(cores) == 2
    assert len(get_examples(cores[0])) == 1
    assert len(get_examples(cores[1])) == 1
    # Each meaning retains its distinct example.
    el_refs = get_examples(cores[0]) + get_examples(cores[1])
    assert [e["no"] for e in el_refs] == ["first", "sub"]


def test_definition_path_preserves_position_after_top_level_source_element() -> None:
    """A top-level non-meaning element does not renumber the following meaning."""

    raw = {
        "body": {
            "definitions": [
                # The source model only projects definition nodes as meanings.
                {"type_": "explanation", "content": "orphan", "items": []},
                {
                    "type_": "definition",
                    "id": 2,
                    "elements": [
                        {"type_": "explanation", "content": "real", "items": []},
                        {"type_": "example", "quote": {"content": "ex1"}},
                    ],
                },
            ]
        }
    }
    cores = source_rows(raw)
    assert len(cores) == 1
    assert cores[0]["source_id"] == 2
    assert cores[0]["path"] == "1"
    assert get_examples(cores[0])[0]["no"] == "ex1"


def test_core_empty_explanation_retained() -> None:
    """An empty source explanation retains its position."""

    raw = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 2,
                    "elements": [
                        {"type_": "explanation", "content": "", "items": []},
                        {"type_": "explanation", "content": "real meaning", "items": []},
                    ],
                }
            ]
        }
    }
    cores = source_rows(raw)
    assert [core["text"] for core in cores] == ["", "real meaning"]


def test_build_lemma_round_trips_example_en_from_articles() -> None:
    """The frozen import preserves example English at its source occurrence."""

    raw = {
        "article_id": 1,
        "lemmas": [{"id": 1, "lemma": "gå", "hgno": 1, "paradigm_info": []}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 2,
                    "elements": [
                        {
                            "type_": "explanation",
                            "content": "move on foot",
                            "items": [],
                            "translation": "walk",
                        },
                        {
                            "type_": "example",
                            "quote": {"content": "han gikk hjem"},
                            "en": "he walked home",
                        },
                        {
                            "type_": "example",
                            "quote": {"content": "de gikk fort"},
                            "en": "they walked fast",
                        },
                    ],
                }
            ]
        },
    }
    lemma = build_lemma(raw, 1)
    examples = get_examples(get_meanings(lemma)[0])
    assert [{"no": e["text"], "en": e["translation"]} for e in examples] == [
        {"no": "han gikk hjem", "en": "he walked home"},
        {"no": "de gikk fort", "en": "they walked fast"},
    ]


def test_export_meanings_retains_sub_definition_examples_and_skips_subarticles() -> None:
    raw_dict = load_regression_fixture(
        "test_source_examples_test_export_meanings_retains_sub_definition_examples_and_skips_subarticles_1.json"
    )

    assert [
        dict(source_id=r["source_id"], text=r["text"], examples=[e["no"] for e in get_examples(r)])
        for r in source_rows(raw_dict)
    ] == [
        {
            "source_id": 2,
            "text": "main",
            "examples": ["first example"],
        },
        {"source_id": 1, "text": "brukt som adverb:", "examples": ["sub example"]},
    ]


def test_export_meanings_preserves_repeated_source_id_order() -> None:
    raw_dict = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 2,
                    "elements": [
                        {"type_": "explanation", "content": "first"},
                        {"type_": "explanation", "content": "second"},
                    ],
                }
            ]
        }
    }

    assert [
        dict(source_id=r["source_id"], text=r["text"], examples=[e["no"] for e in get_examples(r)])
        for r in source_rows(raw_dict)
    ] == [
        {"source_id": 2, "text": "first", "examples": []},
        {"source_id": 2, "text": "second", "examples": []},
    ]


def test_export_meanings_retains_redirect_cross_references() -> None:
    raw_dict = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 2,
                    "elements": [
                        {"type_": "explanation", "content": "actual meaning"},
                        {
                            "type_": "explanation",
                            "content": "se $",
                            "items": [
                                {
                                    "type_": "article_ref",
                                    "article_id": 9,
                                    "lemmas": [{"lemma": "gå"}],
                                }
                            ],
                        },
                        {
                            "type_": "explanation",
                            "content": "sjå $",
                            "items": [
                                {
                                    "type_": "article_ref",
                                    "article_id": 9,
                                    "lemmas": [{"lemma": "stå"}],
                                }
                            ],
                        },
                    ],
                }
            ]
        }
    }

    assert [
        dict(source_id=r["source_id"], text=r["text"], examples=[e["no"] for e in get_examples(r)])
        for r in source_rows(raw_dict)
    ] == [
        {"source_id": 2, "text": "actual meaning", "examples": []},
        {"source_id": 2, "text": "se gå", "examples": []},
        {"source_id": 2, "text": "sjå stå", "examples": []},
    ]


def test_export_meanings_retains_structural_context_labels() -> None:
    raw_dict = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 2,
                    "elements": [
                        {
                            "type_": "explanation",
                            "content": "$",
                            "items": [
                                {"type_": "domain", "id": "fys"},
                            ],
                        },
                        {"type_": "explanation", "content": "actual meaning"},
                    ],
                }
            ]
        }
    }

    assert [
        dict(source_id=r["source_id"], text=r["text"], examples=[e["no"] for e in get_examples(r)])
        for r in source_rows(raw_dict)
    ] == [
        {"source_id": 2, "text": "i fysikk", "examples": []},
        {"source_id": 2, "text": "actual meaning", "examples": []},
    ]


def test_export_meanings_preserves_whitespace() -> None:
    raw_dict = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 3,
                    "elements": [
                        {
                            "type_": "explanation",
                            "content": "holdeplass for tog,  t-bane",
                            "items": [],
                        }
                    ],
                }
            ]
        }
    }
    meanings = [
        dict(source_id=r["source_id"], text=r["text"], examples=[e["no"] for e in get_examples(r)])
        for r in source_rows(raw_dict)
    ]
    assert meanings[0]["text"] == "holdeplass for tog,  t-bane"


def test_export_meanings_preserves_leading_trailing_whitespace() -> None:
    raw_dict = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 2,
                    "elements": [
                        {"type_": "explanation", "content": "  rase  ", "items": []},
                    ],
                }
            ]
        }
    }
    meanings = [
        dict(source_id=r["source_id"], text=r["text"], examples=[e["no"] for e in get_examples(r)])
        for r in source_rows(raw_dict)
    ]
    assert meanings[0]["text"] == "  rase  "


def test_export_meanings_retains_colon_ending_structural_label() -> None:
    raw_dict = {
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "id": 5,
                    "elements": [
                        {
                            "type_": "explanation",
                            "content": "$:",
                            "items": [{"type_": "grammar", "id": "refl"}],
                        },
                        {"type_": "explanation", "content": "actual meaning"},
                    ],
                }
            ]
        }
    }

    assert [
        dict(source_id=r["source_id"], text=r["text"], examples=[e["no"] for e in get_examples(r)])
        for r in source_rows(raw_dict)
    ] == [
        {"source_id": 5, "text": "refleksivt:", "examples": []},
        {"source_id": 5, "text": "actual meaning", "examples": []},
    ]
