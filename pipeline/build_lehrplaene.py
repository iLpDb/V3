#!/usr/bin/env python3
"""Wandelt Lehrplan-Quelldateien (JSON, Landesliste 2026) in das Datenmodell der App um.

Ausgabe je Fach:   data/<fachId>.js       -> window.CURRI_DATA["<fachId>"]
Ausgabe gesamt:    data/index.js          -> window.CURRI_ID_INDEX (Deep-Links: ID -> fachId)

Aufruf (aus dem Repository-Wurzelverzeichnis):
    python3 pipeline/build_lehrplaene.py

Die generierten Dateien nicht manuell bearbeiten; Änderungen an der Quelle
in data/quellen/ oder an der Zuordnung FACHQUELLEN vornehmen und neu erzeugen.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
QUELLEN = DATA / "quellen"

# Zuordnung Quelldatei -> Fach-ID und Metadaten aus der Landesliste.
# lehrplanId: ID aus der Landesliste (Link lplanid=...), URL-Muster lplandb/lehrplan/{ID}.
FACHQUELLEN = [
    # Erzeugt mit pipeline/import_lehrplan_html.py und pipeline/html_zu_quelle.py
    # aus dem HTML des Schulportals (Lehrplan-IDs aus quellen/lehrplaene.json).
    {
        "datei": "deutsch-gs.json",
        "fachId": "deutsch-gs",
        "titel": "Deutsch",
        "lehrplanId": "908",
        "lehrplanjahr": "2025/2026*",
    },
    {
        "datei": "mathematik-gs.json",
        "fachId": "mathematik-gs",
        "titel": "Mathematik",
        "lehrplanId": "912",
        "lehrplanjahr": "2025/2026*",
    },
    {
        "datei": "ethik-gs.json",
        "fachId": "ethik-gs",
        "titel": "Ethik",
        "lehrplanId": "69",
        "lehrplanjahr": "2004/2019",
    },
]

# Lernbereiche, die in der Quelle als Hinweis (kein Lernbereich) stehen, z. B. die
# Leitidee in Mathematik. Ihr Text wird als Hinweis je Klassenstufe übernommen.
HINWEIS_TITEL_PREFIX = "Leitidee"

# Lernbereiche mit Wahlcharakter stehen im HTML des Schulportals als
# "Wahlbereich 1: Titel" ohne eigene Nummer (z. B. Ethik Grundschule).
# Sie werden zu wahl=True, eigener Nummer und Titel ohne Praefix umgewandelt.
WAHL_MUSTER = re.compile(r"^Wahlbereich\s+(\d+)\s*:\s*(.+)$", re.IGNORECASE)

# Klassenstufen der Quelle auf App-Stufen abbilden (id muss URL-tauglich sein, ohne "/").
STUFEN_MAP = {
    "1/2": {"id": "1-2", "titel": "Klasse 1/2", "klassen": [1, 2]},
    "3": {"id": "3", "titel": "Klasse 3", "klassen": [3]},
    "4": {"id": "4", "titel": "Klasse 4", "klassen": [4]},
}


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def umwandeln(quelle, fach):
    fach_id = fach["fachId"]
    fach_titel = fach["titel"]
    url = "https://www.schulportal.sachsen.de/lplandb/lehrplan/" + fach["lehrplanId"]
    ids = []  # alle vergebenen IDs, für den ID-Index
    stufen = []
    kompetenzen = []
    lernbereiche = []

    for abschnitt in quelle["abschnitte"]:
        stufe_quelle = str(abschnitt["klassenstufe"])
        if stufe_quelle not in STUFEN_MAP:
            raise ValueError("Unbekannte Klassenstufe in Quelle: " + stufe_quelle)
        stufe = STUFEN_MAP[stufe_quelle]
        sid = stufe["id"]
        hinweise = []
        for bereich in abschnitt["lernbereiche"]:
            if bereich["nummer"] is None and bereich["titel"].startswith(HINWEIS_TITEL_PREFIX):
                for ziel in bereich["lernziele"]:
                    hinweise.append(ziel["text"])
        stufen.append({"id": sid, "titel": stufe["titel"], "klassen": stufe["klassen"],
                       "hinweise": hinweise})

        # Kompetenzen: Beschreibung[0] ist die Einleitung, die übrigen Einträge sind Stichpunkte.
        for pos, komp in enumerate(abschnitt["kompetenzen"], start=1):
            kid = "%s-%s-k%d" % (fach_id, sid, pos)
            beschreibung = komp.get("beschreibung") or []
            einleitung = beschreibung[0] if beschreibung else ""
            punkte = beschreibung[1:]
            kompetenzen.append({
                "id": kid,
                "stufe": sid,
                "position": pos,
                "titel": komp["kompetenzbereich"],
                "text": einleitung,
                "abschnitte": [{"ebene": 2, "titel": None, "text": None, "punkte": punkte}],
            })
            ids.append(kid)

        # Lernbereiche: Nummer aus der Quelle übernehmen. Ist sie leer (Deutsch GS),
        # wird die Reihenfolge im Dokument verwendet. Wahlbereiche tragen ihre Nummer
        # im Titel ("Wahlbereich 1: ..."), sie erhalten ein eigenes ID-Kürzel "wb",
        # damit sie nicht mit "lb" (Lernbereich) derselben Nummer kollidieren.
        bereiche = [b for b in abschnitt["lernbereiche"]
                    if not (b["nummer"] is None and b["titel"].startswith(HINWEIS_TITEL_PREFIX))]
        pflicht_pos = 0
        wahl_pos = 0
        for bereich in bereiche:
            titel = bereich["titel"].strip()
            treffer = WAHL_MUSTER.match(titel)
            if treffer:
                wahl = True
                wahl_pos += 1
                # Nummer aus dem Titel; fehlt sie, zaehlt die Position im Wahlbereich.
                nr = int(treffer.group(1)) or wahl_pos
                titel = treffer.group(2).strip()
            else:
                wahl = False
                pflicht_pos += 1
                nr = bereich["nummer"] if bereich["nummer"] is not None else pflicht_pos
            bid = "%s-%s-%s%d" % (fach_id, sid, "wb" if wahl else "lb", nr)
            lernziele = []
            for zi, ziel in enumerate(bereich["lernziele"], start=1):
                zid = "%s-lz%d" % (bid, zi)
                ids.append(zid)
                unterziele = []
                for ui, uz in enumerate(ziel.get("unterziele", []), start=1):
                    uid = "%s-uz%d" % (zid, ui)
                    ids.append(uid)
                    unter = []
                    for uui, uuz in enumerate(uz.get("unterziele", []), start=1):
                        uuid_ = "%s-uuz%d" % (uid, uui)
                        ids.append(uuid_)
                        unter.append({
                            "id": uuid_,
                            "titel": uuz["text"],
                            "empfehlungen": uuz.get("empfehlungen", []),
                            "verweise": uuz.get("verweise", []),
                        })
                    unterziele.append({
                        "id": uid,
                        "titel": uz["text"],
                        "empfehlungen": uz.get("empfehlungen", []),
                        "verweise": uz.get("verweise", []),
                        "unterunterziele": unter,
                    })
                lernziele.append({
                    "id": zid,
                    "titel": ziel["text"],
                    "text": None,
                    "operatoren": ziel.get("operatoren", []),
                    "empfehlungen": ziel.get("empfehlungen", []),
                    "verweise": ziel.get("verweise", []),
                    "unterziele": unterziele,
                })
            lernbereiche.append({
                "id": bid,
                "stufe": sid,
                "nummer": nr,
                "titel": titel,
                "wahl": wahl,
                "lernziele": lernziele,
            })
            ids.append(bid)

    return {
        "id": fach_id,
        "titel": fach_titel,
        "schulart": "Grundschule",
        "lehrplanjahr": fach["lehrplanjahr"],
        "quelle": {
            "landesliste": "Landesliste der Lehrpläne 2026",
            "lehrplanId": fach["lehrplanId"],
            "url": url,
            "datei": quelle.get("quelldatei"),
        },
        "stufen": stufen,
        "kompetenzen": kompetenzen,
        "lernbereiche": lernbereiche,
    }, ids


def js_literal(obj):
    # "</" verhindern, damit das Skript-Tag nicht vorzeitig endet.
    return json.dumps(obj, ensure_ascii=False, indent=2).replace("</", "<\\/")


def main():
    index = {}
    zusammenfassung = []
    for fach in FACHQUELLEN:
        quelle = json.loads((QUELLEN / fach["datei"]).read_text(encoding="utf-8"))
        modell, ids = umwandeln(quelle, fach)
        datei = DATA / (fach["fachId"] + ".js")
        datei.write_text(
            "/* Generiert durch pipeline/build_lehrplaene.py aus data/quellen/"
            + fach["datei"] + " - nicht manuell bearbeiten. */\n"
            "(function () {\n"
            '  window.CURRI_DATA = window.CURRI_DATA || {};\n'
            '  window.CURRI_DATA["' + fach["fachId"] + '"] = ' + js_literal(modell) + ";\n"
            "})();\n",
            encoding="utf-8",
        )
        for i in ids:
            index[i] = fach["fachId"]
        zusammenfassung.append((fach["fachId"], len(modell["stufen"]), len(modell["kompetenzen"]),
                                sum(len(b["lernziele"]) for b in modell["lernbereiche"]), len(ids)))

    (DATA / "index.js").write_text(
        "/* Generiert durch pipeline/build_lehrplaene.py - nicht manuell bearbeiten. */\n"
        "window.CURRI_ID_INDEX = " + js_literal(index) + ";\n",
        encoding="utf-8",
    )
    for fid, st, kp, lz, n in zusammenfassung:
        print("%s: %d Stufen, %d Kompetenzen, %d Lernziele, %d IDs im Index" % (fid, st, kp, lz, n))


if __name__ == "__main__":
    main()
