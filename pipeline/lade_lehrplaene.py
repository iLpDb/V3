#!/usr/bin/env python3
"""Lädt Lehrplanseiten aus dem Sächsischen Schulportal und legt sie als HTML ab.

Die Seiten sind serverseitig gerendert; ein einfacher GET auf
/lplandb/lehrplan/{ID} genügt. Anmeldung und JavaScript sind nur für die
fachspezifischen Materialien nötig, nicht für den Lehrplantext selbst.

Aufruf:
    python3 pipeline/lade_lehrplaene.py \\
        --manifest quellen/lehrplaene.json \\
        --ziel quellen/html \\
        --schulart Grundschule \\
        --pause 2

Die Quelldateien werden nicht ins Repository übernommen; vorgesehen ist ein
Cache-Verzeichnis (Standard: quellen/html, per .gitignore ausgeschlossen).
Bereits vorhandene Dateien werden ohne --force nicht erneut geladen.

Ausgabe: je Lehrplan {ID}.html sowie _index.json mit Status, Größe, SHA-256
und Zeitstempel für jeden Abruf.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASIS = "https://www.schulportal.sachsen.de/lplandb/lehrplan/"
KENNUNG = "iLpDb-Lehrplanimport/1.0 (+https://github.com/iLpDb/V3)"
MINDESTGROESSE = 20_000
# Muss im HTML vorkommen, sonst wurde eine Fehler- oder Hinweisseite geladen.
MERKMAL = "lplanpage"


WARTEZEITEN = (5, 15, 45)  # Sekunden vor dem 2., 3., 4. Versuch


def lade_seite(url: str, versuche: int = 3, zeitlimit: int = 60) -> tuple[bytes, str]:
    """Holt eine Seite mit Wiederholungen. Rückgabe: (Inhalt, Fehlermeldung)."""
    letzter_fehler = ""
    for versuch in range(1, versuche + 1):
        anfrage = urllib.request.Request(
            url,
            headers={
                "User-Agent": KENNUNG,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "de-DE,de;q=0.9",
            },
        )
        try:
            with urllib.request.urlopen(anfrage, timeout=zeitlimit) as antwort:
                if antwort.status != 200:
                    letzter_fehler = f"HTTP {antwort.status}"
                else:
                    return antwort.read(), ""
        except urllib.error.HTTPError as fehler:
            letzter_fehler = f"HTTP {fehler.code}"
            if fehler.code in {403, 404, 410}:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as fehler:
            letzter_fehler = f"Netzwerkfehler: {fehler}"
        if versuch < versuche:
            time.sleep(WARTEZEITEN[min(versuch - 1, len(WARTEZEITEN) - 1)])
    return b"", letzter_fehler or "unbekannter Fehler"


def lese_manifest(pfad: Path) -> list[dict]:
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    if isinstance(daten, dict):
        for schluessel in ("lehrplaene", "eintraege", "items"):
            if schluessel in daten:
                daten = daten[schluessel]
                break
    if not isinstance(daten, list):
        raise ValueError("Manifest muss eine Liste von Lehrplänen enthalten.")
    fehlend = [e for e in daten if not e.get("lehrplanId")]
    if fehlend:
        raise ValueError("Mindestens ein Eintrag hat keine lehrplanId.")
    return daten


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Lädt Lehrplanseiten des Schulportals Sachsen als HTML."
    )
    parser.add_argument("--manifest", required=True, type=Path, help="JSON mit Lehrplan-IDs")
    parser.add_argument("--ziel", default=Path("quellen/html"), type=Path, help="Zielverzeichnis")
    parser.add_argument("--pause", type=float, default=5.0, help="Pause zwischen Abrufen in Sekunden")
    parser.add_argument("--paket", type=int, default=10, help="Nach so vielen Abrufen eine längere Pause")
    parser.add_argument(
        "--pause-paket",
        type=float,
        default=60.0,
        help="Längere Pause nach jedem Paket in Sekunden",
    )
    parser.add_argument(
        "--wiederholungen",
        type=int,
        default=1,
        help="Wie oft fehlgeschlagene Seiten am Ende erneut versucht werden",
    )
    parser.add_argument(
        "--pause-wiederholung",
        type=float,
        default=45.0,
        help="Pause vor dem erneuten Versuch fehlgeschlagener Seiten",
    )
    parser.add_argument("--schulart", help="nur Lehrpläne dieser Schulart laden")
    parser.add_argument("--nur", nargs="*", help="nur diese Lehrplan-IDs laden")
    parser.add_argument("--max", type=int, help="höchstens so viele Seiten laden")
    parser.add_argument("--force", action="store_true", help="vorhandene Dateien überschreiben")
    parser.add_argument("--leise", action="store_true")
    args = parser.parse_args(argv)

    if not args.manifest.exists():
        print(f"Fehler: Manifest nicht gefunden: {args.manifest}", file=sys.stderr)
        return 1

    try:
        eintraege = lese_manifest(args.manifest)
    except (ValueError, json.JSONDecodeError) as fehler:
        print(f"Fehler im Manifest: {fehler}", file=sys.stderr)
        return 1

    if args.schulart:
        eintraege = [e for e in eintraege if (e.get("schulart") or "") == args.schulart]
    if args.nur:
        gewuenscht = {str(i) for i in args.nur}
        eintraege = [e for e in eintraege if str(e["lehrplanId"]) in gewuenscht]
    if args.max:
        eintraege = eintraege[: args.max]

    if not eintraege:
        print("Kein Eintrag entspricht der Auswahl.", file=sys.stderr)
        return 1

    args.ziel.mkdir(parents=True, exist_ok=True)
    index_pfad = args.ziel / "_index.json"
    index: dict[str, dict] = {}
    if index_pfad.exists():
        try:
            index = json.loads(index_pfad.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            index = {}

    ok, uebersprungen, fehler = 0, 0, []
    abrufe = 0

    def takt() -> None:
        """Nach jedem Paket eine längere Pause: die Drosselung des Portals greift
        nach einer Anzahl von Anfragen, nicht nach Zeit."""
        nonlocal abrufe
        if abrufe and args.paket > 0 and abrufe % args.paket == 0:
            print(f"  … Pause nach {args.paket} Abrufen: {args.pause_paket:.0f} s")
            time.sleep(max(0.0, args.pause_paket))
        else:
            time.sleep(max(0.0, args.pause) + random.uniform(0.0, 1.5))

    for nummer, eintrag in enumerate(eintraege, start=1):
        lehrplan_id = str(eintrag["lehrplanId"])
        zieldatei = args.ziel / f"{lehrplan_id}.html"

        if zieldatei.exists() and not args.force:
            uebersprungen += 1
            index.setdefault(lehrplan_id, {})["status"] = "vorhanden"
            if not args.leise:
                print(f"[{nummer}/{len(eintraege)}] {lehrplan_id}: vorhanden, übersprungen")
            continue

        url = BASIS + lehrplan_id
        inhalt, meldung = lade_seite(url)

        if inhalt and len(inhalt) < MINDESTGROESSE:
            meldung = f"Seite zu klein ({len(inhalt)} Bytes)"
            inhalt = b""
        if inhalt and MERKMAL not in inhalt.decode("utf-8", errors="replace"):
            meldung = "Seite enthält keine Lehrplanstruktur (lplanpage)"
            inhalt = b""

        if not inhalt:
            fehler.append((lehrplan_id, meldung))
            index[lehrplan_id] = {
                "status": "fehler",
                "meldung": meldung,
                "url": url,
                "zeit": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            if not args.leise:
                print(f"[{nummer}/{len(eintraege)}] {lehrplan_id}: FEHLER – {meldung}", file=sys.stderr)
            abrufe += 1
            takt()
            continue

        zieldatei.write_bytes(inhalt)
        ok += 1
        index[lehrplan_id] = {
            "status": "geladen",
            "bytes": len(inhalt),
            "sha256": hashlib.sha256(inhalt).hexdigest(),
            "url": url,
            "zeit": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fach": eintrag.get("fach"),
            "fachereich": eintrag.get("fachId"),
        }
        if not args.leise:
            print(f"[{nummer}/{len(eintraege)}] {lehrplan_id}: {len(inhalt)} Bytes")

        if nummer < len(eintraege):
            abrufe += 1
            takt()

    # Fehlgeschlagene Seiten am Ende erneut versuchen: das Portal sperrt
    # offenbar nach vielen raschen Abrufen zeitweise neue Verbindungen.
    for runde in range(args.wiederholungen):
        if not fehler:
            break
        offen = [eintrag for eintrag in eintraege if str(eintrag["lehrplanId"]) in {f[0] for f in fehler}]
        print(f"\nNachziehrunde {runde + 1}: {len(offen)} Seite(n), "
              f"{args.pause_wiederholung:.0f} s Pause zuvor")
        time.sleep(max(0.0, args.pause_wiederholung))
        noch_offen = []
        for eintrag in offen:
            lehrplan_id = str(eintrag["lehrplanId"])
            url = BASIS + lehrplan_id
            inhalt, meldung = lade_seite(url)
            if not inhalt or MERKMAL not in inhalt.decode("utf-8", errors="replace"):
                noch_offen.append((lehrplan_id, meldung or "keine Lehrplanstruktur"))
                continue
            (args.ziel / f"{lehrplan_id}.html").write_bytes(inhalt)
            ok += 1
            index[lehrplan_id] = {
                "status": "geladen",
                "bytes": len(inhalt),
                "sha256": hashlib.sha256(inhalt).hexdigest(),
                "url": url,
                "zeit": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "fach": eintrag.get("fach"),
                "fachereich": eintrag.get("fachId"),
            }
            print(f"  {lehrplan_id}: nachgeladen ({len(inhalt)} Bytes)")
            abrufe += 1
            takt()
        fehler = noch_offen

    index_pfad.write_text(
        json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    print()
    print(f"Geladen:      {ok}")
    print(f"Übersprungen: {uebersprungen}")
    print(f"Fehler:       {len(fehler)}")
    for lehrplan_id, meldung in fehler[:10]:
        print(f"  - {lehrplan_id}: {meldung}")
    if len(fehler) > 10:
        print(f"  … und {len(fehler) - 10} weitere")

    return 0 if not fehler else 1


if __name__ == "__main__":
    sys.exit(main())
