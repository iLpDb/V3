#!/usr/bin/env python3
"""Führt die Kette für alle Lehrpläne aus: HTML -> Import -> Quellschema.

Liest das Manifest, nimmt je Lehrplan die geladene HTML-Datei
(lade_lehrplaene.py), importiert sie (import_lehrplan_html.py) und schreibt das
Ergebnis im Schema von data/quellen/*.json, das build_lehrplaene.py erwartet.

Aufruf:
    python3 pipeline/importiere_lehrplaene.py \\
        --manifest quellen/lehrplaene.json \\
        --html-dir quellen/html \\
        --quellen-dir data/quellen \\
        --schulart Grundschule

Die erzeugten Dateien heißen {fachId}.json. Fehlt eine HTML-Datei, wird der
Lehrplan übersprungen und am Ende aufgelistet; der Lauf bricht dann mit
Rückgabewert 1 ab, damit ein unvollständiger Stand im Workflow auffällt.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import html_zu_quelle  # noqa: E402
import import_lehrplan_html  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Importiert alle verfügbaren Lehrplanseiten und schreibt das Quellschema."
    )
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--html-dir", default=Path("quellen/html"), type=Path)
    parser.add_argument("--quellen-dir", default=Path("data/quellen"), type=Path)
    parser.add_argument("--schulart", help="nur diese Schulart verarbeiten")
    parser.add_argument("--nur", nargs="*", help="nur diese Lehrplan-IDs verarbeiten")
    parser.add_argument(
        "--operator-getrennt",
        action="store_true",
        help="Operator aus dem Zieltext lösen (siehe html_zu_quelle.py)",
    )
    parser.add_argument("--leise", action="store_true")
    args = parser.parse_args(argv)

    if not args.manifest.exists():
        print(f"Fehler: Manifest nicht gefunden: {args.manifest}", file=sys.stderr)
        return 1

    daten = json.loads(args.manifest.read_text(encoding="utf-8"))
    eintraege = daten.get("lehrplaene") if isinstance(daten, dict) else daten
    if not isinstance(eintraege, list):
        print("Fehler: Manifest enthält keine Liste von Lehrplänen.", file=sys.stderr)
        return 1

    if args.schulart:
        eintraege = [e for e in eintraege if (e.get("schulart") or "") == args.schulart]
    if args.nur:
        gewuenscht = {str(i) for i in args.nur}
        eintraege = [e for e in eintraege if str(e.get("lehrplanId")) in gewuenscht]

    args.quellen_dir.mkdir(parents=True, exist_ok=True)

    verarbeitet, fehlende, fehler = [], [], []

    for eintrag in eintraege:
        lehrplan_id = str(eintrag["lehrplanId"])
        fach_id = eintrag.get("fachId") or import_lehrplan_html.re.sub(
            r"[^a-z0-9]+", "-", (eintrag.get("fach") or lehrplan_id).lower()
        ).strip("-")
        html_pfad = args.html_dir / f"{lehrplan_id}.html"

        if not html_pfad.exists():
            fehlende.append(lehrplan_id)
            continue

        meta = {
            "fachId": fach_id,
            "fach": eintrag.get("fach"),
            "schulart": eintrag.get("schulart"),
            "lehrplanId": lehrplan_id,
            "stand": eintrag.get("fassung"),
        }
        try:
            zwischenstand = import_lehrplan_html.importiere(html_pfad, meta)
            quelle = html_zu_quelle.konvertiere(zwischenstand, args.operator_getrennt)
            zieldatei = args.quellen_dir / f"{fach_id}.json"
            zieldatei.write_text(
                json.dumps(quelle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        except Exception as fehler:  # noqa: BLE001 - je Lehrplan weiterarbeiten
            fehler.append((lehrplan_id, f"{type(fehler).__name__}: {fehler}"))
            continue

        zaehler = html_zu_quelle.zaehle(quelle)
        verarbeitet.append((lehrplan_id, fach_id, zaehler, len(zwischenstand["warnungen"])))
        if not args.leise:
            print(
                f"{lehrplan_id} -> {zieldatei.name}: "
                f"{len(quelle['abschnitte'])} Stufen, "
                f"{zaehler['lernbereiche']} Lernbereiche, "
                f"{zaehler['lernziele']}/{zaehler['unterziele']}/{zaehler['unterunterziele']} Ziele"
                + (f", {len(zwischenstand['warnungen'])} Hinweise" if zwischenstand["warnungen"] else "")
            )

    print()
    print(f"Verarbeitet: {len(verarbeitet)}")
    if fehlende:
        print(f"Ohne HTML-Datei übersprungen: {len(fehlende)} ({', '.join(fehlende[:10])}"
              + (" …)" if len(fehlende) > 10 else ")"))
    if fehler:
        print(f"Fehler: {len(fehler)}")
        for lehrplan_id, meldung in fehler[:10]:
            print(f"  - {lehrplan_id}: {meldung}")

    return 0 if not fehler and not fehlende else 1


if __name__ == "__main__":
    sys.exit(main())
