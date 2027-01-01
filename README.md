# Interaktives Curriculum V3

https://ilpDb.github.io/V3/

Statische Web-App (eine `index.html`, Hash-Routing `#/...`, kein Build-Schritt) für sächsische Lehrpläne.
Fachliche Grundlage: Landesliste der Lehrpläne 2026 (`quellen/lehrplaene.json`, 509 Einträge, Stand 2026-08).
Original-Lehrpläne: https://www.schulportal.sachsen.de/lplandb · Direktlink: `https://www.schulportal.sachsen.de/lplandb/lehrplan/{ID}`

## Struktur

| Pfad | Inhalt |
| --- | --- |
| `index.html` | Frontend (Layout, Routing, Ansichten, Fächerliste `FAECHER`) |
| `quellen/lehrplaene.json` | Landesliste: `fachId`, `fach`, `schulart`, `lehrplanId`, `fassung` je Lehrplan |
| `data/quellen/` | Quelldaten (JSON) aus dem HTML-Import, unverändert übernommen |
| `pipeline/lade_lehrplaene.py` | Lädt die Lehrplanseiten aus dem Schulportal (nur in Actions, dort ist Netz) |
| `pipeline/import_lehrplan_html.py` | Wandelt HTML in das Quellschema |
| `pipeline/importiere_lehrplaene.py` | Steuert Laden → Import für viele IDs |
| `pipeline/html_zu_quelle.py` | Einzelne HTML-Datei in das Quellschema wandeln |
| `pipeline/vergleich_quellen.py` | Vergleicht zwei Quellfassungen (Bericht als Markdown) |
| `pipeline/build_lehrplaene.py` | Wandelt die Quellen in das App-Modell um |
| `data/<fachId>.js` | Lehrplandaten je Fach, **generiert** (`window.CURRI_DATA`) |
| `data/index.js` | ID-Index für Deep-Links, **generiert** (`window.CURRI_ID_INDEX`) |
| `data/selbsttest/<fachId>.js` | Selbsttests je Fach (optional, `window.CURRI_SELBSTTEST`) |

Die App lädt Fachdaten erst bei Bedarf über `<script>`-Tags nach, damit sie auch ohne Server funktioniert.
Dateien unter `data/*.js` **nicht von Hand bearbeiten** – sie werden bei jeder Quelländerung überschrieben.

## Ablauf

```
Schulportal ──(Actions: lehrplaene-import.yml)──▶ data/quellen/<fachId>.json
                                                        │
                                    (Actions: build-lehrplaene.yml)
                                                        ▼
                                          data/<fachId>.js + data/index.js
                                                        │
                                     (Actions: deploy-pages.yml)
                                                        ▼
                                              GitHub Pages
```

Vier Workflows:

| Workflow | Auslöser | Aufgabe |
| --- | --- | --- |
| `lehrplaene-import.yml` | manuell | Seiten laden, importieren, optional `data/quellen/` committen; Berichte + Quellen als Artefakt |
| `build-lehrplaene.yml` | Push auf `data/quellen/**` oder `pipeline/build_lehrplaene.py`, manuell | Quellen → App-Modell, prüft `node --check`, committet `data/*.js` |
| `deploy-pages.yml` | Push auf `main`, `workflow_run` nach erfolgreichem Build, manuell | veröffentlicht das Repository-Wurzelverzeichnis |
| `veraltete-dateien-entfernen.yml` | manuell | löscht einzelne Pfade unter `data/` (die API kann nur anlegen/ändern) |

Zwei Eigenheiten, die beim Ändern beachtet werden müssen:

- **Push mit `GITHUB_TOKEN` löst keine `push`-Workflows aus.** Der Build committet die erzeugten Dateien selbst; damit sie veröffentlicht werden, hört `deploy-pages.yml` zusätzlich auf `workflow_run`.
- **Das Schulportal drosselt.** Der Import pausiert 5 s je Abruf und 60 s nach jedem Paket von 10. Geladene Seiten liegen im Cache und werden nicht erneut abgerufen (`actions/cache/restore` + `save` mit `if: always()`).

## Lehrplandaten erzeugen

```
python3 pipeline/build_lehrplaene.py
```

