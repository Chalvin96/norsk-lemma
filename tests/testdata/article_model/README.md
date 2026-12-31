# Article model goldens

These six pairs are byte-for-byte copies from the frozen baseline.
`*.source.json` comes from `articles/`; `*.export.json` comes from `lemma_export/`.
The freeze tooling has been removed; the
[edge-case catalog](../../../docs/article-model-edge-cases.md) records historical examples.

The fixtures cover articles 10335, 112001, 28931, 113739, 1203 and 77. The 77
export uses deterministic gzip compression to keep its exact bytes while keeping
fixture files below 800 lines. Tests never rewrite the goldens from the renderer
under test.

The public entry points are `parse_article` and `render_norwegian`. The
[edge-case catalog](../../../docs/article-model-edge-cases.md) records corpus
snippets and executed errors.
