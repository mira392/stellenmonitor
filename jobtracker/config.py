"""Pfade und Laden der Konfigurationsdateien."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
SITE_DIR = ROOT / "site"
REPORT_DIR = ROOT / "Stellenangebote"
APPLICATIONS_DIR = ROOT / "Versendete_Bewerbungen"
COMPANIES_FILE = ROOT / "firmen.yml"


def load_yaml(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}

