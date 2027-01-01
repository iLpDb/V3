#!/usr/bin/env python3
"""Importiert einen sächsischen Lehrplan aus dem gespeicherten HTML des Schulportals.

Quelle: https://www.schulportal.sachsen.de/lplandb/lehrplan/{ID}
Gelesen wird eine im Browser gespeicherte Seite ("Seitenquelltext anzeigen",
dann "Nur HTML" speichern). Das Skript übernimmt die Hierarchie, die das Markup
vorgibt:

    Klassenstufe (div.lplanpage[data-ci])
      -> Kompetenzbereiche (div.absatz.text im Abschnitt "Ziele")
      -> Lernbereich (div.lernbereich[data-ci])
           -> Lernziel   (tr.lze1)  -> Unterziel (tr.lze2) -> Unter-Unterziel (tr.lze3)

Die Ebenen stehen als CSS-Klasse am <tr>, nicht als eigenes Element. Text steht
in td.lz (Ziel) und td.lzb (Inhalte/Hinweise); Verweise stecken in div.vlBlock
(a.vuefz = Kompetenzverweis, a.vlb = Verweis auf anderen Lehrplan).

Aufruf:
    python3 pipeline/import_lehrplan_html.py \\
        --html quellen/lehrplan_908.html \\
        --fach-id deutsch-gs --fach Deutsch --schulart Grundschule \\
        --lehrplan-id 908 \\
        --out data/quellen/lp_gs_deutsch_2025_html.json

Optionale Angaben: --stand (z. B. "2025/2026"), --stufe-map (JSON-Datei, die
Klassenstufen-Titel auf App-IDs abbildet), --leise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

LEERE_ELEMENTE = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}

# Klasse am <tr>: lze1, lze2, lze3 ... (Lernziel-Ebene)
EBENEN_KLASSE = re.compile(r"^lze([1-9])$")
STUFE_MUSTER = re.compile(r"^Klassenstufen?\b", re.IGNORECASE)
LERNBEREICH_MUSTER = re.compile(r"^Lernbereich\s*(\d+)?\s*:?\s*(.*)$", re.IGNORECASE)

MATERIAL_HINWEIS = (
    "externMaterial-Platzhalter; Inhalte werden erst nach Anmeldung im "
    "Schulportal per JavaScript geladen und sind im HTML nicht enthalten"
)


# --------------------------------------------------------------------------
# Kleiner DOM-Baum
# --------------------------------------------------------------------------

class Knoten:
    """Elementknoten mit Attributen und Kindern (Texte sind str)."""

    __slots__ = ("tag", "attrs", "kinder", "eltern")

    def __init__(self, tag: str, attrs=None, eltern: "Knoten | None" = None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.kinder: list = []
        self.eltern = eltern

    @property
    def klassen(self) -> tuple[str, ...]:
        return tuple((self.attrs.get("class") or "").split())

    def hat_klasse(self, name: str) -> bool:
        return name in self.klassen

    def kind_knoten(self, tag: str | None = None, klasse: str | None = None) -> list["Knoten"]:
        """Nur direkte Kindelemente."""
        return [
            k for k in self.kinder
            if isinstance(k, Knoten)
            and (tag is None or k.tag == tag)
            and (klasse is None or k.hat_klasse(klasse))
        ]

    def finde_alle(self, tag: str | None = None, klasse: str | None = None) -> list["Knoten"]:
        """Alle Nachfahren in Dokumentreihenfolge."""
        treffer: list[Knoten] = []
        for kind in self.kinder:
            if not isinstance(kind, Knoten):
                continue
            if (tag is None or kind.tag == tag) and (klasse is None or kind.hat_klasse(klasse)):
                treffer.append(kind)
            treffer.extend(kind.finde_alle(tag, klasse))
        return treffer

    def finde_erste(self, tag: str | None = None, klasse: str | None = None) -> "Knoten | None":
        for kind in self.kinder:
            if not isinstance(kind, Knoten):
                continue
            if (tag is None or kind.tag == tag) and (klasse is None or kind.hat_klasse(klasse)):
                return kind
            treffer = kind.finde_erste(tag, klasse)
            if treffer is not None:
                return treffer
        return None


class HtmlBaum(HTMLParser):
    """Fehlertoleranter Parser: unbekannte und unvollständige Tags sind erlaubt."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.wurzel = Knoten("#document")
        self._stapel = [self.wurzel]

    def handle_starttag(self, tag, attrs):
        knoten = Knoten(tag, attrs, self._stapel[-1])
        self._stapel[-1].kinder.append(knoten)
        if tag not in LEERE_ELEMENTE:
            self._stapel.append(knoten)

    def handle_startendtag(self, tag, attrs):
        knoten = Knoten(tag, attrs, self._stapel[-1])
        self._stapel[-1].kinder.append(knoten)

    def handle_endtag(self, tag):
        for i in range(len(self._stapel) - 1, 0, -1):
            if self._stapel[i].tag == tag:
                del self._stapel[i:]
                return
        # Kein passendes offenes Element (z. B. abgeschnittener Ausschnitt): ignorieren.

    def handle_data(self, data):
        self._stapel[-1].kinder.append(data)


