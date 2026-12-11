"""Unit tests for the KPI engine and master-table rules (synthetic data only)."""
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("BID_DASHBOARD_ROOT", str(Path(__file__).resolve().parent / "_tmp_root"))

from award_intel import companies, filters, insights, kpi  # noqa: E402
from award_intel import master as M  # noqa: E402
from fixture import fake_bids  # noqa: E402

C = companies.get("amafhh")
NOSUP = pd.DataFrame(columns=M.SUPPLEMENT_COLS)


def row(**kw):
    base = dict(bid_id="X1", sol_no="S1", sol_key="S1", item="i", title="t", agency="A", sub_tier="s", office="o",
                naics="332510", psc="5340", set_aside="None", first_posted=pd.Timestamp("2026-01-01"),
                deadline=pd.Timestamp("2026-01-15"), bid_date=pd.Timestamp("2026-01-15"),
                award_date=pd.Timestamp("2026-02-15"), agent="Eric", approved_by="", status="Lost", gross_sales=100.0,
                cost=90.0, gross_profit=10.0, award_total=100.0, price_gap_pct=0.0, price_review="", award_quality="",
                winners="ACME LLC", winner_count=1, offers_received=3, award_piid="", amount_source="", loss_reason="",
                data_flag="", link="", award_link="", note="")
    base.update(kw)
    return base


def build(rows, sup=NOSUP):
    return M.build(pd.DataFrame(rows), C, supplement=sup)


# ---------------- rates and denominators ----------------
def test_zero_denominators():
    assert np.isnan(kpi.rate(0, 0))
    assert np.isnan(kpi.safe_div(5, 0))
    m = build([row(bid_id="A", status="Open", award_total=np.nan, price_gap_pct=np.nan, winners="")])
    k = kpi.kpis(m)
    assert k["decided"] == 0 and np.isnan(k["win_rate"]) and np.isnan(k["bids_per_win"])


def test_win_rate_excludes_pending_and_cancelled():
    rows = [row(bid_id="W", status="Won", winners="US", award_piid="P1"), row(bid_id="L", status="Lost", sol_key="S2"),
            row(bid_id="P", status="Open", sol_key="S3", award_total=np.nan), row(bid_id="C", status="Cancelled", sol_key="S4", award_total=np.nan)]
    k = kpi.kpis(build(rows))
    assert (k["won"], k["lost"], k["decided"], k["pending"], k["cancelled"]) == (1, 1, 2, 1, 1)
    assert k["win_rate"] == 50.0 and k["bids_per_win"] == 2.0
    assert k["cancel_rate"] == 25.0


def test_missing_prices_are_not_zero():
    m = build([row(bid_id="A", gross_sales=np.nan, price_gap_pct=np.nan), row(bid_id="B", sol_key="S2", gross_sales=np.nan,
                                                                              price_gap_pct=np.nan)])
    k = kpi.kpis(m)
    assert np.isnan(k["bid_value"])           # unknown, not $0
    assert not m["price_comparable"].any()
    assert (m["price_position"] == "UNKNOWN").all()


# ---------------- price gap, near miss ----------------
@pytest.mark.parametrize("ours,win,pos,near", [
    (100.0, 100.0, "EQUAL", True), (104.99, 100.0, "HIGHER", True), (105.0, 100.0, "HIGHER", False),
    (95.0, 100.0, "LOWER", False), (100.5, 100.0, "HIGHER", True)])
def test_near_miss_boundaries(ours, win, pos, near):
    m = build([row(gross_sales=ours, award_total=win, price_gap_pct=(ours - win) / win * 100)])
    assert m.iloc[0]["price_position"] == pos
    assert bool(m.iloc[0]["near_miss"]) is near
    assert m.iloc[0]["price_gap_pct"] == pytest.approx((ours - win) / win * 100)


