"""Extract and execute the README.md Python quickstart against a built release archive."""

from __future__ import annotations

import contextlib
import io
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from norsk_lexicon.formats.paths import K_REPO_ROOT

K_DEFAULT_README = K_REPO_ROOT / "README.md"
K_PYTHON_BLOCK = re.compile(r"```python\n(.*?)\n```", re.DOTALL)


def extract_readme_quickstart(readme_path: Path = K_DEFAULT_README) -> str:
    """Return the Python quickstart snippet from README.md."""
    text = readme_path.read_text(encoding="utf-8")
    matches = [
        block
        for block in K_PYTHON_BLOCK.findall(text)
        if "def show_article(" in block and "show_article(" in block
    ]
    if len(matches) != 1:
        raise ValueError(
            f"expected exactly 1 quickstart python block in {readme_path}, found {len(matches)}"
        )
    return matches[0]


def run_quickstart_on_archive(
    tarball: Path,
    readme_path: Path = K_DEFAULT_README,
    *,
    sample_member: str | None = None,
    use_subprocess: bool = True,
) -> str:
    """Execute the README Python quickstart against an article inside a release tarball."""
    script = extract_readme_quickstart(readme_path)
    with tarfile.open(tarball, "r:gz") as archive:
        if sample_member is not None:
            member = archive.getmember(sample_member)
        else:
            lemma_members = sorted(
                (
                    info
                    for info in archive.getmembers()
                    if info.isfile()
                    and info.name.startswith("lemma/")
                    and info.name.endswith(".json")
                ),
                key=lambda info: info.name,
            )
            if not lemma_members:
                raise ValueError(f"release archive {tarball} contains no lemma/*.json entries")
            member = lemma_members[0]
        extracted = archive.extractfile(member)
        if extracted is None:
            raise ValueError(f"could not read {member.name} from {tarball}")
        payload = extracted.read()

    with tempfile.TemporaryDirectory(prefix="norsk-lexicon-quickstart-") as directory:
        sample_path = Path(directory) / Path(member.name).name
        sample_path.write_bytes(payload)
        if use_subprocess:
            output = _run_in_subprocess(script, sample_path, member.name)
        else:
            output = _run_in_process(script, sample_path, readme_path, member.name)
        if not output.strip():
            raise RuntimeError(f"README quickstart produced empty output on {member.name}")
        return output


def _run_in_subprocess(script: str, sample_path: Path, member_name: str) -> str:
    result = subprocess.run(
        [sys.executable, "-c", script, str(sample_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"README quickstart failed on {member_name} (exit {result.returncode}): "
            f"{result.stderr.strip()}"
        )
    return result.stdout


def _run_in_process(script: str, sample_path: Path, readme_path: Path, member_name: str) -> str:
    buffer = io.StringIO()
    old_argv = sys.argv
    try:
        sys.argv = ["readme_quickstart.py", str(sample_path)]
        with contextlib.redirect_stdout(buffer):
            exec(compile(script, str(readme_path), "exec"), {"__name__": "__main__"})
    except Exception as exc:
        raise RuntimeError(f"README quickstart failed on {member_name}: {exc}") from exc
    finally:
        sys.argv = old_argv
    return buffer.getvalue()
