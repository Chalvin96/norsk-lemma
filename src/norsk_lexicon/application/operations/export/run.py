from __future__ import annotations

import argparse
import json
import logging
from functools import partial
from pathlib import Path
from typing import Any

from norsk_lexicon.application.operations.enrichment.audio import load_manifest, manifest_path
from norsk_lexicon.application.operations.enrichment.audio_gaps import K_VOICE, spoken_text
from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.application.operations.export.editorial import (
    load_editorial_words,
    write_editorial_words,
)
from norsk_lexicon.application.operations.export.parallel import map_articles
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.source.io import ExplodedEntry, explode
from norsk_lexicon.domain.source.source import (
    build_source_lookup,
    build_source_lookup_from_exploded,
)
from norsk_lexicon.domain.source.spelling_aliases import (
    apply_aliases,
    load_aliases,
    validate_aliases,
)
from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE, load_whole_store
from norsk_lexicon.workspace.exports import write_lemma
from norsk_lexicon.workspace.settings import (
    K_DEFAULT_ALIASES_PATH,
    K_DEFAULT_DEFINITION_ORDER_PATH,
    K_DEFAULT_EDITORIAL_WORDS_DIR,
    K_DEFAULT_WORKERS,
)

logger = logging.getLogger(__name__)
_DEFAULT_BUILD_SOURCE_LOOKUP = build_source_lookup


def export_article(
    entry: tuple[ExplodedEntry, object] | tuple[ExplodedEntry, object, Any],
    *,
    lemma_dir: Path,
    force: bool,
    lookup,
    definition_orders: dict[int, list[int]] | None = None,
    aliases: list[dict[str, str]] | None = None,
    audio_index=None,
) -> int:
    (article_id, raw), store = entry[0], entry[1]
    if len(entry) > 2:
        audio_index = entry[2]
    output_path = lemma_dir / f"{article_id}.json"
    if not raw.get("lemmas"):
        if output_path.exists():
            output_path.unlink()
            logger.info("export — removed stale empty-lemma file %s", output_path)
        return 0
    order = definition_orders.get(article_id, []) if definition_orders is not None else None
    lemma_data = build_lemma(raw, store, article_id, lookup=lookup, definition_order=order)
    if any(lemma.get("headword") is None for lemma in lemma_data["lemmas"]):
        logger.warning("export — article %d exported with null primary translation", article_id)
    if not lemma_data.get("lemmas"):
        if output_path.exists():
            output_path.unlink()
            logger.info("export — removed stale empty-lemma file %s", output_path)
        return 0
    old_data = _load_existing_payload(output_path)
    apply_aliases(lemma_data, aliases or [])
    attach_audio(lemma_data, audio_index or {})
    if not force and old_data == lemma_data:
        return 0
    write_lemma(lemma_dir, article_id, lemma_data)
    return 1


def index_audio(manifest):
    index = {}
    for item in manifest.get("items", []):
        key = (item.get("text"), item.get("tone_status"), item.get("tone"))
        clip = {
            "type": "tts",
            "provider": manifest.get("provider"),
            "voice": manifest.get("voice"),
            "language_code": manifest.get("language_code"),
            "format": "mp3",
            "source": "generated",
        }
        clip.update(
            {
                k: item[k]
                for k in (
                    "file",
                    "path",
                    "url",
                    "text",
                    "content_sha256",
                    "pronunciation_source",
                    "tone_status",
                    "tone",
                )
                if item.get(k) is not None
            }
        )
        for identity in item.get("source_lemma_ids", []):
            index.setdefault((*key, identity), []).append(clip)
        for article_id in item.get("article_ids", []):
            index.setdefault((*key, None, article_id), []).append(clip)
        index.setdefault((*key, None), []).append(clip)
    return index


def attach_audio(payload, index):
    for lemma in payload.get("lemmas", []):
        pron = (lemma.get("pronunciation") or [{}])[0]
        key = (
            spoken_text(lemma["lemma"]),
            pron.get("tone_status"),
            pron.get("tone"),
            lemma.get("source_lemma_id"),
        )
        if payload["id"]["source"] != "editorial" and lemma.get("source_lemma_id") is None:
            key = (*key, payload["id"]["value"])
        clips = index.get(key, [])
        if len(clips) == 1:
            lemma["audio"] = {"lemma": clips}


def article_audio_index(raw, index):
    keys = []
    for lemma in raw.get("lemmas", []):
        pron = (lemma.get("pronunciation") or [{}])[0]
        key = (
            spoken_text(lemma.get("lemma", "")),
            pron.get("tone_status"),
            pron.get("tone"),
            lemma.get("id"),
        )
        if lemma.get("id") is None:
            key = (*key, raw["article_id"])
        keys.append(key)
    return {key: index[key] for key in keys if key in index}


def validate_export_directories(args: argparse.Namespace) -> None:
    directories = [
        args.lemma_dir.resolve(),
        build_editorial_export_dir(args),
        getattr(args, "editorial_words_dir", K_DEFAULT_EDITORIAL_WORDS_DIR).resolve(),
    ]
    for index, directory in enumerate(directories):
        for other in directories[index + 1 :]:
            if directory.is_relative_to(other) or other.is_relative_to(directory):
                raise ValueError(
                    f"export and editorial source directories overlap: {directory} and {other}"
                )


def build_editorial_export_dir(args: argparse.Namespace) -> Path:
    configured = getattr(args, "editorial_export_dir", None)
    return (configured or args.lemma_dir.parent / "editorial").resolve()


_worker_context: dict = {}


def _init_export_worker(lemma_dir, force, orders, lookup, aliases):
    _worker_context["lemma_dir"] = lemma_dir
    _worker_context["force"] = force
    _worker_context["definition_orders"] = orders
    _worker_context["lookup"] = lookup
    _worker_context["aliases"] = aliases


