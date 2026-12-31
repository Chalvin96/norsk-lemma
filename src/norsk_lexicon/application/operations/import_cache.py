from __future__ import annotations

import json
import os
import re
import subprocess
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path

import requests

from norsk_lexicon.application.operations.enrichment.audio import (
    load_manifest,
    manifest_path,
    save_manifest,
)
from norsk_lexicon.application.operations.enrichment.audio_gaps import (
    K_LANGUAGE_CODE,
    K_VOICE,
)
from norsk_lexicon.workspace.settings import K_DEFAULT_AUDIO_DIR, K_REQUEST_TIMEOUT


def add_parser(sub):
    parser = sub.add_parser("import-cache", help="Import audio metadata from a release archive.")
    parser.add_argument("source", nargs="?")
    parser.add_argument("--audio-dir", type=Path, default=K_DEFAULT_AUDIO_DIR)
    parser.add_argument("--dry-run", action="store_true")
    parser.set_defaults(func=run)


def run(args):
    target = manifest_path(args.audio_dir, K_VOICE)
    with _resolve_source(args.source, target) as source:
        manifest = load_manifest(target) or (
            {
                "provider": "google",
                "voice": K_VOICE,
                "language_code": K_LANGUAGE_CODE,
                "format": "mp3",
                "items": [],
            }
        )
        added, conflicts = _merge_items(manifest, _archive_items(source))
        if not args.dry_run:
            save_manifest(target, manifest)
        print(f"added {added} file(s); conflicts: {conflicts}")


def _latest_release():
    remote = subprocess.check_output(
        ["git", "config", "--get", "remote.origin.url"], text=True
    ).strip()
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", remote)
    if not match:
        raise ValueError("origin is not a GitHub repository")
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = requests.get(
        f"https://api.github.com/repos/{match[1]}/releases/latest",
        headers=headers,
        timeout=K_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    assets = response.json()["assets"]
    return next(
        asset["url"] for asset in assets if re.fullmatch(r"lexicon-.*\.tar\.gz", asset["name"])
    )


@contextmanager
def _resolve_source(source, target):
    headers = {}
    if not source:
        source = _latest_release()
        headers["Accept"] = "application/octet-stream"
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
    if not source.startswith("https://"):
        if "://" in source:
            raise ValueError("cache URL must use https")
        yield source
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as file:
            temporary = Path(file.name)
            with requests.get(
                source, headers=headers, stream=True, timeout=K_REQUEST_TIMEOUT
            ) as response:
                response.raise_for_status()
                for chunk in response.iter_content(1024 * 1024):
                    file.write(chunk)
        yield temporary
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _archive_items(source):
    with tarfile.open(source, "r:gz") as archive:
        for member in archive:
            parts = Path(member.name).parts
            if (
                len(parts) != 2
                or parts[0] not in {"lemma", "editorial"}
                or not member.isfile()
                or not member.name.endswith(".json")
            ):
                continue
            with archive.extractfile(member) as file:
                payload = json.load(file)
            identity = payload.get("id", {})
            for lemma in payload.get("lemmas", []):
                for clip in (lemma.get("audio") or {}).get("lemma", []):
                    incoming = {
                        key: clip.get(key)
                        for key in (
                            "text",
                            "file",
                            "path",
                            "url",
                            "pronunciation_source",
                            "tone_status",
                            "tone",
                            "content_sha256",
                        )
                    }
                    incoming["article_ids"] = (
                        [identity["value"]] if identity.get("source") == "ordbokene" else []
                    )
                    lemma_id = lemma.get("source_lemma_id")
                    incoming["source_lemma_ids"] = [lemma_id] if isinstance(lemma_id, int) else []
                    yield incoming


def _merge_items(manifest, incoming_items):
    items = {item["file"]: item for item in manifest["items"]}
    added = conflicts = 0
    for incoming in incoming_items:
        filename = incoming["file"]
        if filename not in items:
            items[filename] = incoming
            added += 1
            continue
        current = items[filename]
        if any(
            current.get(key) != incoming[key]
            for key in (
                "text",
                "path",
                "url",
                "tone_status",
                "tone",
                "content_sha256",
                "pronunciation_source",
            )
        ):
            conflicts += 1
        for key in ("article_ids", "source_lemma_ids"):
            for value in incoming[key]:
                if value not in current[key]:
                    current[key].append(value)
    manifest["items"] = list(items.values())
    return added, conflicts
