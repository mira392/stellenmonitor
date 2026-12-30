import json

import pytest

from jobtracker.config import load_yaml
from jobtracker.companies import load_companies
from jobtracker import extract
from jobtracker.geo import Locator
from jobtracker.main import enrich
from jobtracker.scoring import Scorer
from jobtracker.store import job_id, merge_company


@pytest.fixture(scope="module")
def scorer():
    return Scorer(load_yaml("keywords.yml"), load_yaml("exclusions.yml"), load_yaml("synonyme.yml"))


@pytest.fixture(scope="module")
def locator():
    return Locator(load_yaml("locations.yml"))


@pytest.mark.parametrize("title", [
    "Werkstudent Softwaretest (m/w/d)", "Werkstudierende - Releasemanagement", "Praktikum Qualitätssicherung", "Bachelorarbeit Fahrzeugtest",
    "Masterarbeit im Bereich Validierung", "Ausbildung zum Mechatroniker", "Working Student QA",
    "Duales Studium Maschinenbau", "Internship Systems Engineering", "Thesis: HIL Testing",
])
def test_excluded(scorer, title):
    assert scorer.is_excluded(title)


@pytest.mark.parametrize("title", [
    "Senior Test Engineer (m/w/d)", "Trainee Product Owner", "Internal Audit Manager", "Systems Engineer ADAS",
])
def test_not_excluded(scorer, title):
    assert not scorer.is_excluded(title)


@pytest.mark.parametrize("title,fit", [
    ("Product Owner Fahrzeugsoftware (m/w/d)", "hoch"),
    ("Softwaretester HIL", "hoch"),
    ("Systems Engineer Antrieb", "hoch"),
    ("QA Engineer", "hoch"),
    ("Projektleiter Entwicklung", "hoch"),
    ("Konstrukteur Mechanik (m/w/d)", "niedrig"),
    ("Mitarbeiter Fertigung Montage", "niedrig"),
    ("Buchhalter", "niedrig"),
])
def test_fit(scorer, title, fit):
    assert scorer.score(title)[1] == fit


@pytest.mark.parametrize("title,rolle", [
    ("Softwaretester (m/w/d)", "Softwaretest"), ("Testmanagerin", "Softwaretest"),
    ("Product Owner", "Product Owner"), ("Produktmanager:in", "Product Owner"),
    ("Produktverantwortlicher", "Product Owner"), ("Projektingenieur", "Product Owner"),
    ("Projektingenieur", "Projektleitung"), ("Teilprojektleiter", "Projektleitung"),
])
def test_synonyme_gleich_bewertet(scorer, title, rolle):
    assert rolle in scorer.roles(title)
    assert scorer.score(title)[1] == "hoch"


def test_synonyme_zaehlen_nicht_doppelt(scorer):
    assert scorer.score("Projektleiter")[0] == 5            # Stichwort und Rolle: nicht 10
    assert scorer.score("Projektleiter Hochbau")[0] == 3    # Abzug gilt weiter
    assert scorer.roles("Buchhalter") == []


def test_suchwort_im_link_erzeugt_keine_dublette():
    a, b = ("https://x.test/job/1/?keyword=" + k for k in ("Test", "Product+Owner"))
    assert job_id("F", a) == job_id("F", b) == job_id("F", "https://x.test/job/1/")
    assert job_id("F", "https://x.test/job?jobId=1") != job_id("F", "https://x.test/job?jobId=2")


def test_portal_links_nutzen_synonyme():
    from jobtracker.report import portal_links

    labels = [label for label, _ in portal_links("Bamberg", False)]
    assert "Indeed: Testmanager" in labels and "Indeed: Produktmanager" in labels
    assert len(labels) == len(set(labels))


def test_qa_is_whole_word(scorer):
    assert scorer.score("Qabc Manager")[0] == 0


