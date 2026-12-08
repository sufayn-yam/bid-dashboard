"""
master.py - the master table for the award presentation (Step 1 columns) and every number the deck uses.

One row per bid. It starts from the dashboard's bids (core/data.py) and adds the presentation columns:

  bidder, team_lead, loss_code, vendor_quotes, days_before_deadline, brand, product_type,
  value_band, margin_pct, competition (Low / Medium / High), near_miss, response_window_days, days_to_award ...

Columns that are not in our data come from  data/amafhh/master_additions.csv  (you fill it in; the
Award Presentation page gives you a ready-made sheet to download, fill and upload). Anything typed there
wins over the dashboard's own guess.

Rules (from the presentation brief):
  Win rate     = wins / (wins + losses)            ("decided" bids = Won + Lost)
  Near miss    = lost and our price was 0-5% above the winning price
  Competition  = Low 1-3 offers, Medium 4-6, High 7+
  Bidders are only compared when they have at least MIN_DECIDED decided bids.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from core.data import DATA

MIN_DECIDED = 20                 # only compare bidders with at least this many decided bids
NEAR_MISS_PCT = 5.0              # lost by 0-5%
CROWDED_OFFERS = 7               # "crowded lane" = 7+ offers
ADDITIONS = DATA / "master_additions.csv"
COMPANY = "AMAFHH"
SOURCE = f"Source: {COMPANY} bid sheet; award results from SAM.gov award notices and USAspending.gov"

LOSS_CODES = ["PRICE", "COMPLIANCE", "ELIGIBILITY", "INCUMBENT", "VENDOR", "UNKNOWN"]
LOSS_CODE_HELP = {
    "PRICE": "Our price was too high (we were above the winner).",
    "COMPLIANCE": "Our offer did not meet the rules: late, missing items, wrong spec/brand, quote not counted.",
    "ELIGIBILITY": "We could not compete: set-aside (8(a), SDVOSB, HUBZone, WOSB ...) or other eligibility rule.",
    "INCUMBENT": "The current supplier kept the work (regular supplier to that office).",
    "VENDOR": "Supplier problem: our supplier's cost was above the winning price, or the maker sold direct.",
    "UNKNOWN": "No reason in the data. Ask the contracting officer for a debrief.",
}
# Fixed colour per code (never by rank), validated categorical palette; UNKNOWN is neutral grey.
LOSS_COLORS = {"PRICE": "#257de0", "COMPLIANCE": "#f47230", "ELIGIBILITY": "#00b894", "INCUMBENT": "#f2a600",
               "VENDOR": "#ee7fac", "UNKNOWN": "#a0a8b5"}

# dashboard reason -> loss code. The first reason in this list that a lost bid has decides its code.
_REASON_TO_CODE = [
    ("Late bid", "COMPLIANCE"),
    ("Only 1 offer counted", "COMPLIANCE"),
    ("Set-aside we may not qualify for", "ELIGIBILITY"),
    ("Supplier cost above winning price", "VENDOR"),
    ("Brand or manufacturer direct", "VENDOR"),
    ("Regular supplier to that office", "INCUMBENT"),
    ("Margin too high (cost was below award)", "PRICE"),
    ("Quantity or spec changed", "COMPLIANCE"),
    ("Possibly missing items (30%+ lower)", "COMPLIANCE"),
    ("Brand-name requirement", "COMPLIANCE"),
]

VALUE_BANDS = ["Under $10K", "$10K-$25K", "$25K-$100K", "$100K-$250K", "$250K+"]
WINDOW_BANDS = ["0-7 days", "8-14 days", "15-30 days", "31+ days"]
QUOTE_BANDS = ["0-1 quotes", "2 quotes", "3+ quotes"]
COMP_BANDS = ["Low (1-3)", "Medium (4-6)", "High (7+)"]

# Federal supply groups (first 2 digits of a product PSC) -> short product type
_FSG = {
    "10": "Weapons", "11": "Nuclear ordnance", "12": "Fire control equipment", "13": "Ammunition & explosives",
    "14": "Guided missiles", "15": "Aircraft & airframe parts", "16": "Aircraft components",
    "17": "Aircraft ground equipment", "18": "Space vehicles", "19": "Ships & small craft",
    "20": "Ship & marine equipment", "22": "Railway equipment", "23": "Vehicles & trailers",
    "24": "Tractors", "25": "Vehicle components", "26": "Tires & tubes", "28": "Engines & turbines",
    "29": "Engine accessories", "30": "Power transmission equipment", "31": "Bearings",
    "32": "Woodworking machinery", "34": "Metalworking machinery", "35": "Service & trade equipment",
    "36": "Special industry machinery", "37": "Agricultural machinery", "38": "Construction & mining equipment",
    "39": "Materials handling equipment", "40": "Rope, cable & chain", "41": "Refrigeration & HVAC",
    "42": "Fire, rescue & safety equipment", "43": "Pumps & compressors", "44": "Furnaces & drying equipment",
    "45": "Plumbing & heating", "46": "Water purification", "47": "Pipe, hose & fittings", "48": "Valves",
    "49": "Maintenance & shop equipment", "51": "Hand tools", "52": "Measuring tools",
    "53": "Hardware & abrasives", "54": "Prefab structures & scaffolding", "55": "Lumber & millwork",
    "56": "Construction materials", "58": "Communication & detection equipment",
    "59": "Electrical & electronic components", "60": "Fiber optics", "61": "Electric wire & power distribution",
    "62": "Lighting & lamps", "63": "Alarm & security systems", "65": "Medical & dental supplies",
    "66": "Instruments & lab equipment", "67": "Photographic equipment", "68": "Chemicals",
    "69": "Training aids", "70": "IT equipment & software", "71": "Furniture", "72": "Household furnishings",
    "73": "Food service equipment", "74": "Office machines", "75": "Office supplies", "76": "Books & maps",
    "77": "Musical & recreational electronics", "78": "Recreational & athletic equipment",
    "79": "Cleaning equipment & supplies", "80": "Brushes, paints & adhesives", "81": "Containers & packaging",
    "83": "Textiles, tents & flags", "84": "Clothing & individual equipment", "85": "Toiletries",
    "87": "Agricultural supplies", "88": "Live animals", "89": "Food", "91": "Fuels & lubricants",
    "93": "Nonmetallic fabricated materials", "94": "Nonmetallic crude materials", "95": "Metal bars & sheets",
    "96": "Ores & minerals", "99": "Miscellaneous",
}
_SERVICE = {"A": "R&D services", "B": "Studies & analysis", "C": "Architect & engineering", "D": "IT services",
            "E": "Purchase of structures", "F": "Natural resources services", "G": "Social services",
            "H": "Quality control & inspection", "J": "Maintenance & repair", "K": "Modification of equipment",
            "L": "Technical representative", "M": "Facility operation", "N": "Installation of equipment",
            "P": "Salvage services", "Q": "Medical services", "R": "Professional & admin support",
            "S": "Utilities & housekeeping", "T": "Photo, mapping & printing", "U": "Education & training",
            "V": "Transportation & travel", "W": "Lease / rental of equipment", "X": "Lease of facilities",
            "Y": "Construction", "Z": "Maintenance of real property"}

# what we expect in master_additions.csv (accepts several spellings of each header)
_ADD_COLS = {
    "bid_id": ["bid_id", "bid id", "bidid"],
    "team_lead": ["team_lead", "team lead", "lead", "approved by", "approved_by"],
    "vendor_quotes": ["vendor_quotes", "vendor quotes", "number of vendor quotes", "quotes", "# vendor quotes"],
    "brand": ["brand", "manufacturer", "brand name"],
    "product_type": ["product_type", "product type", "category"],
    "loss_code": ["loss_code", "loss reason code", "loss reason", "loss_reason_code"],
    "submitted_date": ["submitted_date", "submitted date", "submission date", "date submitted"],
    "bidder": ["bidder", "bidder name", "agent"],
}


def product_type_from_psc(psc) -> str:
    p = str(psc or "").strip().upper()
    if not p or p == "UNKNOWN":
        return ""
    if p[:2].isdigit():
        return _FSG.get(p[:2], "Other products")
    return _SERVICE.get(p[0], "Other services")


def auto_loss_code(r) -> str:
    """First guess of the loss code from what the dashboard already found. Bidders should confirm it."""
    if str(r.get("status")) != "Lost":
        return ""
    reasons = str(r.get("loss_reason") or "").split("; ")
    for reason, code in _REASON_TO_CODE:
        if reason in reasons:
            return code
    gap = r.get("price_gap_pct")
    if r.get("price_position") == "Higher price" or (pd.notna(gap) and gap > 0):
        return "PRICE"
    return "UNKNOWN"


def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9#]+", " ", str(h).lower()).strip()


def read_additions(src=None) -> pd.DataFrame:
    """Reads master_additions.csv (or an uploaded csv/xlsx). Returns one row per bid_id with known columns."""
    if src is None:
        if not ADDITIONS.exists():
            return pd.DataFrame(columns=list(_ADD_COLS))
        src = ADDITIONS
    name = str(getattr(src, "name", src)).lower()
    df = pd.read_excel(src, dtype=str) if name.endswith((".xlsx", ".xls", ".xlsm")) else \
        pd.read_csv(src, dtype=str, encoding_errors="replace")
    ren = {}
    for col in df.columns:
        for key, names in _ADD_COLS.items():
            if _norm(col) in {_norm(x) for x in names} and key not in ren.values():
                ren[col] = key
                break
    df = df.rename(columns=ren)
    if "bid_id" not in df:
        raise ValueError("The file needs a 'Bid ID' column.")
    df = df[[c for c in _ADD_COLS if c in df.columns]].copy()
    for c in df.columns:
        df[c] = df[c].fillna("").astype(str).str.strip()
    df["bid_id"] = df["bid_id"].str.upper()
    df = df[df["bid_id"].ne("")].drop_duplicates("bid_id", keep="last")
    return df


def build(b: pd.DataFrame, notices: pd.DataFrame | None = None, additions: pd.DataFrame | None = None) -> pd.DataFrame:
    """The master table. b = the dashboard's bids (all columns from core.data)."""
    m = b.copy()
    m["status"] = m["status"].astype(str)
    add = read_additions() if additions is None else additions
    add = add.drop_duplicates("bid_id", keep="last").set_index("bid_id") if len(add) else pd.DataFrame(index=pd.Index([], name="bid_id"))
    key = m["bid_id"].fillna("").astype(str).str.upper()

    def from_add(col: str) -> pd.Series:
        if col not in add:
            return pd.Series("", index=m.index)
        return key.map(add[col]).fillna("").astype(str).str.strip()

    # --- bidder and team lead ---
    bidder = from_add("bidder")
    m["bidder"] = bidder.where(bidder.ne(""), m["agent"].fillna("").astype(str).str.strip()).str.title()
    m.loc[m["bidder"].isin(["", "Unknown", "Nan"]), "bidder"] = ""
    lead = from_add("team_lead")
    approved = m["approved_by"].fillna("").astype(str).str.strip() if "approved_by" in m else ""
    m["team_lead"] = lead.where(lead.ne(""), approved).str.title()
    m.loc[m["team_lead"].isin(["Nan"]), "team_lead"] = ""

    # --- loss reason code ---
    auto = m.apply(auto_loss_code, axis=1)
    typed = from_add("loss_code").str.upper().str.strip()
    typed = typed.where(typed.isin(LOSS_CODES), "")
    lost = m["status"].eq("Lost")
    m["loss_code"] = np.where(lost, np.where(typed.ne(""), typed, auto), "")
    m["loss_code_source"] = np.where(lost, np.where(typed.ne(""), "Bidder", "Auto (please confirm)"), "")

    # --- vendor quotes ---
    m["vendor_quotes"] = pd.to_numeric(from_add("vendor_quotes"), errors="coerce")
    m["quote_band"] = pd.cut(m["vendor_quotes"], [-1, 1, 2, 10_000], labels=QUOTE_BANDS)

    # --- days submitted before the deadline ---
    sub = pd.to_datetime(from_add("submitted_date"), errors="coerce")
    m["submitted_date"] = sub.fillna(_naive(m["bid_date"]))
    m["submitted_date_source"] = np.where(sub.notna(), "Bidder", np.where(m["bid_date"].notna(), "Sheet date", ""))
    dl = _naive(m["deadline"])
    m["days_before_deadline"] = (dl - m["submitted_date"].dt.normalize()).dt.days
    # If most sheet dates equal the deadline, the sheet date is probably the due date, not the day we submitted:
    # then late / last-day counts only use dates typed in the fill-in sheet.
    sheet = m["submitted_date_source"].eq("Sheet date")
    zero_share = m.loc[sheet, "days_before_deadline"].eq(0).mean() if sheet.any() else 0
    m["date_trusted"] = m["submitted_date_source"].eq("Bidder") | (sheet & (zero_share <= 0.5))
    m["late"] = m["days_before_deadline"].lt(0) & m["date_trusted"]
    m["last_day"] = m["days_before_deadline"].eq(0) & m["date_trusted"]

    # --- brand and product type ---
    m["brand"] = from_add("brand")
    ptype = from_add("product_type")
    guess = m["psc"].map(product_type_from_psc) if "psc" in m else ""
    m["product_type"] = ptype.where(ptype.ne(""), guess)
    m["product_type_source"] = np.where(ptype.ne(""), "Bidder", np.where(m["product_type"].ne(""), "From PSC code", ""))
    m["brand_name_buy"] = _brand_name_buy(m, notices)

    # --- value band and margin ---
    m["value_band"] = pd.cut(m["gross_sales"], [-np.inf, 10_000, 25_000, 100_000, 250_000, np.inf],
                             labels=VALUE_BANDS, right=False)
    m.loc[m["gross_sales"].isna() | m["gross_sales"].le(0), "value_band"] = np.nan
    m["margin_pct"] = np.where(m["gross_sales"] > 0, m["gross_profit"] / m["gross_sales"] * 100, np.nan)

    # --- results ---
    m["won"] = m["status"].eq("Won")
    m["lost"] = lost
    m["decided"] = m["won"] | m["lost"]
    m["won_value"] = np.where(m["won"], m["award_total"].where(m["award_total"].gt(0), m["gross_sales"]), np.nan)
    m["winning_price"] = np.where(lost, m["award_total"], np.nan)
    m["near_miss"] = lost & m["price_gap_pct"].between(0, NEAR_MISS_PCT)
    m["competition_band"] = pd.cut(m["offers_received"], [0, 3, 6, 10_000], labels=COMP_BANDS)
    m["crowded"] = m["offers_received"].ge(CROWDED_OFFERS)
    m["incumbent_held"] = m["loss_code"].eq("INCUMBENT") | (lost & m["winner_office_awards"].fillna(0).ge(5))
    fp = _naive(m["first_posted"]) if "first_posted" in m else pd.Series(pd.NaT, index=m.index)
    m["response_window_days"] = (dl - fp).dt.days
    m.loc[m["response_window_days"].lt(0), "response_window_days"] = np.nan
    m["window_band"] = pd.cut(m["response_window_days"], [-1, 7, 14, 30, 100_000], labels=WINDOW_BANDS)
    m["days_to_award"] = (_naive(m["award_date"]) - m["submitted_date"].dt.normalize()).dt.days
    m.loc[~m["decided"] | m["days_to_award"].lt(0), "days_to_award"] = np.nan
    m["first_winner"] = np.where(lost, m["winners"].fillna("").astype(str).str.split("; ").str[0], "")
    m["buyer"] = m["office"].fillna("").astype(str).where(m["office"].notna(), m["agency"].astype(str))
    m["month"] = m["submitted_date"].dt.to_period("M").dt.to_timestamp()
    return m


