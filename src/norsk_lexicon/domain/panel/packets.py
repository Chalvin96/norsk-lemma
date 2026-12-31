"""English-free article packets built from the Norwegian meaning model."""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from norsk_lexicon.domain.english.occurrences import (
    Occurrence,
    collect_article_occurrences,
    collect_meanings,
    snapshot_occurrences,
)
from norsk_lexicon.domain.english.validation import build_citation_policy_hash
from norsk_lexicon.domain.panel.policy import (
    K_BATCH_BODY_SLOTS,
    K_BATCH_HEADWORDS,
    K_HEADWORD_POLICY,
    K_LOANWORDS,
    K_MAX_CHARS,
)
from norsk_lexicon.domain.panel.qualifiers import K_TABLE
from norsk_lexicon.domain.panel.reference_overrides import (
    load_reference_overrides,
    resolve_reference_target,
    validate_reference_overrides,
)
from norsk_lexicon.domain.source.concepts import load_concept_catalog
from norsk_lexicon.domain.source.definition_order import load_definition_order
from norsk_lexicon.domain.source.errors import SourceMarkupError
from norsk_lexicon.domain.source.interpret import parse_article
from norsk_lexicon.domain.source.model import Qualifier, from_json, render_norwegian, to_json
from norsk_lexicon.domain.source.reference_anchors import K_TABLE as K_REFERENCE_FRAMES
from norsk_lexicon.domain.source.reference_anchors import (
    collect_reference_anchors,
    render_link_only,
)
from norsk_lexicon.domain.source.segments import parse_element, parse_item, parse_segments
from norsk_lexicon.formats.json import canonical, digest
from norsk_lexicon.formats.paths import editorial_file

K_DEFAULT_DEFINITION_ORDER_PATH = editorial_file("definition-order.csv")

_policy_cache: dict[tuple[object, int, int, str], object] = {}


def _cached_file(path, tag: str, loader):
    key: tuple[object, int, int, str]
    if isinstance(path, Path):
        stat = path.stat()
        key = (path, stat.st_mtime_ns, stat.st_size, tag)
    else:
        key = (str(path), 0, 0, tag)
    cached = _policy_cache.get(key)
    if cached is None:
        cached = loader(path)
        _policy_cache[key] = cached
    return cached


def _load_json_cached(path):
    return _cached_file(path, "json", lambda p: json.loads(p.read_text(encoding="utf-8")))


def _load_text_cached(path) -> str:
    return _cached_file(path, "text", lambda p: p.read_text(encoding="utf-8"))


def _load_digest_cached(path) -> str:
    return _cached_file(path, "digest", lambda p: digest(_load_text_cached(p)))


def _load_qualifier_index_cached(path) -> dict[tuple[str, tuple[str, ...], str | None], dict]:
    return _cached_file(
        path, "qualifiers_index", lambda p: _build_qualifier_index(_load_json_cached(p))
    )


def _build_qualifier_index(table) -> dict[tuple[str, tuple[str, ...], str | None], dict]:
    index = {}
    for row in table:
        row_key = (row["phrase"], tuple(row["concept_ids"]), row["frame"])
        if row_key not in index:
            index[row_key] = row
    return index


@dataclass(frozen=True)
class Slot:
    id: str
    text: str
    kind: str
    meaning_ids: tuple[str | None, ...] = ()
    dependencies: tuple[tuple[str, str], ...] = ()
    qualifiers: tuple[tuple[str, str | None], ...] = ()
    reference_anchors: tuple[tuple[int, str, str], ...] = ()
    deterministic: str | None = None
    is_fixed_expression: bool = False
    pos: tuple[str, ...] = ()

    @property
    def hash(self):
        return digest(
            [
                self.id,
                self.text,
                self.meaning_ids,
                self.qualifiers,
                self.dependencies,
                self.reference_anchors,
                None if self.kind == "qualifier" else self.deterministic,
                self.is_fixed_expression,
            ]
        )


