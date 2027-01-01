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
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
QUELLEN = DATA / "quellen"

# Zuordnung Quelldatei -> Fach-ID und Metadaten aus der Landesliste.
# lehrplanId: ID aus der Landesliste (Link lplanid=...), URL-Muster lplandb/lehrplan/{ID}.
# Die IDs stammen aus quellen/lehrplaene.json (Landesliste der Lehrpläne 2026).
FACHQUELLEN = [
    # Erzeugt mit pipeline/import_lehrplan_html.py und pipeline/html_zu_quelle.py
    # aus dem HTML des Schulportals.
    {"datei": "deutsch-gs.json", "fachId": "deutsch-gs", "titel": "Deutsch",
     "lehrplanId": "908", "lehrplanjahr": "2004/2009/2019/2025/2026*"},
    {"datei": "mathematik-gs.json", "fachId": "mathematik-gs", "titel": "Mathematik",
     "lehrplanId": "912", "lehrplanjahr": "2004/2009/2019/2025/2026*"},
    {"datei": "ethik-gs.json", "fachId": "ethik-gs", "titel": "Ethik",
     "lehrplanId": "69", "lehrplanjahr": "2004/2019"},
    {"datei": "englisch-gs.json", "fachId": "englisch-gs", "titel": "Englisch",
     "lehrplanId": "91", "lehrplanjahr": "2004/2009/2019"},
    {"datei": "evangelische-religion-gs.json", "fachId": "evangelische-religion-gs",
     "titel": "Evangelische Religion", "lehrplanId": "72", "lehrplanjahr": "2004/2009/2019"},
    {"datei": "herkunftssprache-im-wahlbereich-gs.json",
     "fachId": "herkunftssprache-im-wahlbereich-gs", "titel": "Herkunftssprache im Wahlbereich",
     "lehrplanId": "97", "lehrplanjahr": "2014/2019"},
    {"datei": "intensives-sprachenlernen-gs.json", "fachId": "intensives-sprachenlernen-gs",
     "titel": "Intensives Sprachenlernen", "lehrplanId": "93", "lehrplanjahr": "2004/2010/2019"},
    {"datei": "intensives-sprachenlernen-sorbisch-gs.json",
     "fachId": "intensives-sprachenlernen-sorbisch-gs",
     "titel": "Intensives Sprachenlernen Sorbisch als Fremdsprache",
     "lehrplanId": "92", "lehrplanjahr": "2006/2010/2019"},
    {"datei": "juedische-religion-gs.json", "fachId": "juedische-religion-gs",
     "titel": "Jüdische Religion", "lehrplanId": "82", "lehrplanjahr": "2019"},
    {"datei": "katholische-religion-gs.json", "fachId": "katholische-religion-gs",
     "titel": "Katholische Religion", "lehrplanId": "87", "lehrplanjahr": "2004/2009/2019"},
    {"datei": "kunst-gs.json", "fachId": "kunst-gs", "titel": "Kunst",
     "lehrplanId": "64", "lehrplanjahr": "2004/2009/2019"},
    {"datei": "musik-gs.json", "fachId": "musik-gs", "titel": "Musik",
     "lehrplanId": "75", "lehrplanjahr": "2004/2009/2019"},
    {"datei": "sachunterricht-gs.json", "fachId": "sachunterricht-gs", "titel": "Sachunterricht",
     "lehrplanId": "80", "lehrplanjahr": "2004/2009/2019"},
    {"datei": "sorbisch-gs.json", "fachId": "sorbisch-gs", "titel": "Sorbisch",
     "lehrplanId": "90", "lehrplanjahr": "2004/2019"},
    {"datei": "werken-gs.json", "fachId": "werken-gs", "titel": "Werken",
     "lehrplanId": "73", "lehrplanjahr": "2004/2009/2019"},
]

# Nicht aufgenommen, weil der HTML-Import keine Klassenstufe gefunden hat
# (Quelldatei enthält "abschnitte": []):
#   sport-gs.json (Lehrplan-ID 89), deutsch-als-zweitsprache-fuer-vorberei-gs.json (ID 109)

# Lernbereiche, die in der Quelle als Hinweis (kein Lernbereich) stehen, z. B. die
# Leitidee in Mathematik. Ihr Text wird als Hinweis je Klassenstufe übernommen.
HINWEIS_TITEL_PREFIX = "Leitidee"

