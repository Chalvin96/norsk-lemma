# Data sources and attribution

See [LICENSE-DATA.md](../LICENSE-DATA.md) for the consolidated data license summary
and [data-governance.md](data-governance.md) for external provider terms, retention,
and training policies.

## Ordbøkene (Bokmålsordboka and Norsk ordbank)

The Norwegian article data comes from the official dictionaries published by
Universitetet i Bergen and Språkrådet. Inflection tables come from **Norsk ordbank**,
also published by Universitetet i Bergen and Språkrådet under CC BY 4.0.

- **Dictionary source:** https://ordbokene.no / https://ord.uib.no
- **Inflection source:** Norsk ordbank (https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-5/)
- **API:** https://ord.uib.no/api/
- **License:** CC BY 4.0; preserve the Bokmålsordboka and Norsk ordbank attribution in
  `NOTICE` and `LICENSE-DATA.md`.

The article cache keeps the upstream definitions, inflections, examples and
cross-references. Pronunciation, English and audio metadata are project enrichments,
not upstream data.

## NB Uttale

IPA, SAMPA and pitch accent come from NB Uttale, produced by the Norwegian Language
Bank (Nasjonalbiblioteket / Språkbanken). NB Uttale extends the NST (Nordisk
Språkteknologi) pronunciation lexicon with corrections and new entries. Download
instructions are in [Running the pipeline](pipeline.md#required-pronunciation-files).

### nb_uttale_leksika

- **File used:** `e_written_pronunciation_lexicon.csv` (East Norwegian, written form)
- **Entries:** about 708,000 word forms with IPA, SAMPA and NoFAbet
- **Source:** https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-79/
- **License:** CC0 1.0 Universal
- **Citation:** Pettersen, M. et al. "NB Uttale: A Norwegian Pronunciation Lexicon
  with Dialect Variation." LREC-COLING 2024.

### nb_uttale_tillegg

- **Files used:** `nor030224NST_utf8.pron` for lemma and paradigm links,
  `newwords_2022.csv` for the 2022 additions, and the NoFAbet conversion rules
  in `conversion.py`
- **Source:** https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-79/
- **License:** CC0 1.0 Universal

## NAOB

[Det Norske Akademis ordbok](https://naob.no/) serves as a second opinion on tone.
`src/norsk_lexicon/resources/policy/tonelag-exceptions.json` records the words where its pronunciation
settled a tone, with other reviewed corrections. It records the tone number.
Where the model's IPA was wrong, the row also has our own IPA, written from the
stress and sounds NAOB describes. Neither the repository nor the export includes NAOB text.

## nb-g2p

`nb-g2p` is the model fallback for single-token word forms that NB Uttale lacks.

- **Source:** https://github.com/NationalLibraryOfNorway/sprakbanken-nb-g2p
- **Authors:** National Library of Norway / Språkbanken
- **License:** CC0 1.0 Universal

Its entries have `"source": "nb_g2p"`. See
[the pronunciation pipeline](pronunciation-pipeline.md#model-fallback) for how it
is used.

## Google Cloud Text-to-Speech

MP3 audio is synthesized with Google Cloud Text-to-Speech, voice
`nb-NO-Chirp3-HD-Aoede` (Chirp 3: HD voices), as 24 kHz MP3 from Ordbøkene lemma text.
Audio is distributed as a separate release artifact (`norsk-lemma-audio-google-<tag>.tar.gz`),
never inside the CC BY 4.0 dictionary archive; dictionary entries carry only links to the
recordings and SHA-256 checksums.

- **Provider:** Google LLC
- **Service terms:** [Google Cloud Service Specific Terms](https://cloud.google.com/terms/service-terms)
- **Voice documentation:** [Chirp 3: HD voices](https://cloud.google.com/text-to-speech/docs/chirp3-hd)
- **License status:** **NOT CC BY 4.0.** Google Cloud's Service Specific Terms bar
  using the output to build a similar or competing product or model. An under-18
  restriction may also apply; see [LICENSE-DATA.md](../LICENSE-DATA.md). Do not relabel or redistribute
  Chirp 3 HD audio under CC BY 4.0.

## English translations

English headword glosses, definition glosses and example translations are project
enrichments, not upstream dictionary text. English has `generated` or `editorial`
provenance. Generated English is produced by the model panel
described in [generation](generation.md). Values may come from several generation
and review passes, so do not attribute every translation to one model or run.

## Frequency ranks

`frequency_rank` comes from our own list in `data/frequency/ranks.csv`, licensed
CC BY 4.0. It is built from two resources of the National Library of Norway /
Språkbanken, both **CC0 1.0 Universal**:

- **NB n-grams 2026**, word counts from books and newspapers:
  https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-108/
- **Norwegian Dependency Treebank**, hand-checked lemmas and POS:
  https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-10/. The CC0 dedication
  covers the annotations, not the original texts. Only counts are used here.

The method and file checksums are in the
[ranks README](../data/frequency/README.md). Releases up to `lexicon-2026.12.03` used
the Norwegian Kelly list (UiO Text Laboratory, CC BY-SA 4.0) instead.
