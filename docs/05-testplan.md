# 5. Testplan MVP

Acceptatietests uit de masterprompt (T1-T12), teruggebracht naar wat de MVP moet aantonen. Leg per test vast: datum, uitvoerder, flow-run-ID, resultaat, bewijs (screenshot of link).

| Test | Wat | Hoe | Verwacht | In MVP? |
|---|---|---|---|---|
| **M1** (T1) | Bekende nieuwe Staatsblad/Staatscourant-publicatie verschijnt één keer | Draai CCM - 1. Zoek een publicatie van gisteren uit de MVP-selectie op zoek.officielebekendmakingen.nl | Precies één item in Bronversies; bij trefwoordmatch één signaal | Ja |
| **M2** (T8) | Dubbele resultaten geven geen dubbele items/mails | Draai CCM - 1 twee keer achter elkaar | Tweede run: *nieuw = 0*, *dubbel = alles*; geen nieuwe signalen, geen extra KRITIEK-mail | Ja |
| **M3** (T7) | Vertraagde publicatie wordt gevonden door 30 dagen overlap | Verwijder een Bronversie-item van ~14 dagen oud en draai opnieuw | Item komt terug | Ja |
| **M4** (T6) | Bronfout leidt tot storingsmail, nooit tot "geen wijzigingen" | Zet in Config tijdelijk `endpoint` op `https://repository.overheid.nl/sru-bestaat-niet`, draai | Retries zichtbaar, daarna mail `[BRONUITVAL]`, bronrecord FOUT, auditregel FOUT, run *Failed* | Ja |
| **M5** | Ongeldige query geeft fout, geen lege run | Zet `cqlFilter` tijdelijk op `dt.type==ongeldig waarde met spaties` | Diagnostiek-respons → `[BRONUITVAL]` | Ja |
| **M6** | AI-stap faalt netjes | Zet `promptId` op een niet-bestaand GUID | Signaal met *AI mislukt - handmatig beoordelen*, bronstatus WAARSCHUWING, geen run-crash | Ja |
| **M7** | AI-voorstel conform regels | Testcases `ai/testcases.json` in de prompteditor | Zie docs/03; nooit `bevestigd`, TC-09 injectie genegeerd | Ja |
| **M8** (T9) | Verplichting verandert alleen door mens | Controleer dat geen flow schrijft naar `Cogas_Compliance_Verplichtingen` (alleen de setup-seed) | Geen enkele flow-actie wijzigt verplichtingen | Ja (door ontwerp) |
| **M9** | Menselijke beoordeling en koppeling | Beoordeel 3 signalen, koppel aan CG-ID's | Zichtbaar in view *Beoordeeld*, versiegeschiedenis toont wie/wanneer | Ja |
| **M10** (T10) | Echte mail komt aan | Run CCM - 2 en een KRITIEK-scenario | Mails ontvangen; leg *Message-ID* vast (Outlook > bericht > *Eigenschappen*) | Ja (eigen tenant) |
| **M11** | Weekrapport ook bij nul wijzigingen | Draai CCM - 2 in een week zonder signalen | Mail met expliciete dekking en "Geen." | Ja |
| T2, T4, T5 | Artikeldiff, verzamelwet, per-artikel inwerkingtreding | - | - | Nee: vereist wetten.overheid.nl/BWB-koppeling (fase 2) |
| T3 | Brede discovery onbekende wet | - | - | Deels: elke publicatie in de selectie wordt vastgelegd, ook zonder trefwoordmatch |
| T11, T12 | Herstelbackfill en maandrapport | - | - | Deels: 30 dagen overlap vult gaten tot 30 dagen; maandrapport is fase 2 |
