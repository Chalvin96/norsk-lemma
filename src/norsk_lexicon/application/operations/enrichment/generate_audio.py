from __future__ import annotations

import itertools
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import replace
from pathlib import Path

from norsk_lexicon.application.operations.enrichment.audio import (
    collect_audio_jobs,
    file_sha256,
    is_existing_audio_valid,
    jobs_from_manifest,
    load_manifest,
    manifest_checksum_index,
    output_path_for_job,
    write_manifest,
)
from norsk_lexicon.application.operations.enrichment.audio import (
    manifest_path as voice_manifest_path,
)
from norsk_lexicon.clients.tts.google_tts import list_google_voices, synthesize_google_mp3
from norsk_lexicon.domain.source.audio import AudioJob
from norsk_lexicon.workspace.settings import (
    K_DEFAULT_ARTICLES_DIR,
    K_DEFAULT_NETWORK_WORKERS,
    K_DEFAULT_WORKERS,
)

K_MANIFEST_WRITE_INTERVAL = 100


def run(
    *,
    lemma_dir: Path,
    audio_dir: Path,
    voice: str,
    language_code: str,
    dry_run: bool,
    limit: int | None,
    force: bool,
    confirm_cost: bool,
    price_per_million_chars: float,
    articles_dir: Path = K_DEFAULT_ARTICLES_DIR,
    list_voices: bool = False,
    enrich_only: bool = False,
    workers: int | None = None,
    synthesize: Callable[[AudioJob, Path], None] = synthesize_google_mp3,
) -> int:
    workers = _get_audio_workers(workers, enrich_only)
    if list_voices:
        return _print_voices(language_code)
    manifest_path = voice_manifest_path(audio_dir, voice)
    existing_manifest = load_manifest(manifest_path)
    if enrich_only:
        return _enrich_manifest_audio(
            manifest_path,
            voice,
            language_code,
            dry_run,
            lemma_dir,
            audio_dir,
        )
    return _generate_manifest_audio(
        lemma_dir,
        audio_dir,
        voice,
        language_code,
        dry_run,
        limit,
        force,
        confirm_cost,
        price_per_million_chars,
        workers,
        synthesize,
        manifest_path,
        existing_manifest,
    )


def synthesize_pending_audio(
    pending_jobs, preserved_jobs, audio_dir, voice, language_code, limit, workers, synthesize
):
    completed: dict[str, AudioJob] = {}
    lock = threading.Lock()
    synthesized_count = 0

    def synthesize_audio_job(job: AudioJob) -> None:
        nonlocal synthesized_count
        output_path = _synthesize_to_file(job, audio_dir, synthesize)
        job.content_sha256 = file_sha256(output_path)
        with lock:
            completed[job.filename] = job
            synthesized_count += 1
            if synthesized_count % K_MANIFEST_WRITE_INTERVAL == 0:
                write_manifest(
                    audio_dir,
                    "google",
                    voice,
                    language_code,
                    _merge_manifest_jobs(preserved_jobs, list(completed.values())),
                )

    jobs_iter = iter(pending_jobs)
    if limit is not None:
        jobs_iter = itertools.islice(jobs_iter, limit)

    executor = ThreadPoolExecutor(max_workers=workers)
    futures = set()
    try:
        for job in itertools.islice(jobs_iter, workers):
            futures.add(executor.submit(synthesize_audio_job, job))
        while futures:
            done, futures = wait(futures, return_when=FIRST_COMPLETED)
            for future in done:
                future.result()
            for job in itertools.islice(jobs_iter, len(done)):
                futures.add(executor.submit(synthesize_audio_job, job))
    finally:
        for future in futures:
            future.cancel()
        executor.shutdown(wait=True, cancel_futures=True)
        write_manifest(
            audio_dir,
            "google",
            voice,
            language_code,
            _merge_manifest_jobs(preserved_jobs, list(completed.values())),
        )
    return synthesized_count


def _print_voices(language_code):
    for voice_info in list_google_voices(language_code):
        languages = ",".join(voice_info["language_codes"])
        print(f"{voice_info['name']}\t{languages}\t{voice_info['ssml_gender']}")
    return 0


def _get_audio_workers(workers, enrich_only):
    if workers is None:
        workers = K_DEFAULT_WORKERS if enrich_only else K_DEFAULT_NETWORK_WORKERS
    if workers < 1:
        raise ValueError("workers must be greater than zero")
    return workers


