# Running the pipeline

How to install the pipeline, rebuild the dataset, and publish releases. To use the
data, see the [README](../README.md) and the [schema reference](schema.md).

## How the pipeline works

The article cache holds Ordbøkene Norwegian and its publication list in
`data/articles/.published-list`. For older caches with the list beside the
directory, `fetch` prints the command to move it into the cache. Fetch stages the
archive and list together; the next fetch restores the previous cache if interrupted
during the swap.

`data/source.json` pins the snapshot: the SHA-256 and size of the Ordbøkene archive and
of its published list, the UTC date `fetched` that says which day's Ordbøkene it is,
plus the release tag that holds both once one exists. The pin does not follow upstream:
a release is built from the pinned day's Ordbøkene, not today's. With a pin and a
`release_tag`, `fetch` tries anonymous HTTPS against `release_download` first (supporting
public `Chalvin96/norsk-lemma` releases with no login), falling back to `gh release download`
only when HTTPS cannot reach a private release. Any checksum mismatch fails closed
immediately with no fallback, and live Ordbøkene upstream refresh is reserved exclusively
for `fetch --update-pin`. It leaves the verified archive and a `.source-sha256`
marker in the cache. Export and release refuse a cache whose marker does not match the
pin (`fetch --force` refetches), and release attaches the archive and list as
`ordbokene-bm-article.tar.gz` and `ordbokene-bm-article.json`. `fetch --update-pin`
downloads the current Ordbøkene snapshot and records it, with today's date, as the new pin; it is the only
way the pin moves. After the first release that carries a new pin, set `release_tag` in
`data/source.json` to that release so fetch keeps working once Ordbøkene publishes a newer
archive. Without `data/source.json`, fetch and export behave as before.

`data/english/` holds English keyed by
occurrence. The editorial layer in `data/editorial/` is never touched by an
Ordbøkene refresh. It holds words Ordbøkene lacks in `data/editorial/words/` and
chosen definition orders in `data/editorial/definition-order.csv`. The article cache
holds Ordbøkene's files exactly as fetched; `pronounce` and `pronounce-gaps` never change
them. Pronunciation lives in `data/pronunciation/` beside the cache: 128 JSONL shards
(by article ID modulo 128) of `[article_id, json_pointer, form, pronunciation]` rows,
tracked in git. Every reader of the cache applies the rows, and a row applies only while
the article still has the same word form or lemma at that place, so an upstream edit
drops the stale pronunciation until the next `pronounce` run. Export attaches audio from the voice manifest and builds
schema v7 JSON. Frequency ranks are applied after export.

```mermaid
flowchart LR
    source[Ordbøkene article archive] --> fetch[fetch]
    fetch --> articles[data/articles]
    store[data/english] --> export
    articles --> enrich[pronounce]
    enrich --> articles
    articles --> generate[generate]
    generate --> store
    articles --> export[export]
    export --> lemma[data/export/lemma]
    lemma --> frequency[frequency]
    frequency --> lemma
    articles --> gaps[audio-gaps]
    gaps --> manifest[Voice manifest and MP3s]
    cache[Optional release cache] --> import[import-cache]
    import --> manifest
    manifest --> export
    lemma --> audio[audio]
    audio --> manifest
```

| Command | Role |
| --- | --- |
| `fetch` | Download the Bokmål archive when the article directory is empty. |
| `pronounce` | Add IPA and pitch accent from NB Uttale, its additions, then `nb-g2p`. |
| `generate` | Generate English for selected occurrences through the translation panel. |
| `pronounce-gaps` | Fill missing lemma IPA from individual tokens. |
| `import-cache` | Import audio metadata from a release archive into the voice manifest. |
| `audio-gaps` | Synthesize missing recordings from articles and editorial sources. |
| `export` | Build schema v7 JSON from the articles and the English store. |
| `frequency` | Write `frequency_rank` onto exported lemmas from the ranked list. |
| `audio` | Generate lemma MP3s for an existing export. |
| `upload-audio` | Upload MP3s to S3-compatible storage. |
| `release` | Build a full export, frequency annotations, archive and manifest; verify README quickstart; publish and sync public `Chalvin96/norsk-lemma` unless `--dry-run`. |
| `check-data` | Validate all 128 English shards, editorial word schemas, source pin, and stray files in `data/english/`. |
| `build` | Run fetch → pronounce → export with the existing English store. |
| `editorial-report` | Report stale editorial selections and overlapping words. |