# Lernbereiche mit Wahlcharakter stehen im HTML des Schulportals als
# "Wahlbereich 1: Titel" ohne eigene Nummer (z. B. Ethik Grundschule).
# Sie werden zu wahl=True, eigener Nummer und Titel ohne Praefix umgewandelt.
WAHL_MUSTER = re.compile(r"^Wahlbereich\s+(\d+)\s*:\s*(.+)$", re.IGNORECASE)


def stufe_aus(wert):
    """Klassenstufe der Quelle auf eine App-Stufe abbilden.

    "1/2" -> id "1-2", Titel "Klasse 1/2", Klassen [1, 2]. Die Ableitung ist
    bewusst generisch, damit neue Quellen mit anderen Stufen nicht abbrechen.
    """
    text = str(wert).strip()
    sid = re.sub(r"[^0-9]+", "-", text).strip("-") or "0"
    klassen = [int(zahl) for zahl in re.findall(r"\d+", text)]
    return {"id": sid, "titel": "Klasse " + text, "klassen": klassen}


def gruppiere_abschnitte(abschnitte):
    """Abschnitte nach Klassenstufe zusammenfassen (Reihenfolge des Dokuments).

    Enthält eine Quelle mehrere Abschnitte derselben Klassenstufe (z. B. je
    Sprache oder Schulart), werden sie zu einer Stufe zusammengelegt.
    """
    gruppen = []
    nach_stufe = {}
    for abschnitt in abschnitte:
        schluessel = str(abschnitt["klassenstufe"])
        if schluessel not in nach_stufe:
            nach_stufe[schluessel] = []
            gruppen.append((schluessel, nach_stufe[schluessel]))
        nach_stufe[schluessel].append(abschnitt)
    return gruppen


