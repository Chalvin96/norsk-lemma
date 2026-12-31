from __future__ import annotations

import hashlib
import json
import logging
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import requests

from norsk_lexicon.clients.ordbokene.pin import (
    K_ARCHIVE_ASSET,
    K_ARCHIVE_COPY,
    K_ARTICLES_ARCHIVE_URL,
    K_LIST_ASSET,
    K_MARKER,
    K_PUBLISHED_LIST_URL,
    file_sha256,
    source_urls,
    verify,
)
from norsk_lexicon.domain.source.published import published_list_path
from norsk_lexicon.workspace.atomic import write_text_atomically
from norsk_lexicon.workspace.settings import K_REQUEST_TIMEOUT

logger = logging.getLogger(__name__)


def ensure_articles_dir(articles_dir: Path, *, force: bool = False, pin=None) -> None:
    """Make articles_dir hold the archive together with ordbokene's published list.

    The archive also holds unpublished articles, so it is unusable without the list:
    an existing archive without a list, or a list that cannot be fetched, is an error.
    With a source pin, both downloads must match its checksums and come from its release
    assets when it names one; the cache keeps the verified archive and a checksum marker.
    """
    archive_url, list_url = source_urls(pin)
    archive_path = articles_dir.parent / f".fetch-{articles_dir.name}.tar.gz"
    extract_dir = articles_dir.parent / f".fetch-{articles_dir.name}-extract"
    archive_path.unlink(missing_ok=True)
    shutil.rmtree(extract_dir, ignore_errors=True)
    old = articles_dir.parent / f".fetch-{articles_dir.name}-old"
    if not articles_dir.exists() and old.exists():
        old.rename(articles_dir)
    list_path = published_list_path(articles_dir)
    if pin is not None and _has_article_json(articles_dir):
        marker = articles_dir / K_MARKER
        if not marker.is_file() or marker.read_text(encoding="utf-8").strip() != pin.archive_sha256:
            force = True
    if _has_article_json(articles_dir):
        from norsk_lexicon.domain.source.published import load_published_list

        if not force:
            load_published_list(list_path)
        if not force:
            return

    if pin is not None and pin.release_tag:
        archive_content, list_content = _download_pinned_release_assets(pin)
        content = list_content.decode("utf-8")
        archive_source: str | Path | bytes = archive_content
    else:
        content = _fetch_published_list(list_url)
        archive_source = archive_url
        if pin is not None:
            encoded = content.encode("utf-8")
            verify(
                hashlib.sha256(encoded).hexdigest(),
                len(encoded),
                pin.list_sha256,
                pin.list_bytes,
                "published list",
            )
    articles_dir.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(archive_source, bytes):
        logger.info("Extracting verified source archive from release %s", pin.release_tag)
    else:
        logger.info("Downloading source archive from %s", archive_source)
    _download_and_extract_articles(articles_dir, content, archive_source, pin)


def _download_pinned_release_assets(pin) -> tuple[bytes, bytes]:
    """Fetch pinned release assets over anonymous HTTPS first, then authenticated gh.

    Checksum mismatches fail closed immediately without fallback. Live Ordbøkene refresh
    is never used as a silent fallback for a pinned release tag; use `--update-pin`.
    """
    https_error: Exception | None = None
    try:
        return _download_release_assets_https(pin)
    except requests.RequestException as exc:
        https_error = exc
        logger.info(
            "Anonymous HTTPS release download unavailable (%s); trying authenticated gh release download",
            exc,
        )

    gh_assets = _download_release_assets_gh(pin)
    if gh_assets is not None:
        return gh_assets

    raise RuntimeError(
        f"could not download pinned source release {pin.release_tag} from {pin.release_download} "
        f"(HTTPS error: {https_error}); authenticate `gh` for private releases or run "
        "`lexicon fetch --update-pin` to refresh from Ordbøkene"
    ) from https_error


def _download_release_assets_https(pin) -> tuple[bytes, bytes]:
    archive_url, list_url = source_urls(pin)
    list_text = _fetch_published_list(list_url)
    list_bytes = list_text.encode("utf-8")
    verify(
        hashlib.sha256(list_bytes).hexdigest(),
        len(list_bytes),
        pin.list_sha256,
        pin.list_bytes,
        "published list",
    )
    chunks: list[bytes] = []
    with requests.get(archive_url, stream=True, timeout=K_REQUEST_TIMEOUT) as response:
        response.raise_for_status()
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                chunks.append(chunk)
    archive_bytes = b"".join(chunks)
    verify(
        hashlib.sha256(archive_bytes).hexdigest(),
        len(archive_bytes),
        pin.archive_sha256,
        pin.archive_bytes,
        "archive",
    )
    logger.info(
        "Downloaded pinned source from public HTTPS release %s; checksums matched",
        pin.release_tag,
    )
    return archive_bytes, list_bytes


