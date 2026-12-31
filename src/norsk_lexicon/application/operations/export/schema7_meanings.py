"""Ordered output projection; source parsing and English occurrence identities stay unchanged."""

from norsk_lexicon.application.operations.export.schema7_policy import (
    compound_intro_english,
    explanation_role,
)
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.domain.source.interpret import normalize_placement as normalize_placement
from norsk_lexicon.domain.source.segments import project_inline, project_reference


def project_meanings(raw, *, view=None, project_snapshot=None):
    def inline(source, kind, meaning_path, position):
        occurrence = (
            view.occurrences.by_address.get((kind, meaning_path, position))
            if view is not None
            else None
        )
        projected = project_inline(
            source,
            segments=occurrence.segments if occurrence is not None else None,
            english=view.get_value(occurrence.key)
            if occurrence is not None
            else English(None, "generated")
            if view is not None
            else None,
        )
        if not projected["text"].strip():
            for key in (
                "translation",
                "translation_status",
                "translation_reason",
                "english_segments",
            ):
                projected.pop(key, None)
        return projected

    def meaning(source, path):
        result = {"type": "Meaning", "source_id": source.get("id"), "path": path, "elements": []}
        if "sub_definition" in source:
            result["sub_definition"] = source["sub_definition"]
        for position, element in enumerate(source.get("elements") or []):
            coordinate = f"{path}/{position}"
            kind = element.get("type_")
            node = {"path": coordinate}
            if kind == "definition":
                node = meaning(element, coordinate)
            elif kind == "explanation":
                content = inline(element, "definition", path, position)
                node.update(
                    type="Explanation", content=content, **explanation_role(element, content)
                )
            elif kind == "example":
                node.update(
                    type="Example",
                    quote=inline(element.get("quote") or {}, "example", path, position),
                )
                clarification = element.get("explanation")
                if isinstance(clarification, (dict, str)):
                    source_clarification = (
                        clarification
                        if isinstance(clarification, dict)
                        else {"content": clarification}
                    )
                    projected = inline(source_clarification, "clarification", path, position)
                    if projected["text"].strip():
                        node["clarification"] = projected
            elif kind == "compound_list":
                intro = element.get("intro") or {}
                node.update(
                    type="CompoundList",
                    intro={**project_inline(intro), **compound_intro_english(intro)},
                    references=[],
                )
                if "list_type" in element:
                    node["list_type"] = element["list_type"]
                for target in element.get("elements") or []:
                    if target.get("type_") != "article_ref":
                        raise ValueError(f"unknown schema 7 compound target at {coordinate}")
                    node["references"].append(project_reference(target))
            elif kind == "sub_article":
                if project_snapshot is None:
                    raise ValueError(f"schema 7 requires local snapshot projector at {coordinate}")
                node.update(
                    type="FixedExpression",
                    article_id=element.get(
                        "article_id", (element.get("article") or {}).get("article_id")
                    ),
                    lemmas=[
                        word if isinstance(word, str) else word["lemma"]
                        for word in element.get("lemmas") or []
                    ],
                    intro=project_inline(element.get("intro") or {}),
                    display_article=project_snapshot(normalize_placement(element), coordinate),
                )
            else:
                raise ValueError(f"unknown schema 7 meaning element {kind!r} at {coordinate}")
            result["elements"].append(node)
        return result

    result = []
    for index, definition in enumerate(raw.get("body", {}).get("definitions") or []):
        if definition.get("type_") != "definition":
            raise ValueError(
                f"unknown schema 7 root meaning {definition.get('type_')!r} at {index}"
            )
        result.append(meaning(definition, str(index)))
    return result
