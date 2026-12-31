from __future__ import annotations

import re
from copy import deepcopy

from norsk_lexicon.application.operations.export.publication import remove_excluded_references
from norsk_lexicon.application.operations.export.schema7_meanings import project_meanings
from norsk_lexicon.application.operations.export.schema7_policy import expression_forms
from norsk_lexicon.application.operations.export.schema7_snapshots import (
    overlay_snapshot_english,
    populate_snapshot_english,
)
from norsk_lexicon.application.operations.export.schema7_tables import build_presentation
from norsk_lexicon.domain.english.occurrences import (
    K_SNAPSHOT_SEGMENT,
    Occurrence,
    collect_article_occurrences,
)
from norsk_lexicon.domain.english.status import translation_status
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.domain.english.view import ArticleView, build_article_view
from norsk_lexicon.domain.source.constants import K_KNOWN_POS, K_UD_TAG_ALIASES
from norsk_lexicon.domain.source.segments import project_display, project_etymology
from norsk_lexicon.domain.source.shell import collect_sub_article_pointers
from norsk_lexicon.domain.source.source import SourceLookup
from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE, load_article_store


def build_lemma(raw_dict, store, article_id, *, lookup: SourceLookup, definition_order=None):
    def project_snapshot(local, parent_id, coordinate, prefix=""):
        marker = prefix + K_SNAPSHOT_SEGMENT + coordinate + "/"
        child_id = local["article_id"]
        child_store = load_article_store(K_DEFAULT_STORE, child_id) if store is None else store
        local = {**local, "_parent_article_id": parent_id}
        occurrences = collect_article_occurrences(local)
        values = {}
        for occurrence in occurrences.items:
            key = occurrence.key
            parent_key = Occurrence(
                *root_view.occurrences.identity, key.kind, marker + key.path, key.position
            )
            values[key] = root_view.values.get(parent_key, English(None, "generated"))
        view = ArticleView(occurrences, values)

        def projector(child, aid, coord):
            return project_snapshot(child, aid, coord, marker)

        translated = _project_lemma(local, view, child_id, lookup, projector)
        pending = ArticleView(
            occurrences, {o.key: English(None, "generated") for o in occurrences.items}
        )
        snapshot = _project_lemma(local, pending, child_id, lookup, projector)
        standalone = lookup(child_id)
        child = None
        if standalone:
            child_view = build_article_view(standalone, child_store, lookup)
            child = _project_lemma(
                standalone, child_view, child_id, lookup, lambda local, parent_id, coordinate: None
            )
        populate_snapshot_english(snapshot, child)
        overlay_snapshot_english(snapshot, translated, occurrences, values)
        return snapshot

    article_store = load_article_store(K_DEFAULT_STORE, article_id) if store is None else store
    view = build_article_view(raw_dict, article_store, lookup, definition_order=definition_order)
    root_view = view
    payload = _project_lemma(
        raw_dict, view, article_id, lookup, project_snapshot, definition_order=definition_order
    )
    remove_excluded_references(payload, lookup.admitted_ids)
    if payload.get("points_to"):
        for lemma in payload["lemmas"]:
            for field in ("headword", "translation_status", "translation_reason"):
                lemma.pop(field, None)
    return payload


def build_headword(english):
    import json

    if english.text is None:
        return None
    if not english.headword:
        return {"senses": [{"meaning_id": None, "translation": english.text}]}
    headword = json.loads(english.headword)
    result = {
        "senses": [
            {"meaning_id": row["meaning_id"], "translation": compose_translation(row)}
            for row in headword["senses"]
        ]
    }
    if "literal" in headword:
        result["literal"] = headword["literal"]
    return result


def compose_translation(row):
    equivalent, description = row.get("equivalent"), row.get("description")
    if equivalent is None:
        return description
    return equivalent if description is None else f"{equivalent} ({description})"


def _fallback_pos(raw, lemma) -> str:
    word_class = raw.get("word_class")
    if isinstance(word_class, str):
        word_class = K_UD_TAG_ALIASES.get(word_class, word_class)
        if word_class in K_KNOWN_POS:
            return word_class
    inflection_class = lemma.get("inflection_class") or ""
    first_class = inflection_class.split(",")[0].strip()
    if re.fullmatch(r"[mfn][1-9]", first_class):
        return "NOUN"
    if re.fullmatch(r"a[1-9]", first_class):
        return "ADJ"
    if re.fullmatch(r"v[1-9]|verb", first_class):
        return "VERB"
    if re.search(r"\s|\[[^]\s]+\|[^]\s]+\]", lemma.get("lemma", "")):
        return "EXPR"
    groups = (p.get("inflection_group") for p in lemma.get("paradigm_info", []))
    normalized_groups = (K_UD_TAG_ALIASES.get(group, group) for group in groups)
    return next((group for group in normalized_groups if group in K_KNOWN_POS), "UNKNOWN")


