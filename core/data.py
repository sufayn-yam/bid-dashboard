"""
data.py - loads our SAM.gov bids, joins them to their SAM.gov notices and works out each bid's status.

Status rules:
  Won              award to YAM TECH found by any search (USAspending solicitation # / award # /
                   office + NSN, part # or item words / office + NAICS/PSC), a SAM.gov award notice, or our_awards.csv
  Lost             award to another company found the same way
  Open             the response deadline has not passed
  Cancelled        cancellation confirmed (SAM.gov notice, terminated award, or our_awards.csv)
  (also: data/award_evidence.csv made by prep/resolve_unknowns.py: local search DB, USAspending API,
   SAM.gov Contract Awards API and SAM.gov award notices; "Candidate" rows count only after you Confirm them)
  Not Awarded Yet  unresolved 1–90 days after deadline (internal rule)
  Award Status Unknown  unresolved outside that window or missing deadline
The 'Match method' column shows how each award was found. A match you reject is ignored.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

OUR_NAME = "YAM TECH"   # text that identifies us in the SAM.gov "Awardee" field

STATUS_ORDER = ["Won", "Lost", "Open", "Cancelled", "Not Awarded Yet", "Award Status Unknown"]
STATUS_COLORS = {"Won": "#0f9d74", "Lost": "#e4572e", "Open": "#1463ff", "Cancelled": "#8a94a6",
                 "Not Awarded Yet": "#0d9488", "Award Status Unknown": "#f2a541"}
STATUS_HELP = {
    "Won": "Award to us found in the award files", "Lost": "Award to another company found in the award files",
    "Open": "Deadline not passed yet", "Cancelled": "Cancellation confirmed",
    "Not Awarded Yet": "Internal pending rule: unresolved 1–90 days after deadline; outcome unverified",
    "Award Status Unknown": "Unresolved outside pending window or missing deadline"}
PENDING = ["Open", "Not Awarded Yet", "Award Status Unknown"]
PENDING_WINDOW_DAYS = 90
RECENT_DAYS = 30     # deadline passed less than this many days ago: award may not be reported yet

from core.names import clean_awardee  # noqa: E402


def _first(s: pd.Series):
    s = s.dropna()
    s = s[s.astype(str).str.strip().ne("")]
    return s.iloc[0] if len(s) else np.nan


def _load_bid_csv(path: Path) -> pd.DataFrame:
    """Normalize source headers and money values before financial calculations."""
    # Read as text first so identifiers retain leading zeros even with padded headers.
    bids = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    bids.columns = (
        bids.columns.astype(str)
        .str.replace("\u00a0", " ", regex=False)
        .str.replace("\ufeff", "", regex=False)
        .str.strip()
    )
    duplicates = bids.columns[bids.columns.duplicated()].tolist()
    if duplicates:
        raise ValueError(f"Duplicate bid CSV headers after normalization: {duplicates}")
    required = ["bid_id", "sol_no", "sol_key", "bid_date", "data_flag",
                "cost", "gross_sales", "gross_profit"]
    missing = [col for col in required if col not in bids.columns]
    if missing:
        raise ValueError(f"Missing required columns in {path}: {missing}. "
                         f"Available columns: {bids.columns.tolist()}")
    bids["data_flag"] = bids["data_flag"].fillna("")
    for col in ("cost", "gross_sales", "gross_profit"):
        raw = bids[col].astype("string").str.strip()
        cleaned = (raw.str.replace("\u00a0", "", regex=False)
                   .str.replace("$", "", regex=False)
                   .str.replace(",", "", regex=False)
                   .str.replace(r"^\((.*)\)$", r"-\1", regex=True)
                   .str.strip())
        numeric = pd.to_numeric(cleaned, errors="coerce").astype(float)
        invalid = (raw.notna() & raw.ne("") & numeric.isna()).fillna(False)
        invalid |= numeric.isin([np.inf, -np.inf])
        numeric = numeric.replace([np.inf, -np.inf], np.nan)
        if invalid.any():
            flags = bids.loc[invalid, "data_flag"]
            message = f"Invalid numeric value in {col}"
            bids.loc[invalid, "data_flag"] = flags.where(flags.eq(""), flags + "; ") + message
        bids[col] = numeric
    return bids


@st.cache_data(show_spinner=False)
def load(mtime_key: float = 0, day_key: str = "") -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Returns (bids, notices, award_links). bids has one row per bid with SAM details and status."""
    bids = _load_bid_csv(DATA / "sam_bids.csv")
    notes = pd.read_csv(DATA / "sam_records.csv", dtype=str)

    bids["bid_date"] = pd.to_datetime(bids["bid_date"], errors="coerce")
    bids["data_flag"] = bids["data_flag"].fillna("")
    bids["sol_key"] = bids["sol_key"].fillna("")
    bids["margin_pct"] = np.where(bids["gross_sales"] > 0, bids["gross_profit"] / bids["gross_sales"] * 100, np.nan)
    bids["bid_month"] = bids["bid_date"].dt.to_period("M").dt.to_timestamp()

    n = notes.copy()
    if "description" not in n:
        n["description"] = ""
    n["posted_date"] = pd.to_datetime(n["posted_date"], errors="coerce")
    n["deadline"] = pd.to_datetime(n["response_deadline"].str[:10], errors="coerce")
    n["award_date"] = pd.to_datetime(n["award_date"], errors="coerce")
    n["award_amount"] = pd.to_numeric(n["award_amount"], errors="coerce")
    n["winner"] = n["awardee"].map(clean_awardee)
    n["is_award"] = n["notice_type"].eq("Award Notice")
    n["is_cancel"] = (n["notice_type"].str.contains("Cancel", case=False, na=False)
                      | n["title"].str.contains(r"\bCANCEL", case=False, na=False))
    n["naics"] = n["naics"].str.replace(r"\.0$", "", regex=True)
    n = n.sort_values("posted_date")

    # --- solicitation-level details (taken from the non-award notices first) ---
    if "office_code" not in n:
        n["office_code"] = ""
    pre = n[~n["is_award"]]
    info = pre.groupby("sol_key").agg(
        title=("title", "last"), agency=("agency", _first), sub_tier=("sub_tier", _first),
        office=("office", _first), naics=("naics", _first), psc=("psc", _first),
        set_aside=("set_aside", _first), pop_state=("pop_state", _first), office_code=("office_code", _first),
        first_posted=("posted_date", "min"), deadline=("deadline", "max"),
        link=("link", "last"), notices=("notice_id", "count"))
    # fallback to award notices when that is all SAM has for the solicitation
    any_info = n.groupby("sol_key").agg(
        title=("title", "last"), agency=("agency", _first), sub_tier=("sub_tier", _first),
        office=("office", _first), naics=("naics", _first), psc=("psc", _first),
        set_aside=("set_aside", _first), pop_state=("pop_state", _first), office_code=("office_code", _first),
        first_posted=("posted_date", "min"), deadline=("deadline", "max"),
        link=("link", "last"), notices=("notice_id", "count"))
    info = info.combine_first(any_info)
    cancelled = n[n["is_cancel"]].groupby("sol_key").size().rename("cancel_notices")

    aw = n[n["is_award"]].copy()
    # SAM.gov often posts the same award 2-3 times (corrections, re-posts). Drop "cancellation of award"
    # notices and keep only the latest award notice per winner, so amounts are not added up twice.
    void = (aw["title"].str.contains("CANCELLATION OF AWARD", case=False, na=False)
            | aw["description"].fillna("").str.contains("cancelled in its entirety", case=False))
    aw = aw[~void]
    aw = aw.sort_values("posted_date").drop_duplicates(["sol_key", "winner"], keep="last")
    aw["us"] = aw["awardee"].str.upper().str.contains(OUR_NAME, na=False)
    award = aw.groupby("sol_key").agg(
        award_total=("award_amount", "sum"), award_notices=("notice_id", "count"),
        award_date=("award_date", "max"), we_won=("us", "any"),
        winners=("winner", lambda x: "; ".join(dict.fromkeys(w for w in x if w))),
        award_link=("link", "last"))
    award["winner_count"] = award["winners"].str.count(";") + (award["winners"] != "")

    b = bids.merge(info, left_on="sol_key", right_index=True, how="left")
    b = b.merge(award, left_on="sol_key", right_index=True, how="left")
    b = b.merge(cancelled, left_on="sol_key", right_index=True, how="left")
    b["on_sam"] = b["notices"].notna() | b["award_notices"].notna()
    today = pd.Timestamp(day_key or date.today()).normalize()

    status = np.select(
        [b["we_won"].eq(True), b["award_notices"].gt(0), b["cancel_notices"].gt(0),
         b["on_sam"] & b["deadline"].ge(today), b["on_sam"]],
        ["Won", "Lost", "Cancelled", "Open", "Award Status Unknown"], default="Award Status Unknown")
    b["status"] = pd.Series(status, index=b.index, dtype=object)   # made categorical at the end
    b["days_since_deadline"] = (today - b["deadline"]).dt.days
    b["award_source"] = np.select([b["status"].astype(str).isin(["Won", "Lost"]), b["status"].astype(str).eq("Cancelled")],
                                  ["SAM.gov award notice", "SAM.gov cancellation notice"], default="")
    b["on_sam_flag"] = b["on_sam"]
    b = apply_usaspending(b)
    b = apply_evidence(b)

    # --- price comparison on lost bids ---
    b["price_gap"] = b["gross_sales"] - b["award_total"]
    b["price_gap_pct"] = np.where((b["status"] == "Lost") & (b["award_total"] > 0) & (b["gross_sales"] > 0),
                                  (b["gross_sales"] - b["award_total"]) / b["award_total"] * 100, np.nan)
    from core.award_quality import price_screen
    b = price_screen(b)
    b = loss_reasons(b, n)
    b, links = apply_our_awards(b, n)
    b = finish_offers(b)
    b = win_reasons(b)
    b["pending_reason"] = pending_reasons(b, today)
    flagged = b["status"].eq("Award Status Unknown") & b["award_quality"].ne("")
    b.loc[flagged, "pending_reason"] = "Award match withheld: " + b.loc[flagged, "award_quality"]
    b = apply_pending_window(b, today)
    b["match_method"] = b["award_source"].fillna("")
    from core.award_quality import match_confidence
    b["match_confidence"] = match_confidence(b)
    b["status"] = pd.Categorical(b["status"], categories=STATUS_ORDER, ordered=True)
    notes = load_notes()
    b["note"] = b["bid_id"].map(notes).fillna("")
    b["for_display_naics"] = b["naics"].fillna("Unknown")
    b["agency"] = b["agency"].fillna("Not on SAM")
    b["set_aside"] = b["set_aside"].fillna("Unknown")
    b["naics"] = b["naics"].fillna("Unknown")
    b["psc"] = b["psc"].fillna("Unknown")
    return b, n, links


