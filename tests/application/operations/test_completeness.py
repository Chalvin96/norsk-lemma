import json

import pytest

from norsk_lexicon.application.operations.export.completeness import validate_completeness

CLIP = {"text": "x", "file": "a.mp3"}
IPA = {"ipa": "x", "source": "nb_uttale"}
HEADWORD = {"senses": [{"meaning_id": None, "translation": "word"}]}
CONTENT = {
    "type": "Meaning",
    "elements": [{"type": "Explanation", "role": "content", "content": {"text": "word"}}],
}


def lemma(text="ord", *, sub=False, headword=HEADWORD, ipa=(IPA,), audio=(CLIP,)):
    entry = {"lemma": text, "is_sub_article": sub, "headword": headword}
    if ipa:
        entry["pronunciation"] = list(ipa)
    if audio:
        entry["audio"] = {"lemma": list(audio)}
    return entry


def files(tmp_path, *articles):
    paths = {}
    for index, article in enumerate(articles):
        path = tmp_path / f"{index}.json"
        path.write_text(json.dumps({"id": {"source": "ordbokene", "value": index + 1}, **article}))
        paths[f"lemma/{index}.json"] = path
    return paths


def article(lemmas, definitions=(CONTENT,)):
    return {"lemmas": list(lemmas), "definitions": list(definitions)}


def test_complete_article_passes_and_reports_counts(tmp_path):
    summary = validate_completeness(files(tmp_path, article([lemma(), lemma("fra a", sub=True)])))
    assert summary["headword_lemmas"] == 1 and summary["expression_lemmas"] == 1
    assert "expressions_without_ipa" not in summary


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (article([lemma(headword=None)]), "headword English"),
        (article([lemma(ipa=())]), "IPA"),
        (article([lemma("fra a", sub=True, ipa=())]), "IPA"),
        (article([lemma("17. mai", ipa=())]), "IPA"),
        (article([lemma(audio=())]), "audio"),
        (article([lemma("fra a", sub=True, audio=())]), "audio"),
        (article([lemma("fra a", sub=True, headword=None)]), "headword English"),
        (article([lemma()], definitions=()), "definition content"),
        (
            article(
                [lemma()],
                definitions=[
                    {"type": "Meaning", "elements": [{"type": "Explanation", "role": "pointer"}]}
                ],
            ),
            "definition content",
        ),
    ],
)
def test_incomplete_word_is_rejected_with_the_missing_part(tmp_path, bad, reason):
    with pytest.raises(ValueError, match=reason):
        validate_completeness(files(tmp_path, bad))


def test_nested_meaning_content_and_fixed_expressions_count_as_content(tmp_path):
    nested = {
        "type": "Meaning",
        "elements": [{"type": "Meaning", "elements": [{"type": "Example"}]}],
    }
    validate_completeness(files(tmp_path, article([lemma()], definitions=[nested])))
    shell = {"type": "Meaning", "elements": [{"type": "FixedExpression"}]}
    validate_completeness(files(tmp_path, article([lemma()], definitions=[shell])))


def test_shell_without_headword_passes_completeness(tmp_path):
    shell = article([lemma(headword=None)])
    shell["points_to"] = [{"article_id": 2, "lemma": "barn"}]
    validate_completeness(files(tmp_path, shell))


def test_snapshots_are_not_treated_as_articles(tmp_path):
    snapshot = {
        "type": "FixedExpression",
        "display_article": {
            "id": {"source": "ordbokene", "value": 9},
            "lemmas": [lemma(sub=True, audio=())],
        },
    }
    meaning = {"type": "Meaning", "elements": [snapshot]}
    validate_completeness(files(tmp_path, article([lemma()], definitions=[meaning])))
