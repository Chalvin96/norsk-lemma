# Article model edge cases

The examples below use the frozen Bokmål corpus. JSON snippets retain source spelling,
placeholder order and item metadata; unrelated fields are omitted. Each displayed
rendering and diagnostic comes from executing the parser or renderer. The unmodified
corpus has zero blocked articles. Corruptions operate on detached copies in memory.
Offsets are half-open Python character indexes. A failed parse blocks the whole article.

## Placeholder accounting and concept identity

Article 10335, `dissimilere`, source `/body/definitions/0/elements/0/elements/0`.

```json
{"type_":"explanation","content":"$: gjøre to språklyder i samme ord $ ytring mer ulike når de er skilt av en eller flere mellomliggende lyder","items":[{"type_":"domain","id":"i_spraakv"},{"type_":"relation","id":"el"}]}
```

Rendered text: `i språkvitenskap: gjøre to språklyder i samme ord eller ytring mer ulike når de er skilt av en eller flere mellomliggende lyder`.

Both concept expansions keep their ids and catalog classes:

```text
(Prose(text='i språkvitenskap', concept_id='i_spraakv', concept_class='domain'), Prose(text=': gjøre to språklyder i samme ord ', concept_id=None, concept_class=None), Prose(text='eller', concept_id='el', concept_class='relation'), Prose(text=' ytring mer ulike når de er skilt av en eller flere mellomliggende lyder', concept_id=None, concept_class=None))
```

| Corruption | Exact `SourceMarkupError` message |
| --- | --- |
| Drop the `el` item, leaving its `$` | `article 10335 path 0/0/0 placeholder/item mismatch: 2 placeholders, 1 items` |
| Delete one `$`, leaving an unused item | `article 10335 path 0/0/0 placeholder/item mismatch: 1 placeholders, 2 items` |
| Append an extra `$` | `article 10335 path 0/0/0 placeholder/item mismatch: 3 placeholders, 2 items` |
| Replace content with a non-string object | `article 10335 path 0/0/0 malformed element: content and items must be strings and a list` |
| Replace items with a non-list object | `article 10335 path 0/0/0 malformed element: content and items must be strings and a list` |
| Replace the `el` item with a string | `article 10335 path 0/0/0>items[1] malformed item: not an object` |
| Change `el` to an unknown item type | `article 10335 path 0/0/0>items[1] unknown item type: 'text'` |
| Add an unsupported key to `el` | `article 10335 path 0/0/0>items[1] unsupported relation item keys: ['text']` |
| Change `el` to an unknown concept id | `article 10335 path 0/0/0>items[1] unknown concept id: 'unknown-concept'` |
| Replace the concept id with an integer | `article 10335 path 0/0/0>items[1] malformed concept item: {'type_': 'relation', 'id': 9}` |

## References and relation markup

Article 112001, `boson`, source `/body/definitions/0/elements/0`.

```json
{"type_":"explanation","content":"$: del av atom, $ med heltallig spinn; $ $","items":[{"type_":"domain","id":"fys"},{"type_":"article_ref","article_id":12373,"lemmas":[{"type_":"lemma","hgno":0,"id":14448,"lemma":"elementærpartikkel"}],"definition_id":null},{"type_":"relation","id":"jf"},{"type_":"article_ref","article_id":14418,"lemmas":[{"type_":"lemma","hgno":0,"id":16711,"lemma":"fermion"}],"definition_id":null}]}
```

Rendered text: `i fysikk: del av atom, elementærpartikkel med heltallig spinn; jamfør fermion`.

Links: `[{"article_id":12373,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":14448,"lemma":"elementærpartikkel"}],"word_form":null,"text":"elementærpartikkel","start":23,"end":41},{"article_id":14418,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":16711,"lemma":"fermion"}],"word_form":null,"text":"fermion","start":70,"end":77}]`.

