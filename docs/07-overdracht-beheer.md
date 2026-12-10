# 7. Overdracht aan de beheerder

Korte handleiding voor wie de wetgevingsradar na de MVP beheert. Uitgebreide achtergrond staat in de andere documenten
in `docs/`.

## Wat er draait

| Flow | Wanneer | Wat |
|---|---|---|
| CCM - 0 Setup SharePoint-lijsten | handmatig | Maakt de vijf lijsten, kolommen en views aan en zet kolomnamen, keuzes en viewkolommen gelijk met `config/lists.json`. Veilig om opnieuw te draaien: bestaande gegevens blijven staan. |
| CCM - 1 Dagelijkse bronmonitor | werkdagen 08:00 | Haalt KOOP-publicaties op, legt nieuwe vast, laat trefwoordmatches door de AI beoordelen en maakt signalen. |
| CCM - 2 Wekelijkse rapportage | vrijdag 15:00 | Schrijft een weekoverzicht in de auditlog (view *Weekrapportages*). |

CCM - 1 bestaat uit drie blokken:

1. **Voorbereiding:** instellingen en het bronrecord.
2. **Verwerking:** KOOP ophalen (één aanroep), ontdubbelen tegen *Bronversies*, en per nieuwe publicatie:
   vastleggen, trefwoorden zoeken, bij een match de AI laten beoordelen en een signaal maken. Bijlagen worden aan
   het bestaande signaal van hun hoofdbesluit gekoppeld.
3. **Afronding:** draait altijd. Zet de status in *Bronnen* en schrijft één regel in de *Auditlog*: OK,
   WAARSCHUWING (een of meer AI-analyses mislukt) of FOUT.

## Dagelijkse controle

- **Bronnen**, view *Bronstoringen*: leeg is goed.
- **Auditlog**, view *Fouten en waarschuwingen*: per run staat de oorzaak in *Reden*.

## Bij een FOUT

| Melding | Wat te doen |
|---|---|
| KOOP niet bereikbaar | Meestal tijdelijk. Start CCM - 1 later opnieuw; al verwerkte publicaties komen niet dubbel. |
| KOOP gaf een foutmelding | De zoekopdracht is ongeldig of KOOP is gewijzigd. Controleer `cqlFilter` in `config/bron-koop-sru.json`. |
| 0 publicaties | Bijna altijd een defect, geen rustige maand. Controleer de bron op officielebekendmakingen.nl. |
| Meer dan 1000 resultaten | Verkort `lookbackDays` (KOOP levert maximaal 1000 per aanroep). |
| Verwerking vastgelopen | Open de mislukte run in Power Automate en kijk welke actie rood is. Start daarna opnieuw. |

## Wat je zelf kunt aanpassen

Alles staat in de repository. Na een wijziging: `scripts/deploy.sh` (zie `docs/02-deploy-mac.md`) en, bij een
wijziging van lijsten of views, één keer CCM - 0 draaien.

| Wat | Waar |
|---|---|
| Trefwoorden | `config/bron-koop-sru.json`, `keywords` |
| Maximum AI-analyses per run (kosten) | `config/bron-koop-sru.json`, `aiMaxPerRun` |
| Terugkijkperiode | `config/bron-koop-sru.json`, `lookbackDays` |
| Beslisregels van de AI | `ai/prompt-relevantieanalyse.md`, dan `scripts/update_prompt.py` |
| Kolommen, keuzes en views | `config/lists.json` (interne kolomnamen nooit wijzigen) |

## Goed om te weten

- **Licentie en verbindingen:** de HTTP-actie in CCM - 1 vraagt een Power Automate Premium-licentie. De flows gebruiken
  twee verbindingen: SharePoint en Dataverse (voor de AI Builder-prompt).
- **Na elke import staat CCM - 0 uit.** Zet hem alleen aan als je hem wilt draaien.
- **De AI ziet alleen metadata,** niet de wettekst. Een signaal is een voorstel; de beoordelaar beslist.
- **Ook AI-"nee" wordt een signaal,** in de view *AI: niet relevant (nalopen)*, zodat een mens het oordeel kan
  controleren.