@dataclass(frozen=True)
class Packet:
    article_id: int
    json: str
    slots: tuple[Slot, ...]
    headwords: tuple[Slot, ...]
    headword_json: str


def render_marked(segments):
    rendered = render_norwegian(segments)
    text = rendered.text
    for index, ref in reversed(list(enumerate(rendered.references, 1))):
        text = text[: ref.start] + f"⟪{index}|{ref.text}⟫" + text[ref.end :]
    return text


def build_packet(
    raw: dict,
    lookup: Callable,
    *,
    table=None,
    headword_policy=K_HEADWORD_POLICY,
    definition_order=None,
    occurrences=None,
    reference_overrides=None,
    existing_snapshot_keys=(),
    slots_only=False,
):
    qualifier_index = (
        _load_qualifier_index_cached(K_TABLE) if table is None else _build_qualifier_index(table)
    )
    if not isinstance(raw, dict) or any(
        not isinstance(value, (dict, list, str, int, float, bool, type(None)))
        for value in raw.values()
    ):
        raw = to_json(from_json(raw))
    occurrences = collect_article_occurrences(raw) if occurrences is None else occurrences
    overrides = (
        load_reference_overrides()
        if reference_overrides is None
        else validate_reference_overrides(reference_overrides)
    )
    packet = _build_own_packet(
        raw,
        lookup,
        table=qualifier_index,
        headword_policy=headword_policy,
        definition_order=definition_order,
        occurrences=occurrences,
        reference_overrides=overrides,
        serialize=not slots_only,
    )
    body = None if slots_only else json.loads(packet.json)
    head = None if slots_only else json.loads(packet.headword_json)
    slots, heads = list(packet.slots), list(packet.headwords)
    for local, marker, local_occurrences, selected in snapshot_occurrences(
        raw, lookup, existing_snapshot_keys
    ):
        if not selected:
            continue
        copy_packet = _build_own_packet(
            local,
            lookup,
            table=qualifier_index,
            headword_policy=headword_policy,
            definition_order=[],
            occurrences=local_occurrences,
            reference_overrides=overrides,
            serialize=not slots_only,
        )
        copy_body = None if slots_only else json.loads(copy_packet.json)
        copy_head = None if slots_only else json.loads(copy_packet.headword_json)
        wanted = {(o.key.kind, o.key.path[len(marker) :], o.key.position): o.key for o in selected}
        for task_slots, target_slots, target_rows, context in (
            (copy_packet.slots, slots, body["slots"] if body else None, copy_body),
            (copy_packet.headwords, heads, head["slots"] if head else None, copy_head),
        ):
            for slot in task_slots:
                key = Occurrence(*json.loads(slot.id))
                parent_key = wanted.get((key.kind, key.path, key.position))
                if parent_key is None:
                    continue
                target_slots.append(replace(slot, id=parent_key.id))
                if target_rows is not None and context is not None:
                    row = next(row for row in context["slots"] if row["id"] == slot.id)
                    target_rows.append(
                        {
                            **row,
                            "id": parent_key.id,
                            "copy_context": {k: v for k, v in context.items() if k != "slots"},
                        }
                    )
    return Packet(
        raw["article_id"],
        "" if body is None else canonical(body),
        tuple(slots),
        tuple(heads),
        "" if head is None else canonical(head),
    )


def group_body_batches(packets, body_slots=K_BATCH_BODY_SLOTS, max_chars=K_MAX_CHARS):
    """Keep each article intact, including articles exceeding the body slot budget."""
    return _group_packets(packets, body_slots, _get_body_weight, max_chars)


def group_headword_batches(packets, headwords=K_BATCH_HEADWORDS, max_chars=K_MAX_CHARS):
    """Keep each article intact, including articles exceeding the headword budget."""
    return _group_packets(packets, headwords, _get_headword_weight, max_chars)


