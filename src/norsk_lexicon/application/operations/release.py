"""Build complete dictionary snapshots and publish only on an explicit release run."""

import gzip
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path

from norsk_lexicon.application.operations.enrichment.audio import load_manifest
from norsk_lexicon.application.operations.enrichment.audio import (
    manifest_path as voice_manifest_path,
)
from norsk_lexicon.application.operations.enrichment.audio_gaps import K_VOICE
from norsk_lexicon.application.operations.enrichment.frequency import run as run_frequency
from norsk_lexicon.application.operations.enrichment.tonelag_check import check_tonelag
from norsk_lexicon.application.operations.export.completeness import validate_completeness
from norsk_lexicon.application.operations.export.run import build_editorial_export_dir, run_export
from norsk_lexicon.application.operations.export.schema7_verification import write_release_evidence
from norsk_lexicon.application.operations.quickstart_smoke import (
    K_DEFAULT_README,
    run_quickstart_on_archive,
)
from norsk_lexicon.clients.ordbokene.pin import K_PUBLIC_REPO
from norsk_lexicon.formats.paths import K_REPO_ROOT
from norsk_lexicon.workspace.english_store import load_whole_store
from norsk_lexicon.workspace.journal import write_json

K_SYNC_MIRROR_SCRIPT = K_REPO_ROOT / "scripts" / "sync_public_mirror"
K_SYNC_MIRROR_TIMEOUT = 1800
K_REVIEW_STATEMENT = "No native speaker has reviewed a sample of this data yet."
K_LICENSE_FILES = ("LICENSE", "LICENSE-DATA.md", "NOTICE")


def license_files() -> dict[str, Path]:
    """Return the repository license and attribution files bundled in every release."""
    paths = {name: K_REPO_ROOT / name for name in K_LICENSE_FILES}
    missing = [name for name, path in paths.items() if not path.is_file()]
    if missing:
        raise ValueError(f"missing required license files: {', '.join(missing)}")
    return paths


def run_release(args):
    if getattr(args, "resume_public", None):
        return _resume_public_release(args.output_dir.resolve() / args.resume_public)
    voice_manifest = voice_manifest_path(args.audio_dir, K_VOICE)
    if not load_manifest(voice_manifest):
        raise ValueError(f"audio manifest missing: {voice_manifest}")
    if not any(args.articles_dir.glob("*.json")):
        raise ValueError("cannot release an empty article cache")
    from norsk_lexicon.clients.ordbokene.pin import validate_articles_cache

    source_pin = validate_articles_cache(args.articles_dir, getattr(args, "source_pin", None))
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, timeout=30).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], text=True, timeout=30).strip():
        if not args.dry_run:
            raise ValueError("commit source changes before publishing a release")
        revision += "-dirty"
    release_date = getattr(args, "release_date", None)
    day = date.fromisoformat(str(release_date)) if release_date else datetime.now(UTC).date()
    base_tag = f"lexicon-{day:%Y.%m.%d}"
    tag = allocate_release_tag(base_tag, _existing_release_tags() if not args.dry_run else set())
    output = args.output_dir.resolve() / tag
    output.mkdir(parents=True, exist_ok=True)
    tarball = output / f"{tag}.tar.gz"
    tarball.with_name(f".{tarball.name}.tmp").unlink(missing_ok=True)
    for leftover in output.glob("tmp*"):
        if leftover.is_dir():
            shutil.rmtree(leftover)
    licenses = license_files()
    store = load_whole_store(args.store)
    from norsk_lexicon.domain.source.io import explode
    from norsk_lexicon.domain.source.published import load_admission

    admitted = load_admission(args.articles_dir)
    exploded = explode(args.articles_dir, strict=True, published=admitted)
    check_tonelag(args.articles_dir, editorial_dir=args.editorial_words_dir, sources=exploded)
    export_args = type(args)(**{**vars(args), "dry_run": False, "limit": None, "force": False})
    run_export(export_args, store=store, exploded=exploded, admitted=admitted)
    editorial = build_editorial_export_dir(args)
    from norsk_lexicon.application.operations.export.publication import validate_admission

    frequency = run_frequency(
        args.lemma_dir,
        args.ranks_csv,
        editorial_dir=editorial,
        workers=args.workers,
    )
    files = _collect_files(args.lemma_dir, editorial)
    with tempfile.TemporaryDirectory(dir=output) as snapshot:
        copies = {}
        for name, path in files.items():
            destination = Path(snapshot) / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
            copies[name] = destination
        files = copies
        if not any(name.startswith("lemma/") for name in files):
            raise ValueError("cannot release an empty dictionary export")
        validate_admission(files, admitted, workers=args.workers)
        validate_headword_descriptions(files, args.store, args.editorial_words_dir, store=store)
        completeness = validate_completeness(files)
        support = {
            **write_release_evidence(
                output,
                files,
                args.articles_dir,
                workers=args.workers,
                sources=exploded,
                published=admitted,
            ),
            **licenses,
        }
        manifest = {
            **_build_manifest(tag, files, frequency, workers=args.workers),
            "license": "CC-BY-4.0",
            "revision": revision,
            "completeness": completeness,
            "support_files": {
                name: hashlib.sha256(path.read_bytes()).hexdigest()
                for name, path in sorted(support.items())
            },
        }
        manifest_path = output / "manifest.json"
        write_json(manifest_path, manifest)
        frequency_path = output / "frequency.json"
        write_json(frequency_path, frequency)
        _write_archive(
            tarball,
            {**files, **support, "manifest.json": manifest_path, "frequency.json": frequency_path},
        )
    if K_DEFAULT_README.is_file():
        run_quickstart_on_archive(tarball, K_DEFAULT_README, use_subprocess=False)
    source_assets = _copy_source_assets(args.articles_dir, output, source_pin, licenses)
    _publish_release(args, tag, revision, output, manifest, tarball, manifest_path, source_assets)
    result = {
        "revision": revision,
        "tarball": str(tarball),
        "bytes": tarball.stat().st_size,
        "manifest": str(manifest_path),
        "coverage": manifest["coverage"],
        "completeness": completeness,
        "published": not args.dry_run,
    }
    print(json.dumps(result, sort_keys=True))
    return result


