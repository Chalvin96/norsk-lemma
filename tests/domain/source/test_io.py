import json
from pathlib import Path

import norsk_lexicon.domain.source.io as io
from tests.source_fixtures import PRODUCTIVE_BODY, write_published_source


def test_build_sub_article_given_null_properties_does_not_crash() -> None:
    sub = {
        "article_id": 133359,
        "lemmas": [],
        "body": PRODUCTIVE_BODY,
        "article_type": "SUB_ARTICLE",
        "word_class": "",
        "properties": None,
    }
    result = io.build_sub_article(100495, sub)
    assert result["edit_state"] == "Eksisterende"


def test_explode_excludes_pa_vent_articles_by_owner_policy(tmp_path: Path) -> None:
    pending = {"article_id": 1, "edit_state": "På vent", "lemmas": [], "body": PRODUCTIVE_BODY}
    normal = {"article_id": 2, "edit_state": "Eksisterende", "lemmas": [], "body": PRODUCTIVE_BODY}
    write_published_source(tmp_path / "1.json", json.dumps(pending))
    write_published_source(tmp_path / "2.json", json.dumps(normal))

    result = io.explode(tmp_path)

    ids = [entry[0] for entry in result]
    assert 1 not in ids
    assert 2 in ids


def test_explode_includes_inline_sub_article_without_standalone_file(tmp_path: Path) -> None:
    sub = {
        "article_id": 999,
        "lemmas": [],
        "body": PRODUCTIVE_BODY,
        "article_type": "SUB_ARTICLE",
        "word_class": "",
        "properties": None,
    }
    parent = {
        "article_id": 100,
        "edit_state": "Eksisterende",
        "lemmas": [],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [{"type_": "sub_article", "article": sub}],
                }
            ]
        },
    }
    write_published_source(tmp_path / "100.json", json.dumps(parent))

    result = io.explode(tmp_path)

    ids = [entry[0] for entry in result]
    assert 100 in ids
    assert 999 in ids


def test_explode_inherited_referer_lemma_carries_parent_homonym_pos(tmp_path: Path) -> None:
    # Single-word spelling: the parent homonym's word class is real evidence
    # (poppis is an adjective because the referring parent utbredt is one).
    parent = _referer_parent(
        article_id=100,
        lemma="utbredt",
        tags=["ADJ", "Pos"],
        referer={"article_id": 200, "hgno": 0, "lemma": "poppis"},
    )
    child = {"article_id": 200, "edit_state": "Eksisterende", "lemmas": [], "body": {}}
    _write_article(tmp_path, parent)
    _write_article(tmp_path, child)

    raw = dict(io.explode(tmp_path))[200]

    assert raw["_parent_article_id"] == 100
    assert raw["lemmas"][0]["lemma"] == "poppis"
    assert raw["lemmas"][0]["paradigm_info"] == [{"tags": ["ADJ"]}]
    # A plain referer provides no article word class: no forced EXPR.
    assert "word_class" not in raw


def test_explode_inherited_referer_multi_word_spelling_is_expr(tmp_path: Path) -> None:
    # A referer says the parent mentions this spelling, not that they share a
    # word class: reddhare being a noun must not make "ha harehjerte" one.
    parent = _referer_parent(
        article_id=100,
        lemma="reddhare",
        tags=["NOUN", "Masc"],
        referer={"article_id": 200, "hgno": 0, "lemma": "ha harehjerte"},
    )
    child = {"article_id": 200, "edit_state": "Eksisterende", "lemmas": [], "body": {}}
    _write_article(tmp_path, parent)
    _write_article(tmp_path, child)

    raw = dict(io.explode(tmp_path))[200]

    assert raw["lemmas"][0]["paradigm_info"] == [{"tags": ["EXPR"]}]


def test_explode_inherited_referer_multi_word_spelling_ignores_homonym_evidence(
    tmp_path: Path,
) -> None:
    # Even when the parent homonym's word class is unambiguous (passiv, NOUN),
    # a multi-word referer spelling stays EXPR.
    parent = _referer_parent(
        article_id=100,
        lemma="passiv",
        tags=["NOUN", "Masc"],
        referer={"article_id": 200, "hgno": 0, "lemma": "passiv verbalform"},
    )
    parent["lemmas"][0]["hgno"] = 1
    child = {"article_id": 200, "edit_state": "Eksisterende", "lemmas": [], "body": {}}
    _write_article(tmp_path, parent)
    _write_article(tmp_path, child)

    raw = dict(io.explode(tmp_path))[200]

    assert raw["lemmas"][0]["paradigm_info"] == [{"tags": ["EXPR"]}]


