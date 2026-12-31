# Norwegian article model

This document describes how Norwegian source articles are parsed, how English is
stored by occurrence, and how export combines the two. English generation is in
[generation.md](generation.md). Export field meanings are in [schema.md](schema.md).

## Source model

`parse_article(raw, concepts)` produces frozen `Article` and `Meaning` nodes. The
model contains no English. Explanations, example quotes and clarifications contain
ordered segments. `render_norwegian` keeps source spelling, whitespace, reference
anchors and half-open Python character offsets.

Every Ordbøkene source meaning becomes a recursive meaning node with ordered
explanations, examples and child meanings. Example-only meanings and empty wrappers
stay nodes. Source paths and positions distinguish repeated IDs and repeated text.
`definition_order` changes display order only.

Every `article_ref` becomes one `Reference` with target article ID, optional
definition ID, source lemmas and display form. Visible words such as `se`, `jamfør`
and `til forskjell fra` stay text. The model has no reference roles, explanation
kinds, inferred redirects or derived see-also lists. Translation packets classify
each reference occurrence separately. The authored editorial `cross_reference`
passes through as editorial metadata.

Concepts expand to unchanged Norwegian using the 424-entry enriched catalog packaged in
`src/norsk_lexicon/resources/policy/ordbokene_concepts_bm_enriched.json`. Classes come from the frozen
upstream catalog; expansions come from `src/norsk_lexicon/resources/policy/ordbokene_concepts_bm.json`.
Unknown shapes, concepts, unused items, missing targets and malformed fractions
fail closed with `SourceMarkupError`, which names the article ID and source path.
A failed parse blocks the whole article. See the
[edge-case catalog](article-model-edge-cases.md) for every diagnostic.

`Fraction`, `UsageNote`, `EmbeddedQuote`, `LanguageTag`, `Superscript`,
`Subscript` and `Pronunciation` keep source formatting. Meaning nodes keep source
IDs, paths, positions, child meanings and example-only nodes. Retained source
elements, xrefs, usage and context flags stay explicit. Source payloads are
recursively frozen. Each sub-article has one owner: `iter_exploded` gives
standalone child files precedence over inline bodies.

### Lemma-less sub-articles

A child-to-parent `Se:` link cannot name an expression. A lemma-less record gets a
name only from a source `sub_article` element naming that child ID, or from a source
`referers` entry pairing the referring article ID with its spelling. English never
supplies a Norwegian name. Retired lemma-less records are not revived.
[Withheld articles](withheld-articles.md) lists the records without a verified
headword.

