import hashlib
import json
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.export.completeness import validate_completeness
from norsk_lexicon.application.operations.release import (
    K_LICENSE_FILES,
    _write_archive,
    allocate_release_tag,
)
from norsk_lexicon.application.operations.release import (
    _existing_release_tags as read_existing_release_tags,
)
from norsk_lexicon.cli.arguments import build_parser
from norsk_lexicon.domain.english.occurrences import collect_article_occurrences
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.formats.paths import K_REPO_ROOT
from norsk_lexicon.workspace.english_store import write_store
from tests.source_fixtures import PRODUCTIVE_BODY, admit_all


@pytest.fixture(autouse=True)
def fake_git_metadata(monkeypatch):
    monkeypatch.setattr(
        "subprocess.check_output", lambda command, **kw: "" if "status" in command else "a" * 40
    )


@pytest.fixture(autouse=True)
def no_published_tags(monkeypatch):
    """Release tests never query the real remote; individual tests override this."""
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.release._existing_release_tags", lambda: set()
    )


@pytest.fixture(autouse=True)
def skip_completeness_gate(monkeypatch):
    """Most fixtures are minimal articles; the completeness gate has its own tests."""
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.release.validate_completeness", lambda files: {}
    )


def clear_ranks(args):
    """For fixtures whose export no longer holds the ranked word."""
    args.ranks_csv.write_text("rank,entry_id,lemma,pos\n")


def write_published_list(root, listed=range(1, 1000)):
    (root / "articles" / ".published-list").write_text(
        json.dumps([[i, "x", 1, "t"] for i in listed])
    )


def build_release_args(tmp_path):
    articles = tmp_path / "articles"
    articles.mkdir()
    raw = {
        "article_id": 42,
        "lemmas": [{"id": 1, "lemma": "ord", "paradigm_info": [{"tags": ["NOUN"]}]}],
        "body": PRODUCTIVE_BODY,
    }
    (articles / "42.json").write_text(json.dumps(raw))
    words = tmp_path / "words"
    words.mkdir()
    store = tmp_path / "english"
    key = collect_article_occurrences(raw).items[0].key
    write_store(store, {key: English("word", "editorial")})
    (tmp_path / "aliases.csv").write_text("alias,target,note\n")
    (tmp_path / "order.csv").write_text("article_id,source_ids\n")
    ranks = tmp_path / "ranks.csv"
    ranks.write_text("rank,entry_id,lemma,pos\n1,42:1,ord,NOUN\n")
    write_published_list(tmp_path)
    audio = tmp_path / "audio"
    audio.mkdir()
    from norsk_lexicon.application.operations.enrichment.audio import save_manifest

    save_manifest(audio / "manifest-google-nb-NO-Chirp3-HD-Aoede", {"items": []})
    options = {
        "audio-dir": audio,
        "articles-dir": articles,
        "store": store,
        "lemma-dir": tmp_path / "export/lemma",
        "editorial-words-dir": words,
        "aliases-path": tmp_path / "aliases.csv",
        "definition-order-csv": tmp_path / "order.csv",
        "ranks-csv": ranks,
        "output-dir": tmp_path / "release",
        "workers": 1,
    }
    args = build_parser().parse_args(
        [
            "release",
            "--dry-run",
            *[argument for key, value in options.items() for argument in (f"--{key}", str(value))],
        ]
    )
    return args


def test_allocate_release_tag_uses_first_free_counter():
    assert allocate_release_tag("lexicon-2026.12.02", set()) == "lexicon-2026.12.02"
    assert (
        allocate_release_tag("lexicon-2026.12.02", {"lexicon-2026.12.02"}) == "lexicon-2026.12.02.1"
    )
    assert (
        allocate_release_tag(
            "lexicon-2026.12.02",
            {"lexicon-2026.12.02", "lexicon-2026.12.02.1"},
        )
        == "lexicon-2026.12.02.2"
    )


def test_existing_release_tags_reads_git_tags_and_draft_releases(monkeypatch):
    replies = {
        "git": "a" * 40
        + "\trefs/tags/lexicon-2026.12.02\n"
        + "b" * 40
        + "\trefs/tags/lexicon-2026.12.02^{}\n",
        "gh": json.dumps([{"tagName": "lexicon-2026.12.02"}, {"tagName": "lexicon-2026.12.02.1"}]),
    }
    monkeypatch.setattr("subprocess.check_output", lambda command, **kw: replies[command[0]])
    assert read_existing_release_tags() == {"lexicon-2026.12.02", "lexicon-2026.12.02.1"}


