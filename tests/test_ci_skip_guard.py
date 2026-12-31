"""CI must fail on skipped tests, including modules skipped during collection."""

import os
import subprocess
import sys

import pytest

from norsk_lexicon.formats.paths import K_REPO_ROOT


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        (
            "import pytest\npytest.importorskip('no_such_module')\ndef test_a(): pass\n",
            "no_such_module",
        ),
        ("import pytest\ndef test_a(): pytest.skip('boom')\n", "boom"),
    ],
    ids=["module", "function"],
)
def test_skip_fails_only_in_ci(tmp_path, source, reason):
    (tmp_path / "test_probe.py").write_text(source)
    command = [sys.executable, "-m", "pytest", "-q", "-p", "tests.conftest"]
    command += ["--rootdir", str(tmp_path), str(tmp_path / "test_probe.py")]
    local = {name: value for name, value in os.environ.items() if name != "CI"}
    local["PYTHONPATH"] = f"{K_REPO_ROOT / 'src'}{os.pathsep}{K_REPO_ROOT}"

    skipped = subprocess.run(command, cwd=tmp_path, env=local, capture_output=True, text=True)
    assert "1 skipped" in skipped.stdout, skipped.stdout + skipped.stderr

    failed = subprocess.run(
        command, cwd=tmp_path, env={**local, "CI": "1"}, capture_output=True, text=True
    )
    assert failed.returncode != 0
    assert "Unexpected pytest.skip in CI" in failed.stdout
    assert reason in failed.stdout