def test_negative_gap_is_lower_priced_not_near_miss():
    m = build([row(gross_sales=90.0, award_total=100.0, price_gap_pct=-10.0)])
    r = m.iloc[0]
    assert r["lower_priced_loss"] and not r["near_miss"]
    assert r["loss_code"] in ("COMPLIANCE", "INCUMBENT", "OUTSIDE JURISDICTION") and r["loss_confidence"] == "Confirmed"
    assert r["loss_reason"]


def test_exact_price_subgroup():
    m = build([row(gross_sales=100.0, award_total=100.0)])
    assert m.iloc[0]["exact_price_loss"] and m.iloc[0]["near_miss"]


def test_partial_award_not_comparable():
    m = build([row(winners="ACME LLC; BETA INC", winner_count=2, gross_sales=101.0, price_gap_pct=1.0)])
    r = m.iloc[0]
    assert r["partial_award"] and not r["price_comparable"] and not r["near_miss"] and r["price_position"] == "UNKNOWN"


def test_dashboard_price_review_blocks_comparison():
    m = build([row(price_review="Multiple awardees or extreme price difference", price_gap_pct=np.nan, gross_sales=101.0)])
    assert not m.iloc[0]["price_comparable"]


# ---------------- loss reason confidence ----------------
def test_higher_price_is_inferred_not_confirmed():
    m = build([row(gross_sales=120.0, price_gap_pct=20.0)])
    assert m.iloc[0]["loss_code"] == "PRICE" and m.iloc[0]["evidence_strength"] == "Strong"
    assert "20.0% higher" in m.iloc[0]["loss_reason"]


def test_management_entry_is_confirmed():
    sup = pd.DataFrame([{**{c: "" for c in M.SUPPLEMENT_COLS}, "bid_id": "X1", "loss_code": "COMPLIANCE",
                         "loss_confidence": "Confirmed"}])
    assert build([row()], sup).iloc[0]["loss_confidence"] == "Confirmed"
    sup.loc[0, "evidence_source"] = "CO debrief email 2026-02-20"
    r = build([row()], sup).iloc[0]
    assert r["loss_code"] == "COMPLIANCE" and r["loss_confidence"] == "Confirmed"


# ---------------- competition ----------------
@pytest.mark.parametrize("offers,level,band", [(1, "Low (1–3)", "1 offer"), (3, "Low (1–3)", "3 offers"),
                                               (4, "Medium (4–6)", "4–6 offers"), (6, "Medium (4–6)", "4–6 offers"),
                                               (7, "High (7+)", "7–10 offers"), (21, "High (7+)", "> 20 offers"),
                                               (np.nan, "Unknown", "Unknown")])
def test_competition_thresholds(offers, level, band):
    r = build([row(offers_received=offers)]).iloc[0]
    assert r["competition_level"] == level and r["offer_band"] == band


# ---------------- duplicates and award value ----------------
def test_duplicates_counted_once():
    m = build([row(bid_id="A"), row(bid_id="A"), row(bid_id="B")])   # A twice; B same sol+bidder+price as A
    assert int(m["duplicate"].sum()) == 2
    assert kpi.kpis(kpi.base(m))["bids"] == 1


def kpis_val(m):
    return kpi.kpis(m)["awarded_value"]


def test_awarded_value_not_double_counted():
    m = build([row(bid_id="A", status="Won", winners="US", award_piid="P1", award_total=500.0),
               row(bid_id="B", sol_key="S2", status="Won", winners="US", award_piid="P1", award_total=500.0, gross_sales=99.0)])
    assert kpis_val(m) == 500.0                            # same award ID twice -> counted once, not added up


# ---------------- bidders ----------------
def test_bidder_eligibility_threshold():
    rows = [row(bid_id=f"E{i}", sol_key=f"E{i}", agent="Eric", gross_sales=100.0 + i) for i in range(20)]
    rows += [row(bid_id=f"H{i}", sol_key=f"H{i}", agent="Henry", gross_sales=100.0 + i) for i in range(19)]
    rows += [row(bid_id=f"HP{i}", sol_key=f"HP{i}", agent="Henry", status="Open", award_total=np.nan, gross_sales=1.0 + i)
             for i in range(5)]
    bt = kpi.bidders(build(rows)).set_index("Bidder")
    assert bt.loc["Eric", "Eligible"] and not bt.loc["Henry", "Eligible"]
    assert bt.loc["Henry", "Over 20 submitted"]                # 24 submitted but only 19 decided


