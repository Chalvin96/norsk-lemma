"""Scan the working tree (tracked and unignored files, no git history) with gitleaks."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

K_VERSION = "8.30.0"
K_RELEASE_URL = (
    f"https://github.com/gitleaks/gitleaks/releases/download/v{K_VERSION}/"
    f"gitleaks_{K_VERSION}_linux_x64.tar.gz"
)
K_RELEASE_SHA256 = "79a3ab579b53f71efd634f3aaf7e04a0fa0cf206b7ed434638d1547a2470a66e"
K_CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "norsk-lexicon"
K_REPO_ROOT = Path(__file__).resolve().parent.parent
K_CONFIG = K_REPO_ROOT / ".gitleaks.toml"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=K_REPO_ROOT)
    parser.add_argument("--config", type=Path, default=K_CONFIG)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory) / "tree"
        stage.mkdir()
        _stage(options.root.resolve(), stage)
        result = subprocess.run(
            _command(stage, options.config.resolve()), capture_output=True, check=False
        )
        report = Path(directory) / "report.json"
        if report.exists() and report.stat().st_size:
            for finding in json.loads(report.read_text(encoding="utf-8")):
                path = Path(finding["File"]).relative_to(stage)
                print(f"{path}:{finding['StartLine']}: {finding['RuleID']}")
        if result.returncode not in (0, 1):
            print("gitleaks failed to run", file=sys.stderr)
    return result.returncode


def _tree_files(root: Path) -> list[str]:
    listing = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if listing.returncode == 0:
        paths = {item.decode() for item in listing.stdout.split(b"\0") if item}
        return sorted(path for path in paths if (root / path).is_file())
    return _plain_tree_files(root)


def _plain_tree_files(root: Path) -> list[str]:
    paths: list[str] = []
    for directory, _subdirectories, names in os.walk(root):
        for name in names:
            paths.append(str((Path(directory) / name).relative_to(root)))
    return sorted(paths)


def _stage(root: Path, destination: Path) -> None:
    for relative in _tree_files(root):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / relative, target)


def _installed_binary() -> str | None:
    binary = shutil.which("gitleaks")
    if binary is None:
        return None
    version = subprocess.run([binary, "version"], capture_output=True, text=True, check=False)
    return binary if version.stdout.strip().lstrip("v") == K_VERSION else None


def _downloaded_binary() -> str:
    binary = K_CACHE_DIR / f"gitleaks-{K_VERSION}" / "gitleaks"
    if binary.exists():
        return str(binary)
    binary.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        archive = Path(directory) / "gitleaks.tar.gz"
        urllib.request.urlretrieve(K_RELEASE_URL, archive)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != K_RELEASE_SHA256:
            raise SystemExit("gitleaks download failed its checksum")
        with tarfile.open(archive) as bundle:
            member = bundle.getmember("gitleaks")
            member.name = binary.name
            bundle.extract(member, binary.parent, filter="data")
    binary.chmod(0o755)
    return str(binary)


def _command(stage: Path, config: Path) -> list[str]:
    arguments = [
        "dir",
        "--no-banner",
        "--redact",
        "--exit-code",
        "1",
        "--report-format",
        "json",
        "--report-path",
        str(stage.parent / "report.json"),
    ]
    binary = _installed_binary()
    if binary is not None:
        return [binary, *arguments, "-c", str(config), str(stage)]
    return [_downloaded_binary(), *arguments, "-c", str(config), str(stage)]


if __name__ == "__main__":
    sys.exit(main())
