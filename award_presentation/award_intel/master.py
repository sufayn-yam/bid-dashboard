"""
master.py - the Master Award Data Table: one row per bid, standard column names, and every derived field
(price gap, near miss, competition level, loss reason + confidence ...). Everything else in the app reads
from this table, so the KPI cards, charts, Excel, PDF and PowerPoint always reconcile.

Rules that protect accuracy:
  * Missing numbers stay missing (NaN). They are never treated as zero.
  * A price gap is only computed when the dashboard marked the price as comparable (single awardee,
    no scope/financial conflict, positive prices). Otherwise price position = UNKNOWN.
  * A loss reason is CONFIRMED only when management typed it with a documented evidence source.
    "Our price was higher" alone makes a loss PRICE / INFERRED, never confirmed.
  * Lower-priced and equal-price losses are never given a reason automatically (UNKNOWN until investigated).
  * Duplicate bid rows (same bid ID, or same solicitation + bidder + price) are counted once.
"""
from __future__ import annotations

import re
from datetime import datetime

import numpy as np
import pandas as pd

from award_intel.companies import Company

NA = "Not Available"
UNK = "Unknown"


# Federal contracting-office prefix of a solicitation / PIID -> buying agency (used only when SAM gave none)
_PREFIX_AGENCY = [
    (r"^W9|^W[0-9A-Z]{5}", "Department of the Army"), (r"^N[0-9]{5}|^M[0-9]{5}", "Department of the Navy"),
    (r"^SP[0-9A-Z]{4}", "Defense Logistics Agency"), (r"^FA[0-9]{4}", "Department of the Air Force"),
    (r"^HQ|^HT|^HS|^H9", "Department of Defense (other agencies)"), (r"^36C", "Department of Veterans Affairs"),
    (r"^70", "Department of Homeland Security"), (r"^140|^1406|^14", "Department of the Interior"),
    (r"^12", "Department of Agriculture"), (r"^75", "Department of Health and Human Services"),
    (r"^15", "Department of Justice"), (r"^19", "Department of State"), (r"^47|^GS", "General Services Administration"),
    (r"^80|^NNX", "NASA"), (r"^89", "Department of Energy"), (r"^69|^DTF", "Department of Transportation"),
    (r"^13", "Department of Commerce"), (r"^91", "Department of Education"), (r"^20", "Department of the Treasury"),
    (r"^16", "Department of Labor"), (r"^86", "Department of Housing and Urban Development"),
    (r"^68", "Environmental Protection Agency"), (r"^28", "Social Security Administration"),
]


def office_known(o) -> bool:
    t = str(o or "").strip()
    return bool(t) and t.lower() not in ("unknown", "nan", "none", "not on sam", "n/a", "not available")


def agency_from_prefix(sol) -> str:
    s = re.sub(r"[^A-Z0-9]", "", str(sol or "").upper())
    for rx, name in _PREFIX_AGENCY:
        if re.match(rx, s):
            return name
    return ""
LOSS_CODES = ["PRICE", "COMPLIANCE", "OUTSIDE JURISDICTION", "INCUMBENT", "VENDOR", "UNKNOWN"]
CONFIDENCE = ["Confirmed", "Likely", "Possible"]
PENDING_STATUSES = ["Open", "Not Awarded Yet", "Award Status Unknown"]
NEAR_MISS_PCT = 5.0
EQUAL_TOL = 0.005          # |our - winning| below 0.5 cent = equal price

# ---- bands (configurable defaults from the spec) ----
VALUE_EDGES = [0, 5_000, 10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, np.inf]
VALUE_BANDS = ["< $5K", "$5K–10K", "$10K–25K", "$25K–50K", "$50K–100K", "$100K–250K", "$250K–500K",
               "$500K–1M", "> $1M"]
OFFER_BANDS = ["1 offer", "2 offers", "3 offers", "4–6 offers", "7–10 offers", "11–15 offers",
               "16–20 offers", "> 20 offers"]
COMP_LEVELS = ["Low (1–3)", "Medium (4–6)", "High (7+)", UNK]
WINDOW_BANDS = ["0–3 days", "4–7 days", "8–14 days", "15–30 days", "> 30 days"]
TIMING_BANDS = ["Late", "Deadline day", "1 day early", "2–3 days early", "4–7 days early", "> 7 days early"]
QUOTE_BANDS = ["0 quotes", "1 quote", "2 quotes", "3 quotes", "4+ quotes"]
GAP_BANDS = ["0–5%", "5–10%", "10–15%", "15–20%", "20–30%", "30–50%", "50–100%", "> 100%"]
GAP_EDGES = [0, 5, 10, 15, 20, 30, 50, 100, np.inf]
NEAR_BANDS = ["0–1%", "1–2%", "2–3%", "3–4%", "4–5%"]

