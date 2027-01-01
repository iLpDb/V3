# Hinweise für Agenten

Diese Datei richtet sich an automatisierte Mitarbeiter. Ausführliche Hintergründe stehen im `README.md`;
hier stehen nur die Regeln, die man brechen kann.

## Zuerst lesen

1. `README.md` – Struktur, Datenfluss, bekannte Lücken.
2. `pipeline/build_lehrplaene.py` – Kopf und `FACHQUELLEN`.
3. `quellen/lehrplaene.json` – die einzige Quelle für Lehrplan-IDs.

## Harte Regeln

- **Keine Lehrplan-IDs erfinden.** Jede ID steht in `quellen/lehrplaene.json`
  (Felder `fachId`, `fach`, `schulart`, `lehrplanId`, `fassung`). Direktlink:
  `https://www.schulportal.sachsen.de/lplandb/lehrplan/{lehrplanId}`.
- **Keine Lehrplaninhalte erfinden oder aus dem Gedächtnis ergänzen.** Inhalte entstehen ausschließlich
  aus `data/quellen/*.json`, die der Import aus dem Schulportal erzeugt. Fehlt eine Quelle, wird das
  gemeldet, nicht überbrückt.
- **`data/*.js` nie von Hand bearbeiten.** Diese Dateien werden bei jeder Quelländerung überschrieben.
  Änderungen gehören in `data/quellen/`, in `pipeline/build_lehrplaene.py` oder in `index.html`.
- **`fachId` bleibt überall gleich:** `data/quellen/<fachId>.json` = `data/<fachId>.js` =
  `id` in `FACHQUELLEN` = `id` der Karte in `FAECHER` (`index.html`).
- **Das Frontend ist eine einzige Datei.** `FAECHER` in `index.html` ist eine sehr lange Zeile;
  Änderungen dort programmatisch und minimal halten und danach die Skriptsyntax prüfen.
- **Fließtext ist kein Fehler.** Kompetenzbeschreibungen ohne Zwischenüberschrift sind Absatz-Kacheln
  (`fliesstext: true`). Keine Überschriften erfinden und die Absätze nicht zusammenfassen.
- **Klassenübergreifende Kompetenzen** tragen `gruppe`; sie erscheinen in jeder betroffenen Klassenstufe.
  Stufen wie „3/4“ mit nur Kompetenzen löst der Build deshalb auf – nicht von Hand in den Daten ändern.
- **Barrierefreiheit hat Vorrang** vor Gestaltungswünschen: semantisches HTML, korrekte
  Überschriftenreihenfolge, sichtbarer Fokus, Farbe nie als einziges Informationsmittel.

## Umgebung

- Der Arbeitsrechner eines Agenten hat in der Regel **kein Netz**. Das Schulportal ist nur aus
  GitHub Actions erreichbar. Alles, was Netzzugriff braucht, läuft über die Workflows.
- Ein Push mit dem `GITHUB_TOKEN` löst **keine** `push`-Workflows aus. Der Build committet die
  erzeugten Dateien selbst; `deploy-pages.yml` hört deshalb zusätzlich auf `workflow_run`.
- Die GitHub-Anbindung kann Dateien nur anlegen und ändern. Löschen geht über
  `veraltete-dateien-entfernen.yml` (nur Pfade unter `data/`).

## Abläufe

**Quellen für Fächer beschaffen und aufnehmen**

1. Actions → „Lehrpläne laden und importieren“ starten mit `schulart` (z. B. `Oberschule`) und
   `nur` (Lehrplan-IDs, mit Komma getrennt) und `commit` aktiv. Für große Mengen in Paketen arbeiten:
   das Portal drosselt, bereits geladene Seiten liegen im Cache.
2. Je Quelle einen Eintrag in `FACHQUELLEN` ergänzen (`datei`, `fachId`, `titel`, `lehrplanId`,
   `lehrplanjahr` = `fassung` aus der Landesliste).
3. Build auslösen (`build-lehrplaene.yml` startet bei Push auf `pipeline/build_lehrplaene.py`
   oder `data/quellen/**`).
4. Im Build-Log je Fach prüfen: Stufen, Kompetenzen, Lernziele, IDs, Lernbereiche/Wahlbereiche,
   danach die fertige `FAECHER`-Kennzahlenzeile. Auffälligkeiten (0 Kompetenzen, leere Stufe)
   nicht stillschweigend übernehmen, sondern melden.
5. Karte in `index.html` freischalten: `verfuegbar: true` plus `stufen`, `pflicht`, `wahl`, `ziele`,
   `hatInhalte` aus dem Bericht.
6. Deploy-Run abwarten und die Seite aufrufen.

**Quellen löschen:** `veraltete-dateien-entfernen.yml` mit den Pfaden und `commit: true` starten.

## Prüfen, bevor du „fertig“ meldest

- Build-Run grün, `node --check` im Log ohne Fehler, Deploy-Run grün.
- Anzahl `data/*.js` = Anzahl Fächer mit `verfuegbar: true`.
- Keine doppelten IDs (der Build bricht dann ab) und keine verwaisten Index-Einträge.
- Stichprobe: Fach öffnen, Klassenstufen durchschalten, Lernziel und Kompetenz anklicken,
  Tab-Reihenfolge im Browser prüfen.

## Bekannte Fallstricke der Quellen

- Wahlbereiche stehen im HTML als „Wahlbereich 1: Titel“ ohne eigene Nummer.
- Die Leitidee in Mathematik ist kein Lernbereich, sondern ein Hinweis je Klassenstufe.
- Mehrere Abschnitte derselben Klassenstufe können auftreten und werden zusammengelegt.
- Manche Fächer haben Stufen, die nur Kompetenzbereiche enthalten (z. B. Englisch „3/4“).
- Zwei Quellen sind leer (`sport-gs` ID 89, `deutsch-als-zweitsprache-fuer-vorberei-gs` ID 109);
  Ursache ungeklärt. Nicht raten, sondern offen lassen und melden.
- Bei Intensives Sprachenlernen (beide) fehlen in Klassenstufe 1/2 die Themen-Tabellen
  („Thema: …“ mit den Sprachverwendungssituationen). Bekannter Importfehler, kein Datenverlust
  durch dich – nicht mit erfundenen Lernbereichen füllen.
