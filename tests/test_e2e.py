"""Ende-zu-Ende gegen einen lokalen Testserver (kein echtes Internet)."""
import functools
import http.server
import json
import threading

from jobtracker import main as m
from jobtracker.http import Client


def serve(directory):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def test_full_run(tmp_path, monkeypatch):
    web = tmp_path / "web"
    web.mkdir()
    feed = [
        {"title": "Product Owner Fahrzeugsoftware", "location": "Bamberg", "url": "https://x.test/1"},
        {"title": "Werkstudent Test", "location": "Bamberg", "url": "https://x.test/2"},
        {"title": "Konstrukteur Mechanik", "location": "Berlin", "url": "https://x.test/3"},
        {"title": "Test Engineer HIL", "location": "Bern", "url": "https://x.test/4"},
    ]
    (web / "feed.json").write_text(json.dumps(feed), encoding="utf-8")
    (web / "robots.txt").write_text("User-agent: *\nDisallow: /privat/\n")
    (web / "privat").mkdir()
    (web / "privat" / "feed.json").write_text("[]")
    srv, base = serve(web)

    firmen = tmp_path / "firmen.yml"
    firmen.write_text(
        "firmen:\n"
        f"  - name: Feedfirma\n    feed_url: {base}/feed.json\n"
        f"  - name: Gesperrt\n    feed_url: {base}/privat/feed.json\n",
        encoding="utf-8",
    )
    data, site = tmp_path / "data", tmp_path / "site"
    monkeypatch.setattr(m, "COMPANIES_FILE", firmen)
    monkeypatch.setattr(m, "JOBS", data / "jobs.json")
    monkeypatch.setattr(m, "STATUS", data / "status.json")
    monkeypatch.setattr(m, "SITE_DIR", site)
    monkeypatch.setattr(m, "REPORT_DIR", tmp_path / "report")   # echte Regionsseiten nicht überschreiben
    monkeypatch.setattr(m, "MAX_DETAILS", 0)                    # kein echtes Internet
    monkeypatch.setattr(m, "Client", lambda: Client(delay=(0, 0)))

    try:
        assert m.cmd_run(None, no_browser=True) == 0
    finally:
        srv.shutdown()

    out = json.loads((site / "data" / "jobs.json").read_text(encoding="utf-8"))
    titles = {j["title"]: j for j in out["jobs"]}
    assert set(titles) == {"Product Owner Fahrzeugsoftware", "Konstrukteur Mechanik", "Test Engineer HIL"}
    assert titles["Product Owner Fahrzeugsoftware"]["fit"] == "hoch" and titles["Product Owner Fahrzeugsoftware"]["loc_tier"] == 1
    assert titles["Konstrukteur Mechanik"]["fit"] == "niedrig"
    assert titles["Test Engineer HIL"]["loc_tier"] == 2
    assert all(j["baseline"] for j in out["jobs"])  # erster Lauf: nichts "neu"

    status = json.loads((site / "data" / "status.json").read_text(encoding="utf-8"))
    assert status["Feedfirma"]["count"] == 3 and not status["Feedfirma"]["error"]
    assert "robots" in status["Gesperrt"]["error"] and "last_success" not in status["Gesperrt"]