| Corruption | Exact `SourceMarkupError` message |
| --- | --- |
| Remove the first reference target | `article 112001 path 0/0>items[1] missing target: article_ref without an integer article_id` |
| Use a boolean target | `article 112001 path 0/0>items[1] missing target: article_ref without an integer article_id` |
| Use a string definition id | `article 112001 path 0/0>items[1] invalid definition id: '2'` |
| Use a numeric word form | `article 112001 path 0/0>items[1] invalid word form: 7` |
| Use malformed lemmas | `article 112001 path 0/0>items[1] malformed reference lemmas` |
| Remove lemmas and leave no word form | `article 112001 path 0/0>items[1] reference without an anchor (word_form or lemmas)` |
| Relabel `jf` as supported `usage`, retaining its id | `article 112001 path 0/0>items[2] unsupported usage item keys: ['id']` |

## Fractions

Article 1203, `åtting`, source `/body/definitions/0/elements/0/elements/0`.

```json
{"type_":"explanation","content":"gammelt $ som tilsvarte $ $, ca. 2,17 liter","items":[{"type_":"article_ref","article_id":120522,"lemmas":[{"type_":"lemma","hgno":0,"id":168371,"lemma":"kornmål"}]},{"type_":"fraction","denominator":"8","numerator":"1"},{"type_":"article_ref","article_id":53063,"lemmas":[{"type_":"lemma","hgno":0,"id":61169,"lemma":"skjeppe"}],"definition_id":2,"definition_order":1}],"attest":[]}
```

Rendered text: `gammelt kornmål som tilsvarte 1/8 skjeppe, ca. 2,17 liter`.

Links: `[{"article_id":120522,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":168371,"lemma":"kornmål"}],"word_form":null,"text":"kornmål","start":8,"end":15},{"article_id":53063,"definition_id":2,"lemmas":[{"type_":"lemma","hgno":0,"id":61169,"lemma":"skjeppe"}],"word_form":null,"text":"skjeppe","start":34,"end":41}]`.

| Corruption | Exact `SourceMarkupError` message |
| --- | --- |
| Delete the fraction item | `article 1203 path 0/0/0 placeholder/item mismatch: 3 placeholders, 2 items` |
| Remove the numerator | `article 1203 path 0/0/0>items[1] malformed fraction numerator: None` |
| Remove the denominator | `article 1203 path 0/0/0>items[1] malformed fraction denominator: None` |
| Use a non-numeric numerator | `article 1203 path 0/0/0>items[1] malformed fraction numerator: 'no'` |
| Use a boolean numerator | `article 1203 path 0/0/0>items[1] malformed fraction numerator: True` |
| Use a non-numeric denominator | `article 1203 path 0/0/0>items[1] malformed fraction denominator: 'no'` |
| Use a boolean denominator | `article 1203 path 0/0/0>items[1] malformed fraction denominator: False` |
| Use string denominator `"00"` | `article 1203 path 0/0/0>items[1] zero denominator: 1/00` |
| Use integer denominator `0` | `article 1203 path 0/0/0>items[1] zero denominator: 1/0` |
| Add unused nested items | `article 1203 path 0/0/0>items[1] fraction with unused nested items` |

An empty nested `items` list is accepted and renders `gammelt kornmål som tilsvarte 1/8 skjeppe, ca. 2,17 liter`.

## Language items and etymology validation

Article 10335, `dissimilere`, source `/body/etymology/0`.

```json
{"type_":"etymology_language","content":"fra $","items":[{"type_":"language","id":"m.lat."}]}
```

Rendered text: `fra middelalderlatin`.

| Corruption | Exact `SourceMarkupError` message |
| --- | --- |
| Replace the language id with an integer | `article 10335 path etymology/0>items[0] malformed language item: {'type_': 'language', 'id': 9}` |
| Use an unknown language id | `article 10335 path etymology/0>items[0] unknown concept id: 'unknown-language'` |

`parse_article` validates this etymology even though it contributes no meaning text.

Corrupting that id gives `article 10335 path etymology/0>items[0] unknown concept id: 'unknown-language'`.