# ---------------------------------------------------------------------------
# Why we lost - specific reasons from the data
# ---------------------------------------------------------------------------
PRICE_ORDER = ["Lower price", "Close on price", "Higher price", "No price"]
PRICE_COLORS = {"Lower price": "#1463ff", "Close on price": "#f2a541", "Higher price": "#e4572e",
                "No price": "#c3cad6"}
PRICE_HELP = {"Lower price": "we were more than 5% below the winning award",
              "Close on price": "within 5% of the winning award (higher or lower)",
              "Higher price": "we were more than 5% above the winning award",
              "No price": "our price or the award amount is missing"}

# Every reason the dashboard can give, with a one-line meaning (shown as help on the page).
REASONS = {
    "Late bid": "Our sheet date is after the response deadline.",
    "Only 1 offer counted": "USAspending says 1 offer was received, so our quote was probably not counted.",
    "Split / multiple award": "The buy was split between several companies.",
    "Different scope / quantity": "The award is far from our price (60% lower or 150% higher): it covered a different quantity, scope or option years.",
    "Quantity or spec changed": "The notice title changed between posts (amendment), so we may have priced an old quantity or spec.",
    "Brand or manufacturer direct": "The winner's name matches the brand in the notice: the maker sold direct.",
    "Brand-name requirement": "Brand name buy: an 'or equal' item or an unauthorized reseller can be rejected.",
    "Set-aside we may not qualify for": "8(a), SDVOSB, HUBZone, WOSB or similar set-aside.",
    "Supplier cost above winning price": "Our cost alone was higher than the winning award: we need a cheaper source.",
    "Margin too high (cost was below award)": "Our cost was below the winning award: a smaller markup would have won.",
    "Possibly missing items (30%+ lower)": "We were 30-60% cheaper: check that every line, accessory and shipping was priced.",
    "Many competitors (6+ offers)": "USAspending shows 6 or more offers: a crowded field where the lowest acceptable offer wins.",
    "Regular supplier to that office": "The winner has 5+ awards at the same contracting office on SAM.gov.",
    "Tie-break: delivery / past performance": "Prices were within 5%: the CO likely chose on delivery time, past performance or technical fit.",
    "Experienced federal seller": "The winner has 20+ award notices on SAM.gov this year (past performance).",
    "Our price data unreliable (sheet issue)": "The sheet row has a problem (for example the total typed in Gross Profit).",
    "Not in data: ask for debrief": "SAM.gov does not show why. Ask the contracting officer for a debrief.",
}
_PALETTE = ["#7a1f0f", "#9b2c8f", "#8a94a6", "#5b3fd1", "#1463ff", "#0b7a8a", "#127a5a", "#b8860b", "#6b7c3a",
            "#3c6e71", "#d1495b", "#e4572e", "#f2a541", "#00798c", "#a0a8b5", "#3d4a5c", "#7d5ba6"]
