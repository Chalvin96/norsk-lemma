# Data Licensing and Attribution

This repository and its release artifacts combine datasets with distinct licenses.
Each release archive bundles `LICENSE`, `LICENSE-DATA.md`, and `NOTICE` so downstream
consumers receive complete license and attribution terms with every artifact.

## 1. Dictionary Data — CC BY 4.0

Applies to `lexicon-<tag>.tar.gz` (`lemma/`, `editorial/`, `manifest.json`, and
verification/policy files), `data/editorial/`, `data/english/`, `data/frequency/`, `data/samples/`,
`src/norsk_lexicon/resources/policy/`, and
re-published Ordbøkene source snapshots (`ordbokene-bm-article.tar.gz`,
`ordbokene-bm-article.json`):

- **License:** [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)
- **Full legal code:** <https://creativecommons.org/licenses/by/4.0/legalcode>
- **Required upstream attribution:**
  - **Bokmålsordboka**, Universitetet i Bergen og Språkrådet (<https://ordbokene.no>), CC BY 4.0.
  - **Norsk ordbank**, Universitetet i Bergen og Språkrådet (source of Ordbøkene inflection tables), CC BY 4.0.
- **Project attribution:**
  - English glosses, translations, and editorial entries from the
    [Norsk Lemma](https://github.com/Chalvin96/norsk-lemma) project (internal source repo
    `norsk-lexicon`), licensed under CC BY 4.0. English translations are model-generated
    and editorial enrichments, not upstream dictionary text.

## 2. Pronunciation Data — CC0 1.0 Universal

Applies to `data/pronunciation/` and IPA/SAMPA/pitch-accent enrichments derived from:

- **NB Uttale** (`nb_uttale_leksika` and `nb_uttale_tillegg`), Nasjonalbiblioteket /
  Språkbanken — [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/).
- **nb-g2p**, National Library of Norway / Språkbanken —
  [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/).

## 3. Frequency Ranks — CC BY 4.0, from CC0 sources

Applies to `data/frequency/ranks.csv` and the `frequency_rank` field:

- **License:** CC BY 4.0, as part of the dictionary data above.
- **Sources:** NB n-grams 2026 and the annotations of the Norwegian Dependency Treebank,
  National Library of Norway / Språkbanken —
  [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/).

## 4. Synthesized Audio — NOT CC BY 4.0 (Google Cloud Service Specific Terms)

Applies to `norsk-lemma-audio-google-<tag>.tar.gz` and `data/export/audio/`:

- **Provider:** Google LLC — Google Cloud Text-to-Speech (`nb-NO-Chirp3-HD-Aoede`,
  Chirp 3: HD voices).
- **NOT CC BY 4.0:** the audio is governed by the
  [Google Cloud Service Specific Terms](https://cloud.google.com/terms/service-terms).
  Section 17 bars using the output to build a similar or competing product or model.
  Section 20(d) bars Generative AI Services in apps likely to be used by people under 18.
  Google lists Text-to-Speech under AI/ML Services but describes Chirp 3 HD as powered by
  generative models, so check with Google before relying on 20(d) not applying.
- Audio files are **not** bundled inside `lexicon-<tag>.tar.gz`; dictionary entries carry
  only links to the recordings and SHA-256 checksums. See
  [docs/data-sources.md](docs/data-sources.md) and
  [docs/data-governance.md](docs/data-governance.md).

## 5. Source Code and Schemas — Apache-2.0

All pipeline code, scripts, tests, and JSON/OpenAPI schemas are licensed under
[Apache License 2.0](LICENSE). Preserve `LICENSE` and `NOTICE` when redistributing.
