import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from norsk_lexicon.clients.ordbokene import pin as pin_module
from norsk_lexicon.clients.ordbokene.pin import (
    K_ARCHIVE_ASSET,
    K_ARCHIVE_COPY,
    K_LIST_ASSET,
    SourcePin,
    load_source_pin,
    source_urls,
    validate_articles_cache,
    write_source_pin,
)
from norsk_lexicon.clients.ordbokene.source import (
    K_ARTICLES_ARCHIVE_URL,
    K_PUBLISHED_LIST_URL,
    ensure_articles_dir,
)
from tests.clients.ordbokene.test_source_fetch import K_LIST, _archive, _response, _serve

K_BASE = "https://github.com/owner/repo/releases/download"


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def pin_for(archive: bytes, listing: bytes, tag=None) -> SourcePin:
    return SourcePin(sha(archive), len(archive), sha(listing), len(listing), tag, K_BASE)


def upstream(monkeypatch, archive: bytes, listing: bytes):
    return _serve(
        monkeypatch,
        {K_ARTICLES_ARCHIVE_URL: _response(archive), K_PUBLISHED_LIST_URL: _response(listing)},
    )


def test_pin_given_write_then_load_expect_same_pin(tmp_path):
    path = tmp_path / "source.json"
    pin = pin_for(b"a", b"b", "lexicon-2026.12.03")
    write_source_pin(path, pin)
    assert load_source_pin(path) == pin


def test_pin_given_missing_file_expect_none(tmp_path):
    assert load_source_pin(tmp_path / "source.json") is None


def test_pin_given_bad_checksum_expect_error(tmp_path):
    path = tmp_path / "source.json"
    write_source_pin(path, pin_for(b"a", b"b"))
    value = json.loads(path.read_text())
    value["archive"]["sha256"] = "xyz"
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="invalid source pin"):
        load_source_pin(path)


def test_source_urls_given_release_tag_expect_release_assets():
    pin = pin_for(b"a", b"b", "lexicon-2026.12.03")
    assert source_urls(pin) == (
        f"{K_BASE}/lexicon-2026.12.03/{K_ARCHIVE_ASSET}",
        f"{K_BASE}/lexicon-2026.12.03/{K_LIST_ASSET}",
    )
    assert source_urls(pin_for(b"a", b"b")) == (K_ARTICLES_ARCHIVE_URL, K_PUBLISHED_LIST_URL)
    assert source_urls(None) == (K_ARTICLES_ARCHIVE_URL, K_PUBLISHED_LIST_URL)


def test_fetch_given_matching_pin_expect_articles_marker_and_archive_copy(tmp_path, monkeypatch):
    archive, listing = _archive(), json.dumps(K_LIST).encode()
    upstream(monkeypatch, archive, listing)
    articles = tmp_path / "articles"
    ensure_articles_dir(articles, pin=pin_for(archive, listing))
    assert sorted(p.name for p in articles.glob("*.json")) == ["1.json", "2.json"]
    assert (articles / ".source-sha256").read_text().strip() == sha(archive)
    assert (articles / K_ARCHIVE_COPY).read_bytes() == archive


def test_fetch_given_archive_not_matching_pin_expect_error_and_cache_untouched(
    tmp_path, monkeypatch
):
    archive, listing = _archive(), json.dumps(K_LIST).encode()
    upstream(monkeypatch, archive, listing)
    articles = tmp_path / "articles"
    with pytest.raises(ValueError, match="archive checksum mismatch"):
        ensure_articles_dir(articles, pin=pin_for(b"other", listing))
    assert not articles.exists()


def test_fetch_given_list_not_matching_pin_expect_error(tmp_path, monkeypatch):
    archive, listing = _archive(), json.dumps(K_LIST).encode()
    upstream(monkeypatch, archive, listing)
    with pytest.raises(ValueError, match="published list checksum mismatch"):
        ensure_articles_dir(tmp_path / "articles", pin=pin_for(archive, b"[]"))


def test_fetch_given_release_tag_expect_anonymous_https_download(tmp_path, monkeypatch):
    archive, listing = _archive(), json.dumps(K_LIST).encode()
    pin = pin_for(archive, listing, "lexicon-2026.12.03")
    archive_url, list_url = source_urls(pin)
    _serve(monkeypatch, {archive_url: _response(archive), list_url: _response(listing)})
    monkeypatch.setattr(
        "norsk_lexicon.clients.ordbokene.source.subprocess.run",
        MagicMock(side_effect=AssertionError("public HTTPS fetch must not invoke gh")),
    )
    ensure_articles_dir(tmp_path / "articles", pin=pin)
    assert (tmp_path / "articles" / "1.json").exists()