# --------------------------------------------------------------------------
# Textgewinnung
# --------------------------------------------------------------------------

def normalisiere_text(wert: str) -> str:
    wert = wert.replace("\u00ad", "")   # weiches Trennzeichen
    wert = wert.replace("\xa0", " ")    # geschütztes Leerzeichen
    wert = re.sub(r"[\s]+", " ", wert)
    return wert.strip()


def _mathe_text(knoten: Knoten) -> str:
    teile = []
    for kind in knoten.kinder:
        if isinstance(kind, str):
            teile.append(kind)
        else:
            teile.append(_mathe_text(kind))
    return "".join(teile)


def _serialisiere(knoten: Knoten) -> str:
    attrs = "".join(f' {name}="{wert}"' for name, wert in knoten.attrs.items() if wert is not None)
    innen = "".join(
        kind if isinstance(kind, str) else _serialisiere(kind) for kind in knoten.kinder
    )
    return f"<{knoten.tag}{attrs}>{innen}</{knoten.tag}>"


STANDARD_AUSLASSEN = ("externMaterial",)


def _text_rekursiv(
    knoten: Knoten,
    teile: list[str],
    mathematik: list[str],
    auslassen: tuple[str, ...] = STANDARD_AUSLASSEN,
) -> None:
    for kind in knoten.kinder:
        if isinstance(kind, str):
            teile.append(kind)
            continue
        if kind.tag in {"script", "style"}:
            continue
        if any(kind.hat_klasse(name) for name in auslassen):
            continue
        if kind.tag == "math":
            teile.append(_mathe_text(kind))
            mathematik.append(re.sub(r"\s+", " ", _serialisiere(kind)).strip())
            continue
        _text_rekursiv(kind, teile, mathematik, auslassen)


def text_und_mathe(
    knoten: Knoten | None, auslassen: tuple[str, ...] = STANDARD_AUSLASSEN
) -> tuple[str, list[str]]:
    """Text ohne Materialplatzhalter und ohne ausgelassene Blöcke.

    MathML wird als Klartext übernommen und zusätzlich roh mitgeliefert.
    """
    if knoten is None:
        return "", []
    teile: list[str] = []
    mathematik: list[str] = []
    _text_rekursiv(knoten, teile, mathematik, auslassen)
    return normalisiere_text("".join(teile)), mathematik


# --------------------------------------------------------------------------
# Extraktion
# --------------------------------------------------------------------------

def stufen_id(titel: str) -> str:
    zahlen = re.findall(r"\d+", titel)
    if not zahlen:
        return re.sub(r"[^a-z0-9]+", "-", titel.lower()).strip("-")
    return "-".join(zahlen)


def _ist_ausschliesslich(knoten: Knoten, innen: Knoten) -> bool:
    """True, wenn innen den gesamten Text von knoten enthält."""
    aussen_text, _ = text_und_mathe(knoten)
    innen_text, _ = text_und_mathe(innen)
    return bool(innen_text) and aussen_text == innen_text


