# Schema 7 implementation status

The owner-corrected headword contract is implemented in the exporter,
`export.schema.json`, `schema7.openapi.yaml` and `schema7.schema.json`.
Headword English exports ordered `senses[{meaning_id, translation}]` and optional
`literal`. Every present description is parenthesized at export. Null equivalent
values compose as description-only translations, resolving the earlier field
conflict without changing stored equivalents or panel versions.

Phase A item 2 is complete. This session wrote and ran the deterministic cleanup
script; the owner approved deleting 230 restated labels on 224 headwords as an
editorial correction. The script, 108 English shards and evidence TSV are committed
together. The historical `phase-a-external-edits.json` filename now identifies
this session's work correctly. The restatement panel scope is retained but unused.
Release blocks restated exported headword descriptions in publishing and dry-run
modes using the cleanup predicate.

Phase A item 3 is complete with 755 applied headwords and 25 retained flat
records rejected for evidence or label quality. Applied counts are 437 legacy,
160 overrides and 158 authored editorial words. Of the original 573 accepted
choices, review retained 564 and rejected nine without new model calls. Only the
203 technical failures were rerun, producing 200 panel acceptances and three
substantive rejections; review rejected nine more choices. All 780 jobs are accounted
for. The fixed authorized panel made 79 new calls at a cumulative reported cost of
$5.034561104 of the $25 cap. One judge JSON retry succeeded. New calls use
phase-a-batch-keys-2; historical choices retain phase-a-editorial-1 metadata.
The primary session reviewed 61 entries and rejected 18. Complete accepted/rejected
lists, prompt versions, receipts and reasons are linked from
[the Phase A report](schema7-phase-a-report.md).

The full fill comparison passes for 97,732 Articles and 384,409 occurrences.
All 383,629 occurrences outside the 780 selected headwords are exactly unchanged;
755 headwords change only as reviewed and all 25 rejections remain unchanged.
Newly stale is zero. Final store counts are generated 382,733, editorial 1,010,
legacy-unreviewed 657 and pending 9. Source revisions, existing packets and
dependencies match the post-cleanup baseline. See
`tests/testdata/schema7/phase-a-fill-english-equality.json`.

Phase B is implemented. The public exporter now replaces the v6 shape with the
closed v7 Article contract for source and editorial entries. It emits ordered
meaning elements, typed roles/pointers, reference anchors and code-point spans,
expression forms, unmerged source paradigms, lemma pronunciation, etymology,
local expression snapshots and paradigm-derived presentation tables. Curated
sense ordering lives under enrichments. Removed v6 fields are absent.

New producer policy lives in `src/norsk_lexicon/resources/policy/schema7_presentation.json`. It contains
125 complete labels with 142 source signatures, 14 colon-ending content exceptions,
the selected pointer frames and joins, two expression notation exceptions, and
29 compound-intro signatures for 28 raw templates. Every signature has a raw
fixture coordinate. This policy must never enter English packet construction.
`schema7_render_profile.json` records numbering, suffixes, separators and typography.
Release packaging selects and hashes both files in manifest.support_files. The
archive includes the selected schema, profile, policy, migration examples, counts
and source-provenance/slot-binding evidence. Schema and independent raw-fidelity
checks run before archive creation in dry-run and publishing modes.

Input and English baselines are pinned under `tests/testdata/schema7`. Captured live
HTML has capture times and SHA-256 hashes in `live/manifest.json`. The source census
finds 97,561 eligible Ordbøkene articles, matching v6 exactly. Placement comparisons
measure 10,233 deletion-compatible bodies and 309 residuals, differing from the
inherited design totals of 10,301 and 241. All local bodies must remain available.

## Verified parts

The new projection helpers live beside the public exporter as `schema7_inline.py`,
`schema7_meanings.py`, `schema7_policy.py` and `schema7_paradigms.py`. They preserve
ordered source structures, local placement bodies, raw target metadata,
typography, source analyses, expression expansions, and existing English joins.
Full Article projections are wired into the public exporter. Snapshot English joins
the standalone child's emitted Article at the same field address. Both Norwegian
text and segments must match, including reference targets and anchors. The join
copies all emitted English fields, including headword senses, status, reason,
reference spans and English segments. This also covers policy-translated compound
introductions. Missing or divergent fields remain pending. Child freshness checks
still use the standalone source revision, packet and decision metadata. No store
cells or Norwegian snapshot content change.