## Pronunciation validation

Article 77, `absolutt`, source `/body/pronunciation/0`.

```json
{"type_":"pronunciation","content":"absolutˊt","items":[]}
```

Rendered text: `absolutˊt`.

Appending an unmatched `$` blocks the article: `article 77 path pronunciation/0 placeholder/item mismatch: 1 placeholders, 0 items`.

Changing its element type gives `article 77 path pronunciation/0 unknown pronunciation element`.

## Unknown tree elements and malformed elements

Article 112001, `boson`, uses the reference explanation shown above. Its complete
meaning renders the same text. Append `{"type_":"unknown-element"}` at
`/body/definitions/0/elements/1`:

`article 112001 path 0/1 unknown element type: 'unknown-element'`

Replacing that appended element with a string gives `article 112001 path 0 malformed element`.

## Nested qualifiers

Article 10335, `dissimilere`, supplies the real `i_spraakv` expansion shown above.
The source has no qualifier item type. A source item relabeled `label` is rejected
as unknown, before any scoped model construction. The model invariant can be
exercised by wrapping its real domain expansion in a qualifier:

```python
inner = Qualifier(
    concept_ids=("i_spraakv",),
    frame="$",
    segments=(Prose(text="i språkvitenskap", concept_id="i_spraakv", concept_class="domain"),),
)
Qualifier((), "$", (UsageNote((inner,)),))
```

The inner model renders `i språkvitenskap`; nesting it produces
`nested qualifier`. This model-construction error
has no article path because model constructors do not take a `SourcePath`.

Relabeling its first item as nested source labels produces `article 10335 path 0/0/0>items[0] unknown item type: 'label'`.

## Concept catalog failures

Article 10335, `dissimilere`, requires `i_spraakv` and `el` for the real
placeholder-bearing explanation above. With the normal catalog its rendering is
`i språkvitenskap: gjøre to språklyder i samme ord eller ytring mer ulike når de er skilt av en eller flere mellomliggende lyder`.
A corrupt catalog prevents that rendering before article parsing.

| Catalog corruption | Exact `SourceMarkupError` message |
| --- | --- |
| Array instead of an object: `[]` | `concept catalog must be an object` |
| Scalar entry: `{"el":"eller"}` | `malformed concept entry: 'el'` |
| Missing class: `{"el":{"expansion":"eller"}}` | `malformed concept entry: 'el'` |
| Non-string expansion: `{"el":{"class":"relation","expansion":9}}` | `malformed concept entry: 'el'` |
| Unexpected entry key: `{"el":{"class":"relation","expansion":"eller","extra":true}}` | `malformed concept entry: 'el'` |
| Unknown class: `{"el":{"class":"unknown-class","expansion":"eller"}}` | `malformed concept class: 'el'` |
| Non-string class: `{"el":{"class":[],"expansion":"eller"}}` | `malformed concept class: 'el'` |
| Invalid JSON, file contains `{` | `cannot load concept catalog: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)` |
| Missing catalog file | `cannot load concept catalog: [Errno 2] No such file or directory: '/tmp/lexicon-edge-cases-concepts.json'` |

Catalog loading has no article input, so these global diagnostics have no article id
or source path. A missing concept encountered during parsing does include both:

`article 10335 path 0/0/0>items[0] unknown concept id: 'i_spraakv'`

## Empty-quote examples still validate metadata

Article 32274, `krone`, source `/body/definitions/0/elements/2/elements/1/quote`.

```json
{"content":"","items":[]}
```

Rendered text: the empty string `""`.

The real example also contains this clarification:

```json
{"content":"se $_2","items":[{"type_":"article_ref","article_id":39715,"lemmas":[{"type_":"lemma","hgno":0,"id":46526,"lemma":"mynt"}],"definition_id":null}]}
```

Clarification renders `se mynt_2`.

The model retains the empty-quote example as `SourceContext`; validation runs
before deciding whether its quote renders empty.

