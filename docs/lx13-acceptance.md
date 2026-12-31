# LX-13 real-data acceptance

Offline run against `release-a/lexicon-2026.11.12.tar.gz` and `lexicon-pr0/freeze`, with all generated files and scripts under `/hdd/relocated/lexicon-sim/rebuild/`. Neither input was modified. The worktree was at `c083578ec21`.

## Full release audio lookup

```sh
uv run --no-sync lexicon import-cache /hdd/relocated/lexicon-sim/release-a/lexicon-2026.11.12.tar.gz --audio-dir /hdd/relocated/lexicon-sim/rebuild/audio
uv run --no-sync python /hdd/relocated/lexicon-sim/rebuild/measure.py
```

Import added 102,394 files, with 0 conflicts. The measurement removes each release lemma's audio and calls export's `index_audio` and `attach_audio` using its existing pronunciation. Article lemmas: 106,089 same, 0 different, 26 none. Editorial lemmas: 171 same, 0 different, 0 none. The 26 misses (article ID: lemma) are:

- 106599: 17. mai-feiring; 120345: kst.; 127025: rykkevis; 131073: 17. mai-sløyfe; 132772: tonem 1; 132773: tonem 2; 134445: v; 136424: poppis; 136813: ha en trumf i ermet/bakhånd; 136945: 17. mai.
- 18781: 1. mai-demonstrasjon; 18782: 1. mai-tog; 18845: g.; 19811: igjennom; 19849: gjennomse; 41017: nordafra and nordenfra; 44839: Pf and Pfg; 45855: p.p.
- 59057: syne; 59181: 17. mai-tale; 59182: 17. mai-tog; 66434: vann; 68322: vilkårsdom; 68325: vilkårsrefleks.

Full input and result details, including expected and actual audio, are in `rebuild/lookup-results.json`.

## 500 source articles

`prepare.py` selects the first 500 eligible published article IDs in numeric order (1–608) present in both freeze and release, copies them and their publication list, and restores pronunciation with the since-retired roundtrip helper from the frozen export. NB Uttale resources were absent. The subset also exports 58 embedded articles. It uses the repository English store, editorial words, Kelly list and definition order; aliases and Kelly sense choices are filtered to available identities. The full sense file fails validation against this partial export. Only 93 checked sense rows remain; subset frequency is not a full-release frequency proof.

```sh
uv run --no-sync python /hdd/relocated/lexicon-sim/rebuild/prepare.py
# Copy the imported audio manifest into rebuild/cached/audio.
uv run --no-sync lexicon export --articles-dir "$RUN/articles" --lemma-dir "$RUN/lemma" --aliases-path /hdd/relocated/lexicon-sim/rebuild/aliases.csv --workers 2
uv run --no-sync lexicon frequency --lemma-dir "$RUN/lemma" --meanings /hdd/relocated/lexicon-sim/rebuild/senses.csv --report "$RUN/frequency.json"
uv run --no-sync python /hdd/relocated/lexicon-sim/rebuild/diff.py
```

`RUN` was each of `/hdd/relocated/lexicon-sim/rebuild/cached` and `/hdd/relocated/lexicon-sim/rebuild/scratch`. For scratch, the real `audio-gaps` CLI was invoked through `fake_cli.py` while export was loading its English store and completed before export loaded the manifest, with `--articles-dir "$RUN/articles" --audio-dir "$RUN/audio" --confirm-cost --workers 2`. It synthesized 735 distinct fake clips for 759 lemmas. The real `audio` CLI with the same fake client, directories and `--confirm-cost` was also run after export: 0 additional clips; a repeat of export's audio lookup confirmed no exported audio changed. Frequency matched 125 of 6,000 Kelly keys in each run, with 0 ambiguous keys.

Compared structurally with the release's 500 corresponding lemma files, cached has 182 identical and 318 different; scratch has 0 identical and 500 different. Every scratch file matches its cached counterpart after removing lemma audio. Scratch audio has fake checksums and local generated paths instead of release URLs and historical filenames. Cached audio is absent on 15 lemmas in 14 files: the older frozen export lacks the expression pronunciations present in the release, so the exact lookup correctly misses. The other differences are in definition/etymology links, inline snapshots and English translation fields. The subset excludes referenced articles, so export drops links; the current store also produces stale or unavailable English in affected content. These field-level categories have not been individually traced for every occurrence. No frequency-rank differences appeared in these 500 files. Detailed per-file field paths are in `rebuild/cached-diff.json` and `rebuild/scratch-diff.json`. This subset is not a full from-scratch release validation, and fake bytes do not validate real speech.

Validation: `uv run --no-sync pytest -q -p no:cacheprovider` passed (1,400 passed, 2 skipped); `uv run --no-sync ruff check .` and `uv run --no-sync ruff format --check .` passed.
