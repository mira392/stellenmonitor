from jobtracker import details
from jobtracker.config import load_yaml
from jobtracker.scoring import Scorer


class NoBrowser:
    enabled = False


class Page:
    def __init__(self, text):
        self.text = text


class Client:
    def get(self, url):
        if "kaputt" in url:
            raise RuntimeError("429 too many")
        return Page(f"<main>Backlog, ASPICE und Scrum. {'Text ' * 200}</main>")


def test_bonus_capped_and_failures_marked():
    scorer = Scorer(load_yaml("keywords.yml"), load_yaml("exclusions.yml"))
    store = {k: {"title": "Mitarbeiter", "url": u} for k, u in
             [("a", "https://a.test/1"), ("b", "https://kaputt.test/1"), ("c", "https://kaputt.test/2")]}
    assert details.check(store, ["a", "b", "c"], scorer, Client(), NoBrowser()) == (1, 2)
    assert store["a"]["desc"]["bonus"] == 3
    assert scorer.score("Mitarbeiter", 3)[1] == "mittel"
    assert scorer.score("Konstrukteur", 3)[1] == "niedrig"
    assert store["c"]["desc"]["versuche"] == 0      # nach 429 nicht weiter angefragt


def test_profile():
    scorer = Scorer(load_yaml("keywords.yml"), load_yaml("exclusions.yml"))
    assert scorer.profile("Abgeschlossenes Studium und mehrjährige Berufserfahrung") == "studium"
    assert scorer.profile("Abgeschlossene technische Berufsausbildung, Scrum Master") == "ausbildung"
    assert scorer.profile("Studium oder abgeschlossene Ausbildung") == ""
    assert scorer.score("Mitarbeiter", 0, "studium")[1] == "niedrig"
    assert scorer.score("Projektleiter", 0, "ausbildung")[1] == "mittel"