def _build_own_packet(
    raw,
    lookup,
    *,
    table,
    headword_policy,
    definition_order,
    occurrences,
    reference_overrides,
    serialize=True,
):
    overrides = reference_overrides
    article = occurrences.article
    slots, rows = _collect_body_slots(raw, occurrences, lookup, table, overrides)
    is_fixed_expression = raw["article_id"] in getattr(lookup, "fixed_expression_ids", ())
    slots = [replace(slot, is_fixed_expression=is_fixed_expression) for slot in slots]
    head = _build_headword_context(
        raw,
        article,
        occurrences,
        rows,
        lookup,
        is_fixed_expression,
        serialize=serialize,
    )
    order = _load_order(raw["article_id"]) if definition_order is None else definition_order
    ids = _headword_ids(article.definitions, order)
    heads = _build_headword_slots(occurrences, head, ids, headword_policy, order)
    if not serialize:
        return Packet(raw["article_id"], "", tuple(slots), heads, "")
    head["slots"] = [{"id": h.id, "meaning_ids": ids} for h in heads]
    body = dict(
        head,
        slots=rows,
        meanings=[_context_meaning(m, lookup) for m in article.definitions],
        etymology=_etymology(raw),
        concepts=_concepts(raw),
        approved_loanwords=_load_json_cached(K_LOANWORDS),
    )
    body.pop("target_context", None)
    return Packet(
        raw["article_id"],
        canonical(body),
        tuple(slots),
        heads,
        canonical(head),
    )


def _build_headword_context(
    raw, article, occurrences, rows, lookup, is_fixed_expression, *, serialize=True
):
    head = {
        "article_id": raw["article_id"],
        "headword": [lm["lemma"] for lm in raw.get("lemmas", [])],
        "pos": _pos(raw),
        "is_fixed_expression": is_fixed_expression,
    }
    if serialize:
        head["meanings"] = [_build_headword_meaning(m, lookup) for m in article.definitions]
    sources = {item.key.id: item for item in occurrences.items}
    meanings = {m.path: m for m in collect_meanings(article.definitions)}
    targets = []
    for row in rows:
        target_context = row.get("target_context")
        if not target_context:
            continue
        if not serialize and not any("editorial_override" in target for target in target_context):
            continue
        key = json.loads(row["id"])
        linked = _headword_targets(row, meanings[key[4]], sources[row["id"]], lookup)
        if not linked:
            continue
        targets.append(
            {
                "kind": sources[row["id"]].key.kind,
                "meaning_id": key[4],
                "position": key[5],
                **{name: row[name] for name in ("text", "reference_anchors")},
                "target_context": linked,
            }
        )
    if targets:
        head["target_context"] = targets
    return head


def _headword_targets(row, meaning, occurrence, lookup):
    explanations = [render_norwegian(e.segments) for e in meaning.explanations]
    is_link_only = (
        bool(explanations)
        and all(
            len(text.references) == 1 and text.text.strip() == text.references[0].text.strip()
            for text in explanations
        )
        and not any(render_marked(e.quote).strip() for e in meaning.examples)
    )
    references = render_norwegian(occurrence.segments).references
    targets = []
    for marker, target in enumerate(row["target_context"], 1):
        raw = lookup(target["article_id"])
        is_ambiguous = _has_ambiguous_lemma(references[marker - 1], raw, lookup)
        if not is_link_only and not is_ambiguous:
            continue
        compact = {
            "marker": marker,
            "article_id": target["article_id"],
            "definition_id": target["definition_id"],
            "definitions": _short_target_definitions(raw, target["definition_id"]),
        }
        if target.get("missing"):
            compact["missing"] = True
        if "editorial_override" in target:
            compact["editorial_override"] = target["editorial_override"]
        targets.append(compact)
    return targets


