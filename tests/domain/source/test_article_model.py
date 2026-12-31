"""Meaning-model goldens and fail-closed mutations from the frozen source snapshot."""

import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.english.view import build_article_view
from norsk_lexicon.domain.source.concepts import ConceptCatalog, load_concept_catalog
from norsk_lexicon.domain.source.errors import SourceMarkupError
from norsk_lexicon.domain.source.interpret import (
    SourcePath,
    parse_article,
    parse_element,
    parse_item,
)
from norsk_lexicon.domain.source.meanings import build_meanings
from norsk_lexicon.domain.source.model import (
    Fraction,
    Prose,
    Qualifier,
    Reference,
    UsageNote,
    render_norwegian,
)

FIXTURES = Path(__file__).resolve().parents[2] / "testdata/article_model"
ARTICLE_IDS = (10335, 112001, 28931, 113739, 1203, 77)
LOCATION = SourcePath(112001, "0/0")


def source(aid):
    return json.loads((FIXTURES / f"{aid}.source.json").read_bytes())


@pytest.mark.parametrize(
    "mutation",
    [
        "drop_el",
        "jf_to_inline_text",
        "delete_fraction",
        "extra_placeholder",
        "missing_placeholder",
        "unknown_concept",
        "zero_denominator",
        "nested_qualifier",
    ],
)
def test_source_mutations_fail_closed_with_article_and_path(mutation):
    el = {"type_": "entity", "id": "el"}
    jf = {"type_": "relation", "id": "jf"}
    fraction = {"type_": "fraction", "numerator": 1, "denominator": 2}
    element = _element(el, jf, fraction)
    if mutation == "drop_el":
        element["items"].pop(0)
    elif mutation == "jf_to_inline_text":
        element["items"][1] = {"type_": "text", "text": "jamfør"}
    elif mutation == "delete_fraction":
        element["items"].pop()
    elif mutation == "extra_placeholder":
        element["content"] += "$"
    elif mutation == "missing_placeholder":
        element["content"] = element["content"].replace("$", "", 1)
    elif mutation == "unknown_concept":
        el["id"] = "unknown-concept"
    elif mutation == "zero_denominator":
        fraction["denominator"] = 0
    else:
        element = _element(
            {"type_": "label", "content": "$", "items": [{"type_": "label", "text": "nested"}]}
        )
    with pytest.raises(SourceMarkupError, match=r"article 112001 path 0/0"):
        parse_element(element, LOCATION)


def test_nested_model_qualifiers_are_rejected_at_any_depth():
    inner = Qualifier(("fys",), "$", (Prose("i fysikk"),))
    with pytest.raises(SourceMarkupError, match="nested qualifier"):
        Qualifier((), "$", (UsageNote((inner,)),))


@pytest.mark.parametrize(
    "item",
    [
        {"type_": "fraction", "numerator": 1},
        {"type_": "fraction", "numerator": "no", "denominator": 2},
        {"type_": "fraction", "numerator": True, "denominator": 2},
        {"type_": "fraction", "numerator": 1, "denominator": "00"},
        {
            "type_": "fraction",
            "numerator": 1,
            "denominator": 2,
            "items": [{"type_": "entity", "id": "el"}],
        },
        {"type_": "article_ref", "lemmas": [{"lemma": "ord"}]},
        {"type_": "unknown-item"},
    ],
)
def test_malformed_items_fail_closed(item):
    with pytest.raises(SourceMarkupError, match=r"article 112001 path 0/0"):
        parse_item(item, LOCATION)


def test_inline_concepts_keep_their_class_and_identity():
    segments = parse_element(
        _element({"type_": "entity", "id": "el"}, {"type_": "relation", "id": "jf"})
    )
    concepts = [
        segment for segment in segments if isinstance(segment, Prose) and segment.concept_id
    ]
    assert [(segment.concept_id, segment.concept_class) for segment in concepts] == [
        ("el", "relation"),
        ("jf", "relation"),
    ]
    assert render_norwegian(segments).text == "eller jamfør"


def test_missing_inline_concept_in_custom_table_fails_closed():
    with pytest.raises(SourceMarkupError, match="unknown concept id: 'el'"):
        parse_element(_element({"type_": "entity", "id": "el"}), LOCATION, ConceptCatalog({}))


def test_unknown_concept_lookup_is_an_error():
    with pytest.raises(SourceMarkupError, match="unknown concept"):
        load_concept_catalog().concept("unknown-concept")


def test_model_is_frozen_and_detached_from_source_english():
    raw = source(112001)
    raw["body"]["definitions"][0]["elements"][0]["translation"] = "English sentinel"
    article = parse_article(raw)
    segments = article.definitions[0].explanations[0].segments
    ref = next(segment for segment in segments if isinstance(segment, Reference))
    before = render_norwegian(segments)
    raw["body"]["definitions"][0]["elements"][0]["items"][1]["lemmas"][0]["lemma"] = "changed"
    assert render_norwegian(segments) == before
    assert "English sentinel" not in repr(article)
    with pytest.raises(FrozenInstanceError):
        article.article_id = 9
    with pytest.raises(TypeError):
        ref.lemmas[0]["lemma"] = "changed"


def test_nested_reference_and_inset_spans_count_unicode_characters():
    ref = {"type_": "article_ref", "article_id": 9, "lemmas": [{"lemma": "blå"}]}
    element = _element({"type_": "quote_inset", "content": "æ $!", "items": [ref]}, content="Ø $ å")
    rendering = render_norwegian(parse_element(element))
    assert rendering.text == "Ø æ blå! å"
    assert [(ref.start, ref.end, ref.text) for ref in rendering.references] == [(4, 7, "blå")]
    assert [(inset.start, inset.end, inset.text) for inset in rendering.insets] == [
        (2, 8, "æ blå!")
    ]