Das Skript schreibt `data/<fachId>.js` und `data/index.js` neu und gibt je Fach eine Zeile aus:
Stufen, Kompetenzen, Lernziele, IDs, Lernbereiche/Wahlbereiche. Danach folgen die Kennzahlen für die
Fächerkarte (`FAECHER`) als fertige JSON-Zeile je Fach, außerdem eine Aufstellung, auf welche
Schreibweise der Klassenstufe jede Stufe zurückgeht. Fehlende oder leere Quellen brechen den Lauf
nicht ab, sondern werden gesammelt gemeldet (Rückgabewert 1).

## Neues Fach hinzufügen

1. **Quelle beschaffen:** Actions → „Lehrpläne laden und importieren“, `schulart` und `nur` (Lehrplan-IDs,
   mit Komma getrennt) setzen, `commit` aktivieren. Die IDs stehen in `quellen/lehrplaene.json` – nie raten.
2. **Quelle eintragen:** in `FACHQUELLEN` (`pipeline/build_lehrplaene.py`) `datei`, `fachId`, `titel`,
   `lehrplanId` und `lehrplanjahr` (Feld `fassung` der Landesliste) ergänzen.
   `fachId` muss dem Dateinamen **ohne** `.json` entsprechen.
3. **Bauen:** Build-Workflow starten (oder lokal ausführen) und die Berichtszeile prüfen.
4. **Karte freischalten:** in `index.html` im Array `FAECHER` den Eintrag suchen und auf `verfuegbar: true`
   setzen, dazu `stufen`, `pflicht`, `wahl`, `ziele`, `hatInhalte` aus dem Build-Bericht übernehmen.
   Die `id` der Karte muss der `fachId` entsprechen.
5. **Prüfen:** nach dem Deploy Fach öffnen, Klassenstufen durchschalten, Lernziel per Tastatur fokussieren.

## Aktueller Stand

15 Grundschul-Fächer sind freigeschaltet (Klassenstufen 1/2, 3, 4 sofern nicht anders vermerkt),
zusammen 3644 klickbare IDs. „Lernbereiche je Stufe“ = Pflicht / Wahlbereich.

| Fach | Fach-ID | Lehrplan-ID | Lernbereiche je Stufe | Kompetenzen | Lernziele |
| --- | --- | --- | --- | --- | --- |
| Deutsch | `deutsch-gs` | 908 | 5 / 0 | 15 | 117 |
| Mathematik | `mathematik-gs` | 912 | 4 / 0 | 21 | 72 |
| Ethik | `ethik-gs` | 69 | 4 / 6 | 12 | 60 |
| Englisch | `englisch-gs` | 91 | 14 / 0 | 6 je Klasse 3 und 4 | 111 |
| Evangelische Religion | `evangelische-religion-gs` | 72 | 4 / 5 | 27 | 72 |
| Herkunftssprache im Wahlbereich | `herkunftssprache-im-wahlbereich-gs` | 97 | 4 / 0 | 4 | 24 |
| Intensives Sprachenlernen | `intensives-sprachenlernen-gs` | 93 | 14 / 4 | 7 | 63 |
| Intensives Sprachenlernen Sorbisch | `intensives-sprachenlernen-sorbisch-gs` | 92 | 11 / 6 | 7 | 57 |
| Jüdische Religion | `juedische-religion-gs` | 82 | 5 / 6 | 9 | 43 |
| Katholische Religion | `katholische-religion-gs` | 87 | 4 / 7 | 3 | 91 |
| Kunst | `kunst-gs` | 64 | 3 / 4 | 11 | 48 |
| Musik | `musik-gs` | 75 | 4 / 6 | 20 | 48 |
| Sachunterricht | `sachunterricht-gs` | 80 | 6 / 8 | 12 | 97 |
| Sorbisch | `sorbisch-gs` | 90 | 7 / 4 | 16 | 122 |
| Werken | `werken-gs` | 73 | 3 / 3 | 17 | 35 |

Abweichende Stufengliederung: Englisch hat nur Klasse 3 und 4 (die Kompetenzbereiche gelten in
beiden) · Herkunftssprache eine Stufe 1–4 · Intensives Sprachenlernen (beide) 1/2 und 3/4 ·
Jüdische Religion 1/2 und 3/4.

### ID-Schema

