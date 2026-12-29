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

Alle Fächer gelten für die Grundschule, Klassenstufen 1/2, 3 und 4. Quelle jeweils Landesliste der Lehrpläne 2026.

| Fach | Fach-ID | Lehrplan-ID | Lernbereiche | Kompetenzen | Lernziele |
| --- | --- | --- | --- | --- | --- |
| Deutsch | `deutsch-gs` | 908 | 5 je Stufe | 15 | 116 |
| Mathematik | `mathematik-gs` | 912 | 4 je Stufe | 18 | 73 |

Hinweise zu den Quelldaten:

- **Deutsch:** Die Lernbereiche sind in der Quelle nicht nummeriert. Die Nummer entspricht der Reihenfolge im Dokument.
- **Mathematik:** Die Lernbereiche sind nummeriert, die Nummern werden übernommen. Die Leitidee „Muster, Strukturen und funktionaler Zusammenhang“ ist laut Quelle kein eigener Lernbereich. Sie wird als Hinweis je Klassenstufe angezeigt.
- Einleitungstexte (Hinweise, Ziele und Aufgaben des Faches) fehlen in beiden Quellen und sind daher nicht enthalten.
- Lernziele zeigen Operatoren, Empfehlungen und Verweise. Verweise (z. B. „ETH, Kl. 1/2, LB 2“) sind Kürzel der Quelle und nicht verlinkt.
- Mathematik-Empfehlungen enthalten LaTeX-Ausdrücke (z. B. `$g \\parallel h$`), die unverändert angezeigt werden.

## Lernmaterial und Selbsttests (geplant)

- Selbsttests: `data/selbsttest/<fachId>.js` mit `window.CURRI_SELBSTTEST["<fachId>"] = { status, lernziele: { "<lernzielId>": [ ... ] } }`.
  Fehlt die Datei oder der Eintrag, zeigt die App den Hinweis „Zu diesem Lernziel gibt es noch keinen Selbsttest.“.
- Lernmaterialien werden über die Materialbereiche der App verknüpft. Die IDs der Lernziele und Unterziele
  sind über `data/index.js` und die Fachdaten stabil.
