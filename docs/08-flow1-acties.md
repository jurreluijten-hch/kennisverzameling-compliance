# 8. CCM - 1 Dagelijkse bronmonitor: elke actie

Alle acties in de volgorde van de designer, met de naam zoals de designer hem toont. Inspringing = binnen een blok.

**Trigger**
- **Werkdagen 0800**: start de flow op maandag t/m vrijdag om 08:00 (Nederlandse tijd).

**Voorbereiding**
- **Config**: zet alle instellingen op één plek: site, prompt-ID, bron-ID, KOOP-adres, terugkijkperiode (30 dagen), maximum aantal resultaten (1000), AI-plafond (50), zoekfilter en trefwoorden.
- **Init fetchError**: maakt de variabele voor een ophaalfout aan (leeg).
- **Init opgehaald**: maakt de teller voor het aantal opgehaalde publicaties aan.
- **Init nieuw**: maakt de teller voor het aantal nieuwe publicaties aan.
- **Init signalen**: maakt de teller voor het aantal aangemaakte signalen aan.
- **Init aiCount**: maakt de teller voor het aantal AI-aanroepen aan (voor het plafond).
- **Init aiFail**: maakt de teller voor mislukte AI-analyses aan.
- **Init aiResult**: maakt de variabele aan waarin het AI-oordeel per publicatie komt.
- **Compose Peildatum**: berekent de datum van vandaag min 30 dagen.
- **Compose CQL**: bouwt de KOOP-zoekvraag: officiële publicaties vanaf de peildatum, met het filter op Staatsblad en Staatscourant, nieuwste eerst.
- **Get Bronrecord**: haalt de regel van de KOOP-bron op uit de lijst Bronnen, om daar straks de status in te zetten.

**Verwerking** (blok)
- **Get Register**: haalt alle verplichtingen op uit de lijst Verplichtingen.
- **Select Register**: maakt van elke verplichting één regel "ID | Domein | Regeling".
- **Compose Registeroverzicht**: voegt die regels samen tot één tekst voor de AI.
- **HTTP KOOP**: vraagt bij KOOP in één aanroep maximaal 1000 publicaties op; bij een storing probeert hij het tot 4 keer opnieuw.
- **Compose Records**: haalt de lijst publicaties uit het KOOP-antwoord (leeg als de aanroep mislukte).
- **Zet opgehaald**: telt hoeveel publicaties er zijn opgehaald.
- **Zet fetchError**: zet een foutmelding als KOOP onbereikbaar was, een foutmelding gaf, 0 publicaties leverde of meer dan 1000 had; anders blijft hij leeg.
- **Select Normaliseer**: zet elke publicatie om naar vaste velden (sleutel, ID, besluit-ID zonder bijlagenummer, versie, titel, type, organisatie, datum, blad, onderwerpen, links).
- **Get Bestaande sleutels**: haalt de sleutels op van alle publicaties die al in Bronversies staan.
- **Select Sleutels**: maakt daar een kale lijst sleutels van.
- **Filter Nieuw**: houdt alleen publicaties over waarvan de sleutel nog niet bekend is.
- **Zet nieuw**: telt hoeveel nieuwe publicaties er zijn.
- **Per publicatie** (lus, één voor één):
  - **Select Onderwerpen**: haalt de onderwerpen van de publicatie op.
  - **Compose Onderwerpen**: zet de onderwerpen achter elkaar, gescheiden door een puntkomma.
  - **Filter Trefwoorden**: zoekt welke trefwoorden voorkomen in de titel of de onderwerpen.
  - **Compose Trefwoorden**: zet de gevonden trefwoorden achter elkaar.
  - **Body Bronversie**: stelt de gegevens samen voor de nieuwe regel in Bronversies, met "Trefwoordmatch" of "Geen match".
  - **Maak Bronversie**: slaat de publicatie op in Bronversies (ook zonder match).
  - **Get Signaal besluit**: kijkt of er al een signaal bestaat voor hetzelfde besluit.
  - **Nieuw signaal nodig** (als: trefwoordmatch én nog geen signaal):
    - **AI binnen plafond** (als: nog geen 50 AI-aanroepen deze run):
      - **AI teller**: telt deze AI-aanroep mee.
      - **AI Relevantieanalyse**: stuurt titel, documenttype, organisatie, onderwerpen, publicatiedatum, link, gevonden trefwoorden en het register naar de AI-prompt.
      - **Compose AI Json**: leest het AI-antwoord als JSON.
      - **Zet aiResult**: neemt het AI-oordeel over en vervangt ongeldige waarden door een veilige standaard.
      - **AI mislukt**: alleen als de AI faalde: zet "AI mislukt - handmatig beoordelen" en "juridisch checken" aan.
      - **AI fout teller**: alleen als de AI faalde: telt de mislukte analyse.
    - anders (plafond bereikt):
      - **AI limiet**: zet "Niet geanalyseerd (AI-limiet)" en "juridisch checken" aan.
    - **Body Signaal**: stelt het signaal samen: publicatiegegevens, AI-oordeel en status "Te beoordelen".
    - **Maak Signaal**: slaat het signaal op in de lijst Signalen.
    - **Signalen teller**: telt het signaal mee.
    - **Body Koppel**: stelt het AI-oordeel en het signaal-ID samen voor de bronversie.
    - **Koppel Bronversie**: schrijft dat in de bronversie, zodat publicatie en signaal aan elkaar gekoppeld zijn.
  - **Hoort bij bestaand signaal** (als: trefwoordmatch én er is al een signaal, bijv. bij een bijlage):
    - **Body Koppel bestaand**: stelt "samengevoegd met bestaand signaal" en het bestaande signaal-ID samen.
    - **Koppel aan bestaand signaal**: schrijft dat in de bronversie.

**Afronding** (blok, draait altijd, ook als Verwerking mislukt)
- **Compose Status**: bepaalt de uitkomst: FOUT (ophaalfout of vastgelopen), WAARSCHUWING (AI-analyse mislukt) of OK.
- **Compose Melding**: maakt de bijbehorende foutmelding in gewone taal (leeg bij OK).
- **Body Bron**: stelt de nieuwe bronstatus samen: tijdstip, status, zoekvraag, aantallen en melding.
- **Update Bron**: schrijft dat in de lijst Bronnen (view Bronstoringen toont alles wat niet OK is).
- **Body Audit**: stelt de auditregel samen met de aantallen (opgehaald, nieuw, dubbel, signalen, AI-aanroepen, AI-fouten).
- **Schrijf Audit**: slaat de auditregel op in de Auditlog.
- **Bij fout run mislukt** (als: status FOUT):
  - **Stop met fout**: markeert de run als mislukt, zodat Power Automate hem rood toont.