def umwandeln(quelle, fach):
    fach_id = fach["fachId"]
    url = "https://www.schulportal.sachsen.de/lplandb/lehrplan/" + fach["lehrplanId"]
    ids = []  # alle vergebenen IDs, für den ID-Index
    stufen = []
    stufen_info = []
    kompetenzen = []
    lernbereiche = []

    for stufe_quelle, abschnitte in gruppiere_abschnitte(quelle["abschnitte"]):
        stufe = stufe_aus(stufe_quelle)
        sid = stufe["id"]
        hinweise = []
        pflicht_pos = 0
        wahl_pos = 0
        kpos = 0

        for abschnitt in abschnitte:
            # Kompetenzen: Beschreibung[0] ist die Einleitung, der Rest sind Stichpunkte.
            for komp in abschnitt.get("kompetenzen") or []:
                kpos += 1
                kid = "%s-%s-k%d" % (fach_id, sid, kpos)
                beschreibung = komp.get("beschreibung") or []
                bereich_titel = (komp.get("kompetenzbereich") or "").strip()
                eintrag = {"id": kid, "stufe": sid, "position": kpos}
                if bereich_titel:
                    eintrag["titel"] = bereich_titel
                    eintrag["text"] = beschreibung[0] if beschreibung else ""
                else:
                    # Kompetenzbeschreibung ohne Zwischenueberschrift: der Absatz
                    # selbst ist die Kompetenz. Die Kachel kuerzt die Anzeige,
                    # die Detailseite zeigt den vollen Text.
                    eintrag["titel"] = beschreibung[0] if beschreibung else ""
                    eintrag["text"] = ""
                    eintrag["fliesstext"] = True
                eintrag["abschnitte"] = [{"ebene": 2, "titel": None, "text": None,
                                          "punkte": beschreibung[1:]}]
                kompetenzen.append(eintrag)
                ids.append(kid)

            # Lernbereiche: Nummer aus der Quelle übernehmen; fehlt sie (Deutsch GS),
            # zählt die Reihenfolge. Wahlbereiche tragen ihre Nummer im Titel und
            # erhalten das eigene ID-Kürzel "wb", damit sie nicht mit "lb" kollidieren.
            for bereich in abschnitt.get("lernbereiche") or []:
                titel = (bereich.get("titel") or "").strip()
                if bereich.get("nummer") is None and titel.startswith(HINWEIS_TITEL_PREFIX):
                    for ziel in bereich.get("lernziele") or []:
                        hinweise.append(ziel.get("text") or "")
                    continue
                treffer = WAHL_MUSTER.match(titel)
                if treffer:
                    wahl = True
                    wahl_pos += 1
                    nr = int(treffer.group(1)) or wahl_pos
                    titel = treffer.group(2).strip()
                else:
                    wahl = False
                    pflicht_pos += 1
                    nr = bereich.get("nummer")
                    if nr is None:
                        nr = pflicht_pos
                bid = "%s-%s-%s%d" % (fach_id, sid, "wb" if wahl else "lb", nr)
                lernziele = []
                for zi, ziel in enumerate(bereich.get("lernziele") or [], start=1):
                    zid = "%s-lz%d" % (bid, zi)
                    ids.append(zid)
                    unterziele = []
                    for ui, uz in enumerate(ziel.get("unterziele") or [], start=1):
                        uid = "%s-uz%d" % (zid, ui)
                        ids.append(uid)
                        unter = []
                        for uui, uuz in enumerate(uz.get("unterziele") or [], start=1):
                            uuid_ = "%s-uuz%d" % (uid, uui)
                            ids.append(uuid_)
                            unter.append({
                                "id": uuid_,
                                "titel": uuz.get("text") or "",
                                "empfehlungen": uuz.get("empfehlungen") or [],
                                "verweise": uuz.get("verweise") or [],
                            })
                        unterziele.append({
                            "id": uid,
                            "titel": uz.get("text") or "",
                            "empfehlungen": uz.get("empfehlungen") or [],
                            "verweise": uz.get("verweise") or [],
                            "unterunterziele": unter,
                        })
                    lernziele.append({
                        "id": zid,
                        "titel": ziel.get("text") or "",
                        "text": None,
                        "operatoren": ziel.get("operatoren") or [],
                        "empfehlungen": ziel.get("empfehlungen") or [],
                        "verweise": ziel.get("verweise") or [],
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

        stufen.append({"id": sid, "titel": stufe["titel"], "klassen": stufe["klassen"],
                       "hinweise": hinweise})
        # Nur fuer den Bericht, nicht Teil des Datenmodells.
        absaetze = 0
        zeichen = 0
        for abschnitt in abschnitte:
            for text in abschnitt.get("einleitung") or []:
                absaetze += 1
                zeichen += len(text or "")
        stufen_info.append({"quelle": stufe_quelle, "id": sid, "kompetenzen": kpos,
                            "einleitung_absaetze": absaetze, "einleitung_zeichen": zeichen})

    # Stufen wie "3/4", die nur Kompetenzbereiche enthalten (Englisch), auf die
    # einzelnen Klassenstufen verteilen: dieselbe Kompetenz gilt dann in Klasse 3
    # und in Klasse 4. Die Kopien teilen sich "gruppe", damit die App zusammenhaengende
    # Lernziele beider Klassenstufen anbieten kann.
    vorhandene_stufen = {eintrag["id"] for eintrag in stufen}
    aufzuloesen = []
    for eintrag in stufen:
        klassen = eintrag["klassen"]
        if len(klassen) < 2:
            continue
        if not all(str(klasse) in vorhandene_stufen for klasse in klassen):
            continue
        if any(b["stufe"] == eintrag["id"] for b in lernbereiche):
            continue
        aufzuloesen.append(eintrag)

    for eintrag in aufzuloesen:
        eigene = [k for k in kompetenzen if k["stufe"] == eintrag["id"]]
        for klasse in eintrag["klassen"]:
            ziel = str(klasse)
            belegt = len([k for k in kompetenzen if k["stufe"] == ziel])
            for nummer, komp in enumerate(eigene, start=1):
                kopie = dict(komp)
                kopie["id"] = "%s-%s-k%d" % (fach_id, ziel, belegt + nummer)
                kopie["stufe"] = ziel
                kopie["position"] = belegt + nummer
                kopie["gruppe"] = komp["id"]
                kompetenzen.append(kopie)
                ids.append(kopie["id"])
        kompetenzen[:] = [k for k in kompetenzen if k["stufe"] != eintrag["id"]]
        stufen[:] = [x for x in stufen if x["id"] != eintrag["id"]]
        stufen_info[:] = [x for x in stufen_info if x["id"] != eintrag["id"]]
        ids[:] = [i for i in ids if not i.startswith("%s-%s-k" % (fach_id, eintrag["id"]))]

    # Zaehler im Bericht an das endgueltige Modell angleichen.
    for info in stufen_info:
        info["kompetenzen"] = len([k for k in kompetenzen if k["stufe"] == info["id"]])

    return {
        "id": fach_id,
        "titel": fach["titel"],
        "schulart": fach.get("schulart", "Grundschule"),
        "lehrplanjahr": fach["lehrplanjahr"],
        "quelle": {
            "landesliste": "Landesliste der Lehrpläne 2026",
            "lehrplanId": fach["lehrplanId"],
            "url": url,
            "datei": quelle.get("quelldatei") or fach["datei"],
        },
        "stufen": stufen,
        "kompetenzen": kompetenzen,
        "lernbereiche": lernbereiche,
    }, ids, stufen_info


def js_literal(obj):
    # "</" verhindern, damit das Skript-Tag nicht vorzeitig endet.
    return json.dumps(obj, ensure_ascii=False, indent=2).replace("</", "<\\/")


def kennzahlen(modell):
    """Werte für die Fächerkarte in index.html (FAECHER) aus dem Modell ableiten."""
    pflicht = wahl = 0
    for stufe in modell["stufen"]:
        bereiche = [b for b in modell["lernbereiche"] if b["stufe"] == stufe["id"]]
        pflicht = max(pflicht, len([b for b in bereiche if not b["wahl"]]))
        wahl = max(wahl, len([b for b in bereiche if b["wahl"]]))
    return {
        "stufen": modell["stufen"],
        "pflicht": pflicht,
        "wahl": wahl,
        "ziele": sum(len(b["lernziele"]) for b in modell["lernbereiche"]),
        "hatInhalte": bool(modell["lernbereiche"]),
    }


def main():
    index = {}
    zusammenfassung = []
    faecher = {}
    _lernbereiche = {}
    _stufen = {}
    fehler = []

    for fach in FACHQUELLEN:
        pfad = QUELLEN / fach["datei"]
        if not pfad.exists():
            fehler.append("%s: Quelldatei fehlt (%s)" % (fach["fachId"], fach["datei"]))
            continue
        quelle = json.loads(pfad.read_text(encoding="utf-8"))
        if not quelle.get("abschnitte"):
            fehler.append("%s: keine Klassenstufe in der Quelle erfasst (%s)"
                          % (fach["fachId"], fach["datei"]))
            continue

        modell, ids, stufen_info = umwandeln(quelle, fach)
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
            if i in index:
                fehler.append("%s: doppelte ID %s (auch in %s)" % (fach["fachId"], i, index[i]))
            index[i] = fach["fachId"]
        kz = kennzahlen(modell)
        faecher[fach["fachId"]] = kz
        _lernbereiche[fach["fachId"]] = modell["lernbereiche"]
        _stufen[fach["fachId"]] = stufen_info
        zusammenfassung.append((fach["fachId"], len(modell["stufen"]), len(modell["kompetenzen"]),
                                kz["ziele"], len(ids), kz["pflicht"], kz["wahl"],
                                len([k for k in modell["kompetenzen"] if k.get("fliesstext")])))

    (DATA / "index.js").write_text(
        "/* Generiert durch pipeline/build_lehrplaene.py - nicht manuell bearbeiten. */\n"
        "window.CURRI_ID_INDEX = " + js_literal(index) + ";\n",
        encoding="utf-8",
    )

    for fid, st, kp, lz, n, pf, wa, ft in zusammenfassung:
        print("%-45s %d Stufen, %3d Kompetenzen (%d Fliesstext), %3d Lernziele, %4d IDs, "
              "Lernbereiche %d / Wahl %d" % (fid, st, kp, ft, lz, n, pf, wa))
    # Stufen im Detail: auf welche Schreibweise der Quelle sie zurueckgehen und
    # wie viel Inhalt darauf entfaellt (dient der Pruefung der Quellen).
    print("\nStufen je Fach (Quelle -> id, Kompetenzen/Lernbereiche/Lernziele):")
    for fach_id in sorted(faecher):
        teile = []
        for s in _stufen[fach_id]:
            bereiche = [b for b in _lernbereiche[fach_id] if b["stufe"] == s["id"]]
            teile.append("%s->%s k%d/lb%d/lz%d/wahl%d/e%d(%d Z.)" % (
                s["quelle"], s["id"], s["kompetenzen"], len(bereiche),
                sum(len(b["lernziele"]) for b in bereiche),
                len([b for b in bereiche if b["wahl"]]),
                s["einleitung_absaetze"], s["einleitung_zeichen"]))
        print("%-45s %s" % (fach_id, " | ".join(teile)))
    # Kompakt und direkt für die Fächerkarte in index.html (FAECHER) übernehmbar.
    print("\nFAECHER-Kennzahlen je Fach:")
    for fach_id in sorted(faecher):
        werte = dict(faecher[fach_id])
        werte["stufen"] = [{k: s[k] for k in ("id", "titel", "klassen")}
                           for s in werte["stufen"]]
        print("%s %s" % (fach_id, json.dumps(werte, ensure_ascii=False, sort_keys=True)))
    if fehler:
        print("\nFehler:", file=sys.stderr)
        for zeile in fehler:
            print("  - " + zeile, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
