import json
from pathlib import Path

from norsk_lexicon.clients.llm.registry import build_translator
from norsk_lexicon.domain.english.label_case import store_proper_words
from norsk_lexicon.domain.panel.packets import build_packet
from norsk_lexicon.domain.panel.roles import PanelOptions
from norsk_lexicon.domain.source.io import iter_exploded
from norsk_lexicon.domain.source.source import build_source_lookup
from norsk_lexicon.workflow.run import plan_generation, run_generation
from norsk_lexicon.workspace.english_store import load_whole_store, with_editorial_words
from norsk_lexicon.workspace.settings import K_DEFAULT_EDITORIAL_WORDS_DIR


def generate(
    *,
    article_ids_file: Path,
    articles_dir: Path,
    store_path: Path,
    panel: PanelOptions,
    body_slots: int,
    headwords: int,
    max_chars: int,
    dry_run: bool,
    grade_all: bool,
    workers: int,
    regenerate_stale: bool = False,
    spend_cap: float | None,
    editorial_words_dir: Path | None = K_DEFAULT_EDITORIAL_WORDS_DIR,
):
    ids = json.loads(article_ids_file.read_text())
    if not isinstance(ids, list) or any(type(aid) is not int or aid <= 0 for aid in ids):
        raise ValueError("article IDs must be a JSON array of positive integers")
    id_set = set(ids)
    lookup = build_source_lookup(articles_dir)
    packets = [
        build_packet(raw, lookup)
        for aid, raw in iter_exploded(articles_dir, strict=True)
        if aid in id_set
    ]
    if id_set != {p.article_id for p in packets}:
        raise ValueError("selected article IDs not found in source")
    store = load_whole_store(store_path)
    translators = (build_translator(panel.translator_a), build_translator(panel.translator_b))
    judge = build_translator(panel.judge)
    options = {
        "body_slots": body_slots,
        "headwords": headwords,
        "max_chars": max_chars,
        "translators": translators,
        "judge": judge,
        "journal": store_path / "generated",
    }
    if dry_run:
        return plan_generation(
            packets, store, grade_all=grade_all, regenerate_stale=regenerate_stale, **options
        )
    label_proper = store_proper_words(
        with_editorial_words(store, editorial_words_dir).cells.values()
    )
    result = run_generation(
        packets,
        store,
        grade_all=grade_all,
        regenerate_stale=regenerate_stale,
        workers=workers,
        spend_cap=spend_cap,
        label_proper=label_proper,
        **options,
    )
    return {"tasks": len(result)}