def extrahiere_kompetenzen(absatz: Knoten, warnungen: list[str]) -> list[dict]:
    ergebnisse: list[dict] = []
    aktuell: dict | None = None

    def neu() -> dict:
        eintrag = {"kompetenzbereich": None, "einleitung": None, "punkte": [], "weitereTexte": []}
        ergebnisse.append(eintrag)
        return eintrag

    for kind in absatz.kinder:
        if not isinstance(kind, Knoten):
            continue
        if kind.tag == "p":
            inhalt, _ = text_und_mathe(kind)
            if not inhalt:
                continue
            starke = kind.kind_knoten("strong") + kind.kind_knoten("b")
            if starke and _ist_ausschliesslich(kind, starke[0]):
                aktuell = neu()
                aktuell["kompetenzbereich"] = inhalt
            elif aktuell is None:
                aktuell = neu()
                aktuell["einleitung"] = inhalt
            elif aktuell["einleitung"] is None and not aktuell["punkte"]:
                aktuell["einleitung"] = inhalt
            elif not aktuell["kompetenzbereich"]:
                # Fliesstext ohne Zwischenueberschrift: jeder Absatz ist ein
                # eigener Eintrag (wird unten zu je einer Kompetenzkachel).
                aktuell = neu()
                aktuell["einleitung"] = inhalt
            else:
                aktuell["weitereTexte"].append(inhalt)
        elif kind.tag in {"ul", "ol"}:
            if aktuell is None:
                aktuell = neu()
            for li in kind.finde_alle("li"):
                punkt, _ = text_und_mathe(li)
                if punkt:
                    aktuell["punkte"].append(punkt)
        elif kind.tag == "table":
            warnungen.append("Kompetenzabschnitt enthält eine Tabelle; Inhalt nicht übernommen.")
            continue

    gehaltvoll = [e for e in ergebnisse if e["kompetenzbereich"] or e["punkte"]]
    if gehaltvoll:
        return gehaltvoll
    # Kompetenzbeschreibungen ohne Zwischenueberschriften (z. B. Kunst, Musik,
    # Werken): die Absaetze selbst sind die Kompetenzen.
    return [e for e in ergebnisse if e["einleitung"]]


def extrahiere_verweise(zelle: Knoten) -> list[dict]:
    verweise: list[dict] = []
    for block in zelle.finde_alle("div", "vlBlock"):
        pfeil_knoten = block.finde_erste("div", "pfeilblue")
        pfeil, _ = text_und_mathe(pfeil_knoten)
        link = block.finde_erste("a")
        if link is None:
            continue
        ziel = link.attrs.get("href") or ""
        klassen = link.klassen
        if "vuefz" in klassen:
            typ = "kompetenz"
        elif "vlb" in klassen:
            typ = "lehrplan"
        else:
            typ = "sonstiges"
        bezeichnung, _ = text_und_mathe(link)
        eintrag = {"typ": typ, "symbol": pfeil or None, "bezeichnung": bezeichnung, "ziel": ziel}
        if typ == "lehrplan":
            parameter = parse_qs(urlparse(ziel).query)
            if "refLehrplanId" in parameter:
                eintrag["refLehrplanId"] = parameter["refLehrplanId"][0]
            if "refLehrplanItemId" in parameter:
                eintrag["refLehrplanItemId"] = parameter["refLehrplanItemId"][0]
            if "refBezeichnung" in parameter:
                eintrag["refBezeichnung"] = normalisiere_text(
                    unquote(parameter["refBezeichnung"][0]).replace("+", " ")
                )
        verweise.append(eintrag)
    return verweise


def ziel_text(zelle: Knoten, ebene: int) -> tuple[str | None, str, list[str]]:
    """Zerlegt td.lz in Operator (nur Ebene 1, führendes <strong>) und Zieltext."""
    absaetze = zelle.kind_knoten("p")
    mathematik: list[str] = []
    if not absaetze:
        text, mathe = text_und_mathe(zelle)
        return None, text, mathe

    operator: str | None = None
    teile: list[str] = []
    for i, absatz in enumerate(absaetze):
        inhalt, mathe = text_und_mathe(absatz)
        mathematik.extend(mathe)
        if ebene == 1 and i == 0 and inhalt:
            starke = absatz.kind_knoten("strong") + absatz.kind_knoten("b")
            if starke:
                operator_text, _ = text_und_mathe(starke[0])
                if (
                    operator_text
                    and inhalt.startswith(operator_text)
                    and len(operator_text) < len(inhalt)
                ):
                    operator = operator_text
                    inhalt = normalisiere_text(inhalt[len(operator_text):])
        if inhalt:
            teile.append(inhalt)
    return operator, " ".join(teile), mathematik


