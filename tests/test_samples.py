"""The tracked sample entries must stay valid against the export schema."""

import json

import pytest

from norsk_lexicon.application.operations.export.schema7_verification import (
    load_verification_inputs,
)
from norsk_lexicon.domain.source.audio import K_AUDIO_BASE_URL
from norsk_lexicon.formats.paths import K_REPO_ROOT

K_SAMPLES = sorted((K_REPO_ROOT / "data" / "samples").glob("*.json"))


def test_samples_exist():
    assert K_SAMPLES


@pytest.mark.parametrize("path", K_SAMPLES, ids=lambda path: path.stem)
def test_sample_matches_export_schema_and_current_audio_host(path):
    payload = json.loads(path.read_text(encoding="utf-8"))
    validator, _ = load_verification_inputs()
    validator.validate(payload)
    for lemma in payload["lemmas"]:
        for audio in (lemma.get("audio") or {}).get("lemma", []):
            assert audio["url"] == f"{K_AUDIO_BASE_URL}/{audio['path']}"
