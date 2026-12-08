# 2. Deployen vanaf je Mac (stap voor stap)

Reken op ongeveer een uur voor de eerste keer, waarvan het meeste wachten en klikken in de portal.

## Stap 0. Eenmalig voorbereiden

```bash
git clone https://github.com/jurreluijten-hch/kennisverzameling-compliance.git
cd kennisverzameling-compliance
python3 -m pip install --user openpyxl
mkdir -p input
cp ~/Downloads/Cogas_Compliance_Register_2026-11-25.xlsx input/   # map input/ staat in .gitignore
```

Inloggen met pac en je omgeving vinden:

```bash
pac auth create --tenant 15ce811e-93e1-4414-a7ad-c24f1cc446c0     # opent browser-login
pac env list                                                       # noteer de Environment URL
pac env select --environment https://JOUWORG.crm4.dynamics.com
```

## Stap 1. SharePoint-site maken (portal, 2 minuten)

SharePoint > *Site maken* > Teamsite, naam bijv. **CogasCompliance**. Noteer de URL, bijv.
`https://hetconsultancyhuis.sharepoint.com/sites/CogasCompliance` (zonder `/` aan het eind).

## Stap 2. Solution bouwen en importeren

```bash
chmod +x scripts/deploy.sh
scripts/deploy.sh \
  --env  https://JOUWORG.crm4.dynamics.com \
  --site https://JOUWTENANT.sharepoint.com/sites/CogasCompliance \
  --mail jouw.naam@jouwbedrijf.nl
```

Het script:
1. leest het Excel-startregister (`build/seed/`),
2. genereert de solution (`build/solution/`) met jouw site en mailadres in de Config-stappen,
3. valideert de bestanden statisch,
4. pakt in met `pac solution pack` (valt terug op de Python-zip als dat faalt),
5. importeert met `pac solution import`.

Alle drie flows komen **uitgeschakeld** binnen. Dat is bewust.

## Stap 3. Connection references koppelen (portal)

make.powerautomate.com > *Solutions* > **Cogas Compliance MVP** > *Connection references*. Open er drie en kies/maak een connectie met jouw account:

| Connection reference | Connector |
|---|---|
| CCM SharePoint | SharePoint |
| CCM Office 365 Outlook | Office 365 Outlook |
| CCM Dataverse (AI Builder-prompt) | Microsoft Dataverse |

(Automatisch kan ook: `pac solution create-settings --solution-zip build/CogasComplianceMVP_pac.zip --settings-file deployment/settings.json`, vul de `ConnectionId`'s in (te vinden met `pac connection list`) en draai het deploy-script opnieuw. Voor de eerste keer is de portal sneller.)

## Stap 4. Lijsten aanmaken: flow "CCM - 0 Setup SharePoint-lijsten"

1. Open de flow in de solution > *Turn on* > *Run*.
2. Vul de site-URL in en start.
3. Duur: ca. 5 tot 10 minuten (ongeveer 450 SharePoint-aanroepen).
4. Controleer in SharePoint: vijf lijsten `Cogas_*`, 52 verplichtingen, 6 signalen, 16 bronnen, en een regel in `Cogas_Compliance_Auditlog`.

De flow is **idempotent**: opnieuw draaien maakt niets dubbel (lijsten, kolommen, views en items worden eerst gecontroleerd). Mislukt hij halverwege, los het op en draai hem opnieuw.

Lukt de setup-flow helemaal niet? Maak de lijsten handmatig volgens `docs/04-sharepoint-lijsten.md` en draai de setup-flow daarna alsnog: die slaat bestaande lijsten en kolommen over en laadt alleen het startregister.

## Stap 5. AI Builder-prompt maken

Volg `docs/03-ai-prompt-inrichten.md`. Je eindigt met een **prompt-ID** (GUID). Bouw en importeer daarna opnieuw met dat ID (versienummer ophogen):

```bash
scripts/deploy.sh --env ... --site ... --mail ... --prompt-id <GUID> --version 1.0.0.2
```

(Of: open de flow *CCM - 1* en vervang in de stap **Config** de waarde `promptId`.)

Zolang het prompt-ID op `00000000-...` staat, slaat de flow de AI-stap over en maakt hij signalen aan met status *Niet geanalyseerd (AI-limiet)*. Zo kun je de keten al testen zonder credits.

## Stap 6. Dagelijkse en wekelijkse flow aanzetten en testen

1. **CCM - 1 Dagelijkse bronmonitor**: *Turn on*, daarna *Run* (handmatig testen kan bij een Recurrence-trigger gewoon via *Run*).
   - Eerste run: ~390 publicaties over 30 dagen, ~60 trefwoordmatches, maximaal 25 AI-aanroepen (instelbaar in `config/bron-koop-sru.json` > `aiMaxPerRun`). Duur: ca. 10-20 minuten.
   - Controleer: `Cogas_Wetgeving_Bronversies` gevuld, signalen in `Cogas_Wetgeving_Signalen` view *Te beoordelen*, bronrecord `BRON-KOOP-SRU` op status OK, regel in auditlog.
   - Draai direct nog een keer: er mogen **geen** nieuwe signalen of bronversies bijkomen (dedup-test).
2. **CCM - 2 Wekelijkse rapportage**: *Turn on*, *Run*. Controleer de mail.

## Stap 7. Werken met de MVP (beoordelaar)

1. SharePoint > `Cogas_Wetgeving_Signalen` > view **Te beoordelen**.
2. Open een signaal, klik de officiële bron, lees het AI-voorstel.
3. Vul in: *Beoordelingsstatus*, *Beoordelaar*, *Beoordelingsdatum*, *Impact (beoordelaar)*, *Toelichting*, en koppel eventueel **Gekoppelde verplichtingen** (opzoekveld naar het register), *Actiehouder*, *Deadline*.
4. Wijzigingen worden bijgehouden via SharePoint-versiegeschiedenis (staat aan op alle lijsten).

## Als de import faalt

| Foutmelding (strekking) | Oplossing |
|---|---|
| Taal/language code niet geldig | Opnieuw met `--lang 1043` |
| Connection reference / connector ontbreekt | Controleer of de connector in de omgeving beschikbaar is en of DLP hem toestaat |
| Fout in workflow-definitie bij import | Stuur de volledige fout terug; de generator wordt aangepast. Terugval: importeer alleen de setup-flow of bouw de flow na in de designer met de JSON in `build/solution/Workflows/` als referentie |
| `pac solution pack` faalt | Het script gebruikt dan automatisch `build/CogasComplianceMVP_unmanaged.zip`; importeer die desnoods via de portal (*Solutions > Import*) |

## Later automatisch laten uitvoeren

Alle stappen behalve 1, 3 en 5 zijn command-line en kunnen ook via een Claude Remote Control-sessie op je Mac worden gedraaid. Stap 1, 3 en 5 vragen jouw login/toestemming in de portal.