REASON_COLORS = dict(zip(REASONS, _PALETTE))
_SPECIAL_SETASIDE = re.compile(r"8\(A\)|SERVICE-DISABLED|SDVOSB|HUBZONE|WOMEN|WOSB|EDWOSB|VETERAN-OWNED|VOSB|"
                               r"INDIAN|ALASKA NATIVE|ISBEE", re.I)

_GENERIC = {"GOVERNMENT", "NATIONAL", "SERVICE", "SERVICES", "SOLUTIONS", "SUPPLY", "SUPPLIES", "GROUP",
            "TECHNOLOGY", "TECHNOLOGIES", "INDUSTRIES", "FEDERAL", "SYSTEMS", "INTERNATIONAL", "ENTERPRISES",
            "COMPANY", "AMERICA", "AMERICAN", "GLOBAL", "DISTRIBUTION", "PRODUCTS", "EQUIPMENT", "SCIENTIFIC",
            "SOURCE", "SOURCING", "LOGISTICS", "MACHINES", "METALS", "ELECTRIC", "MATERIAL", "HANDLING", "TRAILER",
            "TRAILERS", "CARGO", "FURNITURE", "SALES", "PARTNERS", "CONSULTING", "SPECIALIZED", "TECH", "WIRE",
            "ROPE", "RIGGING", "WEST", "EAST", "NORTH", "SOUTH", "COAST", "CENTRAL", "UNITED", "STATES", "SAFETY",
            "ENGINEERING", "ENVIRONMENTAL", "MEDICAL", "OFFICE", "SYSTEM", "POWER", "WATER", "AWARD", "TRADING"}


def _norm_title(t) -> str:
    t = re.sub(r"^[A-Z0-9]{2,4}--", "", str(t).upper().strip())
    return re.sub(r"[^A-Z0-9 ]", " ", t)


def _titles_changed(titles: list[str]) -> bool:
    sets = [set(_norm_title(t).split()) for t in titles if isinstance(t, str) and t.strip()]
    sets = [x for x in sets if x]
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            a, c = sets[i], sets[j]
            if len(a & c) / max(len(a | c), 1) < 0.6:
                return True
    return False


def _load_csv(name: str) -> pd.DataFrame:
    p = DATA / name
    return pd.read_csv(p, dtype=str) if p.exists() else pd.DataFrame()