def test_competitor_names_normalized():
    m = build([row(bid_id="A", winners="ACME LLC"), row(bid_id="B", sol_key="S2", winners="Acme, L.L.C.", gross_sales=50.0)])
    co = kpi.competitors(m)
    assert len(co) == 1 and co.iloc[0]["Wins against us"] == 2


# ---------------- fiscal year ----------------
def test_previous_fiscal_year():
    assert filters.previous_fy(date(2026, 12, 8)) == 2026
    assert filters.fy_range(2026) == (date(2025, 10, 1), date(2026, 9, 30))
    assert filters.previous_fy(date(2026, 9, 30)) == 2025


def test_filters_apply_period():
    m = M.build(fake_bids(), C, supplement=NOSUP)
    d = filters.apply(m, {"start": date(2026, 1, 1), "end": date(2026, 3, 31)})
    assert d["report_date"].between(pd.Timestamp("2026-01-01"), pd.Timestamp("2026-03-31")).all()


# ---------------- scenario, recommendations, bid score ----------------
def test_scenario_is_monotonic():
    m = M.build(fake_bids(), C, supplement=NOSUP)
    sc = kpi.scenario(m)
    assert sc["Gaps closed"].is_monotonic_increasing


def test_recommendations_carry_required_fields():
    m = M.build(fake_bids(), C, supplement=NOSUP)
    rc = insights.company_recommendations(m)
    need = {"Finding", "Supporting KPI", "Sample size", "Current", "Proposed target", "Corrective action",
            "Responsible role", "Priority", "Timeline", "Expected benefit", "Measurement", "Evidence confidence"}
    assert need <= set(rc.columns) and len(rc) > 0


def test_bid_score_override():
    m = M.build(fake_bids(), C, supplement=NOSUP)
    r = insights.bid_score(m, {"naics": "332510", "agency": "VA", "eligible": False, "compliant": True, "offers": 1,
                               "quotes": 3, "window": 20, "margin": 20, "price_vs_winners": -5},
                           insights.DEFAULT_WEIGHTS, insights.DEFAULT_BANDS)
    assert r["label"].startswith("No-Bid") and r["score"] > 50


def test_spreadsheet_injection_sanitized():
    from award_intel.fmt import sanitize
    d = sanitize(pd.DataFrame({"a": ["=HYPERLINK(1)", "ok", "+1", "@x"]}))
    assert list(d["a"]) == ["'=HYPERLINK(1)", "ok", "'+1", "'@x"]


def test_price_availability_says_which_side_is_missing():
    m = build([row(bid_id="A", sol_no="S1", sol_key="S1", gross_sales=None),
               row(bid_id="B", sol_no="S2", sol_key="S2", award_total=None, price_gap_pct=None),
               row(bid_id="C", sol_no="S3", sol_key="S3", gross_sales=None, award_total=None, price_gap_pct=None),
               row(bid_id="D", sol_no="S4", sol_key="S4")])
    got = dict(zip(m["bid_id"], m["price_availability"]))
    assert got["A"] == "Our price missing" and got["B"] == "Winning price missing"
    assert got["C"] == "Both prices missing" and got["D"] == "Both prices available"
    t = kpi.price_position_table(m)
    assert "Our price missing" in set(t["Category"]) and int(t["Lost bids"].sum()) == 4