def test_existing_release_tags_given_unreadable_release_list_expect_error(monkeypatch):
    monkeypatch.setattr(
        "subprocess.check_output", lambda command, **kw: "" if command[0] == "git" else "oops"
    )
    with pytest.raises(json.JSONDecodeError):
        read_existing_release_tags()


def test_publish_rejects_tag_that_appears_after_allocation(tmp_path, monkeypatch):
    args = build_release_args(tmp_path)
    args.dry_run = False
    args.release_date = "2026-12-02"
    seen = iter([set(), {"lexicon-2026.12.02"}])
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.release._existing_release_tags",
        lambda: next(seen),
    )
    with pytest.raises(ValueError, match="appeared before publication"):
        args.func(args)


@pytest.mark.parametrize("workers", [1, 2])
def test_release_given_dry_run_expect_full_snapshot_checksums_frequency_and_no_publish(
    tmp_path, monkeypatch, workers
):
    args = build_release_args(tmp_path)
    args.workers = workers
    calls = []
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: calls.append(a))
    result = args.func(args)
    assert calls == []
    manifest = json.loads(Path(result["manifest"]).read_text())
    assert manifest["coverage"]["articles"]["total"] == 1
    assert manifest["coverage"]["fields"]["editorial"] == 1
    assert manifest["frequency"]["lemmas_ranked"] == 1
    assert manifest["license"] == "CC-BY-4.0"
    with tarfile.open(result["tarball"]) as archive:
        data = archive.extractfile("lemma/42.json").read()
        assert json.loads(data)["lemmas"][0]["frequency_rank"] == 1
        assert hashlib.sha256(data).hexdigest() == manifest["articles"]["lemma/42.json"]
        assert not any("audit" in name or "calls/" in name for name in archive.getnames())
    first_bytes = Path(result["tarball"]).read_bytes()
    again = args.func(args)
    assert Path(again["tarball"]).read_bytes() == first_bytes


def test_release_loads_english_store_once(tmp_path, monkeypatch):
    from norsk_lexicon.application.operations import release
    from norsk_lexicon.workspace import english_store

    args = build_release_args(tmp_path)
    original = english_store.load_whole_store
    calls = []

    def load_once(path):
        calls.append(path)
        return original(path)

    monkeypatch.setattr(release, "load_whole_store", load_once, raising=False)
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.export.run.load_whole_store",
        lambda path: (_ for _ in ()).throw(AssertionError("export reloaded the store")),
    )
    args.func(args)
    assert calls == [args.store]


@pytest.mark.parametrize(("status", "suffix"), [(" M source.py\n", "-dirty"), ("", "")])
def test_dry_run_records_worktree_revision(tmp_path, monkeypatch, status, suffix):
    args = build_release_args(tmp_path)
    monkeypatch.setattr(
        "subprocess.check_output", lambda command, **kw: status if "status" in command else "a" * 40
    )
    result = args.func(args)
    manifest = json.loads(Path(result["manifest"]).read_text())
    assert manifest["revision"] == "a" * 40 + suffix
    assert result["revision"] == manifest["revision"]


def test_release_given_publish_expect_explicit_gh_release_with_assets_and_coverage(
    tmp_path, monkeypatch
):
    from norsk_lexicon.clients.ordbokene.pin import K_PUBLIC_REPO

    args = build_release_args(tmp_path)
    args.dry_run = False
    calls = []
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: calls.append((a, kw)))
    result = args.func(args)
    assert len(calls) == 4
    check_cmd, private_cmd, mirror_cmd, public_cmd = (call[0][0] for call in calls)

    assert check_cmd[0].endswith("scripts/sync_public_mirror")
    assert check_cmd[1:] == ["--check", "a" * 40]

    assert private_cmd[:3] == ["gh", "release", "create"]
    assert private_cmd[3].startswith("lexicon-")
    assert private_cmd[private_cmd.index("--target") + 1] == "a" * 40
    assert result["tarball"] in private_cmd and result["manifest"] in private_cmd
    notes = Path(private_cmd[private_cmd.index("--notes-file") + 1]).read_text()
    assert "legacy" not in notes and "pending" in notes and "generated" in notes
    assert all(kwargs["check"] is True for _, kwargs in calls)

    assert mirror_cmd[0].endswith("scripts/sync_public_mirror")
    assert mirror_cmd[1] == "a" * 40

    assert public_cmd[:3] == ["gh", "release", "create"]
    assert public_cmd[public_cmd.index("--repo") + 1] == K_PUBLIC_REPO
    assert "--target" not in public_cmd
    assert result["tarball"] in public_cmd and result["manifest"] in public_cmd


