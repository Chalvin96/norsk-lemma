# Worked English generation fixtures

The six numbered files contain Norwegian packets, scripted replies and expected
English text and marker offsets. `sources/` holds the six articles and every
referenced or read-only child source their packets use. Production English is
excluded. The approved qualifier table here is a test fixture.

| Article | Worked result |
| --- | --- |
| boson 112001 | `elementary particle` and `fermion` keep separate English marker spans; `in physics:` comes from the qualifier fixture. |
| kaste 28931 | `hereditary and sharply defined social classes`, with the link on `classes`. |
| abdomen 26 | The first meaning is null with `pending: target conflict`; the arthropod and insect meaning translates independently. |
| øre 42755 | `one krone (Norwegian currency unit) and fifty øre (1/100 of a krone each)` keeps both currency names and glosses their first use. Compound examples keep `løsøre / lausøre` and `skattøre`. |
| gjennomse 19849 | `go through in order to check`; `check` keeps the reference. |
| åtting 1203 | `skjeppe (historical grain measure)` and `tønne (historical measure of capacity)` keep fractions and volumes. The headword gloss is `["Historical grain measure", "Historical volume measure", "Historical county subdivision"]`. |

Boson, øre and åtting replies come from recorded pi calls. Kaste, abdomen and
gjennomse replies are handwritten. Åtting also includes a headword response and its
expected code-derived gloss. Empty source slots are omitted.

`sources/3145.json` is the frozen Norwegian article for attest. Dependency tests use
its compound list to check retained reference markers and source hashes. They also
change referenced Norwegian, an approved qualifier, the headword policy, editorial
definition order and independently loaded child context, and check that each change
invalidates only its dependent English. Correction tests reject stale English and
packet hashes, reject invalid markers and recompute offsets for valid corrections.

Run from the repository root:

```bash
uv run --offline pytest tests/workflow/test_generation_examples.py -q
```

These tests make no model calls and do not need the frozen corpus.
