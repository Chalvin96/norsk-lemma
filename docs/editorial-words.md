# Editorial words

How to add an Editorial word, the rules its source file follows, and how export
writes it. Decisions on individual entries are in
[data/editorial/words/README.md](../data/editorial/words/README.md).

## Add a word

1. Copy [kina.json](../data/editorial/words/kina.json) to a new file in
   `data/editorial/words/`. The file name is free; pick a readable one.
2. Set `editorial_id` to the next unused positive integer. Kina is `1`.
3. Add `<editorial_id> <lemma>` to [ids.lock](../data/editorial/words/ids.lock). Never
   renumber or reuse an id. A test fails when a locked id no longer exists or a word
   is missing from the lock. Renaming the file or fixing the spelling keeps the word,
   because the id stays the same.
4. Write the lemma, canonical POS, `primary_translation`, every word form and at
   least one Norwegian definition with its English translation.
5. If the word is among the most common, give it an `editorial:<editorial_id>` row
   in `data/frequency/ranks.csv` (see
   [frequency ranks](frequency.md#editorial-word-selections)).
6. Run `export`, then `frequency`, as shown in
   [Running the pipeline](pipeline.md#add-an-editorial-word).

## Source rules

Required fields are `editorial_id`, `lemma`, `pos`, `primary_translation`,
`word_forms` and `definitions`. Text must contain a non-whitespace character. There
must be at least one form and one definition. Every form needs `word_form` and a
`tags_json` string array, and the forms must include the lemma itself. Every
definition needs Norwegian `text` and English `translation`. Unknown fields are
rejected, including `frequency_rank`; frequency comes only from the ranked list.

`editorial_id` is a positive JSON integer of at most 2,147,483,647, unique in
`data/editorial/words/`. It has no relation to Ordbøkene IDs.

Optional fields are `hgno`, `is_sub_article`, `cross_reference`, top-level `audio`, each definition's
`examples` as `{ "no", "en" }` pairs, and each form's `pronunciation`. Forms are
written out in full.

Proper nouns use `pos: "NOUN"` with the `prop` word-form tag. A `prop` entry's
`primary_translation` is its English name, and every definition translation starts
with that name, a comma and a space, then the description, as in
`"China, a country in East Asia"`. The loader rejects any other wording. This
applies to place names, party names and brands. Abbreviations use `UNKNOWN` with
the `ABBR` tag.

A `cross_reference` points to the full word: an Ordbøkene article as
`{ "article_id": 123, "lemma": "telefon" }`, or another Editorial word as
`{ "editorial_id": 31, "lemma": "Kristelig Folkeparti" }`. The loader checks that a
referenced Editorial word exists with that lemma. Linked entries still need their
own translated definition. One primary cross-reference is allowed per entry.

## Export behaviour

Export writes each word to `data/export/editorial/<editorial_id>.json`; consumers
see the shape in [the schema](schema.md#editorial-words).

Export validates every source file before writing anything. `export`, including the
export step in `build`, regenerates every Editorial word even with `--limit` or
`--force`, and keeps frequency fields from the existing export file when spelling,
homograph and POS are unchanged. A new word needs a `frequency` run to receive its
rank. Editorial word exports go to `data/export/editorial/`; pronunciation and
audio stages never write to `data/editorial/words/`. Export attaches available
manifest audio to editorial words and makes no model calls.

`--editorial-words-dir PATH` selects another source directory; a missing directory
is an error. `--editorial-export-dir PATH` selects the export directory. Export does
not delete stale files. Removing a word is not supported, because its id stays
locked. `lexicon editorial-report` lists Editorial words that now also exist in
Ordbøkene.

## Morphology patterns

Forms copy patterns from comparable Ordbøkene exports. Declension markers and
combined feature tags keep the export vocabulary, including `Masc/Fem`, `Ind`, `Def`
and `ABBR`.

| Entries or pattern | Comparable export | Copied tags and forms |
| --- | --- | --- |
| Abbreviations, including SFO, f.nr. and vgs. | bl.a. 6219; osv. 43457; tlf. 2 | POS `UNKNOWN`, one self-form with `ABBR` |
| Place, party, service and brand names other than iPhone | Nordkalotten 41026; Distrikts-Norge 111602; Kina (`editorial_id` 1); Italia 11 | `NOUN` and `prop`; base `Sing` and `Sing, Gen`. Kanariøyene and Filippinene use `Plur`. Hellas, Paris, Vipps and Netflix take a final apostrophe in the genitive. |
| Masculine regular nouns | pris 46236 | `Masc`, `m1`; singular base/-en, plural -er/-ene |
| fødselsdato, kriminalbetjent | dato 9344; betjent 5652 | `Masc`, `m1`; base/-en/-er/-ene |
| stillingsannonse, iPhone | annonse 2003 | `Masc`, `m1`; base/-n/-r/-ne after final -e. Apple's Norwegian pages also use iPhonen and iPhoner. |
| utvikler | lærer 36458 | `Masc`, `m2`; -er/-eren/-ere/-erne |
| energiminister | minister 38514 | `Masc`, `m3`; all three plural alternatives and both definite plurals |
| pommes | chips 8856 | `Masc`, `m.`; base shared by indefinite singular and plural, -en/-ene. An analogous paradigm for the informal shortening, not an established norm. |
| Neuter n1 nouns, including oppholdskort and pisspreik | kort 31721; mål 39942; fag 13566 | `Neuter`, `n1`; shared indefinite singular and plural; definite -et, -a/-ene |
| Neuter n2 nouns | materiale 37355; fiske 14909; møte 39909 | `Neuter`, `n2`; -e/-et/-er/-a/-ene |
| Neuter n3 nouns | arbeid 2466; byrå 8394; magasin 36507; foto 17366; fokus 15756 | `Neuter`, `n3`; base shared with plural, optional -er, definite -et and -a/-ene |
| D-nummer, identitetsnummer | nummer 41259 | `Neuter`, `n.`; base shared by indefinite singular and plural, -et, -a, contracted -re/-rene |
| webside, idrettslinje, arbeidssak | side 51281; linje 35310 | both `Fem` and `Masc`, `m1, f1`; definite -a/-en |
| kjønnsforskning, naturforvaltning | forskning 16851; forvaltning 17234 | both genders, `m1, f1`; definite -a/-en |
| brukervennlighet, valgfrihet, helsemyndighet | frihet 17996; myndighet 39712 | both genders, `m1, f1`; definite -a/-en |
| kompetanseutvikling | utvikling 65966 | both genders; keeps source marker `f1,m1` |
| arbeidsmappe | mappe 37017 | both genders, `m1, f1`; definite -a/-en |
| fildeling, administrering | deling 9626 | both genders, `m1, f1`; definite -a/-en |
| styringsrente | rente 48149 | both genders, `m1, f1`; definite -a/-en |
| uregistrert | uregulert 64789 | `a2`, same m/f and neuter, plural/definite -e |
| opphavsrettsbeskyttet | ubeskyttet 63667 | `a4`, same m/f and neuter, plural/definite -ede/-ete |
| utskriftsvennlig | vennlig 67622 | `a2`, same m/f and neuter, -e, -ere, -st/-ste |
| medfølgende | spennende 55968 | invariant `a3` with singular, plural, definite and all genders |
| helsemessig | yrkesmessig 116417 | `a2`, same m/f and neuter, plural/definite -e |
| åja, øh, hmm | ja 27408; hm 23948 | `INTERJ`, one self-form with empty tags |

Abstract and mass nouns keep their head noun's full declension, although their
plural forms are uncommon. Relational and participial adjectives have no synthetic
comparative. Only utskriftsvennlig has degree forms. Analytic comparison with
mer/mest is not a word form.
