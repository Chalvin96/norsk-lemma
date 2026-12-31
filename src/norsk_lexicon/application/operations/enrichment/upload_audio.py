"""Upload pronunciation MP3s to the media bucket (any S3-compatible store).

Reads the audio manifest, uploads each clip under its manifest ``path`` key, skips
objects already present, and tags them with a long-lived immutable cache header.

Public URL of an uploaded file is the bucket host + the same path, e.g.

    https://media.umebocchi.com/audio/lemma/google/nb-NO-Chirp3-HD-Aoede/6f9920804fe0.mp3

Only the S3 access/secret keys are secret (keep them in .env). The endpoint,
bucket, and public base are public deployment config — no need to hide them.

Usage:
    uv run --group audio lexicon upload-audio            # upload missing
    uv run --group audio lexicon upload-audio --dry-run  # show what would upload
    uv run --group audio lexicon upload-audio --force    # re-upload everything
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from tqdm import tqdm

from norsk_lexicon.application.operations.enrichment.audio import load_manifest
from norsk_lexicon.formats.paths import K_REPO_ROOT

K_DATA_DIR = K_REPO_ROOT / "data"
K_DEFAULT_MANIFEST = K_DATA_DIR / "export" / "audio" / "manifest-google-nb-NO-Chirp3-HD-Aoede"

K_CONTENT_TYPE = "audio/mpeg"
# Keys are content-addressed and never change, so cache them forever.
K_CACHE_CONTROL = "public, max-age=31536000, immutable"


def make_client():
    import boto3

    endpoint = os.environ.get("S3_ENDPOINT_URL")
    access_key = os.environ.get("S3_ACCESS_KEY_ID")
    secret_key = os.environ.get("S3_SECRET_ACCESS_KEY")
    missing = [
        name
        for name, value in (
            ("S3_ENDPOINT_URL", endpoint),
            ("S3_ACCESS_KEY_ID", access_key),
            ("S3_SECRET_ACCESS_KEY", secret_key),
        )
        if not value
    ]
    if missing:
        sys.exit(f"error: missing env vars: {', '.join(missing)} (see .env.example)")

    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=os.environ.get("S3_REGION", "us-east-1"),
    )


def object_exists(client, bucket: str, key: str) -> bool:
    """Return False for 403/AccessDenied so a restricted bucket triggers re-upload instead of abort."""
    from botocore.exceptions import ClientError

    try:
        client.head_object(Bucket=bucket, Key=key)
        return True
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code in ("404", "NoSuchKey", "NotFound", "403", "AccessDenied", "Forbidden"):
            return False
        raise


def safe_key(key: str) -> bool:
    return (
        bool(key)
        and not key.startswith("/")
        and ".." not in key.split("/")
        and key.startswith("audio/")
        and key.endswith(".mp3")
    )


def load_items(manifest_path: Path) -> list[dict]:
    manifest = load_manifest(manifest_path)
    if not manifest:
        sys.exit(f"error: manifest not found: {manifest_path}")
    return manifest.get("items", [])


def upload_items(items, args, client, bucket, extra_args):
    uploaded = skipped = missing_local = bad_key = 0
    for item in tqdm(items, desc="audio", unit="file"):
        key = item.get("path")
        if not key:
            continue
        if not safe_key(key):
            bad_key += 1
            tqdm.write(f"unsafe key, skipping: {key!r}")
            continue
        local = K_DATA_DIR / "export" / key
        if not local.exists():
            missing_local += 1
            tqdm.write(f"missing local file, skipping: {local}")
            continue

        if args.dry_run:
            tqdm.write(f"would upload {key}")
            uploaded += 1
            continue

        if not args.force and object_exists(client, bucket, key):
            skipped += 1
            continue

        client.upload_file(str(local), bucket, key, ExtraArgs=extra_args)
        uploaded += 1

    return uploaded, skipped, missing_local, bad_key
