"""Own source occurrence identities."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from norsk_lexicon.domain.source.errors import SourceMarkupError
from norsk_lexicon.domain.source.interpret import parse_article
from norsk_lexicon.domain.source.model import K_ENGLISH_FIELDS, Article, Prose, render_norwegian

K_SNAPSHOT_SEGMENT = "snapshot/"
K_KINDS = frozenset(
    {"headword", "definition", "example", "clarification", "etymology", "qualifier"}
)


@dataclass(frozen=True)
class Occurrence:
    namespace: str
    article_id: int
    revision: str
    kind: str
    path: str
    position: int

    def __post_init__(self):
        if self.kind not in K_KINDS or self.namespace not in {"ordbokene", "editorial"}:
            raise SourceMarkupError(
                f"article {self.article_id} path {self.path} invalid occurrence"
            )

    @property
    def id(self) -> str:
        return json.dumps(list(vars(self).values()), ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class ArticleOccurrence:
    key: Occurrence
    segments: tuple

    @property
    def text(self) -> str:
        return render_norwegian(self.segments).text

    @property
    def is_translatable(self) -> bool:
        return bool(self.text)


@dataclass(frozen=True)
class ArticleOccurrences:
    article: Article | None
    identity: tuple[str, int, str]
    items: tuple[ArticleOccurrence, ...]

    by_address: Mapping = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(
            self,
            "by_address",
            MappingProxyType({(o.key.kind, o.key.path, o.key.position): o for o in self.items}),
        )

    def get_occurrence(self, kind, path, position):
        return self.by_address[kind, path, position]


def collect_article_occurrences(raw: dict) -> ArticleOccurrences:
    article = parse_article(raw)
    identity = ("ordbokene", raw["article_id"], build_revision(raw))
    items = [
        ArticleOccurrence(Occurrence(*identity, "headword", "lemmas", i), (Prose(row["lemma"]),))
        for i, row in enumerate(raw.get("lemmas", []))
    ]
    for meaning in collect_meanings(article.definitions):
        for kind, position, segments in _collect_elements(meaning):
            if render_norwegian(segments).text.strip():
                items.append(
                    ArticleOccurrence(Occurrence(*identity, kind, meaning.path, position), segments)
                )
    return ArticleOccurrences(article, identity, tuple(items))


def collect_editorial_occurrences(entry) -> ArticleOccurrences:
    identity = build_editorial_identity(entry)
    items = [
        ArticleOccurrence(Occurrence(*identity, "headword", "lemmas", 0), (Prose(entry["lemma"]),))
    ]
    for index, meaning in enumerate(entry["definitions"]):
        items.append(
            ArticleOccurrence(
                Occurrence(*identity, "definition", str(index), 0), (Prose(meaning["text"]),)
            )
        )
        for position, example in enumerate(meaning.get("examples", []), 1):
            items.append(
                ArticleOccurrence(
                    Occurrence(*identity, "example", str(index), position), (Prose(example["no"]),)
                )
            )
    return ArticleOccurrences(None, identity, tuple(items))


def collect_meanings(meanings):
    for meaning in meanings:
        yield meaning
        yield from collect_meanings(meaning.definitions)


def build_revision(raw: dict) -> str:
    source = {
        "updated": raw.get("updated"),
        "body": raw.get("body", {}),
        "lemmas": [
            {k: row.get(k) for k in ("id", "lemma", "hgno")} for row in raw.get("lemmas", [])
        ],
    }
    return build_source_digest(source)


def build_editorial_identity(entry) -> tuple[str, int, str]:
    source = dict(
        entry,
        definitions=[
            {key: value for key, value in row.items() if key != "sense"}
            for row in entry["definitions"]
        ],
    )
    return "editorial", entry["editorial_id"], build_source_digest(source)


def build_source_digest(source) -> str:
    def clean(value):
        if isinstance(value, dict):
            return {
                k: clean(v)
                for k, v in value.items()
                if k not in K_ENGLISH_FIELDS | {"is_context", "audio", "pronunciation"}
            }
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value

    return hashlib.sha256(
        json.dumps(clean(source), sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def snapshot_occurrences(raw, lookup, existing_keys=()):
    """Yield each embedded placement with the copy fields absent from its child."""
    from norsk_lexicon.domain.source.interpret import normalize_placement
    from norsk_lexicon.domain.source.segments import plain_inline, project_display, project_inline

    def _source(value):
        if "lemma" in value:
            return value["lemma"], value.get("display") or plain_inline(value["lemma"])
        return (value.get("text"), value.get("segments"), value.get("references", []))

    identity = ("ordbokene", raw["article_id"], build_revision(raw))

    def source(article, occurrence):
        key = occurrence.key
        if key.kind == "headword":
            lemma = article["lemmas"][key.position]
            return _source({"lemma": lemma["lemma"], "display": project_display(lemma, "lemma")})
        elements = article.get("body", {}).get("definitions", [])
        for index in map(int, key.path.split("/")):
            meaning = elements[index]
            elements = meaning.get("elements") or []
        element = elements[key.position]
        if key.kind == "example":
            element = element.get("quote") or {}
        elif key.kind == "clarification":
            element = element.get("explanation") or {}
            if isinstance(element, str):
                element = {"content": element}
        return _source(project_inline(element, segments=occurrence.segments))

    def visit(article, prefix):
        def meaning(parent, path):
            for position, element in enumerate(parent.get("elements") or []):
                address = f"{path}/{position}"
                if element.get("type_") == "definition":
                    yield from meaning(element, address)
                elif element.get("type_") == "sub_article":
                    local = normalize_placement(element)
                    marker = prefix + K_SNAPSHOT_SEGMENT + address + "/"
                    local_occurrences = collect_article_occurrences(local)
                    child = lookup(local["article_id"])
                    current = collect_article_occurrences(child) if child else None
                    candidates = current.items if current else ()
                    selected = []
                    for item in local_occurrences.items:
                        local_source = source(local, item)
                        same = [
                            other
                            for other in candidates
                            if other.key.kind == item.key.kind
                            and source(child, other) == local_source
                        ]
                        at_address = any(
                            other.key.path == item.key.path
                            and other.key.position == item.key.position
                            for other in same
                        )
                        key = Occurrence(
                            *identity, item.key.kind, marker + item.key.path, item.key.position
                        )
                        if (not at_address and len(same) != 1) or key in existing_keys:
                            selected.append(ArticleOccurrence(key, item.segments))
                    yield local, marker, local_occurrences, tuple(selected)
                    yield from visit(local, marker)

        for index, element in enumerate(article.get("body", {}).get("definitions") or []):
            yield from meaning(element, str(index))

    yield from visit(raw, "")


def _collect_elements(meaning):
    for element in meaning.explanations:
        yield "definition", element.position, element.segments
    for element in meaning.examples:
        yield "example", element.position, element.quote
        if element.clarification is not None:
            yield "clarification", element.position, element.clarification