def test_explode_inherited_referer_lemma_uses_single_homonym_parent(tmp_path: Path) -> None:
    # The referer hgno follows the citing article's numbering and can miss the
    # parent's homonyms; a single-homonym parent is still unambiguous.
    parent = _referer_parent(
        article_id=100,
        lemma="passiv",
        tags=["NOUN", "Masc"],
        referer={"article_id": 200, "hgno": 0, "lemma": "passivitet"},
    )
    parent["lemmas"][0]["hgno"] = 1
    child = {"article_id": 200, "edit_state": "Eksisterende", "lemmas": [], "body": {}}
    _write_article(tmp_path, parent)
    _write_article(tmp_path, child)

    raw = dict(io.explode(tmp_path))[200]

    assert raw["lemmas"][0]["paradigm_info"] == [{"tags": ["NOUN"]}]


def test_explode_inherited_referer_lemma_without_homonym_evidence(tmp_path: Path) -> None:
    parent = _referer_parent(
        article_id=100,
        lemma="ved",
        tags=["ADP"],
        referer={"article_id": 200, "hgno": 0, "lemma": "v"},
    )
    parent["lemmas"] = [
        {"hgno": 1, "id": 7, "lemma": "ved", "paradigm_info": [{"tags": ["NOUN"]}]},
        {"hgno": 2, "id": 8, "lemma": "ved", "paradigm_info": [{"tags": ["ADP"]}]},
    ]
    child = {"article_id": 200, "edit_state": "Eksisterende", "lemmas": [], "body": {}}
    _write_article(tmp_path, parent)
    _write_article(tmp_path, child)

    raw = dict(io.explode(tmp_path))[200]

    # Ambiguous homonym: no POS evidence, never a guess.
    assert "paradigm_info" not in raw["lemmas"][0]
    assert "word_class" not in raw


def test_explode_inherited_sub_article_carries_inline_word_class(tmp_path: Path) -> None:
    sub = {
        "article_id": 300,
        "lemmas": [{"type_": "lemma", "hgno": 0, "id": 900, "lemma": "til vanns"}],
        "body": {},
        "article_type": "SUB_ARTICLE",
        "word_class": "EXPR",
    }
    parent = {
        "article_id": 100,
        "edit_state": "Eksisterende",
        "lemmas": [{"hgno": 0, "id": 7, "lemma": "vann", "paradigm_info": [{"tags": ["NOUN"]}]}],
        "body": {
            "definitions": [
                {"type_": "definition", "elements": [{"type_": "sub_article", "article": sub}]}
            ]
        },
    }
    child = {"article_id": 300, "edit_state": "Eksisterende", "lemmas": [], "body": {}}
    _write_article(tmp_path, parent)
    _write_article(tmp_path, child)

    raw = dict(io.explode(tmp_path))[300]

    assert raw["_parent_article_id"] == 100
    assert raw["word_class"] == "EXPR"
    assert raw["lemmas"][0]["id"] == 900
    assert raw["lemmas"][0]["lemma"] == "til vanns"


def test_explode_inherited_sub_article_defaults_missing_word_class_to_expr(
    tmp_path: Path,
) -> None:
    sub = {
        "article_id": 300,
        "lemmas": [{"type_": "lemma", "hgno": 0, "id": 901, "lemma": "ha jour"}],
        "body": {},
        "article_type": "SUB_ARTICLE",
    }
    parent = {
        "article_id": 100,
        "edit_state": "Eksisterende",
        "lemmas": [],
        "body": {
            "definitions": [
                {"type_": "definition", "elements": [{"type_": "sub_article", "article": sub}]}
            ]
        },
    }
    child = {"article_id": 300, "edit_state": "Eksisterende", "lemmas": [], "body": {}}
    _write_article(tmp_path, parent)
    _write_article(tmp_path, child)

    raw = dict(io.explode(tmp_path))[300]

    assert raw["word_class"] == "EXPR"