Inherited names carry source POS evidence. Inline `sub_article` elements contribute
their word class and lemma paradigm tags; an inline element without a word class
defaults to `EXPR`. A multi-word referer spelling supplies `EXPR`; a single-word
referer uses only tags from the parent homonym identified by `hgno`. POS fallback
uses article word class, inflection class, expression spelling and paradigm group
when no POS-bearing lemma tag exists. See [the schema](schema.md#cleaning-steps).

## Article cache

`data/articles/{article_id}.json` holds one Bokmålsordboka article per file. The
cache is mutable: `pronounce` enriches it in place. Its publication list is
`data/articles/.published-list`; `fetch` prints a migration command for an older
list beside the cache. Audio metadata comes from the voice manifest at export. It
holds no English.

```jsonc
{
  "article_id": 51585,
  "submitted": "2021-01-19",
  "suggest": ["simultan"],
  "lemmas": [
    {
      "lemma": "simultan",
      "id": 59300,
      "hgno": 0,                  // homograph number
      "inflection_class": "a1",
      "split_inf": false,
      "pronunciation": [ /* copied from the canonical base form */ ],
      "paradigm_info": [
        {
          "from": "2014-01-01",
          "to": null,             // null = active paradigm
          "tags": ["ADJ"],        // word-class tags
          "inflection_group": "ADJ_regular",
          "paradigm_id": 441,
          "standardisation": "STANDARD",
          "inflection": [
            {
              "tags": ["Pos", "Masc/Fem", "Ind", "Sing"],
              "word_form": "simultan",   // null when no form exists
              "pronunciation": [ /* see schema.md#pronunciation */ ]
            }
          ]
        }
      ]
    }
  ],
  "body": { /* definitions, examples, original pronunciation hints */ },
  "to_index": ["simultan"],
  "author": "...",
  "edit_state": "Eksisterende",
  "status": 8,
  "updated": "2022-02-23"
}
```

`body.pronunciation[]` is Ordbøkene's own phonetic respelling. It is not IPA or
SAMPA and is kept as is, separate from the `pronunciation` field the pipeline adds.

## Qualifier table

`src/norsk_lexicon/resources/policy/ordbokene_qualifiers.json` lists recurring complete colon prefixes in
source explanations. Each key holds the whole Norwegian phrase, ordered concept
IDs and literal frame. Plain text and partially annotated prefixes qualify. The
prefix must be nonempty, contain no digits and not begin with an uppercase literal
letter. Placeholders before the first colon must contain catalog concept items.
References and other formatting items keep the prefix as prose. A complete key
must occur at least twice. These structural rules exclude lookup prefixes such as
`Se:` without a word allowlist. One-off prefixes, such as
`særlig om indiske forhold:`, stay prose. Qualifier grouping keeps the original
segments, spacing and reference spans.

Each row carries approved whole-label English with compact panel provenance.
Export uses only approved English. Generation renders approved standalone qualifier
slots without a model call. [Qualifier approval](generation.md#qualifier-approval)
describes how the table is regenerated and approved.

## English occurrence store

`data/english/*.jsonl` is the only English input to export. Sharding uses article
or editorial ID modulo 128. Rows are sorted and each row is one compact JSON line with a trailing newline.
Every row has the same 13 columns: namespace, article or editorial ID, revision,
occurrence kind, path, position, English text, provenance, freshness fingerprint,
reference spans, headword JSON, optional pending export reason and serialized English
segments. Decision kinds, model IDs, candidates, judge choices and receipts are never
stored in shards; they stay in the local
[audit trail](generation.md#decisions-and-audit-trail). The kind is `headword`,
`definition`, `example`, `clarification` or `etymology`. `etymology` is reserved and
has no rows.

### Occurrence keys

Every headword uses path `lemmas` and its zero-based position in the article's
lemma list, including headwords without source lemma IDs. A source lemma ID is
metadata and never the English key. Editorial headwords use the same path and
position zero.

Other paths are source meaning paths, such as `0/3/1`. Positions index that
meaning's source element sequence. Example and clarification keys share path and
position and differ by kind. Editorial meanings use their authored list index,
explanation position zero and example positions from one.

The revision is a SHA-256 of canonical JSON containing the source update marker,
body and lemma IDs, spellings and homograph numbers. English and enrichment fields
are excluded. Editorial revisions hash the authored entry without English or
enrichment fields. A revision change leaves no row under the new key; export then
carries forward plain text stored for the same namespace, article, kind, path and
position under another revision, with `translation_status: "stale"`. Rows with
reference spans or headword senses do not carry forward, because they describe the old
revision's structure; those export `pending`. When several older
revisions share the address, the lexicographically largest revision hash wins. An
address with no stored text exports null with `translation_status: "pending"`.

`occurrences.collect_article_occurrences(raw)` is the one walk that enumerates an
article's occurrences as (key, segments, kind) tuples, and it computes the
revision once per article. Packets and export consume it. Only nonempty source
text creates translation occurrences. Empty explanations retain their ordered
nodes without translation fields; empty example clarifications are omitted.

### Freshness and the resolved view

Export reads English through `view.build_article_view`, one resolved view per
article. The view resolves text, provenance and pending reason against the current
packet. A generated value is current only when its freshness fingerprint matches
the rebuilt slot. The fingerprint is one SHA-256 of the slot packet hash, dependency
hashes, translation policy version and response schema version, in that order.
Model IDs and batch membership do not affect it. The store keeps only this hash.
[Generation](generation.md#freshness) lists which inputs count as dependencies.

Accepted English replaces the previous text. A run that returns no English leaves an
existing row unchanged, whatever its provenance. A pending row is stored only when
there is no English, and older text for the same place still carries forward over it.
Replaying the audit follows the same rule: a later undecided attempt does not hide
English accepted earlier.
If a row becomes stale, export keeps
its text with `translation_status: "stale"` and reason `stale: dependencies or packet`.
Generation does not replace stale or carried-forward text by default;
`generate --regenerate-stale` selects them explicitly. Rows without a fingerprint
never go stale. Rows without English are always selected, and `--grade-all` regenerates everything. Overwritten text cannot be recovered. English segments are validated
projections saved with the decision, including grouped reference indices and
approved qualifier segments. Export never consults audit records, embedded article
English or previous export output.

The frozen English import command and legacy provenance have been removed.
Panel output uses `generated`; English set outside the panel uses `editorial`.
`lexicon check-store` validates the shard format, including that saved English segments
add up to the row's text, and runs in CI.

## Export

Schema v7 is defined in [export.schema.json](../src/norsk_lexicon/resources/schemas/export.schema.json) and described in
[schema.md](schema.md). Export checks each generated occurrence against current
Norwegian, referenced meanings, read-only child context, qualifier entries,
loanword policy, headword policy and editorial order. Export passes one source lookup through alias validation and article rendering, including the
editorial definition order. Each process caches its exploded-source fallback for
inline-only children during one operation; recreate the lookup after source edits.

Headwords contain ordered senses. A missing headword is null and pending. No
definition gloss is used as a headword fallback. Generated fixed-expression
headwords export `literal` as a separate nullable field.

Embedded `display_article` snapshots retain their own Norwegian and use their
own stored English first, then matching child English. Child fields must match
source text, segments and reference metadata at the same address or uniquely
within the same kind. Generation targets copy fields without a matching child,
using the parent revision and placement path. Snapshot occurrence paths contain
the `snapshot/` segment (`K_SNAPSHOT_SEGMENT`).

## Export proof

The historical full-corpus roundtrip used retired freeze tooling. Current
`lexicon verify-faithful-export` checks Norwegian source rendering and English
retention against a previous export without writing article annotations.