def test_release_given_failed_mirror_check_expect_nothing_published(tmp_path, monkeypatch):
    args = build_release_args(tmp_path)
    args.dry_run = False
    calls = []

    def fail_check(command, **kwargs):
        calls.append(command)
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr("subprocess.run", fail_check)
    with pytest.raises(subprocess.CalledProcessError):
        args.func(args)
    assert len(calls) == 1 and "--check" in calls[0]


def test_resume_public_given_existing_private_release_expect_only_public_steps(
    tmp_path, monkeypatch
):
    args = build_release_args(tmp_path)
    args.dry_run = False
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: None)
    tag = Path(args.func(args)["tarball"]).parent.name
    args.resume_public = tag
    with pytest.raises(ValueError, match="private release does not exist"):
        args.func(args)

    monkeypatch.setattr(
        "norsk_lexicon.application.operations.release._existing_release_tags", lambda: {tag}
    )
    calls = []
    monkeypatch.setattr("subprocess.run", lambda command, **kw: calls.append(command))
    args.func(args)
    assert len(calls) == 2
    assert calls[0][1:] == ["a" * 40]
    assert calls[1][3] == tag and "--repo" in calls[1]


def pin_release_cache(args, tmp_path):
    import hashlib

    from norsk_lexicon.clients.ordbokene.pin import (
        K_ARCHIVE_COPY,
        K_MARKER,
        SourcePin,
        write_source_pin,
    )
    from norsk_lexicon.domain.source.published import published_list_path

    archive = args.articles_dir / K_ARCHIVE_COPY
    archive.write_bytes(b"pinned archive bytes")
    listing = published_list_path(args.articles_dir)
    if not listing.is_file():
        listing.write_text(json.dumps([[42, "fixture", 1, "t"]]))
    pin = SourcePin(
        hashlib.sha256(archive.read_bytes()).hexdigest(),
        archive.stat().st_size,
        hashlib.sha256(listing.read_bytes()).hexdigest(),
        listing.stat().st_size,
    )
    (args.articles_dir / K_MARKER).write_text(pin.archive_sha256 + "\n")
    args.source_pin = tmp_path / "source.json"
    write_source_pin(args.source_pin, pin)
    return pin


def test_release_given_pinned_cache_expect_source_archive_list_and_licenses_published(
    tmp_path, monkeypatch
):
    from norsk_lexicon.clients.ordbokene.pin import K_ARCHIVE_ASSET, K_LIST_ASSET

    args = build_release_args(tmp_path)
    pin_release_cache(args, tmp_path)
    args.dry_run = False
    calls = []
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: calls.append((a, kw)))
    result = args.func(args)
    output = Path(result["tarball"]).parent
    for command in (calls[1][0][0], calls[3][0][0]):
        assert str(output / K_ARCHIVE_ASSET) in command
        assert str(output / K_LIST_ASSET) in command
        assert all(str(output / name) in command for name in K_LICENSE_FILES)
    assert (output / K_ARCHIVE_ASSET).read_bytes() == b"pinned archive bytes"
    for name in K_LICENSE_FILES:
        assert (output / name).read_bytes() == (K_REPO_ROOT / name).read_bytes()


def test_release_given_cache_not_matching_pin_expect_refusal_before_export(tmp_path):
    from norsk_lexicon.clients.ordbokene.pin import K_MARKER

    args = build_release_args(tmp_path)
    pin_release_cache(args, tmp_path)
    (args.articles_dir / K_MARKER).write_text("0" * 64 + "\n")
    with pytest.raises(ValueError, match="not the pinned snapshot"):
        args.func(args)
    assert not args.lemma_dir.exists()


def test_release_given_pinned_archive_copy_changed_expect_refusal(tmp_path, monkeypatch):
    from norsk_lexicon.clients.ordbokene.pin import K_ARCHIVE_COPY

    args = build_release_args(tmp_path)
    pin_release_cache(args, tmp_path)
    (args.articles_dir / K_ARCHIVE_COPY).write_bytes(b"tampered")
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: None)
    with pytest.raises(ValueError, match="pinned archive checksum mismatch"):
        args.func(args)


def test_release_given_empty_sources_expect_no_export_mutation(tmp_path):
    args = build_release_args(tmp_path)
    (args.articles_dir / "42.json").unlink()
    with pytest.raises(ValueError, match="empty"):
        args.func(args)
    assert not args.lemma_dir.exists()


