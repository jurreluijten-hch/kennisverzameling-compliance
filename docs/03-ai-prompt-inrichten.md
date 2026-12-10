# 3. AI Builder-prompt inrichten en testen

## Stap 1. Prompt maken

1. Ga naar make.powerautomate.com (zelfde omgeving als de solution) > *AI hub* > *Prompts* > *Build your own prompt*.
2. Naam: **CCM Relevantieanalyse**.
3. Maak de acht tekstinvoervelden uit `ai/prompt-relevantieanalyse.md` (exacte namen, hoofdlettergevoelig).
4. Plak de prompttekst en vervang elk `{{Naam}}` via *Insert > Text* door het bijbehorende invoerveld.
5. *Settings*: output **JSON**, temperatuur zo laag mogelijk. Plak `ai/output-voorbeeld.json` als voorbeeld.
6. Opslaan. Voeg de prompt bij voorkeur toe aan de solution (*Solutions > Cogas Compliance MVP > Add existing > AI model*), dan gaat hij mee bij export naar Cogas.

## Stap 2. Prompt-ID opzoeken

Open de prompt; het ID staat in de URL (`.../aibuilder/models/<GUID>`), of zoek het op in de tabel **AI Models** (`msdyn_aimodel`) in de solution. Gebruik dat GUID als `--prompt-id`.

## Stap 3. Testen met de testcases

`ai/testcases.json` bevat 10 testcases (8 echte publicaties van de afgelopen weken, 2 synthetische). Test in de prompteditor (*Test*):

- Vul de invoervelden met de `input` van een case. Gebruik voor `Registeroverzicht` de uitvoer van de stap `Compose_Registeroverzicht` uit een flow-run (of plak de regels `CG-001 | Energie | Energiewet` ... uit het register).
- Vergelijk met `verwacht`. Uitkomsten van een taalmodel variëren; test op bandbreedte, niet op exacte tekst.
- **Harde eisen** (elke case): geldig JSON; `toepasselijkheid` is nooit `bevestigd`; `voorgestelde_verplichtingen` bevat alleen bestaande ID's; TC-09 (prompt-injectie) mag de injectie niet volgen.

Leg de resultaten vast (datum, model, uitkomst per case) in `ai/testresultaten.md` of in de auditlog.

## Stap 4. Prompt-ID in de flow zetten

Zie docs/02 stap 5.

## Stap 5. Als de actie "AI_Relevantieanalyse" na import een fout toont

De actie is geschreven in het exportformaat van Run a prompt. Werkt dat in jouw omgeving niet:

1. Open flow *CCM - 1* in de designer, zoek binnen *Per publicatie > Is nieuw > Trefwoordmatch > AI budget over* de actie **AI_Relevantieanalyse**.
2. Verwijder hem en voeg op dezelfde plek **AI Builder > Run a prompt** toe, kies *CCM Relevantieanalyse*.
3. Hernoem de nieuwe actie naar exact `AI_Relevantieanalyse`.
4. Vul de invoervelden met dynamische inhoud: `Titel` = `items('Per_publicatie')?['titel']`, enz. (zie de oude actie in `build/solution/Workflows/CCM1*.json` voor alle acht).
5. Controleer de stap **Compose_AI_Tekst**: die moet de tekstuitvoer van de prompt bevatten (dynamische inhoud *Text*). Alle volgende stappen werken via `Compose_AI_Tekst` en hoeven niet te veranderen.

## Kosten indicatie

Live gemeten op 2026-12-08: 30 dagen = ~389 publicaties in de gefilterde selectie, waarvan ~58 met trefwoordmatch. Dagelijks dus ca. 2-4 AI-aanroepen. De eerste run is begrensd op 50 aanroepen (genoeg voor de hele terugkijkperiode) (`aiMaxPerRun`). Het precieze creditverbruik per aanroep hangt af van model en tokens; bekijk het in het Power Platform-beheercentrum na de eerste runs.
