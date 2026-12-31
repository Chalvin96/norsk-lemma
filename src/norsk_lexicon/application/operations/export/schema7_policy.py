"""Export-only presentation decisions. Never import this module from packet construction."""

import re
import unicodedata
from functools import cache

from norsk_lexicon.resources import load_resource_json


class PresentationReviewRequired(ValueError):
    pass


@cache
def load_policy():
    return load_resource_json("policy/schema7_presentation.json")


def signature(raw):
    return {"content": raw.get("content", ""), "items": raw.get("items") or []}


def normalized(text):
    return " ".join(text.casefold().split())


def explanation_role(raw, inline, *, policy=None):
    policy = load_policy() if policy is None else policy
    if bool(raw.get("is_context")) or (
        raw.get("content", "").strip() == "$"
        and bool(raw.get("items"))
        and all(
            item.get("type_") in {"domain", "grammar", "temporal", "language"}
            for item in raw["items"]
        )
    ):
        return {"role": "context"}
    gaps = [""]
    flat = True
    for segment in inline["segments"]:
        if segment["type"] == "Reference":
            gaps.append("")
        elif segment["type"] == "Text":
            gaps[-1] += segment["text"]
        else:
            flat = False
            break
    if flat and len(gaps) > 1:
        frame = normalized(gaps[0])
        relation = policy["pointer_frames"].get(frame)
        if relation:
            middle = [normalized(gap) for gap in gaps[1:-1]]
            terminal = normalized(gaps[-1])
            if all(gap in policy["target_joins"] for gap in middle) and terminal in {"", ",", ";"}:
                return {
                    "role": "pointer",
                    "pointer": {
                        "relation": relation,
                        "target_joins": [policy["target_joins"][gap] for gap in middle],
                    },
                }
            # Clauses containing further prose remain content. A single unapproved
            # separator is a new navigation shape requiring review.
            if any(gap.lstrip(",; ") in policy["pointer_frames"] for gap in middle):
                return {"role": "content"}
            if terminal in {"", ",", ";"} and any(
                gap not in policy["target_joins"] and ";" not in gap and ":" not in gap
                for gap in middle
            ):
                raise PresentationReviewRequired(f"unreviewed pointer separators: {middle!r}")
    if not inline["references"]:
        for label in policy["labels"]:
            if inline["text"] == label["text"]:
                if not any(signature(raw) == row["source"] for row in label["signatures"]):
                    raise PresentationReviewRequired(f"unreviewed label signature: {raw!r}")
                return {"role": "label"}
        if (
            inline["text"].endswith(":")
            and inline["text"] not in policy["content_colon_exceptions"]
        ):
            raise PresentationReviewRequired(
                f"unreviewed colon-ending explanation: {inline['text']!r}"
            )
    return {"role": "content"}


def expression_forms(lemma, article_id, *, policy=None):
    policy = load_policy() if policy is None else policy
    for exception in policy["expression_exceptions"]:
        if lemma == exception["lemma"] and article_id == exception["article_id"]:
            forms = exception["forms"]
            return {"primary_display_form": forms[0], "alternative_forms": forms[1:]}
    forms = [""]
    cursor = 0
    for match in re.finditer(r"\[([^\[\]]+)\]", lemma):
        literal = lemma[cursor : match.start()]
        if any(char in literal for char in "[]|"):
            raise PresentationReviewRequired(f"unreviewed expression notation: {lemma!r}")
        branches = [branch.strip(" ") for branch in match[1].split("|")]
        if len(branches) < 2 or any(not branch or "/" in branch for branch in branches):
            raise PresentationReviewRequired(f"unreviewed expression branches: {lemma!r}")
        forms = [prefix + literal + branch for prefix in forms for branch in branches]
        cursor = match.end()
    suffix = lemma[cursor:]
    if any(char in suffix for char in "[]|"):
        raise PresentationReviewRequired(f"unreviewed expression notation: {lemma!r}")
    forms = list(
        dict.fromkeys(
            unicodedata.normalize("NFC", re.sub(" +", " ", form + suffix).strip(" "))
            for form in forms
        )
    )
    return {"primary_display_form": forms[0], "alternative_forms": forms[1:]}


def compound_intro_english(raw, *, policy=None):
    policy = load_policy() if policy is None else policy
    for row in policy["compound_intros"]:
        if signature(raw) == row["source"]:
            return {"translation": row["english"], "translation_status": "editorial"}
    raise PresentationReviewRequired(f"unreviewed compound intro: {raw!r}")
