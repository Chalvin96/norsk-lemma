# Data governance and external providers

This document records every external service and upstream data provider used by the
`norsk-lexicon` pipeline (published publicly as `norsk-lemma`).

## Privacy boundary: public dictionary text only, zero learner PII

- **Only public Norwegian dictionary text** (Bokmålsordboka headwords, definitions,
  examples, morphology tags, and authored editorial words) is ever sent to external
  LLM or TTS providers.
- **Zero learner PII, user accounts, session tokens, or personal data** is collected,
  stored, processed, or transmitted by this repository or its release pipeline.

## Provider register

"Not checked" means nobody has read the provider's current terms for this register.
Check them before relying on that provider for anything beyond public dictionary text.

| Provider | Role | Data sent | Training and retention | Terms | Checked |
| --- | --- | --- | --- | --- | --- |
| Anthropic | Translator A | Dictionary text and prompts | Not checked | <https://www.anthropic.com/legal/commercial-terms> | Not checked |
| OpenCode Go | Translator B | Dictionary text and prompts | Not checked | <https://opencode.ai/terms> | Not checked |
| OpenAI | Judge | Dictionary text and candidate English | Not checked | <https://openai.com/policies/business-terms/> | Not checked |
| OpenRouter, Z.AI, Mistral | Optional model routes | Dictionary text, prompts, candidate English | Not checked | Each provider's site | Not checked |
| Google Cloud Text-to-Speech (`nb-NO-Chirp3-HD-Aoede`) | Lemma audio | Lemma strings | Training and retention not checked. Output is not CC BY 4.0; see [LICENSE-DATA.md](../LICENSE-DATA.md) | <https://cloud.google.com/terms/service-terms> | 2026-12-31, output restrictions only |
| S3-compatible object store | Audio hosting | Synthesized MP3 files | Not checked | The configured host's site | Not checked |
| GitHub | Release hosting | Public code, archives and source snapshot | Not checked | <https://docs.github.com/en/site-policy/github-terms/github-terms-of-service> | Not checked |

Models change often; `roles.json` and [model choices](model-choices.md) name the current ones.

Upstream data is only downloaded, so nothing is sent beyond the request itself:

| Source | Use | Licence | Page checked |
| --- | --- | --- | --- |
| Bokmålsordboka and Norsk ordbank | Dictionary and inflections | CC BY 4.0 | Not checked |
| NB Uttale and `nb-g2p` | Pronunciation | CC0 1.0 | Not checked |
| [NB n-grams 2026](https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-108/) | Frequency ranks | CC0 1.0 | 2026-12-31 |
| [Norwegian Dependency Treebank](https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-10/) | Frequency ranks | CC0 1.0 (annotations) | 2026-12-30 |

## Operational controls

1. **Open sources only:** Data in `lexicon-<tag>.tar.gz` comes from CC BY 4.0 or CC0
   sources. Do not add share-alike or non-commercial data to it.
2. **Audio terms isolation:** Google Cloud Chirp 3 HD MP3s are never bundled inside
   `lexicon-<tag>.tar.gz` and are never labeled CC BY 4.0. Dictionary JSON carries only
   links to the recordings and SHA-256 digests.
3. **Periodic review:** Re-verify provider terms URLs and policies before changing
   default models in `roles.json` or cutting a new public audio archive.