def _award_csv(tmp_path):
    rows = [("W912JA25PA021", "0", "9/26/2025", "$142,531", "Department of Defense", "Department of the Army"),
            ("N6134026P1026", "0", "8/19/2026", "$67,588", "Department of Defense", "Department of the Navy"),
            ("W50S9226PA004", "0", "8/11/2026", "$40,704", "Department of Defense", "Department of the Army"),
            ("W911S226PA634", "0", "6/10/2026", "$39,108", "Department of Defense", "Department of the Army"),
            ("N0042126P1116", "0", "4/20/2026", "$34,250", "Department of Defense", "Department of the Navy"),
            ("SPMYM326P3131", "0", "8/11/2026", "$19,200", "Department of Defense", "Defense Logistics Agency"),
            ("70B02C25P00000575", "0", "9/22/2025", "$18,849", "Department of Homeland Security", "U.S. Customs and Border Protection"),
            ("140P6426P0056", "0", "8/20/2026", "$14,352", "Department of the Interior", "National Park Service"),
            ("N0018925PG090", "0", "9/11/2025", "$11,485", "Department of Defense", "Department of the Navy"),
            ("70B03C25P00000469", "0", "8/19/2025", "$7,004", "Department of Homeland Security", "U.S. Customs and Border Protection"),
            ("W911S226PA634", "P00001", "7/1/2026", "--", "Department of Defense", "Department of the Army"),
            ("W911S226PA634", "P00003", "8/6/2026", "--", "Department of Defense", "Department of the Army"),
            ("W912JA25PA021", "P00001", "1/30/2026", "--", "Department of Defense", "Department of the Army"),
            ("N0042126P1116", "P00001", "8/20/2026", "--", "Department of Defense", "Department of the Navy"),
            ("W911S226PA634", "P00002", "7/8/2026", "--", "Department of Defense", "Department of the Army"),
            ("W912JA25PA021", "P00002", "8/26/2026", "--", "Department of Defense", "Department of the Army")]
    d = pd.DataFrame(rows, columns=["Award ID", "Modification Number", "Action Date", "Transaction Amount",
                                    "Awarding Agency", "Awarding Sub Agency"])
    d.insert(2, "Recipient Name", "AMAFHH, INC")
    d["Award Type"] = "PURCHASE ORDER"
    folder = tmp_path / "data" / "amafhh" / "input" / "awards"
    folder.mkdir(parents=True)
    d.to_csv(folder / "usaspending.csv", index=False)
    return tmp_path


def test_award_file_from_usaspending_transactions(tmp_path):
    from award_intel import companies, source
    root = _award_csv(tmp_path)
    c = companies.get("amafhh")
    c = companies.Company(**{**c.__dict__, "data_dir": root / "data" / "amafhh"})
    aw = source.award_file(c)
    assert len(aw) == 10                                       # modifications are never separate wins
    by = {a["piid"]: a for a in aw}
    assert by["W911S226PA634"]["amount"] == 39108 and by["W911S226PA634"]["signed"] == pd.Timestamp("2026-06-10")
    assert by["W912JA25PA021"]["signed"] == pd.Timestamp("2025-09-26") and by["W912JA25PA021"]["mods"] == 2
    fy26 = [a for a in aw if pd.Timestamp("2025-10-01") <= a["signed"] <= pd.Timestamp("2026-09-30")]
    assert len(fy26) == 6 and sum(a["amount"] for a in fy26) == 215202
    assert sum(a["amount"] for a in aw) == 395071
    # bids: two rows for one award (W911S226U3188), one stray dashboard win, others with no bid row
    bids = pd.DataFrame([
        dict(bid_id="B1", sol_no="W50S9226QA004", sol_key="W50S9226QA004", status="Won", award_piid="W50S9226PA004",
             agency="DEPT OF DEFENSE", bid_date=pd.Timestamp("2026-07-01")),
        dict(bid_id="B2", sol_no="W911S226U3188", sol_key="W911S226U3188", status="Won", award_piid="W911S226PA634",
             agency="DEPT OF DEFENSE", bid_date=pd.Timestamp("2026-05-01")),
        dict(bid_id="B3", sol_no="W911S226U3188", sol_key="W911S226U3188", status="Won", award_piid="W911S226PA634",
             agency="DEPT OF DEFENSE", bid_date=pd.Timestamp("2026-05-02")),
        dict(bid_id="B4", sol_no="XYZ", sol_key="XYZ", status="Won", award_piid="", agency="DEPT OF DEFENSE",
             bid_date=pd.Timestamp("2026-05-02"))])
    b, info = source.verify_wins(bids, aw)
    won = b[b["status"].eq("Won")]
    assert len(won) == 10 and won["award_piid"].map(source._key).nunique() == 10
    st_ = b.set_index("bid_id")["status"]
    assert st_["B2"] == "Won" and st_["B3"] == source.SAME_AWARD and st_["B4"] == source.NOT_IN_FILE
    assert info["no_bid_row"] == 8 and info["linked"] == 2
    nb = b[b["bid_id"].eq("AWARD-N6134026P1026")].iloc[0]
    assert nb["award_link_status"] == "No bid row" and nb["award_total"] == 67588 and nb["agency"] == "DEPT OF DEFENSE"