def validate_headword_descriptions(files, store_path, editorial_words_dir=None, *, store=None):
    from norsk_lexicon.application.operations.export.build import compose_translation
    from norsk_lexicon.domain.english.label_case import lowercase_label, store_proper_words
    from norsk_lexicon.domain.english.validation import is_restatement
    from norsk_lexicon.workspace.english_store import load_whole_store, with_editorial_words

    if store is None:
        store = load_whole_store(store_path)
    store = with_editorial_words(store, editorial_words_dir)
    proper = store_proper_words(store.cells.values())

    def articles(value):
        if isinstance(value, dict):
            if "id" in value and "lemmas" in value:
                yield value
            for child in value.values():
                yield from articles(child)
        elif isinstance(value, list):
            for child in value:
                yield from articles(child)

    for name, path in sorted(files.items()):
        for payload in articles(json.loads(path.read_bytes())):
            identity = payload["id"]
            cells = store.get_article_cells(identity["source"], identity["value"])
            for key, value in cells.items():
                if key.kind != "headword":
                    continue
                lemmas = payload["lemmas"]
                if key.position >= len(lemmas) or not lemmas[key.position].get("headword"):
                    continue
                if payload.get("points_to"):
                    continue
                exported = lemmas[key.position]["headword"]["senses"]
                if not value.headword:
                    continue
                for sense in json.loads(value.headword).get("senses", []):
                    projected = {
                        "meaning_id": sense["meaning_id"],
                        "translation": compose_translation(sense),
                    }
                    if projected not in exported:
                        continue
                    label, equivalent = sense.get("description"), sense.get("equivalent")
                    if label != lowercase_label(label, proper):
                        raise ValueError(
                            f"capitalized headword description in {name}, article {identity['value']}, sense {sense['meaning_id']}"
                        )
                    if (
                        label
                        and equivalent
                        and (
                            label.casefold() == equivalent.casefold()
                            or is_restatement(label, equivalent)
                        )
                    ):
                        raise ValueError(
                            f"restated headword description in {name}, article {identity['value']}, sense {sense['meaning_id']}"
                        )


