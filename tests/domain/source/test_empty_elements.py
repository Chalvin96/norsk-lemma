"""Elements with no rendered Norwegian do not create translation occurrences."""

from copy import deepcopy

import pytest

from norsk_lexicon.domain.english.occurrences import collect_article_occurrences
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.english.view import build_article_view
from norsk_lexicon.domain.source.meanings import build_meanings
from norsk_lexicon.domain.source.model import render_norwegian
from tests.application.operations.export.fixtures import build_with_english
from tests.schema7.assertions import get_examples, get_meanings


@pytest.mark.parametrize("clarification", [{}, {"content": "", "items": []}, "", " "])
def test_empty_clarification_has_no_model_export_or_occurrence(clarification):
    raw = _article(
        {"type_": "explanation", "content": "gå hjem"},
        {
            "type_": "example",
            "quote": {"content": "han går hjem"},
            "explanation": clarification,
            "en": "he goes home",
        },
    )
    original = deepcopy(raw)
    view = build_article_view(raw, EnglishStore({}), lambda aid: None)
    example = view.occurrences.article.definitions[0].examples[0]
    assert example.clarification is None
    assert render_norwegian(example.quote).text == "han går hjem"
    assert (example.position, example.explanation_index) == (1, 0)
    assert [(o.key.kind, o.key.path, o.key.position) for o in view.occurrences.items] == [
        ("headword", "lemmas", 0),
        ("definition", "0", 0),
        ("example", "0", 1),
    ]
    assert "clarification" not in get_examples(build_meanings(view)[0])[0]
    # Legacy baselines omit empty clarifications too; every source occurrence is required.
    exported = get_examples(get_meanings(build_with_english(raw, 42))[0])[0]
    assert "clarification" not in exported
    assert exported["translation"] == "he goes home"
    assert raw == original


@pytest.mark.parametrize("text", ["til boligen"])
def test_nonempty_clarification_keeps_text_and_identity(text):
    raw = _article(
        {
            "type_": "example",
            "quote": {"content": "han går hjem"},
            "explanation": {"content": text, "items": []},
            "explanation_en": "to his home",
        }
    )
    occurrences = collect_article_occurrences(raw)
    clarification = occurrences.get_occurrence("clarification", "0", 0)
    assert clarification.text == text
    exported = build_with_english(raw, 42)["definitions"][0]["elements"][0]
    assert exported["clarification"]["text"] == text
    assert exported["clarification"]["translation"] == "to his home"
    assert exported["path"] == "0/0"
    assert "occurrence_id" not in exported["clarification"]


def _article(*elements):
    return {
        "article_id": 42,
        "lemmas": [{"lemma": "gå"}],
        "body": {"definitions": [{"type_": "definition", "id": 2, "elements": list(elements)}]},
    }
