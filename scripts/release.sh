#!/usr/bin/env bash
#
# Cut an audio-only release: tag HEAD, build the audio archive locally, and
# publish it on GitHub. Dictionary releases use lexicon release only.
#
# Audio (data/export/audio/) is gitignored and lives only on this machine, so the
# release MUST be built here — CI has no audio to bundle. That is by design:
# the repo stays light to clone, the heavy MP3s ship as release assets.
#
# Note: Google Cloud TTS Chirp 3 HD audio is NOT CC BY 4.0; see LICENSE-DATA.md
# and docs/data-sources.md before redistributing.
#
# Usage:
#   scripts/release.sh v1.4.0 [--allow-dirty] [--dry-run]
#
# Produces (under dist/release/, gitignored):
#   norsk-lemma-audio-google-<tag>.tar.gz    README.md + LICENSE + LICENSE-DATA.md + NOTICE + audio/
#
set -euo pipefail

tag="${1:-}"
if [[ -z "$tag" ]]; then
  echo "usage: $0 <tag> [--allow-dirty] [--dry-run]   e.g. $0 v1.4.0" >&2
  exit 1
fi
if [[ ! "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "error: tag must look like v1.2.3 (got: $tag)" >&2
  exit 1
fi
shift

allow_dirty=0
dry_run=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --allow-dirty) allow_dirty=1 ;;
    --dry-run) dry_run=1 ;;
    *)
      echo "error: unknown option: $1" >&2
      exit 1
      ;;
  esac
  shift
done

repo_root="${NORSK_LEXICON_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
cd "$repo_root"

# --- preconditions -----------------------------------------------------------
if [[ "$dry_run" -eq 0 ]]; then
  command -v gh >/dev/null 2>&1 || { echo "error: gh CLI not found" >&2; exit 1; }
  gh auth status >/dev/null 2>&1 || { echo "error: gh not authenticated — run 'gh auth login'" >&2; exit 1; }
fi

for required_doc in README.md LICENSE LICENSE-DATA.md NOTICE; do
  if [[ ! -f "${repo_root}/${required_doc}" ]]; then
    echo "error: required license/doc file missing: ${required_doc}" >&2
    exit 1
  fi
done

if [[ ! -d data/export/audio/lemma ]]; then
  echo "error: data/export/audio/lemma missing — run lexicon audio first" >&2
  exit 1
fi

if [[ "$dry_run" -eq 0 ]]; then
  # Refuse if the tag already exists so a failed prior run can't leave a tag we'd silently reuse.
  if git rev-parse -q --verify "refs/tags/${tag}" >/dev/null \
    || [[ -n "$(git ls-remote --tags origin "refs/tags/${tag}" 2>/dev/null)" ]]; then
    echo "error: tag ${tag} already exists (local or remote)" >&2
    exit 1
  fi
  # Refuse a dirty tree so the archive and the release tag can't diverge.
  if [[ "$allow_dirty" -eq 0 ]] && ! git diff --quiet HEAD --; then
    echo "error: working tree has uncommitted changes (pass --allow-dirty to override)" >&2
    exit 1
  fi
  echo "Releasing ${tag} from $(git rev-parse --short HEAD) on branch $(git rev-parse --abbrev-ref HEAD)."
else
  echo "Dry-run audio archive build for ${tag}."
fi
echo "Audio source: $(find data/export/audio/lemma -name '*.mp3' | wc -l | tr -d ' ') mp3 files."

# --- build archive -----------------------------------------------------------
out="${repo_root}/dist/release"
mkdir -p "$out"
audio_archive="${out}/norsk-lemma-audio-google-${tag}.tar.gz"

# Lay audio at the archive root (audio/lemma/...) so the `path` field resolves,
# and bundle README.md + LICENSE + LICENSE-DATA.md + NOTICE alongside it.
echo "Building $(basename "$audio_archive") ..."
tar -czf "$audio_archive" \
  -C "$repo_root" README.md LICENSE LICENSE-DATA.md NOTICE \
  -C "$repo_root/data/export" audio

echo "Archive:"
du -h "$audio_archive"

if [[ "$dry_run" -eq 1 ]]; then
  echo "Dry-run complete: ${audio_archive}"
  exit 0
fi

# --- publish -----------------------------------------------------------------
# Let gh create the tag and release together so a failure leaves no dangling remote tag.
echo "Creating GitHub release ${tag} at $(git rev-parse --short HEAD) ..."
gh release create "$tag" "$audio_archive" \
  --target "$(git rev-parse HEAD)" \
  --title "$tag" \
  --generate-notes

echo "Done. Release ${tag} published with the audio archive attached."
