from pathlib import Path

import pytest

from norsk_lexicon.application.operations.enrichment.pronunciation import resolve_pronunciation_path


def test_resolve_pronunciation_path_accepts_flat_layout(tmp_path: Path) -> None:
    path = tmp_path / "nb_uttale_leksika" / "e_written_pronunciation_lexicon.csv"
    path.parent.mkdir()
    path.touch()

    assert resolve_pronunciation_path(path, kind="leksika") == path


def test_resolve_pronunciation_path_explains_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "nb_uttale_leksika" / "e_written_pronunciation_lexicon.csv"

    with pytest.raises(FileNotFoundError, match="leksika not found"):
        resolve_pronunciation_path(path, kind="leksika")
