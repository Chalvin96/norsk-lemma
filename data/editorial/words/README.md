# Editorial words

Editorial words are entries that Ordbøkene lacks. Each word is one JSON file in this
directory, validated by [editorial-word.schema.json](../../../src/norsk_lexicon/resources/schemas/editorial-word.schema.json).
Definitions, translations, examples and forms are written by hand. No LLM, morphology
generator, pronunciation model or TTS service writes them. How to add and export a
word is in [Editorial words](../../../docs/editorial-words.md).

## Entry decisions

- `svineinfluensa` and `sentralbyrå` are nouns; `Sverige` is a proper noun.
- `redaktøransvar` is the attested spelling; `redaktøraransvar` is a typo.
- `utvikler` is an agent noun, distinct from the present-tense form of `utvikle` in
  article 65965.
- `webside` means a web page, not a whole website.
- `no.` covers the number abbreviation, like `nr.` (article 41199). The abbreviation `no.` for `norsk` is a different sense and is not covered.
- `red.`, `reg.`, `ref.` and `adm.` are not exhaustive abbreviation entries.
- `Aust-Agder` is a former county. `England` is distinct from the meadow noun in
  article 112922. `Amerika` has two senses: the Americas, and
  the USA in everyday speech. `Burma` also gives the name Myanmar.
- `KrF` cross-references `Kristelig Folkeparti` (`editorial_id` 31), which has no
  Ordbøkene article.
- `forbrukerombud` is a common noun, not a claim about the current name of the
  government agency.
- `NAV` keeps the requested spelling. The organisation now writes
  [Nav](https://aksel.nav.no/god-praksis/artikler/skriveregler-i-nav). It is a
  separate proper noun from `nav`, the wheel hub in article 40382. Case-only aliases
  are rejected, so there is no `Nav` alias.
- `D-nummer` keeps the requested capitalization. Skatteetaten normally writes
  [d-nummer](https://www.skatteetaten.no/person/folkeregister/identitetsnummer-og-elektronisk-id/d-nummer/).
  Its definition does not treat every holder as a short-term resident.
- `FINN` uses the service's [own spelling](https://www.finn.no/). `Vy` and `Ruter`
  are brands, separate from common nouns with similar spelling. `iPhone` also
  denotes an individual phone and has the full masculine paradigm.
- `Storbritannia` covers the state, translated as United Kingdom. The island sense,
  Great Britain, is outside this entry.
- `SFO` points to skolefritidsordning 107195; `f.nr.` points to fødselsnummer 18638.
  There is no full videregående skole headword, so `vgs.` has its own definition
  without a cross-reference.
- `pommes` is marked as an informal shortening and points to pommes frites 45560.
  `pisspreik` is marked vulgar in both languages; its neuter gender follows
  [NAOB](https://naob.no/ordbok/pisspreik). `hmm` points to hm 23948.
- `gutta` is a colloquial definite plural of gutt, not a new lexeme. It is an alias
  on gutt 21634:25276 in `data/editorial/aliases.csv`.

## Sources checked

These sources established spelling, usage and basic descriptions. The definitions
and examples are written locally.

- Usage: [Språkrådet's abbreviation list](https://sprakradet.no/godt-og-korrekt-sprak/rettskriving-og-grammatikk/forkortelser/),
  [numero in SNL](https://snl.no/numero),
  [Ordbøkene's adm.](https://ordbokene.no/nob/bm/136718),
  [Stortinget's party name](https://www.stortinget.no/no/Representanter-og-komiteer/Partiene/Kristelig-Folkeparti/),
  [Norsk Redaktørforening's use of redaktøransvar](https://www.redaktor.no/nyheter/nytt-merke-for-redaktoransvar-klart-til-bruk),
  [Aust-Agder in SNL](https://snl.no/Aust-Agder_-_tidligere_fylke),
  [Vestbredden in SNL](https://snl.no/Vestbredden),
  [NAOB's svineinfluensa](https://naob.no/ordbok/svineinfluensa) and
  [Nikon's Norwegian manual using autofokuset](https://download.nikonimglib.com/archive3/aglg0000TwI4039lWaR26Vh5wY49/B700RM_%28No%2906.pdf).
- Services: [Skatteetaten](https://www.skatteetaten.no/person/folkeregister/identitetsnummer-og-elektronisk-id/d-nummer/),
  [Helfo](https://www.helfo.no/om-helfo/om-helfo/kontakt-med-helfo),
  [MinID](https://www.norge.no/nb/bruk-minid-logge-deg-inn/51),
  [ID-porten](https://docs.digdir.no/docs/idporten/idporten/index.html),
  [Altinn](https://info.altinn.no/hjelp/innlogging/slik-logger-du-inn-i-altinn/) and
  [UDI](https://www.udi.no/min-side/innlogging/).
- Brands: [BankID](https://bankid.no/), [Vipps](https://vipps.no/),
  [WhatsApp](https://www.whatsapp.com/), [YouTube](https://about.youtube/),
  [Google](https://about.google/), [Vy](https://www.vy.no/),
  [IKEA](https://www.ikea.com/no/no/),
  [Apple's Norwegian morphology](https://support.apple.com/no-no/108044),
  [Netflix](https://www.netflix.com/no/), [DNB](https://www.dnb.no/) and
  [Akershus on Ruter](https://afk.no/tjenester/vei-og-kollektiv/kollektivtransport/buss-bane-og-ferge/).
- Genitives follow [Språkrådet's apostrophe guidance](https://sprakradet.no/godt-og-korrekt-sprak/rettskriving-og-grammatikk/tegn/apostrof/).
