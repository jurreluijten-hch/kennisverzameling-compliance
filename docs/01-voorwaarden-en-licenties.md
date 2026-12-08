# 1. Voorwaarden, licenties en blokkades

Status per 2026-12-08. Controleer licentie-informatie altijd zelf in het Microsoft 365- en Power Platform-beheercentrum: dit verandert vaak.

## Wat je nodig hebt

| # | Voorwaarde | Waarom | Status / actie |
|---|---|---|---|
| V1 | Power Platform-omgeving **met Dataverse** (de standaardomgeving volstaat voor de MVP) | Solutions, connection references en AI Builder-prompts leven in Dataverse | Controleer in make.powerautomate.com > Solutions. Zie je Solutions, dan is Dataverse er. |
| V2 | **Power Automate Premium** (of een trial/pay-as-you-go-omgeving) voor jouw account | De KOOP-bron is een REST/SRU-API. De actie **HTTP** is een premium-connector. Er bestaat geen officiële RSS-feed die we met de standaard RSS-connector kunnen gebruiken (zie docs/06). | Open de flow na import: staat er een "Premium"-label en mag je opslaan/aanzetten? Zo niet: start een Power Automate Premium-trial of vraag een licentie aan. |
| V3 | **AI Builder-capaciteit**: AI Builder-credits of **Copilot Credits** in de omgeving | De actie *Run a prompt* verbruikt credits. Microsoft stopt met nieuwe AI Builder-credits; per 1-11-2026 lopen seeded credits/add-ons af en wordt teruggevallen op Copilot Credits. Zonder beide wordt de actie geblokkeerd. | Vraag de Power Platform-beheerder om Copilot Credits (prepaid of pay-as-you-go) aan de omgeving toe te wijzen. Of je M365 Copilot-licentie prompts in flows dekt, is niet bevestigd: test het. |
| V4 | Een **SharePoint-site** waar jij eigenaar van bent | De vijf lijsten | Maak een teamsite of communicatiesite, bijv. `/sites/CogasCompliance`. |
| V5 | Office 365 Outlook-mailbox | Meldingen en weekrapport | Je eigen mailbox volstaat voor de MVP. Bij Cogas later een gedeelde/service-mailbox. |
| V6 | **DLP-beleid** staat HTTP + SharePoint + Office 365 Outlook + Dataverse samen toe | DLP kan HTTP blokkeren of scheiden van "business data" | Bij een foutmelding over DLP bij het aanzetten: beheerder vragen. |
| V7 | `pac` CLI (je hebt 2.16.1) en `python3` met `openpyxl` | Bouwen en importeren | `python3 -m pip install --user openpyxl` |

## Wat bewust níet nodig is

- **PnP PowerShell**: niet nodig. De lijsten worden gemaakt door de flow *CCM - 0 Setup SharePoint-lijsten* met de standaardactie *Send an HTTP request to SharePoint*. PnP vereist een Entra-app met admin-consent; die heb je niet.
- **Azure OpenAI, OpenAI API, Copilot Studio**: niet gebruikt (projectafspraak).
- **Power Apps / Power BI**: niet in de MVP; SharePoint Views zijn de gebruikersinterface.

## Bekende blokkades en risico's

1. **Premium HTTP (V2).** Zonder premium kan de dagelijkse flow de bron niet bevragen. Alternatieven zonder premium zijn er voor deze bron niet: de officiële bekendmakingen bieden geen documenteerbare RSS-feed, en een custom connector is ook premium.
2. **AI-credits (V3).** Zonder credits faalt alleen de AI-stap; de flow vangt dat af en maakt het signaal aan met status *AI mislukt - handmatig beoordelen*. De keten blijft dus aantoonbaar werken, alleen zonder AI-voorstel.
3. **Handmatig opgebouwde solution-bestanden.** De solution wordt door scripts gegenereerd, niet uit een bestaande omgeving geëxporteerd. Microsoft ondersteunt dat formeel niet. De structuur volgt het exportformaat; de eerste import is de echte test. Gaat die mis, zie docs/02 "Als de import faalt".
4. **De actie Run a prompt** is in de flowdefinitie geschreven op basis van het bekende exportformaat (`aibuilderpredict_customprompt`). Toont de designer na import een fout op die actie, voeg hem dan opnieuw toe (docs/03, stap 5). Alleen die ene actie en de stap `Compose_AI_Tekst` hoeven dan te worden aangepast.
5. **Publieke GitHub-repository.** Deze repository is publiek. Het Excel-startregister, de masterprompt en alles wat daaruit gegenereerd wordt (map `build/`) staan daarom in `.gitignore`. Advies: zet de repository op privé voordat er klantinformatie in komt.
6. **Taal van de omgeving.** De solution wordt standaard met taalcode 1033 (Engels) gebouwd. Geeft de import een taalfout, bouw dan opnieuw met `--lang 1043`.

## Bij de overstap naar de Cogas-tenant

- Zelfde stappen, met een **serviceaccount** als eigenaar van flows en connecties (masterprompt: beheerd serviceaccount, least privilege).
- Ontvanger wordt het adres dat Cogas aanwijst (`--mail`). Eerst een echte testmail versturen en het message-ID vastleggen (acceptatietest T10).
- Exporteer bij de overstap de solution als **managed** uit jouw omgeving en importeer die in Cogas, of draai `scripts/deploy.sh` opnieuw tegen de Cogas-omgeving.
