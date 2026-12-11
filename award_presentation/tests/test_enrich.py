"""Brand / product type derivation: found only when the text names it, never invented."""
import os
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("BID_DASHBOARD_ROOT", str(Path(__file__).resolve().parent / "_tmp_root"))

from award_intel import companies, enrich  # noqa: E402
from award_intel import master as M  # noqa: E402
from test_kpi import row  # noqa: E402

C = companies.get("yam")


def build(rows, sup=None, notices=None, atext=None):
    return M.build(pd.DataFrame(rows), C, supplement=sup if sup is not None else pd.DataFrame(columns=M.SUPPLEMENT_COLS),
                   notices=notices, award_text=atext)


def test_brand_from_item_text_high():
    r = build([row(item="Bell and Gossett Pump", psc="Unknown")]).iloc[0]
    assert (r["brand"], r["brand_source"], r["brand_confidence"]) == ("Bell & Gossett", "Item text", "High")


def test_no_brand_is_labelled_generic_by_product():
    r = build([row(item="Floor Scrubber", title="Floor Scrubber")]).iloc[0]
    assert r["brand"].startswith("Generic – ") and r["brand"] != "Generic – "
    assert r["brand_source"] == "No maker named in item text (commodity buy)"
    assert "Unknown" not in r["brand"]


def test_horsepower_is_not_hp_brand():
    assert enrich.find_brand("TRACTOR 120 HP 6 SERIES") == ""


def test_brand_from_notice_description_medium():
    n = pd.DataFrame({"sol_key": ["S1"], "title": ["Pump buy"], "description": ["Must be Grundfos model CR 15 or equal"]})
    r = build([row(item="Pump", title="Pump")], notices=n).iloc[0]
    assert (r["brand"], r["brand_confidence"]) == ("Grundfos", "Medium")


def test_brand_phrase_needs_colon_or_repeat():
    assert enrich.find_brand_phrase("BRAND NAME ONLY AIR COMPRESSORS") == ""
    assert enrich.find_brand_phrase("Brand Name: Environics Series 6100") == "Environics"
    assert enrich.find_brand_phrase("BRAND NAME ASHTONX GAGE, ASHTONX MODEL 12") == "Ashtonx"


def test_entered_product_wins_but_entered_brand_is_ignored():
    sup = pd.DataFrame([{**{c: "" for c in M.SUPPLEMENT_COLS}, "bid_id": "X1", "brand": "Acme Brand", "product_category": "Valves"}])
    r = build([row(item="Bell and Gossett Pump")], sup=sup).iloc[0]
    assert (r["product_type"], r["product_type_source"]) == ("Valves", "Entered")
    assert r["brand_source"] != "Entered" and r["brand"] != "Acme Brand"


def test_product_type_order_psc_then_title_then_keywords():
    assert build([row(psc="4320", item="Widget")]).iloc[0]["product_type_source"] == "PSC code"
    r = build([row(psc="Unknown", item="6515--Barcode scanners", title="")]).iloc[0]
    assert (r["product_type"], r["product_type_source"]) == ("Medical & dental supplies", "FSC in title/NSN")
    r = build([row(psc="Unknown", item="Forklifts - 5K Diesel", title="")]).iloc[0]
    assert (r["product_type"], r["product_type_confidence"]) == ("Materials handling equipment", "Medium")
    r = build([row(psc="Unknown", item="Widget", title="", naics="423450")]).iloc[0]
    assert (r["product_type"], r["product_type_source"]) == ("Medical & dental supplies", "NAICS code")
    r = build([row(psc="Unknown", item="Widget", title="", naics="Unknown")]).iloc[0]
    assert r["product_type"] == "Widget" and r["product_type_source"] == "Item wording"


def test_more_brands_product_lines_and_inferred():
    from award_intel import enrich
    assert enrich.find_brand("Calian VeraChoke GNSS Choke Ring Antennas") == "Calian"
    assert enrich.find_brand("USCG 12 Cell Absolyte Battery Kits") == "EnerSys"
    assert enrich.find_product_line("Honeywell-free text MultiRAE Pro gas monitor") == "Honeywell"
    assert enrich.find_product_line("AN/PRC-117G A2G Radios") == "L3Harris"
    assert enrich.find_brand("PKB DJI \"Red Fleet\" Drones") == "DJI"
    assert enrich.find_brand_or_equal("Buchi S-300 (Brand Name or Equal) Mini Spray Dryer System") == "Buchi"
    assert enrich.find_brand_or_equal("Mobile Crash Barrier - Brand Name Only") == ""
    assert enrich.find_brand_or_equal("Marine Window Wipers for USCGC Richard Snyder (BRAND NAME ONLY)") == ""
    assert enrich.find_brand("Boots") == "" and enrich.find_brand("Trailer") == ""


def test_winner_is_maker_inferred_for_lost_bid():
    r = build([row(item="Floor scrubber", winners="TENNANT SALES AND SERVICE COMPANY")]).iloc[0]
    assert (r["brand"], r["brand_source"]) == ("Tennant", "Inferred: winner is the maker")


def test_agency_from_solicitation_prefix():
    assert M.agency_from_prefix("N0042126P1116") == "Department of the Navy"
    assert M.agency_from_prefix("W911S226PA634") == "Department of the Army"
    assert M.agency_from_prefix("SPMYM326P3131") == "Defense Logistics Agency"
    assert M.agency_from_prefix("140P6426P0056") == "Department of the Interior"
    assert M.agency_from_prefix("36C26226Q0001") == "Department of Veterans Affairs"


def test_deck_never_prints_unknown():
    from award_intel.deck import clean
    assert clean("Unknown", "Set-aside") == "Full & open (no set-aside listed)"
    assert clean(float("nan"), "Offers") == "Offers not reported"
    assert clean("Lost to Unknown") == "Lost to Not published"
    assert "Unknown" not in clean(None)


def test_gap_text_uses_both_prices_and_never_says_not_available():
    from award_intel.deck import gap_text
    nan = float("nan")
    assert gap_text({"price_gap_pct": 3.25}) == "+3.2%" or gap_text({"price_gap_pct": 3.25}) == "+3.3%"
    assert gap_text({"price_gap_pct": nan, "raw_gap_pct": -12.0, "price_availability": "Split / multi-line award"}) \
        == "-12.0% (split award)"
    assert gap_text({"price_gap_pct": nan, "raw_gap_pct": nan, "our_price": 100.0, "award_total": nan}) == "Award $ not published"
    assert gap_text({"price_gap_pct": nan, "raw_gap_pct": nan, "our_price": nan, "award_total": 50.0}) == "Our price not logged"


def test_win_rate_text_and_naics_label():
    from award_intel.fmt import pct, rate
    from award_intel import naics
    assert rate(1, 68) == "1 of 68 (1.5%)" and pct(1 / 68 * 100) == "1.5%"
    assert naics.label("334111") == "334111 (Electronic computer manufacturing)"
    assert naics.label("999999").startswith("999999")
