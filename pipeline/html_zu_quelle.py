#!/usr/bin/env python3
"""Wandelt den HTML-Import eines Lehrplans in das Schema von data/quellen/*.json um.

Damit bleibt die bestehende Pipeline unverändert: build_lehrplaene.py liest
weiterhin "abschnitte" mit klassenstufe, lernbereiche und kompetenzen; das
Frontend sieht dieselbe Struktur wie bei den bisherigen PDF-Quellen.

Eingang:  JSON aus pipeline/import_lehrplan_html.py (Schema "stufen")
Ausgang:  JSON im Schema "abschnitte" (wie data/quellen/lp_gs_*.json)

Zuordnung der Felder:

    stufen[].id/titel          -> abschnitte[].klassenstufe   ("1-2" -> "1/2")
    stufen[].kompetenzen[]     -> abschnitte[].kompetenzen[]  (beschreibung = Einleitung + Punkte)
    stufen[].lernbereiche[]    -> abschnitte[].lernbereiche[]
        nummer, titel          -> nummer, titel
        lernziele[].titelVoll  -> lernziele[].text
        lernziele[].operator   -> lernziele[].operatoren (nur mit --operator-getrennt)
        lernziele[].inhalt     -> lernziele[].empfehlungen  (Spalte td.lzb = Bemerkungen)
        lernziele[].verweise   -> lernziele[].verweise      (nur Typ "lehrplan", als Text)
        unterziele             -> unterziele (rekursiv, beliebig tief)

Aufruf:
    python3 pipeline/html_zu_quelle.py \\
        --html-json data/quellen/lp_gs_deutsch_2025_html.json \\
        --out data/quellen/lp_gs_deutsch_2025_final.json

Hinweis zu den Verweisen: Das Frontend listet "verweise" unter der Überschrift
"Verweise auf andere Fächer". Deshalb werden standardmäßig nur Verweise vom Typ
"lehrplan" übernommen. Kompetenzverweise (Symbol ⇒) landen zusätzlich in
"verweiseKompetenz"; build_lehrplaene.py ignoriert dieses Feld, es steht für
spätere Auswertungen bereit.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def klassenstufe(titel: str, kennung: str | None) -> str:
    """Aus "Klassenstufen 1/2" wird "1/2", aus "Klassenstufe 3" wird "3"."""
    zahlen = [z for z in __import__("re").findall(r"\d+", titel or "")]
    if zahlen:
        return "/".join(zahlen)
    return kennung or titel or ""


def kompetenz_eintrag(kompetenz: dict) -> dict:
    beschreibung = []
    if komp_einleitung := kompetenz.get("einleitung"):
        beschreibung.append(komp_einleitung)
    beschreibung.extend(kompetenz.get("punkte") or [])
    beschreibung.extend(kompetenz.get("weitereTexte") or [])
    return {
        "kompetenzbereich": kompetenz.get("kompetenzbereich"),
        "beschreibung": beschreibung,
        "unterbereiche": [],
    }


def verweise_trennen(verweise: list[dict]) -> tuple[list[str], list[str]]:
    """Gibt (Verweise auf andere Lehrpläne, Kompetenzverweise) als Textlisten zurück."""
    fach, kompetenz = [], []
    for verweis in verweise or []:
        text = (verweis.get("bezeichnung") or "").strip()
        if not text:
            continue
        if verweis.get("typ") == "kompetenz":
            kompetenz.append(text)
        else:
            fach.append(text)
    return fach, kompetenz


def lernziel_eintrag(knoten: dict, operator_getrennt: bool) -> dict:
    titel = (knoten.get("titelVoll") or knoten.get("titel") or "").strip()
    operator = (knoten.get("operator") or "").strip()
    fach_verweise, kompetenz_verweise = verweise_trennen(knoten.get("verweise"))

    if operator_getrennt and operator:
        text = (knoten.get("titel") or "").strip()
        operatoren = [operator]
    else:
        text = titel
        operatoren = []

    eintrag = {
        "text": text,
        "operatoren": operatoren,
        "empfehlungen": list(knoten.get("inhalt") or []),
        "verweise": fach_verweise,
        "unterziele": [],
    }
    if kompetenz_verweise:
        eintrag["verweiseKompetenz"] = kompetenz_verweise

    eintrag["unterziele"] = [
        unterziel_eintrag(unter) for unter in knoten.get("unterziele") or []
    ]
    return eintrag


def unterziel_eintrag(knoten: dict) -> dict:
    fach_verweise, kompetenz_verweise = verweise_trennen(knoten.get("verweise"))
    eintrag = {
        "text": (knoten.get("titel") or "").strip(),
        "empfehlungen": list(knoten.get("inhalt") or []),
        "verweise": fach_verweise,
        "unterziele": [
            unterziel_eintrag(unter) for unter in knoten.get("unterziele") or []
        ],
    }
    if kompetenz_verweise:
        eintrag["verweiseKompetenz"] = kompetenz_verweise
    return eintrag


def konvertiere(daten: dict, operator_getrennt: bool = False) -> dict:
    abschnitte = []
    for stufe in daten.get("stufen", []):
        abschnitte.append(
            {
                "klassenstufe": klassenstufe(stufe.get("titel"), stufe.get("id")),
                "bildungsgang": None,
                "einleitung": [],
                "kompetenzen": [
                    kompetenz_eintrag(k) for k in stufe.get("kompetenzen") or []
                ],
                "lernbereiche": [
                    {
                        "nummer": bereich.get("nummer"),
                        "titel": bereich.get("titel"),
                        "lernziele": [
                            lernziel_eintrag(ziel, operator_getrennt)
                            for ziel in bereich.get("lernziele") or []
                        ],
                    }
                    for bereich in stufe.get("lernbereiche") or []
                ],
            }
        )

    return {
        "quelldatei": daten.get("quelldatei"),
        "schulart": daten.get("schulart"),
        "fach": daten.get("fach"),
        "lehrplanId": daten.get("lehrplanId"),
        "fassung": daten.get("stand"),
        "abschnitte": abschnitte,
    }


def pruefe(daten: dict) -> list[str]:
    """Fachliche Mindestprüfung: Ebenen, Zählungen, keine leeren Zieltexte."""
    hinweise: list[str] = []
    if not daten["abschnitte"]:
        hinweise.append("Keine Klassenstufen übernommen.")
    for abschnitt in daten["abschnitte"]:
        if not abschnitt["lernbereiche"]:
            hinweise.append(f"Klassenstufe {abschnitt['klassenstufe']}: keine Lernbereiche.")
        for bereich in abschnitt["lernbereiche"]:
            if not bereich["lernziele"]:
                hinweise.append(f"Lernbereich '{bereich['titel']}': keine Lernziele.")
            for ziel in bereich["lernziele"]:
                if not ziel["text"]:
                    hinweise.append(f"Lernbereich '{bereich['titel']}': Lernziel ohne Text.")
    return hinweise


def zaehle(daten: dict) -> dict[str, int]:
    zaehler = {"lernbereiche": 0, "lernziele": 0, "unterziele": 0, "unterunterziele": 0}

    def tiefe(ziele: list[dict], ebene: int) -> None:
        for ziel in ziele:
            if ebene == 1:
                zaehler["lernziele"] += 1
            elif ebene == 2:
                zaehler["unterziele"] += 1
            else:
                zaehler["unterunterziele"] += 1
            tiefe(ziel.get("unterziele") or [], ebene + 1)

    for abschnitt in daten["abschnitte"]:
        zaehler["lernbereiche"] += len(abschnitt["lernbereiche"])
        for bereich in abschnitt["lernbereiche"]:
            tiefe(bereich["lernziele"], 1)
    return zaehler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wandelt den HTML-Import in das Quellschema von build_lehrplaene.py um."
    )
    parser.add_argument("--html-json", required=True, type=Path, help="JSON aus import_lehrplan_html.py")
    parser.add_argument("--out", required=True, type=Path, help="Ziel-JSON im Schema 'abschnitte'")
    parser.add_argument(
        "--operator-getrennt",
        action="store_true",
        help="Operator aus dem Zieltext lösen und in 'operatoren' schreiben "
             "(Standard: Operator bleibt im Text, wie in den bisherigen PDF-Quellen)",
    )
    parser.add_argument("--leise", action="store_true")
    args = parser.parse_args(argv)

    if not args.html_json.exists():
        print(f"Fehler: Datei nicht gefunden: {args.html_json}", file=sys.stderr)
        return 1

    daten = json.loads(args.html_json.read_text(encoding="utf-8"))
    if "stufen" not in daten:
        print("Fehler: Erwartet wird das Schema aus import_lehrplan_html.py ('stufen').", file=sys.stderr)
        return 1

    ergebnis = konvertiere(daten, args.operator_getrennt)
    hinweise = pruefe(ergebnis)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    if not args.leise:
        zaehler = zaehle(ergebnis)
        print(f"Quelle: {args.html_json}")
        print(f"Ziel:   {args.out}")
        print(f"Klassenstufen:    {len(ergebnis['abschnitte'])}")
        print(f"Lernbereiche:     {zaehler['lernbereiche']}")
        print(f"Lernziele:        {zaehler['lernziele']}")
        print(f"Unterziele:       {zaehler['unterziele']}")
        print(f"Unter-Unterziele: {zaehler['unterunterziele']}")
        if hinweise:
            print(f"Hinweise ({len(hinweise)}):")
            for hinweis in hinweise[:15]:
                print(f"  - {hinweis}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