def baue_lernziel(zeile: Knoten, ebene: int, warnungen: list[str]) -> dict:
    ziel_zelle = zeile.finde_erste("td", "lz")
    inhalt_zelle = zeile.finde_erste("td", "lzb")
    quell_id = zeile.attrs.get("id") or None

    operator, titel, mathematik = ziel_text(ziel_zelle, ebene) if ziel_zelle is not None else (None, "", [])
    if not titel:
        warnungen.append(f"Zeile {quell_id or '?'} (Ebene {ebene}) hat keinen Zieltext.")

    inhalte: list[str] = []
    if inhalt_zelle is not None:
        for absatz in inhalt_zelle.kind_knoten("p"):
            text, mathe = text_und_mathe(absatz)
            mathematik.extend(mathe)
            if text:
                inhalte.append(text)
        rest, mathe = text_und_mathe(inhalt_zelle, ("externMaterial", "vlBlock"))
        if rest and not inhalte:
            inhalte.append(rest)

    material = None
    if inhalt_zelle is not None and inhalt_zelle.finde_erste("div", "externMaterial"):
        material = {"platzhalter": True, "status": "unbekannt", "hinweis": MATERIAL_HINWEIS}

    return {
        "ebene": ebene,
        "quellId": quell_id,
        "operator": operator,
        "titel": titel,
        "titelVoll": normalisiere_text(f"{operator} {titel}") if operator else titel,
        "inhalt": inhalte,
        "verweise": extrahiere_verweise(inhalt_zelle) if inhalt_zelle is not None else [],
        "mathematik": mathematik,
        "material": material,
        "unterziele": [],
    }


def extrahiere_zeilen(tabelle: Knoten, warnungen: list[str]) -> list[dict]:
    """Baut aus der Zeilenfolge die Hierarchie. Die Ebene steht als Klasse am <tr>,
    die Zuordnung ergibt sich aus der Reihenfolge (Stack), nicht aus Verschachtelung."""
    wurzel: list[dict] = []
    stapel: list[dict] = []

    for zeile in tabelle.finde_alle("tr"):
        ebene = None
        for klasse in zeile.klassen:
            treffer = EBENEN_KLASSE.match(klasse)
            if treffer:
                ebene = int(treffer.group(1))
                break
        if ebene is None:
            if zeile.finde_erste("td", "lz") is not None:
                warnungen.append(
                    f"Zeile {zeile.attrs.get('id') or '?'}: keine lzeN-Klasse, übersprungen."
                )
            continue

        knoten = baue_lernziel(zeile, ebene, warnungen)
        if stapel and ebene - stapel[-1]["ebene"] > 1:
            warnungen.append(
                f"Zeile {knoten['quellId'] or '?'}: Sprung von Ebene "
                f"{stapel[-1]['ebene']} auf {ebene}."
            )
        while stapel and stapel[-1]["ebene"] >= ebene:
            stapel.pop()
        if stapel:
            stapel[-1]["unterziele"].append(knoten)
        else:
            if ebene != 1:
                warnungen.append(
                    f"Zeile {knoten['quellId'] or '?'}: Ebene {ebene} ohne übergeordnete Zeile."
                )
            wurzel.append(knoten)
        stapel.append(knoten)

    return wurzel


def extrahiere_lernbereich(element: Knoten, warnungen: list[str]) -> dict:
    kennung = (element.attrs.get("data-ci") or "").strip()
    nummer: int | None = None
    titel = ""

    treffer = LERNBEREICH_MUSTER.match(kennung)
    if treffer:
        if treffer.group(1):
            nummer = int(treffer.group(1))
        titel = normalisiere_text(treffer.group(2))
    elif kennung:
        titel = kennung

    if not titel:
        ueberschrift = element.finde_erste("h3") or element.finde_erste("h4")
        titel, _ = text_und_mathe(ueberschrift)
        warnungen.append(
            f"Lernbereich {element.attrs.get('id') or '?'}: kein data-ci, Titel aus Überschrift."
        )

    lernziele: list[dict] = []
    for tabelle in element.finde_alle("table", "lbinhalte"):
        lernziele.extend(extrahiere_zeilen(tabelle, warnungen))
    if not lernziele:
        warnungen.append(f"Lernbereich '{titel}': keine Tabelle mit Lernzielen gefunden.")

    return {
        "nummer": nummer,
        "titel": titel or None,
        "quellId": element.attrs.get("id") or None,
        "lernziele": lernziele,
    }


