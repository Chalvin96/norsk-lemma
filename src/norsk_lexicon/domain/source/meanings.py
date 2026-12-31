"""Project the meaning model using English from the occurrence store."""

from norsk_lexicon.domain.english.rendering import export_segment, export_text
from norsk_lexicon.domain.source.model import render_norwegian, to_json


def build_meanings(view):
    return [_meaning_export(meaning, view) for meaning in view.occurrences.article.definitions]


def iter_meanings(definitions):
    for definition in definitions:
        yield definition
        yield from iter_meanings(
            [
                element
                for element in definition.get("elements", [])
                if element.get("type") == "Meaning"
            ]
            if "elements" in definition
            else definition.get("definitions", [])
        )


def explanation_rows(export):
    """Iterate explanation rows for review and other read-only projections."""
    for meaning in iter_meanings(export.get("definitions", [])):
        if "elements" in meaning:
            explanations = [
                element for element in meaning["elements"] if element["type"] == "Explanation"
            ]
            examples = [
                dict(
                    element["quote"],
                    no=element["quote"]["text"],
                    en=element["quote"]["translation"],
                )
                for element in meaning["elements"]
                if element["type"] == "Example"
            ]
            for index, explanation in enumerate(explanations):
                yield dict(
                    explanation["content"],
                    source_id=meaning["source_id"],
                    path=meaning["path"],
                    examples=examples if index == 0 else [],
                )
            continue
        if "explanations" not in meaning:
            yield meaning
            continue
        for index, explanation in enumerate(meaning["explanations"]):
            yield dict(
                explanation,
                source_id=meaning["source_id"],
                path=meaning.get("path"),
                examples=meaning["examples"] if index == 0 else [],
            )


def _meaning_export(meaning, view):
    exported = {
        "source_id": meaning.source_id,
        "path": meaning.path,
        "position": meaning.position,
        "explanations": [_explanation_export(e, meaning.path, view) for e in meaning.explanations],
        "examples": [_example_export(e, meaning.path, view) for e in meaning.examples],
        "definitions": [_meaning_export(child, view) for child in meaning.definitions],
    }
    if meaning.has_sub_definition:
        exported["sub_definition"] = meaning.sub_definition
    if meaning.retained:
        exported["source_elements"] = [
            {"position": item.position, "source": to_json(item.source)} for item in meaning.retained
        ]
    return exported


def _explanation_export(explanation, path, view):
    occurrence = view.occurrences.by_address.get(("definition", path, explanation.position))
    exported = (
        export_text(occurrence, view)
        if occurrence is not None
        else {
            "text": render_norwegian(explanation.segments).text,
            "segments": [export_segment(segment) for segment in explanation.segments],
        }
    )
    exported["position"] = explanation.position
    if explanation.is_context:
        exported["is_context"] = True
    if explanation.has_usage:
        exported["usage"] = to_json(explanation.usage)
    return exported


def _example_export(example, path, view):
    occurrence = view.occurrences.get_occurrence("example", path, example.position)
    exported = export_text(occurrence, view)
    exported["no"] = exported.pop("text")
    exported["en"] = exported.pop("translation")
    exported["position"] = example.position
    exported["explanation_index"] = example.explanation_index
    if example.clarification is not None:
        occurrence = view.occurrences.get_occurrence("clarification", path, example.position)
        exported["clarification"] = export_text(occurrence, view)
    if example.xrefs:
        exported["xrefs"] = to_json(example.xrefs)
    return exported