def allocate_release_tag(base_tag, existing_tags):
    """Return the first unused date tag, preserving already published releases."""
    if base_tag not in existing_tags:
        return base_tag
    counter = 1
    while f"{base_tag}.{counter}" in existing_tags:
        counter += 1
    return f"{base_tag}.{counter}"


def _copy_source_assets(articles_dir, output, pin, licenses):
    """Copy the verified source archive, published list and license files next to the release."""
    if pin is None:
        return []
    from norsk_lexicon.clients.ordbokene.pin import (
        K_ARCHIVE_ASSET,
        K_ARCHIVE_COPY,
        K_LIST_ASSET,
        file_sha256,
        verify,
    )
    from norsk_lexicon.domain.source.published import published_list_path

    pairs = [
        (articles_dir / K_ARCHIVE_COPY, output / K_ARCHIVE_ASSET, pin.archive_sha256, "archive"),
        (published_list_path(articles_dir), output / K_LIST_ASSET, pin.list_sha256, "list"),
    ]
    sizes = {"archive": pin.archive_bytes, "list": pin.list_bytes}
    for source, destination, sha256, what in pairs:
        if not source.is_file():
            raise ValueError(
                f"pinned source {what} missing from {articles_dir}; run `lexicon fetch --force`"
            )
        verify(file_sha256(source), source.stat().st_size, sha256, sizes[what], f"pinned {what}")
        shutil.copyfile(source, destination)
    copied = [destination for _, destination, _, _ in pairs]
    for name, source in sorted(licenses.items()):
        shutil.copyfile(source, output / name)
        copied.append(output / name)
    return copied


def _publish_release(
    args, tag, revision, output, manifest, tarball, manifest_path, source_assets=()
):
    notes = output / "notes.md"
    notes.write_text(_build_notes(manifest), encoding="utf-8")
    if not args.dry_run:
        if tag in _existing_release_tags():
            raise ValueError(f"release tag appeared before publication: {tag}")
        subprocess.run(
            [str(K_SYNC_MIRROR_SCRIPT), "--check", revision],
            check=True,
            timeout=K_SYNC_MIRROR_TIMEOUT,
        )
        subprocess.run(
            [
                "gh",
                "release",
                "create",
                tag,
                str(tarball),
                str(manifest_path),
                *(str(path) for path in source_assets),
                "--target",
                revision,
                "--title",
                tag,
                "--notes-file",
                str(notes),
            ],
            check=True,
            timeout=300,
        )
        publish_public(
            tag,
            revision,
            tarball,
            manifest_path,
            notes,
            source_assets=source_assets,
        )


def publish_public(
    tag,
    revision,
    tarball,
    manifest_path,
    notes,
    *,
    source_assets=(),
    public_repo=K_PUBLIC_REPO,
    mirror_script=K_SYNC_MIRROR_SCRIPT,
):
    """Sync the clean tree to public norsk-lemma and publish the matching GitHub release."""
    subprocess.run([str(mirror_script), revision], check=True, timeout=K_SYNC_MIRROR_TIMEOUT)
    subprocess.run(
        [
            "gh",
            "release",
            "create",
            tag,
            "--repo",
            public_repo,
            str(tarball),
            str(manifest_path),
            *(str(path) for path in source_assets),
            "--title",
            tag,
            "--notes-file",
            str(notes),
        ],
        check=True,
        timeout=300,
    )


