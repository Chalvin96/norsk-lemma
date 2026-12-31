# English generation

`lexicon generate` writes English for Norwegian occurrences through a blind panel.
Two translators answer the same task independently. Code validates both answers,
accepts agreement and sends disagreements to a judge. The judge can choose a
supplied candidate or leave the row pending. It cannot write English.

Accepted and pending decisions are merged into the occurrence store described in
[the article model](article-model.md#english-occurrence-store). Norwegian articles
are never changed. The workflow is fetch → pronounce → generate → export. `build`
runs fetch → pronounce → export with the existing store.

## Running a generation

Select articles with a JSON array of positive IDs. Preview the plan first:

```bash
uv run lexicon generate --article-ids-file selected-ids.json --dry-run
uv run lexicon generate --article-ids-file selected-ids.json
uv run lexicon export
uv run lexicon frequency
```

Generation selects occurrences without English (missing or pending, including editorial
text awaiting a failed-generation retry). Stale rows and text carried forward from an
older revision are selected only with `--regenerate-stale`, which `--article-ids-file`
can narrow; `--grade-all` regenerates everything. A selected
packet sends only the slots that need translation and keeps accepted current
values. Tasks with no selected slots make no calls. Editorial English stays
authored unless a failed generation is awaiting retry. `--store` selects the store
that generation and export read. Proof runs use external stores and journals.
Library callers can pass `run_generation(..., c1=ids)` to plan those articles
first.

The dry run makes no model calls. It reports `batch_budgets`, `batches_by_task`,
total task `batches`, initial calls per translator, a judge estimate from zero to
all rows disagreeing, and retry estimates. Judge estimates use source text as
candidate placeholders, so real candidate lengths can change batching.

## Roles and harnesses

`src/norsk_lexicon/resources/roles.json` configures translator A, translator B, the
judge and the label judge. Every role requires `harness`, a provider-qualified
`model` and `reasoning`. Optional `timeout`, `retries` and `rate_limit_retries`
bound each transport call. Optional `max_concurrency` limits concurrent requests
to a provider. The label judge inherits the effective judge settings unless it is
configured separately. The panel code does not depend on any particular model.
[Model choices](model-choices.md) records the current defaults and the reasons for
them.

Edit `src/norsk_lexicon/resources/roles.json` to switch a role, or pass `--roles PATH`. Generation and
qualifier approval also accept per-run overrides for each role:
`--translator-a-harness`, `--translator-a-model`, `--translator-a-reasoning`,
`--translator-a-timeout`, `--translator-a-retries`,
`--translator-a-rate-limit-retries` and `--translator-a-max-concurrency`, plus the
matching `translator-b`, `judge` and `label-judge` options. For example,
`--translator-b-harness pi --translator-b-model openrouter/<vendor>/<model>
--translator-b-reasoning default` runs translator B through OpenRouter.

Authenticate each selected harness before a run. OpenRouter models need
`OPENROUTER_API_KEY` outside the repository or pi's provider authentication.
Existing exports can be read without credentials.

The default judge uses a `cliproxy` provider that pi does not include. Define it in
pi's `models.json` with the `openai-responses` API, the proxy's base URL and the model
`gpt-6.1-sol`, and store its key in pi's `auth.json`. To use pi's own ChatGPT login
instead, pass `--judge-model openai-codex/gpt-6.1-sol`.

Unknown harnesses, unsupported provider prefixes and unsupported reasoning values
fail before any call. `default` sends no reasoning override.

| Harness and provider | Accepted reasoning |
| --- | --- |
| pi, Codex (`openai-codex/`) | `low`, `medium`, `high`, `xhigh` |
| pi, CLIProxyAPI (`cliproxy/`) | `low`, `medium`, `high`, `xhigh` |
| pi, Z.AI (`zai/`) | `default`, `off`, `high`. `off` sends `thinking: disabled`; `default` lets the model think at full length. |
| pi, Mistral (`mistral/`, key from `MISTRAL_API_KEY` or pi's auth file) | `default` |
| pi, OpenRouter | `default` |
| OpenCode, Z.AI and OpenCode Go | `default`. OpenCode has no effort variants for these providers. |
| OpenCode, `openai` prefix | `low`, `medium`, `high`, `xhigh` |
| claude, `anthropic` prefix | `default`, `low`, `medium`, `high`, `xhigh`, `max`. `default` sends no `--effort`. |

### pi

The pi adapter disables tools, MCP, extensions, skills, templates, context files
and themes. Each call gets a fresh temporary session directory and agent
directory, both removed afterward. No conversation history carries between calls.
Only the selected provider's credentials enter the temporary agent directory.
For coordinated lexicon calls, refreshed credentials are conditionally written
back under a lock; write-back failures are logged.

Pi uses the session ID as its provider prompt-cache key. The adapter derives a
stable UUID from provider/model, reasoning, the system prompt hash and the static
task prefix hash. Static instructions, policy and schema precede the variable
Packets, Rows or Labels, so per-call data cannot change the key. Pi adds its
working directory to the system prompt, so every call uses the same private, empty
`lexicon-pi-cwd-<uid>` directory under the system temporary directory. A wrong
owner, nonprivate permissions, a symlink or existing contents reject the call.
Session directories are never reused. The prompt goes through stdin, because pi
wraps `@file` input with its filename and would put a temporary path before the
static prefix. A stable key enables cache reuse but does not guarantee hits. The
Codex endpoint rejects explicit cache controls, so no provider request hook is
installed. See OpenAI's
[prompt caching guide](https://developers.openai.com/api/docs/guides/prompt-caching)
for eligibility.

Codex receipts keep pi's `input` (uncached), `cacheRead`, `output` and `cost`
fields. Cache-hit share is `cacheRead / (input + cacheRead)`. Cache hits and
subscription list-price estimates are not billed spend.

OpenRouter calls use pi's model overrides to send a strict `response_format` JSON
schema and `provider.require_parameters=true`. The task schema's `oneOf` branches
become `anyOf` for provider support; local validation keeps the canonical schema.
Pi's internal provider retries are disabled so the panel controls retries.
OpenRouter receipts fetch provider-reported cost and reasoning tokens from the
generation accounting endpoint, polling up to six times for delayed billing.
Missing billing stops the run. A saved call with missing billing refreshes
accounting on resume without another model call.

### claude

The claude adapter runs the Claude Code CLI (`claude -p --output-format json`) on
its subscription login, never an API key. It runs from an empty temporary
directory with `--tools ""`, `--strict-mcp-config`, `--setting-sources ""`,
`--safe-mode`, `--disable-slash-commands` and `--no-session-persistence`.
`CLAUDE_CONFIG_DIR` points to a temporary directory holding only a copy of
`.credentials.json`, so the user's memory, CLAUDE.md, skills, hooks and plugins
are unreachable. `CLAUDE*` and `ANTHROPIC_*` environment variables are dropped. When
`.credentials.json` holds no login, the adapter passes on the
`CLAUDE_CODE_OAUTH_TOKEN` set under `env` in the user's Claude `settings.json`.
`--bare` is not used because it forbids subscription auth. The task schema goes
to `--json-schema`. Receipts keep the CLI usage and `total_cost_usd`, which is not
billed spend.

### opencode

The opencode adapter runs `opencode run --pure --format json` with an explicit
model and a tool-free dictionary agent. It disables repository snapshots and runs
in an empty temporary working directory, with all harness state in a sibling
directory. It has an isolated OpenCode home, separate XDG config, data, state and
cache directories, and its own `TMPDIR`. OpenCode writes a native library of about
5.5 MB there on every run and never removes it, so the directory is deleted with
the call. There is no project config, no external skills, no plugins or MCP
servers, and permissions deny everything. The adapter reads final text and step
usage from the JSON event stream and rejects tool events. OpenCode has no
JSON-schema flag, so replies rely on the prompt schema and local validation with
bounded retries of failing rows.

### Shared transport rules

`workflow/replay.py` builds each translation, judge or label request once. The
journal names and replays the exact prompt, schema, versions and role settings,
then stamps receipts with the task's prompt version. Transport adapters return text
and usage and raise `TranslatorError` for transport failures. They never build
dictionary prompts. A single outer JSON fence is tolerated before validation.

## Packets

`packets.build_packet(raw, lookup)` builds Norwegian context from the meaning
model. Existing store English and embedded article English never enter packets.

Body packets contain headwords, POS, the full meaning tree, etymology, expanded
concept classes, read-only compounds and child articles, referenced Norwegian
meanings, retained sub-article context and target etymology. Standalone children
take precedence over inline bodies. Referenced context is capped at 8,000
characters at meaning boundaries. Oversized meaning trees yield individual senses
without examples before trying their child meanings. Whole Norwegian strings stay
intact. Target etymology uses the remaining allowance, and the hash covers the
uncapped meanings and etymology. Every body reference uses `⟪n|anchor⟫`. Empty
source strings create no translation slots. Etymology is read-only context and
creates no English. Approved qualifier English is supplied as policy, not as prior
body English. `src/norsk_lexicon/resources/policy/approved_loanwords.json` lists approved loanwords and is
empty.

Headword packets contain the headword, POS, the Norwegian meaning tree and retained
child and compound context. Linked-word context is added only when the target lemma
has several articles or homographs, or when the source sense consists only of a
link. It contains the addressed sense's short Norwegian definitions, without target
examples, etymology, retained material or full-article hashes. A whole-article
pointer supplies its definitions without inventing a narrower sense. Definitions
are capped at 8,000 characters per target at definition boundaries. Ambiguity uses
the linked spelling, not unrelated aliases on the target article. Each reference
context carries its source kind, meaning path, position, marked text and anchor
roles, so marker numbers stay local to their field. Unneeded links keep the
original slot text. Translator and judge consume the same packet.

A headword task requires a nonempty explanation or example in the article's own
meaning tree. Blank explanations and examples do not create requested senses. A
parent that contains only retained children (a shell article) has no packet headword
slot. Headword tasks are never created for shells because the shell's word has no
meaning of its own. The English lives on the sub-articles, which are separate
exported entries. The Phase A `shells` scope is removed.

Generated headword labels pass through the release gate's rule before they reach the
store: `lowercase_label` with the proper-name evidence read from the store and
`data/editorial/words`. Capitalized labels such as "Catalan language" are stored as
"catalan language" unless the corpus, an acronym or a reviewed name keeps the capital.

Meaning IDs follow the editorial definition order. Each requested meaning returns a
description of one to four words and a nullable equivalent. Code chooses the
equivalent, else the description, deduplicates without case and keeps the first
four gloss items. A complete headword always has a nonempty list. Equivalents may
use up to 500 characters so established idioms are not truncated. An overlong
result stays pending.

When lemma occurrences share identical headword packet context, slot text, meaning
IDs, dependencies and fixed-expression status, generation and judgment use one
representative. Code copies the validated senses and decision to each occurrence
key, with that occurrence's own packet hash and receipt references.

### Fixed expressions

The source lookup indexes incoming `sub_article` links in article bodies, excluding
embedded article copies. Membership marks a fixed-expression article. The
structural flag `is_fixed_expression` accompanies both packet tasks and is part of
every slot hash. No word list or figurative-language detector selects slots.

Fixed-expression headwords answer `{senses, literal}`. `literal` is nullable
English that keeps the Norwegian expression's word-by-word image.
`K_LITERAL_POLICY` is the single statement of this shape and its rules. It is
appended to headword prompts and literal judge batches, never to body prompts. A
literal is permitted only for a concrete metaphor, simile, picture or proverb that
the English equivalent or description does not carry. Phrasal and particle verbs,
reflexive or grammatical patterns such as `seg fram`, and imageless oaths or
interjections use null. So do readings equal or nearly equal to the meaning.
A present literal must contain non-whitespace text, fit `K_MAX_LITERAL_CHARS`
(500) and differ from every gloss item after case and whitespace normalization.
Semantic near-equality and figurativeness are translator and judge decisions.

Exports carry `literal` as its own field so presentation can use the dictionary
convention of a free translation followed by "(lit. ...)". Omit the literal when
the English idiom shares the image, as with "cast pearls before swine".

## Reference anchors

Code classifies each reference occurrence in the packet as `norwegian_anchor` or
`english_anchor` and sends the role in `reference_anchors`. The source model,
Norwegian text and reference spans stay unchanged.

A `norwegian_anchor` points the reader to another Norwegian entry or discusses the
Norwegian word as a word. It keeps its source display form verbatim, including
spelling variants, without an English hint. `Se: ⟪1|stikk⟫` becomes
`See: ⟪1|stikk⟫`, and `jamfør ⟪1|triatlon⟫` becomes `cf. ⟪1|triatlon⟫`. Word
frames translate around the anchor: `kortform av wienerpølse` becomes
`short form of wienerpølse`, and `til forskjell fra eksoterisk` becomes
`as distinct from eksoterisk`. Translating a Norwegian anchor is wrong.

An `english_anchor` supplies the meaning itself. Bare synonym definitions such as
`⟪1|automobil⟫`, references inside prose such as `1/8 ⟪2|tønne⟫`, and frames such
as `det å x` or `person som x` use English. The anchor must keep the referenced
concept in its source context. English grammar may require inflection, a change
of part of speech or a short phrase. Never substitute the whole expression's
meaning or a neighbouring concept. English with the same spelling stays valid.

Classification prefers the source relation concepts `jf`, `mots`, `t_forsk_f` and
`t_forskj_fra`, checked against the enriched catalog class, because upstream items
label `jf` as both relation and entity. Plain-text frames come from
`src/norsk_lexicon/resources/policy/reference_frames.json`, which holds approved English, corpus counts and
examples. The classifier also recognizes an approved frame immediately before a
later reference. The role continues across separators to following references and
stops at intervening prose. General category labels such as `fellesbetegnelse for`
remain meaning frames. Regenerate the frame inventory offline:

```bash
uv run --offline lexicon reference-frames \
  --articles-dir FREEZE/articles \
  --output /tmp/reference-frame-inventory.json
```

Link-only explanations contain approved frames, references and separators only.
Code renders them deterministically, with no translator or judge call, even under
`--grade-all`. Deterministic decisions keep slot hashes, dependencies, versions and
spans in the journal, with no model receipt indices. Approved standalone qualifier
slots are rendered the same way. Mixed prose still uses the model.

### Grouped reference markers

Synonym references may share one English equivalent. `⟪1,3|decision⟫, ⟪2|resolution⟫`
covers each ID exactly once. Groups may include nonadjacent items in the same
reference list. Only `english_anchor` IDs may group; `norwegian_anchor` IDs stay
single and verbatim. Commas, slashes and the frame table's conjunction separators
connect list items. Semicolons, intervening prose and Norwegian anchors end a list.
Group membership comes from source markers, never from English punctuation.
Export emits one English `Reference` segment per span with all its
`reference_indices`.

## Translation policy

The prompt translates a meaning with an established English idiom of the same
meaning, or a plain paraphrase. Literal Norwegian stays literal English.
Look-alike English idioms with a different meaning are forbidden. A literal phrase
that resembles an English idiom must use unambiguous wording, such as "one's feet
are cold" for physically cold feet. The `literal` field is exempt from the idiom
rule but must keep the source image.

Prose Norwegian stays only as a cited form, a `norwegian_anchor`, a glossed
currency or historical unit name, a proper name or an approved loanword. A
Norwegian currency or historical unit name gets an English gloss on first use in
each body string when that meaning is intended. This rule is prompt-only, because
the source catalog does not reliably identify those meanings. Headword
equivalents use the bare conventional word.

Headwords require the conventional English equivalent when one exists. The prompt
distinguishes century ranges from decades and forbids inventing alternatives from
Norwegian spelling variants or inside reference markers. Grammar labels use natural
English articles.

A link-only explanation whose target meanings contradict the source sense returns
null with `pending: target conflict`. Differences in target scope or wording, or
extra target context, are not conflicts; translate the clear source sense.

## Validation

Validation runs before agreement or judging. It checks:

- exact slot coverage and request-local `article.slot` aliases;
- marker multiplicity, nonempty anchors and unchanged Norwegian anchors;
- grouped markers: unknown, missing or repeated IDs, malformed or empty markers,
  mixed or unapproved roles and groups that cross list boundaries;
- repeated identical English for separate markers in one list, after case and
  whitespace normalization;
- numeric quantities and fractions;
- length ratio;
- approved qualifier wording;
- quoted forms in grammatical examples;
- headword shape, description length and labels that only restate their equivalent.

Numeric preservation compares exact rational values and multiplicity, using
Norwegian and English grouping and decimal conventions. It accepts space,
nonbreaking and narrow nonbreaking space, comma and point grouping where
appropriate; decimal comma and point; fractions; signed scientific notation and
powers; superscript unit indices; and range endpoints. Chapter:verse and
parenthesized named citations keep their ordered components. Whole-hour `H:00` for
0 through 23 compares with `H`. Unknown numeric notation with several components
must keep its exact spelling. Ambiguous single separators follow the task's locale.
The judge still checks units, quantities written as words and semantic relations.

The length floor measures source prose plus one character per rendered reference.
The upper bound measures prose plus each source reference's shortest spelling
alternative, with a 16-character allowance for short labels. English length uses
prose plus the shortest alternative per reference too, so required Norwegian
spelling alternatives can be copied. Grouped synonyms count as one rendering.

Example validation keeps alphabetic quoted forms that appear before the first
unquoted grammar expansion from the enriched concept catalog. It recognizes curly
single, guillemet, straight single and straight double quotes. Delimiters may
change, but the quoted content must appear verbatim in the English. Quoted spans
are masked before finding the grammar expansion. In `‘skjønnhet’ er et abstrakt
substantiv`, the English must keep `skjønnhet`, optionally with a gloss. A
following meaning gloss, as in `‘sigarett’ var opprinnelig et diminutiv som betydde
‘liten sigar’`, may still be translated. Definitions, etymology, malformed quotes
and citations after the first grammar expansion are outside this check. The rule
favours precision over coverage. Example dependencies hash the citation rule and
the catalog grammar expansions.

New headword validation rejects descriptions whose normalized word sets equal
their equivalents after removing grammatical stop words. Unicode normalization,
case, punctuation and word order do not distinguish labels. The rule uses no
domain word lists.

Identical Norwegian and English anchor spellings are accepted without an
allowlist. The deterministic validator cannot establish semantic correctness;
untranslated prose and quantities written as words belong to the judge.

Only failing IDs get one retry, with their errors and source context. Missing,
duplicate and unknown aliases use the same path. A second failure invalidates that
candidate. Remaining failures become final null decisions with a reason. Invalid
model JSON is a validation failure, distinct from an invalid harness event stream.
English reference offsets come from markers, including when the translator
reorders references.

## Agreement

`is_agreement` compares validated body strings after case folding, whitespace
collapse, Unicode punctuation removal and removal of a leading `a `, `an `, `the `
or `to ` from each synonym item. Commas and semicolons outside reference markers
separate items, compared without regard to order and with duplicates kept.
Reference indices stay attached to their normalized anchor text, so `⟪1|house⟫` and
`⟪2|house⟫` never agree. Commas inside grouped markers do not split items. Agreed
body rows keep A's original text.

Headword agreement compares the normalized equivalent for every requested meaning
in order. Meaning IDs and their order must match. Both candidates must pass
structural validation, and every sense must have a nonnull equivalent on both
sides. Descriptions do not affect agreement. When an equivalent is null, the
description is learner-visible and the row needs judgment. Agreement accepts A's
headword if its descriptions are valid, otherwise B's. If neither is valid, the
row goes to the judge with both choices unavailable.

Fixed-expression headwords also compare normalized `literal`, including null versus
text. A nonnull literal always requires judgment, even when both candidates agree,
so a shared unnecessary image cannot bypass review. Two null literals can still
agree without a judge.

Agreed rows keep both translator receipts. Null values never agree. One available
candidate still requires the judge. Two unavailable candidates stay pending with
both failure reasons.

## Judge

There is no automatic escalation. To retry rows that the judge leaves pending,
select those articles and rerun generation with a different judge through the
`--judge-harness`, `--judge-model` and `--judge-reasoning` overrides.
[Model choices](model-choices.md#fallback-for-pending-rows) names the current
fallback. Accepted decisions stay current, because model identity is not a
freshness input.

A hash of the row ID and both candidate texts sets the x/y order independently per
row. Each judged row records the mapping and its receipt index. Only Norwegian
context and anonymized candidates enter the prompt. Rows are grouped under their
article context: the full meaning tree, examples, etymology, read-only children,
qualifiers, marker roles, target context and task policy appear once per identical
context, and each row keeps its own slots and candidates. Code supplies verified
constraint status and headword description word counts; the judge trusts them and
grades meaning and natural grammar.

The judge returns choice `x`, `y` or `pending`, severity `correct`, `minor` or
`wrong` per candidate, and a short reason. Fixed-expression headword batches also
return `literal`, either `accept` or `null`, for the selected candidate. A bad or
unnecessary literal cannot reject correct senses; `null` clears only the literal.
The judge cannot invent or borrow a replacement literal. Pending means neither
candidate's senses are usable.

A wrong or unavailable candidate cannot be selected. Unavailable candidates keep
their null value and failure reason and receive a wrong grade. A lone available
candidate is judged on its merits. Code enforces availability and severity after
parsing. Invalid selections, missing or malformed IDs, duplicates and
schema-invalid choices retry once with only the failing rows. Unknown aliases
invalidate coverage for the call. Unresolved rows stay pending.

Rubric:

- Wrong: wrong POS or valency, omitted alternatives or qualifications, changed
  quantities, units or fractions, wrong senses, damaged metalinguistic citations,
  other untranslated prose Norwegian, word-for-word English that obscures meaning,
  meaning-changing English idioms, a contradictory or narrowing headword label, a
  wrong equivalent or a missing distinct sense.
- Minor: style and spelling without a meaning change, repetition or awkward wording.
- Merging synonyms under one shared equivalent is complete.
- Short headword descriptions are labels evaluated with their equivalent. They
  need not repeat what the equivalent entails. Without an equivalent, the
  description must distinguish the sense.

The judge writes a reason for every row by default. Set `"reasons": "rejects-only"`
on the judge or label judge in `roles.json`, or pass `--judge-reasons rejects-only`
or `--label-judge-reasons rejects-only`. Pending rows then require a nonempty reason
and selected rows require `reason=""`; violating rows retry. Reason mode is part of
call and job identity, not decision freshness.

`--grade-all` is a proof option. Agreed rows also receive grades, which never alter
their agreement decisions. Literal judgment may still clear an unnecessary literal.
Report minor and wrong grades on agreed rows separately to measure shared
translator errors.

## Batching, workers and replay

A batch closes before the next article would exceed its budget: 130 body slots
(`--batch-body-slots`), 12 headwords (`--batch-headwords`) or 100,000 packet
characters (`--max-chars`). An article larger than a slot budget forms its own batch
and is never split. An article over its task packet character cap is rejected.
Body and headword tasks batch the same ordered packets separately, so small
articles fill body calls while headword calls stay within their own budget. A
packet with no slots for a task joins no batch for it. Body jobs are planned
before headword jobs. Judge batches are capped by serialized grouped characters
using `--max-chars`; an oversized row is sent alone.

Batch membership is call identity only. Slot hashes and freshness exclude it, so
regrouping does not stale finished decisions. Model-facing slot IDs are
request-local `article.slot` aliases. Code expands them to occurrence IDs before
validation and persistence and keeps the raw aliased request and response with
their hashes. Revision IDs and target source hashes stay in internal packets;
model requests omit them. `K_REQUEST_FORMAT_VERSION` versions request
serialization and affects only call identity.

`--workers` defaults to six concurrent batch jobs. A job requests its A and B
candidates and then judges disagreements. Results follow the planned order
regardless of completion order. Journal writes use unique sibling files and atomic
replacement. An exclusive `generate.lock` prevents concurrent runs in one journal.
On a fatal error, workers stop starting calls and queued jobs are cancelled.
Running calls finish and save successful responses for replay. A process killed
after a remote response but before saving it cannot guarantee exactly-once
execution.

Calls are named and checked by the hash of the exact request, including rows,
candidates and retry errors. They keep raw requests and responses, hashes, model
settings, membership and usage. Translator call names depend only on role settings,
request format, prompt and schema versions and the exact prompt and schema hash,
so changing the judge or `--grade-all` replays matching A/B calls. Changing timeout
or retries reuses paid calls; changing model, harness or reasoning makes a new call.
Changed source dependencies, policy or schema text or role settings create a new
job identity. Completed jobs replay their decisions, then regenerate any slots still needed by
the current requirements. Final pending decisions replay without new calls; to
re-evaluate them, use a new journal and store.

Audit jobs carry increasing sequence numbers. Results apply by sequence, then
filename, so resuming an older job cannot overwrite a newer decision.

## Retries and stops

Ordinary transport failures use the role's `retries` (default 2) with backoff of
1, 2, 4, ... seconds. Provider throttling, including HTTP 429, `rate_limit_error`,
"rate limit reached" and "too many requests", is `provider_rate_limit`. It uses the
role's `rate_limit_retries` (default 5, range 0 to 5) with backoff doubling from 10
seconds to a 120-second cap and jitter between half and the full delay. Backoff
releases the provider slot.

Usage or credit exhaustion is `provider_quota`, even with HTTP 429, and takes
precedence over rate-limit signals. Authentication failures (`provider_auth`, HTTP
401 or 403, or a not-logged-in result) and quota failures stop immediately. Their
detail names the harness, provider entry, error, status and a bounded, redacted
message, plus the `<harness> auth login` fix. Classification uses structured
harness provider errors; model output and free-form diagnostics never trigger a
quota stop.

Exhausted retries stop the whole run without writing pending decisions or
unavailable candidates. Failed transports never become replayable calls.
Successful calls stay in the journal and replay on resume.

`max_concurrency` in `roles.json`, or a flag such as `--judge-max-concurrency 2`,
limits concurrent requests per provider across all workers, roles and harnesses.
When several roles limit one provider, the smallest limit applies. The default is
unlimited. Retry and concurrency settings do not invalidate completed calls or job
identities.

`--spend-cap USD` stops a run when newly reported OpenRouter `usage.cost` reaches
the cap. It is off by default and does not charge replayed calls. A paid response
is saved before the stop. A response whose cost is not yet reported counts as
pending at its `harness_cost` estimate. Pending costs are refreshed at the end of
the run and on replay. The run fails closed when an estimate is missing, the
estimate total reaches the cap, or a cost is still unknown after the final
refresh. Running calls may exceed the cap, and timeouts can leave billing unknown.
Use OpenRouter account limits for a hard ceiling. Subscription usage is outside
the cap.

## Freshness

A decision is current while its freshness fingerprint matches the rebuilt slot
(see [the article model](article-model.md#english-occurrence-store)). Translation
policy versions are body 11 and headword 7. The generation response schema is
version 2. Judge request versions are 10, and 11 for literal batches; the judge
schema is version 3. Judge-only, validator-only and agreement changes do not
invalidate accepted decisions.

Slot text hashes the original source meaning tree. Added headword context is
advisory: it reaches new translations and judgments through the packet, but target
definition changes alone do not stale accepted headwords. Regrading accepted
answers against new context requires explicit selection. Source meaning IDs and
reviewed reference overrides still affect freshness. Unneeded headword links and
target examples or etymology affect neither prompts nor fingerprints. Numeric and
length checks, verified judge constraints and the grammatical relaxation for
English anchors add no freshness dependency.

## Reference overrides

`data/editorial/reference-overrides.json` holds reviewed corrections to upstream
reference targets. It is an array; each row contains `occurrence_id`, a one-based
`marker`, `expected` and `target` objects with `article_id` and nullable
`definition_id`, and nonempty `reviewer` and `reason`. Duplicate keys and malformed
rows fail closed. The file is empty until an editor confirms a correction.
[Unreviewed reference conflicts](reference-conflict-candidates.md) lists leads.

An override applies after source parsing and before target lookup. It replaces the
upstream pointer only when that pointer exactly matches `expected`; a mismatch
fails. A new source revision has a new occurrence ID and needs a new review. The
replacement must resolve to nonempty target meanings. Both task packets receive the
correction and its review provenance, and body target dependencies and affected
headword packet hashes include it. Exported Norwegian references keep the upstream
record; the override changes only the panel's target context. Conflicting targets
still produce pending rather than a guess.

## Qualifier approval

[The qualifier table](article-model.md#qualifier-table) needs approved English for
every whole label. Regenerate the inventory offline; this resets approval fields:

```bash
uv run --offline lexicon qualifiers generate \
  --articles-dir FREEZE/articles \
  --output /tmp/qualifier-inventory.json
```

Approve every label through the panel:

```bash
uv run --offline lexicon qualifiers approve \
  --articles-dir FREEZE/articles \
  --output src/norsk_lexicon/resources/policy/ordbokene_qualifiers.json \
  --journal EVIDENCE/label-run \
  --evidence EVIDENCE/labels.json
```

Each label receives up to five complete Norwegian sample definitions. Translators A
and B use the same role configuration and overrides as generation, and B never
sees A. Exact nonnull agreement approves A. Disagreements go to the label judge,
which selects a correct or minor candidate or leaves the label pending. It cannot
write replacement English. Syntax and coverage failures retry once. Label approval
puts the label policy once in the prompt header, without the body translation
policy, so body policy changes keep label-judge replay. Labels use lowercase
initials and a final colon. Label prompt version 2 separates form, whole-label
meaning and worked examples, distinguishes historical referents from obsolete word
usage, keeps evaluative labels and requires natural grammar labels.

`src/norsk_lexicon/resources/policy/ordbokene_qualifier_reviews.json` holds reviewed corrections keyed by
exact phrase, concept IDs and frame, with replacement English, reviewer and reason.
Approval rejects unknown or duplicate keys before any call. After the panel,
corrections set the decision to `reviewed` and record the review in the table and
evidence, keeping the panel candidates, judgments and receipts. Wording corrections
such as mest → mostly live in this file, not in the prompt.

The table records approved `english` and compact provenance with models, reasoning
and request and response hashes. Pending entries keep null English with a reason;
labels the panel has not reached are marked `awaiting panel`. The evidence file
records samples, both candidates, judge choices and reasons, mapping and receipts.
Raw requests and responses stay in the journal. Calls replay by exact request hash,
and a quota failure stops immediately so the same command resumes. Writes are
atomic and keep the full inventory.

Body prompts receive only the qualifier phrase, concept IDs, frame and approved
English through an explicit allowlist. Dependency hashes cover the complete row.
Pending labels still require the model path.

## Decisions and audit trail

Each store row records its occurrence ID, accepted English, provenance and one
freshness fingerprint. How the panel reached the text (agreed, judged or
deterministic, and by which models) is kept only in the audit trail. Rows without
English keep their pending reason, because export publishes it as
`translation_reason`. Accepted English never contains a judge's reason.

Only accepted English replaces stored English. When the panel returns none, the
existing row stays unchanged, including its fingerprint, so stale text still reads as
stale. This holds for every row, whatever its provenance.

The ignored local `data/english/generated/audit/` keeps marked candidates,
validation outcomes, packet and dependency hashes, schema versions, receipts,
judgments, reasons and anonymous mappings. `data/english/generated/calls/` keeps
exact request replay. Keep both to resume work. Export reads only the shards.