def _naive(s: pd.Series) -> pd.Series:
    """Dates without time zone, at midnight (so day differences are whole days)."""
    return pd.to_datetime(s, errors="coerce", utc=True).dt.tz_convert(None).dt.normalize()


def _brand_name_buy(m: pd.DataFrame, n: pd.DataFrame | None) -> pd.Series:
    """True when the SAM.gov notice asks for a brand name (or 'brand name or equal')."""
    if n is None or not len(n):
        return pd.Series(False, index=m.index)
    t = (n["title"].fillna("") + " " + n.get("description", pd.Series("", index=n.index)).fillna(""))
    has = t.str.contains(r"BRAND[\s-]*NAME", case=False, regex=True)
    keys = set(n.loc[has, "sol_key"])
    return m["sol_key"].isin(keys)


# ---------------------------------------------------------------------------
# Coverage of the Step 1 columns
# ---------------------------------------------------------------------------
def coverage(m: pd.DataFrame) -> pd.DataFrame:
    lost = m["lost"]
    rows = [
        ("Bidder name", m["bidder"].ne(""), "All bids", "Bid sheet (Agent)"),
        ("Team lead", m["team_lead"].ne(""), "All bids", "Bid sheet (Approved by) + your additions"),
        ("Loss reason code (confirmed by bidder)", m["loss_code_source"].eq("Bidder"), "Lost bids",
         "Your additions; the rest are auto guesses"),
        ("Loss reason code (any, incl. auto guess)", m["loss_code"].ne(""), "Lost bids", "Auto from dashboard reasons"),
        ("Number of vendor quotes", m["vendor_quotes"].notna(), "All bids", "Your additions only"),
        ("Days submitted before deadline", m["days_before_deadline"].notna(), "All bids",
         "Submitted date (or sheet date) vs SAM.gov deadline"),
        ("Brand", m["brand"].ne(""), "All bids", "Your additions only"),
        ("Product type", m["product_type"].ne(""), "All bids", "Your additions, else PSC code"),
        ("Value band", m["value_band"].notna(), "All bids", "Our price (Gross Sales)"),
        ("Margin %", m["margin_pct"].notna(), "All bids", "Gross Profit / Gross Sales"),
        ("Offers received (competition)", m["offers_received"].notna(), "Decided bids", "USAspending.gov"),
    ]
    out = []
    for name, ok, scope, src in rows:
        base = lost if scope == "Lost bids" else m["decided"] if scope == "Decided bids" else pd.Series(True, index=m.index)
        n = int(base.sum())
        have = int((ok & base).sum())
        out.append({"Column": name, "Applies to": scope, "Bids": n, "Filled": have, "Missing": n - have,
                    "Filled %": have / n * 100 if n else np.nan, "Comes from": src})
    return pd.DataFrame(out)


