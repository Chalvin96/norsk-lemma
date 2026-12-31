import io
import json
import tarfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from norsk_lexicon.clients.ordbokene.source import (
    K_ARTICLES_ARCHIVE_URL,
    K_PUBLISHED_LIST_URL,
    ensure_articles_dir,
)

K_LIST = [[1, "a", 1, "t"], [2, "b", 1, "t"]]


def test_ensure_articles_dir_skips_download_when_articles_and_list_exist(tmp_path, monkeypatch):
    articles_dir = tmp_path / "articles"
    articles_dir.mkdir()
    (articles_dir / "1.json").write_text("{}", encoding="utf-8")
    (articles_dir / ".published-list").write_text(json.dumps(K_LIST))
    get = MagicMock(side_effect=AssertionError("unexpected network request"))
    monkeypatch.setattr("norsk_lexicon.clients.ordbokene.source.requests.get", get)

    ensure_articles_dir(articles_dir)

    get.assert_not_called()


def test_ensure_articles_dir_fails_when_articles_exist_without_list(tmp_path, monkeypatch):
    articles_dir = tmp_path / "articles"
    articles_dir.mkdir()
    (articles_dir / "1.json").write_text("{}", encoding="utf-8")
    _serve(monkeypatch, {})

    with pytest.raises(ValueError, match="published-list"):
        ensure_articles_dir(articles_dir)


def test_ensure_articles_dir_downloads_archive_and_list_together(tmp_path: Path, monkeypatch):
    _serve(
        monkeypatch,
        {
            K_ARTICLES_ARCHIVE_URL: _response(_archive()),
            K_PUBLISHED_LIST_URL: _response(json.dumps(K_LIST).encode()),
        },
    )
    articles_dir = tmp_path / "articles"

    ensure_articles_dir(articles_dir)

    assert sorted(p.name for p in articles_dir.glob("*.json")) == ["1.json", "2.json"]
    assert (articles_dir / "1.json").read_text() == '{"article_id": 1}'
    assert json.loads((articles_dir / ".published-list").read_text()) == K_LIST


def test_ensure_articles_dir_fails_fast_and_downloads_no_archive_when_list_fails(
    tmp_path, monkeypatch
):
    mock = _serve(
        monkeypatch,
        {K_PUBLISHED_LIST_URL: _response(b"", RuntimeError("404 article.json"))},
    )

    with pytest.raises(RuntimeError, match="article.json"):
        ensure_articles_dir(tmp_path / "articles")

    assert [c.args[0] for c in mock.call_args_list] == [K_PUBLISHED_LIST_URL]
    assert not (tmp_path / "articles" / ".published-list").exists()


def test_ensure_articles_dir_rejects_malformed_list(tmp_path, monkeypatch):
    _serve(monkeypatch, {K_PUBLISHED_LIST_URL: _response(b'{"not": "a list"}')})

    with pytest.raises(ValueError, match="published article list"):
        ensure_articles_dir(tmp_path / "articles")


def test_existing_cache_rejects_malformed_list_without_network(tmp_path, monkeypatch):
    root = tmp_path / "articles"
    root.mkdir()
    (root / "1.json").write_text("{}")
    (root / ".published-list").write_text("[[1]]")
    _serve(monkeypatch, {})
    with pytest.raises(ValueError, match="published article list"):
        ensure_articles_dir(root)


def test_published_list_write_failure_preserves_original(tmp_path, monkeypatch):
    from norsk_lexicon.clients.ordbokene.source import _download_published_list
    from tests.atomic_failure import fail_write_midway

    path = tmp_path / "published.json"
    path.write_bytes(b"original")
    _serve(monkeypatch, {K_PUBLISHED_LIST_URL: _response(json.dumps(K_LIST).encode())})
    fail_write_midway(monkeypatch, path)
    with pytest.raises(OSError, match="interrupted write"):
        _download_published_list(path)
    assert path.read_bytes() == b"original"


