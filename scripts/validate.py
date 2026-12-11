#!/usr/bin/env python3
"""Statische controle van de gegenereerde solution (geen vervanging van een echte import!).

Controleert: JSON/XML geldig, runAfter-verwijzingen, verwijzingen naar acties en variabelen,
haakjes/quotes in expressies, kolom-XML, seed-kolommen bestaan, GUID's/bestandsnamen consistent.
"""
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOL = ROOT / "build" / "solution"
errors = []


def err(msg):
    errors.append(msg)


def walk(actions, scope_path, all_names, scopes):
    scopes.append((scope_path, actions))
    for name, a in actions.items():
        if name in all_names:
            err(f"dubbele actienaam {name}")
        all_names[name] = a
        for key in ("actions",):
            if key in a:
                walk(a[key], scope_path + [name], all_names, scopes)
        if "else" in a:
            walk(a["else"]["actions"], scope_path + [name + "/else"], all_names, scopes)


def strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)


def expressions(s):
    if s.startswith("@") and not s.startswith("@@") and not s.startswith("@{"):
        yield s[1:]
    i = 0
    while True:
        i = s.find("@{", i)
        if i < 0:
            return
        if i > 0 and s[i - 1] == "@":
            i += 2
            continue
        depth, j, q = 0, i + 1, False
        while j < len(s):
            c = s[j]
            if c == "'":
                q = not q
            elif not q and c == "{":
                depth += 1
            elif not q and c == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        yield s[i + 2:j]
        i = j


def check_expr(e, where):
    depth, q = 0, False
    for c in e:
        if c == "'":
            q = not q
        elif not q:
            if c in "([":
                depth += 1
            elif c in ")]":
                depth -= 1
                if depth < 0:
                    err(f"{where}: haakjes ongebalanceerd: {e[:120]}")
                    return
    if q:
        err(f"{where}: quote niet gesloten: {e[:120]}")
    elif depth != 0:
        err(f"{where}: haakjes ongebalanceerd ({depth}): {e[:120]}")


def check_flow(path):
    d = json.loads(path.read_text(encoding="utf-8"))
    defn = d["properties"]["definition"]
    names, scopes = {}, []
    walk(defn["actions"], [], names, scopes)
    for sp, acts in scopes:
        for n, a in acts.items():
            for dep in a.get("runAfter", {}):
                if dep not in acts:
                    err(f"{path.name}: {n} runAfter {dep} niet in dezelfde scope")
    vars_ = set()
    for a in names.values():
        if a["type"] == "InitializeVariable":
            vars_ |= {v["name"] for v in a["inputs"]["variables"]}
    loops = {n for n, a in names.items() if a["type"] in ("Foreach",)}
    used_conns = set()
    for s in strings(defn):
        for e in expressions(s):
            check_expr(e, path.name)
            for fn, ref in re.findall(r"\b(body|outputs|actions|items)\('([^']+)'\)", e):
                if fn == "items" and ref not in loops:
                    err(f"{path.name}: items('{ref}') is geen foreach")
                elif fn != "items" and ref not in names:
                    err(f"{path.name}: verwijzing naar onbekende actie {fn}('{ref}')")
            for ref in re.findall(r"variables\('([^']+)'\)", e):
                if ref not in vars_:
                    err(f"{path.name}: onbekende variabele {ref}")
    for a in names.values():
        if a["type"] in ("SetVariable", "IncrementVariable", "AppendToArrayVariable") and a["inputs"]["name"] not in vars_:
            err(f"{path.name}: variabele {a['inputs']['name']} niet geïnitialiseerd")
        if a["type"] == "InitializeVariable" and any(p for p in scopes if p[0] and a in p[1].values()):
            err(f"{path.name}: InitializeVariable binnen een scope/lus is niet toegestaan")
        if a["type"] == "OpenApiConnection":
            used_conns.add(a["inputs"]["host"]["connectionName"])
        if a["type"] == "Terminate":
            pass
    refs = set(d["properties"]["connectionReferences"])
    if used_conns - refs:
        err(f"{path.name}: connectors zonder connection reference: {used_conns - refs}")
    # Terminate mag niet in Foreach/Until
    for sp, acts in scopes:
        for n, a in acts.items():
            if a["type"] == "Terminate":
                for anc in sp:
                    base = anc.split("/")[0]
                    if names[base]["type"] in ("Foreach", "Until"):
                        err(f"{path.name}: Terminate {n} staat in lus {base}")
    # Diepte van nesting (max 8)
    depth = max(len(sp) for sp, _ in scopes)
    if depth > 8:
        err(f"{path.name}: nesting {depth} > 8")
    return len(names), depth


def main():
    cfg = json.loads((ROOT / "config" / "lists.json").read_text(encoding="utf-8"))
    fieldnames = {l["title"]: {f["name"] for f in l["fields"]} | {"Title"} for l in cfg["lists"]}
    for f in (ROOT / "ai").glob("*.json"):
        json.loads(f.read_text(encoding="utf-8"))
    if not SOL.exists():
        sys.exit("Eerst scripts/generate_solution.py draaien.")
    sol = ET.parse(SOL / "Other" / "Solution.xml").getroot()
    cus = ET.parse(SOL / "Other" / "Customizations.xml").getroot()
    root_ids = {rc.get("id").strip("{}").lower() for rc in sol.iter("RootComponent")}
    for wf in cus.iter("Workflow"):
        wid = wf.get("WorkflowId").strip("{}").lower()
        jf = wf.findtext("JsonFileName").lstrip("/")
        p = SOL / jf
        if not p.exists():
            err(f"JsonFileName {jf} bestaat niet")
            continue
        if wid not in root_ids:
            err(f"Workflow {wid} niet in RootComponents")
        if wid.upper() not in p.name:
            err(f"GUID {wid} niet in bestandsnaam {p.name}")
        n, depth = check_flow(p)
        print(f"  {wf.get('Name')}: {n} acties, nesting {depth}")
        d = json.loads(p.read_text(encoding="utf-8"))
        for api, ref in d["properties"]["connectionReferences"].items():
            logical = ref["connection"]["connectionReferenceLogicalName"]
            if not any(c.get("connectionreferencelogicalname") == logical for c in cus.iter("connectionreference")):
                err(f"{p.name}: connection reference {logical} ontbreekt in Customizations.xml")
        if wf.get("Name").startswith("CCM - 0"):
            schema = d["properties"]["definition"]["actions"]["Schema"]["inputs"]["lists"]
            for l in schema:
                for f in l["fields"]:
                    try:
                        ET.fromstring(f["schemaXml"])
                    except ET.ParseError as e:
                        err(f"kolom-XML {l['title']}.{f['name']}: {e}")
                for item in l["seed"]:
                    extra = set(item) - fieldnames[l["title"]]
                    if extra:
                        err(f"seed {l['title']} {item.get('Title')}: onbekende kolommen {extra}")
    if errors:
        print("FOUTEN:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print("Validatie OK (statisch). Een echte import blijft de enige echte test.")


if __name__ == "__main__":
    main()
