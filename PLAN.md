# Implementierungsplan (Prompt v3)

1. Gerüst: requirements, .gitignore, firmen.yml (Textformat, mit jedem Editor bearbeitbar)
2. Konfiguration: config/keywords.yml, locations.yml, exclusions.yml
3. Kernlogik: companies, exclusions, scoring, geo
4. Abruf: http (robots, Pausen), extract (JSON/XML/HTML), ats, browser (Playwright)
5. Zustand: store (jobs.json, status.json, "geschlossen", Leerlauf-Schutz)
6. Website: site/index.html, app.js, style.css
7. GitHub Actions: zweimal täglich (07:00/14:00 Berlin), Commit der Daten, Pages-Deployment
8. Tests, Probelauf, README

## Stand (25.12.2026)
Schritte 1-8 umgesetzt; Repository und Seite online (mira392/stellenmonitor), Aktionsversionen auf Node 24 angehoben.
Zeitplan (schedule) ist PAUSIERT bis zur Freigabe durch den Nutzer; nur manuelle Läufe.

## Firmenliste nach Regionen (firmen.yml)
Pro Region: wirtschaftliche Lage prüfen, Abruf einrichten und testen, danach Pause mit Zusammenfassung.

| Region | Status | aktiv | inaktiv |
|---|---|---|---|
| 1 Bamberg und Umgebung | eingerichtet | 6 | 3 |
| 2 Erlangen und Herzogenaurach | eingerichtet | 9 | 4 |
| 3 Nürnberg und Fürth | eingerichtet | 13 | 6 |
| 4 Oberfranken | eingerichtet | 10 | 4 |
| 5 Würzburg und Schweinfurt | eingerichtet | 5 | 2 |
| 6 München | eingerichtet | 16 | 14 |
| 7 Regensburg und Oberpfalz | eingerichtet | 8 | 1 |
| 8 Freiburg | eingerichtet | 4 | 1 |
| 9 Hamburg | eingerichtet | 8 | 2 |
| 10 Bern (Schweiz) | eingerichtet | 6 | 2 |
| 11 Weitere Regionen (Thüringen u. a.) | eingerichtet | 1 | 0 |
| 12 Überregional | 2 Firmen aktiv | 2 | 0 |

## Offen
- Zeitplan freigeben; erster automatischer Lauf (Guard Sommer-/Winterzeit) noch nicht beobachtet.
- Über die noch unentschiedenen Firmen aus vorschlaege.md entscheiden.

## Entscheidungen
- Passung anhand des Titels. In den Wunschregionen geben Merkmale der Beschreibung höchstens 3 Zusatzpunkte; gespeichert werden nur die Treffer, nicht der Text. Studium plus Berufserfahrung gibt +1, reine Ausbildungsstellen -3. Pro Lauf höchstens 300 Anzeigen (neue zuerst); alles auf einmal per `python -m jobtracker details --alle`.
- Scoring wird bei jedem Lauf für alle Stellen neu berechnet, Config-Änderungen wirken sofort.
- Ortsstufe 1 = <= 150 km um Bamberg (radius_km in config/locations.yml), Stufe 2 = Wunschstadt (inkl. München), Remote und "Ort unbekannt" als eigene Labels.
- Leere Ergebnisse einer Firma schließen keine Stellen (Schutz gegen kaputte Parser).
- Zeitplan: zwei Cron-Einträge pro Zeitpunkt (UTC) plus Guard über Berliner Ortszeit.