def test_locations(locator):
    assert locator.analyze("Nürnberg").tier == 1
    assert locator.analyze("Munich, Germany").cities == ["München"]   # Alias erkannt
    assert locator.analyze("Munich, Germany").tier == 2               # 202 km: außerhalb 150 km, aber Wunschstadt
    assert locator.analyze("Leipzig").tier == 0                       # ~192 km, keine Wunschstadt
    assert locator.analyze("Regensburg").tier == 1                    # ~131 km: noch im Umkreis
    assert locator.analyze("Würzburg").tier == 1                      # Wunschstadt, aber im Umkreis
    assert locator.analyze("Hamburg").tier == 2
    assert locator.analyze("Bern, Schweiz").tier == 2
    assert locator.analyze("Berlin").tier == 0
    assert locator.analyze("Frankfurt am Main").cities == ["Frankfurt"]
    assert locator.analyze("Deutschland").tier == 0
    assert locator.analyze("").known is False
    assert locator.analyze("", hint="Bamberg").tier == 1
    assert locator.analyze("Remote (Germany)").remote
    assert locator.analyze("Berlin", title="Test Engineer (remote)").remote


def test_distance_bamberg_hamburg(locator):
    assert 380 < locator.analyze("Hamburg").distance_km < 420


def test_enrich(scorer, locator):
    j = {"id": "x", "title": "Product Owner", "location": "Bamberg", "url": "https://a/b"}
    e = enrich(j, scorer, locator, "")
    assert (e["fit"], e["loc_tier"]) == ("hoch", 1)
    assert enrich({**j, "title": "Werkstudent PO"}, scorer, locator, "") is None


def test_store_merge_lifecycle():
    store = {}
    a = {"id": job_id("F", "https://x/1"), "title": "A", "location": "", "url": "https://x/1"}
    b = {"id": job_id("F", "https://x/2"), "title": "B", "location": "", "url": "https://x/2"}
    s = merge_company(store, "F", [a, b], "2026-01-01", baseline=True)
    assert s["new"] == 2 and store[a["id"]]["baseline"]
    s = merge_company(store, "F", [a], "2026-01-02", baseline=False)
    assert s["closed"] == 1 and store[b["id"]]["status"] == "geschlossen"
    assert store[a["id"]]["first_seen"] == "2026-01-01" and store[a["id"]]["last_seen"] == "2026-01-02"
    s = merge_company(store, "F", [a, b], "2026-01-03", baseline=False)
    assert s["reopened"] == 1 and store[b["id"]]["status"] == "offen"
    assert merge_company(store, "Other", [], "2026-01-03", False)["closed"] == 0


def test_job_id_ignores_fragment_and_trailing_slash():
    assert job_id("F", "https://x/y/#a") == job_id("F", "https://X/y")


def test_parse_json_greenhouse_like():
    data = {"jobs": [{"title": "QA Engineer", "location": {"name": "Bamberg"}, "absolute_url": "https://x/1"}]}
    assert extract.parse_json(json.dumps(data)) == [extract.RawJob("QA Engineer", "Bamberg", "https://x/1")]


def test_parse_rss():
    xml = "<rss><channel><item><title>PO</title><link>https://x/p</link></item></channel></rss>"
    assert extract.parse_feed(xml)[0].title == "PO"


def test_xml_entity_bomb_rejected():
    bomb = '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><rss><item><title>&x;</title><link>https://x</link></item></rss>'
    with pytest.raises(Exception):
        extract.parse_xml(bomb)


def test_parse_html_jsonld():
    html = '''<script type="application/ld+json">{"@type":"JobPosting","title":"Tester","url":"https://x/t",
    "jobLocation":{"address":{"addressLocality":"Würzburg","addressCountry":"DE"}}}</script>'''
    j = extract.parse_html(html, "https://x/")[0]
    assert j.title == "Tester" and "Würzburg" in j.location


def test_parse_html_selector_and_heuristic():
    html = '<ul><li class="j"><h3>Test Manager</h3><a href="/job/1">x</a><span class="o">Fürth</span></li></ul>'
    j = extract.parse_html(html, "https://x/", "li.j", "h3", ".o")[0]
    assert (j.title, j.location, j.url) == ("Test Manager", "Fürth", "https://x/job/1")
    h = '<a href="/jobs/42">Senior Test Engineer</a><a href="/jobs">Alle Jobs</a><a href="javascript:x()">Systems Engineer</a>'
    assert [x.url for x in extract.parse_html(h, "https://x/jobs")] == ["https://x/jobs/42"]