def _gruppe_von(element: Knoten, stufe: Knoten) -> str | None:
    """Nächstgelegener lplanpage-Abschnitt zwischen Lernbereich und Klassenstufe."""
    eltern = element.eltern
    while eltern is not None and eltern is not stufe:
        if eltern.hat_klasse("lplanpage"):
            kennung = (eltern.attrs.get("data-ci") or "").strip()
            if kennung:
                return kennung
        eltern = eltern.eltern
    return None


def extrahiere_stufe(element: Knoten, kennung: str, warnungen: list[str]) -> dict:
    stufe = {
        "titel": kennung,
        "id": stufen_id(kennung),
        "kompetenzen": [],
        "lernbereiche": [],
        "weitereAbschnitte": [],
    }

    for absatz in element.finde_alle("div", "absatz"):
        stufe["kompetenzen"].extend(extrahiere_kompetenzen(absatz, warnungen))

    for bereich in element.finde_alle("div", "lernbereich"):
        eintrag = extrahiere_lernbereich(bereich, warnungen)
        eintrag["gruppe"] = _gruppe_von(bereich, element)
        stufe["lernbereiche"].append(eintrag)

    for unter in element.finde_alle("div", "lplanpage"):
        unter_kennung = (unter.attrs.get("data-ci") or "").strip()
        if unter_kennung and not STUFE_MUSTER.match(unter_kennung):
            stufe["weitereAbschnitte"].append(unter_kennung)

    return stufe


def zaehle(ziele: list[dict], zaehler: dict[int, int]) -> None:
    for ziel in ziele:
        ebene = ziel["ebene"]
        zaehler[ebene] = zaehler.get(ebene, 0) + 1
        zaehle(ziel["unterziele"], zaehler)


def struktur_ebenen(element: Knoten) -> list[str]:
    """Abschnitte der obersten Ebene (data-ci), in Dokumentreihenfolge."""
    titel: list[str] = []
    for abschnitt in element.finde_alle("div", "lplanpage"):
        eltern = abschnitt.eltern
        verschachtelt = False
        while eltern is not None:
            if getattr(eltern, "hat_klasse", None) and eltern.hat_klasse("lplanpage"):
                verschachtelt = True
                break
            eltern = eltern.eltern
        if verschachtelt:
            continue
        kennung = (abschnitt.attrs.get("data-ci") or "").strip()
        if kennung:
            titel.append(kennung)
    return titel


# --------------------------------------------------------------------------
# Hauptlauf
# --------------------------------------------------------------------------

