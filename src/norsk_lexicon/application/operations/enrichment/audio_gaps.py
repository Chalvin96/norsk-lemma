"""Local TTS for every admitted lemma and editorial word that still has no recording.

Collects from the article source, not from an exported lemma directory: the raw
lemma carries the pronunciation that names the recording. Clips already in the
manifest are reused by filename; only the rest is synthesized, never uploaded.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from norsk_lexicon.application.operations.enrichment.audio import (
    audio_filename,
    file_sha256,
    jobs_from_manifest,
    normalize_audio_text,
    output_path_for_job,
    write_manifest,
)
from norsk_lexicon.application.operations.enrichment.expression_pronunciation import (
    primary_form,
)
from norsk_lexicon.application.operations.enrichment.generate_audio import (
    _merge_manifest_jobs,
    synthesize_pending_audio,
)
from norsk_lexicon.clients.tts.google_tts import synthesize_google_mp3
from norsk_lexicon.domain.source.audio import AudioJob
from norsk_lexicon.domain.source.pronunciation_overlay import get_editorial_pronunciation

K_MAX_ESTIMATED_COST = 15.0
K_PRICE_PER_MILLION_CHARS = 30.0
K_PROVIDER = "google"
K_VOICE = "nb-NO-Chirp3-HD-Aoede"
K_LANGUAGE_CODE = "nb-NO"


def spoken_text(lemma: str) -> str | None:
    """What the voice reads: alternatives resolved, affix hyphens and slashes removed."""
    text = primary_form(lemma)
    if text is None:
        return None
    text = normalize_audio_text(text.strip("-").replace("/", " "))
    return text or None


@dataclass
class GapPlan:
    jobs: dict[tuple, AudioJob] = field(default_factory=dict)
    lemma_jobs: dict[tuple, tuple] = field(default_factory=dict)
    reused: set[str] = field(default_factory=set)

    def local_files(self, audio_dir: Path) -> list[AudioJob]:
        """New clips already on disk from an earlier, interrupted run."""
        return [
            job
            for job in self.jobs.values()
            if job.filename not in self.reused
            and (path := output_path_for_job(audio_dir, job)).exists()
            and path.stat().st_size > 0
        ]

    @property
    def pending(self) -> list[AudioJob]:
        return [job for job in self.jobs.values() if job.filename not in self.reused]


def plan_gaps(
    articles_dir: Path, editorial_dir: Path, existing: dict, held: set[tuple] | None = None
) -> tuple[GapPlan, Counter]:
    from norsk_lexicon.domain.source.io import iter_exploded

    plan = GapPlan()
    outcomes: Counter[str] = Counter()
    held = held or set()
    for article_id, raw in iter_exploded(articles_dir):
        for index, lemma in enumerate(raw.get("lemmas", [])):
            if not isinstance(lemma, dict):
                continue
            text = spoken_text(str(lemma.get("lemma") or ""))
            if text is None:
                outcomes["unspeakable"] += 1
                continue
            pron = (lemma.get("pronunciation") or [{}])[0]
            identity = lemma.get("id")
            association = (
                (text, "lemma", identity)
                if type(identity) is int
                else (text, "article", article_id)
            )
            if association in held:
                continue
            job = _job_for(plan, text, pron, existing)
            if (text, "article", article_id) not in held and article_id not in job.article_ids:
                job.article_ids.append(article_id)
            if (
                type(identity) is int
                and (text, "lemma", identity) not in held
                and identity not in job.source_lemma_ids
            ):
                job.source_lemma_ids.append(identity)
            plan.lemma_jobs[("article", article_id, index)] = job.key
    for path in sorted(editorial_dir.glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        text = spoken_text(entry["lemma"])
        if text is None:
            outcomes["unspeakable"] += 1
            continue
        job = _job_for(plan, text, (get_editorial_pronunciation(entry) or [{}])[0], existing)
        plan.lemma_jobs[("editorial", path.name, 0)] = job.key
    return plan, outcomes


def estimate_cost(jobs: list[AudioJob], price: float = K_PRICE_PER_MILLION_CHARS) -> dict:
    characters = sum(len(job.text) for job in jobs)
    return {
        "files": len(jobs),
        "characters": characters,
        "estimated_cost_usd": round(characters / 1_000_000 * price, 6),
    }


def run(
    articles_dir: Path,
    editorial_dir: Path,
    audio_dir: Path,
    existing_manifest: Path,
    *,
    dry_run: bool = False,
    confirm_cost: bool = False,
    workers: int = 8,
    synthesize: Callable[[AudioJob, Path], None] = synthesize_google_mp3,
) -> dict[str, Any]:
    existing_jobs = jobs_from_manifest(
        existing_manifest, provider=K_PROVIDER, voice=K_VOICE, language_code=K_LANGUAGE_CODE
    )
    existing: dict[Any, dict[str, Any]] = {
        job.filename: {"content_sha256": job.content_sha256} for job in existing_jobs
    }
    by_key: dict[tuple[Any, ...], list[AudioJob]] = {}
    by_text: dict[Any, list[AudioJob]] = {}
    held = set()
    for job in existing_jobs:
        by_key.setdefault(job.key, []).append(job)
        by_text.setdefault(job.text, []).append(job)
        for identity in job.source_lemma_ids:
            held.add((job.text, "lemma", identity))
        for article_id in job.article_ids:
            held.add((job.text, "article", article_id))
    for key, matches in by_key.items():
        if len(matches) == 1:
            existing[key] = {
                "file": matches[0].filename,
                "content_sha256": matches[0].content_sha256,
            }
    for text, matches in by_text.items():
        clip = min(matches, key=lambda job: job.filename)
        existing[text] = {"file": clip.filename, "content_sha256": clip.content_sha256}
    plan, outcomes = plan_gaps(articles_dir, editorial_dir, existing, held)
    new_clips = plan.pending
    on_disk = plan.local_files(audio_dir)
    on_disk_names = {job.filename for job in on_disk}
    pending = [job for job in new_clips if job.filename not in on_disk_names]
    estimate = estimate_cost(pending)
    report: dict[str, Any] = {
        "lemmas_without_audio": sum(
            plan.jobs[key].filename not in plan.reused for key in plan.lemma_jobs.values()
        ),
        "distinct_clips": len(plan.jobs),
        "reused_existing_clips": len(plan.reused),
        "already_synthesized_locally": len(on_disk),
        "unspeakable": outcomes["unspeakable"],
        **estimate,
    }
    if dry_run:
        return report
    if estimate["estimated_cost_usd"] > K_MAX_ESTIMATED_COST:
        raise SystemExit(f"estimated TTS cost exceeds ${K_MAX_ESTIMATED_COST}: {estimate}")
    if not confirm_cost:
        raise SystemExit("refusing to synthesize without --confirm-cost; run --dry-run first")
    missing_hash = [
        j.filename
        for j in plan.jobs.values()
        if j.content_sha256 is None and j.filename in plan.reused
    ]
    if missing_hash:
        raise SystemExit(f"existing manifest clips without content_sha256: {missing_hash[:3]}")
    for job in on_disk:
        job.content_sha256 = file_sha256(output_path_for_job(audio_dir, job))
    try:
        synthesized = synthesize_pending_audio(
            pending, existing_jobs, audio_dir, K_VOICE, K_LANGUAGE_CODE, None, workers, synthesize
        )
    finally:
        upload = _write_upload_manifest(audio_dir, new_clips)
    write_manifest(
        audio_dir,
        "google",
        K_VOICE,
        K_LANGUAGE_CODE,
        _merge_manifest_jobs(existing_jobs, list(plan.jobs.values())),
    )
    report.update(
        synthesized=synthesized,
        upload_manifest=str(upload),
        upload_files=len(new_clips),
        upload_bytes=sum(output_path_for_job(audio_dir, job).stat().st_size for job in new_clips),
    )
    return report


def _write_upload_manifest(audio_dir: Path, jobs: list[AudioJob]) -> Path:
    target = audio_dir / f"upload-manifest-{K_PROVIDER}-{K_VOICE}.json"
    previous = jobs_from_manifest(
        target, provider=K_PROVIDER, voice=K_VOICE, language_code=K_LANGUAGE_CODE
    )
    local = {
        job.filename: job
        for job in previous + jobs
        if job.content_sha256 and output_path_for_job(audio_dir, job).is_file()
    }
    return write_manifest(
        audio_dir, K_PROVIDER, K_VOICE, K_LANGUAGE_CODE, list(local.values()), path=target
    )


def _job_for(plan: GapPlan, text: str, pron: dict, existing: dict[Any, dict[str, Any]]) -> AudioJob:
    tone_status, tone = pron.get("tone_status"), pron.get("tone")
    key = (text, tone_status, tone)
    job = plan.jobs.get(key)
    if job is None:
        job = AudioJob(
            key=key,
            text=text,
            provider=K_PROVIDER,
            voice=K_VOICE,
            language_code=K_LANGUAGE_CODE,
            filename=audio_filename(K_PROVIDER, K_VOICE, K_LANGUAGE_CODE, text, tone_status, tone),
            pronunciation_source=pron.get("source"),
            tone_status=tone_status,
            tone=tone,
        )
        plan.jobs[key] = job
        item = existing.get(job.filename) or existing.get(key) or existing.get(text)
        if item is not None:
            job.filename = item.get("file", job.filename)
            job.content_sha256 = item.get("content_sha256")
            plan.reused.add(job.filename)
    return job