def loss_reasons(b: pd.DataFrame, n: pd.DataFrame) -> pd.DataFrame:
    """For every lost bid adds:
       price_position  Lower price / Close on price / Higher price / No price
       loss_reason     the other reasons found in the data ('; ' separated), or 'Not in data: ask for debrief'
       loss_main       the first (strongest) reason
    plus evidence columns offers_received / competition / winner_office_awards / winner_total_awards."""
    b = b.copy()
    titles = n.groupby("sol_key")["title"].apply(list).to_dict()
    texts = (n.assign(t=n["title"].fillna("") + " " + n["description"].fillna(""))
             .groupby("sol_key")["t"].apply(" ".join).str.upper().to_dict())
    piids = n[n["is_award"]].sort_values("posted_date").groupby("sol_key")["award_number"].last().to_dict()
    sam_piid = b["sol_key"].map(piids)
    b["award_piid"] = b["award_piid"].where(b["award_piid"].fillna("").ne(""), sam_piid) if "award_piid" in b \
        else sam_piid

    ws = _load_csv("winner_stats.csv")
    office_n, total_n = {}, {}
    if len(ws):
        for c in ("office_awards", "total_awards"):
            ws[c] = pd.to_numeric(ws[c], errors="coerce").fillna(0)
        office_n = ws.groupby(["winner", "office"])["office_awards"].max().to_dict()
        total_n = ws.groupby("winner")["total_awards"].max().to_dict()
    uws = _load_csv("usa_winner_stats.csv")
    usa_office_n = {}
    if len(uws):
        uws["office_awards"] = pd.to_numeric(uws["office_awards"], errors="coerce").fillna(0)
        usa_office_n = uws.set_index(["recipient", "office_code"])["office_awards"].to_dict()
    det = _load_csv("award_details.csv")
    det_map = det.drop_duplicates("piid").set_index("piid").to_dict("index") if len(det) and "piid" in det else {}

    pos, reasons, offers, comp, regular, total = [], [], [], [], [], []
    for _, r in b.iterrows():
        lost = r["status"] == "Lost"
        d = det_map.get(str(r.get("award_piid")), {}) if lost else {}
        off = pd.to_numeric(r.get("usa_offers"), errors="coerce")
        if pd.isna(off):
            off = pd.to_numeric(d.get("offers_received"), errors="coerce")
        offers.append(off)
        ucomp = r.get("usa_competition")
        comp.append(ucomp if isinstance(ucomp, str) and ucomp else
                    " / ".join(x for x in (d.get("extent_competed"), d.get("solicitation_procedures"))
                               if isinstance(x, str) and x))
        w = str(r.get("winners") or "").split("; ")[0]
        oc = str(r.get("office_code") or "").upper() or str(r.get("sol_key", ""))[:6]
        reg = max(office_n.get((w, r.get("office")), 0), usa_office_n.get((w.upper(), oc), 0)) if lost else 0
        tot = total_n.get(w, 0) if lost else 0
        regular.append(reg)
        total.append(tot)
        if not lost:
            pos.append("")
            reasons.append("")
            continue

        gap, cost, award = r["price_gap_pct"], r.get("cost"), r.get("award_total")
        if pd.isna(gap):
            p = "No price"
        elif gap < -5:
            p = "Lower price"
        elif gap > 5:
            p = "Higher price"
        else:
            p = "Close on price"
        pos.append(p)

        text = texts.get(r["sol_key"], "") + " " + str(r.get("item", "")).upper()
        out = []
        # --- reasons that apply to any price position ---
        dl = r["deadline"]
        if pd.notna(dl) and pd.notna(r["bid_date"]) and r["bid_date"].normalize() > dl.normalize():
            out.append("Late bid")
        if pd.notna(off) and off <= 1:
            out.append("Only 1 offer counted")
        elif pd.notna(off) and off >= 6:
            out.append("Many competitors (6+ offers)")
        if r.get("winner_count", 0) > 1:
            out.append("Split / multiple award")
        if pd.notna(gap) and (gap <= -60 or gap >= 150):
            out.append("Different scope / quantity")
        if pd.notna(gap) and abs(gap) > 15 and _titles_changed(titles.get(r["sol_key"], [])):
            out.append("Quantity or spec changed")
        wwords = {x for x in re.findall(r"[A-Z]{4,}", w) if x not in _GENERIC}
        maker = bool(wwords & set(re.findall(r"[A-Z]{4,}", text)))
        if maker:
            out.append("Brand or manufacturer direct")
        elif re.search(r"BRAND[\s-]*NAME", text):
            out.append("Brand-name requirement")
        if _SPECIAL_SETASIDE.search(str(r.get("set_aside") or "")):
            out.append("Set-aside we may not qualify for")
        if reg >= 5:
            out.append("Regular supplier to that office")
        if tot >= 20 and reg < 5:
            out.append("Experienced federal seller")
        if r.get("data_flag"):
            out.append("Our price data unreliable (sheet issue)")
        # --- reasons specific to the price position ---
        if p == "Lower price" and -60 < gap <= -30 and "Quantity or spec changed" not in out:
            out.append("Possibly missing items (30%+ lower)")
        if p == "Higher price" and pd.notna(cost) and pd.notna(award) and award > 0:
            out.append("Supplier cost above winning price" if cost >= award else "Margin too high (cost was below award)")
        if p == "Close on price":
            if pd.notna(cost) and pd.notna(award) and r["gross_sales"] > award and cost < award:
                out.append("Margin too high (cost was below award)")
            out.append("Tie-break: delivery / past performance")
        # nothing in the data explains a loss at a lower or close price -> debrief
        explained = [x for x in out if x not in ("Experienced federal seller", "Tie-break: delivery / past performance",
                                                 "Our price data unreliable (sheet issue)",
                                                 "Many competitors (6+ offers)")]
        if not explained and p in ("Lower price", "Close on price", "No price"):
            out.append("Not in data: ask for debrief")
        if not out:
            out.append("Not in data: ask for debrief")
        rank = list(REASONS)
        out = sorted(dict.fromkeys(out), key=rank.index)   # strongest reason first
        reasons.append("; ".join(out))

    b["price_position"] = pos
    b["loss_reason"] = reasons
    b["loss_main"] = b["loss_reason"].str.split("; ").str[0].fillna("")
    b["offers_received"] = offers
    b["competition"] = comp
    b["winner_office_awards"] = regular
    b["winner_total_awards"] = total
    return b


