# Interaktives Curriculum V3
https://ilpDb.github.io/V3/

Statische Web-App (eine `index.html`, Hash-Routing `#/...`, kein Build-Schritt) für sächsische Lehrpläne.
Fachliche Grundlage: Landesliste der Lehrpläne 2026, Original-Lehrpläne unter
https://www.schulportal.sachsen.de/lplandb (Direktlink: `https://www.schulportal.sachsen.de/lplandb/lehrplan/{ID}`).

## Struktur

| Pfad | Inhalt |
| --- | --- |
| `index.html` | Frontend (Layout, Routing, Ansichten) |
| `data/quellen/` | Quelldaten (JSON), unverändert übernommen |
| `pipeline/build_lehrplaene.py` | Wandelt die Quelldaten in das App-Modell um |
| `data/<fachId>.js` | Lehrplandaten je Fach, **generiert** (`window.CURRI_DATA`) |
| `data/index.js` | ID-Index für Deep-Links, **generiert** (`window.CURRI_ID_INDEX`) |
| `data/selbsttest/<fachId>.js` | Selbsttests je Fach (optional, `window.CURRI_SELBSTTEST`) |

Die App lädt Fachdaten erst bei Bedarf nach. Dateien mit `.js`-Endung werden über `<script>`-Tags geladen,
damit die App auch ohne Server funktioniert.

## Lehrplandaten erzeugen

Aus dem Repository-Wurzelverzeichnis:

```
python3 pipeline/build_lehrplaene.py
```

Das Skript erzeugt `data/<fachId>.js` und `data/index.js` neu. Diese Dateien nicht von Hand bearbeiten.

## Neues Fach hinzufügen

1. Quell-JSON nach `data/quellen/` legen.
2. In `FACHQUELLEN` (`pipeline/build_lehrplaene.py`) die Fach-ID und die Lehrplan-ID aus der Landesliste eintragen.
3. Skript ausführen.
4. Im Array `FAECHER` in `index.html` den Eintrag des Fachs auf `verfuegbar: true` setzen und `stufen`, `pflicht`, `wahl`, `ziele` und `hatInhalte` ergänzen.

## Aktueller Stand

- **Deutsch, Grundschule (Klassen 1/2, 3, 4):** Quelle `lp_gs_deutsch_2025_final.json`, Lehrplan-ID **908**
  (Landesliste 2026, Lehrplanjahr 2025/2026*). Enthält 15 Kompetenzen und 116 Lernziele mit Unterzielen.
  - Die Lernbereiche sind in der Quelle nicht nummeriert. Die Nummerierung entspricht der Reihenfolge im Dokument.
  - Die Einleitungstexte (Hinweise, Ziele und Aufgaben des Faches) fehlen in der Quelle und sind daher nicht enthalten.
  - Lernziele zeigen Operatoren, Empfehlungen und Verweise. Die Verweise (z. B. „ETH, Kl. 1/2, LB 2“) sind Kürzel der Quelle und nicht verlinkt.

## Lernmaterial und Selbsttests (geplant)

- Selbsttests: `data/selbsttest/<fachId>.js` mit `window.CURRI_SELBSTTEST["<fachId>"] = { status, lernziele: { "<lernzielId>": [ ... ] } }`.
  Fehlt die Datei oder der Eintrag, zeigt die App den Hinweis „Zu diesem Lernziel gibt es noch keinen Selbsttest.“.
- Lernmaterialien werden über die Materialbereiche der App verknüpft. Die IDs der Lernziele und Unterziele
  sind über `data/index.js` und die Fachdaten stabil.
