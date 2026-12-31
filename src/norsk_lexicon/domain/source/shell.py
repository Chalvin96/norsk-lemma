"""Sub-article pointers for articles without meanings of their own."""

from norsk_lexicon.domain.source.model import Meaning, render_norwegian


def collect_sub_article_pointers(article, lookup):
    """Return direct retained children in source order only for shell articles."""
    meanings = list(_collect_meanings(article.definitions))
    if any(
        render_norwegian(explanation.segments).text.strip()
        for meaning in meanings
        for explanation in meaning.explanations
    ) or any(
        render_norwegian(example.quote).text.strip()
        for meaning in meanings
        for example in meaning.examples
    ):
        return []
    pointers = []
    for source in _collect_sub_articles(article.definitions):
        child = source.get("article") or {}
        article_id = source.get("article_id", child.get("article_id"))
        lemmas = source.get("lemmas") or child.get("lemmas")
        if not lemmas:
            lemmas = (lookup(article_id) or {}).get("lemmas", [])
        for lemma in lemmas:
            spelling = lemma if isinstance(lemma, str) else lemma.get("lemma")
            pointer = {"article_id": article_id, "lemma": spelling}
            if spelling and pointer not in pointers:
                pointers.append(pointer)
    return pointers


def _collect_meanings(meanings):
    for meaning in meanings:
        yield meaning
        yield from _collect_meanings(meaning.definitions)


def _collect_sub_articles(meanings):
    for meaning in meanings:
        elements = sorted(
            (*meaning.retained, *meaning.definitions), key=lambda element: element.position
        )
        for element in elements:
            if isinstance(element, Meaning):
                yield from _collect_sub_articles((element,))
            elif element.source.get("type_") == "sub_article":
                yield element.source
