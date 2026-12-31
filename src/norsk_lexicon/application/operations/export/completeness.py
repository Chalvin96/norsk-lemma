"""Release gate: every exported word is complete.

Every lemma, whether a word, a multiword lemma or a fixed expression, needs English, IPA
and a recording. There are no exceptions.
Each article needs definition content: an example, compound list, fixed expression or
an explanation that is not a pointer or context label. Snapshots inside a parent are
copies; only each file's own Article is checked.
"""

from __future__ import annotations

import json
from collections import Counter

K_CONTENT_ELEMENTS = frozenset({"Example", "CompoundList", "FixedExpression"})
K_EXAMPLE_LIMIT = 5


def has_definition_content(elements) -> bool:
    for element in elements:
        kind = element.get("type")
        if kind == "Meaning" and has_definition_content(element.get("elements", [])):
            return True
        if kind in K_CONTENT_ELEMENTS or (
            kind == "Explanation"
            and element.get("role") == "content"
            and element.get("content", {}).get("text", "").strip()
        ):
            return True
    return False


def is_expression_like(lemma: dict) -> bool:
    """A fixed expression or any lemma of several words: IPA there depends on every token."""
    return bool(lemma.get("is_sub_article")) or " " in lemma.get("lemma", "").strip()


def validate_completeness(files) -> dict[str, int]:
    """Reject the first incomplete words with a count per missing part; return coverage counts."""
    problems: dict[str, list[str]] = {}
    summary: Counter[str] = Counter()
    for name, path in sorted(files.items()):
        article = json.loads(path.read_bytes())
        for part, subject in _missing(article):
            problems.setdefault(part, []).append(f"{name}:{subject}")
        for lemma in article.get("lemmas", []):
            if is_expression_like(lemma):
                summary["expression_lemmas"] += 1
            else:
                summary["headword_lemmas"] += 1
        summary["articles"] += 1
    if problems:
        detail = "; ".join(
            f"{len(rows)} without {part} (e.g. {', '.join(rows[:K_EXAMPLE_LIMIT])})"
            for part, rows in sorted(problems.items())
        )
        raise ValueError(f"incomplete words in release: {detail}")
    return dict(summary)


def _missing(article: dict) -> list[tuple[str, str]]:
    missing = []
    if not has_definition_content(article.get("definitions", [])):
        missing.append(("definition content", "article"))
    shell = bool(article.get("points_to"))
    for lemma in article.get("lemmas", []):
        name = lemma.get("lemma", "")
        if not shell and not lemma.get("headword"):
            missing.append(("headword English", name))
        if not (lemma.get("audio") or {}).get("lemma"):
            missing.append(("audio", name))
        if not any(pron.get("ipa") for pron in lemma.get("pronunciation", [])):
            missing.append(("IPA", name))
    return missing