def _resume_public_release(output):
    """Finish the public half of a release from the artifacts its first run left behind."""
    from norsk_lexicon.clients.ordbokene.pin import K_ARCHIVE_ASSET, K_LIST_ASSET

    tag = output.name
    tarball = output / f"{tag}.tar.gz"
    manifest_path = output / "manifest.json"
    notes = output / "notes.md"
    for path in (tarball, manifest_path, notes):
        if not path.is_file():
            raise ValueError(f"cannot resume {tag}: missing {path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    revision = manifest["revision"]
    if manifest["tag"] != tag or revision.endswith("-dirty"):
        raise ValueError(f"cannot resume {tag}: {manifest_path} is not from a published build")
    if tag not in _existing_release_tags():
        raise ValueError(f"cannot resume {tag}: the private release does not exist")
    assets = [output / name for name in (K_ARCHIVE_ASSET, K_LIST_ASSET, *K_LICENSE_FILES)]
    publish_public(
        tag,
        revision,
        tarball,
        manifest_path,
        notes,
        source_assets=[path for path in assets if path.is_file()],
    )
    result = {"revision": revision, "tarball": str(tarball), "published": True}
    print(json.dumps(result, sort_keys=True))
    return result


def _existing_release_tags():
    tags = set()
    remote = subprocess.check_output(
        ["git", "ls-remote", "--tags", "origin"], text=True, timeout=30
    )
    for line in remote.splitlines():
        reference = line.split("\t", 1)[-1]
        if reference.startswith("refs/tags/"):
            tag = reference.removeprefix("refs/tags/")
            if not tag.endswith("^{}"):
                tags.add(tag)
    releases = subprocess.check_output(
        ["gh", "release", "list", "--limit", "1000", "--json", "tagName"],
        text=True,
        timeout=30,
    )
    tags.update(item["tagName"] for item in json.loads(releases))
    return tags


def _collect_files(lemma_dir, editorial_dir):
    return {
        f"{namespace}/{path.name}": path
        for namespace, directory in [("lemma", lemma_dir), ("editorial", editorial_dir)]
        for path in sorted(directory.glob("*.json"))
    }


def _manifest_chunk(chunk):
    fields = Counter()
    articles = Counter()
    hashes = {}
    for name, path in chunk:
        content = path.read_bytes()
        hashes[name] = hashlib.sha256(content).hexdigest()
        counts = Counter(_collect_statuses(json.loads(content)))
        fields.update(counts)
        articles.update(counts.keys())
    return hashes, fields, articles


def _build_manifest(tag, files, frequency, *, workers=1):
    fields = Counter(generated=0, editorial=0, pending=0, stale=0)
    articles = Counter(total=len(files), generated=0, editorial=0, pending=0, stale=0)
    hashes = {}
    items = sorted(files.items())
    if workers > 1 and len(items) > 500:
        chunks = [items[i : i + 256] for i in range(0, len(items), 256)]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for chunk_hashes, chunk_fields, chunk_articles in pool.map(_manifest_chunk, chunks):
                hashes.update(chunk_hashes)
                fields.update(chunk_fields)
                articles.update(chunk_articles)
    else:
        chunk_hashes, chunk_fields, chunk_articles = _manifest_chunk(items)
        hashes.update(chunk_hashes)
        fields.update(chunk_fields)
        articles.update(chunk_articles)
    fields["total"] = sum(fields.values())
    return {
        "tag": tag,
        "schema_version": 7,
        "review": K_REVIEW_STATEMENT,
        "articles": hashes,
        "coverage": {"articles": dict(articles), "fields": dict(fields)},
        "frequency": frequency,
    }


def _collect_statuses(value):
    if isinstance(value, dict):
        if "translation_status" in value:
            yield value["translation_status"]
        for child in value.values():
            yield from _collect_statuses(child)
    elif isinstance(value, list):
        for child in value:
            yield from _collect_statuses(child)


def _write_archive(path, files):
    temporary = path.with_name(f".{path.name}.tmp")
    with temporary.open("wb") as raw:
        try:
            with gzip.GzipFile(
                fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=6
            ) as compressed:
                with tarfile.open(fileobj=compressed, mode="w", dereference=True) as archive:
                    for name, source in sorted(files.items()):
                        info = archive.gettarinfo(str(source), arcname=name)
                        info.mtime = info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.mode = 0o644
                        with source.open("rb") as handle:
                            archive.addfile(info, handle)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    temporary.replace(path)


def _build_notes(manifest):
    coverage = manifest["coverage"]
    return (
        "\n".join(
            [
                f"Full dictionary snapshot {manifest['tag']} (schema 7).",
                "",
                *[
                    f"{kind}: " + ", ".join(f"{status}={count}" for status, count in counts.items())
                    for kind, counts in coverage.items()
                ],
                "",
                K_REVIEW_STATEMENT,
                "",
                "Article coverage categories overlap; fields count exported translation statuses.",
                "Includes lemma/, editorial/, frequency ranks and license files (CC BY 4.0). Audio is separate and not CC BY 4.0.",
            ]
        )
        + "\n"
    )