def _short_target_definitions(raw, definition_id):
    if raw is None:
        return []
    meanings = parse_article(raw).definitions
    if definition_id is not None:
        meanings = tuple(m for m in collect_meanings(meanings) if m.source_id == definition_id)
    definitions = []
    for meaning in collect_meanings(meanings):
        for explanation in meaning.explanations:
            text = render_marked(explanation.segments)
            if text.strip() and len(canonical([*definitions, text])) <= 8000:
                definitions.append(text)
    return definitions


def _has_ambiguous_lemma(reference, raw, lookup):
    ambiguous = getattr(lookup, "ambiguous_lemmas", None)
    lemmas = reference.lemmas or (raw.get("lemmas", []) if raw else [])
    return any(
        (lemma if isinstance(lemma, str) else lemma["lemma"]) in ambiguous
        if ambiguous is not None
        else not isinstance(lemma, str) and (lemma.get("hgno") or 0) > 0
        for lemma in lemmas
    )


def _build_headword_slots(occurrences, head, ids, headword_policy, order):
    source = dict(head, meanings=[_context_meaning(m) for m in occurrences.article.definitions])
    source.pop("target_context", None)
    corrections = [
        target["editorial_override"]
        for row in head.get("target_context", [])
        for target in row["target_context"]
        if "editorial_override" in target
    ]
    if corrections:
        source["reference_overrides"] = corrections
    return tuple(
        Slot(
            occurrence.key.id,
            canonical(source),
            "headword",
            ids,
            (("headword_policy", digest(headword_policy)), ("definition_order", digest(order))),
            is_fixed_expression=head["is_fixed_expression"],
        )
        for occurrence in occurrences.items
        if occurrence.key.kind == "headword" and occurrence.is_translatable and ids
    )


def _build_headword_meaning(meaning, lookup):
    row = _context_meaning(meaning)
    row["meanings"] = [_build_headword_meaning(child, lookup) for child in meaning.definitions]
    if meaning.retained:
        row["read_only"] = [_context_source(to_json(e.source), lookup) for e in meaning.retained]
    return row


def _context_meaning(meaning, lookup=None):
    row = {
        "meaning_id": meaning.path,
        "definition_id": meaning.source_id,
        "explanations": [render_marked(e.segments) for e in meaning.explanations],
        "examples": [
            {"quote": render_marked(e.quote), "clarification": render_marked(e.clarification or ())}
            for e in meaning.examples
        ],
        "meanings": [_context_meaning(child, lookup) for child in meaning.definitions],
    }
    if lookup is not None:
        row["read_only"] = [_context_source(to_json(e.source), lookup) for e in meaning.retained]
    return row


def _context_source(value, lookup):
    if isinstance(value, list):
        return [_context_source(child, lookup) for child in value]
    if not isinstance(value, dict):
        return value
    kind = value.get("type_")
    if kind == "sub_article":
        child = lookup(value.get("article_id")) or value.get("article")
        return {
            "article_id": value.get("article_id"),
            "headword": value.get("lemmas", []),
            "meanings": [_context_meaning(m) for m in parse_article(child).definitions]
            if child
            else [],
        }
    if kind == "article_ref":
        return {"text": render_marked((parse_item(value),)), "article_id": value["article_id"]}
    if "content" in value and "items" in value:
        return {"text": render_marked(parse_segments(value["content"], value["items"]))}
    return {key: _context_source(child, lookup) for key, child in value.items() if key != "type_"}


def _target(ref, lookup):
    cache = getattr(lookup, "_target_cache", None)
    if cache is not None and not getattr(lookup, "revalidate_overlay", True):
        key = (ref.article_id, ref.definition_id)
        cached = cache.get(key)
        if cached is not None:
            return dict(cached)
        result = _build_target(ref, lookup)
        if len(cache) >= 8192:
            cache.pop(next(iter(cache)))
        cache[key] = result
        return dict(result)
    return _build_target(ref, lookup)


