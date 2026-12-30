import pytest

from jobtracker.config import load_yaml
from jobtracker.gehalt import Gehalt, aus_anzeige


@pytest.fixture(scope="module")
def gehalt():
    return Gehalt(load_yaml("gehalt.yml"))


@pytest.mark.parametrize("text,erwartet", [
    ("Gehalt: 65.000 € bis 80.000 € brutto pro Jahr", "65.000–80.000 €"),
    ("Das Jahresgehalt beträgt mindestens EUR 52.500,-- brutto", "ab 52.500 €"),
    ("Bruttojahresgehalt all-in: 54-75 000 Euro bei 35 Stunden", "54.000–75.000 €"),
    ("Salary range CHF 100'000 - 120'000 per year", "100.000–120.000 CHF"),
    ("Die Vergütung liegt im Bereich von 71.900 EUR Annual bis €100.000", "71.900–100.000 €"),
    ("The salary range is EUR 60,500 to USD 96,800", "60.500–96.800 €"),
    ("salary ranges: £114,400 – £228,800 €123,700 – €247,400", "123.700–247.400 €"),
    ("Vergütung 97600 € - 108500 € IDE", "97.600–108.500 €"),
    ("The annual gross salary will start from € 78.000,00", "ab 78.000 €"),
    ("Gehalt nach Tarif, 91052 Erlangen", ""),
    ("Umsatz von 80.000 € und mehr Gehalt", ""),
    ("Wir haben 40.000 Mitarbeitende und zahlen ein gutes Gehalt", ""),
    ("Monatsgehalt 4.500 € brutto", ""),
    ("Zuschuss zur Vergütung: 50.000 €", ""),
])
def test_aus_anzeige(text, erwartet):
    assert aus_anzeige(text) == erwartet


@pytest.mark.parametrize("ort,stadt,land", [
    ("Nürnberg", True, "DE"), ("Bussnang, Schweiz", False, "CH"), ("Bern", True, "CH"),
    ("Munich, Germany; Torino, Italy", True, "DE"), ("Dubai", False, ""), ("Wien", True, ""), ("Irgendwo", False, ""),
])
def test_land(gehalt, ort, stadt, land):
    assert gehalt.land(ort, stadt) == land


def test_schaetzung_und_vorrang(gehalt):
    s = gehalt.fuer("Projektleiter (m/w/d)", "Nürnberg", True)
    assert s["art"] == "schaetzung" and s["text"].endswith("€") and s["quelle"]
    assert gehalt.fuer("Projektleiter", "Bern", True)["text"].endswith("CHF")
    assert gehalt.fuer("Product Owner", "Bern", True) is None      # keine brauchbare Quelle
    assert gehalt.fuer("Projektleiter", "Dubai", False) is None
    assert gehalt.fuer("Trainee Softwareentwicklung", "Nürnberg", True) is None
    assert gehalt.fuer("Entwicklungsingenieur", "Nürnberg", True)["art"] == "schaetzung"
    assert gehalt.fuer("Electrical Engineer", "Nürnberg", True) is None   # zu allgemein
    assert gehalt.fuer("Projektleiter", "Dubai", False, "70.000 €")["art"] == "anzeige"


def test_tarifspanne(gehalt):
    markt = gehalt.fuer("Projektleiter", "Erlangen", True, "", "Imbus AG")
    tarif = gehalt.fuer("Projektleiter", "Erlangen", True, "", "Siemens Mobility")
    assert "Metalltarif" in tarif["quelle"] and tarif["text"] == "83.100–96.300 €" and "Metalltarif" not in markt["quelle"]
    assert gehalt.fuer("Junior Projektleiter", "Erlangen", True, "", "Siemens")["text"] == "75.200–87.300 €"
    assert gehalt.fuer("Projektleiter", "Bern", True, "", "Siemens")["text"].endswith("CHF")
    assert gehalt.fuer("Projektleiter", "Erlangen", True, "70.000 €", "Siemens")["art"] == "anzeige"
    assert gehalt.fuer("Electrical Engineer", "Erlangen", True, "", "Siemens") is None


def test_firmenwert_vor_marktspanne(gehalt):
    s = gehalt.fuer("Project Manager (m/w/d)", "Nürnberg", True, "", "Saab Deutschland")
    assert s["text"] == "Ø 81.800 €" and "Saab" in s["quelle"] and "3 Angaben" in s["hinweis"]
    assert gehalt.fuer("IT-Projektleiter", "Berlin", True, "", "Deutsche Bahn")["text"] == "Ø 78.900 €"
    assert gehalt.fuer("Projektleiter", "Bussnang, Schweiz", False, "", "Stadler")["text"].endswith("CHF")
    assert "Ø" not in gehalt.fuer("Projektleiter", "Berlin", True, "", "Stadler")["text"]      # Werte gelten nur für die Schweiz
    assert "Ø" not in gehalt.fuer("Test Engineer", "Nürnberg", True, "", "Saab Deutschland")["text"]
    assert gehalt.fuer("Projektleiter", "Berlin", True, "80.000 €", "Deutsche Bahn")["art"] == "anzeige"
