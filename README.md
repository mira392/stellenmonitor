# Stellenmonitor

Durchsucht zweimal täglich (07:00 und 14:00 Uhr Berliner Zeit; Zeitplan aktuell pausiert) die Karriereseiten der Firmen in `firmen.yml`
und zeigt die Stellen als Website (GitHub Pages). Läuft kostenlos über GitHub Actions, ohne eigenen Server.

## Was du pflegst

| Datei | Zweck |
|---|---|
| `firmen.yml` | Firmenliste als Textdatei (jeder Editor genügt, kein Excel nötig). Einträge mit `aktiv: ja` werden abgerufen. |
| `config/keywords.yml` | Gewichtete Stichwörter und Schwellen für die Passung (hoch/mittel/niedrig). |
| `config/synonyme.yml` | Gleichwertige Stellentitel je Rolle (z. B. Softwaretester = Testmanager). Gilt für Passung, Suchfeld der Website und Portal-Links. |
| `config/gehalt.yml` | Marktspannen fürs Jahresgehalt je Rolle und Land, mit Quelle, dazu Tarifspannen für Firmen mit Metalltarif und Durchschnittswerte einzelner Firmen. Nennt die Anzeige ein Gehalt, hat das Vorrang. |
| `config/locations.yml` | Zentrum (Bamberg), Umkreis, Wunschstädte, Städteliste mit Koordinaten. |
| `config/exclusions.yml` | Titelmuster, die ausgeschlossen werden (Werkstudent, Praktikum, ...). |

### Felder in `firmen.yml`

Ein Block pro Firma, Einrückung mit Leerzeichen (keine Tabs). Eine kommentierte Vorlage steht oben in der Datei.

Pro Firma genügt **eine** der Quellen. Die Reihenfolge beim Abruf: Feed, ATS, HTML, Browser.

- `name`, `aktiv` (ja/nein), `standort_hinweis` (Ersatz, wenn die Seite keinen Ort nennt), `notiz`
- `feed_url`: JSON-, RSS- oder XML-Feed (wird bevorzugt)
- `ats_typ` + `ats_kennung`: Bewerbersystem mit öffentlicher Schnittstelle. Die Kennung ist der Firmenteil der URL, z. B. `firma` bei `firma.jobs.personio.de`
  - `greenhouse`, `lever`, `personio`, `smartrecruiters`, `recruitee`
  - `workday`: Kennung `mandant/wdN/seite`, z. B. `datev/wd3/Datev_Careers`. Achtung: Workday sperrt teils die GitHub-Server (Fehler 429); dann liefert der Zeitplan nichts
  - `phenom`: Kennung = `host/land/sprache`, z. B. `careers.siemens-healthineers.com/de/de` (deutsche Stellenseiten). Liest die Suchseite seitenweise. Mit `?country=Germany` am Ende wird schon bei der Anfrage auf ein Land gefiltert. Workday und SmartRecruiters lassen sich ebenfalls eingrenzen (`...?q=Ort` bzw. `Firma?country=de&city=Ort`).
  - `b-ite`: Kennung = der Schlüssel (40 Zeichen), den die Karriereseite an `jobs.b-ite.com` schickt
  - `successfactors-sitemap`: Kennung = Host der Karriereseite, z. B. `jobs.man.eu`. Mit `/Germany` am Ende nur Stellen unter diesem Länderpfad. Liest die `sitemap.xml`; Titel kommen aus dem URL-Pfad (Bindestriche werden zu Leerzeichen)
- `karriereseite_url`: normale Seite, oder eine Liste von Seiten (z. B. mehrere Suchen). Ohne Selektoren werden zuerst JSON-LD (`JobPosting`) und dann eine grobe Link-Heuristik genutzt
- `css_selektor`, `css_titel`, `css_ort`: genauere Erkennung (empfohlen). Der Selektor wählt jede Stelle als Container, darin liegen Link, Titel und Ort
- `weiter_selektor`, `max_seiten`: Blättern. Selektor des „Weiter“-Links und die Höchstzahl an Seiten pro URL (Standard 1, höchstens 50)
- `klick_selektor`: für Seiten ohne „Weiter“-Link: Button, den der Headless-Browser bis zu `max_seiten` - 1 mal anklickt (Blättern oder „Mehr laden“)
- `browser`: `auto` (nur wenn HTML nichts findet), `ja` (immer Headless-Browser), `nein`

Die Seite zeigt unter „Lauf-Übersicht“, welche Firma funktioniert und welche Fehler hatte.
Findet eine Firma plötzlich 0 Stellen, werden keine Stellen geschlossen (Warnung statt Datenverlust).