def _merge_manifest_jobs(existing: list[AudioJob], updates: list[AudioJob]) -> list[AudioJob]:
    """Merge new clips into the manifest so a lemma holds at most one clip per pronunciation.

    Filenames come from spoken text and tone only, so a new clip can share a filename
    with an existing clip owned by other lemmas. A lemma that already holds a clip with
    the same key keeps it. A lemma may hold several clips with different keys, one per
    reading. The inputs are left unchanged because callers merge the same preserved jobs
    repeatedly.
    """
    jobs_by_filename = {
        job.filename: replace(
            job, article_ids=list(job.article_ids), source_lemma_ids=list(job.source_lemma_ids)
        )
        for job in existing
    }
    held = {
        (lemma_id, job.key): job.filename
        for job in jobs_by_filename.values()
        for lemma_id in job.source_lemma_ids
    }
    for update in updates:
        lemma_ids = [
            lemma_id
            for lemma_id in update.source_lemma_ids
            if held.get((lemma_id, update.key), update.filename) == update.filename
        ]
        job = replace(update, article_ids=list(update.article_ids), source_lemma_ids=lemma_ids)
        current = jobs_by_filename.get(job.filename)
        if current is None:
            if lemma_ids or not update.source_lemma_ids:
                jobs_by_filename[job.filename] = job
        else:
            _merge_job_associations(current, job)
            current.content_sha256 = job.content_sha256
        for lemma_id in lemma_ids:
            held[(lemma_id, job.key)] = job.filename
    return list(jobs_by_filename.values())


def _merge_job_associations(existing: AudioJob, current: AudioJob) -> None:
    for article_id in current.article_ids:
        if article_id not in existing.article_ids:
            existing.article_ids.append(article_id)
    for source_lemma_id in current.source_lemma_ids:
        if source_lemma_id not in existing.source_lemma_ids:
            existing.source_lemma_ids.append(source_lemma_id)
    if existing.pronunciation_source is None:
        existing.pronunciation_source = current.pronunciation_source


def _refresh_job_metadata(existing: AudioJob, current: AudioJob) -> None:
    """Refresh pronunciation metadata while retaining the existing file identity."""
    _merge_job_associations(existing, current)
    existing.key = current.key
    existing.pronunciation_source = current.pronunciation_source
    existing.tone_status = current.tone_status
    existing.tone = current.tone


def _refresh_manifest_metadata(
    existing_jobs: list[AudioJob], current_jobs: list[AudioJob]
) -> list[AudioJob]:
    """Backfill metadata from current pronunciations without changing filenames."""
    by_filename = {job.filename: job for job in current_jobs}
    refreshed: list[AudioJob] = []
    for existing in existing_jobs:
        current = by_filename.get(existing.filename)
        if current is not None:
            _refresh_job_metadata(existing, current)
        refreshed.append(existing)
    return refreshed


def _is_retryable_synthesis_error(exc: Exception) -> bool:
    retryable_names = {
        "ConnectionError",
        "DeadlineExceeded",
        "InternalServerError",
        "RetryError",
        "ResourceExhausted",
        "ServiceUnavailable",
        "TimeoutError",
        "TooManyRequests",
    }
    if any(cls.__name__ in retryable_names for cls in type(exc).__mro__):
        return True

    code = getattr(exc, "code", None)
    code = code() if callable(code) else code
    value = getattr(code, "value", code)
    if isinstance(value, tuple):
        value = value[0]
    return value in {429, 500, 502, 503, 504}


