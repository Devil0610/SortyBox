# SortyBox 📦

**Deutsch** · [English below](#english)

SortyBox sortiert **Bilder, Musik, Videos, Formulare, Installer und beliebige Dateien** nach Kriterien, die *Sie* festlegen – und **löscht dabei nie etwas**.
Müll (Doppelte, kaputte, zu kleine oder unscharfe Dateien …) kommt in einen Ordner **„Mülleimer“**. Endgültig leeren können Sie ihn erst nach Ihrer Kontrolle – mit zwei Bestätigungen und Wartezeit.

Kostenlos, quelloffen (MIT), komplett offline, ohne Telemetrie. Läuft auf Windows, macOS und Linux. Oberfläche in Deutsch und Englisch, mit Hell-/Dunkel-/Hochkontrast-Modus.

## Sicherheit zuerst
- **Erst Plan, dann Handeln:** Der Plan zeigt jede Datei mit Quelle, Ziel und Grund. Es wird nichts verändert, bevor Sie „Jetzt ausführen“ drücken.
- **Nichts wird überschrieben.** Existiert das Ziel schon, bekommt die Datei „(2)“ im Namen.
- **Jede Datei wird geprüft:** Beim Verschieben auf ein anderes Laufwerk wird die Kopie per SHA-256 verglichen, *bevor* das Original entfernt wird. Der Bericht nach dem Lauf prüft jede Datei erneut (optional gründlich mit Inhaltsvergleich).
- **Alles ist rückgängig machbar** (Verlauf). Rückgängig überschreibt nie etwas.
- **Doppelte entscheiden Sie:** Der Vorschlag ist nur ein Vorschlag, nur bestätigte Gruppen wandern in den Mülleimer, und mindestens eine Datei bleibt immer.
- **Unbekannt ist nie Müll.** Fehlt ein Wert (z. B. kein Jahr im Tag), wird die Datei nicht als Müll gewertet.
- **Endgültiges Löschen:** nur der Mülleimer-Inhalt dieses Laufs, nur nach Test-Hinweis, zwei Dialoge, je 5 Sekunden Wartezeit, „Abbrechen“ ist Standard.
- Systemordner, Laufwerks-Wurzeln (nur mit Extra-Bestätigung), Symlinks, `#recycle` und `@eaDir` werden nie angefasst. Installer werden **nie ausgeführt**.

## Funktionen
| Kategorie | Sortiert nach | Müll-Regeln |
|---|---|---|
| Bilder | Aufnahmedatum (EXIF), Kamera, Ort, Typ (Foto/Screenshot/Download/RAW) | defekt, zu klein, unscharf, zu dunkel, Doppelte (exakt/ähnlich) |
| Musik | Jahr, Interpret, Album (Sampler/Mixe erkannt), optional MusicBrainz-Jahre | defekt, zu kurz, Doppelte |
| Videos | Datum, Auflösung, Länge, Typ (Serie/Film/eigene Aufnahme) | defekt, zu kurz, Doppelte |
| Formulare | Dokumente vs. ausfüllbare Formulare/Vorlagen | defekt, Doppelte |
| Installer | Programm, Hersteller, Version, Plattform (.exe .msi .dmg .pkg .deb .rpm .AppImage) – nur Metadaten | Doppelte |
| Dateien | alle übrigen Dateien (auch ohne Endung) oder nur Endungen, die Sie wählen | eigene Regeln |

Eigene Regeln („Wenn … dann Müll“ / „dann nie anfassen“), Ordner-Schemata mit Platzhaltern und Live-Vorschau, JSON-Profile zum Teilen (`sortybox/profiles/`).

## Starten
```bash
pip install -r requirements.txt
python -m sortybox
```
Fertige Pakete (portable `.exe` + Installer, macOS `.dmg`, Linux `AppImage`) baut der GitHub-Workflow `.github/workflows/build.yml` bei jedem Tag `v*`.
Selbst bauen: `pip install -r requirements-dev.txt && pyinstaller packaging/sortybox.spec`.

## Tests
```bash
pip install -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest -q
```
Die Tests prüfen u. a.: kein Dateiinhalt geht verloren (Zufallsläufe, Abbruch/Fortsetzen, Fehlerinjektion, geräteübergreifendes Verschieben), Rückgängig stellt den Ursprung exakt her, doppeltes Löschen, Farbkontraste (WCAG), vollständige Übersetzungen.
Für `ffmpeg`-basierte Testdaten muss `ffmpeg` installiert sein.

## Barrierefreiheit
Symbol **„Barrierefreiheit“** oben rechts (oder **F8** / **Alt+B**): Hell, Dunkel, Hoher Kontrast, Schriftgröße 80–200 %, gut lesbare Schrift, mehr Abstand, weniger Bewegung, kräftiger Fokusrahmen. Vollständig per Tastatur bedienbar (Tab, Strg+1…7, F1). Alle Bedienelemente haben zugängliche Namen für Screenreader.

## Neu in 1.3

- **Schnell sortieren** (Strg+1): Ordner wählen, fertig. Alles landet ohne Filter in Unterordnern nach Art (wahlweise zusätzlich nach Jahr), ganze Ordner wie Spiele bleiben zusammen. Nichts wird umbenannt oder gelöscht; Ihre Profi-Einstellungen bleiben erhalten.
- **Updates in der Software:** „Über → Nach Updates suchen“, auf Wunsch auch beim Start (Standard: aus, SortyBox bleibt offline). Geprüft wird die SHA-256-Summe aus dem GitHub-Release; nur das installierte Windows-Programm aktualisiert sich selbst, sonst öffnet sich die Download-Seite.
- **Sorty animiert** mit Sprechblasen (abschaltbar unter Barrierefreiheit).
- Der gesamte Benutzerordner ist als Quelle gesperrt (Versehen verhindern).

## Neu in 1.2

- **Ganze Ordner sortieren** (einstellbar, auch zusammen mit einzelnen Dateien): Spiele-, Bilder-, Video-, Musik-, Dokumente- und Installer-Ordner wandern als Ganzes an ihr Ziel. Erkennung per Mindestanteil passender Dateien, Mindestanzahl und Suchtiefe; Spiele werden an typischen Dateien erkannt (z. B. `steam_api.dll`, `UnityPlayer.dll`). Das ist eine Schätzung, prüfen Sie die Vorschau.
- **In den Ordner selbst sortieren**: Unterordner wie `Bilder`, `Videos`, `Formulare`, `Dateien`, `Spiele` entstehen direkt im Quellordner.
- **„Dateien“ ohne Endung**: alle übrigen Dateien werden sortiert, keine Endung nötig.
- Neues Farbdesign in Blau-Weiß-Rot (Schleswig-Holstein), ⓘ-Infos bei den Einstellungen, Über-Dialog.
- **Installer** (Windows) mit Sorty, Hilfetexten auf jeder Seite und Desktop-Symbol.

Nach dem Verschieben ganzer Ordner werden die leeren Hüllen im Quellordner entfernt (abschaltbar). Es werden nie Ordner mit Inhalt entfernt.

## Bestandsliste & Vergleich (neu in 1.1)
Seite „Bestandsliste & Vergleich“ (Strg+3): erfasst alle Dateien der gewählten Ordner **nur lesend** mit Änderungsdatum/-uhrzeit, Erstelldatum, Aufnahmedatum/-uhrzeit, Jahr, Kamera, GPS-Koordinaten, Musik-Tags, Größe und Fingerabdruck. Filter nach Datum, Uhrzeit, Jahr, Kategorie, Endung, Name, Pfad, Ort bekannt/unbekannt und Größe. Ausgabe als **Excel (.xlsx)**, **LibreOffice (.ods)** oder **CSV** (Blätter: Liste, Änderungen, Zusammenfassung; Filterpfeile, Kopfzeile fixiert bei Excel).
Gespeicherte Stände lassen sich vergleichen: **neu, gelöscht, geändert, verschoben, umbenannt** (verschoben/umbenannt nur bei eindeutiger 1:1-Zuordnung, sonst gelöscht + neu). Die Änderungsliste kann auch einzeln ausgegeben werden.
Grenzen: „Ort“ sind GPS-Koordinaten (offline, keine Ortsnamen). Erstelldatum nur unter Windows/macOS. Aufnahmezeit aus Fotos ist Kamerazeit ohne Zeitzone, Zeiten sonst Ortszeit. ODS hat keine fixierte Kopfzeile. In CSV bekommen Namen, die mit `= + - @` beginnen, ein Apostroph (Formelschutz). Ausgabe nie in einen erfassten Ordner. Ab 1.048.575 Zeilen wird das Blatt geteilt, Zellen über 32.767 Zeichen werden mit Warnung gekürzt.

## Bekannte Grenzen
- Unschärfe/Dunkelheit sind Schätzungen. Bitte Plan prüfen.
- „Ähnliche Doppelte“ (Bilder per dHash, Musik per Interpret+Titel+Länge) sind Vorschläge; Sie bestätigen jede Gruppe.
- Im Kopier-Modus wird Müll nicht mitkopiert.
- Entwickelt und getestet unter Linux; Windows/macOS-Pakete entstehen über die CI und sollten vor produktivem Einsatz mit einem Testordner ausprobiert werden.

---

## English

SortyBox sorts **images, music, videos, forms, installers and any files** by criteria *you* choose – and **never deletes anything**. Junk goes into a folder called **"Mülleimer"** (German for "trash"). You can empty it for good only after checking, with two confirmations and a wait time.

Free, open source (MIT), fully offline, no telemetry. Windows, macOS and Linux. German and English UI, light/dark/high-contrast themes.

**Safety:** plan first, then act · nothing is overwritten · every transfer is verified (SHA-256 across drives) · everything can be undone · duplicates are decided by you · unknown values are never junk · permanent deletion only from the run's trash folder, two dialogs with a 5 s wait · system folders and symlinks are never touched · installers are never executed.

**Run:** `pip install -r requirements.txt && python -m sortybox`. Packages are built by GitHub Actions (`.github/workflows/build.yml`). **Tests:** `QT_QPA_PLATFORM=offscreen python -m pytest -q` (needs `ffmpeg`).

**Accessibility:** the "Accessibility" button (top right, F8 / Alt+B) offers themes incl. high contrast, 80–200 % text size, readable font, spacing, reduced motion and strong focus outline. Fully keyboard-operable (Ctrl+1…7) with accessible names for screen readers.

**Inventory & compare (new in 1.1):** read-only list of all files in the chosen folders with modified/created/capture date and time, year, camera, GPS coordinates, music tags, size and fingerprint; filters by date, time, year, category, extension, name, path, place and size; export as **Excel, LibreOffice (.ods) or CSV** with sheets List / Changes / Summary. Saved states can be compared: new, deleted, modified, moved, renamed (moved/renamed only when the 1:1 match is unambiguous). Limits: "place" = GPS coordinates (offline, no place names); created date only on Windows/macOS; photo capture time has no time zone; ODS has no frozen header; CSV names starting with `= + - @` get a leading apostrophe; output is never written into a scanned folder.

**Known limits:** blur/darkness are estimates; similar-duplicate detection only suggests; junk is not copied in copy mode; developed and tested on Linux – try Windows/macOS builds on a test folder first.

Contributing: add translations as `sortybox/locales/<lang>.json` (copy `en.json`), and profiles as JSON in `sortybox/profiles/` (see `tools/make_profiles.py`).

---
Software erstellt für und zukünftig mit der Community – Tim Detlefsen, timdetlefsen23@gmail.com. MIT-Lizenz.