def test_interrupted_fetch_keeps_cache_and_force_keeps_old_articles(tmp_path, monkeypatch):
    import argparse
    from unittest.mock import patch

    from norsk_lexicon.cli.commands.fetch import cmd_fetch
    from norsk_lexicon.clients.ordbokene import source

    articles = tmp_path / "articles"
    articles.mkdir()
    (articles / ".gitkeep").write_bytes(b"keep")
    _serve(
        monkeypatch,
        {
            K_PUBLISHED_LIST_URL: _response(json.dumps(K_LIST).encode()),
            K_ARTICLES_ARCHIVE_URL: _response(_archive()),
        },
    )
    for old in (False, True):
        if old:
            (articles / "old.json").write_bytes(b"old")
        before = {p.name: p.read_bytes() for p in articles.iterdir()}
        original = source.shutil.move

        def interrupt(src, dst, move=original):
            move(src, dst)
            raise OSError("interrupted extraction")

        with patch.object(source.shutil, "move", side_effect=interrupt):
            with pytest.raises(OSError, match="interrupted extraction"):
                cmd_fetch(argparse.Namespace(articles_dir=articles, force=old, dry_run=False))
        assert {p.name: p.read_bytes() for p in articles.iterdir()} == before


def test_fetch_preserves_gitkeep(tmp_path, monkeypatch):
    articles = tmp_path / "articles"
    articles.mkdir()
    (articles / ".gitkeep").write_bytes(b"keep")
    _serve(
        monkeypatch,
        {
            K_PUBLISHED_LIST_URL: _response(json.dumps(K_LIST).encode()),
            K_ARTICLES_ARCHIVE_URL: _response(_archive()),
        },
    )
    ensure_articles_dir(articles)
    assert (articles / ".gitkeep").read_bytes() == b"keep"
    assert (articles / "1.json").is_file()


def test_failed_archive_download_removes_temp_file(tmp_path, monkeypatch):
    response = _response(b"")

    def chunks(**_):
        yield b"partial"
        raise OSError("download interrupted")

    response.iter_content.side_effect = chunks
    _serve(
        monkeypatch,
        {
            K_PUBLISHED_LIST_URL: _response(json.dumps(K_LIST).encode()),
            K_ARTICLES_ARCHIVE_URL: response,
        },
    )
    with pytest.raises(OSError, match="download interrupted"):
        ensure_articles_dir(tmp_path / "articles")
    assert not list(tmp_path.glob("*.tar.gz"))


def test_fetch_default_layout_and_node_modules_leave_git_clean(tmp_path, monkeypatch):
    import argparse
    import subprocess

    from norsk_lexicon.cli.commands.fetch import cmd_fetch

    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, capture_output=True, text=True
        )

    git("init", "-q")
    (tmp_path / ".gitignore").write_bytes(
        (Path(__file__).resolve().parents[3] / ".gitignore").read_bytes()
    )
    articles = tmp_path / "data" / "articles"
    articles.mkdir(parents=True)
    (articles / ".gitkeep").touch()
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "initial")
    _serve(
        monkeypatch,
        {
            K_PUBLISHED_LIST_URL: _response(json.dumps(K_LIST).encode()),
            K_ARTICLES_ARCHIVE_URL: _response(_archive()),
        },
    )
    cmd_fetch(argparse.Namespace(articles_dir=articles, force=False, dry_run=False))
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x").touch()
    assert git("status", "--porcelain").stdout == ""


def test_english_store_lock_is_gitignored():
    import subprocess

    from norsk_lexicon.formats.paths import K_REPO_ROOT

    for ignored_path in (
        "data/english/.store.lock",
        "data/english/.7f.jsonl.abc123.tmp",
        "data/english/.7f.json.gz.r4elfwcf",
    ):
        result = subprocess.run(
            ["git", "check-ignore", "-q", ignored_path], cwd=K_REPO_ROOT, check=False
        )
        assert result.returncode == 0, f"expected {ignored_path} to be gitignored"


def test_fetch_restores_interrupted_cache_before_download(tmp_path, monkeypatch):
    old = tmp_path / ".fetch-articles-old"
    old.mkdir()
    (old / "1.json").write_text('{"article_id": 1}')
    (old / ".published-list").write_text(json.dumps(K_LIST))
    get = _serve(monkeypatch, {})

    ensure_articles_dir(tmp_path / "articles")

    assert (tmp_path / "articles" / "1.json").read_text() == '{"article_id": 1}'
    assert not old.exists()
    get.assert_not_called()