Proof and policy commands include `verify-faithful-export`,
`verify-grouped-english`, `qualifiers` and `reference-frames`. See
[the article model](article-model.md#export-proof) and
[generation](generation.md#qualifier-approval).

## Install

Run commands from the repository root. You need Python 3.12+ and
[uv](https://docs.astral.sh/uv/). The shell examples use Bash.

```bash
uv sync
uv run lexicon --help
```

`lexicon <command> --help` lists each stage's flags. The command is also available
as `lexicon` when the virtual environment is active.

Before running `pronounce` or `build`, download and extract both NB Uttale packages
as described below. `--leksika` and `--newwords` select other paths. The `nb-g2p`
dependency supplies the model fallback; its native runtime must work on the
enrichment machine.

### Required pronunciation files

#### 1. NB Uttale tillegg (supplementary package)

Contains about 25,500 words added in 2022 that the main leksika lacks, plus
`conversion.py`, the NoFAbet to IPA rules ported into the enrichment code. This is
the secondary source; leksika is primary.

**Download:**
```
https://www.nb.no/sbfil/uttaleleksikon/nb_uttale_tillegg.zip
```

**Extract into `data/`.** The zip extracts directly into a `nb_uttale_tillegg/` directory:
```bash
cd data && unzip nb_uttale_tillegg.zip
```

Expected layout after extraction:
```
data/
└── nb_uttale_tillegg/
    ├── nor030224NST_utf8.pron    ← 784k entries, UTF-8, 51-field semicolon CSV
    ├── newwords_2022.csv         ← 25.5k extra entries in NoFAbet format
    ├── conversion.py             ← NoFAbet conversion rules
    ├── rules_v1.py
    └── exemptions_v1.py
```

#### 2. NB Uttale main lexica

Provides East/West/Trønder/North/Southwest dialect transcriptions.
`e_written_pronunciation_lexicon.csv` (East Norwegian) is the primary source.

**Download:**
```
https://www.nb.no/sbfil/uttaleleksikon/nb_uttale_leksika.zip
```

**Extract into `data/`:**
```bash
cd data && unzip nb_uttale_leksika.zip
```

Expected layout after extraction:
```
data/
└── nb_uttale_leksika/
    ├── e_written_pronunciation_lexicon.csv   ← East Norwegian written (primary)
    ├── e_spoken_pronunciation_lexicon.csv
    ├── w_written_pronunciation_lexicon.csv   ← West Norwegian
    ├── sw_written_pronunciation_lexicon.csv  ← Southwest Norwegian
    ├── n_written_pronunciation_lexicon.csv   ← North Norwegian
    └── t_written_pronunciation_lexicon.csv   ← Trønder
```

### Generate English

```bash
uv run lexicon fetch
uv run lexicon pronounce
uv run lexicon generate --article-ids-file selected-ids.json --dry-run
uv run lexicon generate --article-ids-file selected-ids.json
uv run lexicon export
uv run lexicon frequency
```

`selected-ids.json` is a JSON array of positive article IDs. Authenticate each
harness in `roles.json` first. [Generation](generation.md) covers roles,
models, overrides, the judge, retries and spend caps. Dry-run `calls_per_role.A`
and `.B` count new initial requests; `replayed_calls_per_role` counts matching
journaled requests separately. `retry_calls_per_role_max` bounds validation
retries, and judge `up_to` includes them. Transport retries are outside these counts.

### Rebuild from the English store

```bash
uv run --offline lexicon export
uv run --offline lexicon frequency
```

Export reads English only from `data/english/` and attaches audio from the voice
manifest. Frequency is computed after export. A full export removes numeric files for
absent, on-hold or lemma-less articles. `--limit` and `--dry-run` keep unvisited
files. Identical payloads are not rewritten unless `--force` is set.

### Add an editorial word

Follow [Editorial words](editorial-words.md#add-a-word), then run:

```bash
uv run lexicon export --dry-run
uv run lexicon export
uv run lexicon frequency --dry-run
uv run lexicon frequency
```

### Order an article's definitions

Add a row to `data/editorial/definition-order.csv`. The format and validation rules
are in [the schema](schema.md#curated-definition-order).

### After an Ordbøkene refresh

```bash
uv run lexicon editorial-report
```

The read-only report prints JSON with four lists:

- `editorial_words_in_ordbokene`: Editorial words whose exact spelling and POS now
  also exist in an Ordbøkene export, with the matching `article_id:lemma_id`.
- `missing_entry_ids`: `ranks.csv` rows absent from the exports.
- `definition_order_problems`: `definition-order.csv` rows whose article is missing
  from the cache or whose definition IDs are gone.
- `missing_alias_targets`: `aliases.csv` rows whose targets are no longer exported.

Nothing changes automatically. Decide per finding whether to retire the Editorial
word and move its rank, keep it, or edit the row.

### Pronunciation and frequency

```bash
uv run lexicon pronounce
uv run lexicon export
uv run lexicon frequency --dry-run
uv run lexicon frequency
```

[The pronunciation pipeline](pronunciation-pipeline.md) explains lookup order,
fallback and workers. The ranked list is described in
[frequency ranks](frequency.md). Run `frequency` after every export and after
changing the list.

### Rebuild audio from scratch or a release cache

After fetching and pronouncing articles, fill missing IPA and preview the audio work:

```bash
uv run lexicon pronounce-gaps
uv run --group audio lexicon audio-gaps --dry-run
```

Optionally import audio metadata from a release archive before synthesizing missing
recordings. The default source is the latest release of the repository configured
as origin and requires a `GITHUB_TOKEN` with access to that repository. Pass a
local archive path or HTTPS archive URL to use another source. Preview imports with
`import-cache --dry-run`. Use `--audio-dir` to select the destination. Import
merges metadata into the voice manifest without
downloading MP3s; recordings with a URL and checksum can be reused.

```bash
export GITHUB_TOKEN=your_token
uv run lexicon import-cache
uv run --group audio lexicon audio-gaps --confirm-cost
uv run lexicon export
uv run lexicon frequency
```

Configure TTS credentials and review the cost before synthesis. Neither
`pronounce-gaps` nor `audio-gaps` uploads audio. Release checks exported content,
English, IPA and recordings for completeness.

### Generate and restore audio metadata

Install the audio dependency group and configure Google Application Default
Credentials, for example with a service-account file:

```bash
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json
uv run --group audio lexicon audio --dry-run
uv run --group audio lexicon audio --limit 20
```

The default voice is `nb-NO-Chirp3-HD-Aoede`. Unbounded synthesis requires
`--confirm-cost`:

```bash
uv run --group audio lexicon audio --confirm-cost
uv run lexicon export
uv run lexicon frequency
```

The estimate uses `--price-per-million-chars`, default 30 USD; it is not a billing
quote. MP3s go to `data/export/audio/lemma/google/{voice}/`, and the voice manifest
`data/export/audio/manifest-google-{voice}/` records locations and SHA-256 checksums.
It is a `header.json` plus 128 sorted JSONL shards (`00.jsonl` … `7f.jsonl`, keyed by a
hash of the recording path), and git tracks it so export needs no token or network. A
legacy single `manifest-google-{voice}.json` is still read when the folder is absent;
the next write converts it. Export
attaches a uniquely matching manifest recording to each lemma. `audio-gaps`
preserves existing lemma and article associations, including associations to
multiple recordings; ambiguous matches do not attach a clip.

To refresh metadata in the existing manifest without synthesis, preview with
`audio --enrich-only --dry-run`, then run:

```bash
uv run --group audio lexicon audio --enrich-only
uv run lexicon export
uv run lexicon frequency
```

Keep the MP3s and manifest together. Each synthesis run merges
completed jobs with valid entries from the existing manifest. Missing, empty or
checksum-invalid files are regenerated. Audio synthesis defaults to eight
concurrent TTS requests.

## Configuration and reruns

Defaults live in [settings.py](../src/norsk_lexicon/workspace/settings.py).

| Setting | Default or requirement |
| --- | --- |
| Generation roles | Packaged `src/norsk_lexicon/resources/roles.json`; see [generation](generation.md#roles-and-harnesses). |
| Input and output roots | `--articles-dir`, `--lemma-dir`; generation accepts `--store`; audio accepts `--audio-dir`. |
| Editorial inputs | `--editorial-words-dir`, `--editorial-export-dir` (default `editorial/` beside `--lemma-dir`), `--definition-order-csv`, `--aliases-path`. |
| Workers | `pronounce`, `export` and `audio --enrich-only` default to `os.cpu_count()`; `generate` defaults to 6. |
| Object storage | `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`; optional `S3_REGION` and `S3_OBJECT_ACL`. Audio upload loads the root `.env`. |

Each stage skips finished work. Pronunciation skips enriched articles, export skips
unchanged payloads, audio skips existing MP3s and generation selects only occurrences
without English (add `--regenerate-stale` to also replace stale English).

`--force` is stage-specific. `fetch --force` clears cached article JSON, including
local enrichments. `build --force` passes force to fetch, so use `export` to
refresh an export.

Dry runs for `fetch`, `generate` and `build` download nothing and inspect local
data only, so an empty cache cannot give a full estimate. The export dry-run count
is source articles, not files that would be written. Limit semantics differ by
command.

## Audio hosting and releases

The uploader reads the manifest, resolves MP3s under `data/export/{path}` and
uploads missing objects:

```bash
uv run --group audio lexicon upload-audio --dry-run
uv run --group audio lexicon upload-audio
```

`--manifest` selects another voice's manifest. The public base URL is
`K_AUDIO_BASE_URL` in [audio.py](../src/norsk_lexicon/domain/source/audio.py), not the
S3 endpoint. Public playback requires public-read objects. The dry run checks local
files only.

Build a full dictionary snapshot of all exportable articles and Editorial words:

```bash
uv run lexicon release --dry-run
uv run python scripts/sync_readme_counts.py --write \
  --from-manifest dist/release/lexicon-YYYY.MM.DD/manifest.json
# After reviewing the artifacts and committing the updated README and metadata:
uv run lexicon release
```

The public export check runs before anything is published. If the public half fails
after the private release exists, finish it from the same artifacts:

```bash
uv run lexicon release --resume-public lexicon-YYYY.MM.DD
```

`release` runs export, then frequency annotation. Its `--dry-run` writes the
complete local export and release artifacts but creates no tag or release. Release
copies the export to a private snapshot and validates, hashes and archives that
same snapshot. The archive bundles `LICENSE`, `LICENSE-DATA.md` and `NOTICE`, and the
same files are attached beside the source assets. Release requires the voice manifest and makes no model or audio calls. `--articles-dir`, `--store`, `--lemma-dir`,
`--editorial-export-dir`, `--audio-dir` and `--ranks-csv` select inputs and outputs.
Artifacts go to `dist/release/lexicon-YYYY.MM.DD/`, named by the UTC date. If a
date tag already exists, the release uses the first available counter suffix
such as `lexicon-YYYY.MM.DD.1`. Published tags and assets are immutable.

| File | Contents |
| --- | --- |
| `lexicon-YYYY.MM.DD.tar.gz` | Full schema v7 `lemma/` and `editorial/`, `frequency.json`, verification files, `LICENSE`, `LICENSE-DATA.md` and `NOTICE`. CC BY 4.0. |
| `manifest.json` | SHA-256 of every article after frequency annotation and of every support file, the source commit and coverage counts. |
| `frequency.json` | Rank counts. The ranks are in the article files. |
| `notes.md` | Coverage used in the GitHub release notes. |

Coverage counts exported fields by translation status: generated, editorial,
and pending. Article categories overlap. Each release is a full snapshot. Publishing needs
a clean worktree and authenticated `gh`, and tags the source commit. Existing tags
fail rather than being replaced. `scripts/release.sh` builds the separate audio
archives.

`data/export/` is ignored local output. Git tracks the English shards, not exports
or audit records.

## Validation

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -q
uv run lexicon check-data
uv run python scripts/sync_readme_counts.py --check
uv run python scripts/smoke_test_wheel.py
scripts/sync_public_mirror --check HEAD
```

CI runs these gates across Python 3.12 and 3.14, failing on any unexpected pytest skip.
Publishing (`lexicon release`) runs the README quickstart smoke test against the built
tarball, publishes the private `Chalvin96/norsk-lexicon` release, and syncs both the
clean code tree and matching release assets to public `Chalvin96/norsk-lemma`.
