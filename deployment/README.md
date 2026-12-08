# deployment/

`settings.json` (niet in git) is het pac-instellingenbestand voor connection references. Maak het met:

```bash
pac solution create-settings --solution-zip build/CogasComplianceMVP_pac.zip --settings-file deployment/settings.json
pac connection list            # zoek de ConnectionId's van SharePoint, Office 365 Outlook en Dataverse
```

Vul per connection reference de `ConnectionId` in. `scripts/deploy.sh` gebruikt het bestand automatisch als het bestaat.
