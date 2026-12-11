# Cogas Compliance Monitoring MVP

Reproduceerbare Microsoft 365-oplossing die publicaties over wet- en regelgeving uit een officiële bron ophaalt,
ontdubbelt, door een AI Builder-prompt laat voorbeoordelen, door een mens laat beoordelen en koppelen aan
complianceverplichtingen, en wekelijks rapporteert.

> **Geen juridisch wetgevingsregister.** De MVP bewaakt één bron (Staatsblad + een selectie Staatscourant) en claimt
> nergens volledigheid. AI-uitkomsten zijn voorstellen; alleen een mens zet iets op "bevestigd" of wijzigt een verplichting.

## Keten

```
KOOP SRU 2.0 (repository.overheid.nl/sru)            officiële bron, live geverifieerd 2026-12-08
    ↓  werkdagen 08:00, 30 dagen terugkijk-overlap   flow CCM - 1 (HTTP, premium)
Ophalen in één aanroep + retry + controles            fout = bronstatus FOUT + auditregel, nooit "geen wijzigingen"
    ↓
Dedup op publicatie-ID + versie                      lijst Cogas_Wetgeving_Bronversies (Title uniek)
    ↓
Trefwoord-prefilter → AI Builder-prompt              prompt "CCM Relevantieanalyse", max 50/run
    ↓
Signaal opslaan (status "Te beoordelen")             lijst Cogas_Wetgeving_Signalen, view "AI kritiek of hoog"
    ↓
Menselijke beoordeling + koppeling verplichting      SharePoint-views, opzoekveld naar register
    ↓
Wekelijkse rapportage met dekking                    flow CCM - 2, vrijdag 15:00, auditlog-view "Weekrapportages"
```

## Wat er in deze repository zit

| Pad | Inhoud |
|---|---|
| `config/lists.json` | De vijf SharePoint-lijsten: kolommen, keuzes, views (bron van waarheid) |
| `config/bron-koop-sru.json` | Endpoint, CQL-filter, terugkijkperiode, trefwoorden, AI-plafond |
| `ai/` | Prompttekst, invoervelden, uitvoerschema en 10 testcases |
| `scripts/extract_seed.py` | Excel-startregister → seed (52 verplichtingen, 6 signalen, 16 bronnen) |
| `scripts/generate_solution.py` | Genereert de solution (3 flows + connection references) voor `pac` |
| `scripts/validate.py` | Statische controle van de gegenereerde flows en XML |
| `scripts/deploy.sh` | Alles in één: seed → genereren → valideren → `pac solution pack` → `pac solution import` |
| `docs/` | Voorwaarden, deploy-stappen, prompt-inrichting, lijstschema's, testplan, bronbeschrijving, overdracht aan de beheerder (07) |

Klantdata (Excel, masterprompt) en alles wat daaruit gegenereerd wordt (`input/`, `build/`) staan **niet** in git:
deze repository is publiek. Zie `docs/01`.

## De vijf lijsten

| Lijst | Doel | Gevuld door |
|---|---|---|
| `Cogas_Compliance_Verplichtingen` | Masterregister (CG-001 … CG-052) | Setup-seed; daarna alleen mensen |
| `Cogas_Wetgeving_Signalen` | Werkvoorraad voor beoordeling | Dagelijkse flow + mensen |
| `Cogas_Wetgeving_Bronversies` | Onveranderlijk log van elke opgehaalde publicatieversie | Dagelijkse flow |
| `Cogas_Bronnen_Dekking` | Bronnenregister + laatste status/succes per bron | Setup-seed + dagelijkse flow |
| `Cogas_Compliance_Auditlog` | Runs, rapportages, setup | Flows |

## Snel starten

Zie **[docs/02-deploy-mac.md](docs/02-deploy-mac.md)**. Kort:

```bash
python3 -m pip install --user openpyxl
cp ~/Downloads/Cogas_Compliance_Register_2026-11-25.xlsx input/
pac auth create --tenant <tenant-id>
scripts/deploy.sh --env https://ORG.crm4.dynamics.com \
                  --site https://TENANT.sharepoint.com/sites/CogasCompliance
```

Daarna in de portal: connection references koppelen, setup-flow draaien, prompt maken, flows aanzetten.

## Wat automatisch gaat en wat niet

| Onderdeel | Automatisch | Handmatig (portal) |
|---|---|---|
| Solution met 3 flows + connection references | ja, `deploy.sh` | - |
| SharePoint-lijsten, kolommen, views, startregister | ja, setup-flow | site aanmaken, flow starten |
| Connecties | - | 3x koppelen (eigen login) |
| AI Builder-prompt | - | aanmaken uit `ai/prompt-relevantieanalyse.md`, ID doorgeven |
| Licenties (Premium, credits) | - | zie `docs/01` |

## Status

| Onderdeel | Status |
|---|---|
| Bron-API en query | Live geverifieerd 2026-12-08 |
| Flowdefinities en solution-XML | Gegenereerd en statisch gevalideerd; **nog niet geïmporteerd** in een omgeving |
| AI-prompt | Ontworpen; nog niet getest in AI Builder |
| Acceptatietests | Zie `docs/05-testplan.md`; nog niet uitgevoerd |

## Fasering na de MVP

1. **Fase 2**: wetten.overheid.nl (BWB) voor geconsolideerde versies en artikeldiffs; EUR-Lex (CELEX) voor EU; maandelijks dekkingsrapport; aparte runs-lijst.
2. **Fase 3**: escalatie-SLA's (kritiek 1 / hoog 3 / normaal 10 werkdagen), goedkeuringsflow voor registermutaties, taken per team.
3. **Fase 4**: Power BI-dashboard of Power App als SharePoint-views tekortschieten; overgang naar Cogas-tenant met serviceaccount.

Het einddoel is beschreven in de masterprompt van Cogas (niet in deze repository).