## Stellenangebote nach Regionen (lokal)

Doppelklick auf `Stellenangebote_aktualisieren.bat` holt den neuesten Stand von GitHub, schreibt den Ordner
`Stellenangebote\` neu und öffnet die Karte (`00_Karte.html`). Je Region gibt es eine Seite, z. B. `06_Muenchen.html`.
Auch `run` und `rescore` aktualisieren den Ordner; ohne Abruf geht es mit `python -m jobtracker report`.
Welcher Ort zu welcher Region gehört, steht in `config/regions.yml`. Die Seiten zeigen nur offene Stellen und werden
jedes Mal überschrieben. Stellen, auf die du dich beworben hast, sind violett umrandet: Das Tool erkennt sie an Ordnern
der Form `Versendete_Bewerbungen\Firma\JJJJ-MM-TT_Kennziffer_Stelle` (ohne Datum = Entwurf, keine Markierung), wenn die
Kennziffer im Link der Anzeige steht. Das bleibt lokal und erscheint nicht auf der Website. Ländergrenzen der Karte: Natural Earth (gemeinfrei).

## So läuft es auf GitHub

- Repository: <https://github.com/mira392/stellenmonitor> (öffentlich)
- Website: <https://mira392.github.io/stellenmonitor/>
- Der Workflow „Stellen aktualisieren“ (`.github/workflows/update.yml`) ist für **07:00 und 14:00 Uhr Berliner Zeit** vorgesehen.
  **Der Zeitplan ist derzeit pausiert** (auskommentiert, bis zur Freigabe); es laufen nur manuelle Starts.
  Zum Aktivieren in der Datei den Block `schedule:` einkommentieren, committen und pushen.
  Vorgesehen ist: zweimal pro Zeitpunkt in UTC eingetragen, ein Guard lässt nur den passenden Lauf durch (Sommer-/Winterzeit,
  keine Doppelläufe). GitHub startet geplante Läufe teils einige Minuten später.
- Jeder Lauf schreibt die Daten (`data/`, `site/data/`) als Commit „Daten aktualisiert“ ins Repository und veröffentlicht die Seite.
- Manuell starten: **Actions → „Stellen aktualisieren“ → Run workflow** (läuft immer, auch außerhalb der Zeiten).
- Die Seite ist öffentlich (Stellenlisten, Orts- und Stichwortkonfiguration). Dein Bewerbungsstatus bleibt nur in deinem Browser.

Der erste Lauf je Firma gilt als Basis, diese Stellen sind nicht „neu“. Neu ist, was danach auftaucht (3 Tage lang markiert).

## Änderungen vornehmen (Firmen, Stichwörter, Orte)

Das Repository ist auf diesem PC unter `C:\Users\User\AndroidStudioProjects\Bewerbungen` eingerichtet (Git, angemeldet als `mira392`).

```powershell
git pull                                   # ZUERST: neuesten Stand holen (der Zeitplan ändert die Daten)
# ... firmen.yml / config\*.yml bearbeiten ...
python -m jobtracker run --only "Firma" --no-browser   # optional: lokal testen
python -m pytest                           # optional: Tests
git add -A
git commit -m "Firma XY ergänzt"
git push                                   # danach Actions-Lauf starten oder auf den nächsten Zeitplan warten
```

Entstehen beim `git pull` Konflikte nur in `data/` oder `site/data/`, sind das generierte Dateien: mit
`git pull --rebase -X theirs` gewinnt die eigene Version. Ändere nach Möglichkeit keine Datendateien von Hand.

## Lokal ausprobieren

```powershell
pip install -r requirements.txt
python -m playwright install chromium     # nur für Seiten, die JavaScript brauchen
python -m pytest                          # Tests
python -m jobtracker run                  # alle aktiven Firmen abrufen
python -m jobtracker run --only "Firmenname" --no-browser
python -m jobtracker rescore              # nach Änderung der Config, ohne Abruf
python -m http.server -d site 8000        # Seite unter http://localhost:8000
```

## Regeln, die der Abruf einhält

robots.txt wird beachtet (nicht lesbar oder Serverfehler: kein Abruf), 2–4 s Pause pro Host, eindeutiger User-Agent,
Feeds und ATS-Schnittstellen vor HTML, keine personenbezogenen Daten, nur Titel, Ort und Link werden gespeichert.
Blättern funktioniert nur bei Seiten mit „Weiter“-Link (`weiter_selektor`); für Buttons, die per JavaScript blättern, gibt es `klick_selektor`.
Seiten, die Bots sperren (Fehler 403/429), werden nicht umgangen.