def test_release_given_mixed_statuses_expect_exact_coverage(tmp_path):
    from norsk_lexicon.domain.english.view import build_fingerprint
    from norsk_lexicon.domain.panel.packets import build_packet
    from norsk_lexicon.workspace.english_store import merge_store

    args = build_release_args(tmp_path)
    for aid, provenance in [(43, None), (44, "editorial"), (45, "generated")]:
        raw = _build_release_source(aid)
        (args.articles_dir / f"{aid}.json").write_text(json.dumps(raw))
        if provenance is None:
            continue
        key = collect_article_occurrences(raw).items[0].key
        slot = build_packet(raw, lambda aid: None).headwords[0]
        fingerprint = build_fingerprint(slot) if provenance == "generated" else None
        merge_store(args.store, {key: English("reviewed", provenance, fingerprint)})
    result = args.func(args)
    assert result["coverage"]["fields"] == {
        "total": 8,
        "generated": 1,
        "editorial": 2,
        "pending": 5,
        "stale": 0,
    }
    assert result["coverage"]["articles"] == {
        "total": 4,
        "generated": 1,
        "editorial": 2,
        "pending": 4,
        "stale": 0,
    }


def test_release_coverage_excludes_empty_source_fields(tmp_path):
    args = build_release_args(tmp_path)
    clear_ranks(args)
    raw = {
        "article_id": 42,
        "lemmas": [{"lemma": "ord"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [
                        {"type_": "explanation", "content": "  ", "items": []},
                        {"type_": "explanation", "content": "betydning"},
                        {
                            "type_": "example",
                            "quote": {"content": "eksempel"},
                            "explanation": {"content": " "},
                        },
                        {
                            "type_": "example",
                            "quote": {"content": "annet"},
                            "explanation": {"content": "forklaring"},
                        },
                    ],
                }
            ]
        },
    }
    (args.articles_dir / "42.json").write_text(json.dumps(raw))
    result = args.func(args)
    assert result["coverage"]["fields"]["pending"] == 4
    assert result["coverage"]["fields"]["stale"] == 1


def test_release_given_dirty_worktree_expect_no_publication(tmp_path, monkeypatch):
    args = build_release_args(tmp_path)
    args.dry_run = False
    monkeypatch.setattr(
        "subprocess.check_output",
        lambda command, **kw: " M source.py" if "status" in command else "a" * 40,
    )
    with pytest.raises(ValueError, match="commit source"):
        args.func(args)
    assert not args.lemma_dir.exists()


def test_release_given_shell_expect_pointer_and_inherited_rank_in_archive(tmp_path):
    args = build_release_args(tmp_path)
    parent = {
        "article_id": 42,
        "lemmas": [{"id": 1, "lemma": "ord", "paradigm_info": [{"tags": ["NOUN"]}]}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [{"type_": "sub_article", "article_id": 43, "lemmas": ["barn"]}],
                }
            ]
        },
    }
    child = _build_release_source(43)
    child["lemmas"] = [{"id": 2, "lemma": "barn"}]
    for raw in (parent, child):
        (args.articles_dir / f"{raw['article_id']}.json").write_text(json.dumps(raw))
    result = args.func(args)
    with tarfile.open(result["tarball"]) as archive:
        shell = json.loads(archive.extractfile("lemma/42.json").read())
        target = json.loads(archive.extractfile("lemma/43.json").read())
    assert shell["points_to"] == [{"article_id": 43, "lemma": "barn"}]
    assert "headword" not in shell["lemmas"][0]
    assert target["lemmas"][0]["frequency_rank"] == 1