def fill_in_sheet(m: pd.DataFrame) -> pd.DataFrame:
    """The sheet bidders fill in. Guesses sit in 'Suggested ...' columns: copy one into the real column to confirm it.
    Only the real columns (Loss Reason Code, Product Type, Submitted Date ...) are read back."""
    typed_code = m["loss_code"].where(m["loss_code_source"].eq("Bidder"), "")
    typed_type = m["product_type"].where(m["product_type_source"].eq("Bidder"), "")
    typed_date = m["submitted_date"].where(m["submitted_date_source"].eq("Bidder"))
    t = pd.DataFrame({
        "Bid ID": m["bid_id"], "Bidder": m["bidder"], "Team Lead": m["team_lead"], "Status": m["status"],
        "Solicitation #": m["sol_no"], "Item": m["item"], "Our price": m["gross_sales"],
        "Winning price": m["winning_price"], "Winner": m["first_winner"],
        "Loss Reason Code": typed_code, "Suggested loss code (auto)": m["loss_code"].where(typed_code.eq(""), ""),
        "Vendor Quotes": m["vendor_quotes"], "Brand": m["brand"],
        "Product Type": typed_type, "Suggested product type (from PSC)": m["product_type"].where(typed_type.eq(""), ""),
        "Submitted Date": typed_date.dt.strftime("%Y-%m-%d"),
        "Sheet date": _naive(m["bid_date"]).dt.strftime("%Y-%m-%d"),
        "Deadline": _naive(m["deadline"]).dt.strftime("%Y-%m-%d"),
    })
    return t.sort_values(["Bidder", "Status", "Bid ID"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Numbers used across the deck (computed once so totals match on every slide)
# ---------------------------------------------------------------------------
def rate(won: int, decided: int) -> float:
    return won / decided * 100 if decided else np.nan


def summary(m: pd.DataFrame) -> dict:
    won, lost = int(m["won"].sum()), int(m["lost"].sum())
    nm = m[m["near_miss"]]
    return {
        "bids": len(m), "won": won, "lost": lost, "decided": won + lost, "win_rate": rate(won, won + lost),
        "bid_value": float(m["gross_sales"].sum()), "decided_value": float(m.loc[m["decided"], "gross_sales"].sum()),
        "won_value": float(np.nansum(m["won_value"])),
        "near_misses": len(nm), "near_miss_value": float(nm["gross_sales"].sum()),
        "cancelled": int(m["status"].eq("Cancelled").sum()),
        "pending": int(m["status"].isin(["Open", "Not Awarded Yet", "Award Status Unknown"]).sum()),
        "lost_with_gap": int(m["price_gap_pct"].notna().sum()),
    }


def group_rates(m: pd.DataFrame, by: str, min_decided: int = 1) -> pd.DataFrame:
    """Bids, decided, wins, losses, win rate per value of <by>."""
    d = m[m[by].notna() & ~m[by].astype(str).isin(["", "Unknown", "Not on SAM", "nan"])]
    g = d.groupby(by, observed=True).agg(Bids=("bid_id", "count"), Won=("won", "sum"), Lost=("lost", "sum"))
    g["Decided"] = g["Won"] + g["Lost"]
    g["Win rate"] = g["Won"] / g["Decided"].replace(0, np.nan) * 100
    g = g[g["Decided"] >= min_decided].reset_index()
    return g


def leaderboard(m: pd.DataFrame) -> pd.DataFrame:
    d = m[m["bidder"].ne("")]
    g = d.groupby("bidder").agg(Bids=("bid_id", "count"), Won=("won", "sum"), Lost=("lost", "sum"),
                                Won_value=("won_value", lambda x: np.nansum(x)), Near_misses=("near_miss", "sum"),
                                Bid_value=("gross_sales", "sum"))
    g["Decided"] = g["Won"] + g["Lost"]
    g["Win rate"] = g["Won"] / g["Decided"].replace(0, np.nan) * 100
    g["Compared"] = g["Decided"] >= MIN_DECIDED
    return g.reset_index().sort_values(["Compared", "Win rate", "Decided"], ascending=False)


MISTAKES = {
    "Price too high (lost on PRICE)": "Lost with loss code PRICE",
    "Lost by under 5% (near miss)": "Lost with our price 0-5% above the winner",
    "Supplier cost above winning price": "Our cost alone was above the winning award",
    "Submitted late": "Submitted after the SAM.gov deadline",
    "Submitted on the last day": "Submitted 0 days before the deadline",
    "Compliance loss": "Lost with loss code COMPLIANCE",
    "Bid a set-aside we may not qualify for": "Lost with loss code ELIGIBILITY",
    "Only 1 vendor quote": "0-1 vendor quotes collected",
    "Price data error in the bid sheet": "Row flagged in the sheet audit",
}


def mistakes(m: pd.DataFrame) -> pd.DataFrame:
    """Controllable mistakes and how many bids had each."""
    reasons = m["loss_reason"].fillna("")
    rows = {
        "Price too high (lost on PRICE)": m["loss_code"].eq("PRICE"),
        "Lost by under 5% (near miss)": m["near_miss"],
        "Supplier cost above winning price": m["lost"] & reasons.str.contains("Supplier cost above", regex=False),
        "Submitted late": m["late"],
        "Submitted on the last day": m["last_day"],
        "Compliance loss": m["loss_code"].eq("COMPLIANCE"),
        "Bid a set-aside we may not qualify for": m["loss_code"].eq("ELIGIBILITY"),
        "Only 1 vendor quote": m["vendor_quotes"].le(1),
        "Price data error in the bid sheet": m["data_flag"].fillna("").ne(""),
    }
    t = pd.DataFrame({"Mistake": list(rows), "Bids": [int(v.sum()) for v in rows.values()]})
    t["What it means"] = t["Mistake"].map(MISTAKES)
    return t[t["Bids"] > 0].sort_values("Bids", ascending=False).reset_index(drop=True)


def hand_check_sample(m: pd.DataFrame, n: int = 10, seed: int = 11) -> pd.DataFrame:
    """10 decided bids to check by hand against the source records (same pick every time)."""
    d = m[m["decided"]]
    if not len(d):
        return d
    # take wins and losses in proportion, at least 2 wins when available
    w = d[d["won"]]
    k_w = min(len(w), max(2, round(n * len(w) / len(d))))
    pick = pd.concat([w.sample(k_w, random_state=seed),
                      d[d["lost"]].sample(min(n - k_w, int(d["lost"].sum())), random_state=seed)])
    return pick