`<fachId>-<stufe>-lb<n>` Lernbereich · `…-wb<n>` Wahlbereich · `…-lz<n>` Lernziel ·
`…-uz<n>` Unterziel · `…-uuz<n>` Unter-Unterziel · `<fachId>-<stufe>-k<n>` Kompetenz.
Die IDs sind positionsbasiert: Ändert sich die Quelle, können sie sich verschieben. Deep-Links
(`#/ziel/<id>`, `#/kompetenz/<stufe>/<id>`) brechen dann. `pipeline/vergleich_quellen.py` macht
solche Verschiebungen sichtbar.

## Bekannte Lücken

- **Zwei Quellen sind leer** (`abschnitte: []`): `sport-gs` (Lehrplan-ID 89) und
  `deutsch-als-zweitsprache-fuer-vorberei-gs` (ID 109). Der HTML-Import findet dort keine Klassenstufe;
  Ursache ungeklärt. Beide sind bewusst nicht in `FACHQUELLEN`, die Karten stehen auf `verfuegbar: false`.
- **Intensives Sprachenlernen (beide), Klassenstufe 1/2:** Der einleitende Fließtext ist erfasst und wird als
  Kompetenzkachel gezeigt. Die Themen des Lehrplans („Thema: …“ mit den Sprachverwendungssituationen)
  fehlen dagegen noch: Der Import liest diese Tabellenform nicht, deshalb hat die Stufe keine Lernbereiche.
- **Kompetenzen ohne Zwischenüberschrift** (Ev. Religion, Jüdische Religion, Kunst, Musik, Sorbisch, Werken)
  werden als je eine Kachel pro Absatz dargestellt; die Kachel ist auf drei Zeilen gekürzt. Ob dabei alle
  Absätze wirklich Kompetenzbeschreibungen sind, ist noch nicht gegen die Originale geprüft.
- **Acht Oberschul-Fächer ohne Daten** (Biologie, Deutsch, Englisch, Geographie, Geschichte, Informatik,
  Mathematik, Physik): Karten vorhanden, `verfuegbar: false`, keine Datendateien.
- **`data/index.js` wächst mit jeder Quelle** (derzeit ~200 KB, wird für Deep-Links vollständig geladen).
  Bei allen 509 Lehrplänen ist das nicht mehr tragfähig; der Index braucht dann eine Aufteilung.

## Hinweise zu den Quelldaten

- Wahlbereiche stehen im HTML als „Wahlbereich 1: Titel“ ohne eigene Nummer. Der Build setzt daraus
  `wahl: true`, die Nummer aus dem Titel und den Titel ohne Präfix.
- Die Leitidee in Mathematik ist laut Quelle kein Lernbereich; sie wird als Hinweis je Klassenstufe geführt.
- Mehrere Abschnitte derselben Klassenstufe werden zu einer Stufe zusammengelegt.
- Kompetenzbeschreibungen ohne Zwischenüberschrift werden zu je einer Kompetenz: der Absatz ist der
  Titel, `fliesstext: true` kennzeichnet sie, die App kürzt die Kachel auf drei Zeilen.
- Trägt eine Stufe wie „3/4“ nur Kompetenzbereiche und gibt es für die einzelnen Klassen eigene Stufen,
  wird sie aufgelöst: die Kompetenzen erscheinen in jeder Klasse und teilen sich das Feld `gruppe`.
  Der Kompetenznachweis bietet dann die Lernziele aller dieser Klassenstufen an.
- Lernziele zeigen Operatoren, Empfehlungen und Verweise. Verweise (z. B. „ETH, Kl. 1/2, LB 2“) sind
  Kürzel der Quelle und nicht verlinkt. Mathematik-Empfehlungen enthalten LaTeX-Ausdrücke; sie werden
  unverändert angezeigt.

## Lernmaterial und Selbsttests (geplant)

- Selbsttests: `data/selbsttest/<fachId>.js` mit
  `window.CURRI_SELBSTTEST["<fachId>"] = { status, lernziele: { "<lernzielId>": [ ... ] } }`.
  Fehlt die Datei oder der Eintrag, zeigt die App „Zu diesem Lernziel gibt es noch keinen Selbsttest.“
- Materialien werden über die Materialbereiche der App verknüpft. Die IDs der Lernziele und Unterziele
  sind über `data/index.js` und die Fachdaten stabil.