@pytest.mark.parametrize("dry_run", [True, False])
def test_release_given_ranked_entry_missing_from_export_expect_no_archive(
    tmp_path, monkeypatch, dry_run
):
    args = build_release_args(tmp_path)
    args.dry_run = dry_run
    args.ranks_csv.write_text("rank,entry_id,lemma,pos\n1,43:1,ord,NOUN\n")
    published = []
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: published.append(a))
    with pytest.raises(ValueError, match="43:1 .* is not exported"):
        args.func(args)
    assert published == []
    assert not list(args.output_dir.rglob("*.tar.gz"))


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("equivalent,label", [("Word", "word"), ("a house", "house")])
def test_release_rejects_restated_headword_labels(
    tmp_path, monkeypatch, dry_run, equivalent, label
):
    from norsk_lexicon.workspace.english_store import merge_store

    args = build_release_args(tmp_path)
    args.dry_run = dry_run
    raw = json.loads((args.articles_dir / "42.json").read_text())
    key = collect_article_occurrences(raw).items[0].key
    merge_store(
        args.store,
        {
            key: English(
                equivalent,
                "editorial",
                headword=json.dumps(
                    {
                        "senses": [
                            {"meaning_id": None, "equivalent": equivalent, "description": label}
                        ]
                    }
                ),
            )
        },
    )
    published = []
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: published.append(a))
    with pytest.raises(ValueError, match="restated headword description.*42"):
        args.func(args)
    assert published == []
    assert not list(args.output_dir.rglob("*.tar.gz"))


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize(
    "equivalent,label", [("bewitch", "Harm by magic"), ("interplanetary", "Between planets")]
)
def test_release_rejects_unjustified_capital_headword_labels(
    tmp_path, monkeypatch, dry_run, equivalent, label
):
    from norsk_lexicon.workspace.english_store import merge_store

    args = build_release_args(tmp_path)
    args.dry_run = dry_run
    raw = json.loads((args.articles_dir / "42.json").read_text())
    key = collect_article_occurrences(raw).items[0].key
    merge_store(
        args.store,
        {
            key: English(
                equivalent,
                "editorial",
                headword=json.dumps(
                    {
                        "senses": [
                            {"meaning_id": None, "equivalent": equivalent, "description": label}
                        ]
                    }
                ),
            )
        },
    )
    published = []
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: published.append(a))
    with pytest.raises(ValueError, match="capitalized headword description.*42"):
        args.func(args)
    assert published == []
    assert not list(args.output_dir.rglob("*.tar.gz"))


def test_release_given_distinct_label_expect_archive(tmp_path):
    from norsk_lexicon.workspace.english_store import merge_store

    args = build_release_args(tmp_path)
    raw = json.loads((args.articles_dir / "42.json").read_text())
    key = collect_article_occurrences(raw).items[0].key
    merge_store(
        args.store,
        {
            key: English(
                "word",
                "editorial",
                headword=json.dumps(
                    {
                        "senses": [
                            {
                                "meaning_id": None,
                                "equivalent": "word",
                                "description": "lexical unit",
                            }
                        ]
                    }
                ),
            )
        },
    )
    result = args.func(args)
    with tarfile.open(result["tarball"]) as archive:
        payload = json.loads(archive.extractfile("lemma/42.json").read())
    assert payload["lemmas"][0]["headword"]["senses"][0]["translation"] == "word (lexical unit)"


def test_release_given_restated_snapshot_headword_expect_no_archive(tmp_path):
    from norsk_lexicon.workspace.english_store import merge_store

    args = build_release_args(tmp_path)
    child = _build_release_source(43)
    (args.articles_dir / "43.json").write_text(json.dumps(child))
    parent = json.loads((args.articles_dir / "42.json").read_text())
    parent["body"] = {
        "definitions": [
            {
                "type_": "definition",
                "elements": [
                    {
                        "type_": "sub_article",
                        "article_id": 43,
                        "lemmas": ["word43"],
                        "article": child,
                    }
                ],
            }
        ]
    }
    (args.articles_dir / "42.json").write_text(json.dumps(parent))
    key = collect_article_occurrences(child).items[0].key
    merge_store(
        args.store,
        {
            key: English(
                "word",
                "editorial",
                headword=json.dumps(
                    {"senses": [{"meaning_id": None, "equivalent": "word", "description": "word"}]}
                ),
            )
        },
    )
    # Keep only the parent export to exercise the snapshot rather than the child file.
    from norsk_lexicon.application.operations.export.build import build_lemma
    from norsk_lexicon.application.operations.release import validate_headword_descriptions
    from norsk_lexicon.workspace.english_store import load_whole_store

    payload = build_lemma(
        parent, load_whole_store(args.store), 42, lookup=admit_all(lambda aid: child)
    )
    path = tmp_path / "parent.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="restated headword description"):
        validate_headword_descriptions({"lemma/42.json": path}, args.store)


def test_release_packages_selected_v7_contract_and_verification_sidecars(tmp_path):
    args = build_release_args(tmp_path)
    result = args.func(args)
    manifest = json.loads(Path(result["manifest"]).read_bytes())
    assert manifest["schema_version"] == 7
    with tarfile.open(result["tarball"]) as archive:
        packaged = json.load(archive.extractfile("manifest.json"))
        assert packaged == manifest
        for name, digest in manifest["support_files"].items():
            assert hashlib.sha256(archive.extractfile(name).read()).hexdigest() == digest
        assert "policy/schema7_render_profile.json" in manifest["support_files"]
        assert "policy/schema7_presentation.json" in manifest["support_files"]
        assert "verification/source-provenance.jsonl" in manifest["support_files"]
        counts = json.load(archive.extractfile("verification/counts.json"))
        assert counts["files"] == 1


