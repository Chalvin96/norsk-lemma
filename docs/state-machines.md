# `norsk-lexicon` state machines and unenforced invariants

Audit of the `norsk-lexicon` repository at `main` = `8c09fd37629`. Read-only: no tracked file,
`data/` path, network or provider was touched. All paths below are relative to
`src/norsk_lexicon/` unless they start with `scripts/`, `tests/` or `docs/`.

Reproductions were throwaway scripts (`repro_lx*.py`) outside the repository; each fix replaces its script with a regression test named in the Status table. Each was run from the repository root with:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD \
  uv run --no-sync python <repro-dir>/<script>.py
```

They call the real code with temp directories and patched transports. Where a finding depends on
timing, the script forces the interleaving with an event or injects the interruption at one named
line; the finding says so. `git status --short` after all runs still shows only `?? node_modules/`.

Severity: critical = data loss or a corrupt or wrong published release; high = wrong published
content or a run that cannot complete; medium = recoverable bad state needing manual repair;
low = cosmetic or cost.

---

## 1. State machines

### SM1. Generation job (one audit record per job hash)

A job is one batch of packets for one task (`body` or `headword`). Its identity is
`_build_job_hash` (`workflow/run.py:339-353`): task, packet JSON, slot hashes, the three role
identities, `grade_all`, `max_chars`, the task policy version, schema and request-format
versions, and the prompt text. Store state is not part of it.

| State | Evidence on disk |
| --- | --- |
| Absent | no `generated/audit/<job>.json` |
| Calls in flight | some `generated/calls/<role>-<id>.json`, no audit record |
| Saved, not merged | audit record written, store shards not yet updated |
| Complete | audit record with no `retryable` row; store merged |
| Complete with retryable rows | audit record with `retryable: true` rows |
| Skipped | no slot of the batch needs translation; nothing written |

| From | Event | To | Code |
| --- | --- | --- | --- |
| Absent | all slots current in the store snapshot | Skipped | `workflow/run.py:95-102` |
| Absent | translator and judge calls succeed or fail validation | Saved, not merged | `workflow/run.py:103-109` |
| Absent / Calls in flight | transport error, quota, spend cap, Ctrl+C | Calls in flight (successful calls stay journaled) | `workflow/replay.py:183-195` |
| Calls in flight | rerun, same roles | replays saved calls, continues | `workflow/replay.py:174-178` |
| Saved, not merged | same process continues | Complete | `workflow/run.py:110` |
| Saved, not merged | kill, then rerun | Complete, by replay of the record | `workflow/run.py:73-93` |
| Complete | rerun, same job hash | Complete; merges only ids the store snapshot still needs, taking the latest record per id | `workflow/run.py:73-93`, `workspace/decisions.py:56-80` |
| Complete with retryable rows | rerun | regenerates only those rows | `workflow/run.py:94`, `workflow/candidates.py:69-93` |

| Invariant | Status | Evidence |
| --- | --- | --- |
| One generate run per store at a time | Enforced | `flock` on `<store>/generated/generate.lock`, `workspace/journal.py:18-26` |
| A paid call is never repeated for the same request | Enforced after journaling | Call files are keyed by request digest; an interruption after the provider responds but before the journal write can repeat a paid call. |
| Kill between audit save and store merge loses nothing | Enforced | replay branch re-merges; both writes are atomic renames |
| A resumed run does not overwrite store edits | Enforced since #123 | `ids` filter, `workflow/run.py:81-91` |
| Every slot that `is_translation_needed` reports is either generated or replayed to a current decision | Enforced | **Fixed (LX-5).** Recovery checks the latest audit decision per slot across panel configurations against current requirements, merges it only where needed, and generates missing or stale slots; test: `test_replay_recovers_newer_panel_decision_after_audit_save`, `test_completed_job_regenerates_only_slots_with_stale_policy` |
| The dry-run plan equals what the run will do | Enforced | **Fixed (LX-5).** Initial translator counts exclude matching journaled requests, replayed calls are reported separately, and judge calls use an `up_to` bound including validation retries. Additional translator validation retries have separate bounds; test: `test_dry_run_counts_new_and_replayed_translator_calls` |
| `retryable` rows exist only after a transport error | Unenforced, state unreachable | `Reply.transport_error` is set only at `workflow/replay.py:220` on the failure path, which raises at `:195`; `candidates.py:46` and `judgment.py:37` never see it. "Complete with retryable rows" can only come from old journals |
| Sequence numbers increase only for newly generated slot decisions | Enforced | **Fixed (LX-5).** Partial completion retains each untouched decision's sequence, so recovery cannot promote an older panel value; test: `test_partial_completion_does_not_promote_untouched_decisions` |

### SM2. Model call and transport retry

| State | Meaning |
| --- | --- |
| New | no call file for this request digest |
| Attempting | `adapter.request` running inside a provider slot |
| Backoff (rate limit) | 10 s doubling to 120 s, jitter 0.5-1.0, up to `rate_limit_retries` (default 5) |
| Backoff (transport) | 1, 2, 4 s, up to `retries` (default 2) |
| Saved | `calls/<name>-<digest>.json` |
| Failed | `errors/<name>-<digest>.json`, run stopped |

| From | Event | To | Code |
| --- | --- | --- | --- |
| New | call file exists and request hash matches | Saved (replay, billing refresh) | `workflow/replay.py:174-178`, `:158-171` |
| New | run already stopped | raises the stored stop error, no file | `workflow/replay.py:179-181` |
| Attempting | reply parsed | Saved, cost recorded | `workflow/replay.py:196-200` |
| Attempting | `provider_rate_limit` and retries left | Backoff (rate limit) | `workflow/replay.py:74-95` |
| Attempting | other `TranslatorError` (timeout, exit, invalid JSON, auth-file, workdir) and retries left | Backoff (transport) | same |
| Attempting | `provider_quota`, `provider_auth`, `spend_cap` | Failed, no retry | `clients/llm/base.py:80`, `workflow/replay.py:78` |
| Backoff | retries exhausted | Failed | `workflow/replay.py:78-79`, `:190-195` |

Error classification (`clients/llm/provider_errors.py:74-82`): auth wins over quota, quota over rate
limit, anything else is `<harness>_error`. Timeouts are `cli_timeout` (`clients/llm/base.py:52-68`),
default 600 s per attempt.

| Invariant | Status | Evidence |
| --- | --- | --- |
| Quota and auth failures never become dictionary decisions | Enforced | failure path raises before any audit write |
| A failed call stops the whole run | Enforced | `control.stop`, `workflow/replay.py:193-195` |
| A saved call is a valid dictionary answer | Unenforced by design | content is validated after the journal write; an invalid reply replays forever under the same roles and ends as a `pending` decision. Documented remedy: rerun with another judge |
| Credentials refreshed by a harness child persist | Best effort for coordinated lexicon calls | LX-9: copy-in and conditional atomic write-back hold the credential file lock; write-back failures are logged |
| pi working directory stays empty | Enforced, fails closed | `clients/llm/pi/transport.py:69-80` raises `pi_workdir`, which is retried as a transport error |
| Ctrl+C stops queued paid work | Enforced for audio and generate; violated for Phase A | Audio and generate bound submission; Phase A queues all batches and waits for them on interruption (LX-12). Running calls can finish. |

### SM3. Run control (per generate or Phase A process)

States: Running, Stopped(error). Transitions: `stop` on the first failed call or on the spend cap
(`workflow/control.py:64-67`, `:69-95`); `finish` stops when OpenRouter costs are still unknown
(`:97-105`). Stopped is terminal. Enforced: workers check before each call and while waiting for a
provider slot (`:45-62`). The cap counts only receipts whose provider is `openrouter` (`:70-71`);
with the default roles ordinary generation counts no call, which the `--spend-cap`
help text states. Phase A counts every provider’s reported cost, including Claude
`total_cost_usd`, and restores that spend from saved receipts on resume.

### SM4. Store cell (one occurrence)

| State | Stored as |
| --- | --- |
| Missing | no row |
| Editorial | `editorial`, text, no fingerprint |
| Current | `generated`, text, fingerprint equals the slot's |
| Stale | same row, fingerprint differs from the current slot |
| Pending | null text with a reason |

| From | Event | To | Code |
| --- | --- | --- | --- |
| Missing / Stale / Pending | job accepts a candidate | Current | `workspace/decisions.py:13-53` |
| Missing / Pending | judge chooses pending, or both sides fail validation | Pending | `workflow/run.py:374-389`, `:407-408` |
| Stale | judge chooses pending, or both sides fail validation | Stale, row unchanged | `workspace/english_store.py`, `merge_store` |
| Current | source text, dependency, policy version or schema version changes | Stale (computed at read time) | `domain/english/view.py:77-102` |
| Editorial | Phase A accepts a choice | Editorial with senses | `application/operations/headword_phase_a.py:286-331` |
| any | export | Stale rows export as null English with reason `pending: stale dependencies or packet` | `domain/english/view.py:59-72` |

| Invariant | Status | Evidence |
| --- | --- | --- |
| Only generated and editorial provenance is accepted | Enforced | `test_store_rejects_retired_legacy_provenance` |
| Coverage contains only generated, editorial and pending categories | Enforced | `test_manifest_coverage_has_only_supported_english_statuses` |
| A result without English never replaces stored English | Enforced | `test_regeneration_given_undecided_panel_expect_previous_row_unchanged` |
| Text is null only for `generated` rows | Enforced | `domain/english/store.py:54-62` |
| Fingerprint covers slot hash, dependencies, policy and schema version | Enforced | `domain/english/view.py:81-88` |
| A qualifier dependency changes only when the approved label changes | **Violated** | the dependency hashes the whole table row including `pending_reason` and receipts (`domain/panel/packets.py:379`); LX-2 |
| Stale or pending definition English blocks a release | Unenforced | `validate_completeness` checks definition content, headword English, IPA and audio only (`application/operations/export/completeness.py:59-71`) |

### SM5. English store shards and their writers

128 files `<store>/<hh>.jsonl`, shard = `article_id % 128`. Each shard write is an atomic rename
with fsync (`workspace/english_store.py:70-103`). Store writers hold a shared store-wide
exclusive lock across their read-modify-write operations.

| Writer | Lock taken | Reads rows from |
| --- | --- | --- |
| `lexicon generate` | `<store>/generated/generate.lock` | disk at merge time; selection from a snapshot loaded before the lock (`application/operations/generate.py:38`) |
| Phase A (`generate --phase-a-scope`) | `<--phase-a-journal>/generate.lock` and store writer lock | disk at merge time |
| other `scripts/schema7_*`, `compact_english.py` | `<store>/generated/generate.lock` | snapshot |

| Invariant | Status | Evidence |
| --- | --- | --- |
| A shard file is never half written | Enforced | temp file, fsync, `os.replace` |
| A missing shard beside existing ones is an error | Enforced | `workspace/english_store.py:108-110` |
| Two writers never read-modify-write the same shard concurrently | Enforced | LX-3: store writer lock serializes shard writes |
| Phase A merges onto the row currently on disk | Enforced | Phase A builds its update while holding the store writer lock |
| Threads of one generate run serialize merges | Enforced | `K_RESULT_LOCK`, `workflow/run.py:76`, `:108` |

### SM6. Qualifier approval table (`src/norsk_lexicon/resources/policy/ordbokene_qualifiers.json`, tracked)

`lexicon qualifiers approve` defaults `--output` to that tracked file (`cli/commands/qualifiers.py:19`).

| State | Table content |
| --- | --- |
| Previous | the output from the last completed run or another writer |
| Completed | all rows from the completed run, including any pending rows |

| From | Event | To | Code |
| --- | --- | --- | --- |
| Previous | approve starts or a batch finishes | Previous; calls are journaled | `application/operations/approve_qualifiers.py:37-64` |
| Previous | quota, auth, transport error, Ctrl+C or kill before publication | Previous | no output writes during batches |
| Previous | final batch finishes | Completed | `write_approvals` after the loop |
| Previous | rerun with the same journal and unchanged requests | Completed, by call replay | `workflow/replay.py:174-178` |

| Invariant | Status | Evidence |
| --- | --- | --- |
| An unfinished approval run leaves the table unchanged | Enforced before publication | LX-2 |
| One approve run per journal | Enforced | `hold_run_lock(journal)` |
| Approve and generate/export do not overlap | Unenforced | different lock files; packets read the table per article (`domain/panel/packets.py:99`) |

### SM7. Phase A run

States: Preparing (jobs built from the baseline or editorial words), Running batches (thread pool,
submission bounded by the worker count), Batch failed (recorded in `report.json`, run continues),
Batch applied (`merge_store`, `:430`), Finished (exit 0 with a failure count).

| Invariant | Status | Evidence |
| --- | --- | --- |
| Configured panel roles | Enforced | `test_shell_dry_run_uses_configured_panel` |
| Reported spend carries over a resume | Enforced | Claude `total_cost_usd` and provider `cost` receipts are re-recorded once; `test_phase_a_counts_claude_reported_cost_on_resume` |
| Phase A builds its store row from the current row | Enforced | LX-3: store writer lock covers the read and merge |
| A batch with an invalid reply can succeed on resume | Enforced | **Fixed (LX-12).** Unusable replies retain their rejection reasons in the call journal and resume advances to a new request; test: `test_invalid_phase_a_reply_resume_makes_one_new_call` |
| A rejected judge row preserves accepted rows in its batch | Enforced | **Fixed (LX-12).** Usable choices are applied and rejected rows are reported individually; explicit terminal refusals replay as per-row failures even when every row is refused; test: `test_phase_a_mixed_judge_result_keeps_accepted_word`, `test_phase_a_terminal_refusal_replays_without_retry` |
| Editorial word files are written atomically | Enforced | **Fixed (LX-10).** Phase A replaces a completed temporary file; test: `test_phase_a_editorial_write_failure_preserves_original`. |

### SM8. Article cache (`data/articles/`, untracked) and its writers

| State | Meaning |
| --- | --- |
| Empty | no `*.json` |
| Extracting | archive files staged beside the cache |
| Present | at least one `*.json` and a valid list; no record of how many were expected |
| Enriched | pronunciation and promoted sub-article files added in place |

| From | Event | To | Code |
| --- | --- | --- | --- |
| Empty | `fetch` | Extracting, then Present | `clients/ordbokene/source.py:26-51` |
| Extracting | Ctrl+C or kill before swap | previous cache remains | staging is separate |
| Present | `fetch` again | Present, "fetch done" | `ensure_articles_dir` |
| Present | `pronounce`, `pronounce-gaps` | Enriched; each reads, modifies and atomically writes a file | `enrichment/pronunciation.py`, `enrichment/expression_pronunciation.py` |
| any | `fetch --force` | stage and replace cache; local enrichment gone | `cli/commands/fetch.py` |

A kill between the two directory renames leaves the old cache under `.fetch-articles-old`
and the cache path absent. A caught exception or the next fetch restores it. The published
list lives inside the cache at `.published-list`, so the swap selects both together.

| Invariant | Status | Evidence |
| --- | --- | --- |
| Fetch preserves a matching cache and publication list across an interrupted swap | Enforced | **Fixed (LX-1).** The list lives inside the cache and the next fetch restores an interrupted swap; test: `test_fetch_recovers_matching_list_and_articles_after_swap_kill`, `test_fetch_caches_keep_independent_lists_and_iterator_skips_list`. |
| Fetch removes its abandoned download and extraction files | Enforced | **Fixed (LX-1).** Fetch cleans cache-specific archive and extraction paths at start without touching another cache; test: `test_fetch_cleans_own_orphans_without_touching_other_cache`. |
| One writer per article file at a time | **Violated** | LX-6: no lock across enrichment commands |
| An article file is never half written | Enforced for enrichment writers and fetch staging | Enrichment uses `workspace/atomic.py`; fetch stages files before the cache swap. |

### SM9. Audio clip and manifest

Clip: Planned, Staged (`.<name>.<uuid>.pending`), On disk (atomic rename,
`enrichment/generate_audio.py:408-429`), Listed in manifest, Uploaded.
Manifest: rewritten whole and atomically every 100 clips and at the end (`:92-125`).

| Invariant | Status | Evidence |
| --- | --- | --- |
| A clip on disk is complete | Enforced | staged file and rename |
| A clip on disk without a manifest checksum is trusted | Unenforced by design | `enrichment/audio.py:163-177` |
| A failure or Ctrl+C stops synthesis | Enforced for queued work | LX-7: only a worker-sized window is submitted; running calls finish |
| The manifest lists every clip synthesized in the run | Enforced on failure and interruption | LX-7: the manifest is written after running calls finish |
| Source articles and editorial words are untouched by audio | Enforced | audio writes the manifest; export attaches recordings |
| The main manifest always exists once created | Enforced | LX-8: the upload manifest is written separately |
| Existing lemma and article audio associations remain unambiguous after audio-gaps | Enforced | **Fixed (LX-13).** Existing associations are retained without adding them to another clip or scheduling synthesis for an already-held lemma; test: `test_audio_gaps_preserves_existing_lemma_clips_on_export`, `test_held_lemmas_with_noncanonical_clips_need_no_synthesis`, `test_audio_gaps_preserves_article_association_for_null_id` |
| Lemmas without source IDs use article-scoped audio | Enforced | **Fixed (LX-13).** Export attaches a unique matching clip associated with the article; test: `test_export_null_lemma_id_matches_audio_by_article` |
| One manifest writer at a time | Unenforced | `audio` and `audio-gaps` both load at start and write whole |

### SM10. Export directory and release

`data/export/lemma` and `data/export/editorial` are one shared working directory, updated in place
by `export`, `frequency`, `release` and `release --dry-run`.

| Release step | Code (`application/operations/release.py`) |
| --- | --- |
| 1. non-empty cache; HEAD revision; clean worktree (publish only) | `:19-25` |
| 2. full export in place | `:32` |
| 3. frequency annotation in place, checked decisions required | `:37-44` |
| 4. collect file list and copy files to a private temporary snapshot | `:45` |
| 5. validate admission, headword labels, completeness; write evidence | `:48-51` |
| 6. hash every file into the manifest | `:53`, `:188-205` |
| 7. write manifest and frequency report | `:61-64` |
| 8. write tarball by re-reading every file | `:66-69`, `:220-232` |
| 9. write notes; `gh release create` (publish only) | `:156-177` |

| Invariant | Status | Evidence |
| --- | --- | --- |
| No tag is replaced | Enforced by `gh` | `gh release create` fails on an existing tag |
| Publishing needs a clean Git worktree | Enforced, at step 1 only | **Fixed (LX-11).** The check uses Git status, which excludes ignored files; test: `test_fetch_default_layout_and_node_modules_leave_git_clean`. |
| Bytes validated in step 5 = bytes hashed in step 6 = bytes archived in step 8 | Enforced for article files | LX-4: validation, hashing and archiving read the same private copies |
| The release contains every admitted article | Unenforced | Admission treats missing listed files as admitted, and release checks only that exported IDs are admitted (LX-1). |
| The tarball is written atomically | Enforced | **Fixed (LX-4).** Release writes a temporary archive and renames it after completion; the next release removes an abandoned temporary archive; test: `test_interrupted_archive_does_not_publish_partial_tarball`, `test_release_removes_abandoned_archive_and_matches_manifest`. |
| The export matches the tagged commit | Unenforced | articles cache and export are untracked; only the store, policy and editorial files are pinned by the revision |
| Export removes files of non-exportable articles only on a full run | Enforced | `application/operations/export/run.py:150-155` |

---

## 2. Findings

| ID | Severity | Status | Normal-use trigger | Summary | Evidence |
| --- | --- | --- | --- | --- | --- |
| LX-1 | critical | CONFIRMED | yes (Ctrl+C or kill during `fetch`) | An interrupted fetch leaves a partial article cache; the next `fetch` reports done, and `release` builds a snapshot without the missing articles and without an error | `repro_lx4_partial_fetch_release.py` |
| LX-2 | high | FIXED | yes (quota, error or Ctrl+C during `qualifiers approve`) | Previously, a stopped approval run left labels unapproved and dependent decisions stale | `repro_lx2_qualifier_table.py` |
| LX-3 | high | CONFIRMED (forced interleaving) | yes, when Phase A or `schema7_finish_phase_a.py` runs beside `generate` | Phase A and generate lock different directories and both read-modify-write whole shards; one writer's rows are silently dropped | `repro_lx1_store_lost_update.py` |
| LX-4 | high | FIXED (injected concurrent write) | no (needs a second command writing `data/export` while release packages) | Previously, release re-read shared export files for the tarball, which could differ from its manifest and hold unvalidated content | `repro_lx5_release_manifest_race.py` |
| LX-5 | medium | FIXED | no for the stuck slot (needs a headword policy version bump or a store row that needs work but is absent from the job record); yes for the plan mismatch on pending rows | Previously, completed jobs skipped stale slots and dry-run counted journaled requests as new calls | `test_completed_job_regenerates_only_slots_with_stale_policy`, `test_dry_run_counts_new_and_replayed_translator_calls` |
| LX-6 | medium | CONFIRMED (forced interleaving) | yes (overlapping pronunciation commands) | Pronunciation commands read-modify-write the same article files with no lock; one command can overwrite another's IPA | `repro_lx7_article_rmw.py` |
| LX-7 | low | CONFIRMED | yes | One failing clip or Ctrl+C does not stop TTS: the whole queue is still synthesized, the final manifest write and the embedding are skipped | `repro_lx6_audio_pool.py` |
| LX-8 | medium | CONFIRMED (interruption injected at one line) | no (window of two system calls) | `audio-gaps` renames the main audio manifest away before rewriting it; a kill in between leaves no main manifest | `repro_lx8_audio_gaps_manifest.py` |
| LX-9 | medium | fixed | best effort for coordinated lexicon calls | Child credential refreshes are conditionally written back | fake child regression; live provider not tested |
| LX-10 | low | CANDIDATE | no (kill inside one `write` call) | Tracked editorial word files and the published list are written in place, not atomically | not reproduced |
| LX-11 | low | CONFIRMED | yes, in this checkout today | `lexicon release` refuses to publish while `node_modules/` is untracked, with a message about source changes | `git status --short` |
| LX-12 | low | FIXED | yes for Phase A reruns | Previously, invalid Phase A replies failed on every resume and Ctrl+C left every batch submitted | `test_invalid_phase_a_reply_resume_makes_one_new_call`, `test_phase_a_interrupt_bounds_started_batches` |

### LX-1. Partial article cache is accepted by fetch, export and release

The cache is a disposable working copy. Refreshing it with `fetch --force` discards enrichment written into article files.

**Fixed (LX-1).** Fetch extracts into a staging directory before replacing the cache, preserving non-JSON files; test: `test_interrupted_fetch_keeps_cache_and_force_keeps_old_articles`, `test_fetch_preserves_gitkeep`, `test_failed_archive_download_removes_temp_file`.

- Code: `clients/ordbokene/source.py:33-43` treats any `*.json` plus a valid list as a finished
  fetch; `:102-106` moves about 100,000 files one at a time with no completion marker.
  `domain/source/published.py:132-133` admits a listed id whose file is missing.
  `application/operations/export/run.py:150-155` deletes export files for absent articles.
  `application/operations/export/publication.py:58-76` checks only exported ⊆ admitted.
- Decisive output: `fetch interrupted after 4 of 10 files`, then on rerun
  `INFO fetch done — 4 articles`, then
  `release built without error; articles in manifest: 4 | listed and admitted: 10`.
- The publish path runs the same code; only the clean-worktree check and `gh` are added, and the
  cache is untracked, so neither catches this.
- What ships: a `lexicon-YYYY.MM.DD` snapshot missing every article that was not extracted. A Flyt
  user loses those words after import; links to them keep their target id because the id is still
  admitted. The only sign for the owner is the lower article count in `notes.md`.
- Not tested: the fraction of a real 100,000-file extraction that a Ctrl+C would leave.

### LX-2. `qualifiers approve` publishes completed runs

**Fixed (LX-2).** Approval writes the table and evidence after all batches, while completed calls stay in the journal for replay; test: `test_approval_given_quota_expect_completed_calls_replay_on_resume`, `test_approval_given_interrupted_second_batch_preserves_files_and_replays`.

A completed run can publish pending rows; an empty inventory publishes `[]`,
`qualifiers generate --output <tracked table>` can deliberately write null English, and corrections
override panel results. The qualifier dependency digest still covers the whole row. A provider reply
interrupted before its journal write can be paid again; changing the inventory, batching or roles
changes requests. Output and evidence are separate atomic writes, so a kill between them can leave
new output with old evidence. Rerunning with the same journal repairs that without model cost.

### LX-3. Store shards have no store-level lock

**Fixed (LX-3).** Phase A reimports the editorial headword cell while holding the store lock, including its current translation and provenance; test: `test_editorial_remerge_updates_translation_and_provenance`.

- Code: `workspace/english_store.py:35-45` reads and rewrites whole shards. `workflow/run.py:192`
  locks `<store>/generated`; `application/operations/headword_phase_a.py:392` locks the
  `--phase-a-journal` directory; `scripts/schema7_finish_phase_a.py:77` likewise. Phase A also
  builds its row from the snapshot taken at `:361` (`:310`), so a newer row for the same headword
  is overwritten even without a shard race.
- Decisive output: `after generate merge: [128]`, `both locks were held at once: True`,
  `final store article ids: [256]`, `generate row lost: True`. The script holds both real locks
  and delays Phase A's shard write until generate's merge has landed.
- With about 97,000 articles in 128 shards, any two concurrent writers share shards.
- What the owner sees: nothing at the time. Lost generate rows come back only if the same ids are
  generated again while the local audit journal still exists; lost Phase A rows come back on a
  Phase A rerun with the same journal. Otherwise the rows stay legacy or pending in the release.

**Fixed (LX-3).** Store writers hold an exclusive root lock across writes, and Phase A builds updates from disk under that lock; test: `test_merge_store_under_two_journal_locks_keeps_both_rows`, `test_phase_a_merges_from_current_store_row`, `test_editorial_choice_changes_only_selected_headword`.

### LX-4. Release archive is not bound to what was validated and hashed

**Fixed (LX-4).** Release validates, hashes and archives private copies of article files; test: `test_release_archives_validated_snapshot_when_export_changes`, `test_release_removes_private_snapshot_on_failure`. Concurrent writers can still produce a snapshot containing files from different moments. Concurrent releases for the same date share support files under the output directory, and snapshot cleanup can remove another release's temporary directory. Run one release per tag at a time. Abandoned snapshot directories are removed at the next release for the same tag; test: `test_release_removes_abandoned_snapshot`.

- Original code: `application/operations/release.py:48-51` validated, `:53` hashes, `:66-69` re-reads the
  same paths in the shared export directory. Inside `_write_archive`, `:227` takes the size and
  `:231-232` copies that many bytes from a freshly opened file, so a file replaced by a longer one
  in that instant is cut short.
- Decisive output: `release finished without error`,
  `manifest sha == tarball member sha: False`, `headword in shipped file: None`. The script
  rewrites one export file with the real `write_lemma` right after the manifest is built.
- Writers that can do this: `lexicon export`, `lexicon frequency` or a second `release` in another
  terminal, after the store or article cache changed.
- What could ship: a tarball whose article bytes do not match `manifest.json` and were never checked by
  the completeness or admission gates. Whether the Flyt importer verifies manifest hashes was not
  checked; if it does, the import fails, otherwise the unvalidated content is imported.
- Not reproduced: the truncation inside `_write_archive` (same cause, much smaller window).

### LX-5. A completed job blocks regeneration of slots that need it again

- Code: `workflow/run.py:73-93` returns the saved result whenever the record has no retryable row.
  The job hash (`:339-353`) contains `K_PROMPT_VERSION` but not `K_HEADWORD_PROMPT_VERSION`, and
  nothing about the store. The replayed decision carries the policy version saved in the record
  (`:476`), so its fingerprint is the old one.
- Decisive output after bumping the headword policy version to 8:
  `after policy bump, stale headwords: 1`,
  `dry-run plan: {'batches_by_task': {'body': 0, 'headword': 1}, 'calls_per_role': {'A': 1, 'B': 1, ...}}`,
  `run 2: {'tasks': 2} | model calls made: 0`, `stale headwords after run 2: 1`.
- Same path, by reading only: a slot that was current when its batch ran is absent from the record;
  if it later needs translation without a slot hash change (row removed or set to pending by hand
  or by a script), the job is still Complete and the slot is skipped.
- Same path in normal use: rows judged pending are counted by `--dry-run` on every later run with
  the same roles, and the run makes no call for them. The README remedy is another judge.
- What ships: affected headwords export as null; the completeness gate then rejects the release
  with "headword English" until someone changes a role or passes `--grade-all`.

**Fixed (LX-5).** Partial completion assigns a new sequence only to generated decisions and preserves untouched decisions' original sequences, including older audits without per-slot sequences; test: `test_partial_completion_does_not_promote_untouched_decisions`. Recovery and dry-run consider the latest audit decision per slot across panel configurations, including an audit saved before its store merge; test: `test_replay_recovers_newer_panel_decision_after_audit_save`. Job identity includes the task policy version, and replay checks each saved decision against current slot requirements before regenerating only stale or missing slots; test: `test_headword_policy_bump_regenerates_completed_job`, `test_completed_job_generates_slot_absent_from_record`, `test_completed_job_regenerates_only_slots_with_stale_policy`. Dry-run reports new initial translator calls by request digest, matching journal replays separately, and judge calls as an upper bound including validation retries; test: `test_dry_run_counts_new_and_replayed_translator_calls`. Translator validation retries have separate bounds, so exact translator counts assume valid first replies. Transport retries are outside these request counts.

### LX-6. Article enrichment commands overwrite each other

Pronunciation commands still read and write article files without a shared lock. Run one
article-writing command at a time. Audio commands now write only the manifest.

**Accepted (LX-6).** Run one article-writing command at a time; audio does not write articles.

### LX-7. Audio synthesis does not stop on failure or Ctrl+C

- Code: `enrichment/generate_audio.py:112-115` submits every job, then the `with` block waits for
  all of them when `future.result()` or Ctrl+C raises; the final manifest write at `:117` and the
  embedding at `:387-392` are skipped.
- Decisive output: `TTS calls made although clip 4 failed: 250 of 250`,
  `mp3 files on disk: 249 | manifest items: 200`, and
  `KeyboardInterrupt surfaced after 250 TTS calls of 250 (SIGINT sent at call 40)`.
- Effect: paid TTS continues for the full queue; up to 99 clips are on disk but not in the
  manifest until the next run re-adopts them by file presence. A clip that always fails makes every
  `audio` run end before embedding; `audio --enrich-only` is the way out. By reading only,
  Phase A's `pool.map` (`headword_phase_a.py:392-393`) has the same shape (LX-12).

**Fixed (LX-7).** A worker-sized submission window stops on failure or interruption, completed clips are persisted before the error is re-raised; audio-gaps retains completed local clips in its upload manifest across retries; test: `test_synthesis_failure_stops_queue_and_writes_manifest`, `test_retry_keeps_interrupted_clips_in_upload_manifest`.

### LX-8. `audio-gaps` removes the main manifest for a moment

- Code: `enrichment/audio_gaps.py:201-205` calls `write_manifest` with provider `google` and the
  default voice, which is the main manifest path, then renames that file to
  `upload-manifest-...json`; `:190` writes the main manifest again.
- Decisive output with an interruption injected between `:189` and `:190`:
  `main manifest exists: False`,
  `files in audio dir: ['upload-manifest-google-nb-NO-Chirp3-HD-Aoede.json']`.
- Effect after such a kill: the next `audio` run rebuilds entries from files on disk without
  checksum verification, and entries stored under legacy filenames are synthesized again.
  `upload-audio` reads the manifest, so clips missing from it are not uploaded.

**Fixed (LX-8).** The upload manifest is written directly to its own path and the main manifest is replaced atomically; test: `test_audio_gaps_interrupted_after_upload_manifest_keeps_main_manifest`.

### LX-9. Harness credentials are copied per call (CANDIDATE)

- Code: `clients/llm/claude/transport.py:81-90`, `clients/llm/pi/transport.py:124-130`,
  `clients/llm/opencode/transport.py:116-128` copy the provider's entry into a temp directory that
  is deleted after the call.
- Trigger: an OAuth access token expires during a run and the child CLI refreshes it. The new
  token is written to the temp copy and lost. If the provider rotates refresh tokens, the original
  file is then invalid, later calls fail with `provider_auth`, the run stops, and the owner's own
  CLI login may need renewing. With six workers, several children can refresh at once.
- Not reproduced: needs a real provider and an expiring token, which this audit may not call.

**Fixed (LX-9).** Calls run concurrently; a changed credential is written back atomically only if its source entry still matches the copy-in snapshot. Write-back failures log a warning without discarding the reply; test: `test_harness_refresh_visible_to_next_call`, `test_harness_concurrent_refresh_keeps_one_token`, `test_harness_stale_refresh_does_not_overwrite_newer_one`, `test_harness_writeback_failure_returns_reply_without_retry`. Token rotation has not been confirmed against a live provider.

### LX-10. In-place writes to tracked inputs (CANDIDATE)

- Code: `application/operations/headword_phase_a.py:308`, `enrichment/audio_gaps.py:137`,
  `enrichment/expression_pronunciation.py:230` (editorial word files) and
  `clients/ordbokene/source.py:65` (published list) use `write_text` / `write_bytes`.
- Trigger: kill inside the write. Effect: a truncated JSON file; `export` then fails loudly in
  `load_editorial_words` or `load_published_list`. Repair: `git checkout` or refetch.
- Not reproduced: the window is a single small write.

**Fixed (LX-10).** Editorial word and published list writers replace files atomically after a complete write; test: `test_phase_a_editorial_write_failure_preserves_original`, `test_editorial_pronunciation_write_failure_preserves_original`, `test_published_list_write_failure_preserves_original`. Audio no longer writes editorial words.

### LX-11. Publish is blocked by an untracked directory

**Fixed (LX-11).** Git ignores the downloaded list, fetch staging, root node_modules and English store lock while the release clean check remains unchanged; test: `test_fetch_default_layout_and_node_modules_leave_git_clean`, `test_english_store_lock_is_gitignored`.

- Code: `application/operations/release.py:22-24` treats any `git status --porcelain` output as
  source changes.
- Evidence: `git status --short` in this checkout prints `?? node_modules/`. `lexicon release`
  without `--dry-run` therefore stops with "commit source changes before publishing a release".

### LX-12. Phase A resume and interruption

- Code: `application/operations/headword_phase_a.py:257-281` journals a reply before parsing it;
  a second invalid reply raises and the batch is recorded as failed (`:389-390`). On resume the
  same requests replay the same replies. `:392-393` queues all batches at once.
- Regression checks reproduce invalid journaled replies and an interrupted call with five batches and two workers while the first result is pending. The original eager submission starts more than two batches; bounded submission starts at most two.

**Fixed (LX-12).** Phase A applies usable judge rows and reports rejected rows individually, recording their reasons in the call journal. Explicit terminal refusals remain per-row failures and replay without new calls, including replies where every row is refused; test: `test_phase_a_terminal_refusal_replays_without_retry`. Invalid replies without usable rows retry immediately and advance to a new request on resume. Mixed replies retain their usable choices on replay; test: `test_phase_a_mixed_judge_result_keeps_accepted_word`. Unusable-reply recovery and bounded submission are covered by `test_invalid_phase_a_reply_resume_makes_one_new_call`, `test_phase_a_rejects_invalid_judge_choice_on_resume`, and `test_phase_a_interrupt_bounds_started_batches`.

### LX-13. Export depends on its own previous output

**Fixed (LX-13).** Export and release read the voice manifest from `--audio-dir`; export warns if it is missing and release rejects it; test: `test_export_attaches_manifest_audio_only_for_current_key`, `test_release_rejects_missing_audio_manifest`. Optional `import-cache` merges release audio metadata into the voice manifest; export attaches matching audio using current spoken text, tone and lemma ID (or article ID when the lemma ID is absent), and audio generation updates the manifest without writing source files and reuses remote recordings; test: `test_import_cache_local_archive_is_idempotent`, `test_import_cache_conflict_keeps_metadata_and_unions_ids`, `test_import_cache_latest_release_uses_authenticated_asset_api`, `test_import_cache_url_dry_run_does_not_write_manifest`, `test_export_attaches_manifest_audio_only_for_current_key`, `test_export_does_not_reuse_previous_audio_or_frequency`, `test_audio_gaps_rebuild_uses_manifest_and_preserves_sources`, `test_audio_gaps_reuses_remote_historical_filename`, `test_audio_reuses_remote_manifest_and_preserves_source`, `test_audio_jobs_read_lemma_pronunciation`.

For a rebuild, run optional `import-cache`, then `audio-gaps --confirm-cost`, `export`, and `frequency`. `audio-gaps` reads articles and editorial sources; `audio` re-synthesizes clips for an existing export in `data/export/lemma`. Standalone export leaves frequency unannotated until `frequency` runs.

### LX-14. Snapshot English disappears when child elements move

**Fixed (LX-14).** Snapshot fields use their own stored English, or current child English at the same address or a unique source-identical field elsewhere; unmatched fields become parent-owned generation targets; test: `test_export_snapshot_joins_relocated_child_english`, `test_snapshot_exports_generated_copy_and_identical_child_english`.

---

## 3. Fix plan, by root cause

The first round fixed each finding on its own. Several fixes added a marker, lock or flag around a
design choice instead of removing it, and each added mechanism produced the next bug (LX-1 took five
follow-ups). The remaining work is grouped by root cause.

**Fixed now, right-shaped.** LX-3 (store-level lock in the persistence layer), LX-5 (task policy
version in job identity), LX-7 (bounded audio submission), LX-8 (upload manifest on its own path),
LX-10 (atomic writes of editorial words and the published list).

**Redesign A was dropped.** It would have added an estimated 450–600 lines and
removed 330–400. LX-1, LX-6 and LX-11 use the smaller changes above instead.
LX-13 export and audio generation use the voice manifest.

LX-2 and LX-4 were fixed by publishing approvals after all batches and releasing from private copies of article files.

**Redesign C.** Current slot requirements govern replay and rejected Phase A attempts are recorded; the qualifier dependency digest stays whole-row.

**LX-9** is fixed for coordinated lexicon calls; live provider token rotation remains unconfirmed.

---

## 4. Not covered

- `application/operations/export/` proofs, `schema7_*` gates, `schema7_raw_oracle.py`,
  `export/schema7_*` projection and `write_release_evidence`: read only where release calls them.
- `domain/english/validation.py`, `label_case.py`, `domain/panel/judge.py`, `headword_reuse.py`,
  `agreement.py`: content rules were not audited, only their place in the job state machine.
- `frequency` beyond its in-place annotation and release preflight.
- `upload_audio` and S3 behaviour; `scripts/release.sh`; the `scripts/schema7_*` migrations beyond
  which lock each takes.
- `gh release create` partial-failure behaviour and whether the Flyt importer verifies
  `manifest.json` hashes or article counts.
- Real two-process runs: every concurrency finding was reproduced with threads and forced
  interleaving in one process, not with two CLI processes.
- Real provider behaviour: error-message classification against live responses, token refresh,
  pi/opencode/claude exit codes on SIGINT.
- The full test suite was not rerun; the baseline numbers in the brief were taken as given.

## Status

Verified 2026-11-13 by re-running the reproductions for LX-1, LX-2, LX-3, LX-5 and LX-6 on `8c09fd37629`.

P5 follow-ups verified 2026-11-14 with fake transports. The stale-policy and Phase A interruption regressions fail against their respective `origin/main` source files in a scratch copy.

| ID | Status |
| --- | --- |
| LX-1 | fixed for fetch; interrupted swaps restore matching articles and list, and cache-specific download leftovers are removed on the next fetch |
| LX-2 | fixed (e5d15bb8128) |
| LX-3 | fixed (9cf8fecf35f, b3f40ded300) |
| LX-4 | fixed (09a26fe6528); archives are written atomically and abandoned snapshots and temporary archives are removed on the next release for the same tag |
| LX-5 | fixed: current requirements govern replay across panels; partial completion preserves untouched decision sequences; dry-run separates new and replayed calls |
| LX-6 | accepted: one article writer at a time; export reads the voice manifest |
| LX-7 | fixed (2b83251b856, 0ccb5fa3140) |
| LX-8 | fixed (bbbce7a595e) |
| LX-9 | fixed; write-back is best effort; live provider token rotation unconfirmed |
| LX-10 | fixed (3c10cfe4ce9) |
| LX-11 | fixed (417ee9082d1, 33969df2b23, 971b535ab27) |
| LX-12 | fixed: terminal refusals replay without retries; accepted judge rows survive row rejection; rejected attempts and bounded submission; interruption regression fails against the original implementation |
| LX-13 | fixed: manifest audio preserves existing lemma associations without unnecessary synthesis and supports article-scoped null lemma IDs |
| LX-14 | fixed: generates unmatched snapshot fields and joins source-identical child fields |