Removing the clarification reference target gives `article 32274 path 0/2/1>explanation>items[0] missing target: article_ref without an integer article_id`.

Copying that same real reference into `xrefs` and removing its target gives
`article 32274 path 0/2/1>xrefs[0] missing target: article_ref without an integer article_id`.

## Example-only meanings

Article 445, `akk`, source `/body/definitions/0/elements/0/quote`.

```json
{"content":"et halvkvalt $","items":[{"type_":"usage","text":"akk"}]}
```

Rendered text: `et halvkvalt akk`.

The meaning has 0 explanations, 1 example,
and its example has `explanation_index=None`. It stays a meaning node.

## Null sub-definition presence

Article 112001, `boson`, source `/body/definitions/0/elements/0`.

```json
{"type_":"explanation","content":"$: del av atom, $ med heltallig spinn; $ $","items":[{"type_":"domain","id":"fys"},{"type_":"article_ref","article_id":12373,"lemmas":[{"type_":"lemma","hgno":0,"id":14448,"lemma":"elementærpartikkel"}],"definition_id":null},{"type_":"relation","id":"jf"},{"type_":"article_ref","article_id":14418,"lemmas":[{"type_":"lemma","hgno":0,"id":16711,"lemma":"fermion"}],"definition_id":null}]}
```

Rendered text: `i fysikk: del av atom, elementærpartikkel med heltallig spinn; jamfør fermion`.

Links: `[{"article_id":12373,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":14448,"lemma":"elementærpartikkel"}],"word_form":null,"text":"elementærpartikkel","start":23,"end":41},{"article_id":14418,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":16711,"lemma":"fermion"}],"word_form":null,"text":"fermion","start":70,"end":77}]`.

No frozen definition contains an explicit null `sub_definition`. This case uses
the real `boson` meaning with `sub_definition: null` added in memory, rather than
claiming a corpus occurrence. Missing and null remain distinct:

- Unchanged source: key present = False.
- With explicit null: `has_sub_definition=True`, exported value `null`.

## Inline sub-articles have one semantic owner

Article 1, `A / a`, source `/body/definitions/0/elements/4/elements/0` includes child 109191,
`fra A til B`. This trimmed source retains the child explanation:

```json
{"type_":"sub_article","article_id":109191,"lemmas":["fra A til B"],"intro":{"content":"","items":[]},"article":{"article_id":109191,"lemmas":[{"type_":"lemma","hgno":0,"id":1141687,"lemma":"fra A til B"}],"body":{"pronunciation":[],"definitions":[{"type_":"definition","elements":[{"type_":"explanation","content":"fra et sted til et annet","items":[]}],"id":2}]}}}
```

Child text renders `fra et sted til et annet`.

The parent has 1 retained source context for this child. A complete
`iter_exploded` pass yields child 109191 exactly 1 time. The standalone
file `articles/109191.json` exists = `True`; it wins over the inline body.

Attempting to assign a different retained `intro` produces `'mappingproxy' object does not support item assignment`.

## Unicode offsets

Article 1, `A / a`, source `/body/definitions/0/elements/3/elements/0`.

```json
{"type_":"explanation","content":"beste $ ved høyskoler og universiteter (på en skala fra A til F)","items":[{"type_":"article_ref","article_id":28678,"lemmas":[{"type_":"lemma","hgno":0,"id":33915,"lemma":"karakter"}],"definition_id":6,"definition_order":4}]}
```

Rendered text: `beste karakter ved høyskoler og universiteter (på en skala fra A til F)`.

Links: `[{"article_id":28678,"definition_id":6,"lemmas":[{"type_":"lemma","hgno":0,"id":33915,"lemma":"karakter"}],"word_form":null,"text":"karakter","start":6,"end":14}]`.

## Unicode before a link

Article 112001, `boson`, source `/body/definitions/0/elements/0`.

