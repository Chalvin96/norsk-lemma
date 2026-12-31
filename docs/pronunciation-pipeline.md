# Pronunciation enrichment pipeline

`lexicon pronounce` looks up the source word itself and writes its IPA and
pitch accent to `data/pronunciation/`. Each overlay row names the article,
lemma position and spelling. The article cache keeps the original Ordbøkene
data. Paradigm rows describe spelling and inflection.

## Source-word lookup

The pipeline first finds East Norwegian NB Uttale rows for the spelling and
part of speech. It joins NB Uttale's word-form IDs to NST to find the linked
lemmas and paradigms. The matching spelling, inflection features and gender
identify candidate rows. NST IDs identify entries inside NST.

- When the linked rows agree, publish their tone. When the source has both
  tones for the same word, publish both variants.
- When the linked match is incomplete, all candidates for the spelling and
  part of speech must agree to supply a tone. Rows that link exclusively to
  other lemmas leave tone unresolved.
- NST files a noun such as `demring` under its verb, `demre`. An `-ing` noun
  keeps that tone when every row agrees.
- Variants keep NB Uttale's own order, because apps show the first one.
  When rows come from several parts of speech, function words come first.
- Agreement across other parts of speech gives an estimate. Unresolved tone
  is null with status `ambiguous`. Candidates with different IPA are kept
  with `needs_review`. In that case the candidate spellings, word class and
  any NST links determine which IPA alternatives are included.

When one article lists two spellings of a word, the accented one supplies the
pronunciation: `turne` takes that of `turné`, because `turne` alone also matches
a verb. Spellings that differ in a hyphen or a capital share a pronunciation
when only one of them has it. A reviewed spelling keeps its own decision.

| Form in NB Uttale | Linked source word | Tone |
|---|---|---|
| `hund` | `hund` | 1 |
| `hunden` | `hund` | 1 |
| `tanken` | `tank` | 1 |
| `tanken` | `tanke` | 2 |
| `affære` | `affære` | 1, 2 |

The `hunden` and `tanken` rows in the table illustrate the source data.
The overlay publishes `hund`, `tank` and `tanke` at their lemma positions.
See [the export schema](schema.md#pronunciation-field-reference) for the fields.

### Model fallback

When lexical IPA is unavailable, `nb-g2p` transcribes the source spelling.
A tone from the model is `estimated`. If lexical evidence already made the
tone ambiguous, the model supplies only IPA and the tone stays null.
Model entries have `prosody_trusted: false` and `needs_review: true`.
`pronounce-gaps` can join token IPA for multiword lemmas and bracket
alternatives. Joined tokens have no combined tone.

NB Uttale marks primary stress with `'` or `"`. The pipeline writes
`ˈ` for both and reads tone 1 or 2 from the digit in NoFAbet.
NoFAbet 3 denotes secondary stress.

## Rebuild and check

Install the NB Uttale inputs listed in [Running the pipeline](pipeline.md#required-pronunciation-files).
The files used are `e_written_pronunciation_lexicon.csv`,
`nor030224NST_utf8.pron`, `newwords_2022.csv` and the supplement's conversion rules.

```bash
uv run lexicon pronounce --force --workers 2
uv run lexicon pronounce-gaps
uv run lexicon pronounce --check
```

Move the old overlay shards out of `data/pronunciation/` before a full
rebuild. Phrases inside another article have no file of their own, so
`--force` alone leaves their old rows in place. Pass the saved directory to
`pronounce --check --compare-overlay` to list changed tones. Enrichment processes article files in batches. The G2P
model must be cached to run offline.

The release check compares tones with the Ordbøkene pronunciation marks
`ˊ` and `ˋ` where the headword they apply to is clear. It rejects new
disagreements, model tones marked `known`,
and stored pronunciation on inflection rows. The recorded limits cap the
number of ambiguous and missing tones in the published words.

`src/norsk_lexicon/resources/policy/tonelag-exceptions.json` holds reviewed corrections, each with its
reason. Many cite NAOB, a second dictionary that prints the tone. Others rest on
the Ordbøkene mark, on compounds with the same first part, on another form or
spelling in NB Uttale, on the word having one syllable, or on how letter names
are read. A few also cite recorded speech by Norwegian actors, always beside
another source. A row can also mark a function word `unstressed`, which stores
status `none`, or keep NB Uttale's tone against an Ordbøkene mark. A reviewed
tone moves to the front when NB Uttale lists it and replaces NB Uttale's tone
when it does not. A replaced tone keeps `needs_review`, because the stress in
the IPA may still belong to the old tone.