def _prepare_manifest_jobs(
    existing_jobs: list[AudioJob],
    current_jobs: list[AudioJob],
    audio_dir: Path,
    manifest: dict[str, object],
    force: bool,
) -> tuple[list[AudioJob], list[AudioJob]]:
    checksum_index = manifest_checksum_index(manifest)
    raw_items = manifest.get("items", [])
    items = raw_items if isinstance(raw_items, list) else []
    remote_files = {
        item["file"]
        for item in items
        if isinstance(item, dict)
        and item.get("file")
        and item.get("url")
        and item.get("content_sha256")
    }
    preserved_by_filename: dict[str, AudioJob] = {
        job.filename: job
        for job in existing_jobs
        if is_existing_audio_valid(audio_dir, job, manifest, checksum_index, remote_files)
    }
    exact_by_key: dict[tuple, list[AudioJob]] = {}
    for job in preserved_by_filename.values():
        exact_by_key.setdefault(job.key, []).append(job)
    pending: list[AudioJob] = []

    for current in current_jobs:
        preserved = preserved_by_filename.get(current.filename)
        if preserved is None:
            matches = exact_by_key.get(current.key, [])
            identified = [
                j for j in matches if set(j.source_lemma_ids) & set(current.source_lemma_ids)
            ]
            if len(identified) == 1:
                preserved = identified[0]
            elif len(matches) == 1:
                preserved = matches[0]
        if preserved is not None:
            _refresh_job_metadata(preserved, current)
            if force:
                pending.append(replace(current, filename=preserved.filename))
            continue
        if not force and is_existing_audio_valid(
            audio_dir, current, manifest, checksum_index, remote_files
        ):
            current.content_sha256 = file_sha256(output_path_for_job(audio_dir, current))
            preserved_by_filename[current.filename] = current
            continue
        pending.append(current)

    return list(preserved_by_filename.values()), pending


def _enrich_manifest_audio(manifest_path, voice, language_code, dry_run, lemma_dir, audio_dir):
    all_jobs = jobs_from_manifest(
        manifest_path, provider="google", voice=voice, language_code=language_code
    )
    if not dry_run:
        current_jobs = collect_audio_jobs(
            lemma_dir,
            provider="google",
            voice=voice,
            language_code=language_code,
        )
        all_jobs = _refresh_manifest_metadata(all_jobs, current_jobs)
        write_manifest(audio_dir, "google", voice, language_code, all_jobs)
    print(f"{'would refresh' if dry_run else 'refreshed'} {len(all_jobs)} manifest item(s)")
    return 0


def _generate_manifest_audio(
    lemma_dir,
    audio_dir,
    voice,
    language_code,
    dry_run,
    limit,
    force,
    confirm_cost,
    price_per_million_chars,
    workers,
    synthesize,
    manifest_path,
    existing_manifest,
):
    current_jobs = collect_audio_jobs(
        lemma_dir,
        provider="google",
        voice=voice,
        language_code=language_code,
    )
    preserved_jobs, pending_jobs = _prepare_manifest_jobs(
        jobs_from_manifest(
            manifest_path,
            provider="google",
            voice=voice,
            language_code=language_code,
        ),
        current_jobs,
        audio_dir,
        existing_manifest,
        force,
    )

    if dry_run:
        return _print_audio_preview(pending_jobs, price_per_million_chars)

    if limit is None and not confirm_cost:
        raise SystemExit(
            "Refusing full audio generation without --confirm-cost. Run --dry-run first."
        )

    synthesized_count = synthesize_pending_audio(
        pending_jobs, preserved_jobs, audio_dir, voice, language_code, limit, workers, synthesize
    )
    print(f"synthesized {synthesized_count} audio file(s)")
    return 0


def _print_audio_preview(pending_jobs, price_per_million_chars):
    pending = chars = 0
    for job in pending_jobs:
        pending += 1
        chars += len(job.text)
        if pending <= 20:
            print(f"- {job.text} -> {job.filename}")
    print(f"pending api calls: {pending}")
    print(f"pending characters: {chars}")
    print(f"estimated cost: ${chars / 1_000_000 * price_per_million_chars:.4f}")
    return 0


def _synthesize_to_file(job, audio_dir, synthesize):
    output_path = output_path_for_job(audio_dir, job)
    staged_path = output_path.with_name(f".{output_path.name}.{uuid.uuid4().hex}.pending")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        for attempt in range(6):
            staged_path.unlink(missing_ok=True)
            try:
                synthesize(job, staged_path)
                if not staged_path.exists() or staged_path.stat().st_size == 0:
                    raise RuntimeError(
                        f"synthesis returned without creating nonempty output for {output_path}"
                    )
                staged_path.replace(output_path)
                break
            except Exception as exc:
                if not _is_retryable_synthesis_error(exc) or attempt == 5:
                    raise
                time.sleep(2**attempt)
    finally:
        staged_path.unlink(missing_ok=True)
    return output_path
