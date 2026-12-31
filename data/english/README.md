# English occurrence store

These 128 deterministic JSON Lines shards are the only English input to export. Each row
holds the English for one occurrence. The row format, keys and freshness rules are
in [the article model](../../docs/article-model.md#english-occurrence-store).

`lexicon generate` merges new decisions into these shards (see
[generation](../../docs/generation.md)). The ignored `generated/audit/` keeps panel
candidates, judgments and receipts, and `generated/calls/` keeps exact request
replay. Keep both locally to resume interrupted generation. One run at a time holds
`generated/generate.lock`. Export reads only the shards.

[Untranslated content](../../docs/untranslated-content.md) lists what is skipped,
passed through or left pending, and why.
