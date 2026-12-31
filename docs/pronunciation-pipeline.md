# Pronunciation enrichment pipeline

`lexicon pronounce` adds IPA and pitch accent to every inflected word form and
writes the result back to `data/articles/` in place. The exported fields are
described in [the schema](schema.md#pronunciation-field-reference).

## Design

NB Uttale is the primary source. It is a hand-curated, corpus-validated lexicon
from the Norwegian Language Bank, and correctness matters more than coverage here.
Norwegian has many irregular pronunciations, loanwords and pitch-accent
distinctions that rule-based G2P handles poorly.

Pronunciation is stored per word form, not only per lemma, because inflection
changes it. `hund` has tone 1 but `hunden` has tone 2, and `bonde` and `bønder`
have different vowels. Pitch accent is a separate integer field; see
[pitch accent](schema.md#pitch-accent-tone) for why.

### nb-g2p fallback

When NB Uttale and its 2022 additions both miss a word form, the pipeline falls
back to `nb-g2p`, the Norwegian Language Bank's own G2P model trained on NB Uttale.
It transcribes inflected forms and compounds directly from spelling. Its entries
are model output, so they are marked `prosody_trusted=false` and
`needs_review=true`. Multiword expressions and Ordbøkene bracket alternatives are
never sent to the model; they stay unresolved unless a lexicon has an exact match.

`nb-g2p` uses Phonetisaurus and OpenFST and runs on the CPU. The library is not
thread-safe, so calls are batched per article and each batch is serialized.

## Pipeline steps

```
data/articles/{id}.json
    │
    ▼
1. BUILD LOOKUP INDEXES
   ├─ NB Uttale leksika  (data/nb_uttale_leksika/nb_uttale_leksika/e_written_pronunciation_lexicon.csv)
   │    IPA pre-computed · tone from NoFAbet digit
   │    → primary_index[(wordform.lower(), nst_pos)]  and  fallback_index[wordform.lower()]
   │
   └─ NB Uttale newwords  (data/nb_uttale_tillegg/nb_uttale_tillegg/newwords_2022.csv)
        NoFAbet → IPA converted on load (inline NOFABET_TO_IPA_MAP)
        → newwords_index[(token.lower(), nst_pos)]
    │
    ▼
2. FOR EACH ARTICLE → LEMMA → INFLECTION WORD FORM:

   a. DIRECT LOOKUP
      (wordform.lower(), nst_pos) in primary_index  → source="nb_uttale"
      wordform.lower() in fallback_index (POS miss)  → source="nb_uttale"

   b. NEWWORDS LOOKUP
      (wordform.lower(), nst_pos) in newwords_index
      → source="nb_uttale_newwords"

   c. NB G2P FALLBACK (single-token word forms only)
      nb_g2p.transcribe_words([...wordforms])  → NoFAbet tokens
      NoFAbet → IPA via inline conversion map
      tone from the first tone-bearing vowel token
      → source="nb_g2p", prosody_trusted=false, needs_review=true

   no match  →  word form left unenriched
    │
    ▼
3. LEMMA-LEVEL COPY
   Copy pronunciation from the canonical inflection to lemmas[].pronunciation.
   · Noun  → Sing + Ind inflection
   · Verb  → exact tag set {"Inf"}
   · Adj   → Pos + Sing + Ind + Masc/Fem inflection
   · Other → first inflection with pronunciation
    │
    ▼
4. ATOMIC WRITE  data/articles/{id}.json
   Write to a temporary file, then rename.

5. COVERAGE REPORT
   Per-source counts and percentages printed at the end of the run.
```

`tone_status` records why a tone is missing: `known` when tone is 1 or 2, `none`
when trusted NB data has no tone marker, and `unknown` when the model fallback
gave none.

## IPA format

IPA comes from NB Uttale's `ipa_transcription` field. NB writes `'` and `"` for
tone-1 and tone-2 stress; both are normalized to the IPA primary stress mark `ˈ`.
Tone is a separate integer taken from the NoFAbet stress digit (`OEH1` is tone 1,
`OEH2` is tone 2). It is never a diacritic in the IPA string.

## POS mapping

NB Uttale uses NST POS codes; Ordbøkene uses its own tag set:

| NST code | Ordbøkene tag |
|----------|---------------|
| NN       | NOUN          |
| JJ       | ADJ           |
| VB       | VERB          |
| AB       | ADV           |
| PN       | PRON          |
| PP       | ADP           |
| RG       | NUM           |
| IN       | INTJ          |
| KN       | CCONJ / SCONJ |

## Running the pipeline

Download the NB Uttale packages first, as described in
[Running the pipeline](pipeline.md#required-pronunciation-files).

```bash
uv run lexicon pronounce --articles-dir data/articles/ --workers 8
```

`--force` re-enriches processed articles. `--limit N` makes a test run.

`pronounce`, `export` and `audio --enrich-only` use process workers and default to
`os.cpu_count()`, or one if the count is unavailable. `--workers 1` runs serially.
Each worker loads both NB Uttale lexica once and writes each article atomically.
Serial and parallel runs produce identical bytes. Before parallel pronunciation,
the coordinator prepares the shared G2P model cache to prevent simultaneous
downloads, so the first parallel run needs network access even when no article
needs the fallback.