def test_heuristic_ignores_share_and_nav_links():
    html = (
        '<a href="https://jobs.x.de/de/JobDetail/533268">Application Engineer Protection</a>'
        '<a href="https://www.facebook.com/sharer?u=https%3A%2F%2Fjobs.x.de%2FJobDetail%2F533268">Facebook share job</a>'
        '<a href="https://jobs.x.de/de/externaljobs/Home">Stellensuche und Jobs</a>'
        '<a href="https://jobs.x.de/de/jobs/info">Test Manager (m/w/d)</a>'
        '<a href="https://jobs.x.de/de/jobs/faq">Häufig gestellte Fragen</a>'
    )
    urls = [j.url for j in extract.parse_html(html, "https://jobs.x.de/de/jobs")]
    assert urls == ["https://jobs.x.de/de/JobDetail/533268", "https://jobs.x.de/de/jobs/info"]


def test_next_page_url():
    html = '<a href="/p?o=6">Weiter &gt;&gt;</a><a href="/other">Zurück</a>'
    assert extract.next_page_url(html, "https://x.de/p", 'a:-soup-contains("Weiter")') == "https://x.de/p?o=6"
    assert extract.next_page_url("<p>keine</p>", "https://x.de/p", "a.next") == ""


def test_pagination_and_multiple_urls():
    from jobtracker.fetch import _crawl
    from jobtracker.models import Company
    pages = {
        "https://x.de/a": '<li class="j"><a href="/job/1">Test Engineer 1</a></li><a class="n" href="/a2">weiter</a>',
        "https://x.de/a2": '<li class="j"><a href="/job/2">Test Engineer 2</a></li><a class="n" href="/a3">weiter</a>',
        "https://x.de/a3": '<li class="j"><a href="/job/3">Test Engineer 3</a></li>',
        "https://x.de/b": '<li class="j"><a href="/job/1">Test Engineer 1</a></li><li class="j"><a href="/job/9">QA Nine</a></li>',
    }
    c = Company(name="X", urls=["https://x.de/a", "https://x.de/b"], css_selektor="li.j",
                weiter_selektor="a.n", max_seiten=2)
    jobs = _crawl(c, pages.__getitem__)
    assert [j.url for j in jobs] == ["https://x.de/job/1", "https://x.de/job/2", "https://x.de/job/9"]  # max 2 Seiten, dedupe


def test_load_companies_url_list_and_pages(tmp_path):
    p = tmp_path / "f.yml"
    p.write_text("firmen:\n  - name: A\n    karriereseite_url: [https://a.de/1, https://a.de/2, 'ftp://x']\n"
                 "    max_seiten: 99\n  - name: B\n    karriereseite_url: https://b.de\n    max_seiten: abc\n", encoding="utf-8")
    cs, warn = load_companies(p)
    assert cs[0].urls == ["https://a.de/1", "https://a.de/2"] and cs[0].max_seiten == 50
    assert cs[1].max_seiten == 1 and any("max_seiten" in w for w in warn)


def test_relevant_unresolved():
    from jobtracker.main import relevant_unresolved
    assert relevant_unresolved("Möhrendorf") and relevant_unresolved("Foo , Bayern , Germany")
    assert not relevant_unresolved("Pune , Maharashtra , India")
    assert not relevant_unresolved("Mehrere Standorte")


def test_sf_slug_parsing():
    from jobtracker.ats import parse_sf_slug
    assert parse_sf_slug("Bochum-Kfz-Mechatroniker-%28mwd%29-am-Standort-Bochum-44805") == ("Kfz Mechatroniker (mwd) am Standort Bochum", "Bochum")
    assert parse_sf_slug("Villach-KFZ-MechanikerIn-%28mwd%29-9500") == ("KFZ MechanikerIn (mwd)", "Villach")
    assert parse_sf_slug("Bad-Hersfeld-Test-Engineer-%28mwd%29-36251") == ("Test Engineer (mwd)", "Bad Hersfeld")
    assert parse_sf_slug("Ausbildung-Foo-%28mwd%29-2027")[1] == ""          # 2027 ist ein Jahr, keine PLZ
    t, loc = parse_sf_slug("Kfz-Mechatroniker-%28mwd%29-am-Standort-Freiburg")  # ohne PLZ: Ort aus dem Titel
    assert loc == "Freiburg"


