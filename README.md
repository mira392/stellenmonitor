# Stellenmonitor

Durchsucht zweimal täglich (07:00 und 14:00 Uhr Berliner Zeit) die Karriereseiten der Firmen in `firmen.yml`
und zeigt die Stellen als Website (GitHub Pages). Läuft kostenlos über GitHub Actions, ohne eigenen Server.

## Was du pflegst

| Datei | Zweck |
|---|---|
| `firmen.yml` | Firmenliste als Textdatei (jeder Editor genügt, kein Excel nötig). Einträge mit `aktiv: ja` werden abgerufen. |
| `config/keywords.yml` | Gewichtete Stichwörter und Schwellen für die Passung (hoch/mittel/niedrig). |
| `config/locations.yml` | Zentrum (Bamberg), Umkreis, Wunschstädte, Städteliste mit Koordinaten. |
| `config/exclusions.yml` | Titelmuster, die ausgeschlossen werden (Werkstudent, Praktikum, ...). |

### Felder in `firmen.yml`

Ein Block pro Firma, Einrückung mit Leerzeichen (keine Tabs). Eine kommentierte Vorlage steht oben in der Datei.

Pro Firma genügt **eine** der Quellen. Die Reihenfolge beim Abruf: Feed, ATS, HTML, Browser.

- `name`, `aktiv` (ja/nein), `standort_hinweis` (Ersatz, wenn die Seite keinen Ort nennt), `notiz`
- `feed_url`: JSON-, RSS- oder XML-Feed (wird bevorzugt)
- `ats_typ` + `ats_kennung`: greenhouse, lever, personio, smartrecruiters oder recruitee. Die Kennung ist der Firmenteil der URL, z. B. `firma` bei `firma.jobs.personio.de`
- `karriereseite_url`: normale Seite, oder eine Liste von Seiten (z. B. mehrere Suchen). Ohne Selektoren werden zuerst JSON-LD (`JobPosting`) und dann eine grobe Link-Heuristik genutzt
- `css_selektor`, `css_titel`, `css_ort`: genauere Erkennung (empfohlen). Der Selektor wählt jede Stelle als Container, darin liegen Link, Titel und Ort
- `weiter_selektor`, `max_seiten`: Blättern. Selektor des „Weiter“-Links und die Höchstzahl an Seiten pro URL (Standard 1, höchstens 50)
- `browser`: `auto` (nur wenn HTML nichts findet), `ja` (immer Headless-Browser), `nein`

Die Seite zeigt unter „Lauf-Übersicht“, welche Firma funktioniert und welche Fehler hatte.
Findet eine Firma plötzlich 0 Stellen, werden keine Stellen geschlossen (Warnung statt Datenverlust).

## Einrichtung (einmalig)

1. Auf GitHub ein neues Repository anlegen und diesen Ordner hochladen. Git ist auf diesem PC noch nicht installiert,
   alternativ geht der Upload im Browser („Add file → Upload files“, Ordnerstruktur beibehalten, auch `.github`).
2. Im Repository: **Settings → Pages → Source: GitHub Actions**.
3. **Actions → „Stellen aktualisieren“ → Run workflow** für den ersten Lauf. Danach läuft es automatisch.
4. Die Seite liegt unter `https://<dein-name>.github.io/<repo>/`. Sie ist öffentlich erreichbar (Stellenlisten, dein Suchfokus).
   Dein Bewerbungsstatus bleibt nur im Browser.

Hinweis: Der erste Lauf je Firma gilt als Basis, diese Stellen sind nicht „neu“. Neu ist, was danach auftaucht (3 Tage lang markiert).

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
Mehrseitige Stellenlisten (Paginierung / „Mehr laden“) werden nicht durchblättert.
