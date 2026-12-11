#!/usr/bin/env python3
"""Zet de prompttekst uit ai/prompt-relevantieanalyse.md en de voorbeelduitvoer uit ai/output-voorbeeld.json
in de AI Builder-prompt in de omgeving, zonder de portal.

Werking: de prompt (AI model) moet onderdeel zijn van de solution CogasComplianceMVP
(eenmalig: pac solution add-solution-component --solutionUniqueName CogasComplianceMVP --component <prompt-id> --componentType 401).
Het script exporteert de solution, vervangt in customizations.xml de prompttekst en de JSON-voorbeelden van
elke AIConfiguration, hoogt het versienummer op en importeert opnieuw.

Gebruik:
    python3 scripts/update_prompt.py --env https://ORG.crm4.dynamics.com/ --version 1.0.0.7
"""
import argparse
import html
import json
import pathlib
import re
import shutil
import subprocess
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORK = ROOT / "build" / "prompt-update"
SOLUTION = "CogasComplianceMVP"


def prompt_segments():
    md = (ROOT / "ai" / "prompt-relevantieanalyse.md").read_text(encoding="utf-8")
    text = re.search(r"```text\n(.*?)\n```", md, re.S).group(1)
    segs = []
    for i, part in enumerate(re.split(r"\{\{(\w+)\}\}", text)):
        if i % 2:
            segs.append({"type": "inputVariable", "id": part})
        elif part:
            segs.append({"type": "literal", "text": part})
    return segs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--no-import", action="store_true")
    a = ap.parse_args()

    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    live = WORK / "live.zip"
    subprocess.run(["pac", "solution", "export", "--environment", a.env, "--name", SOLUTION, "--path", str(live), "--overwrite"], check=True)

    segs = prompt_segments()
    wanted = {s["id"] for s in segs if s["type"] == "inputVariable"}
    example = json.loads((ROOT / "ai" / "output-voorbeeld.json").read_text(encoding="utf-8"))

    with zipfile.ZipFile(live) as z:
        files = {n: z.read(n) for n in z.namelist()}
    cust = files["customizations.xml"].decode("utf-8")

    count = 0

    def patch(m):
        nonlocal count
        cfg = json.loads(html.unescape(m.group(1)))
        if "prompt" not in cfg:
            return m.group(0)
        # Invoervelden gelijkzetten met de prompttekst: ontbrekende toevoegen (als tekst), ongebruikte weghalen.
        have = {i["id"] for i in cfg["definitions"]["inputs"]}
        cfg["definitions"]["inputs"] += [{"id": i, "text": i, "type": "text"} for i in sorted(wanted - have)]
        # Invoervelden die niet meer in de prompttekst staan, ook uit de definitie halen.
        cfg["definitions"]["inputs"] = [i for i in cfg["definitions"]["inputs"] if i["id"] in wanted]
        cfg["prompt"] = segs
        cfg["definitions"]["output"]["jsonExamples"] = [example]
        # Het uitvoerschema moet dezelfde sleutels hebben als het voorbeeld, anders blijven oude velden gevraagd.
        tmap = {str: "string", bool: "boolean", list: "array", int: "number", float: "number", dict: "object"}
        cfg["definitions"]["output"]["jsonSchema"] = {"type": "object",
                                                      "properties": {k: {"type": tmap[type(v)]} for k, v in example.items()}}
        count += 1
        return "<msdyn_customconfiguration>" + html.escape(json.dumps(cfg, ensure_ascii=False), quote=False) + "</msdyn_customconfiguration>"

    cust = re.sub(r"<msdyn_customconfiguration>(.*?)</msdyn_customconfiguration>", patch, cust, flags=re.S)
    if not count:
        raise SystemExit("Geen prompt gevonden in de solution. Voeg de prompt eerst toe (zie docstring).")
    files["customizations.xml"] = cust.encode("utf-8")
    sol = files["solution.xml"].decode("utf-8")
    files["solution.xml"] = re.sub(r"<Version>[^<]*</Version>", f"<Version>{a.version}</Version>", sol, count=1).encode("utf-8")

    out = WORK / "CogasComplianceMVP_prompt.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)
    print(f"{count} promptconfiguratie(s) bijgewerkt -> {out}")
    if not a.no_import:
        subprocess.run(["pac", "solution", "import", "--environment", a.env, "--path", str(out), "--publish-changes"], check=True)


if __name__ == "__main__":
    main()