Before Phase A, the full English before/after comparison passed: 97,732 articles and 384,409
occurrences, including headwords suppressed on structural shells. Effective
English values, segments, spans, identities, revisions, packets, dependencies,
fingerprints and freshness match exactly. Counts remain generated 382,520,
editorial 786, legacy-unreviewed 1,094, pending 9; newly stale is zero. That earlier comparison left protected
parser, English, packet, existing policy and store bytes unchanged. See
`tests/testdata/schema7/english-equality.json` and the per-shard hashes in
`english-baseline.json`.

The independent raw renderer imports no production source modules, enforced by
an import-blocking subprocess test. Its candidate leaf comparison passes for
397,372 standalone and 33,706 snapshot Inline leaves. The audit includes 10,225
standalone expression lemmas, 10,704 local expression lemmas and 6,081 compound
targets. That earlier helper audit did not prove full Article properties or tables. The
Phase B full-Article oracle now checks ordered properties, references, lexical
Inline text/code-point spans, every source paradigm row and local snapshots;
captured-page tests independently cover table content and geometry. Consumer
page rendering remains a separate Flyt check.

Standalone role counts are content 152,372 / pointer 17,504 / context 3 / label
1,889. Snapshot counts are content 15,329 / pointer 272 / context 0 / label 1.
All pointer target/join counts pass. The mixed-relation line in article 7351 stays
content. The 30 captured live HTML pages include dated, hashed table and role
evidence. Article 57469 independently proves the empty `usage.content` literal
text fallback. Article 100583 has a populated REGISTERED expression paradigm but
no displayed table. No populated NON_STANDARD paradigm exists in the physical
freeze population; 10,120 populated REGISTERED paradigms were found.

Release now rejects unresolved multi-candidate Kelly keys before archive
collection in both publishing and dry-run modes. It writes a dated
`frequency-review.md`, even when `senses.csv` is missing. An explicit checked
`none` passes. `frequency_ambiguous` is no longer emitted or preserved. This
safeguard applies to the current exporter independently of the schema migration.

## Tables and evidence limits

All 30 captured live pages match the exported table headers and expanded body
rows, covering nouns, verbs, adjectives, other parts of speech, irregular forms
and multiple paradigms. Eighteen single-lemma captures additionally match exact
cell spans. Three multi-lemma captures merge lemma tables in live HTML; schema 7
requires lemma-indexed groups, whose expanded rows match those captures.
Source row bindings are recorded separately from render-rule tokens. Source
annotations, including added_norm and stress_vowel, are retained in provenance;
no unproven display transformation is inferred from those annotations.

There is no populated NON_STANDARD evidence. Such analyses remain in paradigms
but supply no presentation table. REGISTERED has captured populated evidence
with no displayed table and is similarly omitted from presentation. No soft-hyphen
positions are generated: existing source typography is retained, and capture
comparisons remove U+00AD only for that explicitly unsupported display behaviour.

## Remaining release blockers

Flyt import/API/card identity/scheduling checks require its own repository and
environment before switching releases. This work never touches the public
norsk-lemma repository. The 25 rejected fills remain documented editorial
follow-ups; no automatic retry or unjudged correction was applied.

The measured placement census remains 10,233 deletion-compatible bodies and 309
residuals versus the inherited 10,301/241 totals. Every local placement body is
retained; no standalone substitution is used to force the inherited totals.

## Phase C measured gates

All counts in this section before the admission paragraph below are historical,
pre-admission measurements. The current release contains 93,546 source Articles and
171 editorial Articles: 93,717 exported JSON files. Every file validates against
`schema7.schema.json` with zero failures and the independent raw oracle reports zero
unexplained residuals (both run inside `lexicon release --dry-run` and abort it on
failure). See `tests/testdata/schema7/phase-c-export-validation.json` for the
earlier, pre-admission validation.

Admission. Publication is ordbokene's published list (`article.json`, frozen with the
archive). The On-hold exclusion is a separate, explicit owner editorial policy; it is
not publication and `edit_state` never decides publication. Admitted articles are the
93,548 listed articles that are not On hold, plus inline `sub_article` bodies of
admitted parents, recursively (163 inline-only children kept, 35 inline children dropped because their parents are unpublished). 4,064 archive
articles outside the list are excluded as unpublished and 731 published On-hold
articles are excluded by policy (overlap 0). 93,546 of the 93,548 are exported;
136509 has no verified headword and 137134 has no October archive body. The English
proof (`publication-english-equality.json`) shows 10,745 occurrences of 4,015 removed
articles pruned, 373,664 retained occurrences unchanged, 80 fingerprints rebound with
identical English (24 publication, 56 On-hold: only the dependency hash of a link
target that left the lookup changed), 0 newly stale and 0 articles added. The release
gate rejects any exported article or reference target outside the admitted set; the
tarball was checked independently for 132,402 `article_id` references with none
pointing at an excluded article.

