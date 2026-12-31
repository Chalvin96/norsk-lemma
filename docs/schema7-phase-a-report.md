# Schema 7 Phase A report

The fill totals and rows below are historical, pre-publication-filter evidence.
Ten of the eleven retained legacy flat rows belong to unpublished articles and
have now been removed from the active English store. Only turnsal, article
133172, remains from that legacy group. The override and editorial rejections
remain separate follow-ups. No Norwegian source text was edited and no new
translation calls were made for the publication cleanup. Active cleanup TSVs
exclude unpublished articles; their original aggregate counts below describe
the earlier run. See [publication cleanup](../tests/testdata/schema7/publication-cleanup.json)
and [current status](schema7-status.md).

The 780-job fill is complete with 755 applied headwords and 25 retained flat
records. Those 25 were rejected on evidence or label quality; none failed because
of ID copying, JSON parsing or provider quota in the final run. No push or publish
command was run, and data/raw was not touched.

| Scope | Selected | Applied | Reused old choices | Rejected | Cumulative spend |
| --- | ---: | ---: | ---: | ---: | ---: |
| legacy | 448 | 437 | 338 | 11 | $3.914255738 |
| overrides | 161 | 160 | 128 | 1 | $0.518882820 |
| editorial | 171 | 158 | 98 | 13 | $0.601422546 |

Total reported spend is **$5.034561104 of $25**. The original journals account for
$4.254680456 and the retry journal for $0.779880648. These are the numeric costs
reported in the saved provider receipts, rather than an independently reconciled
invoice. There were 79 new calls: 26 to translator A, 26 to translator B and 27 to
the judge. One malformed judge response succeeded on its single JSON retry.

The original journals contained 573 accepted choices. All were read without new
model calls. Review rejected nine of them; the remaining 564 were applied with
`phase-a-editorial-1` provenance. Only the 203 original technical-failure jobs
received new calls. Their panel accepted 200 and rejected three for insufficient
evidence. Review rejected another nine of those 200. The new calls use
`phase-a-batch-keys-2` for both prompt and schema versions.

The fixed panel was pi `openai-codex/gpt-6.1-sol` at low reasoning, opencode
`opencode-go/muse-spark-1.3-contributor` at default reasoning, and pi `zai/glm-5.3`
with reasoning off. No role substitution was made. All calls, including malformed
responses and replayed receipts, counted toward the shared cumulative cap.

The primary session reviewed 61 entries across all scopes, labels present and
absent, spelling variants, translation corrections and authored multiple senses.
It rejected 18 entries for incorrect translations, unsupported restrictions or
semantic restatement. For example, the proposed "gauze dressing" for gasjepålegg
contradicts local source article 19199, where gasje means salary. Gauze is gas in
article 19194. The review did not replace rejected choices with unjudged edits.

The [review record](../tests/testdata/schema7/phase-a-fill-review.json) lists every
sample and its reason. The [fill evidence](../tests/testdata/schema7/phase-a-fill.json)
contains complete per-scope accepted/rejected lists, senses, request hashes,
origin journals, decision metadata and prompt versions. Legacy generated decisions
retain their original prompt version in the store. Editorial choices retain their
version in the evidence decision metadata; editorial cells keep authored provenance.

The store writer applied only the selected headword cells. Accepted authored
editorial entries also received definition `sense` fields. Equivalent translations,
body English, occurrence revisions, existing packets and dependencies remain
protected outside the reviewed headword edits. The full
[English comparison](../tests/testdata/schema7/phase-a-fill-english-equality.json)
checks all 97,732 articles and 384,409 occurrences against the post-cleanup baseline.
It requires exact equality outside accepted headwords, unchanged rejected records,
and exact reviewed senses and historical decision versions for the fills. Newly
stale is zero. The comparison baseline has identical shard hashes and counts to
the panel baseline and includes the three previously reviewed Phase B/C code changes.

The earlier owner-approved correction of 230 restated labels on 224 headwords
remains complete. The restatement panel scope is unused. Release continues to
reject restated headword descriptions. The prior quota-blocked attempt is retained
as historical evidence in phase-a-panel.json; the restored login completed this run.