# columns management can fill in (stored in award_presentation\data\<company>\award_supplement.csv)
SUPPLEMENT_COLS = ["bid_id", "bidder", "team_lead", "submitted_date", "vendor_quotes", "selected_vendor", "brand",
                   "product_category", "actual_gross_profit", "incumbent_status", "winner_uei", "winner_cage",
                   "loss_code", "loss_secondary", "loss_confidence", "evidence_source", "co_feedback",
                   "compliance_issue", "eligibility_issue", "vendor_issue", "internal_notes", "corrective_action",
                   "loss_reason_text", "price_comparable", "partial_award", "updated_by", "updated_at"]
_ALIASES = {   # accepted headers in the dashboard's old master_additions.csv (read-only baseline)
    "bid_id": ["bid_id", "bid id", "bidid"], "team_lead": ["team_lead", "team lead", "approved by", "approved_by"],
    "vendor_quotes": ["vendor_quotes", "vendor quotes", "number of vendor quotes", "quotes"],
    "brand": ["brand", "manufacturer", "brand name"], "product_category": ["product_type", "product type", "category"],
    "loss_code": ["loss_code", "loss reason code", "loss reason"], "bidder": ["bidder", "bidder name", "agent"],
    "submitted_date": ["submitted_date", "submitted date", "submission date", "date submitted"],
}

NAICS_SECTORS = {
    "11": "Agriculture, Forestry, Fishing", "21": "Mining, Oil & Gas", "22": "Utilities", "23": "Construction",
    "31": "Manufacturing", "32": "Manufacturing", "33": "Manufacturing", "42": "Wholesale Trade",
    "44": "Retail Trade", "45": "Retail Trade", "48": "Transportation", "49": "Transportation & Warehousing",
    "51": "Information", "52": "Finance & Insurance", "53": "Real Estate & Rental", "54": "Professional, Scientific & Technical Services",
    "55": "Management of Companies", "56": "Administrative & Support / Waste Services", "61": "Educational Services",
    "62": "Health Care & Social Assistance", "71": "Arts & Recreation", "72": "Accommodation & Food Services",
    "81": "Other Services (Repair & Maintenance)", "92": "Public Administration",
}
_FSG = {"10": "Weapons", "12": "Fire control equipment", "13": "Ammunition & explosives", "15": "Aircraft & airframe parts",
        "16": "Aircraft components", "17": "Aircraft ground equipment", "19": "Ships & small craft", "20": "Ship & marine equipment",
        "23": "Vehicles & trailers", "24": "Tractors", "25": "Vehicle components", "26": "Tires & tubes", "28": "Engines & turbines",
        "29": "Engine accessories", "30": "Power transmission equipment", "31": "Bearings", "34": "Metalworking machinery",
        "35": "Service & trade equipment", "36": "Special industry machinery", "38": "Construction & mining equipment",
        "39": "Materials handling equipment", "40": "Rope, cable & chain", "41": "Refrigeration & HVAC",
        "42": "Fire, rescue & safety equipment", "43": "Pumps & compressors", "45": "Plumbing & heating",
        "46": "Water purification", "47": "Pipe, hose & fittings", "48": "Valves", "49": "Maintenance & shop equipment",
        "51": "Hand tools", "52": "Measuring tools", "53": "Hardware & abrasives", "54": "Prefab structures",
        "56": "Construction materials", "58": "Communication & detection equipment", "59": "Electrical & electronic components",
        "60": "Fiber optics", "61": "Electric wire & power distribution", "62": "Lighting & lamps", "63": "Alarm & security systems",
        "65": "Medical & dental supplies", "66": "Instruments & lab equipment", "67": "Photographic equipment", "68": "Chemicals",
        "69": "Training aids", "70": "IT equipment & software", "71": "Furniture", "72": "Household furnishings",
        "73": "Food service equipment", "74": "Office machines", "75": "Office supplies", "76": "Books & maps",
        "77": "Musical & recreational electronics", "78": "Recreational & athletic equipment", "79": "Cleaning equipment & supplies",
        "80": "Brushes, paints & adhesives", "81": "Containers & packaging", "83": "Textiles, tents & flags",
        "84": "Clothing & individual equipment", "85": "Toiletries", "87": "Agricultural supplies", "89": "Food",
        "91": "Fuels & lubricants", "93": "Nonmetallic fabricated materials", "95": "Metal bars & sheets", "99": "Miscellaneous"}
_SERVICE = {"A": "R&D services", "B": "Studies & analysis", "C": "Architect & engineering", "D": "IT services",
            "F": "Natural resources services", "G": "Social services", "H": "Quality control & inspection",
            "J": "Maintenance & repair", "K": "Modification of equipment", "L": "Technical representative",
            "M": "Facility operation", "N": "Installation of equipment", "P": "Salvage services", "Q": "Medical services",
            "R": "Professional & admin support", "S": "Utilities & housekeeping", "T": "Photo, mapping & printing",
            "U": "Education & training", "V": "Transportation & travel", "W": "Lease / rental of equipment",
            "X": "Lease of facilities", "Y": "Construction", "Z": "Maintenance of real property"}


# ---------------------------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------------------------
def _col(b: pd.DataFrame, c: str, default=np.nan) -> pd.Series:
    return b[c] if c in b else pd.Series(default, index=b.index)