Standalone Explanation roles, including editorial Articles, are content 152,544,
pointer 17,504, context 3 and label 1,889. Snapshots add content 15,329, pointer
272, context 0 and label 1. There are 136,656 standalone headword senses and
10,687 snapshot senses. The stored flat-headword population is 25,
all retained rejections. The standalone exported whole-word sense count is
462, including the 437 accepted legacy headwords that correctly
use a null meaning_id because their source has no textual meanings. An exported
whole-word sense is therefore not by itself evidence of an unfinished fill.

The final full English proof permits exactly the 755 reviewed fills. It checks
all 97,732 Articles and 384,409 occurrences, with zero unintended differences and
zero newly stale. The 127 store shards changed only as intended. Existing source
and packet code is unchanged by this fill. The panel baseline and current-code
comparison baseline have identical physical shard bytes; the latter includes the
three historical code changes already reviewed in phase-bc-english-equality.json.
See `tests/testdata/schema7/phase-a-fill-english-equality.json`.

A separate check of the emitted files matches 374,090 public English occurrences,
including statuses, reasons, body segments and reference spans. All other baseline
cells are accounted for: 9,604 shared qualifier policy cells have no separate
public field, and 715 shell headwords are omitted by contract. Zero differences.
The verifier path, SHA-256 and negative control are recorded in
`tests/testdata/schema7/phase-c-export-english.json`.

Kelly passes with 6,000 entries, 5,992 matched keys, eight unmatched keys, 419
ambiguous keys resolved by checked decisions, 733 checked decisions overall and
zero unresolved ambiguous keys; 6,112 lemmas are ranked. See
`tests/testdata/schema7/phase-c-kelly.json`.

The final full suite passes: 1,291 tests, two skips. Ruff and format checks pass.
The dry-run release passes and publishes nothing. Archive coverage includes
empty translated Inline fields and local snapshots, which can carry pending
without a store occurrence. The full baseline comparison measures freshness for
the reviewed fills and all protected occurrences above.

## Productive-content admission

The owner removes every article that gives no productive information (the Ordbøkene
"yet to be defined" state, `article.no_content`) and the pointer-only article. The
rule sits at the same admission seam as publication and On hold
(`has_productive_content`). It removes 39 of the 93,548 admitted articles: 38 with no
explanation, example, compound list or sub-article (tunhus, grovslått, turnsal, totupp,
hovedmynt, celleprøve, feltuniform, femromsleilighet, femtiliter, fenadknoke,
alarmklokke and others) and femtiårig, whose only content is a "jf." pointer. No inline
child is dropped. Unlisted or file-less ids are untouched. The English store lost 45
cells of the removed articles; the Kelly selections and aliases referenced none of
them; 2 fingerprints rebound with identical English (the dependency hash of a removed
link target). The full before/after proof is
`tests/testdata/schema7/content-english-equality.json`: 93,678 retained articles,
373,618 unchanged occurrences, 39 articles and 46 occurrences removed, 0 articles
added, 0 newly stale, 0 unintended changes. The list of removed ids and the pruning
record are in `content-cleanup.json`.

## Sense label capitalization

Stored headword sense descriptions that began with a capital for no reason were
lowercased as an editorial correction through the store writer
(`scripts/schema7_clean_label_case.py`); there is no export-time rewriting. The
predicate (`norsk_lexicon.domain.english.label_case`) keeps a first-word capital
only with evidence: the word is capitalized at least as often as lowercase inside
sentences of the stored English (sentence starts and the label's own opener supply
no evidence), a recurring capitalized name pair, an acronym, internal capital,
first-person "I", a Latin family name, a hyphen or possessive form of a proper
word, a compass word before a proper word, or a reviewed name list for names with
no usable corpus evidence (Apple, Polish, demonyms, genera). The cleanup changed
16,115 labels on 13,981 headword cells and no authored
editorial words. 2,499 capitalized labels were kept: corpus 1,949,
corpus name pair 131, compass region 134, reviewed 115,
acronym 67, internal capital 41, hyphen/possessive compound
46, Latin family 9, "Church of" style names 6,
first person 1. Re-running the script changes nothing.

