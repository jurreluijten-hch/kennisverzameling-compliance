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


def flow_daily(src, site, prompt_id):
    trig = {"Werkdagen_0800": {"type": "Recurrence", "recurrence": {
        "frequency": "Week", "interval": 1, "timeZone": "W. Europe Standard Time",
        "schedule": {"weekDays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], "hours": ["8"], "minutes": [0]}}}}

    C = "outputs('Config')"
    m = Seq()
    m.add("Config", compose({
        "siteUrl": site,
        "promptId": prompt_id,
        "bronId": src["bronId"],
        "endpoint": src["endpoint"],
        "lookbackDays": src["lookbackDays"],
        "pageSize": src["pageSize"],
        "maxPages": src["maxPages"],
        "aiMaxPerRun": src["aiMaxPerRun"],
        "cqlFilter": src["cqlFilter"],
        "keywords": src["keywords"],
    }), after="")
    for n, t, v in (("startRecord", "integer", 1), ("pageCount", "integer", 0), ("records", "array", []),
                    ("fetchError", "string", ""), ("countNew", "integer", 0), ("countDup", "integer", 0),
                    ("countSignals", "integer", 0), ("aiCount", "integer", 0), ("aiFail", "integer", 0),
                    ("aiResult", "object", {}), ("signalLines", "array", [])):
        m.add(f"Init_{n}", init_var(n, t, v))
    m.add("Compose_Peildatum", compose(f"@formatDateTime(addDays(utcNow(), mul(-1, {C}?['lookbackDays'])), 'yyyy-MM-dd')"))
    m.add("Compose_CQL", compose(f"c.product-area==officielepublicaties AND dt.available>=@{{outputs('Compose_Peildatum')}} AND @{{{C}?['cqlFilter']}} sortBy dt.available /sort.descending"))
    for lst, n in ((L_VERS, "Bronversies"), (L_SIGN, "Signalen"), (L_AUDIT, "Auditlog"), (L_BRON, "Bronnen")):
        m.add(f"Info_{n}", sp("GET", f"_api/web/lists/GetByTitle('{lst}')?$select=ListItemEntityTypeFullName"))
    m.add("Get_Bronrecord", sp("GET", f"_api/web/lists/GetByTitle('{L_BRON}')/items?$filter=Title eq '@{{{C}?['bronId']}}'&$select=Id"))
    m.add("Get_Register", sp("GET", f"_api/web/lists/GetByTitle('{L_VERPL}')/items?$select=Title,Domein,Regeling&$orderby=Title&$top=1000"))
    m.add("Select_Register", {"type": "Select", "inputs": {"from": "@body('Get_Register')?['value']",
                                                          "select": "@concat(item()?['Title'], ' | ', item()?['Domein'], ' | ', item()?['Regeling'])"}})
    m.add("Compose_Registeroverzicht", compose("@join(body('Select_Register'), decodeUriComponent('%0A'))"))

    # ---- ophalen met paging
    R = "body('HTTP_SRU')?['searchRetrieveResponse']"
    u = Seq()
    u.add("Pagina_plus_1", incr("pageCount"), after="")
    u.add("HTTP_SRU", {
        "type": "Http",
        "inputs": {
            "method": "GET",
            "uri": f"@{{{C}?['endpoint']}}?query=@{{encodeUriComponent(outputs('Compose_CQL'))}}&maximumRecords=@{{{C}?['pageSize']}}&startRecord=@{{variables('startRecord')}}&httpAccept=application/json",
            "retryPolicy": {"type": "exponential", "count": 4, "interval": "PT20S", "minimumInterval": "PT10S", "maximumInterval": "PT10M"},
        },
        "limit": {"timeout": "PT3M"},
    })
    u.add("Fout_HTTP", set_var("fetchError", "SRU-aanroep mislukt na 4 retries (HTTP @{outputs('HTTP_SRU')?['statusCode']}) bij startRecord @{variables('startRecord')}."),
          after={"HTTP_SRU": ["Failed", "TimedOut"]})
    dy = Seq()
    dy.add("Fout_Diagnostiek", set_var("fetchError", "SRU gaf een diagnostiek-melding (query ongeldig of bron defect): @{take(string(body('HTTP_SRU')), 800)}"), after="")
    dn = Seq()
    hy = Seq()
    hy.add("Compose_PaginaRecords", compose("@" + as_array(R + "?['records']?['record']")), after="")
    hy.add("Compose_Samengevoegd", compose("@union(variables('records'), outputs('Compose_PaginaRecords'))"))
    hy.add("Zet_records", set_var("records", "@outputs('Compose_Samengevoegd')"))
    hy.add("Zet_startRecord", set_var("startRecord", f"@int(coalesce({R}?['nextRecordPosition'], 0))"))
    hn = Seq()
    hn.add("Geen_records_meer", set_var("startRecord", 0), after="")
    dn.add("Heeft_records", cond(f"@greater(int(coalesce({R}?['numberOfRecords'], 0)), 0)", hy, hn), after="")
    u.add("Check_diagnostiek", cond(f"@or(contains(string(body('HTTP_SRU')), '\"diagnostic'), equals({R}, null))", dy, dn),
          after={"HTTP_SRU": ["Succeeded"]})
    m.add("Ophalen_SRU", {"type": "Until",
                          "expression": f"@or(equals(variables('startRecord'), 0), not(empty(variables('fetchError'))), greaterOrEquals(variables('pageCount'), {C}?['maxPages']))",
                          "limit": {"count": 60, "timeout": "PT1H"}, "actions": u.actions})
    m.add("Compose_Ophaalfout", compose(
        "@if(not(empty(variables('fetchError'))), variables('fetchError'), "
        "if(not(equals(actions('Ophalen_SRU')?['status'], 'Succeeded')), concat('Ophaalstap eindigde met status ', actions('Ophalen_SRU')?['status']), "
        "if(not(equals(variables('startRecord'), 0)), concat('Paginalimiet (', string(variables('pageCount')), ' pagina''s) bereikt: dekking onvolledig.'), "
        "if(equals(length(variables('records')), 0), concat('0 publicaties in ', string(" + C + "?['lookbackDays']), ' dagen: bron of query vermoedelijk defect. Dit is GEEN ''geen wijzigingen''.'), ''))))"),
        after={"Ophalen_SRU": ["Succeeded", "Failed", "TimedOut"]})

    # ---- foutpad (auditlog-titels zijn uniek in SharePoint: daarom altijd met tijd tot op de seconde)
    fail = Seq()
    fail.add("Body_Bron_Fout", compose({"__metadata": {"type": "@{body('Info_Bronnen')?['ListItemEntityTypeFullName']}"},
                                        "LaatsteRun": "@{utcNow()}", "LaatsteStatus": "FOUT",
                                        "LaatsteQuery": "@{outputs('Compose_CQL')}",
                                        "Foutmelding": "@{outputs('Compose_Ophaalfout')}"}), after="")
    fail.add("Update_Bron_Fout", sp("POST", f"_api/web/lists/GetByTitle('{L_BRON}')/items(@{{first(body('Get_Bronrecord')?['value'])?['Id']}})",
                                    "@{outputs('Body_Bron_Fout')}", H_MERGE))
    fail.add("Body_Audit_Fout", compose({
        "__metadata": {"type": "@{body('Info_Auditlog')?['ListItemEntityTypeFullName']}"},
        "Title": "Bronrun @{" + C + "?['bronId']} FOUT @{formatDateTime(utcNow(), 'yyyy-MM-dd HH:mm:ss')}", "Tijdstip": "@{utcNow()}", "ActorType": "Flow",
        "Actor": "CCM - 1 Dagelijkse bronmonitor", "ObjectType": "Bronrun", "ObjectId": "@{" + C + "?['bronId']}",
        "Status": "FOUT", "Reden": "@{outputs('Compose_Ophaalfout')}", "Bronverwijzing": "@{outputs('Compose_CQL')}",
        "FlowRunId": RUN_ID,
        "Details": "@{string(json(concat('{\"pages\":', string(variables('pageCount')), ',\"records\":', string(length(variables('records'))), '}')))}"},
    ), after={"Update_Bron_Fout": ["Succeeded", "Failed"]})
    fail.add("Schrijf_Audit_Fout", sp("POST", f"_api/web/lists/GetByTitle('{L_AUDIT}')/items", "@{outputs('Body_Audit_Fout')}"))
    fail.add("Stop_met_fout", terminate("Failed", "Broncontrole mislukt; zie Cogas_Bronnen_Dekking en de auditlog (FOUT)."),
             after={"Schrijf_Audit_Fout": ["Succeeded", "Failed"]})

    # ---- verwerking per publicatie
    I = "items('Per_publicatie')"
    meta = "item()?['recordData']?['gzd']?['originalData']?['meta']"
    enr = "item()?['recordData']?['gzd']?['enrichedData']"
    version = pick(meta, ["owmsmantel", "hasVersion"], "last")
    ident = f"{meta}?['owmskern']?['identifier']"
    sel = {
        "key": f"@concat({ident}, '_v', string(coalesce({version}, 1)))",
        "id": f"@{ident}",
        # Bijlagen (bijv. stb-2026-396-b3) horen bij het hoofdbesluit (stb-2026-396): één signaal per besluit.
        "basisId": f"@if(and(startsWith(last(split({ident}, '-')), 'b'), isInt(substring(last(split({ident}, '-')), 1))), "
                   f"substring({ident}, 0, lastIndexOf({ident}, '-')), {ident})",
        "versie": f"@int(coalesce({version}, 1))",
        "titel": f"@{meta}?['owmskern']?['title']",
        "type": f"@{pick(meta, ['owmskern', 'type'])}",
        "organisatie": f"@{pick(meta, ['owmskern', 'creator'])}",
        "beschikbaar": f"@{meta}?['owmsmantel']?['available']",
        "publicatieblad": f"@{meta}?['tpmeta']?['publicatienaam']",
        "wijzigingWork": f"@{meta}?['tpmeta']?['datumTijdstipWijzigingWork']",
        "subjects": f"@{meta}?['owmsmantel']?['subject']",
        "url": f"@{enr}?['preferredUrl']",
        "xmlUrl": f"@{enr}?['url']",
    }

    ai_ok = Seq()
    ai_ok.add("AI_teller", incr("aiCount"), after="")
    ai_ok.add("AI_Relevantieanalyse", run_prompt(prompt_id, {
        "Titel": f"@{{{I}?['titel']}}",
        "Documenttype": f"@{{{I}?['publicatieblad']}} / @{{{I}?['type']}}",
        "Organisatie": f"@{{{I}?['organisatie']}}",
        "Onderwerpen": "@{outputs('Compose_Onderwerpen')}",
        "Publicatiedatum": f"@{{{I}?['beschikbaar']}}",
        "BronUrl": f"@{{{I}?['url']}}",
        "Trefwoorden": "@{outputs('Compose_Trefwoorden')}",
        "Registeroverzicht": "@{outputs('Compose_Registeroverzicht')}",
    }))
    # Enige plek die de vorm van de AI-respons kent: pas dit aan als je de actie opnieuw toevoegt.
    ai_ok.add("Compose_AI_Tekst", compose("@{coalesce(body('AI_Relevantieanalyse')?['responsev2']?['predictionOutput']?['text'], string(body('AI_Relevantieanalyse')?['responsev2']?['predictionOutput']?['structuredOutput']))}"))
    ai_ok.add("Compose_AI_Json", compose("@json(trim(replace(replace(outputs('Compose_AI_Tekst'), '```json', ''), '```', '')))"))
    J = "outputs('Compose_AI_Json')"
    ai_ok.add("Compose_AI_Veilig", compose({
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
        "ruw": "@{outputs('Compose_AI_Tekst')}",
    }))
    ai_ok.add("Zet_aiResult", set_var("aiResult", "@outputs('Compose_AI_Veilig')"))
    ai_ok.add("AI_fout_teller", incr("aiFail"), after={"Compose_AI_Veilig": ["Failed", "Skipped", "TimedOut"]})
    ai_ok.add("Zet_aiResult_fout", set_var("aiResult", {
        "status": "AI mislukt - handmatig beoordelen", "relevant": "onzeker",
        "impact": "Onbekend", "domein": "", "wijzigingstype": "", "entiteiten": "",
        "verplichtingen": "", "samenvatting": "", "motivatie": "AI-analyse mislukt; beoordeel handmatig.",
        "onderzoek": True, "ruw": "@{take(string(coalesce(body('AI_Relevantieanalyse'), outputs('Compose_AI_Tekst'), '')), 2000)}"}))
    ai_skip = Seq()
    ai_skip.add("Zet_aiResult_limiet", set_var("aiResult", {
        "status": "Niet geanalyseerd (AI-limiet)", "relevant": "onzeker",
        "impact": "Onbekend", "domein": "", "wijzigingstype": "", "entiteiten": "",
        "verplichtingen": "", "samenvatting": "", "motivatie": "AI-plafond per run bereikt of geen prompt-ID ingesteld.",
        "onderzoek": True, "ruw": ""}), after="")

    A = "variables('aiResult')"
    sig = Seq()
    sig.add("Body_Signaal", compose({
        "__metadata": {"type": "@{body('Info_Signalen')?['ListItemEntityTypeFullName']}"},
        "Title": f"SIG-@{{{I}?['basisId']}}_v@{{{I}?['versie']}}",
        "Onderwerp": f"@{{{I}?['titel']}}",
        "PublicatieId": f"@{{{I}?['basisId']}}",
        "Bron": f"@{{{C}?['bronId']}}",
        "Documenttype": f"@{{take(concat({I}?['publicatieblad'], ' / ', {I}?['type']), 250)}}",
        "Publicatiedatum": f"@{{{I}?['beschikbaar']}}",
        "Detectiedatum": "@{utcNow()}",
        "BronUrl": {"__metadata": {"type": "SP.FieldUrlValue"}, "Url": f"@{{{I}?['url']}}", "Description": f"@{{{I}?['id']}}"},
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
    }), after="")
    sig.add("Maak_Signaal", sp("POST", f"_api/web/lists/GetByTitle('{L_SIGN}')/items", "@{outputs('Body_Signaal')}"))
    sig.add("Signalen_teller", incr("countSignals"))
    sig.add("Signaalregel", append("signalLines", {
        "Signaal": f"SIG-@{{{I}?['basisId']}}_v@{{{I}?['versie']}}", "Onderwerp": f"@{{take({I}?['titel'], 160)}}",
        "AI-impact": f"@{{{A}?['impact']}}", "AI-relevant": f"@{{{A}?['relevant']}}", "Bron": f"@{{{I}?['url']}}"}))
    sig.add("Body_Koppel", compose({
        "__metadata": {"type": "@{body('Info_Bronversies')?['ListItemEntityTypeFullName']}"},
        "AI_Oordeel": f"@{{{A}?['relevant']}} / @{{{A}?['impact']}}",
        "SignaalId": f"SIG-@{{{I}?['basisId']}}_v@{{{I}?['versie']}}"}))
    sig.add("Koppel_Bronversie", sp("POST", f"_api/web/lists/GetByTitle('{L_VERS}')/items(@{{body('Maak_Bronversie')?['Id']}})",
                                    "@{outputs('Body_Koppel')}", H_MERGE))

    niet = Seq()
    niet.add("Body_Niet_relevant", compose({
        "__metadata": {"type": "@{body('Info_Bronversies')?['ListItemEntityTypeFullName']}"},
        "AI_Oordeel": f"nee: @{{take(string({A}?['motivatie']), 200)}}"}), after="")
    niet.add("Markeer_niet_relevant", sp("POST", f"_api/web/lists/GetByTitle('{L_VERS}')/items(@{{body('Maak_Bronversie')?['Id']}})",
                                         "@{outputs('Body_Niet_relevant')}", H_MERGE))

    analyse = Seq()
    if prompt_id == PLACEHOLDER_PROMPT:
        # Zonder bestaande prompt weigert Power Automate de flow op te slaan ("missing required property
        # 'item'"), omdat het invoerschema van de prompt niet op te halen is. Daarom bevat de flow dan
        # helemaal geen AI-actie; opnieuw genereren met --prompt-id zet hem terug.
        analyse.add("AI_budget_over", dict(ai_skip.actions["Zet_aiResult_limiet"]), after="")
    else:
        analyse.add("AI_budget_over", cond(
            f"@less(variables('aiCount'), {C}?['aiMaxPerRun'])", ai_ok, ai_skip), after="")
    # Ook AI-"nee" wordt een signaal (view "AI: niet relevant (nalopen)"), zodat een mens het oordeel kan controleren.
    for name, action in sig.actions.items():
        if name == "Body_Signaal":
            action["runAfter"] = {"AI_budget_over": ["Succeeded", "Failed"]}
        analyse.actions[name] = action
    analyse._last = sig.last
    analyse.add("Is_relevant_volgens_AI", cond(f"@equals({A}?['relevant'], 'nee')", niet, Seq()))

    # Bestaat er al een signaal voor dit besluit (hoofdbesluit of eerdere bijlage)? Dan alleen koppelen.
    bijlage = Seq()
    bijlage.add("Body_Koppel_bestaand", compose({
        "__metadata": {"type": "@{body('Info_Bronversies')?['ListItemEntityTypeFullName']}"},
        "AI_Oordeel": "samengevoegd met bestaand signaal",
        "SignaalId": "@{first(body('Get_Signaal_besluit')?['value'])?['Title']}"}), after="")
    bijlage.add("Koppel_aan_bestaand_signaal", sp("POST", f"_api/web/lists/GetByTitle('{L_VERS}')/items(@{{body('Maak_Bronversie')?['Id']}})",
                                                  "@{outputs('Body_Koppel_bestaand')}", H_MERGE))
    # Is een ander deel van hetzelfde besluit al door de AI als niet relevant beoordeeld? Dan geen nieuwe AI-aanroep.
    al_nee = Seq()
    al_nee.add("Body_Zelfde_besluit_nee", compose({
        "__metadata": {"type": "@{body('Info_Bronversies')?['ListItemEntityTypeFullName']}"},
        "AI_Oordeel": "nee: zelfde besluit als @{first(body('Get_Besluit_nee')?['value'])?['Title']}"}), after="")
    al_nee.add("Markeer_zelfde_besluit_nee", sp("POST", f"_api/web/lists/GetByTitle('{L_VERS}')/items(@{{body('Maak_Bronversie')?['Id']}})",
                                                "@{outputs('Body_Zelfde_besluit_nee')}", H_MERGE))
    nieuw_besluit = Seq()
    nieuw_besluit.add("Get_Besluit_nee", sp("GET", f"_api/web/lists/GetByTitle('{L_VERS}')/items?$filter=(startswith(Title, '@{{{I}?['basisId']}}_') or startswith(Title, '@{{{I}?['basisId']}}-b')) and startswith(AI_Oordeel, 'nee')&$select=Id,Title&$top=1"), after="")
    nieuw_besluit.add("Besluit_nog_niet_afgewezen", cond("@equals(length(body('Get_Besluit_nee')?['value']), 0)", analyse, al_nee))
    match = Seq()
    match.add("Get_Signaal_besluit", sp("GET", f"_api/web/lists/GetByTitle('{L_SIGN}')/items?$filter=PublicatieId eq '@{{{I}?['basisId']}}'&$select=Id,Title&$top=1"), after="")
    match.add("Nog_geen_signaal", cond("@equals(length(body('Get_Signaal_besluit')?['value']), 0)", nieuw_besluit, bijlage))

    new = Seq()
    new.add("Nieuw_teller", incr("countNew"), after="")
    new.add("Select_Onderwerpen", {"type": "Select", "inputs": {
        "from": "@" + as_array(I + "?['subjects']"),
        "select": "@item()?['$']"}})
    new.add("Compose_Onderwerpen", compose("@{join(body('Select_Onderwerpen'), '; ')}"))
    new.add("Compose_Zoektekst", compose(f"@{{toLower(concat({I}?['titel'], ' ', outputs('Compose_Onderwerpen'), ' ', {I}?['organisatie'], ' ', {I}?['type']))}}"))
    new.add("Filter_Trefwoorden", {"type": "Query", "inputs": {"from": f"@{C}?['keywords']",
                                                               "where": "@contains(outputs('Compose_Zoektekst'), toLower(item()))"}})
    new.add("Compose_Trefwoorden", compose("@{join(body('Filter_Trefwoorden'), '; ')}"))
    new.add("Body_Bronversie", compose({
        "__metadata": {"type": "@{body('Info_Bronversies')?['ListItemEntityTypeFullName']}"},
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
        "BronUrl": {"__metadata": {"type": "SP.FieldUrlValue"}, "Url": f"@{{{I}?['url']}}", "Description": f"@{{{I}?['id']}}"},
        "XmlUrl": {"__metadata": {"type": "SP.FieldUrlValue"}, "Url": f"@{{{I}?['xmlUrl']}}", "Description": "XML"},
        "Bron": f"@{{{C}?['bronId']}}",
        "RunId": RUN_ID,
        "Prefilter": "@{if(greater(length(body('Filter_Trefwoorden')), 0), 'Trefwoordmatch', 'Geen match')}",
        "Trefwoorden": "@{take(outputs('Compose_Trefwoorden'), 250)}",
    }))
    new.add("Maak_Bronversie", sp("POST", f"_api/web/lists/GetByTitle('{L_VERS}')/items", "@{outputs('Body_Bronversie')}"))
    new.add("Trefwoordmatch", cond("@greater(length(body('Filter_Trefwoorden')), 0)", match, Seq()))

    ok = Seq()
    ok.add("Select_Normaliseer", {"type": "Select", "inputs": {"from": "@variables('records')", "select": sel}}, after="")
    # Ontdubbelen in één keer: haal de sleutels van de recentste bronversies op (ruim meer dan de terugkijkperiode
    # oplevert) en verwerk alleen publicaties die er nog niet tussen staan. Eén aanroep per publicatie maakte
    # een run van ~400 publicaties 20+ minuten lang.
    ok.add("Get_Bestaande_sleutels", sp("GET", f"_api/web/lists/GetByTitle('{L_VERS}')/items?$select=Title&$orderby=Id desc&$top=5000"))
    ok.add("Select_Sleutels", {"type": "Select", "inputs": {"from": "@body('Get_Bestaande_sleutels')?['value']", "select": "@item()?['Title']"}})
    ok.add("Filter_Nieuw", {"type": "Query", "inputs": {"from": "@body('Select_Normaliseer')",
                                                        "where": "@not(contains(body('Select_Sleutels'), item()?['key']))"}})
    ok.add("Zet_countDup", set_var("countDup", "@sub(length(body('Select_Normaliseer')), length(body('Filter_Nieuw')))"))
    ok.add("Per_publicatie", foreach("@body('Filter_Nieuw')", new, concurrency=1))
    ok.add("Body_Bron_OK", compose({
        "__metadata": {"type": "@{body('Info_Bronnen')?['ListItemEntityTypeFullName']}"},
        "LaatsteRun": "@{utcNow()}", "LaatsteSucces": "@{utcNow()}", "LaatsteStatus": "@{if(greater(variables('aiFail'), 0), 'WAARSCHUWING', 'OK')}",
        "LaatsteQuery": "@{outputs('Compose_CQL')}", "AantalOpgehaald": "@length(variables('records'))",
        "AantalNieuw": "@variables('countNew')", "AantalSignalen": "@variables('countSignals')", "Foutmelding": ""}))
    ok.add("Update_Bron_OK", sp("POST", f"_api/web/lists/GetByTitle('{L_BRON}')/items(@{{first(body('Get_Bronrecord')?['value'])?['Id']}})",
                                "@{outputs('Body_Bron_OK')}", H_MERGE))
    ok.add("Body_Audit_OK", compose({
        "__metadata": {"type": "@{body('Info_Auditlog')?['ListItemEntityTypeFullName']}"},
        "Title": "Bronrun @{" + C + "?['bronId']} @{formatDateTime(utcNow(), 'yyyy-MM-dd HH:mm:ss')}",
        "Tijdstip": "@{utcNow()}", "ActorType": "Flow", "Actor": "CCM - 1 Dagelijkse bronmonitor",
        "ObjectType": "Bronrun", "ObjectId": "@{" + C + "?['bronId']}",
        "Status": "@{if(greater(variables('aiFail'), 0), 'WAARSCHUWING', 'OK')}",
        "NieuweWaarde": "opgehaald=@{length(variables('records'))}; nieuw=@{variables('countNew')}; dubbel=@{variables('countDup')}; signalen=@{variables('countSignals')}; AI-calls=@{variables('aiCount')}; AI-fouten=@{variables('aiFail')}",
        "Reden": "Periode @{outputs('Compose_Peildatum')} t/m @{formatDateTime(utcNow(), 'yyyy-MM-dd')} (overlap @{" + C + "?['lookbackDays']} dagen)",
        "Bronverwijzing": "@{outputs('Compose_CQL')}",
        "FlowRunId": RUN_ID,
        "Details": "@{string(variables('signalLines'))}"}))
    ok.add("Schrijf_Audit_OK", sp("POST", f"_api/web/lists/GetByTitle('{L_AUDIT}')/items", "@{outputs('Body_Audit_OK')}"))

    m.add("Ophalen_gelukt", cond("@empty(outputs('Compose_Ophaalfout'))", ok, fail))

    catch = Seq()
    catch.add("Body_Bron_Flowfout", compose({"__metadata": {"type": "@{body('Info_Bronnen')?['ListItemEntityTypeFullName']}"},
                                             "LaatsteRun": "@{utcNow()}", "LaatsteStatus": "FOUT",
                                             "Foutmelding": "Verwerking vastgelopen in run " + RUN_ID + "; dekking van vandaag onzeker. Opgehaald: @{length(variables('records'))}, nieuw verwerkt: @{variables('countNew')}."}), after="")
    catch.add("Update_Bron_Flowfout", sp("POST", f"_api/web/lists/GetByTitle('{L_BRON}')/items(@{{first(body('Get_Bronrecord')?['value'])?['Id']}})",
                                         "@{outputs('Body_Bron_Flowfout')}", H_MERGE))
    catch.add("Body_Audit_Flowfout", compose({
        "__metadata": {"type": "@{body('Info_Auditlog')?['ListItemEntityTypeFullName']}"},
        "Title": "Bronrun @{" + C + "?['bronId']} FOUT (verwerking) @{formatDateTime(utcNow(), 'yyyy-MM-dd HH:mm:ss')}", "Tijdstip": "@{utcNow()}", "ActorType": "Flow",
        "Actor": "CCM - 1 Dagelijkse bronmonitor", "ObjectType": "Bronrun", "ObjectId": "@{" + C + "?['bronId']}",
        "Status": "FOUT", "Reden": "Verwerking vastgelopen; dekking van vandaag onzeker. Start de flow opnieuw: verwerkte publicaties komen niet dubbel.",
        "FlowRunId": RUN_ID}), after={"Update_Bron_Flowfout": ["Succeeded", "Failed"]})
    catch.add("Schrijf_Audit_Flowfout", sp("POST", f"_api/web/lists/GetByTitle('{L_AUDIT}')/items", "@{outputs('Body_Audit_Flowfout')}"))
    catch.add("Stop_flowfout", terminate("Failed", "Verwerking mislukt; zie de auditlog (FOUT)."),
              after={"Schrijf_Audit_Flowfout": ["Succeeded", "Failed"]})
    m.add("Bij_onverwachte_fout", scope(catch), after={"Ophalen_gelukt": ["Failed", "TimedOut"]})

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
