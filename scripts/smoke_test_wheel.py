#!/usr/bin/env python3
"""Build a wheel and smoke-test installing and running it outside the repo checkout."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

K_REPO_ROOT = Path(__file__).resolve().parent.parent

K_SMOKE_SCRIPT = """
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from norsk_lexicon.application.operations.export.build import build_lemma
from norsk_lexicon.application.operations.export.editorial import load_editorial_words
from norsk_lexicon.application.operations.export.faithful import verify_norwegian
from norsk_lexicon.application.operations.export.schema7_policy import load_policy
from norsk_lexicon.application.operations.export.schema7_verification import (
    load_verification_inputs,
    write_release_evidence,
)
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.domain.panel.packets import K_DEFAULT_DEFINITION_ORDER_PATH, build_packet
from norsk_lexicon.domain.panel.reference_overrides import load_reference_overrides
from norsk_lexicon.domain.panel.roles import load_roles
from norsk_lexicon.domain.source.concepts import load_concept_catalog
from norsk_lexicon.domain.source.definition_order import load_definition_order
from norsk_lexicon.domain.source.reference_anchors import load_reference_frames
from norsk_lexicon.domain.source.source import build_source_lookup

# Verify we are running outside any repository checkout.
assert not Path("pyproject.toml").exists(), "smoke test must run outside checkout"
assert not Path("data/policy").exists(), "smoke test must not see repo data/policy"

panel = load_roles()
assert panel.translator_a.model and panel.translator_b.model and panel.judge.model
assert len(load_concept_catalog()) > 100
assert load_policy()["pointer_frames"]
assert load_reference_frames()["frames"]
assert isinstance(load_definition_order(K_DEFAULT_DEFINITION_ORDER_PATH), dict)
assert isinstance(load_reference_overrides(), list)
validator, concepts = load_verification_inputs()
assert concepts

raw = {
    "article_id": 42,
    "lemmas": [{"lemma": "hus", "id": 1, "paradigm_info": [{"tags": ["NOUN"]}]}],
    "body": {
        "definitions": [
            {
                "type_": "definition",
                "id": 1,
                "elements": [{"type_": "explanation", "content": "bygning"}],
            }
        ]
    },
}
packet = build_packet(raw, lambda _: None)
assert packet.slots and packet.headwords

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    articles = root / "articles"
    articles.mkdir()
    (articles / "42.json").write_text(json.dumps(raw), encoding="utf-8")
    (articles / ".published-list").write_text(json.dumps([[42, "hus", 1, "t"]]), encoding="utf-8")
    lookup = build_source_lookup(articles)
    payload = build_lemma(raw, EnglishStore({}), 42, lookup=lookup)
    validator.validate(payload)
    verify_norwegian(raw, payload)

    words = root / "words"
    words.mkdir()
    (words / "test.json").write_text(
        json.dumps(
            {
                "editorial_id": 1,
                "lemma": "test",
                "pos": "NOUN",
                "primary_translation": "test",
                "word_forms": [{"word_form": "test", "tags_json": ["Sing"]}],
                "definitions": [{"text": "prøve", "translation": "trial"}],
            }
        ),
        encoding="utf-8",
    )
    editorial = load_editorial_words(words, store=EnglishStore({}))
    assert len(editorial) == 1
    validator.validate(editorial[0])

    exported = root / "42.json"
    exported.write_text(json.dumps(payload), encoding="utf-8")
    out_dir = root / "out"
    out_dir.mkdir()
    evidence = write_release_evidence(out_dir, {"lemma/42.json": exported}, articles)
    assert "schema7.schema.json" in evidence
    assert evidence["schema7.schema.json"].is_file()

print("wheel smoke test passed")
""".strip()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="norsk-lexicon-wheel-smoke-") as tmp:
        root = Path(tmp)
        dist_dir = root / "dist"
        venv_dir = root / "venv"
        run_dir = root / "outside"
        run_dir.mkdir()

        subprocess.run(
            ["uv", "build", "--wheel", "--out-dir", str(dist_dir)],
            cwd=K_REPO_ROOT,
            check=True,
        )
        wheels = sorted(dist_dir.glob("norsk_lexicon-*.whl"))
        if len(wheels) != 1:
            raise RuntimeError(f"Expected 1 built wheel, found {wheels}")

        subprocess.run(
            ["uv", "venv", "--python", sys.executable, str(venv_dir)],
            cwd=run_dir,
            check=True,
        )
        python = venv_dir / "bin" / "python"
        lexicon_bin = venv_dir / "bin" / "lexicon"

        subprocess.run(
            ["uv", "pip", "install", "--python", str(python), str(wheels[0])],
            cwd=run_dir,
            check=True,
        )

        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        subprocess.run([str(lexicon_bin), "--help"], cwd=run_dir, env=env, check=True)
        subprocess.run([str(python), "-c", K_SMOKE_SCRIPT], cwd=run_dir, env=env, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