```json
{"type_":"explanation","content":"$: del av atom, $ med heltallig spinn; $ $","items":[{"type_":"domain","id":"fys"},{"type_":"article_ref","article_id":12373,"lemmas":[{"type_":"lemma","hgno":0,"id":14448,"lemma":"elementærpartikkel"}],"definition_id":null},{"type_":"relation","id":"jf"},{"type_":"article_ref","article_id":14418,"lemmas":[{"type_":"lemma","hgno":0,"id":16711,"lemma":"fermion"}],"definition_id":null}]}
```

Rendered text: `i fysikk: del av atom, elementærpartikkel med heltallig spinn; jamfør fermion`.

Links: `[{"article_id":12373,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":14448,"lemma":"elementærpartikkel"}],"word_form":null,"text":"elementærpartikkel","start":23,"end":41},{"article_id":14418,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":16711,"lemma":"fermion"}],"word_form":null,"text":"fermion","start":70,"end":77}]`.

The second link occupies characters `70:77`; the UTF-8 byte
offset of its start is `72`. Character slicing
returns `fermion`.

## Embedded quotes

Article 8762, `celsius`, source `/body/definitions/0/elements/3/quote`.

```json
{"content":"20 grader celsius $ 20 °C","items":[{"type_":"quote_inset","content":"eller","items":[]}]}
```

Rendered text: `20 grader celsius eller 20 °C`.

Quotes: `[{"start":18,"end":23,"text":"eller"}]`.

## Scoped pronunciation guidance

Article 206, `administrator`, source `/body/pronunciation/0`.

```json
{"type_":"pronunciation","content":"administraˊtor,  $administraˊtorer","items":[{"type_":"pronunciation_guide","content":"i flertall ","items":[]}]}
```

Rendered text: `administraˊtor,  i flertall administraˊtorer`.

## Superscripts

Article 118, `acre`, source `/body/definitions/0/elements/0`.

```json
{"type_":"explanation","content":"britisk og amerikansk $, 4046,9 m$","items":[{"type_":"article_ref","article_id":15274,"lemmas":[{"type_":"lemma","hgno":0,"id":17731,"lemma":"flatemål"}],"definition_id":null},{"type_":"superscript","items":[],"text":"2"}]}
```

Rendered text: `britisk og amerikansk flatemål, 4046,9 m2`.

Links: `[{"article_id":15274,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":17731,"lemma":"flatemål"}],"word_form":null,"text":"flatemål","start":22,"end":30}]`.

## Subscripts

Article 3071, `atom`, source `/body/definitions/0/elements/0/elements/1/quote`.

```json
{"content":"det er to $ i oksygenmolekylet O$","items":[{"type_":"usage","items":[],"text":"atomer"},{"type_":"subscript","items":[],"text":"2"}]}
```

Rendered text: `det er to atomer i oksygenmolekylet O2`.

## Xref English stays outside the model

Article 46846, `puldre`, source `/body/definitions/0/elements/2/quote`.

```json
{"content":"røyken $ fram","items":[{"type_":"usage","items":[],"text":"puldret"}]}
```

Rendered text: `røyken puldret fram`.

The original xref is:

```json
[{"type_":"article_ref","article_id":46929,"lemmas":[{"type_":"lemma","hgno":0,"id":53972,"lemma":"purle"}],"definition_id":null,"inline":0}]
```

Adding `translation: "English sentinel"` to the real xref lemma as an enrichment
keeps it out of `repr(parse_article(raw))` and preserves it in the exported
example xrefs. The Norwegian quote renders exactly as above.

## Immutability and JSON conversion

Article 112001, `boson`, source `/body/definitions/0/elements/0`.

```json
{"type_":"explanation","content":"$: del av atom, $ med heltallig spinn; $ $","items":[{"type_":"domain","id":"fys"},{"type_":"article_ref","article_id":12373,"lemmas":[{"type_":"lemma","hgno":0,"id":14448,"lemma":"elementærpartikkel"}],"definition_id":null},{"type_":"relation","id":"jf"},{"type_":"article_ref","article_id":14418,"lemmas":[{"type_":"lemma","hgno":0,"id":16711,"lemma":"fermion"}],"definition_id":null}]}
```

