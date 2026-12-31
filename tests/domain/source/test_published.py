from norsk_lexicon.domain.source.published import (
    embedded_article_ids,
    parse_published_list,
    published_closure,
    reference_targets,
)


def ref(article_id, lemma="x", **extra):
    return {"type_": "article_ref", "article_id": article_id, "lemmas": [{"lemma": lemma}], **extra}


def article(article_id, elements=(), **extra):
    body = {"definitions": [{"type_": "definition", "elements": list(elements)}]}
    return {"article_id": article_id, "lemmas": [{"lemma": "a"}], "body": body, **extra}


def sub_article(article_id, inner=()):
    return {"type_": "sub_article", "article_id": article_id, "article": article(article_id, inner)}


def test_parse_published_list_returns_ids() -> None:
    assert parse_published_list([[1, "a", 2, "t"], [5, "b", 1, "t"]]) == {1, 5}


def test_parse_published_list_rejects_malformed_entry() -> None:
    for bad in ([], [["x"]], [[True]], {"1": 2}):
        try:
            parse_published_list(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad!r}")


def test_closure_keeps_inline_sub_articles_recursively_and_drops_unlisted_ones() -> None:
    nested = sub_article(30)
    parent = article(10, [sub_article(20, [nested])])
    data = {10: parent, 20: article(20), 99: article(99)}

    result = published_closure(frozenset({10}), data.get)

    assert result == {10, 20, 30}


def test_closure_follows_embedded_ids_of_unlisted_standalone_file() -> None:
    data = {10: article(10, [sub_article(20)]), 20: article(20, [sub_article(21)])}

    assert published_closure(frozenset({10}), data.get) == {10, 20, 21}


def test_embedded_article_ids_requires_embedded_article_body() -> None:
    assert list(embedded_article_ids([{"type_": "sub_article", "article_id": 7}])) == []


def test_reference_targets_finds_links_at_any_depth() -> None:
    value = article(
        5, [{"type_": "explanation", "content": "$", "items": [ref(2)]}, sub_article(3)]
    )

    assert sorted(reference_targets(value)) == [2]


def test_list_requires_complete_typed_rows():
    import pytest

    for entry in ([1], [1, "a", "revision", "t"], [0, "a", 1, "t"], [1, None, 1, "t"]):
        with pytest.raises(ValueError, match="published article list"):
            parse_published_list([entry])