def test_fraction_and_all_scoped_segment_types_render():
    items = [
        {"type_": kind, "text": "æ"}
        for kind in ("usage", "superscript", "subscript", "pronunciation_guide", "quote_inset")
    ]
    items += [
        {"type_": "fraction", "numerator": "01", "denominator": "02"},
        {"type_": "language", "id": "eng"},
    ]
    segments = parse_element(_element(*items))
    assert any(isinstance(segment, Fraction) for segment in segments)
    assert render_norwegian(segments).text == "æ æ æ æ æ 01/02 engelsk"


def test_unknown_tree_element_blocks_entire_article():
    raw = source(112001)
    raw["body"]["definitions"][0]["elements"].append({"type_": "unknown-element"})
    with pytest.raises(SourceMarkupError, match=r"article 112001 path 0/1 unknown element"):
        build_meanings(build_article_view(raw, EnglishStore({}), lambda aid: None))


@pytest.mark.parametrize("part", ["clarification", "xref"])
@pytest.mark.parametrize("empty_quote", [False, True])
def test_example_metadata_is_validated_even_without_rendered_quote(part, empty_quote):
    raw = source(112001)
    example = {"type_": "example", "quote": {"content": "" if empty_quote else "ord"}}
    if part == "clarification":
        example["explanation"] = _element({"type_": "entity", "id": "unknown"})
    else:
        example["xrefs"] = [{"type_": "article_ref", "lemmas": [{"lemma": "ord"}]}]
    raw["body"]["definitions"][0]["elements"].append(example)
    with pytest.raises(SourceMarkupError, match=r"article 112001 path 0/1"):
        parse_article(raw)


def test_relabeling_jf_as_supported_inline_usage_fails_closed():
    item = {"type_": "usage", "id": "jf", "text": "jamfør"}
    with pytest.raises(SourceMarkupError, match="unsupported usage item keys"):
        parse_element(_element(item), LOCATION)


def test_retained_source_is_immutable_and_english_free():
    raw = source(112001)
    retained = {
        "type_": "sub_article",
        "article_id": 9,
        "intro": "uttrykk",
        "article": {"body": {"definitions": []}, "primary_translation": "English sentinel"},
    }
    raw["body"]["definitions"][0]["elements"].append(retained)
    article = parse_article(raw)
    context = article.definitions[0].retained[0]
    retained["intro"] = "changed"
    assert context.source["intro"] == "uttrykk"
    assert "English sentinel" not in repr(article)
    with pytest.raises(TypeError):
        context.source["intro"] = "changed"


def test_null_sub_definition_presence_survives():
    raw = source(112001)
    raw["body"]["definitions"][0]["sub_definition"] = None
    assert (
        build_meanings(build_article_view(raw, EnglishStore({}), lambda aid: None))[0][
            "sub_definition"
        ]
        is None
    )


@pytest.mark.parametrize(
    "container,kind", [("etymology", "etymology_reference"), ("pronunciation", "pronunciation")]
)
def test_projection_markup_is_validated_without_changing_export(container, kind):
    raw = source(112001)
    raw["body"][container] = [{"type_": kind, **_element({"type_": "entity", "id": "unknown"})}]
    with pytest.raises(SourceMarkupError, match=f"article 112001 path {container}/0"):
        parse_article(raw)


@pytest.mark.parametrize(
    "entry",
    [
        [],
        {"el": "eller"},
        {"el": {"expansion": "eller"}},
        {"el": {"class": "unknown-class", "expansion": "eller"}},
        {"el": {"class": [], "expansion": "eller"}},
        {"el": {"class": "relation", "expansion": 9}},
        {"el": {"class": "relation", "expansion": "eller", "extra": True}},
    ],
)
def test_concept_loader_rejects_malformed_tables(tmp_path, monkeypatch, entry):
    import norsk_lexicon.domain.source.concepts as concepts

    path = tmp_path / "concepts.json"
    path.write_text(json.dumps(entry))
    monkeypatch.setattr(concepts, "K_CONCEPTS_PATH", path)
    load_concept_catalog.cache_clear()
    try:
        with pytest.raises(SourceMarkupError, match="concept"):
            load_concept_catalog()
    finally:
        load_concept_catalog.cache_clear()


def test_concept_loader_rejects_missing_table(tmp_path, monkeypatch):
    import norsk_lexicon.domain.source.concepts as concepts

    monkeypatch.setattr(concepts, "K_CONCEPTS_PATH", tmp_path / "missing.json")
    load_concept_catalog.cache_clear()
    try:
        with pytest.raises(SourceMarkupError, match="cannot load concept catalog"):
            load_concept_catalog()
    finally:
        load_concept_catalog.cache_clear()


def test_xref_english_stays_outside_the_model_and_survives_export():
    raw = source(112001)
    xref = {
        "type_": "article_ref",
        "article_id": 9,
        "lemmas": [{"lemma": "ord", "translation": "English sentinel"}],
    }
    raw["body"]["definitions"][0]["elements"].append(
        {"type_": "example", "quote": {"content": "et ord"}, "xrefs": [xref]}
    )
    article = parse_article(raw)
    assert "English sentinel" not in repr(article)
    assert build_meanings(build_article_view(raw, EnglishStore({}), lambda aid: None))[0][
        "examples"
    ][0]["xrefs"] == [{**xref, "lemmas": [{"lemma": "ord"}]}]


def _element(*items, content=None):
    return {
        "content": content if content is not None else " ".join("$" for _ in items),
        "items": list(items),
    }