def test_workday_paging():
    from jobtracker.ats import fetch_ats

    class Resp:
        def __init__(self, d): self.d = d
        def json(self): return self.d

    class FakeClient:
        def __init__(self): self.calls = []
        def post_json(self, url, payload):
            self.calls.append((url, payload["offset"]))
            off = payload["offset"]
            n = 20 if off < 40 else 5
            return Resp({"total": 45 if off == 0 else 0,
                         "jobPostings": [{"title": f"Job {off + i}", "externalPath": f"/job/X/J{off + i}",
                                          "locationsText": "Nürnberg"} for i in range(n)]})
    c = FakeClient()
    jobs = fetch_ats(c, "workday", "datev/wd3/Datev_Careers")
    assert len(jobs) == 45 and [o for _, o in c.calls] == [0, 20, 40]
    assert jobs[0].url == "https://datev.wd3.myworkdayjobs.com/de-DE/Datev_Careers/job/X/J0" and jobs[0].location == "Nürnberg"
    import pytest as _p
    with _p.raises(ValueError):
        fetch_ats(c, "workday", "evil.com/../x")


def test_ignored_locations(locator):
    assert locator.is_ignored("Arnheim") and not locator.is_ignored("Möhrendorf")


def test_rejects_non_http_urls():
    data = json.dumps([{"title": "Evil", "url": "javascript:alert(1)"}])
    assert extract.parse_json(data) == []


def test_load_companies(tmp_path):
    p = tmp_path / "f.yml"
    p.write_text(
        "firmen:\n"
        "  - {name: A, karriereseite_url: \"https://a.de/jobs\"}\n"
        "  - {name: B, karriereseite_url: \"ftp://b\"}\n"
        "  - {name: C, karriereseite_url: \"https://c.de\", aktiv: nein}\n"
        "  - {name: D, karriereseite_url: \"https://d.de\", aktiv: false}\n"
        "  - {name: E, feed_url: \"https://e.de/f.json\", feeed_url: x}\n"
        "  - {karriereseite_url: \"https://ohne-name.de\"}\n", encoding="utf-8")
    cs, warn = load_companies(p)
    assert [c.name for c in cs] == ["A", "E"]
    assert any("ftp://b" in w for w in warn) and any("feeed_url" in w for w in warn) and any("ohne" in w for w in warn)


def test_parse_phenom():
    from jobtracker.ats import parse_phenom

    html = ('x "eagerLoadRefineSearch":{"totalHits":12,"data":{"jobs":[{"title":"Project Engineer",'
            '"jobId":"P-1","multi_location":["Erlangen, Germany"]}]}} ;')
    jobs, count, total = parse_phenom(html, "https://h/global/en")
    assert (count, total) == (1, 12)
    assert (jobs[0].location, jobs[0].url) == ("Erlangen, Germany", "https://h/global/en/job/P-1")


def test_phenom_country_filter():
    from jobtracker.ats import fetch_ats

    class Fake:
        def post_json(self, url, payload, check_robots=False):
            assert (url, check_robots) == ("https://h.de/widgets", True)
            assert payload["selected_fields"] == {"country": ["Germany"]} and payload["lang"] == "en_global"
            jobs = [{"title": f"Job {payload['from']}", "jobId": f"P-{payload['from']}", "location": "Erlangen"}]

            class R:
                def json(self):
                    return {"refineSearch": {"totalHits": 2, "data": {"jobs": jobs}}}

            return R()

    jobs = fetch_ats(Fake(), "phenom", "h.de/global/en?country=Germany")
    assert [j.url for j in jobs] == ["https://h.de/global/en/job/P-0", "https://h.de/global/en/job/P-1"]


def test_parse_json_schema_datafeed():
    data = {"dataFeedElement": [{"@type": "DataFeedItem", "item": {"title": "QA Engineer", "url": "https://x/1"}}]}
    assert extract.parse_json(json.dumps(data)) == [extract.RawJob("QA Engineer", "", "https://x/1")]


def test_selector_row_with_data_href():
    html = '<table><tr data-href="/job/1"><td class="t">QA Engineer</td></tr></table>'
    jobs = extract.parse_html(html, "https://x/", "tr[data-href]", "td.t")
    assert jobs == [extract.RawJob("QA Engineer", "", "https://x/job/1")]


def test_wish_city_radius():
    cfg = {"center": {"lat": 49.89, "lon": 10.89}, "radius_km": 10, "wish_cities": ["München"], "wish_radius_km": 15,
           "cities": {"München": [48.1351, 11.582], "Garching": [48.2489, 11.651], "Augsburg": [48.3705, 10.8978]}}
    loc = Locator(cfg)
    assert loc.analyze("Garching").tier == 2
    assert loc.analyze("Augsburg").tier == 0


