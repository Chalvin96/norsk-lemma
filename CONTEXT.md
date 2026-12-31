# Norsk Lemma (`norsk-lexicon`) domain glossary

**Repository mapping**: development happens in private `Chalvin96/norsk-lexicon` (Python package
`norsk-lexicon`), and clean release snapshots + public releases are synced to public
`Chalvin96/norsk-lemma`.

**Article**: one Ordbøkene dictionary entry (Norwegian source), exported as a lemma file.

**Editorial word**: an entry Ordbøkene lacks, authored in `data/editorial/words/` and exported to `editorial/`.

**Occurrence**: one translatable text field of an article (headword, definition, example, clarification), keyed
by namespace, article, revision, kind, path and position.

**Decision**: the panel's outcome for one occurrence: agreed, judged, deterministic or pending. It lives in the
audit trail. The store keeps only the resulting English.

**Provenance**: where stored English came from, `generated` (the panel) or `editorial` (outside it). It never
decides whether the text may be replaced.

**Freshness fingerprint**: one SHA-256 of slot packet hash, dependency hashes, translation policy version
and response schema version. Stored English is current while it matches; model identity is excluded.

**Role**: a job in the blind panel: translator A, translator B, judge, label judge. Each role is configured by
exactly one harness, model and reasoning.

**Harness**: the tool a role's call goes through: `pi`, `opencode` or `claude`. A harness can reach several providers.

**Model**: provider-qualified model id within a harness, `<provider>/<model>`. Packaged `src/norsk_lexicon/resources/roles.json` sets one per role.

**Reasoning**: the thinking effort sent to the model; allowed values are checked per harness, never ignored.

**Store row**: one occurrence and its English text, segments, reference spans, headword object, provenance,
freshness fingerprint and optional pending export reason, stored in sorted deterministic JSON lines shards.

**Audit trail**: ignored local `data/english/generated/audit/` records with candidates, judgments, reasons,
receipts and full freshness inputs. Exact call replay lives beside it in `calls/`.

**Shell article**: an article with no meaning text of its own that exports `points_to` pointers to its
named sub-articles. It has no headword English because the shell's word has no meaning of its own; the English lives on the sub-articles, which are exported entries.

**Provider rate limit**: transient provider throttling, reported as `provider_rate_limit`. Retried with
bounded backoff. Usage or quota exhaustion is `provider_quota` and stops immediately. Neither failure
becomes a dictionary decision.

**Release**: full schema v7 dictionary snapshot with frequency ranks, bundled license files, per-article SHA-256 manifest
and coverage counts. The archive is CC BY 4.0. `lexicon release --dry-run` builds locally; publishing uses a UTC date tag and source commit.

The panel contract is in [docs/generation.md](docs/generation.md). The source model and store are in
[docs/article-model.md](docs/article-model.md).
