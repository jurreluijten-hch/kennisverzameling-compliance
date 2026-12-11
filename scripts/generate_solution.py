#!/usr/bin/env python3
"""Genereert de Power Platform-solution 'CogasComplianceMVP' (unmanaged) als uitgepakte broncode
voor `pac solution pack`, plus een direct importeerbare zip als terugvaloptie.

Gebruik:
    python3 scripts/extract_seed.py input/Cogas_Compliance_Register_2026-11-25.xlsx
    python3 scripts/generate_solution.py [--lang 1043] [--version 1.0.0.1]

Invoer:  config/lists.json, config/bron-koop-sru.json, build/seed/*.json (optioneel; zonder seed
         maakt de setup-flow alleen lege lijsten).
Uitvoer: build/solution/            uitgepakte solution (Other/, Workflows/) voor pac
         build/CogasComplianceMVP_unmanaged.zip   direct importeerbare zip

Flows in de solution (alle drie geïmporteerd als UIT):
    CCM - 0 Setup SharePoint-lijsten     handmatige trigger, maakt lijsten/kolommen/views + seed
    CCM - 1 Dagelijkse bronmonitor       werkdagen 08:00, KOOP SRU -> dedup -> AI -> signalen
    CCM - 2 Wekelijkse rapportage        vrijdag 15:00, weekoverzicht + dekking als item in de auditlog

Geen e-mail: gebruikers werken in SharePoint met views (Te beoordelen, AI kritiek of hoog, Bronstatus,
Fouten en waarschuwingen, Weekrapportages). Alleen SharePoint en Dataverse (AI-prompt) zijn nodig.
"""
import argparse
import json
import pathlib
import shutil
import uuid
import zipfile
from xml.sax.saxutils import escape, quoteattr

from flowlib import (H_MERGE, Seq, append, compose, cond, definition, flow_file, foreach, incr, init_var,
                     run_prompt, scope, set_var, sp, terminate)

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
NS = uuid.UUID("6f1f3c2e-8f43-4c55-9c1e-0c0a5a0c0c01")

SOLUTION = "CogasComplianceMVP"
PUBLISHER = "cogasccm"
PREFIX = "ccm"

CONN = {
    "shared_sharepointonline": f"{PREFIX}_sharedsharepointonline_ccm",
    "shared_commondataserviceforapps": f"{PREFIX}_sharedcommondataserviceforapps_ccm",
}
CONN_DISPLAY = {
    "shared_sharepointonline": "CCM SharePoint",
    "shared_commondataserviceforapps": "CCM Dataverse (AI Builder-prompt)",
}

L_VERPL = "Cogas_Compliance_Verplichtingen"
L_SIGN = "Cogas_Wetgeving_Signalen"
L_VERS = "Cogas_Wetgeving_Bronversies"
L_BRON = "Cogas_Bronnen_Dekking"
L_AUDIT = "Cogas_Compliance_Auditlog"

PLACEHOLDER_SITE = "https://JOUWTENANT.sharepoint.com/sites/CogasCompliance"
PLACEHOLDER_MAIL = "jouw.naam@jouwbedrijf.nl"
PLACEHOLDER_PROMPT = "00000000-0000-0000-0000-000000000000"
RUN_ID = "@{workflow()?['run']?['name']}"


def gid(name):
    return str(uuid.uuid5(NS, name))


def wdl_safe(v):
    """Voorkom dat tekst uit Excel als WDL-expressie wordt gelezen."""
    if isinstance(v, str):
        v = v.replace("@{", "@@{")
        return "@" + v if v.startswith("@") else v
    if isinstance(v, list):
        return [wdl_safe(x) for x in v]
    if isinstance(v, dict):
        return {k: wdl_safe(x) for k, x in v.items()}
    return v


# --------------------------------------------------------------------------- SharePoint-schema

def field_xml(f):
    n, d, t = f["name"], f["displayName"], f["type"]
    a = f"Name={quoteattr(n)} StaticName={quoteattr(n)} DisplayName={quoteattr(d)}"
    if t == "Text":
        return f'<Field Type="Text" {a} MaxLength="255" />'
    if t == "Note":
        return f'<Field Type="Note" {a} NumLines="6" RichText="FALSE" UnlimitedLengthInDocumentLibrary="TRUE" />'
    if t == "Number":
        return f'<Field Type="Number" {a} Decimals="0" />'
    if t == "URL":
        return f'<Field Type="URL" {a} Format="Hyperlink" />'
    if t in ("DateOnly", "DateTime"):
        return f'<Field Type="DateTime" {a} Format="{t}" />'
    if t == "Boolean":
        return f'<Field Type="Boolean" {a}><Default>{f.get("default", "0")}</Default></Field>'
    if t == "User":
        return f'<Field Type="User" {a} UserSelectionMode="PeopleOnly" UserSelectionScope="0" />'
    if t == "LookupMulti":
        assert f["lookupList"] == L_VERPL
        return (f'<Field Type="LookupMulti" {a} Mult="TRUE" List="{{__VERPLICHTINGEN_LIST_ID__}}" '
                f'ShowField={quoteattr(f["showField"])} />')
    if t == "Choice":
        fill = "TRUE" if f.get("fillIn") else "FALSE"
        default = f'<Default>{escape(f["default"])}</Default>' if f.get("default") else ""
        choices = "".join(f"<CHOICE>{escape(c)}</CHOICE>" for c in f["choices"])
        return f'<Field Type="Choice" {a} Format="Dropdown" FillInChoice="{fill}">{default}<CHOICES>{choices}</CHOICES></Field>'
    raise ValueError(t)


def seed_item(item, fields):
    types = {f["name"]: f["type"] for f in fields}
    out = {}
    for k, v in item.items():
        if v is None or v == "":
            continue
        if types.get(k) == "URL":
            v = {"__metadata": {"type": "SP.FieldUrlValue"}, **v}
        out[k] = v
    return out


def load_schema():
    cfg = json.loads((ROOT / "config" / "lists.json").read_text(encoding="utf-8"))
    seeds = {}
    for lst, fname in ((L_VERPL, "verplichtingen"), (L_SIGN, "signalen"), (L_BRON, "bronnen")):
        p = BUILD / "seed" / f"{fname}.json"
        seeds[lst] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    lists = []
    for l in cfg["lists"]:
        lists.append({
            "title": l["title"],
            "description": l["description"],
            "titleDisplayName": l["titleDisplayName"],
            "fields": [{"name": f["name"], "schemaXml": field_xml(f),
                        # 24 = interne naam + standaardweergave; 8 = alleen interne naam (veld niet in "Alle items")
                        "options": 8 if f.get("hideInDefaultView") else 24,
                        # bestaande velden: weergavenaam en keuzes bijwerken (interne naam blijft)
                        "update": ({"__metadata": {"type": "SP.FieldChoice"}, "Title": f["displayName"],
                                    "Choices": {"results": f["choices"]}} if f["type"] == "Choice"
                                   else {"__metadata": {"type": "SP.Field"}, "Title": f["displayName"]})} for f in l["fields"]],
            "defaultViewFields": ["LinkTitle"] + [f["name"] for f in l["fields"] if not f.get("hideInDefaultView")],
            "views": [{"title": v["title"], "query": v["query"],
                       "fields": ["LinkTitle" if x == "Title" else x for x in v["fields"]]} for v in l["views"]],
            "seed": [seed_item(i, l["fields"]) for i in seeds.get(l["title"], [])],
        })
    return cfg, lists


