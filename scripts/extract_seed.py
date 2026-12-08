#!/usr/bin/env python3
"""Zet het Excel-startregister om in seed-bestanden voor de SharePoint-lijsten.

Gebruik:
    python3 scripts/extract_seed.py input/Cogas_Compliance_Register_2026-11-25.xlsx

Schrijft naar build/seed/:
    verplichtingen.json / .csv   -> Cogas_Compliance_Verplichtingen
    signalen.json / .csv         -> Cogas_Wetgeving_Signalen   (tabblad Wetgevingsradar)
    bronnen.json / .csv          -> Cogas_Bronnen_Dekking      (tabblad Bronnendekking + MVP-bron)
    entiteiten.csv, open-acties.csv  (nog geen lijst in de MVP; ter referentie)

Het Excel-bestand en de uitvoer bevatten klantinformatie en staan in .gitignore.
Obligation-ID's (CG-xxx) en signaal-ID's (RAD-xxx) blijven exact behouden.
"""
import csv
import datetime as dt
import json
import pathlib
import sys

import openpyxl

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "seed"


def rows(ws):
    it = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(it)]
    for r in it:
        if r is None or all(v is None or str(v).strip() == "" for v in r):
            continue
        yield {header[i]: r[i] for i in range(len(header))}


def s(v, maxlen=None):
    if v is None:
        return ""
    if isinstance(v, (dt.date, dt.datetime)):
        v = v.strftime("%Y-%m-%d")
    v = str(v).strip()
    if maxlen and len(v) > maxlen:
        v = v[: maxlen - 1] + "…"
    return v


def date(v):
    v = s(v)
    if not v:
        return None
    try:
        return dt.date.fromisoformat(v[:10]).isoformat() + "T00:00:00Z"
    except ValueError:
        return None


def url(v, desc=None):
    v = s(v)
    if not v.lower().startswith("http"):
        return None
    return {"Url": v[:255], "Description": (desc or v)[:255]}


IMPACT = {"kritiek": "Kritiek", "hoog": "Hoog", "middel": "Middel", "laag": "Laag"}


def impact(v):
    return IMPACT.get(s(v).lower(), "Onbekend")


def main(xlsx):
    wb = openpyxl.load_workbook(xlsx, data_only=True)
    OUT.mkdir(parents=True, exist_ok=True)

    verpl = []
    for r in rows(wb["Verplichtingen"]):
        verpl.append({
            "Title": s(r["ID"]),
            "Domein": s(r["Domein"]) or "Overig",
            "Regeling": s(r["Regeling"], 255),
            "ArtikelGrondslag": s(r["Artikel / grondslag"]),
            "Entiteit": s(r["Entiteit"], 255),
            "Verplichting": s(r["Concrete verplichting / actie"]),
            "Proces": s(r["Proces"], 255),
            "VoorgesteldeEigenaar": s(r["Voorgestelde eigenaar"], 255),
            "Toepasselijkheid": s(r["Toepasselijkheid"], 255),
            "JuridischeStatus": s(r["Juridische status"], 255),
            "Impact": impact(r["Impact"]),
            "Frequentie": s(r["Frequentie"], 255),
            "BewijsNaleving": s(r["Bewijs voor naleving"]),
            # Bewust vast: het startregister is geen nalevingsverklaring.
            "Nalevingsstatus": "Naleving onbekend",
            "Reviewstatus": "Juridische toets nodig",
            "BronUrl": url(r["Officiële bron / directe ingang"]),
            "LaatstGecontroleerd": date(r["Laatst gecontroleerd"]),
            "ValidatieOpmerking": s(r["Validatie-opmerking"]),
        })

    sign = []
    for r in rows(wb["Wetgevingsradar"]):
        sign.append({
            "Title": s(r["Signaal-ID"]),
            "Onderwerp": s(r["Onderwerp"]),
            "Regeling": s(r["Regeling"], 255),
            "Bron": "Startregister 2026-11-25",
            "Publicatiedatum": date(r["Datum"]),
            "Detectiedatum": date(r["Laatst nagekeken"]),
            "BronUrl": url(r["Officiële bron"]),
            "JuridischeStatus": s(r["Juridische status"], 255),
            "Entiteit": s(r["Entiteit"], 255),
            "Impact": impact(r["Impact"]),
            "Vervolgactie": s(r["Vervolgactie"]),
            "AI_Status": "Handmatig ingevoerd",
            "Beoordelingsstatus": "Te beoordelen",
        })

    bron = []
    for i, r in enumerate(rows(wb["Bronnendekking"]), start=1):
        bron.append({
            "Title": f"BRON-{i:03d}",
            "Bronnaam": s(r["Bron"], 255),
            "Categorie": s(r["Categorie"], 255),
            "BronUrl": url(r["URL"]),
            "Frequentie": s(r["Frequentie"], 255),
            "Eigenaar": s(r["Eigenaar"], 255),
            "Implementatiestatus": s(r["Implementatiestatus"]) or "Niet technisch aangesloten",
            "Controleontwerp": s(r["Controleontwerp"]),
            "RisicoBijUitval": impact(r["Risico bij uitval"]) if impact(r["Risico bij uitval"]) != "Onbekend" else "Middel",
            "LaatsteStatus": "Nog niet gedraaid",
        })
    src = json.loads((ROOT / "config" / "bron-koop-sru.json").read_text(encoding="utf-8"))
    bron.insert(0, {
        "Title": src["bronId"],
        "Bronnaam": src["bronnaam"],
        "Categorie": "NL formele wetgeving en ministeriële regelingen (MVP-connector)",
        "BronUrl": {"Url": src["endpoint"], "Description": "KOOP SRU 2.0"},
        "Frequentie": "Werkdagen 08:00, 30 dagen terugkijk-overlap",
        "Eigenaar": "Juridische monitoring",
        "Implementatiestatus": "Technisch aangesloten (MVP)",
        "Controleontwerp": "Dagelijkse flow; dedup op publicatie-ID + versie; fout of 0 resultaten = BRONUITVAL-mail, nooit 'geen wijzigingen'.",
        "RisicoBijUitval": "Kritiek",
        "LaatsteStatus": "Nog niet gedraaid",
        "Dekkingslabel": "Dekt alleen Staatsblad en een selectie Staatscourant-documenttypen. Geen dekking van EUR-Lex, ACM, wetten.overheid.nl-versies, lokale regels.",
    })

    def dump(name, data):
        (OUT / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        keys = sorted({k for d in data for k in d})
        with open(OUT / f"{name}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=keys, delimiter=";")
            w.writeheader()
            for d in data:
                w.writerow({k: (v["Url"] if isinstance(v, dict) else v) for k, v in d.items()})

    dump("verplichtingen", verpl)
    dump("signalen", sign)
    dump("bronnen", bron)

    for sheet, name in (("Entiteiten", "entiteiten"), ("Open acties", "open-acties")):
        data = list(rows(wb[sheet]))
        with open(OUT / f"{name}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0].keys()), delimiter=";")
            w.writeheader()
            w.writerows({k: s(v) for k, v in d.items()} for d in data)

    ids = [v["Title"] for v in verpl]
    assert len(ids) == len(set(ids)), "dubbele obligation_id in Excel"
    print(f"verplichtingen={len(verpl)} signalen={len(sign)} bronnen={len(bron)} -> {OUT}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