def test_explode_keeps_own_word_class_over_inherited(tmp_path: Path) -> None:
    sub = {
        "article_id": 300,
        "lemmas": [{"type_": "lemma", "hgno": 0, "id": 900, "lemma": "på tide"}],
        "body": {},
        "article_type": "SUB_ARTICLE",
        "word_class": "ADV",
    }
    parent = {
        "article_id": 100,
        "edit_state": "Eksisterende",
        "lemmas": [],
        "body": {
            "definitions": [
                {"type_": "definition", "elements": [{"type_": "sub_article", "article": sub}]}
            ]
        },
    }
    child = {
        "article_id": 300,
        "edit_state": "Eksisterende",
        "word_class": "ADJ",
        "lemmas": [],
        "body": {},
    }
    _write_article(tmp_path, parent)
    _write_article(tmp_path, child)

    raw = dict(io.explode(tmp_path))[300]

    assert raw["word_class"] == "ADJ"


def test_explode_skips_inline_sub_article_when_standalone_file_exists(tmp_path: Path) -> None:
    sub = {
        "article_id": 999,
        "lemmas": [],
        "body": PRODUCTIVE_BODY,
        "article_type": "SUB_ARTICLE",
        "word_class": "",
        "properties": None,
    }
    parent = {
        "article_id": 100,
        "edit_state": "Eksisterende",
        "lemmas": [],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [{"type_": "sub_article", "article": sub}],
                }
            ]
        },
    }
    standalone = {
        "article_id": 999,
        "edit_state": "Eksisterende",
        "lemmas": [],
        "body": PRODUCTIVE_BODY,
    }
    write_published_source(tmp_path / "100.json", json.dumps(parent))
    write_published_source(tmp_path / "999.json", json.dumps(standalone))

    result = io.explode(tmp_path)

    # 999 appears exactly once (from its own standalone file, not as an exploded inline)
    ids = [entry[0] for entry in result]
    assert ids.count(999) == 1


def test_source_loading_requires_publication_list(tmp_path):
    import pytest

    (tmp_path / ".published-list").unlink(missing_ok=True)
    (tmp_path / "1.json").write_text(json.dumps({"article_id": 1, "lemmas": [{"lemma": "a"}]}))
    with pytest.raises(ValueError, match="published article list"):
        io.explode(tmp_path)


def test_source_loading_filters_unlisted_and_on_hold_but_keeps_other_states(tmp_path):
    (tmp_path / ".published-list").write_text(json.dumps([[1, "a", 1, "t"], [2, "b", 1, "t"]]))
    for aid, state in ((1, "På vent"), (2, "Utgått"), (3, "Eksisterende")):
        (tmp_path / f"{aid}.json").write_text(
            json.dumps(
                {
                    "article_id": aid,
                    "edit_state": state,
                    "lemmas": [{"lemma": "a"}],
                    "body": PRODUCTIVE_BODY,
                }
            )
        )
    assert {aid for aid, _ in io.explode(tmp_path)} == {2}


def test_admission_keeps_recursive_inline_children_only_from_admitted_parents(tmp_path):
    child = {"article_id": 20, "lemmas": [{"lemma": "barn"}], "body": PRODUCTIVE_BODY}
    nested = {"article_id": 21, "lemmas": [{"lemma": "indre"}], "body": PRODUCTIVE_BODY}
    child["body"] = {"definitions": [{"elements": [{"type_": "sub_article", "article": nested}]}]}
    for aid, state, sub in (
        (1, "Eksisterende", child),
        (2, "På vent", {**child, "article_id": 30}),
    ):
        raw = {
            "article_id": aid,
            "edit_state": state,
            "lemmas": [{"lemma": "forelder"}],
            "body": {"definitions": [{"elements": [{"type_": "sub_article", "article": sub}]}]},
        }
        write_published_source(tmp_path / f"{aid}.json", json.dumps(raw))
    assert {aid for aid, _ in io.explode(tmp_path)} == {1, 20, 21}


def _write_article(tmp_path: Path, article: dict) -> None:
    if not article.get("body", {}).get("definitions"):
        article["body"] = PRODUCTIVE_BODY
    write_published_source(tmp_path / f"{article['article_id']}.json", json.dumps(article))


def _referer_parent(*, article_id: int, lemma: str, tags: list[str], referer: dict) -> dict:
    return {
        "article_id": article_id,
        "edit_state": "Eksisterende",
        "lemmas": [{"hgno": 0, "id": 7, "lemma": lemma, "paradigm_info": [{"tags": tags}]}],
        "referers": [referer],
        "body": {"definitions": []},
    }
