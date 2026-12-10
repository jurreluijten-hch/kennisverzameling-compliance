# SharePoint-lijsten (gegenereerd uit `config/lists.json`)

Normaal maakt de flow **CCM - 0 Setup SharePoint-lijsten** dit allemaal aan. Lukt dat niet, maak de lijsten dan met de hand
aan met precies deze **interne namen** (typ eerst de interne naam als kolomnaam, sla op, en wijzig daarna pas de weergavenaam).
Zet bij elke lijst de kolom *Title* op **geïndexeerd** en **unieke waarden afdwingen**, en zet versiebeheer aan.

## Cogas_Compliance_Verplichtingen

Masterregister complianceverplichtingen (startregister 25-11-2026; juridische toets nodig, naleving onbekend).

*Title* heet hier: **Verplichting-ID** (sleutel, uniek).

| Interne naam | Weergavenaam | Type | Keuzes / opmerking |
|---|---|---|---|
| `Domein` | Domein | Keuze | Energie, Methaan, Warmte, Cybersecurity, Weerbaarheid, Arbo, Ondergrond, Milieu, Privacy, AI & data, Fiscaal, Governance, Inkoop, Overig ; eigen waarden toegestaan |
| `Regeling` | Regeling | Eén regel tekst |  |
| `ArtikelGrondslag` | Artikel / grondslag | Meerdere regels tekst (platte tekst) |  |
| `Entiteit` | Entiteit | Eén regel tekst |  |
| `Verplichting` | Concrete verplichting / actie | Meerdere regels tekst (platte tekst) |  |
| `Proces` | Proces | Eén regel tekst |  |
| `VoorgesteldeEigenaar` | Voorgestelde eigenaar | Eén regel tekst |  |
| `Toepasselijkheid` | Toepasselijkheid | Eén regel tekst |  |
| `JuridischeStatus` | Juridische status | Eén regel tekst |  |
| `Impact` | Impact | Keuze | Kritiek, Hoog, Middel, Laag, Onbekend (standaard: Onbekend) |
| `Frequentie` | Frequentie | Eén regel tekst |  |
| `BewijsNaleving` | Bewijs voor naleving | Meerdere regels tekst (platte tekst) |  |
| `Nalevingsstatus` | Nalevingsstatus | Keuze | Naleving onbekend, Voldoet (bewijs vastgelegd), Voldoet deels, Voldoet niet, Niet van toepassing (gemotiveerd) (standaard: Naleving onbekend) |
| `Reviewstatus` | Reviewstatus | Keuze | Juridische toets nodig, In juridische toets, Juridisch gevalideerd, Vervallen (standaard: Juridische toets nodig) |
| `Toezichthouder` | Toezichthouder | Eén regel tekst |  |
| `BronUrl` | Officiele bron | Hyperlink |  |
| `LaatstGecontroleerd` | Laatst gecontroleerd | Datum (zonder tijd) |  |
| `ValidatieOpmerking` | Validatie-opmerking | Meerdere regels tekst (platte tekst) |  |

Views:

- **Per domein**: kolommen Title, Regeling, Entiteit, Impact, Nalevingsstatus, Reviewstatus, VoorgesteldeEigenaar. CAML: `<GroupBy Collapse='FALSE'><FieldRef Name='Domein'/></GroupBy><OrderBy><FieldRef Name='Title'/></OrderBy>`
- **Kritiek**: kolommen Title, Domein, Regeling, Entiteit, Verplichting, Reviewstatus, VoorgesteldeEigenaar. CAML: `<Where><Eq><FieldRef Name='Impact'/><Value Type='Choice'>Kritiek</Value></Eq></Where><OrderBy><FieldRef Name='Title'/></OrderBy>`
- **Juridische toets nodig**: kolommen Title, Domein, Regeling, Impact, VoorgesteldeEigenaar, ValidatieOpmerking. CAML: `<Where><Eq><FieldRef Name='Reviewstatus'/><Value Type='Choice'>Juridische toets nodig</Value></Eq></Where><OrderBy><FieldRef Name='Title'/></OrderBy>`

## Cogas_Wetgeving_Signalen

Wetgevingssignalen: AI-voorstel plus menselijke beoordeling. Een AI-oordeel is nooit een juridisch oordeel.

*Title* heet hier: **Signaal-ID** (sleutel, uniek).

