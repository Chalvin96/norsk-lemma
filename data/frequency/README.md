# Frequency ranks

`ranks.csv` ranks the 6,000 most common words of the dictionary. `1` is the most
common. It is our own list, licensed CC BY 4.0 with the rest of the dictionary data.
How the pipeline applies it is in [frequency ranks](../../docs/frequency.md).

| Column | Meaning |
| --- | --- |
| `rank` | Position from 1 to 6000. Entries that share a spelling and POS may share a rank. |
| `entry_id` | `article_id:lemma_id`, or `editorial:<editorial_id>` for an Editorial word. |
| `lemma`, `pos` | Spelling and POS of that entry. The pipeline rejects the row if they no longer match. |

## Sources

All sources are CC0 1.0 and come from the National Library of Norway. They are not in
this repository.

| Source | File | SHA-256 | Use |
| --- | --- | --- | --- |
| [NB n-grams 2026](https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-108/), books | `digibok-unigram.jsonl.zst` | `b430ef4e19caf1a12bcf47e1ee4f6866f27943ae133e141c57d1a3db4dd8f0c9` | Bokmål word counts, 2010 onwards |
| NB n-grams 2026, newspapers | `digavis-unigram.jsonl.zst` | `ac5f65b53a181616442cb5f3bd736b3ca508dadbae480d70fdf6c392bb550f18` | Word counts, 2010 onwards. The file does not mark the language. |
| [Norwegian Dependency Treebank](https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-10/) | `20140328_NDT_1-01.tar.gz` | `c00f06fbe0994eda6d926813f301a8d2fbc24522db80bcea69b27458a8cd549b` | Hand-checked lemma and POS of about 270,000 Bokmål words |

## Method

1. Turn each source's counts into shares. The newspapers mix Bokmål and Nynorsk, so limit
   a form there to ten times its share in the Bokmål books. Then take the geometric mean.
2. Count a capitalised form with its lowercase form. For nouns, verbs and adjectives,
   cap the capitalised count at half the lowercase count, because the rest are mostly
   names, and take off the share the treebank marks as names. A name with its own entry,
   such as *Drammen*, keeps its capitalised count, so *dram* does not get it. Count words
   in capitals only for entries written that way, such as *TV*.
3. Cap a form at three times its share in the treebank, after adding one occurrence so
   that unseen forms are not cut to zero. This holds down foreign words
   and scanning noise.
4. Remove about 400 false matches by hand before any counts are divided: foreign words
   that match a rare Norwegian entry, forms that belong to another word, and spellings
   used mainly in Nynorsk.
5. Give each form to the entries that inflect to it. Where several entries share a form,
   split it by the treebank's lemma and POS (by hand for *sukker*, *langt* and *gift*), by how common each entry is, and by how
   often its POS is used in that inflection. An imperative is rare, so *stress* counts
   mostly for the noun, not the verb.
6. Limit a verb's imperative to a fifth of its other forms. For about 35 nouns whose base
   form is mostly a foreign word or a name, limit that form to 1.7 times the definite form.
7. Sum the forms per spelling and POS, and sort. Single letters other than *i* and *å* are
   left out, as are entries with POS `ABBR`, symbols, affixes and fixed expressions.
8. Choose by hand which entry gets the rank when several share a spelling and POS.

The Norwegian Kelly list was used only for comparison. No Kelly rank, selection or word
was copied.

## Check against other text

Share of running words covered by the first N ranks, in text that played no part in the
counts. Only words found in the dictionary are counted, and a listed word covers every
entry with its spelling and POS.

| Text | List | 1000 | 2500 | 5000 |
| --- | --- | --- | --- | --- |
| Film subtitles (OpenSubtitles 2018, 50 million words) | This list | 86.3% | 92.1% | 95.2% |
| | Kelly | 83.8% | 90.0% | 93.1% |
| Tatoeba sentences (123,000 words) | This list | 85.4% | 92.3% | 95.9% |
| | Kelly | 82.1% | 89.0% | 92.6% |

No word or rank was taken from either text, but both were used to look for mistakes. The
figures show that common spellings are covered. They do not show that a rank sits on the
right entry, which only a check of rows can.

The scripts that build the list are not in this repository.

## Limits

Books and newspapers are written text, so words from everyday speech rank lower than
learners meet them, and numbers usually written in digits rank low or are missing. Many
words near rank 3600 share the treebank cap, so their order means little. The rank is not
a CEFR level.