def test_release_evidence_preloaded_parallel_matches_serial_and_rejects_invalid_schema(
    tmp_path,
):
    from jsonschema import ValidationError

    from norsk_lexicon.application.operations.export.schema7_verification import (
        write_release_evidence,
    )
    from norsk_lexicon.domain.source.io import explode
    from norsk_lexicon.domain.source.published import load_admission

    args = build_release_args(tmp_path)
    result = args.func(args)
    admitted = load_admission(args.articles_dir)
    sources = explode(args.articles_dir, strict=True, published=admitted)
    with tarfile.open(result["tarball"]) as archive:
        lemma = tmp_path / "lemma-42.json"
        lemma.write_bytes(archive.extractfile("lemma/42.json").read())
    files = {"lemma/42.json": lemma}
    (tmp_path / "serial").mkdir()
    (tmp_path / "parallel").mkdir()

    serial = write_release_evidence(
        tmp_path / "serial",
        files,
        args.articles_dir,
        workers=1,
        sources=sources,
        published=admitted,
    )
    parallel = write_release_evidence(
        tmp_path / "parallel",
        files,
        args.articles_dir,
        workers=2,
        sources=sources,
        published=admitted,
    )
    assert (
        parallel["verification/counts.json"].read_bytes()
        == serial["verification/counts.json"].read_bytes()
    )
    assert (
        parallel["verification/source-provenance.jsonl"].read_bytes()
        == serial["verification/source-provenance.jsonl"].read_bytes()
    )

    lemma.write_text("{}")
    (tmp_path / "invalid").mkdir()
    with pytest.raises(ValidationError):
        write_release_evidence(
            tmp_path / "invalid",
            files,
            args.articles_dir,
            workers=1,
            sources=sources,
            published=admitted,
        )


def test_release_rejects_invalid_export_before_archive(tmp_path, monkeypatch):
    from jsonschema import ValidationError

    from norsk_lexicon.application.operations import release

    args = build_release_args(tmp_path)
    export = release.run_export

    def corrupt(options, **kwargs):
        export(options, **kwargs)
        path = options.lemma_dir / "42.json"
        payload = json.loads(path.read_bytes())
        payload["word_forms"] = []
        path.write_text(json.dumps(payload))

    monkeypatch.setattr(release, "run_export", corrupt)
    with pytest.raises(ValidationError):
        args.func(args)
    assert not list(args.output_dir.rglob("*.tar.gz"))


def test_release_rejects_schema_valid_source_loss_before_archive(tmp_path, monkeypatch):
    from norsk_lexicon.application.operations import release

    args = build_release_args(tmp_path)
    clear_ranks(args)
    export = release.run_export

    def corrupt(options, **kwargs):
        export(options, **kwargs)
        path = options.lemma_dir / "42.json"
        payload = json.loads(path.read_bytes())
        payload["lemmas"][0]["lemma"] = "wrong"
        path.write_text(json.dumps(payload))

    monkeypatch.setattr(release, "run_export", corrupt)
    with pytest.raises(ValueError, match="source.*mismatch"):
        args.func(args)
    assert not list(args.output_dir.rglob("*.tar.gz"))


@pytest.mark.parametrize("on_hold", [True, False])
@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize(
    "payload, message",
    [
        ({"id": {"source": "ordbokene", "value": 777}}, "excluded article 777"),
        ({"references": [{"article_id": 777}]}, "excluded reference 777"),
    ],
)
def test_release_rejects_unpublished_output_before_archive(
    tmp_path, monkeypatch, dry_run, payload, message, on_hold
):
    args = build_release_args(tmp_path)
    clear_ranks(args)
    args.dry_run = dry_run
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: None)
    args.lemma_dir.mkdir(parents=True)
    from norsk_lexicon.application.operations.export.build import build_lemma
    from norsk_lexicon.domain.english.store import EnglishStore

    raw = _build_release_source(42)
    if "references" in payload:
        raw["body"]["definitions"][0]["elements"].append(
            {
                "type_": "explanation",
                "content": "se $",
                "items": [
                    {"type_": "article_ref", "article_id": 777, "lemmas": [{"lemma": "borte"}]}
                ],
            }
        )
    output = build_lemma(raw, EnglishStore({}), 42, lookup=admit_all({}.get))
    if "id" in payload:
        output["id"] = payload["id"]
    (args.articles_dir / "42.json").write_text(json.dumps(raw))
    (args.lemma_dir / "42.json").write_text(json.dumps(output))
    write_published_list(tmp_path, listed=[42, 777] if on_hold else [42])
    if on_hold:
        held = {**_build_release_source(777), "edit_state": "På vent"}
        (args.articles_dir / "777.json").write_text(json.dumps(held))
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.release.run_export", lambda args, **kwargs: None
    )
    with pytest.raises(ValueError, match=message):
        args.func(args)
    assert not list(args.output_dir.rglob("*.tar.gz"))


