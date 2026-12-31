# Article and Export JSON Schema

This repo has an article cache and an export layer, plus a tracked editorial layer:

- `data/editorial/words/*.json`, Editorial words validated by [editorial-word.schema.json](../src/norsk_lexicon/resources/schemas/editorial-word.schema.json).
- `data/editorial/definition-order.csv`, editorial definition order for Ordbøkene articles.
- `data/articles/{article_id}.json` — mutable Ordbokene article cache, enriched in place.
- `data/articles/.published-list` — publication list for the same cache snapshot.
- `data/export/lemma/{article_id}.json` — exported release/import payload for Ordbøkene entries.
- `data/export/editorial/{editorial_id}.json` — exported release/import payload for Editorial words (see [Editorial words](#editorial-words)).

Export attaches audio metadata from the voice manifest to the lemma payload. MP3
files and manifests live under
`data/export/audio/`.

The current exported lemma payload is **export schema v7**. See
[export.schema.json](../src/norsk_lexicon/resources/schemas/export.schema.json) for the contract.

## Article Cache Schema

One file per Bokmålsordboka article. Filename is `{article_id}.json`.

## Top-level fields

```jsonc
{
  "article_id": 51585,          // integer, unique
  "submitted": "2021-01-19",    // ISO datetime string
  "suggest": ["simultan"],      // search suggestions
  "lemmas": [ /* see below */ ],
  "body": { /* definitions, examples, original pronunciation hints */ },
  "to_index": ["simultan"],     // additional index forms
  "author": "...",
  "edit_state": "Eksisterende",
  "status": 8,
  "updated": "2022-02-23"
}
```

## Lemma

```jsonc
{
  "lemma": "simultan",
  "id": 59300,
  "hgno": 0,                     // homograph number (0 = primary)
  "inflection_class": "a1",
  "split_inf": false,
  "audio": {
    "lemma": [
      {
        "type": "tts",
        "provider": "google",
        "voice": "nb-NO-Chirp3-HD-Aoede",
        "language_code": "nb-NO",
        "format": "mp3",
        "file": "9e1c4b4f2a7d.mp3",
        "path": "audio/lemma/google/nb-NO-Chirp3-HD-Aoede/9e1c4b4f2a7d.mp3",
        "url": "https://media.umebocchi.com/audio/lemma/google/nb-NO-Chirp3-HD-Aoede/9e1c4b4f2a7d.mp3",
        "text": "simultan",
        "source": "generated",
        "content_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "pronunciation_source": "nb_uttale",
        "tone_status": "known",
        "tone": 1
      }
    ]
  },

  // Added by pronunciation pipeline — copied from the canonical base-form inflection:
  "pronunciation": [
    {
      "sampa":  "sI$mu0l$\"tA:n", // X-SAMPA from NB Uttale
      "ipa":    "ˈsɪmʉlˌtɑːn",   // IPA (ˈ = primary stress, ˌ = secondary stress)
      "tone":   1,                 // pitch accent: 1, 2, or null (see below)
      "tone_status": "known",       // known, none, or unknown
      "tone_label": "Accent 1",     // learner-facing display label; absent when tone is null
      "source": "nb_uttale"        // see source values below
    }
  ],

  "paradigm_info": [ /* see below */ ],

  // Added by translation pipeline:
  "en_translation": {
    "primary": "simultaneous",
    "secondary": ["concurrent"],
    "notes": "adjective, describing things happening at the same time"
  }
}
```

## Paradigm info

```jsonc
{
  "from": "2014-01-01",
  "to": null,                    // null = currently active paradigm
  "tags": ["ADJ"],               // POS tags: NOUN, VERB, ADJ, ADV, PRON, …
  "inflection_group": "ADJ_regular",
  "paradigm_id": 441,
  "standardisation": "STANDARD",
  "inflection": [ /* see below */ ]
}
```

## Inflection (wordform)

```jsonc
{
  "tags": ["Pos", "Masc/Fem", "Ind", "Sing"],
  "word_form": "simultan",       // null for some paradigm slots (no form exists)

  // Added by pronunciation pipeline (absent if word_form is null):
  "pronunciation": [
    {
      "sampa":  "sI$mu0l$\"tA:n",
      "ipa":    "ˈsɪmʉlˌtɑːn",
      "tone":   1,
      "tone_status": "known",
      "tone_label": "Accent 1",
      "source": "nb_uttale"
    }
  ]
}
```

Fallback model entries are marked as review candidates because generated
pronunciations can miss stress, vowels, or pitch accent:

```jsonc
{
  "pronunciation": [
    {
      "sampa":  null,
      "ipa":    "ˈhʉn",
      "tone":   1,
      "tone_status": "known",
      "tone_label": "Accent 1",
      "source": "nb_g2p",
      "prosody_trusted": false,
      "needs_review": true
    }
  ]
}
```

## Pronunciation field reference

| Field    | Type            | Notes |
|----------|-----------------|-------|
| `sampa`  | string or null  | X-SAMPA from NB Uttale. |
| `ipa`    | string          | IPA with `ˈ` primary stress and `ˌ` secondary stress. No tone diacritics — tone is the integer field below. |
| `tone`   | 1, 2, or null   | Norwegian pitch accent. |
| `tone_status` | string | `known` when `tone` is 1 or 2; `none` when trusted NB data has no tone 1/2 marker; `unknown` when model fallback has no tone 1/2 marker. |
| `tone_label` | string or absent | Learner-facing label: `Accent 1` or `Accent 2`. Absent when `tone` is null. |
| `source` | string          | See table below. |
| `prosody_trusted` | boolean or absent | `false` when pronunciation was copied from a related lexical form rather than matched exactly. |
| `needs_review` | boolean or absent | `true` when the entry should not be treated as learner-trustworthy without review. |

## Source values

| `source`             | Meaning |
|----------------------|---------|
| `nb_uttale`          | Direct match in NB Uttale leksika (`e_written_pronunciation_lexicon.csv`) |
| `nb_uttale_newwords` | Match in NB Uttale 2022 additions (`newwords_2022.csv`) |
| `editorial` | Optional manually authored pronunciation on an editorial word. |
| `nb_g2p`             | Fallback transcription from NB's `nb-g2p` model. Marked `prosody_trusted=false`, `needs_review=true`. |

## Export schema v7

[export.schema.json](../src/norsk_lexicon/resources/schemas/export.schema.json) is the machine-readable contract.
Every file has `schema_version: 7`, `lemmas` and recursive `definitions`.
The `id` object has `source: "ordbokene"` or `source: "editorial"` and a numeric `value`.
Norwegian source order and rendering are unchanged.

| Field | Value |
| --- | --- |
| `points_to` | Shell articles only: nonempty ordered list of `{article_id, lemma}` sub-article pointers. |
| `lemmas[].headword` | `{ "senses": [{ "meaning_id": string or null, "translation": string }], "literal"?: string or null }`, or null when pending. Shell lemmas omit this field. |
| `lemmas[].translation_status` | `editorial`, `generated`, `pending` or `stale`. Shell lemmas omit this field because they have no headword English. |
| `definitions[].source_id` | Source definition ID, or null. |
| `definitions[].path` | Source element path, such as `0/3/1`. |
| `definitions[].elements` | Ordered `Meaning`, `Explanation`, `Example`, `CompoundList` and `FixedExpression` nodes. Child meanings have their own `elements`. |
| `Explanation.content` | Norwegian inline text and, when applicable, nullable `translation` and `translation_status`. |
| `Example.quote` | Norwegian inline quote and, when applicable, nullable `translation` and `translation_status`. |
| `Example.clarification` | Optional separate inline text with its own translation. |
| `enrichments.curated_sense_order` | Optional editorial display order of meaning paths. Arrays stay in source order. |

A shell article has no nonempty explanation or example in its own recursive
meaning tree and retains named sub-articles. It exports `points_to` in source
order, with duplicate article/lemma pairs removed. Each pointer names a direct
retained sub-article, not a descendant inside that child's body. Shell lemmas omit
headword English and translation status because the shell's word has no meaning of
its own. The English lives on the sub-articles, which are exported entries. Their
Norwegian lemma, word forms, pronunciation, audio and frequency metadata remain
available for resolving inflected forms. Articles with their own meanings,
including example-only meanings, omit `points_to` and keep the ordinary headword
contract. Empty articles without named sub-articles also keep that contract.

After applying the ranked list, `frequency` passes a shell's lowest nonnull lemma rank to
each pointed-to article/lemma pair present in the export. Lowest rank wins across
parents and the child's own rank. Unranked parents and missing targets do
nothing.
Nested shell pointers propagate until ranks stop changing, including cycles;
source/file order does not affect the result. Every run recomputes ranks from the
current list before handover, so removed rows leave no stale inherited rank.
Dry-run counts include inherited ranks without writing export files. `release` uses the same stage before checksums and archiving.

Exported headwords contain `{senses: [{meaning_id, translation}], literal?}`.
Each translation is composed at export as `equivalent + " (" + description + ")"`
whenever both components exist, including unique equivalents. A null or absent
description leaves the equivalent alone; a null equivalent leaves the description
alone. Spelling, capitalization, semicolon strings, sense order and meaning IDs
remain verbatim. Whole-word senses without source meanings use a null meaning ID.
The stored panel format still uses equivalent and description, with unchanged
prompt and schema versions. Export never emits gloss, equivalent or description.
Shell headwords are omitted because a shell's word has no meaning of its own. The
English lives on the sub-articles, which are exported entries. Authored flat English still projects verbatim as a whole-word sense. See
[the Phase A report](schema7-phase-a-report.md) for the earlier migration.
Fixed-expression headwords additionally contain nullable `literal`, a separate English
word-by-word image gloss of at most 500 characters. Ordinary headwords omit it.
Literal must be nonempty when present and differ from every gloss item after case
and whitespace normalization. Shared-image or nonfigurative expressions use null.
It follows the dictionary convention of a separate "lit." parenthesis, rather than
adding literal words to the free translation.
Stored descriptions contain one to four words, or an editorial null label;
equivalents are nonempty strings of at most 500 characters or null.
Generated text objects also contain `english_segments` with `Text`, `Reference`
and approved `Qualifier` segments. Every Reference segment requires a nonempty, unique `reference_indices` array of
zero-based indices into the Norwegian reference list, even when English reorders
them. One English span may carry several indices and is emitted once. All linked
Norwegian references keep their own identities and share that `english_span`.
For example, `greie, klare, stå` may export as
`{"type": "Reference", "text": "pass", "reference_indices": [0, 1, 2]}`.
Schema v6 removes singular `reference_index`; there is no compatibility field. Pending
text objects may include `translation_reason`.

Empty source explanations retain their ordered nodes without translation fields; empty
example clarifications are omitted. Neither creates a translation occurrence or counts
as definition content.

A missing English value is null with status `pending`; empty strings are not
translation values. English has `generated` or `editorial` provenance.
Legacy English and its import command have been removed.
Embedded `display_article` snapshots retain their local Norwegian source. Each field
uses its own stored English first, then the current child's English at the same
address or a unique source-identical field of the same kind. Matching requires
identical text, segments and reference metadata; headwords require identical lemma
text and display. Generation targets copy fields without a source-identical child
field using the parent article's revision and placement path. Pending or rejected
translations remain pending.
`primary_translation`, inferred explanation `kind`, derived `see_also` and
Ordbøkene `cross_reference` are removed. Authored editorial `cross_reference`
remains editorial metadata. Forms, pronunciation, audio, frequency and aliases
keep their existing content and names.

Segments have `type` and Norwegian `text`. Types are `Text`, `Reference`,
`Qualifier`, `Fraction`, `UsageNote`, `EmbeddedQuote`, `LanguageTag`, `Superscript`,
`Subscript` and `Pronunciation`. Scoped segments contain child `segments`.
Text retains concept ID/class when applicable; qualifiers retain ordered concept
IDs and their complete literal frame. Fractions retain numerator and denominator.
A reference retains target article/definition IDs, lemmas and optional display form.

Rendered text objects can also contain `references` and `quote_insets`.
Each reference has `article_id`, nullable `definition_id`, `lemmas`, nullable
`word_form`, Norwegian `text`, half-open character offsets `start` and `end`,
a unique `occurrence_id` and `english_span`, either null or a half-open
`[start, end]` pair computed from validated English markers.
Repeated links remain separate. Clarification links have their own offsets.
An occurrence ID serializes namespace, article/editorial ID, source revision,
occurrence kind, path and position. A reference appends `#reference/N`.

English comes exclusively from the [occurrence store](article-model.md#english-occurrence-store).
Headwords use `lemmas` and their zero-based lemma position for all articles,
including entries without source lemma IDs. There is no text-based recovery or
fallback from definition English to a headword. Old export English cannot affect
a rebuild. Export attaches audio from the voice manifest; frequency is computed
after export.

## Word-form tag cleaning

`paradigms[].rows[].tags` carries morphology and source metadata. Ordinary word-class tags are removed; the `EXPR` marker is retained for compatibility. This section documents what Ordbokene emits and how `build_lemma` cleans it.

### Source tags (as emitted by Ordbokene)

Each paradigm carries its word-class tag in `paradigm_info.tags`, and each inflection row carries morphology in `inflection.tags`. The two are mixed into one tag list during build, so cleaning is what separates them.

**Word-class tags** (`paradigm_info.tags`) use the canonical set `NOUN VERB ADJ ADV PREP PRON CONJ INTERJ DET NUM ABBR SYM PREFIX` plus Universal Dependencies variants that Ordbokene emits in place of the canonical form:

| UD variant | Canonical | Meaning |
| --- | --- | --- |
| `ADP` | `PREP` | adposition (preposition in Norwegian) |
| `CCONJ` / `SCONJ` | `CONJ` | coordinating / subordinating conjunction |
| `INTJ` | `INTERJ` | interjection |
| `PROPN` | `NOUN` | proper noun |
| `PFX` / `COMPPFX` | `PREFIX` | prefix |
| `X` | — | other (rare; falls back to `UNKNOWN`) |

**Morphology tags** (`inflection.tags`) are grammatical features. Ordbokene's vocabulary, observed across the export:

| Feature | Tags |
| --- | --- |
| Gender | `Masc`, `Fem`, `Neuter`, `Masc/Fem` (+ source variants `mask`/`fem`/`nøyt`/`Nøyt`) |
| Number | `Sing`, `Plur` |
| Definiteness | `Ind`, `Def` |
| Degree | `Pos`, `Cmp`, `Sup` |
| Verb form | `Inf`, `Pres`, `Past`, `Imp`, `Pass`, `<PerfPart>`, `<PresPart>`, `<SPass>` |
| Verb class | `v1`, `v2`, `v3`, `v4` (+ a redundant `verb` echo, often bundled as `verb, v2`) |
| Noun declension class | `m1`–`m3`, `n1`–`n3`, `f1`, `m.`, `n.`, `f.` (+ combinations like `m1, f1`) |
| Adjective class | `a1`–`a5` (+ combinations) |
| Pronoun / determiner | `Nom`, `Acc`, `Poss`, `Prs`, `Hum`, `Dem`, `Quant`, `Int`, `Refl`, `Rcp`, `Intens`, `Ord` (person is `1`/`2`/`3`) |
| Other / metadata | `Uninfl`, `EXPR`, `ABBR`, `PFX`, `COMPPFX`, `prop`, `i sms.`, `<ADJ>`, `<ADV>` |

### Cleaning steps

For Ordbøkene lemmas, POS comes from an expression marker or recognized paradigm
tag, then the article word class, inflection class, expression spelling, and
recognized paradigm group, in that order. Without usable evidence it is `UNKNOWN`.

`build_lemma` (`src/norsk_lexicon/application/operations/export/build.py` `_source_morphology_tags`) strips ordinary word-class tags before export so the POS lives on `lemmas[].pos`. The `EXPR` compatibility marker is retained in word forms. Steps, in order:

1. **Normalize UD aliases** (`UD_TAG_ALIASES`): `ADP→PREP`, `CCONJ→CONJ`, `SCONJ→CONJ`, `INTJ→INTERJ`, `PROPN→NOUN`. Applied first so the POS detector (line 99) and the morphology cleaner agree on a canonical tag.
2. **Drop POS tags.** After aliasing, drop anything in `KNOWN_POS` (the canonical POS set) or the residual Universal Dependencies UPOS set `UD_UPOS` (`ADJ ADP ADV AUX CCONJ DET INTJ NOUN NUM PART PRON PROPN PUNCT SCONJ SYM VERB X`). This is what prevents opaque labels like `ADP`/`SYM`/`INTJ` leaking into the inflection table.
3. **Map gender variants** (`MORPHOLOGY_TAGS`): `nøyt→Neuter`, `mask→Masc`, `fem→Fem`, …

The redundant `verb` echo and Ordbokene declension-class markers (`v1`–`v4`, `m1`–`m3`, `a1`–`a5`, …) are **not** stripped here. `verb` is frequently bundled into a compound tag string (`"verb, v2"`) that also carries the verb-class signal, and bare `verb` always co-occurs with a tense tag, so removing it at the data layer would risk losing information for no display benefit.

After cleaning, `tags_json` contains the morphology/feature tags and declension-class markers from the table above. Ordinary POS tags are removed; `EXPR` remains as a compatibility marker.

### Non-inflecting lemmas keep a self-form

Prepositions, conjunctions, interjections, symbols, and numerals have no inflection rows, so `build_lemma` adds the lemma itself as a word form to carry base pronunciation. After cleaning, this self-form can have `tags_json: []`. It must be kept: the lemma's IPA is on the word form whose `word_form == lemma`, and for a non-inflecting lemma that self-form is the sole carrier. An empty `tags_json` is valid.

## Audio field reference

Export attaches audio metadata from the voice manifest to `data/export/lemma/`. MP3s and manifests live under
`data/export/audio/`.

| Field | Type | Notes |
|-------|------|-------|
| `type` | string | `tts` for generated text-to-speech audio. |
| `provider` | string | `google` for Google Cloud Text-to-Speech. |
| `voice` | string | Provider voice name used to generate the file. |
| `language_code` | string | BCP-47 language code, normally `nb-NO`. |
| `format` | string | `mp3` for release audio. |
| `file` | string | Stable MP3 filename only. Resolve to a full path using the manifest or the convention below. |
| `path` | string | Host-free object key, `audio/lemma/{provider}/{voice}/{file}`. Portable; prepend any media host. |
| `url` | string | Ready-to-use absolute URL (`https://media.umebocchi.com/` + `path`). Convenience; if the host moves, the data is re-exported. |
| `text` | string | Text sent to TTS. |
| `source` | string | `generated`; not human-recorded audio. |
| `content_sha256` | string | SHA-256 checksum of the generated MP3. Verify integrity before serving. |
| `pronunciation_source` | string or absent | Pronunciation data source associated with the lemma. |
| `tone_status` | string or absent | Copied from trusted/fallback pronunciation metadata. |
| `tone` | 1, 2, or absent | Copied when known; audio is not guaranteed tone-controlled. |

## Importing audio

### Release archive layout

The audio release asset (`norsk-lemma-audio-google-{version}.tar.gz`) unpacks to:

```
README.md
LICENSE
LICENSE-DATA.md
NOTICE
audio/
  manifest-google-{voice}/
  lemma/
    google/
      {voice}/
        {sha256_prefix}.mp3   # one file per unique (text, tone) pair
```

### Resolving audio to a URL

Each audio entry already carries the resolved location:

- `url` — the absolute, ready-to-fetch URL. Use this directly.
- `path` — the host-free key, in case you serve the MP3s from a different host:
  `media_base + "/" + path`.

For on-disk resolution, `path` is rooted differently depending on where you are:

```
repo working tree:   data/export/{path}  →  data/export/audio/lemma/google/{voice}/...mp3
audio archive:        {path}      →  audio/lemma/google/{voice}/...mp3   (archive root)
```

The audio archive places audio at `audio/lemma/...` from its root, so `path`
resolves directly there. The dictionary release contains article JSON, not MP3s.

The `file` field is a stable content-addressed name (SHA-256 of `provider|voice|language_code|text|tone_status|tone`). It does not change if the same word is re-synthesized with the same parameters, so `url`/`path` are equally stable.

### Manifest

`data/export/audio/manifest-google-{voice}/` lists every synthesized file. It is stored
as `header.json` (the top-level keys below) plus 128 sorted JSONL shards of `items`;
`load_manifest` returns the combined object:

```jsonc
{
  "provider": "google",
  "voice": "nb-NO-Chirp3-HD-Aoede",
  "language_code": "nb-NO",
  "format": "mp3",
  "items": [
    {
      "text": "simultan",
      "file": "9e1c4b4f2a7d.mp3",
      "path": "audio/lemma/google/nb-NO-Chirp3-HD-Aoede/9e1c4b4f2a7d.mp3",
      "url": "https://media.umebocchi.com/audio/lemma/google/nb-NO-Chirp3-HD-Aoede/9e1c4b4f2a7d.mp3",
      "article_ids": [51585],
      "source_lemma_ids": [59300],
      "pronunciation_source": "nb_uttale",
      "tone_status": "known",
      "tone": 1,
      "content_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    }
  ]
}
```

Use the manifest to:
- Build a lookup table from `file` → `path` without reading every lemma JSON
- Verify file integrity (`content_sha256`)
- Enumerate all audio files for bulk import or CDN upload

### Choosing which JSON to import

| Use case | Import from |
|----------|-------------|
| Dictionary with audio metadata | `data/export/lemma/` after export reads the voice manifest |
| Serve audio from CDN / object storage | Copy `data/export/audio/lemma/` tree; use `path` from manifest as the object key |

### Tonal homographs

Words with two tones (e.g. `tanken` — the thought vs the tank) produce two separate
MP3 files with different filenames. Each lemma entry in the enriched JSON carries its
own `audio.lemma[]` pointing to the correct file for that definition. Match on `tone` when
displaying to learners.

## Pitch accent (tone)

Norwegian Bokmål has two lexical tones (tonelag) that distinguish minimal pairs:

- **Tone 1** — single pitch peak. Stored as `"tone": 1`.
- **Tone 2** — double pitch peak. Stored as `"tone": 2`.
- **No tone marker in trusted data** — stored as `"tone": null`,
  `"tone_status": "none"`.
- **Unknown model tone** — stored as `"tone": null`, `"tone_status": "unknown"`.
- **No third learner tone** — NoFAbet `3` means secondary stress, which stays in
  `ipa` as `ˌ` and is not represented in the `tone` field.

The IPA string does **not** include a tone diacritic — there is no universal standard
for Norwegian tone representation in IPA (sources use grave/circumflex, superscript
¹/², or tone letters). The integer field is unambiguous and lets the rendering layer
choose the convention:

- Recommended learner display: label or superscript — `Accent 1` / `Accent 2`, or
  `¹bønder` / `²bønner`
- Phonological notation: `bønder` [L̂HL] vs `bønner` [LHL]
- TTS engines assign tone from their own dictionaries. IPA phoneme injection via SSML
  does not control Norwegian tonelag reliably.

Example minimal pair: `bønder` "farmers" (tone 1) vs `bønner` "beans" (tone 2).
Both have `ipa: "ˈbœnər"` — only `tone` differs.

For learner-facing UI:

- Use `tone_label` directly when present
- Show `tone_status: none` as no accent label
- Show `tone_status: unknown` as unknown/unverified accent
- Do not surface secondary stress as tonal information

## Body pronunciation

`body.pronunciation[]` entries are the original Norwegian phonetic respelling from
Ordbøkene (~4,500 articles). Not IPA, not SAMPA. Preserved as-is; separate from the
`pronunciation` field added by this pipeline.

## Frequency rank

Each exported lemma carries a `frequency_rank`: its position among the 6,000 most
common words in Norwegian books and newspapers since 2010. The `frequency` stage writes
it from `data/frequency/ranks.csv`. The list is ours, built from CC0 word counts, and
carries the same CC BY 4.0 licence as the article. See
[data/frequency/README.md](../data/frequency/README.md).

| Field | Type | Meaning |
|-------|------|---------|
| `frequency_rank` | integer or null | **1 = most frequent.** `null` when the lemma is not in the list. |

Entries that share a spelling and POS are separate rows in the list, so a rare
homograph stays `null`:

```jsonc
{ "lemma": "være", "pos": "VERB", "hgno": 2, "frequency_rank": null }
```

To pick the most frequent words, sort by ascending `frequency_rank` and ignore `null`.

## Editorial words

The source is one JSON file per entry in `data/editorial/words/`. The pipeline
validates it with the Draft 2020-12 [JSON Schema](../src/norsk_lexicon/resources/schemas/editorial-word.schema.json),
then writes `data/export/editorial/{editorial_id}.json`: export schema v7 with
`id: {"source": "editorial", "value": <editorial_id>}` and without
`lemmas[].source_lemma_id`. See
[how to add an entry](editorial-words.md#add-a-word).

Required source fields are `editorial_id`, `lemma`, `pos`,
`primary_translation`, `word_forms`, and `definitions`. Text must contain a
non-whitespace character. There must be at least one form and definition;
every form requires `word_form` and a `tags_json` string array. Forms must
include the lemma itself. Every definition requires Norwegian `text` and
English `translation`. An entry with a `prop` form is a place name: every
definition `translation` must start with `primary_translation` (its English
name), a comma and a space, then a description (`"China, a country in East
Asia"`); the loader rejects anything else. Unknown fields are rejected, including authored
`frequency_rank`. Frequency comes from the ranked list, never the source.

Optional fields are `hgno`, `is_sub_article`, `cross_reference`, top-level `audio`, each definition's
`examples`, and each form's `pronunciation`. The schema documents their shapes.
The exporter supplies `hgno: 1`, `is_sub_article: false`, `cross_reference: null`,
and empty pronunciation/example arrays when absent. The
remaining lemma, definition and form fields match Ordbøkene exports.
Use `NOUN` with the `prop` form tag for proper nouns; `PROPN` is not a canonical
export POS. Abbreviations export as `ABBR`, symbols as `SYM`, and prefixes as `PREFIX`.
When no POS tag or article word class applies, recognized inflection classes
supply the POS; multi-word and bracketed alternation spellings fall back to
`EXPR`. Finally, a recognized paradigm group supplies the POS using the same
aliases as tags; `UNKNOWN` remains for source entries without usable evidence.
Cross-references supplement the translated definition, rather than
turning the entry into a definition-free redirect. A `cross_reference` to an
Ordbøkene word is `{ "article_id", "lemma" }` (an Ordbøkene article id, as on
Ordbøkene exports); one to another Editorial word is `{ "editorial_id", "lemma" }`, and
the loader checks that the Editorial word exists and has that lemma.

Identity is `editorial_id`: a positive JSON integer (at most 2,147,483,647, so it
fits a signed 32-bit SQL integer), unique across the source directory. It only
means something inside the Editorial source and never looks like an Ordbøkene id.
The file name is free and carries no identity, so renaming a file or fixing a
spelling keeps the word. Ids are never renumbered or reused:
`data/editorial/words/ids.lock` lists every assigned id as `<editorial_id> <lemma>`, and
a test fails when a locked id no longer exists or a word is not in the lock.
`data/frequency/ranks.csv` names an editorial word as `editorial:<editorial_id>` (Kina is `editorial:1`).

Export validates the entire source before any export writes. It regenerates
every Editorial word even during limited or forced exports and keeps frequency
fields from the existing `data/export/editorial/` file for unchanged spelling,
homograph and POS. `frequency` rejects entries in the wrong namespace directory.
An initial export needs `frequency` to apply its
rank. Ordinary export does not delete stale files; removing a word
is not supported, because its id stays locked.

Editorial words can include audio and pronunciation.
Export makes no model or paid synthesis calls. Release archives carry the
Editorial words in `editorial/` beside `lemma/`. An importer must read that
directory and key these entries by `id.source` and `id.value`. Proper nouns use
`NOUN` with the `prop` word-form tag.

## Refresh report

`lexicon editorial-report` reads both export directories, `data/editorial/`, `ranks.csv` and the
article cache, and prints JSON:

- `editorial_words_in_ordbokene`: Editorial words whose exact spelling and POS now also
  exist in an Ordbøkene export: `editorial_id`, lemma, POS and the matching
  `article_id:lemma_id` ids.
- `missing_entry_ids`: `ranks.csv` rows (`article_id:lemma_id` or
  `editorial:<editorial_id>`) absent from the exports.
- `definition_order_problems`: rows whose article is missing from the cache, or whose
  listed definition ids it no longer has.

It writes nothing; the owner decides each finding.

## Search aliases

`data/editorial/aliases.csv` owns `alias,target,note` rows. Targets are Ordbøkene
`<article_id>:<lemma_id>` identities or `editorial:<id>`. Export validates every target
against the current source before writing, rejects aliases matching the target's
lemma or word forms with case folding, and rejects duplicate alias-to-target pairs
with case folding. The same spelling may target multiple distinct lemmas.

`export` and `build` read this file by default; `--aliases-path` selects another
CSV for an isolated source. Each target's exported lemma receives `aliases`, in
CSV order. Removing a row removes that spelling on re-export. `editorial-report` lists
rows whose targets no longer appear in the export under `missing_alias_targets`.


### Definition structure and source text

Each meaning contains ordered `elements`, including explanations, examples and
nested meanings. Usage labels, pointers, and contrast notes retain their source
position. All referenced spelling variants and Norwegian whitespace remain visible.
The machine-readable contract is [export.schema.json](../src/norsk_lexicon/resources/schemas/export.schema.json).

Visible `jamfør` words and all links remain at their source positions.

## Curated definition order

Example-only source definition nodes retain their source ID and example elements.
Empty source wrappers retain their children and position.
The exporter does not invent Norwegian explanation text.
Generation selects their pending examples; empty definition text does not need
an English translation.

`export` reads `data/editorial/definition-order.csv` by default.
Pass `--definition-order-csv PATH` to select another file containing
the curated editorial layer, a UTF-8 CSV with the header
`article_id,source_ids`. The `source_ids` cell is a whitespace-separated list of
positive source IDs, for example `42,"7 2 9"`. Each listed article must exist and
each row must list every display-level source ID exactly once. The display level is
the first nonempty level after traversing empty wrappers. Text-bearing parents and
example-only nodes remain meanings. Duplicate source IDs at that level make a
curated row ambiguous and are rejected. Unknown IDs,
duplicate article rows, duplicate source IDs, and incomplete lists are rejected
before writing exports. Articles without a CSV row omit `enrichments.curated_sense_order`.
The tracked CSV is empty until an order is chosen.

The field is an editorial layer. A consumer may use it to display definitions
in curated order while preserving explanation and child order.
The exported `definitions` array always stays in Ordbøkene's order. Norwegian
text belongs to Ordbøkene; English and curated display order belong to this project.

## Grouped export and enrichment

Each source meaning retains its path and ordered elements, including explanations,
examples and child meanings. Source IDs can repeat. An example follows its
preceding explanation in the same meaning, if any.

Usage IDs, quote insets, xrefs and `sub_definition` remain available. Empty
wrappers and example-only meanings stay in the tree. Editorial sources retain their authored flat format;
export projects each definition as a meaning with one explanation.

The workflow is fetch → pronounce → generate → export. Generation writes
occurrence decisions with receipts through the pipeline
described in [generation.md](generation.md).