# ---------------------------------------------------------------------------
# USAspending results (data/bid_results.csv, made by prep/build_usaspending.py)
# ---------------------------------------------------------------------------
def apply_usaspending(b: pd.DataFrame) -> pd.DataFrame:
    """USAspending is the main source for Won / Lost / Cancelled. SAM.gov award notices are used only for
    bids USAspending has no award for. (Your own data/our_awards.csv still overrides both.)
    Every match level counts (the match method is kept). A match you reject on the Our bids page is
    ignored; rejections are kept in data/match_decisions.csv."""
    b = b.copy()
    for c in ("usa_offers", "usa_competition", "usa_set_aside", "usa_match", "award_piid", "rejected_match"):
        b[c] = np.nan if c == "usa_offers" else ""
    b["award_quality"] = ""
    b["raw_award_amount"] = np.nan
    b["review_candidate_piid"] = ""
    b["candidate_award_date"] = pd.NaT
    b["candidate_award_link"] = ""
    b["candidate_award_description"] = ""
    b["candidate_current_value"] = np.nan
    res = _load_csv("bid_results.csv")
    if res.empty or "result" not in res:
        return b
    res = res.drop_duplicates("bid_id").set_index("bid_id")
    for c in ("winning_price", "winner_count", "offers_received"):
        res[c] = pd.to_numeric(res.get(c), errors="coerce")
    res["award_date"] = pd.to_datetime(res.get("award_date"), errors="coerce")
    from core.award_quality import load_awards, conflict, blocking_conflict, corroborated, financial
    evidence = load_awards(DATA)
    dec = load_decisions()
    hit = b["bid_id"].isin(res.index[res["result"].isin(["Won", "Lost", "Cancelled"])])
    for i in b.index[hit]:
        r = res.loc[b.at[i, "bid_id"]]
        method = str(r.get("match_method") or "")
        piid = str(r.get("award_piid") or "")
        decision = dec.get((b.at[i, "bid_id"], piid), "")
        if decision == "Reject":
            b.at[i, "rejected_match"] = piid
            continue
        inferred_loss = r["result"] == "Lost" and method != "Solicitation #"
        if inferred_loss:
            winner = r.get("winner")
            if (not method.strip() or pd.isna(r.get("match_method")) or not piid.strip()
                    or pd.isna(r.get("award_piid")) or not isinstance(winner, str) or not winner.strip()
                    or re.search(r"\bYAM\s*TECH\b", winner, re.I)
                    or b.at[i, "status"] in ("Won", "Cancelled")):
                continue
        # a cancellation confirmed on SAM.gov is not overruled by a loose (office + item / NAICS) match
        if b.at[i, "status"] == "Cancelled" and method.startswith("Office"):
            continue
        a = evidence.get(str(b.at[i, "bid_id"]))
        if r["result"] == "Lost":
            b.at[i, "review_candidate_piid"] = piid
            b.at[i, "candidate_award_date"] = r["award_date"]
            b.at[i, "candidate_award_link"] = r["link"] if isinstance(r.get("link"), str) else ""
            if a is not None and not a.empty:
                b.at[i, "candidate_award_description"] = " | ".join(dict.fromkeys(a.get("description", pd.Series(dtype=str)).dropna().astype(str)))[:2000]
                if "award_key" in a and "current_value" in a and a["award_key"].nunique() == 1:
                    cv = pd.to_numeric(a["current_value"], errors="coerce").dropna().unique()
                    if len(cv) == 1:
                        b.at[i, "candidate_current_value"] = cv[0]
            reason = conflict(b.loc[i], r, a)
            if reason:
                b.at[i, "award_quality"] = reason
            if blocking_conflict(reason) and decision != "Confirm" and not corroborated(b.loc[i], r, a):
                b.at[i, "award_quality"] = reason
                b.at[i, "rejected_match"] = piid
                b.at[i, "review_candidate_piid"] = piid
                b.at[i, "raw_award_amount"] = r["winning_price"]
                continue
        if r["result"] == "Lost" and decision != "Confirm" and not corroborated(b.loc[i], r, a):
            b.at[i, "award_quality"] = "; ".join(x for x in (b.at[i, "award_quality"], "No independent product corroboration for inferred link") if x)
        b.at[i, "status"] = r["result"]
        b.at[i, "winners"] = r.get("winner", "") if isinstance(r.get("winner"), str) else ""
        b.at[i, "winner_count"] = r["winner_count"]
        b.at[i, "raw_award_amount"] = r["winning_price"]
        if r["result"] == "Lost":
            amount, reason = financial(r, a)
            b.at[i, "award_total"] = amount
            b.at[i, "award_quality"] = "; ".join(x for x in (b.at[i, "award_quality"], reason) if x)
        else:
            b.at[i, "award_total"] = r["winning_price"]
        b.at[i, "award_date"] = r["award_date"]
        if isinstance(r.get("link"), str) and r["link"]:
            b.at[i, "award_link"] = r["link"]
        b.at[i, "award_piid"] = piid
        b.at[i, "usa_offers"] = r["offers_received"]
        b.at[i, "usa_competition"] = " / ".join(x for x in (r.get("extent_competed"), r.get("solicitation_procedures"))
                                                if isinstance(x, str) and x)
        b.at[i, "usa_set_aside"] = r.get("set_aside", "") if isinstance(r.get("set_aside"), str) else ""
        b.at[i, "usa_match"] = method
        b.at[i, "award_source"] = f"USAspending: {method.replace(' (please check)', '')}" + (" [accepted loss policy]" if inferred_loss else "")
    return b


# ---------------------------------------------------------------------------
# Award search results (data/award_evidence.csv, made by prep/resolve_unknowns.py)
# ---------------------------------------------------------------------------
_SOURCE_RANK = ["SAM.gov Contract Awards API", "USAspending API", "Local DB: USAspending archive",
                "SAM.gov Opportunities API (award notice)", "Local DB: SAM.gov award notice"]


def apply_evidence(b: pd.DataFrame) -> pd.DataFrame:
    """Gives a result to bids that are still unknown, from the award search evidence.
    Exact (solicitation # on the award / notice) and Strong (award # made from the solicitation #) are used
    automatically. Candidates (word search) are used only after you Confirm them. Rejected awards are ignored."""
    b = b.copy()
    ev = _load_csv("award_evidence.csv")
    if ev.empty or "level" not in ev:
        return b
    ev = ev.fillna("")
    dec = load_decisions()
    ev["decision"] = [dec.get((str(x).strip().upper(), str(p).strip()), "") for x, p in zip(ev["bid_id"], ev["award_piid"])]
    rejected = ev[ev["decision"].eq("Reject")].groupby(ev["bid_id"].astype(str).str.upper())["award_piid"].agg("; ".join)
    ev = ev[ev["decision"].ne("Reject")]
    for bid, piids in rejected.items():
        hit = b.index[b["bid_id"].astype(str).str.upper().eq(bid) & b["status"].eq("Award Status Unknown")]
        if len(hit) and not str(b.at[hit[0], "rejected_match"] or ""):
            b.at[hit[0], "rejected_match"] = piids
    ev["_rank"] = ev["source"].map({s: i for i, s in enumerate(_SOURCE_RANK)}).fillna(len(_SOURCE_RANK))
    ev["_pk"] = ev["award_piid"].map(_key)
    pos = {bid: i for i, bid in zip(b.index, b["bid_id"].astype(str).str.upper())}
    for bid, g in ev.groupby(ev["bid_id"].astype(str).str.upper()):
        i = pos.get(bid)
        if i is None or b.at[i, "status"] != "Award Status Unknown":
            continue
        use = g[g["level"].eq("Exact")]
        if use.empty:
            use = g[g["level"].eq("Strong")]
        if use.empty:
            use = g[g["level"].eq("Candidate") & g["decision"].eq("Confirm")].assign(match_on="Confirmed by you")
        if use.empty:
            continue
        use = use.sort_values("_rank")
        awards = use[use["outcome"].ne("Cancelled")]
        # the same award found by several sources is counted once (best source first)
        awards = pd.concat([awards[awards["_pk"].ne("")].drop_duplicates("_pk"), awards[awards["_pk"].eq("")]])
        ours, others = awards[awards["outcome"].eq("Ours")], awards[awards["outcome"].ne("Ours")]
        if len(ours):
            res, w = "Won", ours
        elif len(others):
            res, w = "Lost", others
        else:
            res, w = "Cancelled", use
        top = w.iloc[0]
        amt = pd.to_numeric(w["amount"], errors="coerce")
        b.at[i, "status"] = res
        b.at[i, "award_source"] = f"Award search: {top['source']} ({top['match_on']})"
        b.at[i, "award_piid"] = "; ".join(dict.fromkeys(x for x in w["award_piid"] if x))
        b.at[i, "winners"] = "; ".join(dict.fromkeys(x for x in w["winner"] if x)) if res != "Cancelled" else ""
        b.at[i, "winner_count"] = w["winner"].replace("", np.nan).nunique() if res != "Cancelled" else 0
        b.at[i, "award_total"] = amt.sum() if amt.notna().any() and res != "Cancelled" else np.nan
        b.at[i, "raw_award_amount"] = b.at[i, "award_total"]
        b.at[i, "award_date"] = pd.to_datetime(w["award_date"], errors="coerce").min()
        if top["link"]:
            b.at[i, "award_link"] = top["link"]
        off = pd.to_numeric(w["offers"], errors="coerce").dropna()
        if len(off):
            b.at[i, "usa_offers"] = off.iloc[0]
        if top["match_on"] != "Solicitation #" and res == "Lost":
            b.at[i, "award_quality"] = "; ".join(x for x in (b.at[i, "award_quality"],
                                                             "Award found by award # pattern or by you, not by solicitation #") if x)
    return b


