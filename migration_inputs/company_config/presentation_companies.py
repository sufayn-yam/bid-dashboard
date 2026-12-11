"""
companies.py - one profile per company. Both dashboards live in the same award_presentation folder.

Folder layout this app expects (relative to this folder, read-only):
    C:\\bid-dashboard\\                  YAM TECH dashboard (core\\data.py), data in  C:\\bid-dashboard\\data
    C:\\bid-dashboard\\amafhh\\           AMAFHH dashboard (core\\data.py), data in   C:\\bid-dashboard\\data\\amafhh
    C:\\bid-dashboard\\award_presentation\\   this app. Writes ONLY to award_presentation\\data\\<company>\\
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]                     # ...\award_presentation
BID_ROOT = Path(os.environ.get("BID_DASHBOARD_ROOT", APP_DIR.parent)).resolve()   # ...\bid-dashboard


@dataclass(frozen=True)
class Company:
    key: str                 # "amafhh" / "yam"
    name: str                # display name
    legal_name: str          # company whose awards count as wins
    dashboard_root: Path     # folder that holds the dashboard's core\data.py
    data_dir: Path           # the dashboard's data folder (read-only for us)
    bid_prefix: str
    # Set-aside certifications the company HOLDS (e.g. ("SDVOSB", "8(a)")). Losses on set-asides we qualify for are
    # then NOT explained as eligibility problems. Edit here if needed.
    certifications: tuple = ()

    @property
    def out_dir(self) -> Path:
        """Our own writable folder (supplement, validation, workflow, settings)."""
        p = APP_DIR / "data" / self.key
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def source_short(self) -> str:
        return f"Source: {self.name} bid sheet + SAM.gov/USAspending awards"

    @property
    def source(self) -> str:
        return (f"Source: {self.name} bid sheet (Submitted_Bids) + SAM.gov award notices + USAspending.gov, "
                f"as resolved by the {self.name} bid dashboard")


COMPANIES = {
    "amafhh": Company("amafhh", "AMAFHH", "AMAFHH", BID_ROOT / "amafhh", BID_ROOT / "data" / "amafhh", "AMF",
                      certifications=("Small Business",)),
    "yam": Company("yam", "YAM TECH", "YAM TECH LLC", BID_ROOT, BID_ROOT / "data", "YAMT",
                   certifications=("Small Business",)),
}


def get(key: str) -> Company:
    return COMPANIES[key]