def test_parse_json_matched_object_descriptor():
    data = {"SearchResultItems": [{"MatchedObjectDescriptor": {
        "PositionTitle": "QA Engineer", "PositionURI": "https://x/1",
        "PositionLocation": [{"CountryName": "Deutschland", "CityName": "Hamburg"}]}}]}
    assert extract.parse_json(json.dumps(data)) == [extract.RawJob("QA Engineer", "Hamburg", "https://x/1")]


def test_selector_ignores_screenreader_text():
    html = '<ul><li><a href="/job/1">QA Engineer<span class="bite-sr-only"> (neuer Tab)</span></a></li></ul>'
    assert extract.parse_html(html, "https://x/", "li")[0].title == "QA Engineer"


def test_workday_location_from_path():
    from jobtracker.ats import fetch_ats

    class Antwort:
        def json(self):
            return {"total": 1, "jobPostings": [
                {"title": "QA Engineer", "locationsText": "2 Standorte", "externalPath": "/job/Bern/QA_1"}]}

    class Fake:
        def post_json(self, url, payload):
            return Antwort()

    assert fetch_ats(Fake(), "workday", "a/wd3/b")[0].location == "Bern (2 Standorte)"


def test_posting_date_is_read():
    assert extract.parse_date("2026-09-01T10:00:00+02:00") == "2026-09-01"
    assert extract.parse_date("Tue, 01 Sep 2026 10:00:00 GMT") == "2026-09-01"
    assert extract.parse_date("Posted 30+ Days Ago") == ""
    data = [{"title": "QA Engineer", "url": "https://x/1", "datePosted": "2026-09-01"}]
    assert extract.parse_json(json.dumps(data))[0].posted == "2026-09-01"


def test_old_jobs_are_low_priority():
    from datetime import date, timedelta
    scorer = Scorer({"plus": {"*test": 4}, "thresholds": {"hoch": 4, "max_alter_tage": 61}}, {})
    loc = Locator({"center": {"lat": 0, "lon": 0}, "cities": {"X": [0, 0]}})
    base = {"title": "Tester", "location": "", "first_seen": date.today().isoformat()}
    assert enrich(base, scorer, loc, "")["fit"] == "hoch"
    old = enrich({**base, "posted": (date.today() - timedelta(days=90)).isoformat()}, scorer, loc, "")
    assert old["fit"] == "niedrig" and old["old"]


def test_region_zuordnung():
    from jobtracker.config import COMPANIES_FILE, load_yaml
    from jobtracker.geo import Locator
    from jobtracker.report import assign, company_regions

    regions = load_yaml("regions.yml")["regionen"]
    loc = Locator(load_yaml("locations.yml"))

    def nr(ort, hint="", home=None):
        return assign({"location": ort}, regions, loc, hint, home)

    assert nr("91301 Forchheim, Germany") == [1]
    assert nr("Erlangen; München") == [2, 6]
    assert nr("Coburg") == [4]
    assert nr("Berlin") == [12]
    assert nr("Deutschland", "Bamberg", 1) == [12]
    assert nr("", "Nürnberg") == [3]
    assert nr("", "Maulburg", 8) == [8]
    assert company_regions(COMPANIES_FILE.read_text(encoding="utf-8-sig"))["medatixx"] == 1


def test_applied_jobs_are_marked(tmp_path):
    from datetime import date

    from jobtracker.report import _table, applications, applied_on

    (tmp_path / "Muster_AG" / "2026-01-15_123456_Product_Owner").mkdir(parents=True)
    (tmp_path / "Muster_AG" / "123457_Entwurf").mkdir()
    apps = applications(tmp_path)
    assert apps == [("Muster_AG", "123456", date(2026, 1, 15))]
    assert applications(tmp_path / "fehlt") == []

    job = {"company": "Muster AG", "url": "https://example.org/job/123456", "title": "PO",
           "location": "Erlangen", "fit": "hoch", "first_seen": "2026-12-01"}
    assert applied_on(job, apps) == date(2026, 1, 15)
    assert applied_on({**job, "url": job["url"] + "9"}, apps) is None
    assert applied_on({**job, "company": "Andere"}, apps) is None
    html = _table([{**job, "beworben": date(2026, 1, 15)}], {}, date(2026, 12, 30))
    assert "Beworben am 15.01.2026" in html and "class=app" in html