def test_fetch_given_https_release_checksum_mismatch_fails_closed(tmp_path, monkeypatch):
    archive, listing = _archive(), json.dumps(K_LIST).encode()
    pin = pin_for(archive, listing, "lexicon-2026.12.03")
    archive_url, list_url = source_urls(pin)
    _serve(monkeypatch, {archive_url: _response(b"tampered"), list_url: _response(listing)})
    gh_mock = MagicMock(side_effect=AssertionError("checksum mismatch must not fall back to gh"))
    monkeypatch.setattr("norsk_lexicon.clients.ordbokene.source.subprocess.run", gh_mock)
    with pytest.raises(ValueError, match="archive checksum mismatch"):
        ensure_articles_dir(tmp_path / "articles", pin=pin)
    gh_mock.assert_not_called()


def test_validate_cache_given_no_pin_expect_none(tmp_path):
    assert validate_articles_cache(tmp_path, tmp_path / "source.json") is None


def test_validate_cache_given_marker_mismatch_expect_error_naming_checksum(tmp_path):
    path = tmp_path / "source.json"
    pin = pin_for(b"a", b"b")
    write_source_pin(path, pin)
    articles = tmp_path / "articles"
    articles.mkdir()
    with pytest.raises(ValueError, match=pin.archive_sha256):
        validate_articles_cache(articles, path)
    (articles / ".source-sha256").write_text(sha(b"other") + "\n")
    with pytest.raises(ValueError, match="lexicon fetch --force"):
        validate_articles_cache(articles, path)
    (articles / ".source-sha256").write_text(pin.archive_sha256 + "\n")
    assert validate_articles_cache(articles, path) == pin


def test_update_pin_given_release_pin_expect_refresh_from_ordbokene_and_tag_cleared(
    tmp_path, monkeypatch
):
    import subprocess

    from norsk_lexicon.cli.arguments import build_parser

    archive, listing = _archive(), json.dumps(K_LIST).encode()
    upstream(monkeypatch, archive, listing)
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("update-pin must not use the release")
    )
    path = tmp_path / "source.json"
    old = SourcePin("0" * 64, 1, "1" * 64, 1, "lexicon-2026.12.03", fetched="2026-12-03")
    write_source_pin(path, old)
    articles = tmp_path / "articles"
    args = build_parser().parse_args(
        ["fetch", "--articles-dir", str(articles), "--source-pin", str(path), "--update-pin"]
    )
    args.func(args)
    pin = load_source_pin(path)
    assert (pin.archive_sha256, pin.release_tag, pin.release_download) == (
        sha(archive),
        None,
        old.release_download,
    )


def test_update_pin_given_no_pin_expect_pin_written_from_upstream(tmp_path, monkeypatch):
    from norsk_lexicon.cli.arguments import build_parser

    archive, listing = _archive(), json.dumps(K_LIST).encode()
    upstream(monkeypatch, archive, listing)
    path = tmp_path / "source.json"
    articles = tmp_path / "articles"
    args = build_parser().parse_args(
        ["fetch", "--articles-dir", str(articles), "--source-pin", str(path), "--update-pin"]
    )
    args.func(args)
    pin = load_source_pin(path)
    assert (pin.archive_sha256, pin.list_sha256, pin.release_tag) == (
        sha(archive),
        sha(listing),
        None,
    )
    assert pin.fetched == datetime.now(UTC).date().isoformat()
    assert validate_articles_cache(articles, path) == pin


def test_pin_given_bad_fetched_date_expect_error(tmp_path):
    path = tmp_path / "source.json"
    write_source_pin(path, pin_for(b"a", b"b"))
    value = json.loads(path.read_text())
    value["fetched"] = "yesterday"
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="invalid source pin"):
        load_source_pin(path)


def test_default_pin_path_is_redirected_in_tests():
    assert not pin_module.K_DEFAULT_SOURCE_PIN.exists()