def is_dod(r) -> bool:
    a = str(r.get("agency") or "").upper()
    if any(w in a for w in ("DEFENSE", "ARMY", "NAVY", "AIR FORCE", "MARINE")):
        return True
    return bool(re.match(r"^(W[0-9A-Z]|N[0-9]|FA|SP[0-9EM]|M[0-9]|H9|HQ|HT)", str(r.get("sol_key") or "")))


DOD_DELAY_DAYS = 90       # DoD awards become public 90 days after signing
DOD_WAIT_DAYS = 180       # so a DoD award can still be hidden up to ~180 days after the deadline


def usa_coverage() -> tuple[pd.Timestamp | None, bool]:
    """(latest award date in the USAspending files, whether any USAspending results are loaded)."""
    cov = _load_csv("usa_coverage.csv")
    if len(cov) and "max_action_date" in cov:
        return pd.to_datetime(cov["max_action_date"], errors="coerce").max(), True
    return None, (DATA / "bid_results.csv").exists()


_OTHER_PORTAL = re.compile(r"^(SRC\d+|\d{6,8}(_\d+)?)$")


def pending_reasons(b: pd.DataFrame, today: pd.Timestamp) -> pd.Series:
    """Explain unresolved bids before applying the internal pending rule."""
    latest, loaded = usa_coverage()
    chk = _load_csv("award_checks.csv")
    searched = dict(zip(chk["bid_id"].str.upper(), chk["searched"].fillna(""))) if len(chk) else {}
    ran = dict(zip(chk["bid_id"].str.upper(), chk["last_run"].fillna(""))) if len(chk) else {}
    ev = _load_csv("award_evidence.csv")
    cand = set(ev.loc[ev["level"].eq("Candidate"), "bid_id"].str.upper()) if len(ev) and "level" in ev else set()
    out = []
    for _, r in b.iterrows():
        if r["status"] != "Award Status Unknown":
            out.append("")
            continue
        sk = str(r.get("sol_key") or "")
        dl = r.get("deadline")
        ref = dl if pd.notna(dl) else r.get("bid_date")
        bid = str(r.get("bid_id") or "").upper()
        online = "API" in searched.get(bid, "") or "Contract Awards" in searched.get(bid, "")
        age = (today - dl).days if pd.notna(dl) else None
        if isinstance(r.get("rejected_match"), str) and r["rejected_match"]:
            out.append(f"You rejected the matched award {r['rejected_match']}: no other award found")
        elif bid in cand:
            out.append("Possible award found: open it and Confirm or Reject on the Our bids page")
        elif sk and is_dod(r) and age is not None and age < DOD_WAIT_DAYS:
            out.append(f"DoD award not public yet: DoD publishes awards 90 days after signing; search again after "
                       f"{(dl + pd.Timedelta(days=DOD_WAIT_DAYS)):%b %d, %Y}")
        elif online and sk and r.get("on_sam_flag", False):
            out.append(f"No award published anywhere: searched {searched[bid]} (last run {ran.get(bid, '')}). "
                       "Ask the contracting officer")
        elif not sk:
            out.append("No solicitation # in our sheet: cannot search")
        elif _OTHER_PORTAL.match(sk) and not r.get("on_sam_flag", False):
            out.append("Not a SAM.gov solicitation # (looks like another portal): fix the PORTAL column")
        elif not loaded:
            out.append("USAspending award files not loaded yet: run update_data.bat")
        elif pd.notna(ref) and pd.notna(latest) and ref > latest:
            out.append(f"Award data not loaded for this period: deadline is after the latest award in your "
                       f"USAspending files ({latest:%b %d, %Y})")
        elif pd.isna(dl):
            out.append("Deadline unavailable: cannot assess the 90-day window")
        elif pd.notna(ref) and (today - ref).days < RECENT_DAYS:
            out.append("Deadline passed recently: the award may not be reported yet")
        elif not r.get("on_sam_flag", False):
            out.append("Solicitation # not found on SAM.gov or USAspending: check for a typo")
        else:
            out.append("No local award match: award outcome remains unverified. "
                       "Follow up with the contracting officer")
    return pd.Series(out, index=b.index)


def apply_pending_window(b: pd.DataFrame, today: pd.Timestamp) -> pd.DataFrame:
    """Internal reporting rule; not proof that a contract is unawarded."""
    b = b.copy()
    age = (today.normalize() - pd.to_datetime(b["deadline"], errors="coerce").dt.normalize()).dt.days
    mask = b["status"].eq("Award Status Unknown") & age.between(1, PENDING_WINDOW_DAYS)
    b["unknown_category"] = b["pending_reason"].fillna("").str.split(":", n=1).str[0].where(b["status"].eq("Award Status Unknown"), "")
    b.loc[mask, "status"] = "Not Awarded Yet"
    b.loc[mask, "pending_reason"] = ("Internal 90-day pending rule; " + age.loc[mask].astype(int).astype(str)
        + " days since response deadline. Award outcome unverified. " + b.loc[mask, "pending_reason"].fillna(""))
    b.loc[mask, "unknown_category"] = ""
    return b


