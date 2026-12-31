# Norsk Lemma

The official Bokmål dictionary, translated into English, as JSON you can ship in a
language-learning app.

<!-- release-summary:start -->
**93,685 entries in `lexicon-2026.12.31` (93,514 Bokmålsordboka + 171 editorial, 2026-12-03 freeze) · English glosses and examples · IPA and pitch accent
· frequency ranks · CC BY 4.0 · lemma audio (separate terms)**
<!-- release-summary:end -->

[Download the data](https://github.com/Chalvin96/norsk-lemma/releases) ·
[Browse the data](#browse-the-data-here) · [Entry format](#what-an-entry-looks-like) ·
[Limitations](#limitations) · [Schema](docs/schema.md)

![Four entries from the dataset: hus (noun), snakke (verb), koselig (adjective) and the phrase treffe en nerve, each with Norwegian definitions, English translations, examples, IPA and pitch accent](docs/assets/showcase.png)

## Why I built this

I'm building a Norwegian learning app. I couldn't find a Norwegian–English dictionary
I was allowed to use and could load as data, with English for every sense and the
IPA and pitch accent that learners need. So I built one.

To keep hallucination low, everything that can come from an official source does.
The Norwegian is Bokmålsordboka, unchanged. IPA and pitch accent come from NB Uttale,
the National Library's pronunciation lexicon. A language model only translates text
that already exists. Two models from different families translate each field
without seeing each other's answer, and a third model can only pick one of their
answers or leave the field empty. Code checks every answer, for example that numbers
and cross-references match the Norwegian.

## Why use it

- **The real dictionary.** The Norwegian is [Bokmålsordboka](https://ordbokene.no),
  the standard Bokmål dictionary from the University of Bergen and the Language
  Council of Norway. Definitions, examples and inflections match the source exactly,
  and a verifier checks every article.
- **English everywhere.** Every definition and example has English, not just the
  headword. Each headword lists one English equivalent per sense, so learners see
  that *hus* can be a house, a household or a royal house.
- **Pronunciation.** Word forms have IPA and pitch accent, and lemmas have MP3 audio.
- **Frequency.** Ranks order the 6,000 most common words, based on Norwegian books and
  newspapers since 2010.
- **Missing common words.** Editorial words add common words that Bokmålsordboka
  lacks, in the same format.
- **Every English value is labelled.** `generated` came from the model panel or a fixed
  template. `editorial` was set outside the panel. Neither label means a person checked
  it. `pending` means there is no English yet, and the field is `null`. Nothing is
  guessed to fill a gap.
- **Open.** The dictionary data is CC BY 4.0, so commercial apps can use it with
  attribution. The code is Apache-2.0.

## Bokmålsordboka and the English side by side

| Word | Field | Bokmålsordboka (Norwegian) | This dataset (English) |
| --- | --- | --- | --- |
| hus | Headword | hus | house; home; household; housing |
| hus | Definition | bygning (med tak og vegger) brukt til bo- eller tilholdssted for mennesker eller dyr, til å lagre noe i og lignende | a building (with a roof and walls) used as a dwelling or shelter for people or animals, for storage, or for similar purposes |
| hus | Definition with a label | i spill: kombinasjon av tre kort av én tallverdi og to kort med annen verdi i kortspill | in games: a combination of three cards of one rank and two cards of another rank in card games |
| hus | Example | i pressområder er det vanskelig å skaffe seg hus | in areas with high housing demand, it is difficult to find a home |
| snakke | Example | snakke i ett kjør | talk nonstop |
| koselig | Definition | som det følger kos med | creating a feeling of comfort and enjoyment |
| koselig | Example | en koselig kar | a likable guy |
| treffe en nerve | Phrase | treffe en nerve | strike a chord |
| treffe en nerve | Example | filmen traff en nerve i befolkningen | the movie struck a chord with the public |
| sette kniven på strupen | Phrase | sette kniven på strupen | give someone an ultimatum |
| i ørska | Phrase | i ørska | incoherently; nonsensically |

Bokmålsordboka is Norwegian only, so every English cell comes from this dataset.
Phrases get an idiomatic English equivalent, not a word-by-word translation.

## Browse the data here

You don't need a download to see the data. It is tracked in this repository:

| Folder | What's inside |
| --- | --- |
| [`data/samples/`](data/samples/) | Complete entries to open and read: *hus*, *koselig*, *aldeles*, *treffe en nerve* and *BankID*. |
| [`data/english/`](data/english/) | The English: about 380,000 translations, each tied to the exact Norwegian text it translates. |
| [`data/pronunciation/`](data/pronunciation/) | Nearly a million rows of IPA and pitch accent for lemmas and word forms. |
| [`data/editorial/words/`](data/editorial/words/) | Common words that Bokmålsordboka lacks, written for this dataset. |

`english/` and `pronunciation/` are JSON Lines files split into 128 parts by article ID, so
a change to one word shows up as a small diff. The pipeline joins them with the Norwegian
dictionary to build the full entries in each release.

## Get started

Download a release from the [releases page](https://github.com/Chalvin96/norsk-lemma/releases).
Check the [data snapshot](#data-snapshot) and [limitations](#limitations) first.

| Resource | Contents | Format / Licence |
| --- | --- | --- |
| `lexicon-<tag>.tar.gz` — `lemma/` | One file per Bokmålsordboka article: definitions, examples, English, word forms, IPA, pitch accent, frequency rank and audio links. | JSON, schema v7 · CC BY 4.0 |
| `lexicon-<tag>.tar.gz` — `editorial/` | Common words that Bokmålsordboka lacks, in the same format. | JSON, schema v7 · CC BY 4.0 |
| `lexicon-<tag>.tar.gz` — `manifest.json`, `frequency.json`, `LICENSE`, `LICENSE-DATA.md`, `NOTICE` | Checksums for every article, rank counts, and bundled license/attribution documents. | JSON, Markdown · CC BY 4.0 / Apache-2.0 |
| `norsk-lemma-audio-google-<tag>.tar.gz` | One MP3 per lemma, manifest, and license/terms notices. Released separately. | MP3, JSON · Google Cloud Terms (not CC BY 4.0) |

Files are named by article ID. This prints the headword senses, explanations and
examples in a file, in source order, including the fixed expressions embedded in it.
Pass a path such as `lemma/719.json`, or `data/samples/aldeles.json` from this repository:

```python
import json
import sys
from pathlib import Path


def show_article(article):
    for lemma in article["lemmas"]:
        headword = lemma.get("headword") or {}
        senses = [sense["translation"] for sense in headword.get("senses", [])]
        print(lemma["lemma"], lemma.get("pos"), senses)
    show_elements(article["definitions"])


def show_elements(elements):
    for element in elements:
        if element["type"] == "Meaning":
            show_elements(element["elements"])
        elif element["type"] == "FixedExpression":
            show_article(element["display_article"])
        elif element["type"] in ("Explanation", "Example"):
            text = element["content" if element["type"] == "Explanation" else "quote"]
            print("-", text["text"], "=", text.get("translation"))


show_article(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
```

## What an entry looks like

Every file follows export schema v7. This excerpt from `lemma/719.json`
([*aldeles*](data/samples/aldeles.json)) omits fields and later elements for brevity:

```jsonc
{
  "schema_version": 7,
  "id": {"source": "ordbokene", "value": 719},
  "lemmas": [{
    "lemma": "aldeles",
    "pos": "ADV",
    "headword": {"senses": [
      {"meaning_id": "0", "translation": "completely (wholly, entirely)"}
    ]},
    "translation_status": "generated"
  }],
  "definitions": [{
    "type": "Meaning",
    "source_id": 2,
    "path": "0",
    "elements": [
      {"path": "0/0", "type": "Explanation", "content": {
        "text": "helt, fullstendig", "translation": "completely, entirely",
        "translation_status": "editorial"
      }, "role": "content"},
      {"path": "0/1", "type": "Example", "quote": {
        "text": "det er det aldeles ingen grunn til",
        "translation": "there is absolutely no reason for that",
        "translation_status": "generated"
      }}
    ]
  }]
}
```

Text objects also carry `segments` for rich rendering of links, labels and quotes.
The [schema reference](docs/schema.md) and
[export.schema.json](src/norsk_lexicon/resources/schemas/export.schema.json) define every field.

## Limitations

The Norwegian is the official dictionary, unchanged. AI models translated and approved
the English marked `generated`. No native speaker has reviewed a sample of this data yet.

- **English is model-generated.** When the two translators disagree, a third model
  picks between their answers. It cannot write its own. See
  [model choices](docs/model-choices.md).
- **Short phrases are the weakest spot.** The judge sometimes picked the wrong sense
  for short phrase headwords. A second model rechecked all 5,414 judged multi-word
  phrase headwords, and 157 were corrected after research. Some errors may remain.
- **Some articles are left out.** <!-- release-pending:start -->No exported fields are currently pending translation.<!-- release-pending:end --> Articles
  on hold upstream and articles without a verified headword are left out. See
  [untranslated content](docs/untranslated-content.md).
- **Pronunciation is East Norwegian.** Words missing from NB Uttale get IPA predicted
  by a model, and some of those have no pitch accent. TTS audio may not follow the
  stored pitch accent.
- **Frequency ranks cover 6,000 words.** They come from books and newspapers, so words
  from everyday speech rank lower than learners meet them. A rank is not a CEFR level,
  and most entries have none.
- **Bokmål only.** Nynorsk is not included.

## Data snapshot

The dataset is a snapshot. Changes made upstream after these dates are not included
until the next refresh.

| Source | Version used |
| --- | --- |
| Bokmålsordboka | <!-- release-snapshot:start -->[Article archive](https://ord.uib.no/bm/fil/article.tar.gz) pinned 2026-12-03. 93,514 Bokmålsordboka articles + 171 editorial words (93,685 total) exported in `lexicon-2026.12.31`.<!-- release-snapshot:end --> |
| English | Generated October–November 2026 from that snapshot. |
| NB Uttale | East Norwegian written-form lexicon (about 708,000 word forms) and the 2022 additions (about 25,500 entries). |
| Frequency ranks | [NB n-grams 2026](https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-108/), counts from 2010 onwards. |

Each release's `manifest.json` records the source commit it was built from.

## Build it yourself

The Python package (`norsk-lexicon`, developed privately in `Chalvin96/norsk-lexicon`
and mirrored publicly to `Chalvin96/norsk-lemma`) targets Python 3.12+ with
[uv](https://docs.astral.sh/uv/). The English is tracked in git, so exporting it again
needs no model calls. [Running the pipeline](docs/pipeline.md) covers fetching the
articles, pronunciation, English generation, audio and releases.

## Documentation

| Document | For |
| --- | --- |
| [docs/schema.md](docs/schema.md) | Every exported field. |
| [docs/untranslated-content.md](docs/untranslated-content.md) | What has no generated English, and why. |
| [docs/model-choices.md](docs/model-choices.md) | Which model fills each translation role, and why. |
| [docs/data-sources.md](docs/data-sources.md) | Sources, licences and attribution. |
| [docs/data-governance.md](docs/data-governance.md) | External provider terms, training, retention and privacy boundary. |
| [LICENSE-DATA.md](LICENSE-DATA.md) | Per-artifact data licensing summary. |
| [docs/pipeline.md](docs/pipeline.md) | Installing, rebuilding, configuring and releasing. |

Contributor docs, such as the translation panel, the article model and the package
layout, are in [docs/](docs/). [CONTEXT.md](CONTEXT.md) is the domain glossary.

## Licence and attribution

Source repository `norsk-lexicon` publishes publicly as `norsk-lemma`. Every release
archive bundles `LICENSE`, `LICENSE-DATA.md`, and `NOTICE` (and `REUSE.toml` declares
per-path SPDX coverage across the repository).

- **Code & schemas:** [Apache-2.0](LICENSE); preserve [NOTICE](NOTICE).
- **Dictionary data (`lexicon-<tag>.tar.gz`):** Bokmålsordboka and **Norsk ordbank**
  (inflection tables), Universitetet i Bergen and Språkrådet; CC BY 4.0.
- **Pronunciation lexica & fallback:** NB Uttale and `nb-g2p`, Nasjonalbiblioteket /
  Språkbanken; CC0 1.0 Universal.
- **Frequency ranks:** our own list, CC BY 4.0, built from the National Library of
  Norway's n-grams and the Norwegian Dependency Treebank; both CC0 1.0.
- **Audio (`norsk-lemma-audio-google-<tag>.tar.gz`):** Google Cloud Text-to-Speech
  Chirp 3 HD; **NOT CC BY 4.0** — subject to
  [Google Cloud Service Specific Terms](https://cloud.google.com/terms/service-terms)
  (including a ban on competing use; an under-18 restriction may also apply).

English translations are model-generated, not upstream dictionary text. See
[LICENSE-DATA.md](LICENSE-DATA.md), [data sources](docs/data-sources.md), and
[data governance](docs/data-governance.md) for full attribution and terms. The code
licence does not replace the datasets' terms.