The release gate (publishing and dry-run) rejects any exported headword label that
starts uppercase without one of those reasons. English freshness is unchanged:
newly stale is zero, and only the corrected descriptions differ across all 97,732
Articles and 384,409 occurrences (`label-case-equality.json`). Corrected cells carry
editorial provenance, so snapshot editorial statuses rise from 163 to 1,615 while
pending stays 9,507. Evidence rows are in `label-case-cleanup.tsv`. The dry-run
tarball above was rebuilt after this correction with every gate passing.
Remaining known misses are a handful of lowercased multiword names (for example
"Eastern Norwegian" and "Slow Spanish" openers that read as adjective plus name).

Tarball: `/tmp/schema7-release/lexicon-2026.11.11/lexicon-2026.11.11.tar.gz`
(built with `--release-date 2026-11-11` so the documented path stays stable)

SHA-256: `585da4512224a40e20a480532c5fc956de5ef06576d5bc37fe1352d0e7d0988c`

Size: 94,946,463 bytes. All 93,687 archive members (93,507 lemma files, 171
editorial files, `manifest.json`, `frequency.json` and seven support files) match their
manifest checksums with zero failures, and repacking from the same manifest gives the
same SHA-256. Built from source revision `de40510b423ac1f854069227f4525e02613ee788`;
later commits only change documentation. Coverage: 93,678 articles, fields generated
383,254, editorial 18,665, legacy 18, pending 100,602. The previous tarball
(`8e4fbf80eb4094bdbbe0d43c6caf5b996d7d9b3c4447e8f78e9b49ac929a09d2`) is
superseded. See `tests/testdata/schema7/phase-c-release.json` and the scratchpad record
`schema7-dryrun.txt`. The release also reports `completeness` in the manifest.

## Complete words

The owner asked that every exported word be useful and complete. Measured on this build:

