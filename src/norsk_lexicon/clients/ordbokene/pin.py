"""The pinned Ordbøkene source: archive and published list, identified by checksum.

`data/source.json` records both files' SHA-256 and size, the UTC date they were fetched
from Ordbøkene and, once a release holds them, the release tag to download them from. Fetch verifies downloads against the pin and
leaves a marker in the article cache; export and release refuse a cache whose marker
does not match, so every release is built from the snapshot its commit names.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from norsk_lexicon.formats.paths import K_REPO_ROOT
from norsk_lexicon.workspace.atomic import write_text_atomically

K_DEFAULT_SOURCE_PIN = K_REPO_ROOT / "data" / "source.json"
# Explicit repository mapping: private Chalvin96/norsk-lexicon -> public Chalvin96/norsk-lemma.
K_PUBLIC_REPO = "Chalvin96/norsk-lemma"
K_RELEASE_DOWNLOAD = f"https://github.com/{K_PUBLIC_REPO}/releases/download"
K_ARCHIVE_ASSET = "ordbokene-bm-article.tar.gz"
K_LIST_ASSET = "ordbokene-bm-article.json"
K_MARKER = ".source-sha256"
K_ARCHIVE_COPY = ".source-archive.tar.gz"
K_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SourcePin:
    archive_sha256: str
    archive_bytes: int
    list_sha256: str
    list_bytes: int
    release_tag: str | None = None
    release_download: str = K_RELEASE_DOWNLOAD
    fetched: str | None = None


def _pin_path(path: Path | None) -> Path:
    return K_DEFAULT_SOURCE_PIN if path is None else path


def load_source_pin(path: Path | None = None) -> SourcePin | None:
    path = _pin_path(path)
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        pin = SourcePin(
            value["archive"]["sha256"],
            value["archive"]["bytes"],
            value["published_list"]["sha256"],
            value["published_list"]["bytes"],
            value.get("release_tag"),
            value.get("release_download", K_RELEASE_DOWNLOAD),
            value.get("fetched"),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"invalid source pin: {path}") from exc
    sizes = (pin.archive_bytes, pin.list_bytes)
    if (
        not all(K_SHA256.fullmatch(str(s)) for s in (pin.archive_sha256, pin.list_sha256))
        or not all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in sizes)
        or not isinstance(pin.release_tag, (str, type(None)))
        or not str(pin.release_download).startswith("https://")
        or not (pin.fetched is None or _is_iso_date(pin.fetched))
    ):
        raise ValueError(f"invalid source pin: {path}")
    return pin


def _is_iso_date(value: object) -> bool:
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def write_source_pin(path: Path, pin: SourcePin) -> None:
    value = {
        "archive": {"sha256": pin.archive_sha256, "bytes": pin.archive_bytes},
        "published_list": {"sha256": pin.list_sha256, "bytes": pin.list_bytes},
        "release_tag": pin.release_tag,
        "release_download": pin.release_download,
        "fetched": pin.fetched,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(path, json.dumps(value, indent=2) + "\n")


K_ARTICLES_ARCHIVE_URL = "https://ord.uib.no/bm/fil/article.tar.gz"
K_PUBLISHED_LIST_URL = "https://ord.uib.no/bm/fil/article.json"


def source_urls(pin: SourcePin | None) -> tuple[str, str]:
    if pin is None or not pin.release_tag:
        return K_ARTICLES_ARCHIVE_URL, K_PUBLISHED_LIST_URL
    base = f"{pin.release_download}/{pin.release_tag}"
    return f"{base}/{K_ARCHIVE_ASSET}", f"{base}/{K_LIST_ASSET}"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(actual_sha256: str, actual_bytes: int, sha256: str, size: int, what: str) -> None:
    if actual_sha256 != sha256 or actual_bytes != size:
        raise ValueError(f"{what} checksum mismatch: expected {sha256}, got {actual_sha256}")


def validate_articles_cache(articles_dir: Path, path: Path | None = None) -> SourcePin | None:
    """Return the pin when the cache was fetched from it; None when no pin exists yet."""
    pin = load_source_pin(path)
    if pin is None:
        return None
    marker = articles_dir / K_MARKER
    found = marker.read_text(encoding="utf-8").strip() if marker.is_file() else "none"
    if found != pin.archive_sha256:
        raise ValueError(
            f"article cache is not the pinned snapshot: expected archive {pin.archive_sha256}, "
            f"found {found}; run `lexicon fetch --force`"
        )
    return pin
