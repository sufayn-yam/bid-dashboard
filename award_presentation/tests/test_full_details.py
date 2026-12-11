"""award_full_details.csv (find_awards.bat) -> correct amount and details on the bid."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from award_intel import source  # noqa: E402


def _details(tmp_path):
    pd.DataFrame([
        {"piid": "47QSWA27P003Q", "sol_no": "47QSSC27Q0005", "winner": "SAVE AGAIN.COM", "winner_uei": "LQ4ANJBX8M67",
         "amount_total": "47690.25", "award_date": "2026-10-02", "completion_date": "2026-12-31", "offers": "5",
         "contract_type": "FIRM FIXED PRICE", "department": "General Services Administration",
         "agency": "Federal Acquisition Service", "office": "GSA/FAS", "source": "USAspending API", "complete": "True",
         "missing": ""},
        {"piid": "47QSWA27P0OTHER", "sol_no": "47QSSC27Q9999", "winner": "OTHER CO", "amount_total": "95380.50",
         "complete": "True"},
    ]).to_csv(tmp_path / "award_full_details.csv", index=False)
    return SimpleNamespace(data_dir=tmp_path)


def test_same_award_counted_once_and_wrong_solicitation_dropped(tmp_path):
    c = _details(tmp_path)
    bids = pd.DataFrame([{"bid_id": "YAMT210114", "sol_key": "47QSSC27Q0005", "status": "Lost",
                          "award_piid": "47QSWA27P003Q; 47QSWA27P003Q; 47QSWA27P0OTHER", "award_total": 143.0,
                          "winners": "SAVE AGAIN.COM; OTHER CO", "office": "Unknown", "offers_received": None}])
    b, info = source.apply_full_details(bids, c)
    r = b.iloc[0]
    assert r["award_total"] == 47690.25 and r["award_piid"] == "47QSWA27P003Q"
    assert r["winners"] == "SAVE AGAIN.COM" and r["winner_uei"] == "LQ4ANJBX8M67"
    assert r["contract_type"] == "FIRM FIXED PRICE" and r["completion_date"] == "2026-12-31"
    assert r["offers_received"] == 5 and r["office"] == "GSA/FAS"
    assert info["applied"] == 1 and info["amount_changed"] == 1


def test_no_file_changes_nothing(tmp_path):
    bids = pd.DataFrame([{"bid_id": "X", "award_piid": "A1", "award_total": 10.0, "status": "Lost"}])
    b, info = source.apply_full_details(bids, SimpleNamespace(data_dir=tmp_path))
    assert b.equals(bids) and info["rows"] == 0


def test_award_found_by_solicitation_links_through_bid_id(tmp_path):
    pd.DataFrame([{"piid": "SPE7M126P0099", "bid_ids": "YAMT2", "sol_no": "SPE7M126Q0001", "winner": "BETA",
                   "amount_total": "1200"}]).to_csv(tmp_path / "award_full_details.csv", index=False)
    bids = pd.DataFrame([{"bid_id": "YAMT2", "sol_key": "SPE7M126Q0001", "status": "Lost", "award_piid": "",
                          "award_total": None, "winners": ""}])
    b, _ = source.apply_full_details(bids, SimpleNamespace(data_dir=tmp_path))
    assert b.iloc[0]["award_total"] == 1200 and b.iloc[0]["winners"] == "BETA"
