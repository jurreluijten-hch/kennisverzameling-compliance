#!/usr/bin/env python3
"""Schrijft docs/04-sharepoint-lijsten.md op basis van config/lists.json (handmatige terugvaloptie)."""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
cfg = json.loads((ROOT / "config" / "lists.json").read_text(encoding="utf-8"))
TYPE = {"Text": "Eén regel tekst", "Note": "Meerdere regels tekst (platte tekst)", "Choice": "Keuze",
        "DateOnly": "Datum (zonder tijd)", "DateTime": "Datum en tijd", "URL": "Hyperlink", "Number": "Getal (0 decimalen)",
        "Boolean": "Ja/Nee", "User": "Persoon", "LookupMulti": "Opzoeken (meerdere waarden)"}
out = ["# SharePoint-lijsten (gegenereerd uit `config/lists.json`)", "",
       "Normaal maakt de flow **CCM - 0 Setup SharePoint-lijsten** dit allemaal aan. Lukt dat niet, maak de lijsten dan met de hand",
       "aan met precies deze **interne namen** (typ eerst de interne naam als kolomnaam, sla op, en wijzig daarna pas de weergavenaam).",
       "Zet bij elke lijst de kolom *Title* op **geïndexeerd** en **unieke waarden afdwingen**, en zet versiebeheer aan.", ""]
for l in cfg["lists"]:
    out += [f"## {l['title']}", "", l["description"], "", f"*Title* heet hier: **{l['titleDisplayName']}** (sleutel, uniek).", "",
            "| Interne naam | Weergavenaam | Type | Keuzes / opmerking |", "|---|---|---|---|"]
    for f in l["fields"]:
        extra = ""
        if f["type"] == "Choice":
            extra = ", ".join(f["choices"]) + (f" (standaard: {f['default']})" if f.get("default") else "") + (" ; eigen waarden toegestaan" if f.get("fillIn") else "")
        if f["type"] == "LookupMulti":
            extra = f"naar {f['lookupList']}.{f['showField']}"
        if f["type"] == "Boolean":
            extra = f"standaard {'Ja' if f.get('default') == '1' else 'Nee'}"
        out.append(f"| `{f['name']}` | {f['displayName']} | {TYPE[f['type']]} | {extra.replace('|', '/')} |")
    out += ["", "Views:", ""]
    for v in l["views"]:
        out.append(f"- **{v['title']}**: kolommen {', '.join(v['fields'])}. CAML: `{v['query']}`")
    out.append("")
(ROOT / "docs" / "04-sharepoint-lijsten.md").write_text("\n".join(out), encoding="utf-8")
print("docs/04-sharepoint-lijsten.md geschreven")