| Interne naam | Weergavenaam | Type | Keuzes / opmerking |
|---|---|---|---|
| `Onderwerp` | Onderwerp | Meerdere regels tekst (platte tekst) |  |
| `Regeling` | Regeling | Eén regel tekst |  |
| `PublicatieId` | Publicatie-ID | Eén regel tekst |  |
| `Bron` | Bron | Eén regel tekst |  |
| `Documenttype` | Documenttype | Eén regel tekst |  |
| `Publicatiedatum` | Publicatiedatum | Datum (zonder tijd) |  |
| `Detectiedatum` | Detectiedatum | Datum en tijd |  |
| `BronUrl` | Officiele bron | Hyperlink |  |
| `JuridischeStatus` | Juridische status | Eén regel tekst |  |
| `Entiteit` | Entiteit | Eén regel tekst |  |
| `AI_Relevant` | AI: relevant | Keuze | ja, onzeker, nee, n.v.t. (standaard: n.v.t.) |
| `AI_Toepasselijkheid` | AI: toepasselijkheid | Keuze | voorwaardelijk, onbekend, niet relevant, n.v.t. (standaard: n.v.t.) |
| `AI_Impact` | AI: impact | Keuze | Kritiek, Hoog, Middel, Laag, Onbekend, n.v.t. (standaard: n.v.t.) |
| `AI_Domein` | AI: domein | Eén regel tekst |  |
| `AI_Wijzigingstype` | AI: wijzigingstype | Eén regel tekst |  |
| `AI_Entiteiten` | AI: entiteiten | Meerdere regels tekst (platte tekst) |  |
| `AI_Samenvatting` | AI: samenvatting | Meerdere regels tekst (platte tekst) |  |
| `AI_Motivatie` | AI: motivatie | Meerdere regels tekst (platte tekst) |  |
| `AI_VoorgesteldeVerplichtingen` | AI: voorgestelde verplichtingen | Eén regel tekst |  |
| `AI_Betrouwbaarheid` | AI: betrouwbaarheid | Keuze | Hoog, Middel, Laag, n.v.t. (standaard: n.v.t.) |
| `AI_JuridischOnderzoek` | AI: juridisch onderzoek vereist | Ja/Nee | standaard Ja |
| `AI_Status` | AI-status | Keuze | AI-voorstel, AI mislukt - handmatig beoordelen, Niet geanalyseerd (AI-limiet), Handmatig ingevoerd (standaard: Handmatig ingevoerd) |
| `AI_RuweOutput` | AI: ruwe output | Meerdere regels tekst (platte tekst) |  |
| `Impact` | Impact (beoordelaar) | Keuze | Kritiek, Hoog, Middel, Laag, Onbekend (standaard: Onbekend) |
| `Beoordelingsstatus` | Beoordelingsstatus | Keuze | Te beoordelen, In behandeling, Beoordeeld - relevant, Beoordeeld - niet relevant, Juridisch onderzoek vereist (standaard: Te beoordelen) |
| `Beoordelaar` | Beoordelaar | Persoon |  |
| `Beoordelingsdatum` | Beoordelingsdatum | Datum (zonder tijd) |  |
| `Beoordelingstoelichting` | Toelichting beoordelaar | Meerdere regels tekst (platte tekst) |  |
| `GekoppeldeVerplichtingen` | Gekoppelde verplichtingen | Opzoeken (meerdere waarden) | naar Cogas_Compliance_Verplichtingen.Title |
| `Vervolgactie` | Vervolgactie | Meerdere regels tekst (platte tekst) |  |
| `Actiehouder` | Actiehouder | Eén regel tekst |  |
| `Deadline` | Deadline | Datum (zonder tijd) |  |

Views:

