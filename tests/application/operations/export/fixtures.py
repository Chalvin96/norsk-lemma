"""Authored English for source fixtures."""

import copy

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.domain.english.occurrences import collect_article_occurrences
from norsk_lexicon.domain.english.store import English, EnglishStore
from tests.source_fixtures import admit_all


def build_with_english(raw, article_id):
    raw = copy.deepcopy(raw)
    raw["article_id"] = article_id
    return build_lemma(
        raw,
        EnglishStore(build_cells(raw)),
        article_id,
        lookup=admit_all({article_id: raw}.get),
    )


def build_cells(raw, payload=None):
    sources = {
        (o.key.kind, o.key.path, o.key.position): o for o in collect_article_occurrences(raw).items
    }
    translations = {
        ("headword", "lemmas", index): lemma.get("primary_translation")
        for index, lemma in enumerate(raw.get("lemmas", []))
    }

    def walk(elements, parent_path=""):
        for position, element in enumerate(elements):
            if not isinstance(element, dict):
                continue
            kind = element.get("type_")
            path = f"{parent_path}/{position}" if parent_path else str(position)
            if kind == "definition":
                walk(element.get("elements", []), path)
            elif kind == "explanation":
                translations[("definition", parent_path, position)] = element.get("translation")
            elif kind == "example":
                translations[("example", parent_path, position)] = element.get("en")
                translations[("clarification", parent_path, position)] = element.get(
                    "explanation_en"
                )

    walk(raw.get("body", {}).get("definitions", []))
    if payload is not None:
        for index, lemma in enumerate(payload.get("lemmas", [])):
            translations[("headword", "lemmas", index)] = lemma.get("primary_translation")

        def walk_export(meanings):
            for meaning in meanings:
                path = meaning["path"]
                for row in meaning.get("explanations", []):
                    translations[("definition", path, row["position"])] = row.get("translation")
                for row in meaning.get("examples", []):
                    translations[("example", path, row["position"])] = row.get("en")
                    translations[("clarification", path, row["position"])] = row.get(
                        "explanation_en"
                    )
                walk_export(meaning.get("definitions", []))

        walk_export(payload.get("definitions", []))
    return {
        sources[address].key: English(english, "editorial")
        for address, english in translations.items()
        if english and address in sources and sources[address].is_translatable
    }
