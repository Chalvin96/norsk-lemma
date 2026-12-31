# Data directory

Tracked data:

- `english/` holds the English occurrence store. See [english/README.md](english/README.md).
- `samples/` holds a few complete exported entries to read. See [samples/README.md](samples/README.md).
- `pronunciation/` holds IPA and pitch accent rows for dictionary forms and phrases.
- `editorial/` holds Editorial words, definition orders, aliases and reference overrides.
- `frequency/` holds the ranked list of common words. See [frequency/README.md](frequency/README.md).
- `release-metadata.json` holds the latest release coverage metadata synced to `README.md`.
- `source.json` pins the Ordbøkene snapshot checksums and release tag.

Packaged runtime schemas, policy tables, and default `roles.json` live under
`src/norsk_lexicon/resources/`.

Ignored local data:

- `articles/` is the mutable article cache used to rebuild the export.
- `export/` is the build output: `lemma/`, `editorial/` and `audio/`.
- `nb_uttale_tillegg/` and `nb_uttale_leksika/` hold the NB Uttale pronunciation
  inputs.

To download the NB Uttale packages and fill the article cache, see
[Running the pipeline](../docs/pipeline.md#install).

## License

Both NB Uttale packages are CC0 1.0. See [data sources](../docs/data-sources.md#nb-uttale).