def _build_target(ref, lookup):
    raw = lookup(ref.article_id)
    if raw is None:
        return {"article_id": ref.article_id, "definition_id": ref.definition_id, "missing": True}
    meanings = parse_article(raw).definitions
    if ref.definition_id is not None:
        meanings = tuple(m for m in collect_meanings(meanings) if m.source_id == ref.definition_id)
    rows = [_context_meaning(m, lookup) for m in meanings]
    etymology = _etymology(raw)
    kept = _cap_target_meanings(rows)
    kept_etymology = []
    for text in etymology:
        if len(canonical(kept)) + len(canonical([*kept_etymology, text])) <= 8000:
            kept_etymology.append(text)
    return {
        "article_id": ref.article_id,
        "definition_id": ref.definition_id,
        "headword": [lm["lemma"] for lm in raw.get("lemmas", [])],
        "meanings": kept,
        "etymology": kept_etymology,
        "capped": kept != rows or kept_etymology != etymology,
        "source_hash": digest([rows, etymology]),
    }


def _cap_target_meanings(rows):
    kept = []
    pending = list(rows)
    while pending:
        row = pending.pop(0)
        if len(canonical([*kept, row])) <= 8000:
            kept.append(row)
            continue
        pending[0:0] = row["meanings"]
        compact = dict(row, examples=[], meanings=[], read_only=[])
        if len(canonical([*kept, compact])) <= 8000:
            kept.append(compact)
    return kept


def _qualifiers(segments, table, article_id, path):
    qualifier_index = table if isinstance(table, dict) else _build_qualifier_index(table)
    for segment in segments:
        if isinstance(segment, Qualifier):
            phrase = render_norwegian((segment,)).text.strip()
            row = qualifier_index.get((phrase, tuple(segment.concept_ids), segment.frame))
            if row is None:
                raise SourceMarkupError(
                    f"article {article_id} path {path} missing qualifier: {phrase}"
                )
            yield row
        elif hasattr(segment, "segments"):
            yield from _qualifiers(segment.segments, qualifier_index, article_id, path)


def _collect_targets(occurrence, lookup, overrides):
    targets = []
    for marker, reference in enumerate(render_norwegian(occurrence.segments).references, 1):
        reference, override = resolve_reference_target(
            reference, occurrence.key.id, marker, overrides
        )
        target = _target(reference, lookup)
        if override:
            if target.get("missing") or not target["meanings"]:
                raise ValueError("reference override target has no meanings")
            target["editorial_override"] = override
        targets.append(target)
    return targets


def _body_slot(occurrence, lookup, table, overrides):
    key, segments = occurrence.key, occurrence.segments
    targets = _collect_targets(occurrence, lookup, overrides)
    qualifiers = list(_qualifiers(segments, table, key.article_id, key.path))
    dependencies = [
        (f"target:{t['article_id']}:{t.get('definition_id')}", digest(t)) for t in targets
    ]
    dependencies += [
        ("qualifier:" + digest([r["phrase"], r["concept_ids"], r["frame"]]), digest(r))
        for r in qualifiers
    ]
    dependencies.append(("loanwords", _load_digest_cached(K_LOANWORDS)))
    if key.kind == "example":
        dependencies.append(("cited_forms", build_citation_policy_hash()))
    text = render_marked(segments)
    anchors = collect_reference_anchors(segments)
    if anchors:
        dependencies.append(("reference_frames", _load_digest_cached(K_REFERENCE_FRAMES)))
    slot = Slot(
        key.id,
        text,
        key.kind,
        dependencies=tuple(dependencies),
        qualifiers=tuple((r["phrase"], r["english"]) for r in qualifiers),
        reference_anchors=tuple((r["marker"], r["role"], r["source"]) for r in anchors),
        deterministic=render_link_only(text, anchors) if key.kind == "definition" else None,
    )
    return (
        slot,
        {
            "id": slot.id,
            "text": slot.text,
            "target_context": targets,
            "qualifiers": [
                {key: row[key] for key in ("phrase", "concept_ids", "frame", "english")}
                for row in qualifiers
            ],
            "reference_anchors": anchors,
        },
        qualifiers,
    )