- Productive content: 39 articles removed (see above).
- Headword English: all 96,728 headword lemmas have it. 696 shell articles (meaning only
  through retained expressions) had stored English that the exporter suppressed by
  contract and the Phase A fill skipped on purpose ("structural shells intentionally omit
  headword English"), so they shipped with none. They remain exported next to
  `points_to` without headword English because the shell's word has no meaning of its own.
  The English lives on the sub-articles, which are exported entries. 676 were
  label (72) and all retry results. Newly stale 0 (`shell-fill-english-equality.json`:
  93,678 articles, 373,618 occurrences, 372,922 outside the selection equal).
- The whole-word slot used to hash pronunciation and recordings, so any enrichment run
  would have staled accepted English. It now ignores them; 676 decisions were rebound with
  identical English (`whole-word-rebind.json`).
- IPA: the main run only enriches `data/articles/` and refuses whole expressions, so editorial
  words (171), multiword headword lemmas (470) and fixed expressions (9,087) had none. The
  gap fill added token-joined entries for them. Every lemma now has IPA (106,286 of 106,286;
  the gate has no exception). The 10 lemmas with digits or slashes were spoken as
  words ("17. mai" as "syttende mai", "tonem 1" as "tonem en", "ermet/bakhånd" as
  "ermet"; hyphenated compounds per part).
- Homograph fix: a word with no matching part of speech took the first NB Uttale row, often
  a noun or a name (en as the noun "eːən", i as the letter name, hos as "huːs"). It now takes
  closed-class rows first, then open class, then proper names. Refilling the token-joined
  entries changed 2,415 expression entries (74 distinct tokens, 2,634 token occurrences;
  i 1,246, med 410, en 383, om 132, ned 100, under 82). A forced re-run of the main
  headword enrichment would change 101 stored word-form IPAs (64 base forms) that took the
  POS-miss fallback; none with a matched part of speech. Those stored headword IPAs are
  left as they are.
- Audio: the last run used an older export and skipped affixes, single letters, digit and
  slash strings and every expression. 12,241 lemmas lacked a recording: 9,087 expressions,
  1,729 words new in the October archive, 784 affix/letter/digit lemmas, 470 multiword
  lemmas and the 171 editorial words. `lexicon audio-gaps` synthesized 12,040 distinct MP3s
  (153,763 characters, estimated $4.61 at $30 per million), 83,243,328 bytes, locally only.
  The upload manifest of new clips is `data/export/audio/upload-manifest-google-nb-NO-Chirp3-HD-Aoede.json`.
- The release refuses any incomplete word, IPA included (`validate_completeness`, publish and dry-run).

To reproduce the dry-run (never publish):

```sh
uv run lexicon release --dry-run \
  --articles-dir /dev/shm/lexicon-rel/articles \
  --lemma-dir /tmp/schema7-export/lemma --store data/english \
  --meanings data/vendor/kelly/senses.csv \
  --output-dir /tmp/schema7-release --workers 8
```

During the earlier implementation, an initial full test run escaped a Pi transport
stub into configured Claude roles
in two existing qualifier tests. Both attempts failed with provider quota errors
and zero reported API cost. The fixture now isolates both role loaders, and the
test suite blocks live harness subprocesses before process creation. No manual
translation generation command was run and no store changes were accepted.

## Reproduction

Full English records from this historical run were written to `/tmp/schema7-baseline-before`
and `/tmp/schema7-baseline-after`. The snapshot generation script has since been removed.
The post-cleanup baseline is `/tmp/schema7-post-cleanup-before`; final Phase B/C
comparison uses `/tmp/schema7-post-cleanup-after-b`. The verification command is:

```sh
uv run python scripts/schema7_verify_export.py \
  --articles /dev/shm/lexicon-rel/articles --export /tmp/schema7-export \
  --output /tmp/schema7-export-validation-final.json --workers 8
```


## Filled-store verification

The fill baseline is `/tmp/schema7-filled-after`. Its comparison baseline is
`/tmp/schema7-post-cleanup-after-b`, whose 129 physical data shards exactly match
the panel baseline. The comparison protects all English outside the accepted fills:

```sh
uv run python scripts/schema7_verify_phase_a_fill.py \
  --before /tmp/schema7-post-cleanup-after-b \
  --after /tmp/schema7-filled-after \
  --output tests/testdata/schema7/phase-a-fill-english-equality.json
```

The earlier English equality files remain historical evidence for their respective
phases. The fill evidence is the current proof for the changed store. Every authored
editorial source edit adds only a definition sense field; body translations and
occurrence revisions are unchanged.

## Snapshot English verification

The corrected export retains all 10,704 placements. Across snapshot status fields,
there are 34,740 generated, 163 editorial and 9,507 pending. Among the 33,706
Inline text fields, counts are 24,233 generated, one editorial and 9,472 pending.
Excluding empty text gives the bug's comparison basis: 24,233 generated, one
editorial and 422 pending, versus 362 generated and 24,294 pending before the fix.

The remaining pending fields are fully categorized:

| Scope | Divergent Norwegian text/segments or references | Child itself pending | No child field at the same path | Total pending |
| --- | ---: | ---: | ---: | ---: |
| Nonempty Inline text | 256 | 0 | 166 | 422 |
| Empty Inline text | 0 | 8,951 | 99 | 9,050 |
| Lemma/headword fields | 35 | 0 | 0 | 35 |
| All snapshot fields | 291 | 8,951 | 265 | 9,507 |

There are no missing child Articles or unexplained pending categories. Every
matched field copies standalone English exactly. The audit reports zero join
failures, zero standalone changes and zero changes to snapshot Norwegian across
all 97,732 exported Articles. See
`tests/testdata/schema7/snapshot-english-export.json`. The rebuilt article 24627
snapshot of 102921 now emits "at the workplace, at work" with generated status
for "på arbeidsplassen".

The snapshot audit compares every translated field against the emitted standalone
child at the same address or a unique source-identical field of the same kind
elsewhere in that child. It checks Norwegian text, segments and reference
metadata before comparing English, including headwords, reasons, segments and
reference spans. A pre-export capture protects complete standalone output and all
snapshot Norwegian. The capture for this correction is
`/tmp/schema7-snapshot-protected-before.json`.

```sh
uv run python scripts/schema7_verify_snapshot_english.py \
  --export /tmp/schema7-export \
  --compare /tmp/schema7-snapshot-protected-before.json \
  --output tests/testdata/schema7/snapshot-english-export.json
```

The verifier's negative controls reject wrong English, classify divergent
Norwegian and detect a Norwegian mutation in the protected article digest.
Nonempty Inline counts use the same basis as the reported bug. The evidence also
reports empty fields and totals including lemma/headword statuses.