# --------------------------------------------------------------------------- Flow 0: setup

def flow_setup(lists):
    trig = {"manual": {"type": "Request", "kind": "Button", "inputs": {"schema": {
        "type": "object",
        "properties": {"text": {"title": "SharePoint-site-URL", "type": "string", "x-ms-dynamically-added": True,
                                "description": "Bijv. https://tenant.sharepoint.com/sites/CogasCompliance (zonder / aan het eind)",
                                "x-ms-content-hint": "TEXT"}},
        "required": ["text"]}}}}

    m = Seq()
    m.add("Config", compose({"siteUrl": "@{trim(triggerBody()?['text'])}"}), after="")
    m.add("Schema", compose(wdl_safe({"lists": lists})))
    m.add("Init_VerplichtingenListId", init_var("VerplichtingenListId", "string", ""))
    m.add("Init_Log", init_var("Log", "array", []))

    L = "items('Per_lijst')"
    LT = f"@{{{L}?['title']}}"

    # -- per veld
    fv = Seq()
    fv.add("Get_veld", sp("GET", f"_api/web/lists/GetByTitle('{LT}')/fields?$filter=InternalName eq '@{{items('Per_veld')?['name']}}'&$select=Id"), after="")
    fy = Seq()
    fy.add("Body_veld", compose({"parameters": {
        "__metadata": {"type": "SP.XmlSchemaFieldCreationInformation"},
        "SchemaXml": "@{replace(items('Per_veld')?['schemaXml'], '__VERPLICHTINGEN_LIST_ID__', variables('VerplichtingenListId'))}",
        "Options": "@items('Per_veld')?['options']"}}), after="")
    fy.add("Maak_veld", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/fields/CreateFieldAsXml", "@{outputs('Body_veld')}"))
    fy.add("Log_veld", append("Log", f"Kolom aangemaakt: {LT}.@{{items('Per_veld')?['name']}}"))
    fn = Seq()
    fn.add("Werk_veld_bij", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/fields/getbyinternalnameortitle('@{{items('Per_veld')?['name']}}')",
                               "@{items('Per_veld')?['update']}", H_MERGE), after="")
    fn.add("Log_veld_niet_bijgewerkt", append("Log", f"LET OP: kolom niet bijgewerkt: {LT}.@{{items('Per_veld')?['name']}}"),
           after={"Werk_veld_bij": ["Failed", "TimedOut"]})
    fv.add("Veld_bestaat_niet", cond("@equals(length(body('Get_veld')?['value']), 0)", fy, fn))

    # -- per view (aanmaken als hij ontbreekt; kolommen en volgorde altijd gelijkzetten met config/lists.json)
    VID = "first(body('Get_view_id')?['value'])?['Id']"
    vf = Seq()
    vf.add("Voeg_viewkolom_toe", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/views(guid'@{{{VID}}}')/ViewFields/AddViewField('@{{items('Per_viewkolom')}}')", ""), after="")
    vv = Seq()
    vv.add("Get_view", sp("GET", f"_api/web/lists/GetByTitle('{LT}')/views?$filter=Title eq '@{{items('Per_view')?['title']}}'&$select=Id"), after="")
    vy = Seq()
    vy.add("Body_view", compose({"__metadata": {"type": "SP.View"}, "Title": "@{items('Per_view')?['title']}",
                                 "ViewQuery": "@{items('Per_view')?['query']}", "RowLimit": 100, "PersonalView": False}), after="")
    vy.add("Maak_view", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/views", "@{outputs('Body_view')}"))
    vy.add("Log_view", append("Log", f"View aangemaakt: {LT} / @{{items('Per_view')?['title']}}"))
    vv.add("View_bestaat_niet", cond("@equals(length(body('Get_view')?['value']), 0)", vy, Seq()))
    vv.add("Get_view_id", sp("GET", f"_api/web/lists/GetByTitle('{LT}')/views?$filter=Title eq '@{{items('Per_view')?['title']}}'&$select=Id"))
    vv.add("Leeg_viewkolommen", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/views(guid'@{{{VID}}}')/ViewFields/RemoveAllViewFields", ""))
    vv.add("Per_viewkolom", foreach("@items('Per_view')?['fields']", vf))

    # -- standaardweergave ("Alle items"): kolommen en volgorde uit config/lists.json
    df = Seq()
    df.add("Voeg_standaardkolom_toe", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/DefaultView/ViewFields/AddViewField('@{{items('Per_standaardkolom')}}')", ""), after="")

    # -- per seed-item
    sv = Seq()
    sv.add("Get_item", sp("GET", f"_api/web/lists/GetByTitle('{LT}')/items?$filter=Title eq '@{{items('Per_seed')?['Title']}}'&$select=Id"), after="")
    sy = Seq()
    sy.add("Body_item", compose("@setProperty(items('Per_seed'), '__metadata', json(concat('{\"type\":\"', body('Get_lijstinfo')?['ListItemEntityTypeFullName'], '\"}')))"), after="")
    sy.add("Maak_item", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/items", "@{outputs('Body_item')}"))
    sv.add("Item_bestaat_niet", cond("@equals(length(body('Get_item')?['value']), 0)", sy, Seq()))

    # -- per lijst
    lv = Seq()
    lv.add("Get_lijst", sp("GET", f"_api/web/lists?$filter=Title eq '{LT}'&$select=Id"), after="")
    ly = Seq()
    ly.add("Body_lijst", compose({"__metadata": {"type": "SP.List"}, "BaseTemplate": 100, "Title": LT,
                                  "Description": f"@{{{L}?['description']}}", "EnableVersioning": True,
                                  "AllowContentTypes": True, "OnQuickLaunch": True}), after="")
    ly.add("Maak_lijst", sp("POST", "_api/web/lists", "@{outputs('Body_lijst')}"))
    ly.add("Log_lijst", append("Log", f"Lijst aangemaakt: {LT}"))
    lv.add("Lijst_bestaat_niet", cond("@equals(length(body('Get_lijst')?['value']), 0)", ly, Seq()))
    lv.add("Get_lijstinfo", sp("GET", f"_api/web/lists/GetByTitle('{LT}')?$select=Id,ListItemEntityTypeFullName"))
    vy2 = Seq()
    vy2.add("Zet_VerplichtingenListId", set_var("VerplichtingenListId", "@{body('Get_lijstinfo')?['Id']}"), after="")
    lv.add("Is_verplichtingenlijst", cond(f"@equals({L}?['title'], '{L_VERPL}')", vy2, Seq()))
    lv.add("Titelkolom_index", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/fields/getbyinternalnameortitle('Title')",
                                  f"{{\"__metadata\":{{\"type\":\"SP.Field\"}},\"Title\":\"@{{{L}?['titleDisplayName']}}\",\"Indexed\":true}}",
                                  H_MERGE))
    lv.add("Titelkolom_uniek", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/fields/getbyinternalnameortitle('Title')",
                                  "{\"__metadata\":{\"type\":\"SP.Field\"},\"EnforceUniqueValues\":true}", H_MERGE))
    lv.add("Per_veld", foreach(f"@{L}?['fields']", fv))
    lv.add("Leeg_standaardweergave", sp("POST", f"_api/web/lists/GetByTitle('{LT}')/DefaultView/ViewFields/RemoveAllViewFields", ""))
    lv.add("Per_standaardkolom", foreach(f"@{L}?['defaultViewFields']", df))
    lv.add("Per_view", foreach(f"@{L}?['views']", vv))
    lv.add("Per_seed", foreach(f"@{L}?['seed']", sv))

    m.add("Per_lijst", foreach("@outputs('Schema')?['lists']", lv))
    m.add("Get_auditinfo", sp("GET", f"_api/web/lists/GetByTitle('{L_AUDIT}')?$select=ListItemEntityTypeFullName"))
    m.add("Body_audit", compose({
        "__metadata": {"type": "@{body('Get_auditinfo')?['ListItemEntityTypeFullName']}"},
        "Title": "Setup SharePoint-lijsten @{utcNow()}",
        "Tijdstip": "@{utcNow()}", "ActorType": "Flow", "Actor": "CCM - 0 Setup SharePoint-lijsten",
        "ObjectType": "Setup", "ObjectId": "SETUP", "Status": "OK",
        "NieuweWaarde": "@{join(variables('Log'), decodeUriComponent('%0A'))}",
        "Reden": "Eenmalige/idempotente inrichting van lijsten, kolommen, views en startregister.",
        "FlowRunId": RUN_ID}))
    m.add("Schrijf_audit", sp("POST", f"_api/web/lists/GetByTitle('{L_AUDIT}')/items", "@{outputs('Body_audit')}"))
    m.add("Resultaat", compose("@variables('Log')"))
    return flow_file(definition(trig, m.actions), {"shared_sharepointonline": CONN["shared_sharepointonline"]})


# --------------------------------------------------------------------------- Flow 1: dagelijks

def as_array(expr):
    """Maakt van een OWMS-veld (object of array) altijd een array, zonder eager-evaluatie-valkuilen in if()."""
    return f"json(if(startsWith(string(coalesce({expr}, '')), '['), string({expr}), concat('[', string(coalesce({expr}, '')), ']')))"


def pick(base, path, mode="first"):
    """Leest het '$'-deel van een OWMS-veld dat object of array kan zijn (first of last element)."""
    p = base + "".join(f"?['{x}']" for x in path)
    fn = "first" if mode == "first" else "last"
    return f"{fn}({as_array(p)})?['$']"


# Paden in een KOOP SRU-record (JSON), gebruikt in Select_Normaliseer.
META = "item()?['recordData']?['gzd']?['originalData']?['meta']"
ENR = "item()?['recordData']?['gzd']?['enrichedData']"
IDENT = f"{META}?['owmskern']?['identifier']"
VERSION = pick(META, ["owmsmantel", "hasVersion"], "last")


def flow_daily(src, site, prompt_id):
    """CCM - 1: haalt KOOP-publicaties op, legt nieuwe vast in Bronversies, laat trefwoordmatches door de AI
    beoordelen en maakt er een signaal van. Opbouw (bewust eenvoudig gehouden voor beheer):

      1. Voorbereiding  - instellingen, register voor de AI
      2. Verwerking     - één scope: KOOP ophalen, ontdubbelen, per nieuwe publicatie vastleggen en beoordelen
      3. Afronding      - draait ALTIJD: bronstatus en één auditregel (OK / WAARSCHUWING / FOUT)
    """
    trig = {"Werkdagen_0800": {"type": "Recurrence", "recurrence": {
        "frequency": "Week", "interval": 1, "timeZone": "W. Europe Standard Time",
        "schedule": {"weekDays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], "hours": ["8"], "minutes": [0]}}}}

    # SharePoint-aanroepen met odata=nometadata: geen "__metadata"-type per lijst nodig.
    HP = {"Accept": "application/json;odata=nometadata", "Content-Type": "application/json;odata=nometadata"}
    HM = dict(HP, **{"IF-MATCH": "*", "X-HTTP-Method": "MERGE"})

    def items(lst):
        return f"_api/web/lists/GetByTitle('{lst}')/items"

    C = "outputs('Config')"
    I = "items('Per_publicatie')"
    A = "variables('aiResult')"

    # ------------------------------------------------------------------ 1. voorbereiding
    m = Seq()
    m.add("Config", compose({
        "siteUrl": site,
        "promptId": prompt_id,
        "bronId": src["bronId"],
        "endpoint": src["endpoint"],
        "lookbackDays": src["lookbackDays"],
        "maxRecords": src["maxRecords"],
        "aiMaxPerRun": src["aiMaxPerRun"],
        "cqlFilter": src["cqlFilter"],
        "keywords": src["keywords"],
    }), after="")
    for n, t, v in (("fetchError", "string", ""), ("opgehaald", "integer", 0), ("nieuw", "integer", 0),
                    ("signalen", "integer", 0), ("aiCount", "integer", 0), ("aiFail", "integer", 0),
                    ("aiResult", "object", {})):
        m.add(f"Init_{n}", init_var(n, t, v))
    m.add("Compose_Peildatum", compose(f"@formatDateTime(addDays(utcNow(), mul(-1, {C}?['lookbackDays'])), 'yyyy-MM-dd')"))
    m.add("Compose_CQL", compose(f"c.product-area==officielepublicaties AND dt.available>=@{{outputs('Compose_Peildatum')}} AND @{{{C}?['cqlFilter']}} sortBy dt.available /sort.descending"))
    m.add("Get_Bronrecord", sp("GET", f"{items(L_BRON)}?$filter=Title eq '@{{{C}?['bronId']}}'&$select=Id,LaatsteSucces"))

    # ------------------------------------------------------------------ 2. verwerking
    v = Seq()
    v.add("Get_Register", sp("GET", f"{items(L_VERPL)}?$select=Title,Domein,Regeling&$orderby=Title&$top=1000"), after="")
    v.add("Select_Register", {"type": "Select", "inputs": {"from": "@body('Get_Register')?['value']",
                                                          "select": "@concat(item()?['Title'], ' | ', item()?['Domein'], ' | ', item()?['Regeling'])"}})
    v.add("Compose_Registeroverzicht", compose("@join(body('Select_Register'), decodeUriComponent('%0A'))"))

    # KOOP in één aanroep (max. 1000; ~460 per 30 dagen). Meer resultaten dan opgehaald = FOUT (dekking onvolledig).
    R = "body('HTTP_KOOP')?['searchRetrieveResponse']"
    v.add("HTTP_KOOP", {
        "type": "Http",
        "inputs": {
            "method": "GET",
            "uri": f"@{{{C}?['endpoint']}}?query=@{{encodeUriComponent(outputs('Compose_CQL'))}}&maximumRecords=@{{{C}?['maxRecords']}}&startRecord=1&httpAccept=application/json",
            "retryPolicy": {"type": "exponential", "count": 4, "interval": "PT20S", "minimumInterval": "PT10S", "maximumInterval": "PT10M"},
        },
        "limit": {"timeout": "PT3M"},
    })
    v.add("Compose_Records", compose("@" + as_array(R + "?['records']?['record']")),
          after={"HTTP_KOOP": ["Succeeded", "Failed", "TimedOut"]})
    v.add("Zet_opgehaald", set_var("opgehaald", "@length(outputs('Compose_Records'))"))
    v.add("Zet_fetchError", set_var("fetchError",
        "@{if(not(equals(actions('HTTP_KOOP')?['status'], 'Succeeded')), concat('KOOP niet bereikbaar na 4 pogingen (HTTP ', string(outputs('HTTP_KOOP')?['statusCode']), ').'), "
        f"if(or(contains(string(body('HTTP_KOOP')), '\"diagnostic'), equals({R}, null)), concat('KOOP gaf een foutmelding: ', take(string(body('HTTP_KOOP')), 500)), "
        "if(equals(variables('opgehaald'), 0), concat('0 publicaties in ', string(" + C + "?['lookbackDays']), ' dagen: bron of query vermoedelijk defect (dit is GEEN \"geen wijzigingen\").'), "
        f"if(greater(int(coalesce({R}?['numberOfRecords'], 0)), variables('opgehaald')), concat('Meer dan ', string({C}?['maxRecords']), ' resultaten: dekking onvolledig, verkort lookbackDays in de configuratie.'), ''))))}}"))

    sel = {
        "key": "@concat(" + IDENT + ", '_v', string(coalesce(" + VERSION + ", 1)))",
        "id": "@" + IDENT,
        # Bijlagen (bijv. stb-2026-396-b3) horen bij het hoofdbesluit (stb-2026-396): één signaal per besluit.
        "basisId": f"@if(and(startsWith(last(split({IDENT}, '-')), 'b'), isInt(substring(last(split({IDENT}, '-')), 1))), "
                   f"substring({IDENT}, 0, lastIndexOf({IDENT}, '-')), {IDENT})",
        "versie": f"@int(coalesce({VERSION}, 1))",
        "titel": f"@{META}?['owmskern']?['title']",
        "type": f"@{pick(META, ['owmskern', 'type'])}",
        "organisatie": f"@{pick(META, ['owmskern', 'creator'])}",
        "beschikbaar": f"@{META}?['owmsmantel']?['available']",
        "publicatieblad": f"@{META}?['tpmeta']?['publicatienaam']",
        "wijzigingWork": f"@{META}?['tpmeta']?['datumTijdstipWijzigingWork']",
        "subjects": f"@{META}?['owmsmantel']?['subject']",
        "url": f"@{ENR}?['preferredUrl']",
        "xmlUrl": f"@{ENR}?['url']",
    }
    v.add("Select_Normaliseer", {"type": "Select", "inputs": {"from": "@outputs('Compose_Records')", "select": sel}})
    # Ontdubbelen in één keer tegen de sleutels die al in Bronversies staan.
    v.add("Get_Bestaande_sleutels", sp("GET", f"{items(L_VERS)}?$select=Title&$orderby=Id desc&$top=5000"))
    v.add("Select_Sleutels", {"type": "Select", "inputs": {"from": "@body('Get_Bestaande_sleutels')?['value']", "select": "@item()?['Title']"}})
    v.add("Filter_Nieuw", {"type": "Query", "inputs": {"from": "@body('Select_Normaliseer')",
                                                        "where": "@not(contains(body('Select_Sleutels'), item()?['key']))"}})
    v.add("Zet_nieuw", set_var("nieuw", "@length(body('Filter_Nieuw'))"))

    # ---- per nieuwe publicatie
    p = Seq()
    p.add("Select_Onderwerpen", {"type": "Select", "inputs": {"from": "@" + as_array(I + "?['subjects']"), "select": "@item()?['$']"}}, after="")
    p.add("Compose_Onderwerpen", compose("@{join(body('Select_Onderwerpen'), '; ')}"))
    p.add("Filter_Trefwoorden", {"type": "Query", "inputs": {
        "from": f"@{C}?['keywords']",
        # Alleen titel en onderwerpen: organisatie en documenttype gaven over 30 dagen geen enkele extra match.
        "where": f"@contains(toLower(concat({I}?['titel'], ' ', outputs('Compose_Onderwerpen'))), toLower(item()))"}})
    p.add("Compose_Trefwoorden", compose("@{join(body('Filter_Trefwoorden'), '; ')}"))
    p.add("Body_Bronversie", compose({
        "Title": f"@{{{I}?['key']}}",
        "PublicatieId": f"@{{{I}?['id']}}",
        "Versie": f"@{I}?['versie']",
        "Titel": f"@{{{I}?['titel']}}",
        "Publicatieblad": f"@{{{I}?['publicatieblad']}}",
        "Documenttype": f"@{{take(string({I}?['type']), 250)}}",
        "Organisatie": f"@{{take(string({I}?['organisatie']), 250)}}",
        "Onderwerpen": "@{outputs('Compose_Onderwerpen')}",
        "Publicatiedatum": f"@{{{I}?['beschikbaar']}}",
        "WijzigingWork": f"@{{{I}?['wijzigingWork']}}",
        "BronUrl": {"Url": f"@{{{I}?['url']}}", "Description": f"@{{{I}?['id']}}"},
        "XmlUrl": {"Url": f"@{{{I}?['xmlUrl']}}", "Description": "XML"},
        "Bron": f"@{{{C}?['bronId']}}",
        "RunId": RUN_ID,
        "Prefilter": "@{if(empty(body('Filter_Trefwoorden')), 'Geen match', 'Trefwoordmatch')}",
        "Trefwoorden": "@{take(outputs('Compose_Trefwoorden'), 250)}",
    }))
    p.add("Maak_Bronversie", sp("POST", items(L_VERS), "@{outputs('Body_Bronversie')}", HP))
    # Bestaat er al een signaal voor dit besluit (hoofdbesluit of eerdere bijlage)? Alleen nodig bij een match.
    p.add("Get_Signaal_besluit", sp("GET", f"{items(L_SIGN)}?$filter=PublicatieId eq '@{{{I}?['basisId']}}'&$select=Title&$top=1"))
    MATCH = "not(empty(body('Filter_Trefwoorden')))"
    BESTAAND = "first(body('Get_Signaal_besluit')?['value'])?['Title']"

    # -- match en nog geen signaal: AI-beoordeling en nieuw signaal
    ai_ok = Seq()
    ai_ok.add("AI_teller", incr("aiCount"), after="")
    ai_ok.add("AI_Relevantieanalyse", run_prompt(prompt_id, {
        "Titel": f"@{{{I}?['titel']}}",
        "Documenttype": f"@{{{I}?['publicatieblad']}} / @{{{I}?['type']}}",
        "Organisatie": f"@{{{I}?['organisatie']}}",
        "Onderwerpen": "@{outputs('Compose_Onderwerpen')}",
        # Publicatiedatum voegt weinig toe, maar AI Builder blijft hem als verplicht invoerveld eisen,
        # ook nadat hij uit de prompt is gehaald (gezien 11-12-2026). Daarom blijft hij erin.
        "Publicatiedatum": f"@{{{I}?['beschikbaar']}}",
        "BronUrl": f"@{{{I}?['url']}}",
        "Trefwoorden": "@{outputs('Compose_Trefwoorden')}",
        "Registeroverzicht": "@{outputs('Compose_Registeroverzicht')}",
    }))
    # Enige plek die de vorm van de AI-respons kent.
    RAW = "coalesce(body('AI_Relevantieanalyse')?['responsev2']?['predictionOutput']?['text'], string(body('AI_Relevantieanalyse')?['responsev2']?['predictionOutput']?['structuredOutput']))"
    ai_ok.add("Compose_AI_Json", compose(f"@json(trim(replace(replace({RAW}, '```json', ''), '```', '')))"))
    J = "outputs('Compose_AI_Json')"
    # Alleen toegestane waarden doorlaten: een onbekende keuzewaarde laat het opslaan in SharePoint mislukken.
    ai_ok.add("Zet_aiResult", set_var("aiResult", {
        "status": "AI-voorstel",
        "relevant": f"@{{if(contains(createArray('ja','voorwaardelijk','onzeker','nee'), toLower(string({J}?['relevant']))), toLower(string({J}?['relevant'])), 'onzeker')}}",
        "impact": f"@{{if(contains(createArray('Kritiek','Hoog','Middel','Laag','Onbekend'), string({J}?['impact'])), string({J}?['impact']), 'Onbekend')}}",
        "domein": f"@{{take(string(coalesce({J}?['domein'], '')), 250)}}",
        "wijzigingstype": f"@{{take(string(coalesce({J}?['wijzigingstype'], '')), 250)}}",
        "entiteiten": f"@{{join(coalesce({J}?['entiteiten'], json('[]')), '; ')}}",
        "verplichtingen": f"@{{take(join(coalesce({J}?['voorgestelde_verplichtingen'], json('[]')), '; '), 250)}}",
        "samenvatting": f"@{{coalesce({J}?['samenvatting'], '')}}",
        "motivatie": f"@{{coalesce({J}?['motivatie'], '')}}",
        "onderzoek": f"@not(equals({J}?['juridisch_checken'], false))",
        "ruw": f"@{{{RAW}}}",
    }))
    ai_ok.add("AI_mislukt", set_var("aiResult", {
        "status": "AI mislukt - handmatig beoordelen", "relevant": "onzeker", "impact": "Onbekend",
        "domein": "", "wijzigingstype": "", "entiteiten": "", "verplichtingen": "", "samenvatting": "",
        "motivatie": "AI-analyse mislukt; beoordeel handmatig.", "onderzoek": True,
        "ruw": "@{take(string(coalesce(body('AI_Relevantieanalyse'), '')), 2000)}"}),
        after={"Zet_aiResult": ["Failed", "Skipped", "TimedOut"]})
    ai_ok.add("AI_fout_teller", incr("aiFail"))
    ai_skip = Seq()
    ai_skip.add("AI_limiet", set_var("aiResult", {
        "status": "Niet geanalyseerd (AI-limiet)", "relevant": "onzeker", "impact": "Onbekend",
        "domein": "", "wijzigingstype": "", "entiteiten": "", "verplichtingen": "", "samenvatting": "",
        "motivatie": "AI-plafond per run bereikt of geen prompt-ID ingesteld.", "onderzoek": True, "ruw": ""}), after="")

    sig = Seq()
    if prompt_id == PLACEHOLDER_PROMPT:
        # Zonder bestaande prompt weigert Power Automate de flow op te slaan; dan bevat de flow geen AI-actie.
        sig.add("AI_binnen_plafond", dict(ai_skip.actions["AI_limiet"]), after="")
    else:
        sig.add("AI_binnen_plafond", cond(f"@less(variables('aiCount'), {C}?['aiMaxPerRun'])", ai_ok, ai_skip), after="")
    SIG_ID = f"SIG-@{{{I}?['basisId']}}_v@{{{I}?['versie']}}"
    # Ook AI-"nee" wordt een signaal (view "AI: niet relevant (nalopen)"), zodat een mens het oordeel controleert.
    sig.add("Body_Signaal", compose({
        "Title": SIG_ID,
        "Onderwerp": f"@{{{I}?['titel']}}",
        "PublicatieId": f"@{{{I}?['basisId']}}",
        "Bron": f"@{{{C}?['bronId']}}",
        "Documenttype": f"@{{take(concat({I}?['publicatieblad'], ' / ', {I}?['type']), 250)}}",
        "Publicatiedatum": f"@{{{I}?['beschikbaar']}}",
        "Detectiedatum": "@{utcNow()}",
        "BronUrl": {"Url": f"@{{{I}?['url']}}", "Description": f"@{{{I}?['id']}}"},
        "AI_Relevant": f"@{{{A}?['relevant']}}",
        "AI_Impact": f"@{{{A}?['impact']}}",
        "AI_Domein": f"@{{{A}?['domein']}}",
        "AI_Wijzigingstype": f"@{{{A}?['wijzigingstype']}}",
        "AI_Entiteiten": f"@{{{A}?['entiteiten']}}",
        "AI_VoorgesteldeVerplichtingen": f"@{{{A}?['verplichtingen']}}",
        "AI_Samenvatting": f"@{{{A}?['samenvatting']}}",
        "AI_Motivatie": f"@{{{A}?['motivatie']}}",
        "AI_JuridischOnderzoek": f"@{A}?['onderzoek']",
        "AI_Status": f"@{{{A}?['status']}}",
        "AI_RuweOutput": f"@{{{A}?['ruw']}}",
        "Impact": "Onbekend",
        "Beoordelingsstatus": "Te beoordelen",
    }), after={"AI_binnen_plafond": ["Succeeded", "Failed"]})
    sig.add("Maak_Signaal", sp("POST", items(L_SIGN), "@{outputs('Body_Signaal')}", HP))
    sig.add("Signalen_teller", incr("signalen"))
    sig.add("Body_Koppel", compose({"AI_Oordeel": f"@{{{A}?['relevant']}} / @{{{A}?['impact']}}", "SignaalId": SIG_ID}))
    sig.add("Koppel_Bronversie", sp("POST", f"{items(L_VERS)}(@{{body('Maak_Bronversie')?['Id']}})", "@{outputs('Body_Koppel')}", HM))
    p.add("Nieuw_signaal_nodig", cond(f"@and({MATCH}, empty(body('Get_Signaal_besluit')?['value']))", sig))

    # -- match en er is al een signaal voor dit besluit (bijv. een bijlage): alleen koppelen
    bij = Seq()
    bij.add("Body_Koppel_bestaand", compose({"AI_Oordeel": "samengevoegd met bestaand signaal", "SignaalId": f"@{{{BESTAAND}}}"}), after="")
    bij.add("Koppel_aan_bestaand_signaal", sp("POST", f"{items(L_VERS)}(@{{body('Maak_Bronversie')?['Id']}})", "@{outputs('Body_Koppel_bestaand')}", HM))
    p.add("Hoort_bij_bestaand_signaal", cond(f"@and({MATCH}, not(empty(body('Get_Signaal_besluit')?['value'])))", bij),
          after={"Maak_Bronversie": ["Succeeded"], "Get_Signaal_besluit": ["Succeeded"]})
    p.actions["Nieuw_signaal_nodig"]["runAfter"] = {"Get_Signaal_besluit": ["Succeeded"]}

    v.add("Per_publicatie", foreach("@body('Filter_Nieuw')", p, concurrency=1))
    m.add("Verwerking", scope(v))

    # ------------------------------------------------------------------ 3. afronding (altijd)
    fin = Seq()
    fin.add("Compose_Status", compose(
        "@{if(not(equals(actions('Verwerking')?['status'], 'Succeeded')), 'FOUT', "
        "if(not(empty(variables('fetchError'))), 'FOUT', if(greater(variables('aiFail'), 0), 'WAARSCHUWING', 'OK')))}"),
        after="")
    fin.add("Compose_Melding", compose(
        "@{if(not(empty(variables('fetchError'))), variables('fetchError'), "
        "if(not(equals(actions('Verwerking')?['status'], 'Succeeded')), 'Verwerking vastgelopen; dekking van vandaag onzeker. Start de flow opnieuw: verwerkte publicaties komen niet dubbel.', "
        "if(greater(variables('aiFail'), 0), concat(string(variables('aiFail')), ' AI-analyse(s) mislukt; die signalen staan op handmatig beoordelen.'), '')))}"))
    OK = "equals(outputs('Compose_Status'), 'OK')"
    fin.add("Body_Bron", compose({
        "LaatsteRun": "@{utcNow()}",
        "LaatsteSucces": "@if(equals(outputs('Compose_Status'), 'FOUT'), first(body('Get_Bronrecord')?['value'])?['LaatsteSucces'], utcNow())",
        "LaatsteStatus": "@{outputs('Compose_Status')}",
        "LaatsteQuery": "@{outputs('Compose_CQL')}",
        "AantalOpgehaald": "@variables('opgehaald')", "AantalNieuw": "@variables('nieuw')", "AantalSignalen": "@variables('signalen')",
        "Foutmelding": "@{outputs('Compose_Melding')}"}))
    fin.add("Update_Bron", sp("POST", f"{items(L_BRON)}(@{{first(body('Get_Bronrecord')?['value'])?['Id']}})", "@{outputs('Body_Bron')}", HM))
    # Auditlog-titels zijn uniek in SharePoint: daarom met tijd tot op de seconde.
    fin.add("Body_Audit", compose({
        "Title": "Bronrun @{" + C + "?['bronId']} @{outputs('Compose_Status')} @{formatDateTime(utcNow(), 'yyyy-MM-dd HH:mm:ss')}",
        "Tijdstip": "@{utcNow()}", "ActorType": "Flow", "Actor": "CCM - 1 Dagelijkse bronmonitor",
        "ObjectType": "Bronrun", "ObjectId": "@{" + C + "?['bronId']}",
        "Status": "@{outputs('Compose_Status')}",
        "NieuweWaarde": "opgehaald=@{variables('opgehaald')}; nieuw=@{variables('nieuw')}; dubbel=@{sub(variables('opgehaald'), variables('nieuw'))}; signalen=@{variables('signalen')}; AI-calls=@{variables('aiCount')}; AI-fouten=@{variables('aiFail')}",
        "Reden": "@{if(" + OK + ", concat('Periode ', outputs('Compose_Peildatum'), ' t/m ', formatDateTime(utcNow(), 'yyyy-MM-dd')), outputs('Compose_Melding'))}",
        "Bronverwijzing": "@{outputs('Compose_CQL')}",
        "FlowRunId": RUN_ID}), after={"Update_Bron": ["Succeeded", "Failed"]})
    fin.add("Schrijf_Audit", sp("POST", items(L_AUDIT), "@{outputs('Body_Audit')}", HP))
    stop = Seq()
    stop.add("Stop_met_fout", terminate("Failed", "Bronrun mislukt; zie Cogas_Bronnen_Dekking en de auditlog (FOUT)."), after="")
    fin.add("Bij_fout_run_mislukt", cond("@equals(outputs('Compose_Status'), 'FOUT')", stop),
            after={"Schrijf_Audit": ["Succeeded", "Failed"]})
    m.add("Afronding", scope(fin), after={"Verwerking": ["Succeeded", "Failed", "TimedOut", "Skipped"]})

    return flow_file(definition(trig, m.actions), {
        "shared_sharepointonline": CONN["shared_sharepointonline"],
        "shared_commondataserviceforapps": CONN["shared_commondataserviceforapps"],
    })


# --------------------------------------------------------------------------- Flow 2: wekelijks

def flow_weekly(src, site):
    trig = {"Vrijdag_1500": {"type": "Recurrence", "recurrence": {
        "frequency": "Week", "interval": 1, "timeZone": "W. Europe Standard Time",
        "schedule": {"weekDays": ["Friday"], "hours": ["15"], "minutes": [0]}}}}
    C = "outputs('Config')"
    m = Seq()
    m.add("Config", compose({"siteUrl": site, "bronId": src["bronId"]}), after="")
    m.add("Compose_Sinds", compose("@{formatDateTime(addDays(utcNow(), -7), 'yyyy-MM-ddTHH:mm:ssZ')}"))
    S = "@{outputs('Compose_Sinds')}"
    m.add("Get_Signalen_week", sp("GET", f"_api/web/lists/GetByTitle('{L_SIGN}')/items?$filter=Created ge datetime'{S}'&$select=Title,Onderwerp,AI_Relevant,AI_Impact,Beoordelingsstatus,BronUrl&$orderby=Created desc&$top=500"))
    m.add("Get_Open", sp("GET", f"_api/web/lists/GetByTitle('{L_SIGN}')/items?$filter=Beoordelingsstatus eq 'Te beoordelen'&$select=Id,AI_Impact&$top=5000"))
    m.add("Get_Beoordeeld_week", sp("GET", f"_api/web/lists/GetByTitle('{L_SIGN}')/items?$filter=Beoordelingsdatum ge datetime'{S}'&$select=Title,Onderwerp,Impact,Beoordelingsstatus,Actiehouder,Deadline&$top=500"))
    m.add("Get_Runs_week", sp("GET", f"_api/web/lists/GetByTitle('{L_AUDIT}')/items?$filter=ObjectType eq 'Bronrun' and Tijdstip ge datetime'{S}'&$select=Title,Tijdstip,Status,NieuweWaarde,Reden&$orderby=Tijdstip desc&$top=100"))
    m.add("Get_Bron", sp("GET", f"_api/web/lists/GetByTitle('{L_BRON}')/items?$filter=Title eq '@{{{C}?['bronId']}}'&$select=Title,LaatsteSucces,LaatsteStatus,Dekkingslabel"))
    m.add("Filter_Runs_niet_OK", {"type": "Query", "inputs": {"from": "@body('Get_Runs_week')?['value']", "where": "@not(equals(item()?['Status'], 'OK'))"}})
    m.add("Filter_Open_kritiek_hoog", {"type": "Query", "inputs": {"from": "@body('Get_Open')?['value']",
                                                                   "where": "@or(equals(item()?['AI_Impact'], 'Kritiek'), equals(item()?['AI_Impact'], 'Hoog'))"}})
    m.add("Info_Auditlog", sp("GET", f"_api/web/lists/GetByTitle('{L_AUDIT}')?$select=ListItemEntityTypeFullName"))
    m.add("Body_Audit", compose({
        "__metadata": {"type": "@{body('Info_Auditlog')?['ListItemEntityTypeFullName']}"},
        "Title": "Weekoverzicht @{formatDateTime(utcNow(), 'yyyy-MM-dd HH:mm:ss')}", "Tijdstip": "@{utcNow()}",
        "ActorType": "Flow", "Actor": "CCM - 2 Wekelijkse rapportage", "ObjectType": "Rapportage", "ObjectId": "WEEK",
        "Status": "@{if(or(greater(length(body('Filter_Runs_niet_OK')), 0), less(length(body('Get_Runs_week')?['value']), 5)), 'WAARSCHUWING', 'OK')}",
        "NieuweWaarde": "Nieuwe signalen: @{length(body('Get_Signalen_week')?['value'])}; open te beoordelen: @{length(body('Get_Open')?['value'])} (waarvan AI kritiek/hoog: @{length(body('Filter_Open_kritiek_hoog'))}); beoordeeld deze week: @{length(body('Get_Beoordeeld_week')?['value'])}",
        "Reden": "Periode @{formatDateTime(addDays(utcNow(), -7), 'yyyy-MM-dd')} t/m @{formatDateTime(utcNow(), 'yyyy-MM-dd')}. Bronruns: @{length(body('Get_Runs_week')?['value'])} van verwacht 5 (niet OK: @{length(body('Filter_Runs_niet_OK'))}). Laatst succesvol: @{first(body('Get_Bron')?['value'])?['LaatsteSucces']}. @{if(or(greater(length(body('Filter_Runs_niet_OK')), 0), less(length(body('Get_Runs_week')?['value']), 5)), 'LET OP: dekking deze week onvolledig, er mag niet worden aangenomen dat er geen wijzigingen zijn.', 'Dekking: alle verwachte runs OK.')} Geen volledigheidsclaim: alleen de technisch aangesloten bron is bewaakt.",
        "Bronverwijzing": "@{first(body('Get_Bron')?['value'])?['Dekkingslabel']}",
        "Details": "@{string(body('Get_Signalen_week')?['value'])}", "FlowRunId": RUN_ID}))
    m.add("Schrijf_Audit", sp("POST", f"_api/web/lists/GetByTitle('{L_AUDIT}')/items", "@{outputs('Body_Audit')}"))
    return flow_file(definition(trig, m.actions), {
        "shared_sharepointonline": CONN["shared_sharepointonline"],
    })


# --------------------------------------------------------------------------- Solution XML

FLOWS = [
    ("CCM - 0 Setup SharePoint-lijsten", "CCM0SetupSharePointlijsten", "Eenmalig: maakt de vijf SharePoint-lijsten, kolommen, views en laadt het startregister."),
    ("CCM - 1 Dagelijkse bronmonitor", "CCM1Dagelijksebronmonitor", "Werkdagen 08:00: KOOP SRU ophalen, dedupliceren, AI-relevantieanalyse, signalen aanmaken."),
    ("CCM - 2 Wekelijkse rapportage", "CCM2Wekelijkserapportage", "Vrijdag 15:00: weekoverzicht met dekking als item in de auditlog (view Weekrapportages)."),
]


def solution_xml(lang, version, flow_ids):
    roots = "\n".join(f'      <RootComponent type="29" id="{{{fid}}}" behavior="0" />' for fid in flow_ids)
    return f'''<?xml version="1.0" encoding="utf-8"?>
<ImportExportXml version="9.2.24104.205" SolutionPackageVersion="9.2" languagecode="{lang}" generatedBy="CrmLive" OrganizationVersion="9.2.24104.205" OrganizationSchemaType="Standard" CRMServerServiceabilityVersion="9.2.24104.00205" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <SolutionManifest>
    <UniqueName>{SOLUTION}</UniqueName>
    <LocalizedNames>
      <LocalizedName description="Cogas Compliance MVP" languagecode="{lang}" />
    </LocalizedNames>
    <Descriptions>
      <Description description="Cogas Compliance Monitoring MVP: KOOP-bronmonitor, AI Builder-relevantieanalyse, menselijke beoordeling in SharePoint, weekrapportage." languagecode="{lang}" />
    </Descriptions>
    <Version>{version}</Version>
    <Managed>0</Managed>
    <Publisher>
      <UniqueName>{PUBLISHER}</UniqueName>
      <LocalizedNames>
        <LocalizedName description="Cogas Compliance MVP" languagecode="{lang}" />
      </LocalizedNames>
      <Descriptions />
      <EMailAddress xsi:nil="true"></EMailAddress>
      <SupportingWebsiteUrl xsi:nil="true"></SupportingWebsiteUrl>
      <CustomizationPrefix>{PREFIX}</CustomizationPrefix>
      <CustomizationOptionValuePrefix>27346</CustomizationOptionValuePrefix>
      <Addresses>
        <Address>
          <AddressNumber>1</AddressNumber>
          <AddressTypeCode>1</AddressTypeCode>
          <City xsi:nil="true"></City><County xsi:nil="true"></County><Country xsi:nil="true"></Country><Fax xsi:nil="true"></Fax>
          <FreightTermsCode xsi:nil="true"></FreightTermsCode><ImportSequenceNumber xsi:nil="true"></ImportSequenceNumber>
          <Latitude xsi:nil="true"></Latitude><Line1 xsi:nil="true"></Line1><Line2 xsi:nil="true"></Line2><Line3 xsi:nil="true"></Line3>
          <Longitude xsi:nil="true"></Longitude><Name xsi:nil="true"></Name><PostalCode xsi:nil="true"></PostalCode>
          <PostOfficeBox xsi:nil="true"></PostOfficeBox><PrimaryContactName xsi:nil="true"></PrimaryContactName>
          <ShippingMethodCode>1</ShippingMethodCode><StateOrProvince xsi:nil="true"></StateOrProvince>
          <Telephone1 xsi:nil="true"></Telephone1><Telephone2 xsi:nil="true"></Telephone2><Telephone3 xsi:nil="true"></Telephone3>
          <TimeZoneRuleVersionNumber xsi:nil="true"></TimeZoneRuleVersionNumber><UPSZone xsi:nil="true"></UPSZone>
          <UTCOffset xsi:nil="true"></UTCOffset><UTCConversionTimeZoneCode xsi:nil="true"></UTCConversionTimeZoneCode>
        </Address>
        <Address>
          <AddressNumber>2</AddressNumber>
          <AddressTypeCode>1</AddressTypeCode>
          <City xsi:nil="true"></City><County xsi:nil="true"></County><Country xsi:nil="true"></Country><Fax xsi:nil="true"></Fax>
          <FreightTermsCode xsi:nil="true"></FreightTermsCode><ImportSequenceNumber xsi:nil="true"></ImportSequenceNumber>
          <Latitude xsi:nil="true"></Latitude><Line1 xsi:nil="true"></Line1><Line2 xsi:nil="true"></Line2><Line3 xsi:nil="true"></Line3>
          <Longitude xsi:nil="true"></Longitude><Name xsi:nil="true"></Name><PostalCode xsi:nil="true"></PostalCode>
          <PostOfficeBox xsi:nil="true"></PostOfficeBox><PrimaryContactName xsi:nil="true"></PrimaryContactName>
          <ShippingMethodCode>1</ShippingMethodCode><StateOrProvince xsi:nil="true"></StateOrProvince>
          <Telephone1 xsi:nil="true"></Telephone1><Telephone2 xsi:nil="true"></Telephone2><Telephone3 xsi:nil="true"></Telephone3>
          <TimeZoneRuleVersionNumber xsi:nil="true"></TimeZoneRuleVersionNumber><UPSZone xsi:nil="true"></UPSZone>
          <UTCOffset xsi:nil="true"></UTCOffset><UTCConversionTimeZoneCode xsi:nil="true"></UTCConversionTimeZoneCode>
        </Address>
      </Addresses>
    </Publisher>
    <RootComponents>
{roots}
    </RootComponents>
    <MissingDependencies />
  </SolutionManifest>
</ImportExportXml>
'''


def customizations_xml(lang, flows):
    wf = []
    for display, fname, desc, fid in flows:
        wf.append(f'''    <Workflow WorkflowId="{{{fid}}}" Name={quoteattr(display)}>
      <JsonFileName>/Workflows/{fname}-{fid.upper()}.json</JsonFileName>
      <Type>1</Type>
      <Subprocess>0</Subprocess>
      <Category>5</Category>
      <Mode>0</Mode>
      <Scope>4</Scope>
      <OnDemand>0</OnDemand>
      <TriggerOnCreate>0</TriggerOnCreate>
      <TriggerOnDelete>0</TriggerOnDelete>
      <AsyncAutodelete>0</AsyncAutodelete>
      <SyncWorkflowLogOnFailure>0</SyncWorkflowLogOnFailure>
      <StateCode>0</StateCode>
      <StatusCode>1</StatusCode>
      <RunAs>1</RunAs>
      <IsTransacted>1</IsTransacted>
      <IntroducedVersion>1.0.0.0</IntroducedVersion>
      <IsCustomizable>1</IsCustomizable>
      <BusinessProcessType>0</BusinessProcessType>
      <IsCustomProcessingStepAllowedForOtherPublishers>1</IsCustomProcessingStepAllowedForOtherPublishers>
      <PrimaryEntity>none</PrimaryEntity>
      <LocalizedNames>
        <LocalizedName languagecode="{lang}" description={quoteattr(display)} />
      </LocalizedNames>
      <Descriptions>
        <Description languagecode="{lang}" description={quoteattr(desc)} />
      </Descriptions>
    </Workflow>''')
    cr = []
    for api, logical in CONN.items():
        cr.append(f'''    <connectionreference connectionreferencelogicalname="{logical}">
      <connectionreferencedisplayname>{escape(CONN_DISPLAY[api])}</connectionreferencedisplayname>
      <connectorid>/providers/Microsoft.PowerApps/apis/{api}</connectorid>
      <iscustomizable>1</iscustomizable>
      <promptingbehavior>0</promptingbehavior>
      <statecode>0</statecode>
      <statuscode>1</statuscode>
    </connectionreference>''')
    nl = "\n"
    return f'''<?xml version="1.0" encoding="utf-8"?>
<ImportExportXml xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" OrganizationVersion="9.2.24104.205" OrganizationSchemaType="Standard" CRMServerServiceabilityVersion="9.2.24104.00205">
  <Entities />
  <Roles />
  <Workflows>
{nl.join(wf)}
  </Workflows>
  <FieldSecurityProfiles />
  <Templates />
  <EntityMaps />
  <EntityRelationships />
  <OrganizationSettings />
  <optionsets />
  <CustomControls />
  <EntityDataProviders />
  <connectionreferences>
{nl.join(cr)}
  </connectionreferences>
  <Languages>
    <Language>{lang}</Language>
  </Languages>
</ImportExportXml>
'''


CONTENT_TYPES = ('<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="xml" ContentType="application/octet-stream" />'
                 '<Default Extension="json" ContentType="application/octet-stream" /></Types>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default="1033", help="Basistaal van de Dataverse-omgeving (1033 Engels, 1043 Nederlands)")
    ap.add_argument("--version", default="1.0.0.1")
    ap.add_argument("--site", default=PLACEHOLDER_SITE, help="SharePoint-site-URL, zonder / aan het eind")
    ap.add_argument("--mail", default=None, help="Genegeerd: de MVP verstuurt geen e-mail meer")
    ap.add_argument("--prompt-id", default=PLACEHOLDER_PROMPT, help="ID van de AI Builder-prompt (msdyn_aimodelid)")
    args = ap.parse_args()

    cfg, lists = load_schema()
    src = json.loads((ROOT / "config" / "bron-koop-sru.json").read_text(encoding="utf-8"))
    site = args.site.rstrip("/")
    defs = [flow_setup(lists), flow_daily(src, site, args.prompt_id), flow_weekly(src, site)]

    out = BUILD / "solution"
    if out.exists():
        shutil.rmtree(out)
    (out / "Other").mkdir(parents=True)
    (out / "Workflows").mkdir()

    flows = []
    for (display, fname, desc), d in zip(FLOWS, defs):
        fid = gid(fname)
        flows.append((display, fname, desc, fid))
        (out / "Workflows" / f"{fname}-{fid.upper()}.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "Other" / "Solution.xml").write_text(solution_xml(args.lang, args.version, [f[3] for f in flows]), encoding="utf-8")
    (out / "Other" / "Customizations.xml").write_text(customizations_xml(args.lang, flows), encoding="utf-8")

    # Terugval: direct importeerbare zip (zelfde inhoud als pac solution pack zou maken).
    zpath = BUILD / f"{SOLUTION}_unmanaged.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("solution.xml", (out / "Other" / "Solution.xml").read_text(encoding="utf-8"))
        z.writestr("customizations.xml", (out / "Other" / "Customizations.xml").read_text(encoding="utf-8"))
        for p in sorted((out / "Workflows").glob("*.json")):
            z.writestr(f"Workflows/{p.name}", p.read_text(encoding="utf-8"))

    seeds = {l["title"]: len(l["seed"]) for l in lists}
    print(f"solution -> {out}\nzip      -> {zpath}\nseed     -> {seeds}")
    for label, val, ph in (("site", site, PLACEHOLDER_SITE), ("prompt-id", args.prompt_id, PLACEHOLDER_PROMPT)):
        if val == ph:
            print(f"LET OP: --{label} niet opgegeven; placeholder staat in de Config-stap van de flows.")


if __name__ == "__main__":
    main()
