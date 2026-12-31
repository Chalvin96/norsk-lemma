# Untranslated content

Reasons a source article or field gets no generated English. Counts are from the
98,180-article freeze.

## Articles left out of export

| Factor | Count |
| --- | --- |
| On hold (`edit_state` `På vent`). Skipped when the source loads; such articles also name no other article. | 731 |
| Lemma-less with no verified name ([rule](article-model.md#lemma-less-sub-articles)) | 46 |
| Retired (`Utgått`) and lemma-less | 4 |

[Withheld articles](withheld-articles.md) lists the 50 lemma-less IDs. Every other
edit state is translated, including `Foreslått utgått`, `Foreslått skjult` and retired
articles that have their own lemma. The counts above describe the historical freeze.

## Pending and empty text

Release `lexicon-2026.12.31.2` has no pending fields. Empty explanations retain their nodes
without translation fields; empty example clarifications are omitted.

## Fields passed through

- `compound_list` elements and their `article_ref` children (compound-word pointer
  lists).

## Pending reasons

A pending field exports null English with `translation_status: pending` and a
`translation_reason`:

| Reason | Cause |
| --- | --- |
| `pending: target conflict` | A link-only explanation whose target meanings contradict the source sense. |
| `pending: both candidates unavailable: A: …; B: …` | Neither translator produced a valid candidate. |
| `pending: <judge reason>` | The judge rejected both candidates. |
| `pending: <validation error>` | Every retry failed validation, for example a number or reference check. |
| `pending: stale dependencies or packet` | An accepted row whose inputs changed. |

Dictionary labels are approved separately by `lexicon qualifiers approve` (see
[qualifier approval](generation.md#qualifier-approval)). Labels that the panel has
not reached are marked `awaiting panel`, and rejected labels keep the judge's reason.