- **Te beoordelen**: kolommen Title, Onderwerp, AI_Relevant, AI_Impact, AI_Samenvatting, AI_VoorgesteldeVerplichtingen, BronUrl, Publicatiedatum, Beoordelingsstatus. CAML: `<Where><And><Eq><FieldRef Name='Beoordelingsstatus'/><Value Type='Choice'>Te beoordelen</Value></Eq><Neq><FieldRef Name='AI_Relevant'/><Value Type='Choice'>nee</Value></Neq></And></Where><OrderBy><FieldRef Name='Detectiedatum' Ascending='FALSE'/></OrderBy>`
- **AI: niet relevant (nalopen)**: kolommen Title, Onderwerp, AI_Motivatie, BronUrl, Publicatiedatum, Beoordelingsstatus. CAML: `<Where><And><Eq><FieldRef Name='Beoordelingsstatus'/><Value Type='Choice'>Te beoordelen</Value></Eq><Eq><FieldRef Name='AI_Relevant'/><Value Type='Choice'>nee</Value></Eq></And></Where><OrderBy><FieldRef Name='Detectiedatum' Ascending='FALSE'/></OrderBy>`
- **AI kritiek of hoog**: kolommen Title, Onderwerp, AI_Impact, AI_Motivatie, BronUrl, Beoordelingsstatus, Beoordelaar. CAML: `<Where><And><Or><Eq><FieldRef Name='AI_Impact'/><Value Type='Choice'>Kritiek</Value></Eq><Eq><FieldRef Name='AI_Impact'/><Value Type='Choice'>Hoog</Value></Eq></Or><Neq><FieldRef Name='Beoordelingsstatus'/><Value Type='Choice'>Beoordeeld - niet relevant</Value></Neq></And></Where><OrderBy><FieldRef Name='Detectiedatum' Ascending='FALSE'/></OrderBy>`
- **Deze week**: kolommen Title, Onderwerp, AI_Relevant, AI_Impact, Beoordelingsstatus, BronUrl. CAML: `<Where><Geq><FieldRef Name='Created'/><Value Type='DateTime'><Today OffsetDays='-7'/></Value></Geq></Where><OrderBy><FieldRef Name='Created' Ascending='FALSE'/></OrderBy>`
- **Beoordeeld**: kolommen Title, Onderwerp, Impact, Beoordelingsstatus, Beoordelaar, Beoordelingsdatum, GekoppeldeVerplichtingen, Actiehouder, Deadline. CAML: `<Where><Or><Eq><FieldRef Name='Beoordelingsstatus'/><Value Type='Choice'>Beoordeeld - relevant</Value></Eq><Eq><FieldRef Name='Beoordelingsstatus'/><Value Type='Choice'>Beoordeeld - niet relevant</Value></Eq></Or></Where><OrderBy><FieldRef Name='Beoordelingsdatum' Ascending='FALSE'/></OrderBy>`

## Cogas_Wetgeving_Bronversies

Onveranderlijke registratie van iedere opgehaalde publicatieversie (dedup-sleutel = publicatie-ID + versie).

*Title* heet hier: **Versiesleutel** (sleutel, uniek).

| Interne naam | Weergavenaam | Type | Keuzes / opmerking |
|---|---|---|---|
| `PublicatieId` | Publicatie-ID | Eén regel tekst |  |
| `Versie` | Versie | Getal (0 decimalen) |  |
| `Titel` | Titel | Meerdere regels tekst (platte tekst) |  |
| `Publicatieblad` | Publicatieblad | Eén regel tekst |  |
| `Documenttype` | Documenttype | Eén regel tekst |  |
| `Organisatie` | Organisatie | Eén regel tekst |  |
| `Onderwerpen` | Onderwerpen | Meerdere regels tekst (platte tekst) |  |
| `Publicatiedatum` | Publicatiedatum | Datum (zonder tijd) |  |
| `WijzigingWork` | Tijdstip wijziging (bron) | Eén regel tekst |  |
| `BronUrl` | Officiele bron | Hyperlink |  |
| `XmlUrl` | XML-manifestatie | Hyperlink |  |
| `Bron` | Bron | Eén regel tekst |  |
| `RunId` | Flow-run | Eén regel tekst |  |
| `Prefilter` | Prefilter | Keuze | Trefwoordmatch, Geen match |
| `Trefwoorden` | Trefwoorden | Eén regel tekst |  |
| `AI_Oordeel` | AI-oordeel | Eén regel tekst |  |
| `SignaalId` | Signaal-ID | Eén regel tekst |  |

Views:

- **Recent**: kolommen Title, Titel, Publicatieblad, Documenttype, Publicatiedatum, Prefilter, AI_Oordeel, SignaalId. CAML: `<OrderBy><FieldRef Name='Created' Ascending='FALSE'/></OrderBy>`
- **AI niet relevant (steekproef)**: kolommen Title, Titel, Trefwoorden, AI_Oordeel, BronUrl. CAML: `<Where><Contains><FieldRef Name='AI_Oordeel'/><Value Type='Text'>nee</Value></Contains></Where><OrderBy><FieldRef Name='Created' Ascending='FALSE'/></OrderBy>`

## Cogas_Bronnen_Dekking

Bronnenregister en dekking: welke bronnen bestaan, welke technisch zijn aangesloten en wanneer de laatste geslaagde controle was.

*Title* heet hier: **Bron-ID** (sleutel, uniek).

