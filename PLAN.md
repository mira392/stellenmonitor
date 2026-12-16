# Implementierungsplan (Prompt v3)

1. Gerüst: requirements, .gitignore, firmen.yml (Textformat, mit jedem Editor bearbeitbar)
2. Konfiguration: config/keywords.yml, locations.yml, exclusions.yml
3. Kernlogik: companies, exclusions, scoring, geo
4. Abruf: http (robots, Pausen), extract (JSON/XML/HTML), ats, browser (Playwright)
5. Zustand: store (jobs.json, status.json, "geschlossen", Leerlauf-Schutz)
6. Website: site/index.html, app.js, style.css
7. GitHub Actions: zweimal täglich (07:00/14:00 Berlin), Commit der Daten, Pages-Deployment
8. Tests, Probelauf, README

## Stand (16.12.2026)
Schritte 1-8 umgesetzt; Repository und Seite online (mira392/stellenmonitor), Aktionsversionen auf Node 24 angehoben.
Zeitplan (schedule) ist PAUSIERT bis zur Freigabe durch den Nutzer; nur manuelle Läufe.
Offen: erster automatischer Lauf nach Zeitplan (Guard Sommer-/Winterzeit) noch nicht beobachtet; weitere Firmen ergänzen.

## Entscheidungen
- Passung nur anhand des Titels (Titel, Ort, Link werden erfasst).
- Scoring wird bei jedem Lauf für alle Stellen neu berechnet, Config-Änderungen wirken sofort.
- Ortsstufe 1 = <= 150 km um Bamberg (radius_km in config/locations.yml), Stufe 2 = Wunschstadt (inkl. München), Remote und "Ort unbekannt" als eigene Labels.
- Leere Ergebnisse einer Firma schließen keine Stellen (Schutz gegen kaputte Parser).
- Zeitplan: zwei Cron-Einträge pro Zeitpunkt (UTC) plus Guard über Berliner Ortszeit.
