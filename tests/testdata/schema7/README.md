# Schema 7 evidence

`raw/` contains byte-for-byte copies from the read-only Ordbøkene freeze.
`raw/manifest.json` pins the original coordinates and SHA-256 hashes. These are
Norwegian source fixtures under the upstream terms recorded in the repository NOTICE.

`live/` contains server-rendered HTML captured with `curl -fLsS` from ordbokene.no.
Its manifest records the URL, UTC capture time, and SHA-256 hash of each response.
The HTML oracle distinguishes visually hidden accessibility text from displayed
Roman homographs. It does not claim full CSS or browser layout equivalence.

`input-summary.json` pins separate physical, standalone and placement populations.
`english-baseline.json` pins per-shard packet/English baseline hashes and protected
input bytes. Full per-occurrence baseline records stay outside the repository in
`/tmp/schema7-baseline-before/`.

`src/norsk_lexicon/resources/verification/contract-examples.json` contains the 24 unmodified examples from the approved
OpenAPI, including a self-contained local expression Article. These are contract
examples, not full exporter output. `readiness.json` pins candidate policy/profile,
schema and evidence hashes and lists release blockers. Its release_ready=false
and null dry_run_tarball explicitly record that this migration is incomplete.

Later captures 100583 and 57469 extend the initial 28-page set to 30. Their raw
counterparts and HTML hashes/dates are in the respective manifests. The former
has a populated REGISTERED expression row with no HTML inflection table. The
latter independently establishes literal `text` fallback for `usage.content: []`.

Phase A headword evidence is separate from the historical step 8 equality result.
`phase-a-english-equality.json` compares all original English using the recovered
step 9 store and lists the reviewed code changes. `phase-a-panel.json` records the
provider quota stop, zero accepted changes, counts and reported spend.
`phase-a-external-edits.json` audits concurrent deterministic label changes that
were not produced or committed by this session. Phase A is not complete.

The fixed-expression snapshot correction is recorded separately in
`snapshot-english-equality.json`, which proves all filled-store English and
protected bytes unchanged, and `snapshot-english-export.json`, which records the
full snapshot join audit, pending categories, preserved Norwegian and regression
checks. Current archive hashes and counts are in `phase-c-release.json`.

## Publication filtering

All evidence predating `publication-*` is historical and its counts are
pre-publication-filter. Historical JSON reports retain the original measurements
and reviewed/rejected records for readability. Active cleanup TSVs have had
excluded article rows pruned. Source and captured-page fixtures remain literal
historical evidence, not a pipeline article input. The sample coordinates and
occurrence totals embedded in reference-frame and qualifier policies are likewise
historical pre-filter evidence; runtime uses their translation rules, not their
sample populations. Policy bytes remain unchanged to preserve English dependencies.

The current publication proof and cleanup record supersede the earlier population
and equality totals. No historical archive or source fixture was rewritten.

The amended owner policy also excludes published `På vent` roots. The admission
counts, On-hold cleanup and final publication English proof describe the current
population. Earlier proofs are historical, including the interrupted local
publication-only baseline. No On-hold pending English is added. `publication-english-equality.json` is the final proof:
10,745 occurrences of 4,015 removed articles are pruned, 373,664 retained occurrences
are unchanged, 80 fingerprints are rebound (24 publication + 56 On-hold, text identical),
nothing is newly stale and no article is added.
