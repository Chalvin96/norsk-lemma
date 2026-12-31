"""Typed meaning model (Norwegian, English-free) and its ``render_norwegian`` rendering.

An element (explanation, example quote, example clarification) is an ordered
tuple of segments. Literal prose and inline concept expansions share ``Prose``
segments; every other source item type has its own segment type. Reference and
quote-inset spans are render-time offsets into the rendered Norwegian text, so
``render_norwegian`` is the single producer of text and offsets/spans.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from norsk_lexicon.domain.source.errors import SourceMarkupError


@dataclass(frozen=True)
class Prose:
    """Norwegian prose, including inline concept expansions such as ``el``."""

    text: str
    concept_id: str | None = None
    concept_class: str | None = None


@dataclass(frozen=True)
class Reference:
    """A source link with its Norwegian anchor and target identities."""

    article_id: int
    definition_id: int | None
    lemmas: tuple[Mapping[str, object] | str, ...]
    word_form: str | None
    text: str


@dataclass(frozen=True)
class Fraction:
    numerator: int | str
    denominator: int | str
    text: str


@dataclass(frozen=True)
class UsageNote:
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class EmbeddedQuote:
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class LanguageTag:
    concept_id: str
    text: str


@dataclass(frozen=True)
class Superscript:
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class Subscript:
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class Pronunciation:
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class Qualifier:
    """Scoped usage qualifier: concept ids inside a literal frame.

    Recurring complete phrases come from the committed qualifier table.
    A qualifier never contains another qualifier at any nesting depth.
    """

    concept_ids: tuple[str, ...]
    frame: str
    segments: tuple[Segment, ...]

    def __post_init__(self) -> None:
        _reject_nested_qualifiers(self.segments)


Segment = (
    Prose
    | Reference
    | Fraction
    | UsageNote
    | EmbeddedQuote
    | LanguageTag
    | Superscript
    | Subscript
    | Pronunciation
    | Qualifier
)

_SCOPED = (UsageNote, EmbeddedQuote, Superscript, Subscript, Pronunciation, Qualifier)


@dataclass(frozen=True)
class LinkSpan:
    article_id: int
    definition_id: int | None
    lemmas: tuple[Mapping[str, object] | str, ...]
    word_form: str | None
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class QuoteSpan:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class RenderedText:
    text: str
    references: tuple[LinkSpan, ...]
    insets: tuple[QuoteSpan, ...]


@dataclass(frozen=True)
class SourceContext:
    """A source element kept as pass-through (compound list, sub-article,
    direct article_ref child, example whose quote renders empty)."""

    position: int
    source: Mapping[str, object]


@dataclass(frozen=True)
class Explanation:
    segments: tuple[Segment, ...]
    position: int
    is_context: bool = False
    usage: object = None
    has_usage: bool = False


@dataclass(frozen=True)
class Example:
    quote: tuple[Segment, ...]
    clarification: tuple[Segment, ...] | None
    position: int
    explanation_index: int | None
    xrefs: object = None


@dataclass(frozen=True)
class Meaning:
    source_id: int | None
    path: str
    position: int
    sub_definition: bool | None
    has_sub_definition: bool
    explanations: tuple[Explanation, ...]
    examples: tuple[Example, ...]
    retained: tuple[SourceContext, ...]
    definitions: tuple[Meaning, ...]


@dataclass(frozen=True)
class Article:
    article_id: int | None
    definitions: tuple[Meaning, ...]


def render_norwegian(segments: tuple[Segment, ...]) -> RenderedText:
    """Render segments to Norwegian text with reference and inset spans."""
    parts: list[str] = []
    references: list[LinkSpan] = []
    insets: list[QuoteSpan] = []
    offset = 0
    for segment in segments:
        rendered = _render_segment(segment)
        parts.append(rendered.text)
        references.extend(_shift(rendered.references, offset))
        insets.extend(_shift(rendered.insets, offset))
        offset += len(rendered.text)
    return RenderedText("".join(parts), tuple(references), tuple(insets))


def export_links(rendering: RenderedText) -> list[dict]:
    """Export shape for ``references`` (key order matches the frozen export)."""
    return [
        {
            "article_id": ref.article_id,
            "definition_id": ref.definition_id,
            "lemmas": [to_json(lemma) for lemma in ref.lemmas],
            "word_form": ref.word_form,
            "text": ref.text,
            "start": ref.start,
            "end": ref.end,
        }
        for ref in rendering.references
    ]


def export_quotes(rendering: RenderedText) -> list[dict]:
    """Export shape for ``quote_insets`` (key order matches the frozen export)."""
    return [
        {"start": inset.start, "end": inset.end, "text": inset.text} for inset in rendering.insets
    ]


def to_json(value):
    if isinstance(value, Mapping):
        return {key: to_json(child) for key, child in value.items()}
    if isinstance(value, tuple):
        return [to_json(child) for child in value]
    return value


K_ENGLISH_FIELDS = frozenset({"translation", "en", "explanation_en", "primary_translation"})


def from_json(value):
    if isinstance(value, dict):
        return MappingProxyType(
            {key: from_json(child) for key, child in value.items() if key not in K_ENGLISH_FIELDS}
        )
    if isinstance(value, list):
        return tuple(from_json(child) for child in value)
    return value


def _reject_nested_qualifiers(segments: tuple[Segment, ...]) -> None:
    for segment in segments:
        if isinstance(segment, Qualifier):
            raise SourceMarkupError("nested qualifier")
        if isinstance(segment, _SCOPED):
            _reject_nested_qualifiers(segment.segments)


def _render_segment(segment: Segment) -> RenderedText:
    if isinstance(segment, (Prose, Fraction, LanguageTag)):
        return RenderedText(segment.text, (), ())
    if isinstance(segment, Reference):
        reference = LinkSpan(
            segment.article_id,
            segment.definition_id,
            segment.lemmas,
            segment.word_form,
            segment.text,
            0,
            len(segment.text),
        )
        return RenderedText(segment.text, (reference,), ())
    if isinstance(segment, _SCOPED):
        nested = render_norwegian(segment.segments)
        if isinstance(segment, EmbeddedQuote):
            inset = QuoteSpan(nested.text, 0, len(nested.text))
            return RenderedText(nested.text, nested.references, (inset, *nested.insets))
        return nested
    raise SourceMarkupError(f"unknown segment: {type(segment).__name__}")


def _shift(spans: tuple, offset: int) -> tuple:
    return tuple(
        span.__class__(**{**vars(span), "start": span.start + offset, "end": span.end + offset})
        for span in spans
    )