@pytest.mark.parametrize("kill_after", [0, 1, 2])
def test_fetch_recovers_matching_list_and_articles_after_swap_kill(
    tmp_path, monkeypatch, kill_after
):
    import os
    import signal
    import sys

    articles = tmp_path / "articles"
    articles.mkdir()
    (articles / "9.json").write_text('{"article_id": 9}')
    (articles / ".published-list").write_text(json.dumps([[9, "old", 1, "t"]]))
    _serve(
        monkeypatch,
        {
            K_PUBLISHED_LIST_URL: _response(json.dumps(K_LIST).encode()),
            K_ARTICLES_ARCHIVE_URL: _response(_archive()),
        },
    )
    pid = os.fork()
    if pid == 0:
        original = Path.rename
        count = 0

        def rename(path, target):
            nonlocal count
            if path == articles or path == tmp_path / ".fetch-articles":
                if count == kill_after:
                    os.kill(os.getpid(), signal.SIGKILL)
                count += 1
            result = original(path, target)
            if count == kill_after and path == tmp_path / ".fetch-articles":
                os.kill(os.getpid(), signal.SIGKILL)
            return result

        Path.rename = rename
        ensure_articles_dir(articles, force=True)
        sys.exit(0)
    _, status = os.waitpid(pid, 0)
    assert os.WIFSIGNALED(status)
    get = _serve(monkeypatch, {})
    ensure_articles_dir(articles)
    ids = {int(path.stem) for path in articles.glob("[0-9]*.json")}
    listed = {row[0] for row in json.loads((articles / ".published-list").read_text())}
    assert ids == listed
    get.assert_not_called()


def test_fetch_caches_keep_independent_lists_and_iterator_skips_list(tmp_path, monkeypatch):
    from norsk_lexicon.clients.ordbokene.source import published_list_path
    from norsk_lexicon.domain.source.io import iter_exploded
    from tests.source_fixtures import PRODUCTIVE_BODY

    first, second = tmp_path / "first", tmp_path / "second"
    _serve(
        monkeypatch,
        {
            K_PUBLISHED_LIST_URL: _response(json.dumps(K_LIST).encode()),
            K_ARTICLES_ARCHIVE_URL: _response(_archive()),
        },
    )
    ensure_articles_dir(first)
    (first / "1.json").write_text(
        json.dumps({"article_id": 1, "lemmas": [{"lemma": "a"}], "body": PRODUCTIVE_BODY})
    )
    _serve(
        monkeypatch,
        {
            K_PUBLISHED_LIST_URL: _response(json.dumps([[9, "old", 1, "t"]]).encode()),
            K_ARTICLES_ARCHIVE_URL: _response(_archive()),
        },
    )
    ensure_articles_dir(second)
    assert published_list_path(first) == first / ".published-list"
    assert published_list_path(second) == second / ".published-list"
    assert json.loads((first / ".published-list").read_text()) == K_LIST
    assert json.loads((second / ".published-list").read_text()) == [[9, "old", 1, "t"]]
    assert [aid for aid, _ in iter_exploded(first, strict=True)] == [1]
    (second / "1.json").write_text((first / "1.json").read_text())
    assert list(iter_exploded(second, strict=True)) == []


@pytest.mark.parametrize("cached", [False, True])
def test_fetch_cleans_own_orphans_without_touching_other_cache(tmp_path, monkeypatch, cached):
    if cached:
        articles = tmp_path / "articles"
        articles.mkdir()
        (articles / "1.json").write_text("{}")
        (articles / ".published-list").write_text(json.dumps(K_LIST))
    archive = tmp_path / ".fetch-articles.tar.gz"
    archive.write_bytes(b"partial")
    extraction = tmp_path / ".fetch-articles-extract"
    extraction.mkdir()
    (extraction / "partial").write_text("partial")
    other = tmp_path / ".fetch-other"
    other.mkdir()
    (other / "keep").write_text("keep")
    _serve(
        monkeypatch,
        {
            K_PUBLISHED_LIST_URL: _response(json.dumps(K_LIST).encode()),
            K_ARTICLES_ARCHIVE_URL: _response(_archive()),
        },
    )

    ensure_articles_dir(tmp_path / "articles")

    assert not archive.exists()
    assert not extraction.exists()
    assert (other / "keep").read_text() == "keep"
    assert (tmp_path / "articles" / "1.json").is_file()


def _response(content: bytes, status_error: Exception | None = None):
    response = MagicMock()
    response.__enter__.return_value = response
    response.iter_content.return_value = [content]
    response.content = content
    if status_error:
        response.raise_for_status.side_effect = status_error
    return response


def _archive() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for article_id in (1, 2):
            payload = json.dumps({"article_id": article_id}).encode()
            info = tarfile.TarInfo(f"article/{article_id}.json")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


def _serve(monkeypatch, responses: dict):
    def get(url, **_):
        return responses[url]

    mock = MagicMock(side_effect=get)
    monkeypatch.setattr("norsk_lexicon.clients.ordbokene.source.requests.get", mock)
    return mock