def test_shared_piid_counted_once_and_current_value_counts():
    m = build([row(bid_id="A", sol_no="S1", sol_key="S1", status="Won", award_piid="P1", award_total=900.0,
                   amount_source="Award file: current exercised value"),
               row(bid_id="B", sol_no="S2", sol_key="S2", status="Won", award_piid="P1", award_total=900.0,
                   amount_source="Award file: current exercised value")])
    assert m["awarded_value"].sum() == 900.0


def test_award_file_wins_flow_through_master(tmp_path):
    from award_intel import companies, source, filters
    root = _award_csv(tmp_path)
    c = companies.get("amafhh")
    c = companies.Company(**{**c.__dict__, "data_dir": root / "data" / "amafhh"})
    bids = pd.DataFrame([row(bid_id="B1", sol_no="W911S226U3188", sol_key="W911S226U3188", status="Won",
                             award_piid="W911S226PA634", award_total=None, bid_date=pd.Timestamp("2026-05-01")),
                         row(bid_id="B2", sol_no="W911S226U3188", sol_key="W911S226U3188", status="Won", gross_sales=55.0,
                             award_piid="W911S226PA634", award_total=None, bid_date=pd.Timestamp("2026-05-02"))])
    b, _ = source.verify_wins(bids, source.award_file(c))
    m = kpi.base(M.build(b, c, supplement=NOSUP.copy()))
    assert int(m["won"].sum()) == 10 and kpi.kpis(m)["awarded_value"] == 395071
    s, e = filters.fy_range(2026)
    fy = filters.apply(m, {"start": s, "end": e})
    assert int(fy["won"].sum()) == 6 and fy.loc[fy["won"], "awarded_value"].sum() == 215202


def test_award_file_with_categorical_dashboard_columns(tmp_path):
    from award_intel import companies, source
    root = _award_csv(tmp_path)
    c = companies.get("amafhh")
    c = companies.Company(**{**c.__dict__, "data_dir": root / "data" / "amafhh"})
    bids = pd.DataFrame([row(bid_id="B1", sol_no="W911S226U3188", sol_key="W911S226U3188", status="Won",
                             award_piid="W911S226PA634", bid_date=pd.Timestamp("2026-05-01")),
                         row(bid_id="B2", sol_no="W911S226U3188", sol_key="W911S226U3188", status="Won", gross_sales=55.0,
                             award_piid="W911S226PA634", bid_date=pd.Timestamp("2026-05-02")),
                         row(bid_id="B3", sol_no="ZZZ", sol_key="ZZZ", status="Won", award_piid="", agency="DEPT OF DEFENSE")])
    for col in ("status", "agency", "sol_key", "agent", "set_aside"):
        bids[col] = bids[col].astype("category")
    b, _ = source.verify_wins(bids, source.award_file(c))
    st_ = b.set_index("bid_id")["status"]
    assert st_["B2"] == source.SAME_AWARD and st_["B3"] == source.NOT_IN_FILE
    m = kpi.base(M.build(b, c, supplement=NOSUP.copy()))
    assert int(m["won"].sum()) == 10