def test_update_pin_given_list_changing_during_fetch_expect_error_and_no_pin(tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    from norsk_lexicon.cli.arguments import build_parser

    archive = _archive()
    lists = iter([json.dumps(K_LIST).encode(), json.dumps(K_LIST[:1]).encode()])

    def get(url, **_):
        return _response(archive if url == K_ARTICLES_ARCHIVE_URL else next(lists))

    monkeypatch.setattr(
        "norsk_lexicon.clients.ordbokene.source.requests.get", MagicMock(side_effect=get)
    )
    path = tmp_path / "source.json"
    args = build_parser().parse_args(
        ["fetch", "--articles-dir", str(tmp_path / "a"), "--source-pin", str(path), "--update-pin"]
    )
    with pytest.raises(ValueError, match="changed during"):
        args.func(args)
    assert not path.exists()


def test_fetch_given_cache_from_other_snapshot_expect_refetch_without_force(tmp_path, monkeypatch):
    archive, listing = _archive(), json.dumps(K_LIST).encode()
    upstream(monkeypatch, archive, listing)
    articles = tmp_path / "articles"
    articles.mkdir()
    (articles / "9.json").write_text("{}")
    (articles / ".published-list").write_text(json.dumps(K_LIST))
    (articles / ".source-sha256").write_text("0" * 64 + "\n")
    ensure_articles_dir(articles, pin=pin_for(archive, listing))
    assert (articles / ".source-sha256").read_text().strip() == sha(archive)
    assert not (articles / "9.json").exists()


def test_export_and_release_given_default_pin_path_expect_it_enforced(tmp_path, monkeypatch):
    articles = tmp_path / "articles"
    articles.mkdir()
    path = tmp_path / "source.json"
    write_source_pin(path, pin_for(b"a", b"b"))
    monkeypatch.setattr(pin_module, "K_DEFAULT_SOURCE_PIN", path)
    with pytest.raises(ValueError, match="not the pinned snapshot"):
        validate_articles_cache(articles)
    with pytest.raises(ValueError, match="not the pinned snapshot"):
        validate_articles_cache(articles, None)


def test_fetch_given_private_release_404_falls_back_to_authenticated_gh_download(
    tmp_path, monkeypatch
):
    import subprocess

    import requests

    archive, listing = _archive(), json.dumps(K_LIST).encode()
    pin = pin_for(archive, listing, "lexicon-2026.12.03")

    def gh_download(command, **kwargs):
        target = Path(command[command.index("--dir") + 1])
        asset = command[command.index("--pattern") + 1]
        target.joinpath(asset).write_bytes(archive if asset == K_ARCHIVE_ASSET else listing)
        return subprocess.CompletedProcess(command, 0)

    run = MagicMock(side_effect=gh_download)
    monkeypatch.setattr("norsk_lexicon.clients.ordbokene.source.subprocess.run", run)
    monkeypatch.setattr(
        "norsk_lexicon.clients.ordbokene.source.requests.get",
        MagicMock(side_effect=requests.HTTPError("404 private release")),
    )

    ensure_articles_dir(tmp_path / "articles", pin=pin)

    assert (tmp_path / "articles" / "1.json").exists()
    assert run.call_count == 2
    assert run.call_args_list[0].args[0][:5] == [
        "gh",
        "release",
        "download",
        pin.release_tag,
        "--repo",
    ]
    assert run.call_args_list[0].args[0][5] == "owner/repo"


def test_fetch_given_unreachable_pinned_release_fails_closed_without_upstream(
    tmp_path, monkeypatch
):
    import requests

    archive, listing = _archive(), json.dumps(K_LIST).encode()
    pin = pin_for(archive, listing, "lexicon-2026.12.03")
    requested_urls: list[str] = []

    def fail_https(url, **_):
        requested_urls.append(url)
        raise requests.HTTPError("404 Not Found")

    monkeypatch.setattr("norsk_lexicon.clients.ordbokene.source.requests.get", fail_https)
    monkeypatch.setattr(
        "norsk_lexicon.clients.ordbokene.source.subprocess.run",
        MagicMock(side_effect=FileNotFoundError("gh")),
    )

    with pytest.raises(RuntimeError, match="update-pin"):
        ensure_articles_dir(tmp_path / "articles", pin=pin)

    assert K_ARTICLES_ARCHIVE_URL not in requested_urls
    assert K_PUBLISHED_LIST_URL not in requested_urls


def test_fetch_given_release_asset_checksum_mismatch_raises(tmp_path, monkeypatch):
    import subprocess

    import requests

    archive, listing = _archive(), json.dumps(K_LIST).encode()
    pin = pin_for(archive, listing, "lexicon-2026.12.03")

    def gh_download(command, **kwargs):
        target = Path(command[command.index("--dir") + 1])
        asset = command[command.index("--pattern") + 1]
        target.joinpath(asset).write_bytes(b"wrong" if asset == K_ARCHIVE_ASSET else listing)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(
        "norsk_lexicon.clients.ordbokene.source.requests.get",
        MagicMock(side_effect=requests.HTTPError("404 private release")),
    )
    monkeypatch.setattr("norsk_lexicon.clients.ordbokene.source.subprocess.run", gh_download)
    with pytest.raises(ValueError, match="archive checksum mismatch"):
        ensure_articles_dir(tmp_path / "articles", pin=pin)
