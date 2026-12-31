import io
import json
import tarfile

from norsk_lexicon.application.operations.enrichment.audio import load_manifest
from norsk_lexicon.cli.arguments import build_parser


def test_import_cache_local_archive_is_idempotent(tmp_path, capsys):
    clip = {
        "type": "tts",
        "provider": "google",
        "voice": "nb-NO-Chirp3-HD-Aoede",
        "language_code": "nb-NO",
        "format": "mp3",
        "file": "old.mp3",
        "path": "audio/lemma/google/nb-NO-Chirp3-HD-Aoede/old.mp3",
        "url": "https://example.org/old.mp3",
        "text": "hus",
        "source": "generated",
        "content_sha256": "abc",
        "tone_status": "known",
        "tone": 1,
    }
    payload = {
        "id": {"source": "ordbokene", "value": 12},
        "lemmas": [{"source_lemma_id": 34, "audio": {"lemma": [clip]}}],
    }
    archive = tmp_path / "cache.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        data = json.dumps(payload).encode()
        info = tarfile.TarInfo("lemma/12.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    audio_dir = tmp_path / "audio"
    args = build_parser().parse_args(["import-cache", str(archive), "--audio-dir", str(audio_dir)])
    args.func(args)
    manifest = audio_dir / "manifest-google-nb-NO-Chirp3-HD-Aoede"
    before = {path.name: path.read_bytes() for path in manifest.iterdir()}
    item = load_manifest(manifest)["items"][0]
    assert item["file"] == "old.mp3"
    assert item["article_ids"] == [12]
    assert item["source_lemma_ids"] == [34]
    args.func(args)
    assert {path.name: path.read_bytes() for path in manifest.iterdir()} == before
    assert "conflict" in capsys.readouterr().out


def test_import_cache_conflict_keeps_metadata_and_unions_ids(tmp_path, capsys):
    archive = tmp_path / "cache.tar.gz"
    payload = {
        "id": {"source": "ordbokene", "value": 12},
        "lemmas": [
            {"source_lemma_id": 34, "audio": {"lemma": [{"file": "clip.mp3", "text": "new"}]}}
        ],
    }
    with tarfile.open(archive, "w:gz") as tar:
        data = json.dumps(payload).encode()
        info = tarfile.TarInfo("lemma/12.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    from norsk_lexicon.application.operations.enrichment.audio import save_manifest

    path = audio_dir / "manifest-google-nb-NO-Chirp3-HD-Aoede"
    save_manifest(
        path,
        {
            "items": [
                {
                    "file": "clip.mp3",
                    "text": "original",
                    "article_ids": [1],
                    "source_lemma_ids": [2],
                }
            ]
        },
    )
    args = build_parser().parse_args(["import-cache", str(archive), "--audio-dir", str(audio_dir)])
    args.func(args)
    item = load_manifest(path)["items"][0]
    assert item["text"] == "original"
    assert item["article_ids"] == [1, 12]
    assert item["source_lemma_ids"] == [2, 34]
    assert "conflicts: 1" in capsys.readouterr().out


def test_import_cache_latest_release_uses_authenticated_asset_api(tmp_path, monkeypatch):
    import subprocess

    import requests

    calls = []
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz"):
        pass

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "assets": [
                    {
                        "name": "lexicon-release.tar.gz",
                        "url": "https://api.github.com/asset/1",
                        "browser_download_url": "https://github.com/download",
                    }
                ]
            }

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, chunk_size):
            yield archive.getvalue()

    def get(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setattr(
        subprocess,
        "check_output",
        lambda *args, **kwargs: "git@github.com:Chalvin96/norsk-lexicon.git\n",
    )
    monkeypatch.setattr(requests, "get", get)
    args = build_parser().parse_args(["import-cache", "--audio-dir", str(tmp_path)])
    args.func(args)
    assert calls[0][0] == "https://api.github.com/repos/Chalvin96/norsk-lexicon/releases/latest"
    assert calls[0][1]["headers"]["Authorization"] == "Bearer secret"
    assert calls[1][0] == "https://api.github.com/asset/1"
    assert calls[1][1]["headers"] == {
        "Authorization": "Bearer secret",
        "Accept": "application/octet-stream",
    }


def test_import_cache_removes_temporary_download_on_failure(tmp_path, monkeypatch):
    import pytest
    import requests

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b"partial"
            raise requests.ConnectionError("interrupted")

    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: Response())
    args = build_parser().parse_args(
        ["import-cache", "https://example.org/cache.tar.gz", "--audio-dir", str(tmp_path)]
    )
    with pytest.raises(requests.ConnectionError):
        args.func(args)
    assert list(tmp_path.iterdir()) == []


def test_import_cache_url_dry_run_does_not_write_manifest(tmp_path, monkeypatch, capsys):
    import requests

    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz"):
        pass
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield archive.getvalue()

    def get(url, **kwargs):
        calls.append(url)
        return Response()

    monkeypatch.setattr(requests, "get", get)
    args = build_parser().parse_args(
        [
            "import-cache",
            "https://example.org/cache.tar.gz",
            "--audio-dir",
            str(tmp_path),
            "--dry-run",
        ]
    )
    args.func(args)
    assert calls == ["https://example.org/cache.tar.gz"]
    assert list(tmp_path.iterdir()) == []
    assert "added 0 file(s)" in capsys.readouterr().out