def _text(b: pd.DataFrame, c: str) -> pd.Series:
    s = _col(b, c, "").astype(object).where(_col(b, c, "").notna(), "")
    s = s.astype(str).str.strip()
    return s.mask(s.str.lower().isin(["nan", "none", "nat", "n/a", "<na>"]), "")


def _num(b: pd.DataFrame, c: str) -> pd.Series:
    return pd.to_numeric(_col(b, c), errors="coerce")


def _date(s: pd.Series) -> pd.Series:
    d = pd.to_datetime(s, errors="coerce", utc=True)
    return d.dt.tz_convert(None).dt.normalize()


def norm_company(name) -> str:
    """Normalized company key for grouping competitors (case, punctuation, legal suffixes)."""
    s = re.sub(r"[^A-Z0-9 ]+", " ", str(name or "").upper())
    s = re.sub(r"\b(LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LP|LLP|PLLC|THE|DBA)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def product_from_psc(psc) -> str:
    p = str(psc or "").strip().upper()
    if not p or p in ("UNKNOWN", "NAN"):
        return ""
    if p[:2].isdigit():
        return _FSG.get(p[:2], "Other products")
    return _SERVICE.get(p[0], "Other services")


def naics_description(code) -> str:
    from award_intel import naics
    return naics.title(code) or NA


def offer_band(x) -> str:
    if pd.isna(x) or x < 1:
        return UNK
    x = int(x)
    if x <= 3:
        return OFFER_BANDS[x - 1]
    for hi, lab in [(6, OFFER_BANDS[3]), (10, OFFER_BANDS[4]), (15, OFFER_BANDS[5]), (20, OFFER_BANDS[6])]:
        if x <= hi:
            return lab
    return OFFER_BANDS[7]


def comp_level(x) -> str:
    if pd.isna(x) or x < 1:
        return UNK
    return COMP_LEVELS[0] if x <= 3 else COMP_LEVELS[1] if x <= 6 else COMP_LEVELS[2]


def gap_band(g) -> str:
    if pd.isna(g) or g < 0:
        return ""
    for lo, hi, lab in zip(GAP_EDGES[:-1], GAP_EDGES[1:], GAP_BANDS):
        if lo <= g < hi:
            return lab
    return GAP_BANDS[-1]


def timing_band(d) -> str:
    if pd.isna(d):
        return UNK
    if d < 0:
        return "Late"
    if d == 0:
        return "Deadline day"
    if d == 1:
        return "1 day early"
    if d <= 3:
        return "2–3 days early"
    if d <= 7:
        return "4–7 days early"
    return "> 7 days early"


def window_band(d) -> str:
    if pd.isna(d) or d < 0:
        return UNK
    return WINDOW_BANDS[0] if d <= 3 else WINDOW_BANDS[1] if d <= 7 else WINDOW_BANDS[2] if d <= 14 \
        else WINDOW_BANDS[3] if d <= 30 else WINDOW_BANDS[4]


def quote_band(q) -> str:
    if pd.isna(q) or q < 0:
        return UNK
    return QUOTE_BANDS[min(int(q), 4)]


def value_band(v) -> str:
    if pd.isna(v) or v <= 0:
        return UNK
    for lo, hi, lab in zip(VALUE_EDGES[:-1], VALUE_EDGES[1:], VALUE_BANDS):
        if lo <= v < hi:
            return lab
    return VALUE_BANDS[-1]


# ---------------------------------------------------------------------------------------------
# supplement (management fill-in)
# ---------------------------------------------------------------------------------------------
def supplement_path(c: Company):
    return c.out_dir / "award_supplement.csv"


def read_supplement(c: Company) -> pd.DataFrame:
    """Our own fill-in file, on top of the dashboard's old master_additions.csv (read-only baseline)."""
    frames = []
    base = c.data_dir / "master_additions.csv"
    if base.exists():
        try:
            a = pd.read_csv(base, dtype=str, encoding_errors="replace")
            norm = lambda h: re.sub(r"[^a-z0-9]+", " ", str(h).lower()).strip()  # noqa: E731
            ren = {}
            for col in a.columns:
                for key, names in _ALIASES.items():
                    if norm(col) in {norm(x) for x in names} and key not in ren.values():
                        ren[col] = key
                        break
            a = a.rename(columns=ren)
            if "bid_id" in a:
                frames.append(a[[x for x in _ALIASES if x in a.columns]])
        except Exception:
            pass
    p = supplement_path(c)
    if p.exists():
        frames.append(pd.read_csv(p, dtype=str, encoding_errors="replace"))
    if not frames:
        return pd.DataFrame(columns=SUPPLEMENT_COLS)
    s = pd.concat(frames, ignore_index=True)
    for col in SUPPLEMENT_COLS:
        if col not in s:
            s[col] = ""
    s = s[SUPPLEMENT_COLS].fillna("").astype(str)
    for col in SUPPLEMENT_COLS:
        s[col] = s[col].str.strip()
    s["bid_id"] = s["bid_id"].str.upper()
    s = s[s["bid_id"].ne("")]
    # later rows (our file) win, but only for the columns they actually fill
    out = {}
    for _, r in s.iterrows():
        cur = out.setdefault(r["bid_id"], {})
        for col in SUPPLEMENT_COLS[1:]:
            if r[col] != "":
                cur[col] = r[col]
    rows = [{"bid_id": k, **v} for k, v in out.items()]
    return pd.DataFrame(rows, columns=SUPPLEMENT_COLS).fillna("")


def save_supplement(c: Company, edits: pd.DataFrame, user: str) -> int:
    """Merge edited rows into our own supplement file (keeps a timestamped backup). Returns rows written."""
    p = supplement_path(c)
    cur = pd.read_csv(p, dtype=str).fillna("") if p.exists() else pd.DataFrame(columns=SUPPLEMENT_COLS)
    for col in SUPPLEMENT_COLS:
        if col not in cur:
            cur[col] = ""
    e = edits.copy()
    e["bid_id"] = e["bid_id"].astype(str).str.upper().str.strip()
    prev = cur.assign(bid_id=cur["bid_id"].str.upper()).drop_duplicates("bid_id", keep="last").set_index("bid_id")
    for col in SUPPLEMENT_COLS:
        if col not in e:      # columns the caller did not send keep their earlier values
            e[col] = e["bid_id"].map(prev[col]).fillna("") if col in prev else ""
    e = e[SUPPLEMENT_COLS].fillna("").astype(str)
    e["bid_id"] = e["bid_id"].str.upper().str.strip()
    e["updated_by"] = user
    e["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    if p.exists():
        (c.out_dir / "backups").mkdir(exist_ok=True)
        cur.to_csv(c.out_dir / "backups" / f"award_supplement_{datetime.now():%Y%m%d_%H%M%S}.csv", index=False)
    out = pd.concat([cur[~cur["bid_id"].str.upper().isin(e["bid_id"])], e], ignore_index=True)
    out.to_csv(p, index=False)
    return len(e)


# ---------------------------------------------------------------------------------------------
# the master table
# ---------------------------------------------------------------------------------------------
def build(bids: pd.DataFrame, c: Company, supplement: pd.DataFrame | None = None,
          notices: pd.DataFrame | None = None, award_text: pd.Series | None = None) -> pd.DataFrame:
    """notices = the dashboard's SAM.gov notices (title/description per sol_key); award_text = award descriptions by bid_id.
    Both are optional and only used to derive Brand and Product type."""
    b = bids.reset_index(drop=True).copy()
    from award_intel import naics
    naics.load(c.data_dir, c.data_dir.parent)        # official NAICS titles saved by find_awards.bat, if any
    sup = read_supplement(c) if supplement is None else supplement
    sup = sup.drop_duplicates("bid_id", keep="last").set_index("bid_id") if len(sup) else \
        pd.DataFrame(columns=SUPPLEMENT_COLS[1:], index=pd.Index([], name="bid_id"))
    m = pd.DataFrame(index=b.index)
    m["bid_id"] = _text(b, "bid_id").str.upper()
    key = m["bid_id"]

    def S(col):  # supplement value or ""
        if col not in sup:
            return pd.Series("", index=b.index)
        return key.map(sup[col]).fillna("").astype(str).str.strip()

    # --- solicitation ---
    m["sol_no"] = _text(b, "sol_no")
    m["sol_key"] = _text(b, "sol_key")
    title = _text(b, "title")
    m["title"] = title.where(title.ne(""), _text(b, "item"))
    m["item"] = _text(b, "item")
    m["agency"] = _text(b, "agency").replace({"": UNK, "Not on SAM": UNK})
    _ag = m["sol_no"].map(agency_from_prefix)
    m["agency"] = m["agency"].where(m["agency"].ne(UNK) | _ag.eq(""), _ag)
    sub = _text(b, "sub_tier")
    m["department"] = sub.where(sub.ne(""), UNK)
    m["office"] = _text(b, "office").replace("", UNK)
    m["naics"] = _text(b, "naics").str.replace(r"\.0$", "", regex=True).replace("", UNK)
    m["naics_desc"] = m["naics"].map(naics_description)
    m["psc"] = _text(b, "psc").replace("", UNK)
    m["set_aside"] = _text(b, "set_aside").replace({"": UNK, "nan": UNK})
    m["posted_date"] = _date(_col(b, "first_posted"))
    m["deadline"] = _date(_col(b, "deadline"))
    m["sheet_date"] = _date(_col(b, "bid_date"))
    m["award_date"] = _date(_col(b, "award_date"))
    m["completion_date"] = _date(_col(b, "completion_date"))
    m["contract_type"] = _text(b, "contract_type")
    m["award_office"] = _text(b, "award_office")
    m["award_detail_source"] = _text(b, "award_detail_source")
    m["award_details_missing"] = _text(b, "award_details_missing")
    m["sol_url"] = _text(b, "link")
    m["award_url"] = _text(b, "award_link")

    # --- people ---
    agent = _text(b, "agent").str.title().replace({"Unknown": "", "Nan": ""})
    m["bidder"] = S("bidder").str.title().where(S("bidder").ne(""), agent)
    lead = _text(b, "approved_by").str.title().replace({"Unknown": "", "Nan": ""})
    m["team_lead"] = S("team_lead").str.title().where(S("team_lead").ne(""), lead)

    # --- status ---
    m["status"] = _text(b, "status").replace("", "Award Status Unknown")
    m["won"] = m["status"].eq("Won")
    m["lost"] = m["status"].eq("Lost")
    m["decided"] = m["won"] | m["lost"]
    m["cancelled"] = m["status"].eq("Cancelled")
    m["no_award"] = m["status"].str.contains("No Award|Not Awarded$", case=False, regex=True) & ~m["decided"]
    m["pending"] = m["status"].isin(PENDING_STATUSES)

    # --- money ---
    m["our_price"] = _num(b, "gross_sales").where(lambda x: x > 0)
    m["procurement_cost"] = _num(b, "cost").where(lambda x: x > 0)
    m["est_gross_profit"] = _num(b, "gross_profit")
    m.loc[m["our_price"].isna(), "est_gross_profit"] = np.nan
    m["actual_gross_profit"] = pd.to_numeric(S("actual_gross_profit"), errors="coerce")
    m["margin_pct"] = (m["est_gross_profit"] / m["our_price"] * 100).where(m["our_price"].gt(0))
    m.loc[~m["margin_pct"].between(-100, 100), "margin_pct"] = np.nan        # sheet typos -> unknown
    m["actual_margin_pct"] = (m["actual_gross_profit"] / m["our_price"] * 100).where(m["our_price"].gt(0))
    m["value_band"] = m["our_price"].map(value_band)
    award_total = _num(b, "award_total").where(lambda x: x > 0)
    m["award_total"] = award_total
    m["winning_price"] = award_total.where(m["decided"])
    m["award_piid"] = _text(b, "award_piid")
    m["amount_source"] = _text(b, "amount_source")
    winners = _text(b, "winners")
    m["winner_count"] = _num(b, "winner_count")
    m.loc[m["winner_count"].isna() & winners.ne(""), "winner_count"] = winners.str.count(";") + 1
    m["partial_award"] = S("partial_award").str.upper().eq("YES") | m["winner_count"].gt(1)

    # --- winner ---
    first = winners.str.split(";").str[0].str.strip()
    m["winning_company"] = np.where(m["won"], c.legal_name, np.where(m["lost"], first.replace("", UNK), ""))
    m["competitor_key"] = np.where(m["lost"], first.map(norm_company), "")
    m["winner_raw"] = np.where(m["lost"], first, "")
    # one display name per normalized company (the spelling seen most often), so "ACME LLC" and "Acme, L.L.C." merge
    lk = m.loc[m["lost"] & m["competitor_key"].ne(""), ["competitor_key", "winner_raw"]]
    if len(lk):
        canon = lk.groupby("competitor_key")["winner_raw"].agg(lambda x: x.value_counts().index[0])
        has = m["lost"] & m["competitor_key"].ne("")
        m.loc[has, "winning_company"] = m.loc[has, "competitor_key"].map(canon)
    m["winner_uei"] = S("winner_uei").where(S("winner_uei").ne(""), _text(b, "winner_uei")).replace("", NA)
    m["winner_cage"] = S("winner_cage").replace("", NA)
    inc = S("incumbent_status").str.title()
    m["incumbent_status"] = inc.where(inc.isin(["Yes", "No"]), UNK)

    # --- price comparability and gap (lost bids) ---
    review = _text(b, "price_review")
    quality = _text(b, "award_quality")
    gap_src = _num(b, "price_gap_pct")
    override = S("price_comparable").str.upper()
    comparable = (m["lost"] & m["our_price"].gt(0) & award_total.gt(0) & review.eq("") & quality.eq("")
                  & ~m["partial_award"] & ~m["amount_source"].str.contains("current|ceiling", case=False, regex=True)
                  & ("price_gap_pct" not in b or gap_src.notna()))
    comparable = (comparable | (override.eq("YES") & m["lost"] & m["our_price"].gt(0) & award_total.gt(0))) & ~override.eq("NO")
    m["price_comparable"] = comparable
    m["price_review_note"] = review.where(review.ne(""), quality)
    # which side of the comparison is missing (lost bids): shown instead of one 'not comparable' group
    ours_ok, win_ok = m["our_price"].gt(0), award_total.gt(0)
    split = m["partial_award"] | m["amount_source"].str.contains("current|ceiling", case=False, regex=True)
    m["price_availability"] = np.select(
        [~m["lost"], comparable, ~ours_ok & ~win_ok, ~ours_ok, ~win_ok, split],
        ["", "Both prices available", "Both prices missing", "Our price missing", "Winning price missing",
         "Split / multi-line award"], default="Different scope (flagged)")
    m["price_diff"] = (m["our_price"] - award_total).where(comparable)
    # gap whenever both prices exist (also for split / flagged awards), used for display next to the note
    m["raw_gap_pct"] = ((m["our_price"] - award_total) / award_total * 100).where(ours_ok & win_ok)
    m["price_gap_pct"] = (m["price_diff"] / award_total * 100).where(comparable)
    eq = comparable & m["price_diff"].abs().lt(EQUAL_TOL)
    m["price_position"] = np.select([eq, comparable & m["price_diff"].gt(0), comparable & m["price_diff"].lt(0)],
                                    ["EQUAL", "HIGHER", "LOWER"], default="UNKNOWN")
    m.loc[~m["lost"], "price_position"] = ""
    m.loc[eq, "price_gap_pct"] = 0.0
    m["near_miss"] = comparable & m["price_gap_pct"].ge(0) & m["price_gap_pct"].lt(NEAR_MISS_PCT)
    m["exact_price_loss"] = eq
    m["lower_priced_loss"] = m["price_position"].eq("LOWER")
    m["gap_band"] = m["price_gap_pct"].map(gap_band).where(m["price_position"].isin(["HIGHER", "EQUAL"]), "")

    # --- competition ---
    m["offers_received"] = _num(b, "offers_received").where(lambda x: x >= 1)
    m["offer_band"] = m["offers_received"].map(offer_band)
    m["competition_level"] = m["offers_received"].map(comp_level)
    m["single_offer"] = m["offers_received"].eq(1)

    # --- product / vendor (Brand and Product type are derived from our own text when not entered; see enrich.py) ---
    from award_intel import enrich
    ntext = pd.Series("", index=b.index)
    if notices is not None and len(notices) and "sol_key" in notices:
        n = notices.copy()
        txt = n.get("title", pd.Series("", index=n.index)).fillna("").astype(str) + " " + \
            n.get("description", pd.Series("", index=n.index)).fillna("").astype(str)
        per = txt.groupby(n["sol_key"].fillna("").astype(str)).agg(lambda x: " | ".join(dict.fromkeys(x))[:4000])
        ntext = m["sol_key"].map(per).fillna("")
    atext = key.map(award_text).fillna("") if award_text is not None and len(award_text) else pd.Series("", index=b.index)
    # more text the dashboard already holds per bid: matched award description, award-file description, notes
    for extra in ("candidate_award_description", "award_description", "win_reason", "note"):
        if extra in b:
            atext = atext + " | " + _text(b, extra)
    pc = S("product_category")
    d = enrich.derive(m, pd.Series("", index=m.index), pc, ntext, atext, product_from_psc)
    for col in d.columns:
        m[col] = d[col]
    m["selected_vendor"] = S("selected_vendor").replace("", UNK)
    m["product_category"] = m["product_type"]
    m["product_category_source"] = m["product_type_source"]
    m["vendor_quotes"] = pd.to_numeric(S("vendor_quotes"), errors="coerce").where(lambda x: x >= 0)
    m["quote_band"] = m["vendor_quotes"].map(quote_band)

    # --- timing ---
    typed_sub = _date(S("submitted_date").replace("", None))
    sheet_gap = (m["deadline"] - m["sheet_date"]).dt.days
    has_sheet = sheet_gap.notna()
    # The sheet date looks like the due date when most sheet dates equal the deadline. Then it is NOT a submission date.
    zero_share = sheet_gap[has_sheet].eq(0).mean() if has_sheet.any() else 1.0
    sheet_trusted = zero_share <= 0.5
    m["submitted_date"] = typed_sub.where(typed_sub.notna(), m["sheet_date"] if sheet_trusted else pd.NaT)
    m["submitted_date_source"] = np.where(typed_sub.notna(), "Entered",
                                          np.where(m["submitted_date"].notna(), "Bid sheet date", NA))
    m["days_before_deadline"] = (m["deadline"] - m["submitted_date"]).dt.days
    m["timing_band"] = m["days_before_deadline"].map(timing_band)
    m["response_window_days"] = (m["deadline"] - m["posted_date"]).dt.days.where(lambda x: x >= 0)
    m["window_band"] = m["response_window_days"].map(window_band)
    ref = m["submitted_date"].where(m["submitted_date"].notna(), m["sheet_date"])
    m["days_to_award"] = (m["award_date"] - ref).dt.days.where(lambda x: x >= 0).where(m["decided"])
    m.attrs["sheet_date_is_due_date"] = not sheet_trusted
    m.attrs["sheet_zero_share"] = float(zero_share)

    # --- the reporting date: when we bid (submitted date, else sheet date, else deadline) ---
    m["report_date"] = ref.where(ref.notna(), m["deadline"])
    m["report_date"] = m["report_date"].where(m["report_date"].notna(), m["award_date"])
    m["report_date"] = m["report_date"].where(m["report_date"].notna(), m["posted_date"])
    # wins verified in the award file are dated by their award (base award date), as on USAspending
    ver = m["status"].eq("Won") & _text(b, "award_link_status").isin(["Linked to bid", "No bid row"]) & m["award_date"].notna()
    m.loc[ver, "report_date"] = m.loc[ver, "award_date"]
    m["month"] = m["report_date"].dt.to_period("M").dt.to_timestamp()

    # --- loss intelligence: a reason for every lost bid (see reasons.py) ---
    m["winner_office_awards"] = _num(b, "winner_office_awards").fillna(0)
    m["winner_total_awards"] = _num(b, "winner_total_awards").fillna(0)
    m["brand_name_buy"] = (m["item"] + " " + m["title"] + " " + ntext).str.contains(r"BRAND[\s-]*NAME", case=False, regex=True)
    m["dashboard_hints"] = np.where(m["lost"], _text(b, "loss_reason"), "")
    typed = S("loss_code").str.upper().replace({"ELIGIBILITY": "OUTSIDE JURISDICTION"})
    typed = typed.where(typed.isin(LOSS_CODES) & typed.ne("UNKNOWN"), "")
    from award_intel import reasons
    m.attrs["certifications"] = c.certifications
    r = reasons.apply(m, typed, S("loss_confidence").str.title(), S("evidence_source"), S("loss_reason_text"))
    for col in r.columns:
        m[col] = r[col]
    m["loss_reason_text"] = S("loss_reason_text")
    # incumbent: entered, else from award history (winner's awards at this office / our earlier wins there)
    # our earlier wins at the same office, before this bid (wins and losses alike, ordered by award / bid date)
    dd = m[m["decided"]].copy()
    dd["_d"] = dd["award_date"].fillna(dd["sheet_date"]) if "sheet_date" in dd else dd["award_date"]
    dd = dd.sort_values("_d", kind="stable")
    # only a named contracting office counts: an unidentified office is never treated as a repeat customer
    dd = dd.loc[dd["office"].map(office_known).astype(bool)]
    prior_us = dd.groupby("office")["won"].transform(lambda w: w.astype(int).cumsum().shift(fill_value=0))
    m["our_prior_wins_office"] = prior_us.reindex(m.index)
    inc_auto = np.select([m["lost"] & m["winner_office_awards"].ge(5), m["lost"],
                          m["won"] & m["our_prior_wins_office"].ge(1), m["won"]],
                         ["Yes (winner is regular supplier here)", "No (winner not regular here)",
                          "Yes (we won here before)", "No (first win at this office)"], default="Not decided yet")
    m["incumbent_status"] = np.where(m["incumbent_status"].ne(UNK), m["incumbent_status"], inc_auto)
    # the winner IS the manufacturer (dashboard found its name in the brand of the notice)
    mfr = m["lost"] & m["brand_source"].isin(["Item text checked", "Item + notice/award text checked"]) & \
        m["dashboard_hints"].str.contains("Brand or manufacturer direct", regex=False)
    m.loc[mfr, "brand"] = m.loc[mfr, "winning_company"]
    m.loc[mfr, "brand_source"] = "Winner is the manufacturer"
    m.loc[mfr, "brand_confidence"] = "Medium"
    sec = S("loss_secondary")
    m["loss_secondary"] = np.where(m["lost"], sec.where(sec.ne(""), m["dashboard_hints"]), "")
    for col in ["co_feedback", "compliance_issue", "eligibility_issue", "vendor_issue", "corrective_action"]:
        m[col] = S(col)
    note = _text(b, "note")
    m["internal_notes"] = S("internal_notes").where(S("internal_notes").ne(""), note)
    m["corrective_action"] = m["corrective_action"].where(m["corrective_action"].ne(""), suggested_action(m))

    # --- win reasons, short loss themes and factor tags for every decided bid ---
    ann = reasons.annotate(m)
    for col in ann.columns:
        m[col] = ann[col]
    m["loss_secondary"] = np.where(m["lost"] & S("loss_secondary").eq(""), m["other_loss_reasons"], m["loss_secondary"])

    # --- awarded value (no double counting) ---
    piid = m["award_piid"]
    uniq = m["won"] & piid.ne("") & ~piid.str.contains(";") & ~m["partial_award"] & m["award_total"].gt(0) \
        & ~m["amount_source"].str.contains("ceiling", case=False, regex=True)
    # several won bids on one contract (same PIID): the contract amount is counted once, on the first of them
    first = ~pd.DataFrame({"p": piid, "u": uniq}).loc[uniq].duplicated("p", keep="first").reindex(m.index, fill_value=True)
    m["awarded_value"] = m["award_total"].where(uniq & first)
    # wins whose award amount is unknown: submitted price is shown separately, never mixed in.
    m["won_submitted_value"] = m["our_price"].where(m["won"])
    m["lost_submitted_value"] = m["our_price"].where(m["lost"])
    m["lost_winning_value"] = m["award_total"].where(m["lost"] & m["price_comparable"])

    # --- duplicates: the same bid ID twice, or the same solicitation + bidder + price ---
    dup_id = m["bid_id"].ne("") & m["bid_id"].duplicated(keep="first")
    sig = m["sol_key"].where(m["sol_key"].ne(""), m["sol_no"])
    dup_sig = sig.ne("") & m["our_price"].notna() & pd.DataFrame(
        {"s": sig, "b": m["bidder"], "p": m["our_price"].round(2)}).duplicated(keep="first")
    m["duplicate"] = dup_id | dup_sig
    m["invalid_price"] = _col(b, "gross_sales").notna() & ~_num(b, "gross_sales").gt(0)
    m["invalid_price"] |= _text(b, "data_flag").ne("")
    m["data_flag"] = _text(b, "data_flag")
    m["match_confidence"] = _text(b, "match_confidence")
    m["award_source"] = _text(b, "award_source")
    m["award_link_status"] = _text(b, "award_link_status")
    # NAICS shown everywhere as "334111 (Electronic computer manufacturing)"; the bare code stays in naics_code
    m["naics_code"] = m["naics"]
    m["naics"] = m["naics_code"].map(lambda x: naics.label(x) if x != UNK else UNK)
    return m


def suggested_action(m: pd.DataFrame) -> pd.Series:
    """A starting point only; management overwrites it in the supplement."""
    out = pd.Series("", index=m.index, dtype=object)
    out[m["lost"] & m["near_miss"]] = "Review markup vs supplier cost; within 5% of the winner"
    out[m["lost"] & m["price_position"].eq("HIGHER") & ~m["near_miss"]] = "Benchmark supplier cost; gap above 5%"
    out[m["lower_priced_loss"]] = "Request contracting officer debrief: we were lower-priced"
    out[m["lost"] & m["price_position"].eq("UNKNOWN")] = "Confirm award price and scope to compare"
    return out


# columns shown in the master table, grouped as in the spec
DISPLAY = {
    "Solicitation": [("sol_no", "Solicitation #"), ("title", "Title"), ("agency", "Agency"), ("department", "Department"),
                     ("naics", "NAICS"), ("naics_desc", "NAICS description"), ("psc", "PSC"), ("set_aside", "Set-aside"),
                     ("deadline", "Deadline"), 
                     ("award_date", "Award date"), ("completion_date", "Completion date"),
                     ("contract_type", "Contract type"), ("award_office", "Awarding office"),
                     ("award_detail_source", "Award details from"), ("award_link_status", "Award file link"), ("sol_url", "Solicitation URL"), ("award_url", "Award URL")],
    "Internal": [("bid_id", "Bid ID"), ("bidder", "Bidder"), ("team_lead", "Team lead"), ("status", "Award status"),
                 ("our_price", "Our price"), ("winning_price", "Winning price"), ("procurement_cost", "Procurement cost"),
                 ("est_gross_profit", "Est. gross profit"), ("actual_gross_profit", "Actual gross profit"),
                 ("margin_pct", "Est. margin %"), ("value_band", "Value band"), ("brand", "Brand"), ("brand_source", "Brand source"),
                 ("brand_confidence", "Brand confidence"), ("product_type", "Product type"),
                 ("product_type_source", "Product type source"), ("product_type_confidence", "Product type confidence"),
                 ("response_window_days", "Response window (days)"), ("days_to_award", "Days to award")],
    "Competition": [("offers_received", "Offers received"), ("competition_level", "Competition"),
                    ("winning_company", "Winning company"), ("winner_uei", "Winner UEI"), ("winner_cage", "Winner CAGE"),
                    ("incumbent_status", "Incumbent"), ("price_availability", "Price comparison"), ("price_diff", "Price difference $"),
                    ("price_gap_pct", "Price gap %"), ("near_miss", "Near miss"), ("price_position", "Price position")],
    "Loss intelligence": [("loss_code", "Primary loss reason"), ("loss_theme", "Loss theme"), ("loss_reason", "Why we lost"),
                          ("win_theme", "Win theme"), ("win_reason", "Why we won"), ("bid_factors", "Bid factors"),
                          ("other_loss_reasons", "Other reasons we lost (beyond price)"), ("price_fix", "Price fix needed"), ("loss_secondary", "Secondary factors"),
                          ("loss_confidence", "Confidence"), ("evidence_strength", "Evidence strength"), ("evidence_source", "Evidence source"),
                          ("co_feedback", "CO feedback"), ("compliance_issue", "Compliance issue"),
                          ("eligibility_issue", "Eligibility issue"), ("vendor_issue", "Vendor issue"),
                          ("internal_notes", "Internal notes"), ("corrective_action", "Recommended action")],
}


def display_table(m: pd.DataFrame, groups: list[str] | None = None) -> pd.DataFrame:
    cols = [x for g in (groups or list(DISPLAY)) for x in DISPLAY[g]]
    t = m[[c for c, _ in cols]].rename(columns=dict(cols)).copy()
    for c in t.columns:
        if pd.api.types.is_object_dtype(t[c]) or pd.api.types.is_string_dtype(t[c]):
            t[c] = t[c].replace("", NA)
    return t