## Retained flat records

Each occurrence below keeps its pre-fill English. These are editorial follow-ups,
not jobs to retry automatically. IDs include the lemma position to distinguish
spelling variants. Authored primary translations were never changed.

| Scope | Article / lemma position | Headword | Rejection reason |
| --- | --- | --- | --- |
| legacy | 22158 / 0 | havningsfe, hamningsfe | Inadequate evidence: no definitions; the initial element havning/hamning is opaque and fe is ambiguous (livestock vs. fairy), so any translation would be fabricated. Translator 1's 'cattle at pasture' is unsupported guesswork. |
| legacy | 22158 / 1 | havningsfe, hamningsfe | Inadequate evidence: no definitions; the variant hamning is equally opaque, and no source evidence supports Translator 1's 'cattle at pasture'. |
| legacy | 67848 / 0 | verkenstøy | No definitions; truncated etymology; initial element 'verken' is opaque, so meaning cannot be inferred from 'tøy' alone without fabrication. |
| legacy | 44937 / 0 | pille | No definitions or context; homonym 4 of pille is polysemous and cannot be disambiguated from inflection alone; reference 'pill (verb)' is unreliable. |
| legacy | 38726 / 0 | mjelejord | Insufficient source evidence: the reference merely repeats the headword and the article provides no definitions, lexeme split, or context establishing the soil type for mjelejord. |
| legacy | 19200 / 0 | gasjepålegg | human review: Reject gauze dressing. Local source article 19199 defines gasje as salary, with salary examples; gauze is gas in article 19194. |
| legacy | 68765 / 0 | visjonslitteratur | human review: Reject unsupported religious restriction; the source contains no definition or religious evidence. |
| legacy | 13669 / 0 | fallbom | human review: Descending barrier restates drop barrier without adding a distinguishing domain. |
| legacy | 51942 / 0 | sjevråstøvel | human review: Kid leather repeats the material already explicit in kid-leather boot. |
| legacy | 133172 / 0 | turnsal | human review: Reject sports hall because it restates gymnasium rather than distinguishing a sense. |
| legacy | 98677 / 0 | førtidels, førtiendedels | human review: Reject fortieth part because it restates one-fortieth. |
| overrides | 101422 / 0 | dra seg | editorial disagreement: Translators agree the reference omits submeaning 0/3 (forløpe: dagen drar seg mot kveld). They differ on 'draw on' vs 'drag on'; 'drag on' better captures the sense of time passing slowly toward an end. |
| editorial | 48 / 0 | utviklingsarbeid | invalid or restated label |
| editorial | 42 / 0 | idrettslinje | human review: Reject school sports track; it repeats sports programme at school without a distinguishing sense. |
| editorial | 168 / 0 | pisspreik | human review: Reject nonsense talk; it paraphrases bullshit without a distinguishing sense. |
| editorial | 43 / 0 | gymtime | human review: Reject physical education lesson; it expands PE lesson and repeats gym class. |
| editorial | 68 / 0 | helsemyndighet | human review: Reject public health body; it paraphrases health authority without distinguishing a sense. |
| editorial | 65 / 0 | valgfrihet | human review: Reject choosing between options; it restates freedom of choice. |
| editorial | 36 / 0 | blogginnlegg | human review: Reject published online text; it describes a blog post without distinguishing a sense. |
| editorial | 37 / 0 | boligpris | human review: Reject home transaction price; it restates housing price or house price. |
| editorial | 61 / 0 | brukervennlighet | human review: Reject intuitive design quality; it paraphrases ease of use and introduces design without source support. |
| editorial | 75 / 0 | kursmål | human review: Reject analyst share forecast; the source specifies an estimated future share price but does not identify an analyst. |
| editorial | 50 / 0 | landsforbund | human review: Reject countrywide umbrella organisation; it restates national federation. |
| editorial | 49 / 0 | landslagssjef | human review: Reject overall team chief; it paraphrases national team coach or manager. |
| editorial | 46 / 0 | minnekort | human review: Reject digital storage card; it restates memory card. |