Rendered text: `i fysikk: del av atom, elementærpartikkel med heltallig spinn; jamfør fermion`.

Links: `[{"article_id":12373,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":14448,"lemma":"elementærpartikkel"}],"word_form":null,"text":"elementærpartikkel","start":23,"end":41},{"article_id":14418,"definition_id":null,"lemmas":[{"type_":"lemma","hgno":0,"id":16711,"lemma":"fermion"}],"word_form":null,"text":"fermion","start":70,"end":77}]`.

Changing the source lemma after parsing leaves the rendered text unchanged.
Norwegian payloads are recursively detached; English enrichment stays outside the model.

- Assigning `article.article_id = 9`: `cannot assign to field 'article_id'`.
- Assigning `reference.lemmas[0]["lemma"] = "changed"`: `'mappingproxy' object does not support item assignment`.
- `to_json(from_json(xrefs))` for the enriched real `puldre` xref: `[{"type_":"article_ref","article_id":46929,"lemmas":[{"type_":"lemma","hgno":0,"id":53972,"lemma":"purle"}],"definition_id":null,"inline":0}]`.

## Explicit context flags survive enrichment

The frozen exports contain 263 true `is_context` flags in 254 files. Of these,
260 flags in 251 files require explicit enrichment rather than source-only inference.
Article 122994, `mistenksomhet`, meaning export path `/0`,
explanation position 1, has this source:

```json
{"type_":"explanation","content":"$","items":[{"type_":"article_ref","article_id":52687,"lemmas":[{"type_":"lemma","hgno":0,"id":60770,"lemma":"skepsis"}],"definition_id":null}]}
```

It renders `skepsis`. The frozen
export has `is_context=True`. After
`attach_enrichments`, the source explanation carries the same flag.

The historical rebuild preserved these flags.
English comes from the occurrence store; source context flags are separate metadata.

## Positional headwords without source lemma IDs

Frozen article 134445, `v`, has a headword without a source lemma ID. Every headword now
uses its article ID, path `lemmas` and zero-based lemma-list position. Missing or
duplicated source lemma IDs cannot collapse two English cells. The retired import verified
lemma count, positional IDs and spelling before assigning English.

With the retired import, on a detached copy of boson 112001, changing the frozen headword's spelling to
`changed` produces `article 112001 path lemmas/0 headword differs`. Adding a
second frozen lemma without changing the source produces
`article 112001 path lemmas headword count differs`.

## Revision changes and poisoned output

In the historical fixture, boson 112001's headword is the gloss `boson`. Its explanation
retains both linked anchors, including `fermion` at characters `70:77`. The
reference occurrence IDs differ by their `#reference/0` and `#reference/1`
suffixes; both English spans are null.

Changing its Norwegian explanation in a detached source copy changes the source
revision. The headword and explanation then export null with status `pending`.
Changing embedded English alone leaves the revision and exported English unchanged.
A regression test writes poisoned English into an existing export and confirms
that rebuilding restores exactly the original bytes from the store.

## Qualifier boundaries

Boson 112001's `i fysikk:` prefix uses key `("i fysikk:", ["fys"], "$:")` and is a
`Qualifier`. Its Norwegian text and following whitespace retain their exact bytes.
Kaste 28931's `særlig om indiske forhold:` stays prose because its complete key
occurs only once. Recurring plain and partially annotated prefixes qualify,
including `om eldre forhold:` and `i bestemt form entall:`. One-off prefixes and
prefixes containing links stay prose. See
[the qualifier rule](article-model.md#qualifier-table).

## Schema rejection

A pending headword must be null. Changing boson's headword status to `pending`
while retaining `{ "gloss": ["boson"] }` fails schema validation. A nonpending
explanation with a null translation also fails. Legacy role fields such as
explanation `kind` and top-level `see_also` are rejected. Generated English reference spans are integer pairs; editorial and pending spans stay null.
