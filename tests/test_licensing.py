"""Shift-left checks for REUSE.toml SPDX coverage and licensing docs."""

from __future__ import annotations

import fnmatch
import subprocess
import tomllib

from norsk_lexicon.formats.paths import K_REPO_ROOT


def test_reuse_toml_covers_every_tracked_file_with_expected_spdx():
    reuse_path = K_REPO_ROOT / "REUSE.toml"
    data = tomllib.loads(reuse_path.read_text(encoding="utf-8"))
    assert data["version"] == 1
    annotations = data["annotations"]
    assert annotations

    tracked = subprocess.check_output(
        ["git", "ls-files"], cwd=K_REPO_ROOT, text=True, timeout=30
    ).splitlines()
    assert tracked
    uncovered = [path for path in tracked if _spdx_for_path(annotations, path) is None]
    assert uncovered == [], f"tracked files missing REUSE.toml coverage: {uncovered[:10]}"

    assert (
        _spdx_for_path(annotations, "src/norsk_lexicon/application/operations/release.py")
        == "Apache-2.0"
    )
    assert _spdx_for_path(annotations, "data/editorial/words/kina.json") == "CC-BY-4.0"
    assert _spdx_for_path(annotations, "data/english/00.jsonl") == "CC-BY-4.0"
    assert _spdx_for_path(annotations, "data/pronunciation/00.jsonl") == "CC0-1.0"
    assert _spdx_for_path(annotations, "data/frequency/ranks.csv") == "CC-BY-4.0"
    assert all("SA" not in entry["SPDX-License-Identifier"] for entry in annotations)
    assert (
        _spdx_for_path(
            annotations, "data/export/audio/manifest-google-nb-NO-Chirp3-HD-Aoede/header.json"
        )
        == "LicenseRef-Google-Cloud-Service-Terms"
    )


def test_licensing_and_data_governance_docs_are_present_and_accurate():
    data_sources = (K_REPO_ROOT / "docs/data-sources.md").read_text(encoding="utf-8")
    assert "https://cloud.google.com/text-to-speech/terms" not in data_sources
    assert "https://cloud.google.com/terms/service-terms" in data_sources
    assert "Chirp 3" in data_sources
    assert "NOT CC BY 4.0" in data_sources
    assert "Norsk ordbank" in data_sources
    assert "CC0 1.0 Universal" in data_sources
    assert "NB n-grams 2026" in data_sources

    governance = (K_REPO_ROOT / "docs/data-governance.md").read_text(encoding="utf-8")
    assert "zero learner PII" in governance
    assert "Google Cloud Text-to-Speech" in governance
    assert "https://cloud.google.com/terms/service-terms" in governance

    license_data = (K_REPO_ROOT / "LICENSE-DATA.md").read_text(encoding="utf-8")
    assert "Norsk ordbank" in license_data
    assert "NOT CC BY 4.0" in license_data
    assert "CC BY-SA" not in license_data

    notice = (K_REPO_ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "Norsk ordbank" in notice
    assert "nb-g2p" in notice
    assert "NOT licensed under CC BY 4.0" in notice


def _reuse_matches(pattern: str, rel_path: str) -> bool:
    if pattern.endswith("/**"):
        prefix = pattern[:-3]
        return rel_path == prefix or rel_path.startswith(prefix + "/")
    return fnmatch.fnmatchcase(rel_path, pattern)


def _spdx_for_path(annotations: list[dict], rel_path: str) -> str | None:
    matched: list[str] = []
    for entry in annotations:
        patterns = entry["path"] if isinstance(entry["path"], list) else [entry["path"]]
        if any(_reuse_matches(pattern, rel_path) for pattern in patterns):
            if entry.get("precedence") == "override":
                return entry["SPDX-License-Identifier"]
            matched.append(entry["SPDX-License-Identifier"])
    return matched[-1] if matched else None