def importiere(html_pfad: Path, meta: dict, stufe_map: dict[str, str] | None = None) -> dict:
    warnungen: list[str] = []
    roh = html_pfad.read_text(encoding="utf-8", errors="replace")
    if "<html" not in roh[:2000].lower():
        warnungen.append(
            "Datei beginnt nicht mit einem vollständigen HTML-Dokument "
            "(Ausschnitt?). Der Import läuft weiter, kann aber unvollständig sein."
        )

    parser = HtmlBaum()
    parser.feed(roh)
    parser.close()

    stufen: list[dict] = []
    for element in parser.wurzel.finde_alle("div", "lplanpage"):
        kennung = (element.attrs.get("data-ci") or "").strip()
        if not STUFE_MUSTER.match(kennung):
            continue
        stufe = extrahiere_stufe(element, kennung, warnungen)
        if stufe_map and kennung in stufe_map:
            stufe["id"] = stufe_map[kennung]
        stufen.append(stufe)

    if not stufen:
        warnungen.append(
            "Keine Klassenstufe gefunden. Fehlt der Abschnitt mit data-ci=\"Klassenstufen …\"?"
        )

    zaehler: dict[int, int] = {}
    for stufe in stufen:
        for bereich in stufe["lernbereiche"]:
            zaehle(bereich["lernziele"], zaehler)

    ergebnis = {
        "quelldatei": html_pfad.name,
        "schulart": meta.get("schulart"),
        "fach": meta.get("fach"),
        "fachId": meta.get("fachId"),
        "lehrplanId": meta.get("lehrplanId"),
        "stand": meta.get("stand"),
        "url": f"https://www.schulportal.sachsen.de/lplandb/lehrplan/{meta.get('lehrplanId')}",
        "quelle": {
            "art": "html",
            "hinweis": "Aus dem Seitenquelltext des Schulportals importiert.",
        },
        "seitenstruktur": struktur_ebenen(parser.wurzel),
        "stufen": stufen,
        "statistik": {
            "klassenstufen": len(stufen),
            "kompetenzbereiche": sum(len(s["kompetenzen"]) for s in stufen),
            "lernbereiche": sum(len(s["lernbereiche"]) for s in stufen),
            "lernzieleJeEbene": {f"ebene{ebene}": anzahl for ebene, anzahl in sorted(zaehler.items())},
            "verweise": sum(
                1
                for s in stufen
                for b in s["lernbereiche"]
                for v in _alle_verweise(b["lernziele"])
            ),
        },
        "warnungen": warnungen,
    }
    return ergebnis


def _alle_verweise(ziele: list[dict]):
    for ziel in ziele:
        yield from ziel["verweise"]
        yield from _alle_verweise(ziel["unterziele"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Importiert einen Lehrplan aus dem gespeicherten HTML des Schulportals Sachsen."
    )
    parser.add_argument("--html", required=True, type=Path, help="Gespeicherte HTML-Datei der Lehrplanseite")
    parser.add_argument("--out", required=True, type=Path, help="Ziel-JSON")
    parser.add_argument("--fach-id", help="App-interne Fach-ID, z. B. deutsch-gs")
    parser.add_argument("--fach", help="Fachname laut Landesliste, z. B. Deutsch")
    parser.add_argument("--schulart", help="z. B. Grundschule")
    parser.add_argument("--lehrplan-id", help="ID aus der Landesliste, z. B. 908")
    parser.add_argument("--stand", help="Fassung laut Landesliste, z. B. 2025/2026")
    parser.add_argument(
        "--stufe-map",
        type=Path,
        help='JSON-Datei mit Zuordnung Klassenstufen-Titel -> App-ID, z. B. {"Klassenstufe 3": "3"}',
    )
    parser.add_argument("--leise", action="store_true", help="Keine Zusammenfassung ausgeben")
    args = parser.parse_args(argv)

    if not args.html.exists():
        print(f"Fehler: HTML-Datei nicht gefunden: {args.html}", file=sys.stderr)
        return 1

    stufe_map = None
    if args.stufe_map:
        stufe_map = json.loads(args.stufe_map.read_text(encoding="utf-8"))

    meta = {
        "fachId": args.fach_id,
        "fach": args.fach,
        "schulart": args.schulart,
        "lehrplanId": args.lehrplan_id,
        "stand": args.stand,
    }
    ergebnis = importiere(args.html, meta, stufe_map)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    if not args.leise:
        statistik = ergebnis["statistik"]
        print(f"Quelle:        {args.html}")
        print(f"Ziel:          {args.out}")
        print(f"Klassenstufen: {statistik['klassenstufen']}")
        print(f"Kompetenzen:   {statistik['kompetenzbereiche']}")
        print(f"Lernbereiche:  {statistik['lernbereiche']}")
        print(f"Lernziele:     {statistik['lernzieleJeEbene']}")
        print(f"Verweise:      {statistik['verweise']}")
        if ergebnis["warnungen"]:
            print(f"Hinweise ({len(ergebnis['warnungen'])}):")
            for warnung in ergebnis["warnungen"][:15]:
                print(f"  - {warnung}")
            if len(ergebnis["warnungen"]) > 15:
                print(f"  … und {len(ergebnis['warnungen']) - 15} weitere")

    return 0


if __name__ == "__main__":
    sys.exit(main())
