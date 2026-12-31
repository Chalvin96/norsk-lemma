# Model choices

The panel code works with any model that a harness supports
([generation](generation.md#roles-and-harnesses)), subject to the canonical
`K_MODEL_FAMILIES` registry and the three-distinct-family invariant in
`PanelOptions`: Translator A, Translator B, and Judge (as well as Label Judge) must
belong to three distinct model families. Unknown model IDs fail closed before any
API call. `src/norsk_lexicon/resources/roles.json` is the source of truth for the defaults. Update this page
when a default changes. Model identity is not a freshness input, so changing a model
does not make accepted English stale.

All quality results below are blind grades by another model, not human gold labels.
No native speaker has reviewed a sample of this data yet.

## Defaults

| Role | Harness | Model | Family | Reasoning |
| --- | --- | --- | --- | --- |
| Translator A | `claude` | `anthropic/claude-haiku-5-5` | `anthropic` | `default` |
| Translator B | `pi` | `zai/glm-5.3-flash` | `zai` | `default` |
| Judge | `pi` | `cliproxy/gpt-6.1-sol` | `openai` | `medium` |
| Label judge | Inherits the judge | | `openai` | |

## Translator A

Claude Haiku 5.5 (`anthropic` family) replaced Codex `gpt-6.1-sol` low as the
default. On 55 articles with B and the judge fixed:

- Haiku agreed with B on 40% of rows, compared with 33% for sol low.
- Haiku left 0.9% of rows pending.
- Blind Opus grades were the same for both: 64 correct, 8 minor and 0 wrong.
- The judge rated Haiku wrong on 9 of 122 judged rows, and sol low on 3 of 135.

Haiku runs on the Claude subscription, so translator A spends no Codex quota. Haiku
effort `low` saved nothing and agreed less, so A uses `default`.

Sol low is still an option for translator A when overridden alongside a non-OpenAI
judge (e.g., `--translator-a-harness pi --translator-a-model cliproxy/gpt-6.1-sol
--translator-a-reasoning low` with a non-OpenAI, non-GLM judge).

## Translator B

B must come from a different model family than A and the judge, so that agreement
means two independent families agree and judging uses a third independent family.

GLM 5.3 Flash (`zai/glm-5.3-flash`, `zai` family) replaced the withdrawn
`opencode-go/muse-spark-1.3-contributor` (`meta` family) as the default translator B.
It runs through `pi` on the Z.AI coding plan with `default` reasoning; the same model
is also available through OpenCode Go as `opencode-go/glm-5.3-flash`.

Historical note: most of the 2026 bulk store was generated while
`opencode-go/muse-spark-1.3-contributor` (or
`openrouter/meta/muse-spark-1.3-contributor`) was active. That contributor tier
allowed Meta to train on traffic and was later withdrawn upstream.

## Judge

Codex `gpt-6.1-sol` medium (`openai` family, via `pi`) is the default judge whenever
Translator B uses GLM (`zai` family). Keeping `zai/glm-5.3` as judge alongside a GLM
Translator B would violate the three-distinct-family invariant (both belong to the
`zai` / GLM family), so `PanelOptions` rejects that pairing.

On 300 fresh articles compared against GLM 5.3:

| Judge | Pending rows |
| --- | --- |
| GLM 5.3 | 1 |
| sol medium | 9 |
| sol medium, before the panel contract changes | 21 |

A blind Opus review of the 80 rows where the two judges disagreed found GLM wrong on
0 rows and sol wrong on 1.

When Translator B is overridden to a non-GLM, non-Anthropic family (for example
DeepSeek, Qwen, Kimi, or MiniMax on OpenCode Go), `zai/glm-5.3` (or
`mistral/zai-glm-5-3`, also `zai` family) can be selected as the judge via CLI
override:

```bash
--judge-harness pi --judge-model zai/glm-5.3 --judge-reasoning default --judge-max-concurrency 4
```

### Historical note on GLM 5.3 thinking off

During the earlier bulk run (when Muse filled Translator B), Z.AI GLM 5.3 ran with
`--judge-reasoning off` to avoid 16–154 s thinking latency (dropping calls to
5–23 s). In a sample of 40 rows judged with thinking off, 2 phrase headwords got the
wrong sense. A sol medium review of all 5,414 judged multi-word phrase headwords
flagged 165. Expect this kind of error if a judge runs with thinking off again, and
plan a phrase-headword review after the run.

### Rejected

Mistral Medium 3.5 through Mistral Vibe was tried as the judge. It left 14% of rows
pending, then stopped with HTTP 402 when the budget ran out.
