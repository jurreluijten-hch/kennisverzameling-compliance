# 6. MVP-bron: KOOP SRU 2.0 (officiële publicaties)

## Wat het is

De zoekservice van KOOP (Kennis- en Exploitatiecentrum Officiële Overheidspublicaties) over de collectie
`officielepublicaties` (Staatsblad, Staatscourant, Tractatenblad, gemeente-/provincie-/waterschapsbladen e.d.).
Licentie van de data: CC-0. Documentatie: *Handleiding SRU 2.0* op data.overheid.nl (dataset "officiële bekendmakingen").

- Endpoint: `https://repository.overheid.nl/sru`
- Protocol: SRU 2.0, query in CQL, HTTP GET
- Eén aanroep met `maximumRecords=1000` (het maximum; ~460 resultaten per 30 dagen). Meldt KOOP meer resultaten dan er terugkomen, dan wordt de run FOUT (dekking onvolledig); verhoog dan `maxRecords` niet (max. is 1000) maar verkort `lookbackDays`.
- Uitvoer: XML (standaard) of JSON via `httpAccept=application/json`. Wij gebruiken JSON.
- Fair use: er is een fair-use-beleid, geen gepubliceerde rate-limit. Eén aanroep per werkdag is ruim binnen redelijk gebruik.

## Geverifieerd op 2026-12-08 (live)

| Test | Resultaat |
|---|---|
| Endpoint bereikbaar, XML | HTTP 200, `application/xml` |
| JSON via `httpAccept=application/json` | HTTP 200, `application/json` |
| `dt.available` als filter en `sortBy dt.available /sort.descending` | werkt |
| Staatsblad, 30 dagen | 71 records |
| Staatscourant, 30 dagen, alles | 4.092 records (vooral deurwaardersexploten, vergunningen, faillissementen) |
| **MVP-filter** (zie hieronder), 30 dagen | **389 records** |
| Daarvan met trefwoordmatch (prefilter in de flow) | ~58 |

## De query van de flow

```text
c.product-area==officielepublicaties
AND dt.available>=<vandaag - 30 dagen>
AND (w.publicatienaam==Staatsblad
     OR (w.publicatienaam==Staatscourant
         AND (dt.type=="algemeen verbindend voorschrift (ministeriële regeling)"
              OR dt.type==beleidsregel
              OR dt.type=="ander besluit van algemene strekking"
              OR dt.type==AMvB
              OR dt.type==Wet)))
sortBy dt.available /sort.descending
```

Let op: waarden met spaties of haakjes moeten tussen dubbele quotes; anders geeft de server een diagnostiek-respons in plaats van resultaten. De flow behandelt elke diagnostiek-respons als **fout** (BRONUITVAL), nooit als "geen resultaten".

## Velden die de flow gebruikt (JSON-pad onder `records.record[].recordData.gzd`)

| Veld | Pad | Voorbeeld |
|---|---|---|
| Publicatie-ID | `originalData.meta.owmskern.identifier` | `stcrt-2026-42911` |
| Titel | `originalData.meta.owmskern.title` | Regeling van de Minister van … |
| Documenttype | `originalData.meta.owmskern.type.$` | algemeen verbindend voorschrift (ministeriële regeling) |
| Organisatie | `originalData.meta.owmskern.creator.$` | Ministerie van … |
| Publicatiedatum | `originalData.meta.owmsmantel.available` | 2026-12-08 |
| Versie | `originalData.meta.owmsmantel.hasVersion.$` | 1 |
| Onderwerpen | `originalData.meta.owmsmantel.subject[].$` (object óf array) | Werk \| Arbeidsvoorwaarden |
| Publicatieblad | `originalData.meta.tpmeta.publicatienaam` | Staatscourant |
| Tijdstip wijziging | `originalData.meta.tpmeta.datumTijdstipWijzigingWork` | 2026-12-08T09:17:31+01:00 |
| Leesbare URL | `enrichedData.preferredUrl` | https://zoek.officielebekendmakingen.nl/stcrt-2026-42911.html |
| XML-tekst | `enrichedData.url` | https://repository.overheid.nl/frbr/officielepublicaties/stcrt/2026/stcrt-2026-42911/1/xml/stcrt-2026-42911.xml |

JSON-valkuil: één record of één onderwerp komt als **object** terug, meerdere als **array**. De flow normaliseert dat altijd naar een array.

## Dedup en terugkijk-overlap

- Sleutel: `<publicatie-ID>_v<versie>` in de kolom *Title* van `Cogas_Wetgeving_Bronversies` (geïndexeerd, uniek afgedwongen).
- Elke run kijkt 30 dagen terug (masterprompt-eis), dus ook laat geïndexeerde publicaties worden gevonden. Al bekende sleutels worden overgeslagen (teller *dubbel*).
- Een nieuwe versie van een publicatie krijgt een nieuwe sleutel en dus een nieuw signaal.
- Bijlagen hebben eigen ID's (bijv. `stb-2026-396-b1`). Die komen nu als aparte publicaties binnen; in de MVP geaccepteerd.

## Bewust (nog) niet gedekt

EUR-Lex, ACM-codebesluiten, wetten.overheid.nl (BWB-versies en artikel-diffs), wetgevingskalender, Tweede/Eerste Kamer, decentrale bladen (gemeenteblad, provinciaal blad), toezichthouders. Deze staan als bron in `Cogas_Bronnen_Dekking` met status *Niet technisch aangesloten* of *Handmatig referentie*. Het weekrapport zegt dat expliciet.

Ook niet: bevragen van de volledige tekst. De AI beoordeelt alleen metadata; de beoordelaar opent de bron.