DECISIONS = DATA / "match_decisions.csv"


def load_decisions() -> dict[tuple[str, str], str]:
    """{(bid_id, award #): 'Confirm' | 'Reject'} from data/match_decisions.csv."""
    if not DECISIONS.exists():
        return {}
    d = pd.read_csv(DECISIONS, dtype=str).fillna("")
    return {(r.bid_id.strip().upper(), r.award_piid.strip()): r.decision.strip().title() for r in d.itertuples()}


def save_decisions(changes: dict[tuple[str, str], str]) -> None:
    """changes = {(bid_id, award #): 'Confirm' | 'Reject' | ''}. Empty removes the decision."""
    cur = pd.read_csv(DECISIONS, dtype=str).fillna("") if DECISIONS.exists() else pd.DataFrame(
        columns=["bid_id", "award_piid", "decision", "updated"])
    keys = set(changes)
    cur = cur[[(a, p) not in keys for a, p in zip(cur["bid_id"], cur["award_piid"])]]
    now = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M")
    new = pd.DataFrame([{"bid_id": k[0], "award_piid": k[1], "decision": v, "updated": now}
                        for k, v in changes.items() if v in ("Confirm", "Reject")])
    out = pd.concat([cur, new], ignore_index=True).sort_values("bid_id")
    DECISIONS.parent.mkdir(exist_ok=True)
    out.to_csv(DECISIONS, index=False)
    load.clear()


def finish_offers(b: pd.DataFrame) -> pd.DataFrame:
    """Offers received for every Won and Lost bid: USAspending archive first, then award_details.csv."""
    b = b.copy()
    det = _load_csv("award_details.csv")
    if len(det) and "piid" in det:
        dm = det.drop_duplicates("piid").set_index("piid")
        piid = b["award_piid"].fillna("").astype(str).str.split("; ").str[0]
        b["offers_received"] = b["offers_received"].fillna(
            pd.to_numeric(piid.map(dm["offers_received"]), errors="coerce"))
        comp = piid.map(dm["extent_competed"].fillna("") + " / " + dm["solicitation_procedures"].fillna(""))
        b["competition"] = b["competition"].where(b["competition"].fillna("").ne(""), comp.fillna("").str.strip(" /"))
    won = b["status"].astype(str).isin(["Won", "Cancelled"])
    b.loc[won, "offers_received"] = b.loc[won, "offers_received"].fillna(b.loc[won, "usa_offers"])
    missing_comp = won & b["competition"].fillna("").eq("")
    b.loc[missing_comp, "competition"] = b.loc[missing_comp, "usa_competition"]
    b["offers_received"] = pd.to_numeric(b["offers_received"], errors="coerce")
    b["offers_band"] = pd.cut(b["offers_received"], [0, 1, 3, 5, 10, 10_000],
                              labels=["1 offer", "2-3 offers", "4-5 offers", "6-10 offers", "11+ offers"])
    return b


# ---------------------------------------------------------------------------
# Why we won
# ---------------------------------------------------------------------------
WIN_REASONS = {
    "Only offer received": "USAspending shows 1 offer: we were the only bidder.",
    "Few competitors (2-3 offers)": "Only 2-3 offers were received.",
    "Beat a crowded field (4+ offers)": "We won against 4 or more offers: our price was the most competitive.",
    "Sharp price (low margin)": "Our margin on this bid was in the lowest quarter of our bids.",
    "Won with a good margin": "Our margin was in the top quarter of our bids.",
    "Award matches our quote": "The award amount is within 5% of our quoted price.",
    "Award differs from our quote (check qty)": "The award amount is more than 5% away from our quote: check quantity or options.",
    "Small business set-aside": "Only small businesses could compete.",
    "Simplified acquisition (lowest price)": "Small purchase procedure: usually lowest price technically acceptable.",
    "Repeat customer office": "We won at this contracting office more than once.",
    "Agency we win often": "We have 2+ wins with this agency.",
    "No detail yet": "Run update_data.bat with the USAspending files to get offers and competition details.",
}
WIN_COLORS = dict(zip(WIN_REASONS, ["#0f9d74", "#3fb68b", "#127a5a", "#1463ff", "#5b3fd1", "#0b7a8a", "#f2a541",
                                    "#6b7c3a", "#3c6e71", "#9b2c8f", "#b8860b", "#c3cad6"]))


def win_reasons(b: pd.DataFrame) -> pd.DataFrame:
    b = b.copy()
    won = b["status"].astype(str).eq("Won")
    m = b["margin_pct"].dropna()
    lo_m, hi_m = (m.quantile(.25), m.quantile(.75)) if len(m) else (np.nan, np.nan)
    office_wins = b[won].groupby("office").size()
    agency_wins = b[won].groupby("agency").size()
    out = []
    for _, r in b.iterrows():
        if r["status"] != "Won":
            out.append("")
            continue
        x = []
        off = r.get("offers_received")
        if pd.notna(off):
            x.append("Only offer received" if off <= 1 else "Few competitors (2-3 offers)" if off <= 3
                     else "Beat a crowded field (4+ offers)")
        if pd.notna(r["margin_pct"]) and pd.notna(lo_m):
            if r["margin_pct"] <= lo_m:
                x.append("Sharp price (low margin)")
            elif r["margin_pct"] >= hi_m:
                x.append("Won with a good margin")
        aw, price = r.get("award_total"), r.get("gross_sales")
        if pd.notna(aw) and pd.notna(price) and aw > 0 and price > 0 and aw != price:
            x.append("Award matches our quote" if abs(price - aw) / aw <= .05 else "Award differs from our quote (check qty)")
        sa = str(r.get("usa_set_aside") or r.get("set_aside") or "").upper()
        if "SMALL BUSINESS" in sa:
            x.append("Small business set-aside")
        if "SIMPLIFIED" in str(r.get("competition") or "").upper():
            x.append("Simplified acquisition (lowest price)")
        if office_wins.get(r.get("office"), 0) >= 2:
            x.append("Repeat customer office")
        elif agency_wins.get(r.get("agency"), 0) >= 2:
            x.append("Agency we win often")
        if pd.isna(off) and len(x) <= 1:
            x.append("No detail yet")
        out.append("; ".join(sorted(dict.fromkeys(x), key=list(WIN_REASONS).index)))
    b["win_reason"] = out
    return b


