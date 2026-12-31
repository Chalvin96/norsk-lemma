# Frequency ranks

The `frequency` stage writes `frequency_rank` onto exported lemmas from
[`data/frequency/ranks.csv`](../data/frequency/ranks.csv). Where the ranks come from,
and their limits, are in the [ranks README](../data/frequency/README.md).

```bash
uv run lexicon frequency --dry-run
uv run lexicon frequency
```

`--dry-run` checks the list and prints the counts without writing. `--report PATH`
also saves the counts as JSON. `--ranks-csv PATH` selects another list.

## Matching

Each row names one entry by ID, so the stage never guesses between entries that share
a spelling. Before it writes anything, it rejects the list when a row is malformed, an
entry is listed twice, or an entry is missing from the export or has another spelling
or POS. Every lemma without a row gets `null`.

A shell passes its lowest rank to the entries it points to. See
[the schema](schema.md#frequency-rank).

## After a dictionary update

`lexicon editorial-report` lists rows whose entry is gone under `missing_entry_ids`.
Point the row at the entry that replaced it. `release` stops until every row matches.

## Editorial word selections

A row names an Editorial word as `editorial:<editorial_id>`. Kina is `editorial:1`.
Export the Editorial words before running `frequency`.