def _collect_body_slots(raw, occurrences, lookup, table, overrides):
    slots, rows, qualifiers = [], [], {}
    context = (
        ("article_context", digest([[lm["lemma"] for lm in raw.get("lemmas", [])], _pos(raw)])),
    ) + tuple(
        (
            "context:" + m.path + ":" + str(e.position),
            digest(_context_source(to_json(e.source), lookup)),
        )
        for m in collect_meanings(occurrences.article.definitions)
        for e in m.retained
    )
    for occurrence in occurrences.items:
        if occurrence.key.kind == "headword" or not occurrence.is_translatable:
            continue
        slot, row, labels = _body_slot(occurrence, lookup, table, overrides)
        slots.append(replace(slot, dependencies=slot.dependencies + context, pos=tuple(_pos(raw))))
        rows.append(row)
        for label in labels:
            qualifiers[digest([label["phrase"], label["concept_ids"], label["frame"]])] = label
    for label_id, label in qualifiers.items():
        key = Occurrence(*occurrences.identity, "qualifier", label_id, 0)
        slots.append(
            Slot(
                key.id,
                label["phrase"],
                "qualifier",
                dependencies=(("qualifier:" + label_id, digest(label)),),
                qualifiers=((label["phrase"], label["english"]),),
                deterministic=label["english"],
            )
        )
        rows.append({"id": key.id, "text": label["phrase"], "approved": label["english"]})
    return slots, rows


def _load_order(article_id):
    return load_definition_order(K_DEFAULT_DEFINITION_ORDER_PATH).get(article_id, [])


def _headword_ids(meanings, order):
    displayed = []
    for m in meanings:
        if _has_headword_evidence(m):
            displayed.append(m)
        else:
            displayed.extend(
                m for m in collect_meanings(m.definitions) if _has_headword_evidence(m)
            )
    if order:
        displayed.sort(
            key=lambda m: order.index(m.source_id) if m.source_id in order else len(order)
        )
    return tuple(m.path for m in displayed)


def _has_headword_evidence(meaning):
    return any(render_marked(e.segments).strip() for e in meaning.explanations) or any(
        render_marked(e.quote).strip() for e in meaning.examples
    )


def _pos(raw):
    return sorted(
        {
            tag
            for lm in raw.get("lemmas", [])
            for p in lm.get("paradigm_info", [])
            for tag in p.get("tags", [])
        }
    )


def _etymology(raw):
    return [render_marked(parse_element(e)) for e in raw.get("body", {}).get("etymology", [])]


def _group_packets(packets, budget, weight, max_chars):
    if budget < 1 or max_chars < 1:
        raise ValueError("batch limits must be positive")
    batch, used, chars = [], 0, 0
    for packet in packets:
        slots, length = weight(packet)
        if not slots:
            continue
        if length > max_chars:
            raise ValueError(f"article {packet.article_id} exceeds packet character cap")
        if batch and (used + slots > budget or chars + length > max_chars):
            yield tuple(batch)
            batch, used, chars = [], 0, 0
        batch.append(packet)
        used += slots
        chars += length
    if batch:
        yield tuple(batch)


def _get_body_weight(packet):
    return len(packet.slots), len(packet.json)


def _get_headword_weight(packet):
    return len(packet.headwords), len(packet.headword_json)


def _concepts(raw):
    catalog = load_concept_catalog()
    found = {}

    def visit(value):
        if isinstance(value, dict):
            if value.get("id") in catalog:
                c = catalog.concept(value["id"])
                found[c.id] = {"class": c.concept_class, "expansion": c.expansion}
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(raw.get("body", {}))
    return found
