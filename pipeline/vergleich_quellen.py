#!/usr/bin/env python3
"""Vergleicht zwei Datenquellen desselben Lehrplans: HTML-Import und PDF-Extraktion.

Zweck: Prüfen, ob der Import aus dem Seitenquelltext (import_lehrplan_html.py)
nähere oder vollständigere Ergebnisse liefert als die bisherige Auswertung der
PDF-Fassung (data/quellen/*.json mit "abschnitte").

Es werden beide Schemata akzeptiert:

    HTML:  stufen[].lernbereiche[].lernziele[].unterziele[]  (je Knoten "ebene")
    PDF:   abschnitte[].lernbereiche[].lernziele[].unterziele[].unterziele[]

Aufruf:
    python3 pipeline/vergleich_quellen.py \\
        --html-json data/quellen/lp_gs_deutsch_2025_html.json \\
        --pdf-json  data/quellen/lp_gs_deutsch_2025_final.json \\
        --bereich "Sprechen und Zuhören"

Ausgabe: Markdown-Bericht auf stdout (optional mit --out als Datei).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

MAX_BEISPIELE = 8


# --------------------------------------------------------------------------
# Normalisierung und Einlesen
# --------------------------------------------------------------------------

def normalisiere(wert: str | None) -> str:
    if not wert:
        return ""
    wert = wert.replace("\u00ad", "").replace("\xa0", " ")
    wert = re.sub(r"[\s]+", " ", wert)
    return wert.strip()


def lade(pfad: Path) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8"))


def schema(daten: dict) -> str:
    if "stufen" in daten:
        return "html"
    if "abschnitte" in daten:
        return "pdf"
    raise ValueError("Unbekanntes Schema: weder 'stufen' (HTML) noch 'abschnitte' (PDF) vorhanden.")


# --------------------------------------------------------------------------
# Vereinheitlichung: jeder Knoten wird zu einem Eintrag mit Pfad
# --------------------------------------------------------------------------

def eintraege(daten: dict) -> list[dict]:
    if schema(daten) == "html":
        return _aus_html(daten)
    return _aus_pdf(daten)


def _pfad_prefix(stufe: str, bereich: str | None) -> list[str]:
    """Klassenstufe und Lernbereich gehören in den Pfad: identische Zieltexte
    kommen in mehreren Klassenstufen vor und dürfen nicht kollidieren."""
    return [stufe_kurz(stufe), bereich or ""]


def _knoten(text: str, ebene: int, stufe: str, bereich: str | None, pfad: list[str]) -> dict:
    neuer_pfad = pfad + [text]
    return {
        "stufe": stufe,
        "bereich": bereich,
        "ebene": ebene,
        "text": text,
        "pfad": tuple(neuer_pfad),
    }


def _aus_html(daten: dict) -> list[dict]:
    ergebnis: list[dict] = []
    for stufe in daten.get("stufen", []):
        for bereich in stufe.get("lernbereiche", []):
            for ziel in bereich.get("lernziele", []):
                ergebnis.extend(
                    _html_knoten(
                        ziel,
                        stufe.get("titel") or stufe.get("id"),
                        bereich.get("titel"),
                        _pfad_prefix(stufe.get("titel") or stufe.get("id"), bereich.get("titel")),
                    )
                )
    return ergebnis


def _html_knoten(knoten: dict, stufe: str, bereich: str | None, pfad: list[str]) -> list[dict]:
    text = normalisiere(knoten.get("titelVoll") or knoten.get("titel"))
    ebene = int(knoten.get("ebene") or len(pfad) - 1)
    ergebnis = [_knoten(text, ebene, stufe, bereich, pfad)]
    neuer_pfad = pfad + [text]
    for unter in knoten.get("unterziele", []):
        ergebnis.extend(_html_knoten(unter, stufe, bereich, neuer_pfad))
    return ergebnis


def _aus_pdf(daten: dict) -> list[dict]:
    ergebnis: list[dict] = []
    for abschnitt in daten.get("abschnitte", []):
        stufe = f"Klassenstufe {abschnitt.get('klassenstufe')}"
        for bereich in abschnitt.get("lernbereiche", []):
            for ziel in bereich.get("lernziele", []):
                ergebnis.extend(
                    _pdf_knoten(
                        ziel,
                        stufe,
                        bereich.get("titel"),
                        _pfad_prefix(stufe, bereich.get("titel")),
                    )
                )
    return ergebnis


def _pdf_knoten(knoten: dict, stufe: str, bereich: str | None, pfad: list[str]) -> list[dict]:
    text = normalisiere(knoten.get("text") or knoten.get("titel"))
    ebene = len(pfad) - 1
    ergebnis = [_knoten(text, ebene, stufe, bereich, pfad)]
    neuer_pfad = pfad + [text]
    for unter in knoten.get("unterziele", []):
        ergebnis.extend(_pdf_knoten(unter, stufe, bereich, neuer_pfad))
    return ergebnis


def stufe_kurz(titel: str) -> str:
    zahlen = re.findall(r"\d+", titel or "")
    return "/".join(zahlen) if zahlen else (titel or "?")


def filtere(liste: list[dict], bereich: str | None, stufe: str | None) -> list[dict]:
    ergebnis = liste
    if bereich:
        muster = re.compile(re.escape(bereich), re.IGNORECASE)
        ergebnis = [e for e in ergebnis if muster.search(e["bereich"] or "")]
    if stufe:
        muster = re.compile(re.escape(stufe), re.IGNORECASE)
        ergebnis = [e for e in ergebnis if muster.search(e["stufe"] or "")]
    return ergebnis


def zaehle_je_ebene(liste: list[dict]) -> Counter:
    return Counter(e["ebene"] for e in liste)


def eintraege_je_stufe_bereich(liste: list[dict]) -> dict[tuple[str, str], list[dict]]:
    gruppen: dict[tuple[str, str], list[dict]] = {}
    for eintrag in liste:
        schluessel = (stufe_kurz(eintrag["stufe"]), eintrag["bereich"] or "(ohne Lernbereich)")
        gruppen.setdefault(schluessel, []).append(eintrag)
    return gruppen


def aehnlichster(text: str, kandidaten: list[str]) -> tuple[float, str | None]:
    bester_wert, bester = 0.0, None
    for kandidat in kandidaten:
        wert = SequenceMatcher(None, text, kandidat).ratio()
        if wert > bester_wert:
            bester_wert, bester = wert, kandidat
    return bester_wert, bester


def bericht(html_daten: dict, pdf_daten: dict, html_pfad: Path, pdf_pfad: Path,
            bereich: str | None, stufe: str | None) -> str:
    html_liste = filtere(eintraege(html_daten), bereich, stufe)
    pdf_liste = filtere(eintraege(pdf_daten), bereich, stufe)

    zeilen: list[str] = []
    zeilen.append("# Vergleich der Quellen")
    zeilen.append("")
    zeilen.append(f"- HTML-Import: `{html_pfad}`")
    zeilen.append(f"- PDF-Extraktion: `{pdf_pfad}`")
    if bereich:
        zeilen.append(f"- Einschränkung Lernbereich: „{bereich}\"")
    if stufe:
        zeilen.append(f"- Einschränkung Klassenstufe: „{stufe}\"")
    zeilen.append("")

    if not html_liste or not pdf_liste:
        zeilen.append("**Kein Vergleich möglich:** eine der beiden Listen ist leer.")
        return "\n".join(zeilen)

    # Gesamtzahlen
    zeilen.append("## Anzahl der Einträge je Ebene")
    zeilen.append("")
    zeilen.append("| Ebene | HTML | PDF | Differenz |")
    zeilen.append("|---|---|---|---|")
    zaehler_html = zaehle_je_ebene(html_liste)
    zaehler_pdf = zaehle_je_ebene(pdf_liste)
    for ebene in sorted(set(zaehler_html) | set(zaehler_pdf)):
        zeilen.append(
            f"| {ebene} | {zaehler_html.get(ebene, 0)} | {zaehler_pdf.get(ebene, 0)} | "
            f"{zaehler_html.get(ebene, 0) - zaehler_pdf.get(ebene, 0):+d} |"
        )
    zeilen.append("")

    # Struktur: Pfadtreffer
    pfade_html = {e["pfad"] for e in html_liste}
    pfade_pdf = {e["pfad"] for e in pdf_liste}
    gemeinsam = pfade_html & pfade_pdf
    zeilen.append("## Strukturtreffer (identische Pfade über alle Ebenen)")
    zeilen.append("")
    zeilen.append(f"- Pfade in HTML: {len(pfade_html)}")
    zeilen.append(f"- Pfade in PDF: {len(pfade_pdf)}")
    zeilen.append(f"- in beiden Quellen: {len(gemeinsam)}")
    if pfade_html:
        zeilen.append(f"- Anteil der HTML-Pfade, die auch in der PDF-Fassung stehen: "
                      f"{len(gemeinsam) / len(pfade_html):.0%}")
    zeilen.append("")

    # Pro Klassenstufe und Lernbereich
    zeilen.append("## Einträge je Klassenstufe und Lernbereich")
    zeilen.append("")
    zeilen.append("| Klassenstufe | Lernbereich | HTML | PDF | beide Pfade |")
    zeilen.append("|---|---|---|---|---|")
    gruppen_html = eintraege_je_stufe_bereich(html_liste)
    gruppen_pdf = eintraege_je_stufe_bereich(pdf_liste)
    for schluessel in sorted(set(gruppen_html) | set(gruppen_pdf)):
        a = gruppen_html.get(schluessel, [])
        b = gruppen_pdf.get(schluessel, [])
        beide = len({e["pfad"] for e in a} & {e["pfad"] for e in b})
        zeilen.append(f"| {schluessel[0]} | {schluessel[1]} | {len(a)} | {len(b)} | {beide} |")
    zeilen.append("")

    # Textabgleich je Ebene
    zeilen.append("## Textabgleich je Ebene")
    zeilen.append("")
    for ebene in sorted(set(zaehler_html) | set(zaehler_pdf)):
        texte_html = Counter(e["text"] for e in html_liste if e["ebene"] == ebene and e["text"])
        texte_pdf = Counter(e["text"] for e in pdf_liste if e["ebene"] == ebene and e["text"])
        nur_html = list((texte_html - texte_pdf).elements())
        nur_pdf = list((texte_pdf - texte_html).elements())
        gleich = sum((texte_html & texte_pdf).values())
        zeilen.append(f"### Ebene {ebene}")
        zeilen.append("")
        zeilen.append(f"- wortgleich in beiden Quellen: {gleich}")
        zeilen.append(f"- nur im HTML: {len(nur_html)}")
        zeilen.append(f"- nur in der PDF-Fassung: {len(nur_pdf)}")
        if nur_html:
            zeilen.append("")
            zeilen.append("Nur im HTML (gegen PDF-Text abgeglichen):")
            for text in nur_html[:MAX_BEISPIELE]:
                wert, kandidat = aehnlichster(text, list(texte_pdf))
                if kandidat and wert >= 0.75:
                    zeilen.append(f"- „{text}\" ≈ „{kandidat}\" ({wert:.0%})")
                else:
                    zeilen.append(f"- „{text}\" — keine Entsprechung in der PDF-Fassung")
        if nur_pdf:
            zeilen.append("")
            zeilen.append("Nur in der PDF-Fassung:")
            for text in nur_pdf[:MAX_BEISPIELE]:
                wert, kandidat = aehnlichster(text, list(texte_html))
                if kandidat and wert >= 0.75:
                    zeilen.append(f"- „{text}\" ≈ „{kandidat}\" ({wert:.0%})")
                else:
                    zeilen.append(f"- „{text}\" — keine Entsprechung im HTML")
        if len(nur_html) > MAX_BEISPIELE or len(nur_pdf) > MAX_BEISPIELE:
            zeilen.append("")
            zeilen.append(f"(gekürzt auf je {MAX_BEISPIELE} Beispiele)")
        zeilen.append("")

    # Zusatzfelder, die es nur in der HTML-Quelle gibt
    html_inhalte = len(eintraege(html_daten))
    verweise = _zaehle_verweise(html_daten)
    inhaltsangaben = _zaehle_inhalte(html_daten)
    zeilen.append("## Zusatzangaben aus dem HTML (in der PDF-Fassung nicht enthalten)")
    zeilen.append("")
    zeilen.append(f"- Einträge insgesamt: {html_inhalte}")
    zeilen.append(f"- Lernziel-Knoten mit Inhaltsspalte (td.lzb): {inhaltsangaben}")
    zeilen.append(f"- Verweise (Kompetenz- und Lehrplanverweise): {verweise}")
    zeilen.append("")
    zeilen.append("Hinweis: Materialangaben sind im HTML nur als Platzhalter vorhanden "
                  "(Laden erst nach Anmeldung im Schulportal) und werden deshalb nicht gezählt.")
    zeilen.append("")

    return "\n".join(zeilen)


def _ziele_aus(daten: dict):
    """Liefert alle Lernziel-Knoten beider Schemata (HTML und Quellschema)."""
    if "abschnitte" in daten:
        for abschnitt in daten.get("abschnitte") or []:
            for bereich in abschnitt.get("lernbereiche") or []:
                for ziel in bereich.get("lernziele") or []:
                    yield ziel
                    yield from _unterziele_aus(ziel)
    else:
        for stufe in daten.get("stufen") or []:
            for bereich in stufe.get("lernbereiche") or []:
                for ziel in bereich.get("lernziele") or []:
                    yield ziel
                    yield from _unterziele_aus(ziel)


def _unterziele_aus(knoten: dict):
    for unter in knoten.get("unterziele") or []:
        yield unter
        yield from _unterziele_aus(unter)


def _zaehle_verweise(daten: dict) -> int:
    summe = 0
    for ziel in _ziele_aus(daten):
        verweise = ziel.get("verweise") or []
        if isinstance(verweise, list):
            summe += len(verweise)
    return summe


def _zaehle_inhalte(daten: dict) -> int:
    summe = 0
    for ziel in _ziele_aus(daten):
        if ziel.get("inhalt") or ziel.get("empfehlungen"):
            summe += 1
    return summe


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vergleicht HTML-Import und PDF-Extraktion eines Lehrplans.")
    parser.add_argument("--html-json", required=True, type=Path, help="JSON aus import_lehrplan_html.py")
    parser.add_argument("--pdf-json", required=True, type=Path, help="bestehende Quelldatei aus data/quellen/")
    parser.add_argument("--out", type=Path, help="Bericht als Markdown-Datei speichern")
    parser.add_argument("--bereich", help="nur Lernbereiche, deren Titel diesen Text enthält")
    parser.add_argument("--stufe", help="nur Klassenstufen, deren Titel diesen Text enthält")
    args = parser.parse_args(argv)

    for pfad in (args.html_json, args.pdf_json):
        if not pfad.exists():
            print(f"Fehler: Datei nicht gefunden: {pfad}", file=sys.stderr)
            return 1

    html_daten = lade(args.html_json)
    pdf_daten = lade(args.pdf_json)

    try:
        text = bericht(html_daten, pdf_daten, args.html_json, args.pdf_json, args.bereich, args.stufe)
    except ValueError as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1

    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