def test_release_can_rebuild_a_dated_snapshot(tmp_path):
    args = build_release_args(tmp_path)
    args.release_date = "2026-11-11"
    result = args.func(args)
    assert Path(result["tarball"]).name == "lexicon-2026.11.11.tar.gz"


@pytest.mark.parametrize("dry_run", [True, False])
def test_release_rejects_an_incomplete_word_before_any_archive(tmp_path, monkeypatch, dry_run):
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.release.validate_completeness", validate_completeness
    )
    args = build_release_args(tmp_path)
    args.dry_run = dry_run
    calls = []
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: calls.append(a))
    with pytest.raises(ValueError, match="incomplete words in release"):
        args.func(args)
    assert calls == [] and not list((tmp_path / "release").glob("*/*.tar.gz"))


def test_release_parser_offers_no_way_to_skip_the_completeness_gate():
    options = {
        a
        for action in build_parser()._subparsers._group_actions[0].choices["release"]._actions
        for a in action.option_strings
    }
    assert not any("incomplete" in option for option in options)


@pytest.mark.parametrize("stage", ["manifest", "completeness"])
def test_release_archives_validated_snapshot_when_export_changes(tmp_path, monkeypatch, stage):
    from norsk_lexicon.application.operations import release
    from norsk_lexicon.workspace.exports import write_lemma

    args = build_release_args(tmp_path)
    original = getattr(
        release, "_build_manifest" if stage == "manifest" else "validate_completeness"
    )
    validated = []

    def replace_after(*arguments, **kwargs):
        result = original(*arguments, **kwargs)
        path = args.lemma_dir / "42.json"
        data = json.loads(path.read_bytes())
        validated.append(path.read_bytes())
        data["lemmas"][0]["headword"] = None
        write_lemma(path.parent, 42, data)
        return result

    monkeypatch.setattr(
        release,
        "_build_manifest" if stage == "manifest" else "validate_completeness",
        replace_after,
    )
    result = args.func(args)
    manifest = json.loads(Path(result["manifest"]).read_bytes())
    with tarfile.open(result["tarball"]) as archive:
        packed = archive.extractfile("lemma/42.json").read()
    assert packed == validated[0]
    assert hashlib.sha256(packed).hexdigest() == manifest["articles"]["lemma/42.json"]
    assert packed != (args.lemma_dir / "42.json").read_bytes()


@pytest.mark.parametrize("stage", ["copy", "validator", "archive"])
def test_release_removes_private_snapshot_on_failure(tmp_path, monkeypatch, stage):
    from norsk_lexicon.application.operations import release

    args = build_release_args(tmp_path)

    def fail(*args, **kwargs):
        raise FileNotFoundError("injected failure")

    if stage == "copy":
        import shutil

        original = shutil.copyfile

        def disappear(source, destination, *args, **kwargs):
            source.unlink()
            return original(source, destination, *args, **kwargs)

        monkeypatch.setattr(shutil, "copyfile", disappear)
    else:
        monkeypatch.setattr(
            release, "validate_completeness" if stage == "validator" else "_write_archive", fail
        )
    with pytest.raises(FileNotFoundError):
        args.func(args)
    output = next(args.output_dir.iterdir())
    assert not any(path.is_dir() and path.name.startswith("tmp") for path in output.iterdir())


