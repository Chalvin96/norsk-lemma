"""Tests for README.md release-count generation and --check drift detection."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from norsk_lexicon.formats.paths import K_REPO_ROOT

K_SCRIPT = K_REPO_ROOT / "scripts" / "sync_readme_counts.py"


def _fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    metadata = tmp_path / "release-metadata.json"
    metadata.write_text(
        json.dumps(
            {
                "tag": "lexicon-2026.12.05.1",
                "schema_version": 7,
                "source_fetched": "2026-12-03",
                "articles": {
                    "total": 102,
                    "ordbokene": 100,
                    "editorial": 2,
                    "pending": 1,
                    "stale": 0,
                },
                "fields": {
                    "total": 500,
                    "generated": 490,
                    "editorial": 9,
                    "pending": 1,
                    "stale": 0,
                },
            }
        ),
        encoding="utf-8",
    )
    source_pin = tmp_path / "source.json"
    source_pin.write_text(json.dumps({"fetched": "2026-12-03"}), encoding="utf-8")
    editorial_dir = tmp_path / "words"
    editorial_dir.mkdir()
    (editorial_dir / "a.json").write_text("{}", encoding="utf-8")
    (editorial_dir / "b.json").write_text("{}", encoding="utf-8")
    readme = tmp_path / "README.md"
    readme.write_text(
        "# Norsk Lemma\n\n"
        "<!-- release-summary:start -->\nold summary\n<!-- release-summary:end -->\n\n"
        "- **Some content is untranslated.** "
        "<!-- release-pending:start -->old<!-- release-pending:end -->\n\n"
        "| Bokmålsordboka | "
        "<!-- release-snapshot:start -->old<!-- release-snapshot:end --> |\n",
        encoding="utf-8",
    )
    return metadata, readme, source_pin, editorial_dir


def test_sync_readme_counts_detects_drift_and_writes_cleanly(tmp_path: Path) -> None:
    metadata, readme, source_pin, editorial_dir = _fixture(tmp_path)
    base_cmd = [
        sys.executable,
        str(K_SCRIPT),
        "--metadata",
        str(metadata),
        "--readme",
        str(readme),
        "--source-pin",
        str(source_pin),
        "--editorial-dir",
        str(editorial_dir),
    ]

    drift = subprocess.run([*base_cmd, "--check"], capture_output=True, text=True, check=False)
    assert drift.returncode == 1
    assert "out of sync" in drift.stderr

    write = subprocess.run([*base_cmd, "--write"], capture_output=True, text=True, check=False)
    assert write.returncode == 0, write.stderr
    rendered = readme.read_text(encoding="utf-8")
    assert "102 entries in `lexicon-2026.12.05.1`" in rendered
    assert "1 field across 1 article is pending translation." in rendered
    assert "100 Bokmålsordboka articles + 2 editorial words" in rendered

    (editorial_dir / "c.json").write_text("{}", encoding="utf-8")
    source_pin.write_text(json.dumps({"fetched": "2026-12-20"}), encoding="utf-8")
    ok = subprocess.run([*base_cmd, "--check"], capture_output=True, text=True, check=False)
    assert ok.returncode == 0, ok.stderr


def test_sync_readme_counts_from_manifest_updates_metadata(tmp_path: Path) -> None:
    metadata, readme, source_pin, editorial_dir = _fixture(tmp_path)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "tag": "lexicon-2026.12.10",
                "schema_version": 7,
                "coverage": {
                    "articles": {"total": 202, "pending": 3, "stale": 0},
                    "fields": {
                        "total": 1000,
                        "generated": 980,
                        "editorial": 16,
                        "pending": 4,
                        "stale": 0,
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    res = subprocess.run(
        [
            sys.executable,
            str(K_SCRIPT),
            "--metadata",
            str(metadata),
            "--readme",
            str(readme),
            "--source-pin",
            str(source_pin),
            "--editorial-dir",
            str(editorial_dir),
            "--from-manifest",
            str(manifest),
            "--write",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    updated_meta = json.loads(metadata.read_text(encoding="utf-8"))
    assert updated_meta["tag"] == "lexicon-2026.12.10"
    assert updated_meta["articles"]["ordbokene"] == 200
    assert "4 fields across 3 articles are pending translation." in readme.read_text(
        encoding="utf-8"
    )