# ---------------------------------------------------------------------------
# Our own notes (typed on the dashboard, saved in data/our_notes.csv)
# ---------------------------------------------------------------------------
NOTES = DATA / "our_notes.csv"


def load_notes() -> dict[str, str]:
    if not NOTES.exists():
        return {}
    df = pd.read_csv(NOTES, dtype=str).fillna("")
    return dict(zip(df["bid_id"].str.strip().str.upper(), df["note"]))


def save_notes(changes: dict[str, str]) -> None:
    """changes = {bid_id: note}. An empty note removes the row."""
    cur = pd.read_csv(NOTES, dtype=str).fillna("") if NOTES.exists() else pd.DataFrame(
        columns=["bid_id", "note", "updated"])
    cur = cur[~cur["bid_id"].isin(changes)]
    now = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M")
    new = pd.DataFrame([{"bid_id": k, "note": v.strip(), "updated": now} for k, v in changes.items() if v.strip()])
    out = pd.concat([cur, new], ignore_index=True).sort_values("bid_id")
    NOTES.parent.mkdir(exist_ok=True)
    out.to_csv(NOTES, index=False)
    load.clear()


# ---------------------------------------------------------------------------
# Our own awards (from USAspending.gov) - the source of truth for wins
# ---------------------------------------------------------------------------
_STOP = {"PURCHASE", "FOR", "THE", "AND", "WITH", "SUPPLIES", "NOTICE", "PROCUREMENT", "ACTION", "SEE",
         "EXTENDED", "DESCRIPTION", "SECTION", "TERMINATION", "CONVENIENCE", "ORDER", "BRAND", "NAME", "EQUAL"}


def _words(t) -> set[str]:
    return {w for w in re.findall(r"[A-Z0-9]{3,}", str(t).upper()) if w not in _STOP and not w.isdigit()}


def _key(s) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s).upper()) if pd.notna(s) and str(s).strip().upper() not in ("", "NA", "NAN") else ""


def apply_our_awards(b: pd.DataFrame, n: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reads data/our_awards.csv and links each award to one of our bids:
       1. bid_id typed in the file   2. same solicitation #   3. award # (PIID) found on a SAM notice
       4. same contracting office (first 8 characters) + matching item words (marked 'please check').
    Linked bids become Won, or Cancelled when the award status says Cancelled / Terminated."""
    path = DATA / "our_awards.csv"
    if not path.exists():
        return b, pd.DataFrame()
    a = pd.read_csv(path, dtype=str).fillna("")
    a = a[a["award_id"].str.strip().ne("")].drop_duplicates("award_id")
    sam_piid = n.dropna(subset=["award_number"]).assign(pk=lambda d: d["award_number"].map(_key))
    sam_piid = dict(zip(sam_piid["pk"], sam_piid["sol_key"]))
    item_words = b["item"].fillna("").map(_words)
    rows = []
    for _, r in a.iterrows():
        idx, how = None, ""
        if r.get("bid_id", "").strip():
            hit = b.index[b["bid_id"].eq(r["bid_id"].strip().upper())]
            if len(hit):
                idx, how = hit[0], "Bid ID in awards file"
        sk = _key(r["solicitation_id"])
        if idx is None and sk:
            hit = b.index[b["sol_key"].eq(sk)]
            if len(hit):
                idx, how = hit[0], "Solicitation #"
        pk = _key(r["award_id"])
        if idx is None and pk in sam_piid:
            hit = b.index[b["sol_key"].eq(sam_piid[pk])]
            if len(hit):
                idx, how = hit[0], "Award # on SAM.gov"
        if idx is None:
            w = _words(r["description"])
            score = item_words.map(lambda x: len(w & x)) * 1.0
            score += b["sol_key"].str[:8].eq(pk[:8]).astype(float) * 2
            best = score.max()
            if best >= 3 and (score == best).sum() == 1:
                idx, how = score.idxmax(), "Office + item words (please check)"
        rows.append({**r.to_dict(), "linked_bid": b.at[idx, "bid_id"] if idx is not None else "",
                     "match": how or "Not linked: add its bid_id in our_awards.csv", "_idx": idx})
    links = pd.DataFrame(rows)
    b = b.copy()
    for _, r in links.dropna(subset=["_idx"]).iterrows():
        i = r["_idx"]
        cancelled = bool(re.search(r"CANCEL|TERMINAT", (r.get("status", "") + " " + r.get("note", "")).upper()))
        new_status = "Cancelled" if cancelled else "Won"
        keep_usa = str(b.at[i, "award_source"] or "").startswith("USAspending") and str(b.at[i, "status"]) == new_status
        b.at[i, "status"] = new_status
        if not keep_usa:
            b.at[i, "award_source"] = "our_awards.csv" + (" (cancelled / terminated)" if cancelled else "")
        cur = b.at[i, "award_piid"]
        if pd.isna(cur) or not str(cur).strip():
            b.at[i, "award_piid"] = r.get("award_id", "")
        b.at[i, "winners"] = "YAM TECH LLC"
        b.at[i, "loss_reason"] = ""
        b.at[i, "loss_main"] = ""
        b.at[i, "price_position"] = ""
        b.at[i, "price_gap_pct"] = np.nan
        amt = pd.to_numeric(r.get("award_amount", ""), errors="coerce")
        prev_amt = b.at[i, "award_total"] if keep_usa else np.nan
        b.at[i, "award_total"] = (amt if pd.notna(amt) else prev_amt if pd.notna(prev_amt) and prev_amt > 0
                                  else (b.at[i, "gross_sales"] if not cancelled else np.nan))
    return b, links.drop(columns="_idx")


def mtime() -> float:
    files = [DATA / f for f in ("sam_bids.csv", "sam_records.csv", "our_awards.csv", "winner_stats.csv",
                                "award_details.csv", "our_notes.csv", "bid_results.csv", "usa_awards.csv",
                                "usa_winner_stats.csv", "match_decisions.csv", "usa_coverage.csv",
                                "award_evidence.csv", "award_checks.csv")]
    return max(f.stat().st_mtime for f in files if f.exists())


def get() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    return load(mtime(), date.today().isoformat())
