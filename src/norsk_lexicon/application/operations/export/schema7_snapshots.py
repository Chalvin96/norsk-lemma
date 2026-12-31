"""Copy emitted standalone English into source-identical snapshot fields.

A snapshot stays a copy of the local source: it carries no pronunciation or recordings,
which live on the expression's own Article (follow its `article_id`).
"""

from copy import deepcopy

from norsk_lexicon.domain.source.segments import plain_inline

K_ENGLISH_FIELDS = frozenset(
    {"headword", "translation", "translation_status", "translation_reason", "english_segments"}
)


def populate_snapshot_english(local, standalone):
    """Copy identical fields, retaining local Norwegian when child structure changed."""
    _populate(local, standalone, list(_collect_fields(standalone)))


def overlay_snapshot_english(local, translated, occurrences, values):
    for occurrence in occurrences.items:
        key = occurrence.key
        if values[key].text is None:
            continue
        if key.kind == "headword":
            path = ["lemmas", key.position]
        else:
            indices = [int(part) for part in key.path.split("/")]
            path = ["definitions", indices[0]]
            for index in indices[1:]:
                path.extend(["elements", index])
            path.extend(
                [
                    "elements",
                    key.position,
                    {"definition": "content", "example": "quote", "clarification": "clarification"}[
                        key.kind
                    ],
                ]
            )
        dest, source = local, translated
        for part in path:
            dest, source = dest[part], source[part]
        for field in K_ENGLISH_FIELDS:
            dest.pop(field, None)
            if field in source:
                dest[field] = deepcopy(source[field])
        for target_ref, source_ref in zip(
            dest.get("references", []), source.get("references", []), strict=True
        ):
            target_ref["english_span"] = deepcopy(source_ref.get("english_span"))


def _populate(local, standalone, fields, kind=None):
    if isinstance(local, list):
        candidates = standalone if isinstance(standalone, list) else []
        for index, child in enumerate(local):
            _populate(child, candidates[index] if index < len(candidates) else None, fields, kind)
    elif isinstance(local, dict):
        candidate = standalone if isinstance(standalone, dict) else {}
        if "translation_status" in local:
            source = _source(local)
            match = "translation_status" in candidate and source == _source(candidate)
            if not match:
                matches = [
                    field for role, field in fields if role == kind and _source(field) == source
                ]
                if len(matches) == 1:
                    candidate, match = matches[0], True
            for key in K_ENGLISH_FIELDS:
                local.pop(key, None)
            local.update(translation_status="pending")
            local["headword" if "lemma" in local else "translation"] = None
            if match:
                local.update(
                    {
                        key: deepcopy(value)
                        for key, value in candidate.items()
                        if key in K_ENGLISH_FIELDS
                    }
                )
            for index, reference in enumerate(local.get("references", [])):
                reference.pop("english_span", None)
                other = candidate["references"][index] if match else {}
                if "english_span" in other:
                    reference["english_span"] = deepcopy(other["english_span"])
                elif not match:
                    reference["english_span"] = None
        for key, child in local.items():
            if key not in K_ENGLISH_FIELDS | {"display_article"}:
                _populate(child, candidate.get(key), fields, key)


def _collect_fields(value, kind=None):
    if isinstance(value, list):
        for child in value:
            yield from _collect_fields(child, kind)
    elif isinstance(value, dict):
        if "translation_status" in value:
            yield kind, value
        for key, child in value.items():
            if key not in K_ENGLISH_FIELDS | {"display_article"}:
                yield from _collect_fields(child, key)


def _source(value):
    if "lemma" in value:
        return value["lemma"], value.get("display") or plain_inline(value["lemma"])
    return (
        value.get("text"),
        value.get("segments"),
        [
            {key: child for key, child in reference.items() if key != "english_span"}
            for reference in value.get("references", [])
        ],
    )
