"""Tests for public mirror export scanner and sync script."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from norsk_lexicon.formats.paths import K_REPO_ROOT

K_CHECKER = K_REPO_ROOT / "scripts" / "check_public_export.py"
K_SYNC_SCRIPT = K_REPO_ROOT / "scripts" / "sync_public_mirror"
K_GITATTRIBUTES = (
    ".gitattributes export-ignore\n/.public-mirror export-ignore\n/openspec export-ignore\n"
)
K_GIT_IDENTITY = ("-c", "user.name=Lexicon Test", "-c", "user.email=test@example.com")
K_TERM = "acmebox"
K_KEY_HEADER = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"


def _scan(
    tmp_path: Path, files: dict[str, str], *arguments: str, terms: str | None = K_TERM
) -> subprocess.CompletedProcess[str]:
    tree = tmp_path / "tree"
    tree.mkdir(exist_ok=True)
    for relative, content in files.items():
        target = tree / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    command = [sys.executable, str(K_CHECKER), "--root", str(tree), *arguments]
    if terms is not None:
        denylist = tmp_path / "denylist.txt"
        denylist.write_text(f"# infrastructure terms\n\n{terms}\n", encoding="utf-8")
        command += ["--denylist", str(denylist)]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def test_check_public_export_clean_tree_passes(tmp_path: Path) -> None:
    result = _scan(tmp_path, {"README.md": "Norsk Lemma\n"})
    assert result.returncode == 0, result.stdout
    assert result.stdout == ""


def _quad(*octets: int) -> str:
    return ".".join(str(octet) for octet in octets)


@pytest.mark.parametrize(
    "address",
    [_quad(192, 168, 1, 10), _quad(10, 0, 0, 5), _quad(172, 20, 3, 4), _quad(100, 100, 1, 1)],
)
def test_check_public_export_flags_private_ipv4(tmp_path: Path, address: str) -> None:
    result = _scan(tmp_path, {"net.txt": f"host: {address}\n"})
    assert result.returncode == 1
    assert "net.txt:1: private-ipv4" in result.stdout
    assert address not in result.stdout


def test_check_public_export_flags_private_key_and_forbidden_files(tmp_path: Path) -> None:
    result = _scan(tmp_path, {"key.txt": K_KEY_HEADER + "\n", ".env": "SECRET=1\n"})
    assert result.returncode == 1
    assert "key.txt:1: private-key" in result.stdout
    assert ".env: forbidden-file-name" in result.stdout


def test_check_public_export_flags_denylist_terms_and_requires_denylist(tmp_path: Path) -> None:
    result = _scan(tmp_path, {"notes.md": f"ssh {K_TERM}\n"})
    assert result.returncode == 1
    assert "notes.md:1: denylist-term" in result.stdout
    assert K_TERM not in result.stdout.lower()

    missing = _scan(tmp_path, {"README.md": "ok\n"}, "--require-denylist", terms=None)
    assert missing.returncode == 2


def _git(repo: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *K_GIT_IDENTITY, *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _setup_fake_gitleaks(bin_dir: Path) -> None:
    """Provide a fast deterministic gitleaks stub matching K_VERSION for isolated unit tests."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    stub = bin_dir / "gitleaks"
    stub.write_text(
        """#!/usr/bin/env python3
import json, pathlib, sys
if len(sys.argv) > 1 and sys.argv[1] == "version":
    print("8.30.0")
    sys.exit(0)
report_path = pathlib.Path(sys.argv[sys.argv.index("--report-path") + 1])
stage = pathlib.Path(sys.argv[-1])
findings = []
for path in sorted(stage.rglob("*")):
    if not path.is_file():
        continue
    for lineno, line in enumerate(path.read_text(errors="replace").splitlines(), start=1):
        if "ghp_" in line:
            findings.append({"File": str(path), "StartLine": lineno, "RuleID": "github-pat"})
report_path.write_text(json.dumps(findings))
sys.exit(1 if findings else 0)
""",
        encoding="utf-8",
    )
    stub.chmod(0o755)


def test_sync_public_mirror_exports_clean_tree_and_blocks_leaks(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    _setup_fake_gitleaks(bin_dir)

    mirror = tmp_path / "mirror.git"
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(mirror)], check=True)
    subprocess.run(["git", "clone", "-q", str(mirror), str(seed)], check=True)
    _git(seed, "checkout", "-q", "-b", "main")
    (seed / "old.txt").write_text("old\n", encoding="utf-8")
    _git(seed, "add", "-A")
    _git(seed, "commit", "-q", "-m", "initial")
    _git(seed, "push", "-q", "origin", "HEAD:main")

    private = tmp_path / "private"
    subprocess.run(["git", "init", "-q", str(private)], check=True)
    (private / "hello.txt").write_text("hello\n", encoding="utf-8")
    (private / ".gitattributes").write_text(K_GITATTRIBUTES, encoding="utf-8")
    (private / ".public-mirror").mkdir()
    (private / ".public-mirror/denylist.txt").write_text(f"{K_TERM}\n", encoding="utf-8")
    (private / "openspec/draft.md").parent.mkdir(parents=True)
    (private / "openspec/draft.md").write_text(f"internal {K_TERM}\n", encoding="utf-8")
    _git(private, "add", "-A")
    _git(private, "commit", "-q", "-m", "private state")
    short_sha = _git(private, "rev-parse", "--short", "HEAD").strip()

    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
        "NORSK_LEMMA_MIRROR_URL": str(mirror),
        "PYTHON": sys.executable,
        "GIT_AUTHOR_NAME": "Lexicon Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Lexicon Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }

    check_res = subprocess.run(
        [str(K_SYNC_SCRIPT), "--check", "HEAD"],
        cwd=private,
        env=env,
        capture_output=True,
        text=True,
    )
    assert check_res.returncode == 0, check_res.stdout + check_res.stderr

    sync_res = subprocess.run(
        [str(K_SYNC_SCRIPT), "HEAD"], cwd=private, env=env, capture_output=True, text=True
    )
    assert sync_res.returncode == 0, sync_res.stdout + sync_res.stderr
    assert _git(mirror, "ls-tree", "-r", "--name-only", "main").split() == ["hello.txt"]
    assert _git(mirror, "log", "-1", "--format=%s", "main").strip() == (
        f"Sync private norsk-lexicon {short_sha}"
    )

    # Planted secret blocks sync without modifying mirror.
    head_before = _git(mirror, "rev-parse", "main").strip()
    (private / "leak.txt").write_text("ghp_1234567890abcdef\n", encoding="utf-8")
    _git(private, "add", "leak.txt")
    _git(private, "commit", "-q", "-m", "add leak")
    blocked = subprocess.run(
        [str(K_SYNC_SCRIPT), "HEAD"], cwd=private, env=env, capture_output=True, text=True
    )
    assert blocked.returncode != 0
    assert "leak.txt:1: github-pat" in blocked.stdout
    assert _git(mirror, "rev-parse", "main").strip() == head_before