def test_interrupted_archive_does_not_publish_partial_tarball(tmp_path):
    import os
    import subprocess
    import sys

    source = tmp_path / "source.json"
    source.write_text("content")
    tarball = tmp_path / "release.tar.gz"
    script = """
import os, signal, sys, tarfile
from pathlib import Path
from norsk_lexicon.application.operations.release import _write_archive

def kill(*args, **kwargs):
    os.kill(os.getpid(), signal.SIGKILL)
tarfile.TarFile.addfile = kill
_write_archive(Path(sys.argv[1]), {'source.json': Path(sys.argv[2])})
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(tarball), str(source)],
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[3] / "src")},
        check=False,
    )
    assert result.returncode == -9
    assert not tarball.exists()


def test_archive_packs_the_content_of_linked_source_files(tmp_path):
    source = tmp_path / "published-list.json"
    source.write_text("content")
    link = tmp_path / ".published-list"
    link.symlink_to(source)
    tarball = tmp_path / "release.tar.gz"

    _write_archive(tarball, {"source/.published-list": link, "source/copy.json": source})

    extracted = tmp_path / "extracted"
    with tarfile.open(tarball) as archive:
        assert all(member.isreg() for member in archive.getmembers())
        archive.extractall(extracted, filter="data")
    assert (extracted / "source/.published-list").read_text() == "content"
    assert (extracted / "source/copy.json").read_text() == "content"


def test_release_removes_abandoned_snapshot(tmp_path):
    args = build_release_args(tmp_path)
    args.release_date = "2026-11-14"
    leftover = args.output_dir / "lexicon-2026.11.14" / "tmpabandoned"
    leftover.mkdir(parents=True)
    (leftover / "article.json").write_text("old snapshot")

    args.func(args)

    assert not leftover.exists()


def test_release_removes_abandoned_archive_and_matches_manifest(tmp_path):
    args = build_release_args(tmp_path)
    args.release_date = "2026-11-14"
    output = args.output_dir / "lexicon-2026.11.14"
    output.mkdir(parents=True)
    leftover = output / ".lexicon-2026.11.14.tar.gz.tmp"
    leftover.write_bytes(b"abandoned archive")

    result = args.func(args)

    assert not leftover.exists()
    manifest = json.loads(Path(result["manifest"]).read_text())
    with tarfile.open(result["tarball"]) as archive:
        for name, digest in manifest["articles"].items():
            assert hashlib.sha256(archive.extractfile(name).read()).hexdigest() == digest


def test_manifest_coverage_has_only_supported_english_statuses(tmp_path):
    args = build_release_args(tmp_path)

    result = args.func(args)

    coverage = json.loads(Path(result["manifest"]).read_text())["coverage"]
    assert set(coverage["fields"]) == {"generated", "editorial", "stale", "pending", "total"}
    assert set(coverage["articles"]) == {"total", "generated", "editorial", "stale", "pending"}


def test_release_expect_byte_matching_license_docs_in_archive(tmp_path):
    result = (args := build_release_args(tmp_path)).func(args)
    with tarfile.open(result["tarball"]) as archive:
        manifest = json.load(archive.extractfile("manifest.json"))
        for name in K_LICENSE_FILES:
            expected = (K_REPO_ROOT / name).read_bytes()
            assert archive.extractfile(name).read() == expected
            assert manifest["support_files"][name] == hashlib.sha256(expected).hexdigest()


def test_audio_release_script_bundles_byte_matching_license_docs(tmp_path):
    for doc in ("README.md", *K_LICENSE_FILES):
        shutil.copyfile(K_REPO_ROOT / doc, tmp_path / doc)
    clip = tmp_path / "data/export/audio/lemma/google/nb-NO-Chirp3-HD-Aoede/sample.mp3"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"fake-mp3-bytes")

    script = K_REPO_ROOT / "scripts/release.sh"
    completed = subprocess.run(
        ["bash", str(script), "v0.0.1", "--dry-run"],
        env={**os.environ, "NORSK_LEXICON_ROOT": str(tmp_path)},
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Dry-run complete" in completed.stdout

    archive_path = tmp_path / "dist/release/norsk-lemma-audio-google-v0.0.1.tar.gz"
    assert archive_path.is_file()
    with tarfile.open(archive_path) as archive:
        names = set(archive.getnames())
        assert "audio/lemma/google/nb-NO-Chirp3-HD-Aoede/sample.mp3" in names
        for doc in ("README.md", *K_LICENSE_FILES):
            assert doc in names
            assert archive.extractfile(doc).read() == (K_REPO_ROOT / doc).read_bytes()


def _build_release_source(article_id):
    return {
        "article_id": article_id,
        "lemmas": [{"lemma": f"word{article_id}"}],
        "body": {
            "definitions": [
                {
                    "type_": "definition",
                    "elements": [
                        {
                            "type_": "example",
                            "quote": {"content": "oppdiktet eksempel", "items": []},
                        }
                    ],
                }
            ]
        },
    }
