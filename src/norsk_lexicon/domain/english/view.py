"""Resolve article English against current source slots before export reads it."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from norsk_lexicon.domain.english.occurrences import (
    K_SNAPSHOT_SEGMENT,
    ArticleOccurrences,
    Occurrence,
    collect_article_occurrences,
)
from norsk_lexicon.domain.english.status import (  # noqa: F401 - re-exported
    K_STALE_REASON,
    translation_status,
)
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.panel.policy import get_prompt_version
from norsk_lexicon.domain.panel.whole_word import build_whole_word_slot
from norsk_lexicon.formats.json import digest
from norsk_lexicon.formats.panel import K_SCHEMA_VERSION


@dataclass(frozen=True)
class ArticleView:
    occurrences: ArticleOccurrences
    values: Mapping

    def __post_init__(self):
        object.__setattr__(self, "values", MappingProxyType(dict(self.values)))

    def get_value(self, occurrence):
        return self.values[occurrence]


def carried_forward(article_cells, occurrence):
    """Plain text stored for the same place under another revision of the article, if any.

    Only plain rows carry forward: reference spans and headword senses describe the old
    revision's structure and could mis-map or break the new one, so those export pending.
    When several older revisions share the address, the lexicographically largest
    revision hash wins; the choice is deterministic, not chronological.
    """
    address = (occurrence.namespace, occurrence.kind, occurrence.path, occurrence.position)
    candidates = [
        (key.revision, value)
        for key, value in article_cells.items()
        if key.revision != occurrence.revision
        and (key.namespace, key.kind, key.path, key.position) == address
        and value.text is not None
        and not value.spans
        and value.headword is None
    ]
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def build_article_view(
    raw, store, lookup, *, table=None, headword_policy=None, definition_order=None, occurrences=None
):
    occurrences = collect_article_occurrences(raw) if occurrences is None else occurrences
    current = store.get_article_cells(*occurrences.identity[:2])
    # A stored copy cell needs the packet to map it back, even when it is editorial.
    generated = any(
        v.fingerprint or v.provenance == "generated" or K_SNAPSHOT_SEGMENT in k.path
        for k, v in current.items()
    )
    slots = {}
    if generated and occurrences.identity[0] == "ordbokene":
        options = {
            "table": table,
            "definition_order": definition_order,
            "occurrences": occurrences,
            "existing_snapshot_keys": current,
        }
        if headword_policy is not None:
            options["headword_policy"] = headword_policy
        packet = build_packet(raw, lookup, slots_only=True, **options)
        slots = {s.id: s for s in (*packet.slots, *packet.headwords)}
        if not any(Occurrence(*json.loads(s.id)).path == "lemmas" for s in packet.headwords):
            for key, value in current.items():
                if key.kind == "headword" and value.fingerprint and value.headword:
                    senses = json.loads(value.headword).get("senses", [])
                    if len(senses) == 1 and senses[0]["meaning_id"] is None:
                        slots[key.id] = build_whole_word_slot(raw, key)
    values = {}
    sources = {o.key: o.is_translatable for o in occurrences.items}
    sources.update({Occurrence(*json.loads(s.id)): True for s in slots.values()})
    for key, is_translatable in sources.items():
        value = current.get(key) if is_translatable else None
        carried = (
            carried_forward(current, key)
            if is_translatable and (value is None or value.text is None)
            else None
        )
        if carried is not None:
            value = replace(carried, reason=K_STALE_REASON)
        elif value and (value.fingerprint or value.provenance == "generated"):
            slot = slots.get(key.id)
            if not slot or not is_current(value, slot):
                if value.text is None:
                    value = replace(value, reason="pending: stale dependencies or packet")
                else:
                    value = replace(value, reason=K_STALE_REASON)
        values[key] = value or English(None, "generated")
    return ArticleView(occurrences, values)


def is_current(value, slot):
    return value.fingerprint is not None and value.fingerprint == build_fingerprint(slot)


def build_fingerprint(slot):
    return hash_freshness(
        slot.hash, slot.dependencies, get_prompt_version(slot.kind), K_SCHEMA_VERSION
    )


def hash_freshness(packet_hash, dependencies, prompt_version, schema_version):
    return digest([packet_hash, dependencies, prompt_version, schema_version])


def is_translation_needed(value, slot, *, regenerate_stale=False, carried=None):
    """Whether generation should produce English for this slot, whatever its origin.

    Missing English is always selected. Stored text is selected only with
    regenerate_stale, and only when it is stale: carried forward from another revision,
    or holding a fingerprint that no longer matches. Text without a fingerprint records
    no inputs to compare, so it never goes stale.
    """
    if carried is not None:
        return regenerate_stale
    if value is None or value.text is None:
        return True
    if value.reason == K_STALE_REASON:
        return regenerate_stale
    return regenerate_stale and value.fingerprint is not None and not is_current(value, slot)
