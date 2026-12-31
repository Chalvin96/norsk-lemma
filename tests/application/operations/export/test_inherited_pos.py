"""POS derivation for lemmas inherited from a parent article's evidence."""

from __future__ import annotations

import json
from pathlib import Path

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.source.io import explode
from tests.source_fixtures import PRODUCTIVE_BODY, admit_all, write_published_source


def test_referer_inheritance_from_adjective_parent(tmp_path: Path) -> None:
    # Single-word spelling (poppis): the parent homonym's word class applies.
    raw = _referer_setup(tmp_path, parent_tags=["ADJ", "Pos"], spelling="poppis")

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["lemma"] == "poppis"
    assert lemma["pos"] == "ADJ"
    assert lemma["is_sub_article"] is True
    assert lemma["source_lemma_id"] is None


def test_referer_inheritance_multi_word_spelling_is_expr(tmp_path: Path) -> None:
    # A referer says the parent mentions the child, not that they share a word
    # class: the noun parent reddhare must not make "ha harehjerte" a noun.
    raw = _referer_setup(tmp_path, parent_tags=["NOUN", "Masc"], spelling="ha harehjerte")

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["pos"] == "EXPR"
    assert lemma["is_sub_article"] is True


def test_referer_inheritance_from_expression_parent(tmp_path: Path) -> None:
    raw = _referer_setup(tmp_path, parent_tags=["EXPR"])

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["pos"] == "EXPR"


def test_referer_inheritance_from_adposition_parent(tmp_path: Path) -> None:
    # Single-word spelling (v, via the parent homonym ved).
    raw = _referer_setup(tmp_path, parent_tags=["ADP"], parent_hgno=2, spelling="v")

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["pos"] == "PREP"


def test_referer_inheritance_from_noun_parent(tmp_path: Path) -> None:
    raw = _referer_setup(tmp_path, parent_tags=["NOUN", "Masc"], spelling="arv")

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["pos"] == "NOUN"


def test_sub_article_inheritance_with_inline_word_class(tmp_path: Path) -> None:
    raw = _sub_article_setup(tmp_path, word_class="EXPR")

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["pos"] == "EXPR"
    assert lemma["source_lemma_id"] == 900


def test_sub_article_inheritance_without_word_class_defaults_to_expr(tmp_path: Path) -> None:
    raw = _sub_article_setup(tmp_path, word_class=None)

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["pos"] == "EXPR"


def test_sub_article_inheritance_with_adv_word_class_reads_adv(tmp_path: Path) -> None:
    # An explicit article-level word class is the article's own POS claim: with
    # no POS-bearing paradigm tag on the lemma, ADV surfaces ("på tide").
    raw = _sub_article_setup(tmp_path, word_class="ADV")

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["pos"] == "ADV"
    assert raw["word_class"] == "ADV"


def test_sub_article_inheritance_with_adp_word_class_normalises_alias(tmp_path: Path) -> None:
    # The article word class goes through the same UD alias normalisation the
    # paradigm tags use, so ADP reads PREP.
    raw = _sub_article_setup(tmp_path, word_class="ADP")

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["pos"] == "PREP"


def test_sub_article_inheritance_with_unknown_word_class_uses_expression(tmp_path: Path) -> None:
    # A word class that is not a known POS (here a stray boolean from the
    # source) never surfaces as a POS.
    raw = _sub_article_setup(tmp_path, word_class="false")

    lemma = _exported_lemma(tmp_path, raw)

    assert lemma["pos"] == "EXPR"


def _write_article(tmp_path: Path, article: dict) -> None:
    if not article.get("body", {}).get("definitions"):
        article["body"] = PRODUCTIVE_BODY
    write_published_source(tmp_path / f"{article['article_id']}.json", json.dumps(article))


def _referer_setup(
    tmp_path: Path,
    *,
    parent_tags: list[str],
    parent_hgno: int = 0,
    spelling: str = "inherited child",
) -> dict:
    parent = {
        "article_id": 100,
        "edit_state": "Eksisterende",
        "lemmas": [
            {
                "hgno": parent_hgno,
                "id": 7,
                "lemma": "parent",
                "paradigm_info": [{"tags": parent_tags}],
            }
        ],
        "referers": [{"article_id": 200, "hgno": parent_hgno, "lemma": spelling}],
        "body": {"definitions": []},
    }
    child = {
        "article_id": 200,
        "edit_state": "Eksisterende",
        "lemmas": [],
        "body": {"definitions": []},
    }
    _write_article(tmp_path, parent)
    _write_article(tmp_path, child)
    return dict(explode(tmp_path))[200]


def _sub_article_setup(tmp_path: Path, *, word_class: str | None) -> dict:
    sub = {
        "article_id": 300,
        "lemmas": [{"type_": "lemma", "hgno": 0, "id": 900, "lemma": "inherited child"}],
        "body": {},
        "article_type": "SUB_ARTICLE",
    }
    if word_class is not None:
        sub["word_class"] = word_class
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
    return dict(explode(tmp_path))[300]


def _exported_lemma(tmp_path: Path, raw: dict) -> dict:
    lookup = {raw["article_id"]: raw}
    parent = dict(explode(tmp_path))[100]
    lookup[100] = parent
    payload = build_lemma(raw, EnglishStore({}), raw["article_id"], lookup=admit_all(lookup))
    return payload["lemmas"][0]