def _lemma_entry(raw, lemma, position, view):
    tags = [
        str(tag) for paradigm in lemma.get("paradigm_info", []) for tag in paradigm.get("tags", [])
    ]
    article_expression = raw.get("word_class") == "EXPR"
    any_expression = any(
        "EXPR" in p.get("tags", [])
        for lm in raw.get("lemmas", [])
        for p in lm.get("paradigm_info", [])
    )
    is_expression = "EXPR" in tags or (article_expression and not any_expression)
    normalized = [K_UD_TAG_ALIASES.get(tag, tag) for tag in tags]
    pos = "EXPR" if is_expression else next((tag for tag in normalized if tag in K_KNOWN_POS), None)
    if pos is None:
        pos = _fallback_pos(raw, lemma)
    is_expression = pos == "EXPR"
    occurrence = view.occurrences.get_occurrence("headword", "lemmas", position)
    english = view.get_value(occurrence.key)
    entry = {
        "lemma": lemma.get("lemma", ""),
        "hgno": lemma.get("hgno"),
        "pos": pos,
        "source_lemma_id": lemma.get("id"),
        "is_sub_article": raw.get("_parent_article_id") is not None
        or raw.get("article_type") == "SUB_ARTICLE"
        or is_expression,
        "headword": build_headword(english),
        "translation_status": translation_status(english),
        "paradigms": project_paradigms(lemma, position),
        "pronunciation": project_pronunciation(lemma),
    }
    display = project_display(lemma, "lemma")
    if display is not None:
        entry["display"] = display
    if "inflection_class" in lemma:
        entry["inflection_class"] = lemma["inflection_class"]
    if entry["is_sub_article"]:
        entry.update(expression_forms(entry["lemma"], raw["article_id"]))
    if english.reason:
        entry["translation_reason"] = english.reason
    return entry


def _project_lemma(raw_dict, view, article_id, lookup, project_snapshot, *, definition_order=None):
    payload = {
        "schema_version": 7,
        "id": {"source": "ordbokene", "value": article_id},
        "lemmas": [
            _lemma_entry(raw_dict, lemma, position, view)
            for position, lemma in enumerate(raw_dict.get("lemmas", []))
        ],
        "definitions": project_meanings(
            raw_dict,
            view=view,
            project_snapshot=lambda local, coordinate: project_snapshot(
                local, article_id, coordinate
            ),
        ),
        "presentation": build_presentation(raw_dict),
        "etymology": project_etymology(raw_dict),
    }
    if definition_order:
        paths = {}

        def collect_paths(meanings):
            for meaning in meanings:
                paths[meaning["source_id"]] = meaning["path"]
                collect_paths(
                    [element for element in meaning["elements"] if element["type"] == "Meaning"]
                )

        collect_paths(payload["definitions"])
        payload["enrichments"] = {
            "curated_sense_order": [paths[identity] for identity in definition_order]
        }
    pointers = collect_sub_article_pointers(view.occurrences.article, lookup)
    if pointers:
        payload["points_to"] = pointers
    return payload


def project_pronunciation(source):
    """Copy enriched IPA candidates; body respelling notes never enter this array."""
    return deepcopy(source.get("pronunciation") or [])


def project_paradigms(lemma, lemma_index):
    paradigms = []
    for index, source in enumerate(lemma.get("paradigm_info") or []):
        path = f"lemmas/{lemma_index}/paradigm_info/{index}"
        paradigm = {
            "path": path,
            "paradigm_id": source.get("paradigm_id"),
            "tags": deepcopy(source.get("tags") or []),
            "rows": [],
        }
        for key in ("inflection_group", "standardisation", "from", "to"):
            if key in source:
                paradigm[key] = source[key]
        for position, row in enumerate(source.get("inflection") or []):
            result = {
                "path": f"{path}/inflection/{position}",
                "word_form": row.get("word_form"),
                "tags": deepcopy(row.get("tags") or []),
            }
            display = project_display(row, "word_form")
            if display is not None:
                result["display"] = display
            if "pronunciation" in row:
                result["pronunciation"] = project_pronunciation(row)
            paradigm["rows"].append(result)
        paradigms.append(paradigm)
    return paradigms