def _export_article_worker(entry):
    return export_article(entry, **_worker_context)


class _ExportEntries:
    def __init__(self, pending, store, audio_index):
        self._pending = pending
        self._store = store
        self._audio_index = audio_index

    def __len__(self):
        return len(self._pending)

    def __iter__(self):
        for aid, raw in self._pending:
            yield (
                (aid, raw),
                build_export_store(raw, self._store),
                article_audio_index(raw, self._audio_index),
            )


def write_exports(
    args, pending, lemma_dir, orders, aliases, editorial_words, lookup, store, audio_index
):
    workers = getattr(args, "workers", K_DEFAULT_WORKERS)
    entries = _ExportEntries(pending, store, audio_index)
    if workers > 1 and len(pending) > 1:
        written = sum(
            map_articles(
                _export_article_worker,
                entries,
                workers=workers,
                desc="Exporting",
                initializer=_init_export_worker,
                initargs=(lemma_dir, args.force, orders, lookup, aliases),
                chunksize=64,
            )
        )
    else:
        written = sum(
            map_articles(
                partial(
                    export_article,
                    lemma_dir=lemma_dir,
                    force=args.force,
                    definition_orders=orders,
                    lookup=lookup,
                    aliases=aliases,
                ),
                entries,
                workers=workers,
                desc="Exporting",
            )
        )
    if not args.limit:
        exported_ids = {str(article_id) for article_id, raw in pending if raw.get("lemmas")}
        for path in sorted(lemma_dir.glob("*.json")):
            if path.stem.isdigit() and path.stem not in exported_ids:
                path.unlink()
                logger.warning("export — removed file for non-exportable article %s", path)
    logger.info("export done — %d lemma files written to %s", written, lemma_dir)
    editorial_dir = build_editorial_export_dir(args)
    editorial_written = write_editorial_words(editorial_words, editorial_dir, force=args.force)
    logger.info(
        "export done — %d Editorial word files written to %s", editorial_written, editorial_dir
    )


def build_alias_targets(aliases, editorial_words, pending, store, lookup, orders):
    alias_article_ids = {
        int(row["target"].split(":")[0])
        for row in aliases
        if not row["target"].startswith("editorial:")
    }
    alias_targets = list(editorial_words)
    for article_id, raw in pending:
        if article_id in alias_article_ids:
            alias_targets.append(
                build_lemma(
                    raw,
                    store,
                    article_id,
                    lookup=lookup,
                    definition_order=orders.get(article_id, []),
                )
            )
    return alias_targets


def run_export(
    args: argparse.Namespace,
    *,
    store: EnglishStore | None = None,
    exploded=None,
    admitted: frozenset[int] | None = None,
) -> None:
    articles_dir = args.articles_dir.resolve()
    lemma_dir = args.lemma_dir.resolve()
    from norsk_lexicon.clients.ordbokene.pin import validate_articles_cache

    validate_articles_cache(articles_dir, getattr(args, "source_pin", None))
    validate_export_directories(args)

    if store is None:
        store = load_whole_store(getattr(args, "store", None) or K_DEFAULT_STORE)
    editorial_words = load_editorial_words(
        getattr(args, "editorial_words_dir", K_DEFAULT_EDITORIAL_WORDS_DIR), store=store
    )
    if admitted is None:
        from norsk_lexicon.domain.source.published import load_admission

        admitted = load_admission(articles_dir)
    exploded = (
        explode(articles_dir, strict=True, published=admitted) if exploded is None else exploded
    )
    pending = list(dict(exploded).items())
    from norsk_lexicon.domain.source.definition_order import (
        load_definition_order,
        validate_definition_orders,
    )

    order_path = getattr(args, "definition_order_csv", K_DEFAULT_DEFINITION_ORDER_PATH)
    orders = load_definition_order(order_path) if order_path else {}
    validate_definition_orders(orders, pending)
    aliases = load_aliases(getattr(args, "aliases_path", K_DEFAULT_ALIASES_PATH))
    if build_source_lookup is not _DEFAULT_BUILD_SOURCE_LOOKUP:
        lookup = build_source_lookup(articles_dir)
    else:
        lookup = build_source_lookup_from_exploded(
            articles_dir, exploded, admitted, revalidate_overlay=False
        )
    alias_targets = build_alias_targets(aliases, editorial_words, pending, store, lookup, orders)
    validate_aliases(aliases, alias_targets)
    voice_manifest = load_manifest(manifest_path(args.audio_dir, K_VOICE))
    if not voice_manifest:
        logger.warning("audio manifest missing: %s", manifest_path(args.audio_dir, K_VOICE))
    audio_index = index_audio(voice_manifest)
    for payload in editorial_words:
        apply_aliases(payload, aliases)
        attach_audio(payload, audio_index)

    logger.info("export — %d/%d articles pending", len(pending), len(exploded))

    if args.dry_run:
        logger.info("dry-run — would export %d lemma files", len(pending))
        return

    if args.limit:
        pending = pending[: args.limit]

    write_exports(
        args, pending, lemma_dir, orders, aliases, editorial_words, lookup, store, audio_index
    )


def build_export_store(raw, store):
    cells = {}

    def collect(source):
        if not isinstance(source, dict):
            return
        if "article_id" in source:
            cells.update(store.get_article_cells("ordbokene", source["article_id"]))
        for value in source.values():
            if isinstance(value, dict):
                collect(value)
            elif isinstance(value, list):
                for item in value:
                    collect(item)

    collect(raw)
    return EnglishStore(cells)


def _load_existing_payload(path):
    if not path.exists():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}