| Interne naam | Weergavenaam | Type | Keuzes / opmerking |
|---|---|---|---|
| `Bronnaam` | Bron | Eén regel tekst |  |
| `Categorie` | Categorie | Eén regel tekst |  |
| `BronUrl` | URL | Hyperlink |  |
| `Frequentie` | Frequentie | Eén regel tekst |  |
| `Eigenaar` | Eigenaar | Eén regel tekst |  |
| `Implementatiestatus` | Implementatiestatus | Keuze | Technisch aangesloten (MVP), Niet technisch aangesloten, Handmatig referentie ; eigen waarden toegestaan |
| `Controleontwerp` | Controleontwerp | Meerdere regels tekst (platte tekst) |  |
| `RisicoBijUitval` | Risico bij uitval | Keuze | Kritiek, Hoog, Middel, Laag |
| `LaatsteRun` | Laatste run | Datum en tijd |  |
| `LaatsteSucces` | Laatst succesvol | Datum en tijd |  |
| `LaatsteStatus` | Laatste status | Keuze | Nog niet gedraaid, OK, WAARSCHUWING, FOUT (standaard: Nog niet gedraaid) |
| `LaatsteQuery` | Exacte query laatste run | Meerdere regels tekst (platte tekst) |  |
| `AantalOpgehaald` | Aantal opgehaald | Getal (0 decimalen) |  |
| `AantalNieuw` | Aantal nieuw | Getal (0 decimalen) |  |
| `AantalSignalen` | Aantal signalen | Getal (0 decimalen) |  |
| `Dekkingslabel` | Dekkingslabel | Meerdere regels tekst (platte tekst) |  |
| `Foutmelding` | Foutmelding | Meerdere regels tekst (platte tekst) |  |

Views:

- **Status**: kolommen Title, Bronnaam, Implementatiestatus, LaatsteStatus, LaatsteSucces, AantalOpgehaald, AantalNieuw, AantalSignalen, RisicoBijUitval. CAML: `<OrderBy><FieldRef Name='Title'/></OrderBy>`
- **Bronstoringen**: kolommen Title, Bronnaam, LaatsteStatus, LaatsteRun, LaatsteSucces, Foutmelding. CAML: `<Where><And><Eq><FieldRef Name='Implementatiestatus'/><Value Type='Choice'>Technisch aangesloten (MVP)</Value></Eq><Neq><FieldRef Name='LaatsteStatus'/><Value Type='Choice'>OK</Value></Neq></And></Where><OrderBy><FieldRef Name='Title'/></OrderBy>`

## Cogas_Compliance_Auditlog

Auditlog: bronruns, AI-acties, setup en rapportages. Alleen flows schrijven hierin; gebruikers lezen.

*Title* heet hier: **Gebeurtenis** (sleutel, uniek).

| Interne naam | Weergavenaam | Type | Keuzes / opmerking |
|---|---|---|---|
| `Tijdstip` | Tijdstip | Datum en tijd |  |
| `ActorType` | Actortype | Keuze | Flow, AI, Mens |
| `Actor` | Actor | Eén regel tekst |  |
| `ObjectType` | Objecttype | Keuze | Bronrun, Signaal, Verplichting, Setup, Rapportage |
| `ObjectId` | Object-ID | Eén regel tekst |  |
| `Status` | Status | Keuze | OK, WAARSCHUWING, FOUT |
| `OudeWaarde` | Oude waarde | Meerdere regels tekst (platte tekst) |  |
| `NieuweWaarde` | Nieuwe waarde | Meerdere regels tekst (platte tekst) |  |
| `Reden` | Reden | Meerdere regels tekst (platte tekst) |  |
| `Bronverwijzing` | Bronverwijzing | Meerdere regels tekst (platte tekst) |  |
| `FlowRunId` | Flow-run | Eén regel tekst |  |
| `Details` | Details (JSON) | Meerdere regels tekst (platte tekst) |  |

Views:

- **Bronruns**: kolommen Title, Tijdstip, Status, ObjectId, NieuweWaarde, Reden. CAML: `<Where><Eq><FieldRef Name='ObjectType'/><Value Type='Choice'>Bronrun</Value></Eq></Where><OrderBy><FieldRef Name='Tijdstip' Ascending='FALSE'/></OrderBy>`
- **Weekrapportages**: kolommen Title, Tijdstip, Status, NieuweWaarde, Reden. CAML: `<Where><Eq><FieldRef Name='ObjectType'/><Value Type='Choice'>Rapportage</Value></Eq></Where><OrderBy><FieldRef Name='Tijdstip' Ascending='FALSE'/></OrderBy>`
- **Fouten en waarschuwingen**: kolommen Title, Tijdstip, ObjectType, Status, Reden, FlowRunId. CAML: `<Where><Neq><FieldRef Name='Status'/><Value Type='Choice'>OK</Value></Neq></Where><OrderBy><FieldRef Name='Tijdstip' Ascending='FALSE'/></OrderBy>`
