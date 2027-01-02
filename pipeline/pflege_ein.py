#!/usr/bin/env python3
"""Pflegt neue Quellen aus data/quellen/ ins Frontend ein.

Gehört nach pipeline/pflege_ein.py.

    python3 pipeline/pflege_ein.py                       # nur anzeigen
    python3 pipeline/pflege_ein.py --schreiben           # Dateien ändern
    python3 pipeline/pflege_ein.py --nur informatik-os   # einzelne Fächer
"""
import argparse
import json
import re
import subprocess
import sys

import build_lehrplaene as build

INDEX = build.ROOT / "index.html"
SKRIPT = build.ROOT / "pipeline" / "build_lehrplaene.py"
MANIFEST = build.ROOT / "quellen" / "lehrplaene.json"
# Ende der Liste FACHQUELLEN: davor werden neue Einträge eingefügt
LISTENENDE = "\n]\n\n# Nicht aufgenommen"
KARTEN = re.compile(r"^(\s*var FAECHER =\s*)(\[.*\]);[ \t]*$", re.MULTILINE)


def pruefe(pfad, eintrag, karten):
    """Gibt (Karte, Kennzahlen) zurück oder einen Grund zum Überspringen."""
    quelle = json.loads(pfad.read_text(encoding="utf-8"))
    abschnitte = quelle.get("abschnitte")
    if not abschnitte:
        return "Quelle ist leer"
    stufen = [str(a["klassenstufe"]) for a in abschnitte]
    doppelt = sorted({s for s in stufen if stufen.count(s) > 1})
    if doppelt:
        return "Klassenstufe doppelt: " + ", ".join(doppelt)
    fach_id = eintrag["fachId"]
    kurz = fach_id.rsplit("-", 1)[0]  # informatik-os -> informatik
    karte = next((k for k in karten if k["schulart"] == eintrag["schulart"]
                  and k["id"] in (fach_id, kurz)), None)
    if karte is None:
        return "keine Kachel in index.html"
    modell, ids, _ = build.umwandeln(quelle, eintrag)
    if len(ids) != len(set(ids)):
        return "doppelte IDs (z. B. Lernbereich-Nummer zweimal)"
    werte = build.kennzahlen(modell)
    if not werte["ziele"]:
        return "0 Lernziele"
    werte["stufen"] = [{k: s[k] for k in ("id", "titel", "klassen")}
                       for s in werte["stufen"]]
    return karte, werte


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--schreiben", action="store_true")
    parser.add_argument("--nur", nargs="+", metavar="FACH_ID")
    args = parser.parse_args()

    html = INDEX.read_text(encoding="utf-8")
    skript = SKRIPT.read_text(encoding="utf-8")
    treffer = KARTEN.search(html)
    if not treffer or skript.count(LISTENENDE) != 1:
        sys.exit("FAECHER oder FACHQUELLEN nicht gefunden. Aufbau geändert?")
    karten = json.loads(treffer.group(2))

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if isinstance(manifest, dict):
        manifest = next(v for v in manifest.values() if isinstance(v, list))
    nach_id = {m["fachId"]: m for m in manifest}
    vorhanden = {f["fachId"] for f in build.FACHQUELLEN}

    neu = []
    for pfad in sorted(build.QUELLEN.glob("*.json")):
        fach_id = pfad.stem
        if fach_id in vorhanden or (args.nur and fach_id not in args.nur):
            continue
        m = nach_id.get(fach_id)
        if not m:
            print("ÜBERSPRUNGEN %s: nicht in der Landesliste" % fach_id)
            continue
        eintrag = {"datei": pfad.name, "fachId": fach_id, "titel": m["fach"],
                   "lehrplanId": str(m["lehrplanId"]),
                   "lehrplanjahr": m["fassung"], "schulart": m["schulart"]}
        ergebnis = pruefe(pfad, eintrag, karten)
        if isinstance(ergebnis, str):
            print("ÜBERSPRUNGEN %s: %s" % (fach_id, ergebnis))
            continue
        karte, werte = ergebnis
        karte.update(werte)
        karte.update(id=fach_id, verfuegbar=True,
                     lehrplanjahr=m["fassung"])
        neu.append(eintrag)
        print("NEU %s: %d Lernziele" % (fach_id, werte["ziele"]))

    print("\n%d Fächer einpflegbar." % len(neu))
    if not neu:
        return 0
    if not args.schreiben:
        print("Nichts geändert. Zum Ändern: --schreiben")
        return 0

    zeilen = "".join("\n    " + json.dumps(e, ensure_ascii=False) + ","
                     for e in neu)
    SKRIPT.write_text(skript.replace(LISTENENDE, zeilen + LISTENENDE),
                      encoding="utf-8")
    liste = json.dumps(karten, ensure_ascii=False)
    INDEX.write_text(html[:treffer.start(2)] + liste + html[treffer.end(2):],
                     encoding="utf-8")

    # Daten neu erzeugen (eigener Prozess, liest die geänderte Liste)
    if subprocess.run([sys.executable, str(SKRIPT)],
                      stdout=subprocess.DEVNULL).returncode:
        SKRIPT.write_text(skript, encoding="utf-8")
        INDEX.write_text(html, encoding="utf-8")
        sys.exit("Build fehlgeschlagen. index.html und Build-Skript "
                 "zurückgesetzt; Ordner data/ nicht übernehmen.")
    print("Fertig. Änderungen jetzt prüfen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
