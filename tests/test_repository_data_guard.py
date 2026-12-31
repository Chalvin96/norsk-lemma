"""Tests must build their own English data; any read of repository data/english fails."""

from pathlib import Path

import pytest

from norsk_lexicon.formats.paths import K_REPO_ROOT
from norsk_lexicon.workspace.english_store import K_DEFAULT_STORE, load_whole_store

REPOSITORY_ENGLISH = K_REPO_ROOT / "data/english"


@pytest.mark.parametrize(
    "read",
    [
        lambda: load_whole_store(K_DEFAULT_STORE),
        lambda: open(REPOSITORY_ENGLISH / "00.jsonl").close(),
        lambda: open(REPOSITORY_ENGLISH / "00.jsonl", "rb").close(),
        lambda: Path(REPOSITORY_ENGLISH / "00.jsonl").read_bytes(),
        lambda: Path(REPOSITORY_ENGLISH / "generated/results/any.json").read_text(),
        lambda: list(REPOSITORY_ENGLISH.glob("*.jsonl")),
        lambda: list((REPOSITORY_ENGLISH / "generated/calls").iterdir()),
    ],
    ids=["load-store", "open-jsonl", "open", "read-bytes", "read-text", "glob", "iterdir"],
)
def test_repository_english_data_given_any_read_expect_guard_failure(read):
    with pytest.raises(AssertionError, match="repository data/english"):
        read()


def test_tmp_store_given_read_expect_allowed(english_store):
    assert load_whole_store(english_store).cells == {}