def _download_release_assets_gh(pin) -> tuple[bytes, bytes] | None:
    parsed = urlparse(pin.release_download)
    parts = [part for part in parsed.path.split("/") if part]
    try:
        index = parts.index("releases")
        owner, repo = parts[index - 2], parts[index - 1]
    except (ValueError, IndexError):
        owner = repo = ""
    if parsed.netloc != "github.com" or not owner or not repo:
        logger.info("Authenticated gh release download unavailable: invalid release_download URL")
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="norsk-lexicon-release-") as directory:
            target = Path(directory)
            for asset in (K_ARCHIVE_ASSET, K_LIST_ASSET):
                subprocess.run(
                    [
                        "gh",
                        "release",
                        "download",
                        pin.release_tag,
                        "--repo",
                        f"{owner}/{repo}",
                        "--pattern",
                        asset,
                        "--dir",
                        str(target),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            archive = target / K_ARCHIVE_ASSET
            listing = target / K_LIST_ASSET
            if not archive.is_file() or not listing.is_file():
                raise RuntimeError("gh did not download both pinned release assets")
            verify(
                file_sha256(archive),
                archive.stat().st_size,
                pin.archive_sha256,
                pin.archive_bytes,
                "archive",
            )
            verify(
                file_sha256(listing),
                listing.stat().st_size,
                pin.list_sha256,
                pin.list_bytes,
                "published list",
            )
            logger.info(
                "Downloaded pinned source from authenticated GitHub release %s; checksums matched",
                pin.release_tag,
            )
            return archive.read_bytes(), listing.read_bytes()
    except (FileNotFoundError, OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        logger.info("Authenticated gh release download failed (%s)", exc)
        return None


def _download_published_list(list_path: Path) -> None:
    content = _fetch_published_list()
    list_path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(list_path, content)


def _fetch_published_list(url: str = K_PUBLISHED_LIST_URL) -> str:
    from norsk_lexicon.domain.source.published import parse_published_list

    with requests.get(url, timeout=K_REQUEST_TIMEOUT) as response:
        response.raise_for_status()
        content = response.content
    try:
        parse_published_list(json.loads(content))
    except json.JSONDecodeError as exc:
        raise ValueError(f"published article list from {url} is not JSON") from exc
    return content.decode("utf-8")


def _has_article_json(articles_dir: Path) -> bool:
    return articles_dir.exists() and any(articles_dir.glob("*.json"))


def _download_and_extract_articles(
    articles_dir: Path,
    list_content: str,
    archive_url: str | Path | bytes = K_ARTICLES_ARCHIVE_URL,
    pin=None,
) -> None:
    staging = articles_dir.parent / f".fetch-{articles_dir.name}"
    old = articles_dir.parent / f".fetch-{articles_dir.name}-old"
    for stale in (staging, old):
        if stale.is_dir():
            shutil.rmtree(stale, ignore_errors=True)
        else:
            stale.unlink(missing_ok=True)
    staging.mkdir()
    archive_path = articles_dir.parent / f".fetch-{articles_dir.name}.tar.gz"
    extract_dir = articles_dir.parent / f".fetch-{articles_dir.name}-extract"
    try:
        if isinstance(archive_url, bytes):
            archive_path.write_bytes(archive_url)
        elif isinstance(archive_url, Path):
            shutil.copyfile(archive_url, archive_path)
        else:
            with archive_path.open("wb") as tmp_file:
                with requests.get(archive_url, stream=True, timeout=K_REQUEST_TIMEOUT) as response:
                    response.raise_for_status()
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            tmp_file.write(chunk)
        archive_sha256 = file_sha256(archive_path)
        if pin is not None:
            verify(
                archive_sha256,
                archive_path.stat().st_size,
                pin.archive_sha256,
                pin.archive_bytes,
                "archive",
            )
        extract_dir.mkdir()
        with tarfile.open(archive_path, "r:gz") as archive:
            archive.extractall(extract_dir, filter="data")
        _flatten_into(extract_dir, staging)
        if articles_dir.exists():
            for path in articles_dir.iterdir():
                if path.suffix != ".json" and path.name != published_list_path(articles_dir).name:
                    if path.is_dir():
                        shutil.copytree(path, staging / path.name)
                    else:
                        shutil.copy2(path, staging / path.name)
        published_list_path(staging).write_text(list_content, encoding="utf-8")
        shutil.copyfile(archive_path, staging / K_ARCHIVE_COPY)
        (staging / K_MARKER).write_text(archive_sha256 + "\n", encoding="utf-8")
        shutil.rmtree(old, ignore_errors=True)
        if articles_dir.exists():
            articles_dir.rename(old)
        try:
            staging.rename(articles_dir)
        except BaseException:
            if old.exists():
                old.rename(articles_dir)
            raise
        shutil.rmtree(old, ignore_errors=True)
    finally:
        archive_path.unlink(missing_ok=True)
        shutil.rmtree(extract_dir, ignore_errors=True)
        shutil.rmtree(staging, ignore_errors=True)


def _flatten_into(src: Path, dst: Path) -> None:
    """Move all *.json files found anywhere under src into dst (flat)."""
    moved = 0
    for json_file in src.rglob("*.json"):
        shutil.move(str(json_file), dst / json_file.name)
        moved += 1
    if moved == 0:
        logger.warning("No JSON files found in extracted archive — download may have failed")
