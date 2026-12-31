from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from norsk_lexicon.domain.source.audio import AudioJob
from norsk_lexicon.workspace.atomic import write_text_atomically

_SPACE_RE = re.compile(r"\s+")


def normalize_audio_text(text: str) -> str:
    return _SPACE_RE.sub(" ", text.strip())


def audio_filename(
    provider: str,
    voice: str,
    language_code: str,
    text: str,
    tone_status: str | None,
    tone: int | None,
) -> str:
    normalized = normalize_audio_text(text)
    digest = hashlib.sha256(
        f"{provider}|{voice}|{language_code}|{normalized}|{tone_status}|{tone}".encode()
    ).hexdigest()
    return f"{digest[:12]}.mp3"


def collect_audio_jobs(
    lemma_dir: Path,
    *,
    provider: str,
    voice: str,
    language_code: str,
    include_expressions: bool = False,
) -> list[AudioJob]:
    jobs_by_key: dict[tuple[str, str | None, int | None], AudioJob] = {}

    for path in sorted(lemma_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        article_id = data["id"]["value"]
        for lemma in data.get("lemmas", []):
            if not isinstance(lemma, dict):
                continue
            text = normalize_audio_text(str(lemma.get("lemma") or ""))
            if (
                not text
                or (not include_expressions and _is_expression(lemma, text))
                or _is_unaudioable(text)
            ):
                continue

            job = _get_audio_job(jobs_by_key, lemma, text, provider, voice, language_code)
            if article_id not in job.article_ids:
                job.article_ids.append(article_id)
            source_lemma_id = lemma.get("source_lemma_id")
            if isinstance(source_lemma_id, int) and source_lemma_id not in job.source_lemma_ids:
                job.source_lemma_ids.append(source_lemma_id)

    return [
        jobs_by_key[key]
        for key in sorted(
            jobs_by_key,
            key=lambda item: (item[0], item[1] or "", -1 if item[2] is None else item[2]),
        )
    ]


def output_path_for_job(audio_dir: Path, job: AudioJob) -> Path:
    return audio_dir / "lemma" / job.provider / job.voice / job.filename


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


K_MANIFEST_SHARDS = 128
K_MANIFEST_HEADER = "header.json"


def manifest_path(audio_dir: Path, voice: str, provider: str = "google") -> Path:
    """Directory of the sharded voice manifest for one voice."""
    return audio_dir / f"manifest-{provider}-{voice}"


def load_manifest(path: Path) -> dict[str, Any]:
    if not path.exists():
        previous = path.with_name(f".{path.name}.old")
        if previous.is_dir():
            path = previous
    if path.is_dir():
        header = json.loads((path / K_MANIFEST_HEADER).read_text(encoding="utf-8"))
        items = [
            json.loads(line)
            for shard in sorted(path.glob("*.jsonl"))
            for line in shard.read_text(encoding="utf-8").split("\n")
            if line
        ]
        return {**header, "items": items}
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _manifest_shard(item: dict[str, Any]) -> int:
    digest = hashlib.sha256(str(item.get("path") or item.get("file") or "").encode("utf-8"))
    return int(digest.hexdigest()[:8], 16) % K_MANIFEST_SHARDS


def save_manifest(path: Path, manifest: dict[str, Any]) -> Path:
    """Write the manifest as a header plus fixed, sorted JSONL shards so git diffs stay small.

    The folder is built beside the target and swapped in, so a crash leaves either the
    previous manifest or the new one; load_manifest also reads the previous folder if a
    crash falls between the two renames.
    """
    _validate_manifest_lemma_uniqueness(manifest)
    staging = path.with_name(f".{path.name}.new")
    previous = path.with_name(f".{path.name}.old")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        header = {key: value for key, value in manifest.items() if key != "items"}
        write_text_atomically(
            staging / K_MANIFEST_HEADER,
            json.dumps(header, ensure_ascii=False, sort_keys=True) + "\n",
        )
        shards: list[list[dict[str, Any]]] = [[] for _ in range(K_MANIFEST_SHARDS)]
        for item in manifest.get("items", []):
            shards[_manifest_shard(item)].append(item)
        for index, items in enumerate(shards):
            lines = [
                json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                for item in sorted(
                    items, key=lambda i: (str(i.get("path") or ""), json.dumps(i, sort_keys=True))
                )
            ]
            write_text_atomically(
                staging / f"{index:02x}.jsonl", "".join(f"{line}\n" for line in lines)
            )
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    if path.exists():
        shutil.rmtree(previous, ignore_errors=True)
        path.rename(previous)
    staging.rename(path)
    shutil.rmtree(previous, ignore_errors=True)
    return path


def _validate_manifest_lemma_uniqueness(manifest: dict[str, Any]) -> None:
    """Reject a lemma that holds two clips for the same pronunciation.

    Export attaches audio only when exactly one clip matches a lemma's spoken text and
    tone, so such a manifest would silently drop that lemma's audio.
    """
    owners: dict[tuple[int, Any, Any, Any], str] = {}
    for item in manifest.get("items", []):
        if not isinstance(item, dict):
            continue
        file = str(item.get("file") or item.get("path") or "<unknown>")
        reading = (item.get("text"), item.get("tone_status"), item.get("tone"))
        for lemma_id in item.get("source_lemma_ids", []):
            if not isinstance(lemma_id, int):
                continue
            previous = owners.setdefault((lemma_id, *reading), file)
            if previous != file:
                raise ValueError(
                    f"audio manifest maps source_lemma_id {lemma_id} to multiple clips "
                    f"for the same pronunciation ({previous}, {file})"
                )


def jobs_from_manifest(
    path: Path, *, provider: str, voice: str, language_code: str
) -> list[AudioJob]:
    manifest = load_manifest(path)
    jobs = []
    for item in manifest.get("items", []):
        if not isinstance(item, dict):
            continue
        text = item.get("text") or ""
        tone_status = item.get("tone_status")
        tone = item.get("tone")
        filename = item.get("file") or ""
        if not text or not filename:
            continue
        jobs.append(
            AudioJob(
                key=(text, tone_status, tone),
                text=text,
                provider=provider,
                voice=voice,
                language_code=language_code,
                filename=filename,
                article_ids=item.get("article_ids") or [],
                source_lemma_ids=item.get("source_lemma_ids") or [],
                pronunciation_source=item.get("pronunciation_source"),
                tone_status=tone_status,
                tone=tone,
                content_sha256=item.get("content_sha256"),
            )
        )
    return jobs


def write_manifest(
    audio_dir: Path,
    provider: str,
    voice: str,
    language_code: str,
    jobs: list[AudioJob],
    *,
    path: Path | None = None,
) -> Path:
    manifest = {
        "provider": provider,
        "voice": voice,
        "language_code": language_code,
        "format": "mp3",
        "items": [
            {
                "text": job.text,
                "file": job.filename,
                "path": job.relative_path,
                "url": job.public_url,
                "article_ids": job.article_ids,
                "source_lemma_ids": job.source_lemma_ids,
                "pronunciation_source": job.pronunciation_source,
                "tone_status": job.tone_status,
                "tone": job.tone,
                "content_sha256": job.content_sha256,
            }
            for job in jobs
        ],
    }
    _validate_manifest_lemma_uniqueness(manifest)
    path = path or manifest_path(audio_dir, voice, provider)
    if path.suffix != ".json":
        return save_manifest(path, manifest)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return path


def is_existing_audio_valid(
    audio_dir: Path,
    job: AudioJob,
    manifest: dict[str, Any] | None = None,
    checksum_index: dict[str, str] | None = None,
    remote_files: set[str] | None = None,
) -> bool:
    path = output_path_for_job(audio_dir, job)
    if not path.exists():
        if remote_files is not None:
            return job.filename in remote_files
        return any(
            item.get("file") == job.filename and item.get("url") and item.get("content_sha256")
            for item in (manifest or {}).get("items", [])
            if isinstance(item, dict)
        )
    if path.stat().st_size == 0:
        return False
    expected = (
        checksum_index.get(job.filename)
        if checksum_index is not None
        else manifest_checksum_index(manifest or {}).get(job.filename)
    )
    return expected is None or file_sha256(path) == expected


def manifest_checksum_index(manifest: dict[str, Any]) -> dict[str, str]:
    """Build the manifest filename/checksum index once for O(1) lookups."""
    index: dict[str, str] = {}
    for item in manifest.get("items", []):
        if not isinstance(item, dict):
            continue
        filename = item.get("file")
        checksum = item.get("content_sha256")
        if isinstance(filename, str) and isinstance(checksum, str):
            index.setdefault(filename, checksum)
    return index


def _is_expression(lemma: dict[str, Any], text: str) -> bool:
    return bool(lemma.get("is_sub_article")) or " " in text


def _is_unaudioable(text: str) -> bool:
    # affixes, single chars, slash-units, digit-bearing strings
    return (
        text.startswith("-")
        or text.endswith("-")
        or len(text) == 1
        or "/" in text
        or any(c.isdigit() for c in text)
    )


def _best_pronunciation_for_lemma(lemma: dict[str, Any], text: str) -> dict[str, Any]:
    pron = lemma.get("pronunciation") or []
    if pron and isinstance(pron[0], dict):
        return pron[0]
    for form in lemma.get("word_forms", []):
        if not isinstance(form, dict) or form.get("word_form") != text:
            continue
        pron = form.get("pronunciation") or []
        if pron and isinstance(pron[0], dict):
            return pron[0]
    return {}


def _get_audio_job(jobs_by_key, lemma, text, provider, voice, language_code):
    pron = _best_pronunciation_for_lemma(lemma, text)
    tone_status = pron.get("tone_status") if pron else None
    tone = pron.get("tone") if pron else None
    key = (text, tone_status, tone)
    job = jobs_by_key.get(key)
    if job is None:
        job = AudioJob(
            key=key,
            text=text,
            provider=provider,
            voice=voice,
            language_code=language_code,
            filename=audio_filename(provider, voice, language_code, text, tone_status, tone),
            pronunciation_source=pron.get("source") if pron else None,
            tone_status=tone_status,
            tone=tone,
        )
        jobs_by_key[key] = job

    return job
