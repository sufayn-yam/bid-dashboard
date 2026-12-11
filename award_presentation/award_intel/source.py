"""
source.py - loads the bids exactly as the existing dashboard resolves them (same Won/Lost/pending rules),
by importing that dashboard's own core/data.py READ-ONLY. Nothing in the dashboard folders is written:
bytecode writing is switched off and none of the dashboard's save_* functions are ever called.
"""
from __future__ import annotations

import importlib
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from award_intel.companies import Company


class SourceError(RuntimeError):
    pass


def _import_dashboard(c: Company):
    sys.dont_write_bytecode = True           # never drop __pycache__ into the dashboard folders
    root = c.dashboard_root.resolve()
    if not (root / "core" / "data.py").exists():
        raise SourceError(f"Could not find the {c.name} dashboard at {root} (expected core\\data.py there). "
                          "Put the award_presentation folder inside C:\\bid-dashboard.")
    if str(root) in sys.path:
        sys.path.remove(str(root))
    sys.path.insert(0, str(root))
    mod = importlib.import_module("core.data")
    got = Path(mod.__file__).resolve().parents[1]
    if got != root:
        raise SourceError(f"Loaded the wrong dashboard code ({got}); expected {root}. Start each company from its own .bat.")
    return mod


def load(c: Company) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Returns (bids, notices, meta). meta has refresh time and file info for the header."""
    if c.key == "amafhh" and (c.data_dir / "build_in_progress.flag").exists():
        raise SourceError("The AMAFHH data build is incomplete. Run amafhh\\update_data.bat first.")
    if not (c.data_dir / "sam_bids.csv").exists():
        raise SourceError(f"{c.data_dir / 'sam_bids.csv'} not found. Run the {c.name} dashboard's data update first.")
    mod = _import_dashboard(c)
    try:
        bids, notices, _links = mod.get()
    except Exception as exc:  # surface the dashboard's own error clearly
        raise SourceError(f"The {c.name} dashboard could not load its data: {exc}") from exc
    files = [c.data_dir / f for f in ("sam_bids.csv", "sam_records.csv", "bid_results.csv", "award_evidence.csv",
                                      "award_checks.csv", "usa_awards.csv", "winner_stats.csv")]
    stamps = [f.stat().st_mtime for f in files if f.exists()]
    meta = {"refreshed": datetime.fromtimestamp(max(stamps)) if stamps else None,
            "files": [f.name for f in files if f.exists()], "dashboard_rows": len(bids)}
    meta["award_text"] = award_descriptions(c)
    bids = bids.copy()
    awards = award_file(c)
    if awards is not None:
        fill_missing_amounts(awards, notices, c)
        bids, meta["award_file"] = verify_wins(bids, awards)
    bids, meta["full_details"] = apply_full_details(bids, c)
    return bids, notices, meta


DETAIL_FILE = "award_full_details.csv"


def full_details(c: Company) -> pd.DataFrame:
    """data\award_full_details.csv (made by prep\award_full_details.py in find_awards.bat), one row per PIID."""
    p = c.data_dir / DETAIL_FILE
    if not p.exists():
        return pd.DataFrame()
    try:
        d = pd.read_csv(p, dtype=str, keep_default_na=False)
    except Exception:
        return pd.DataFrame()
    if "piid" not in d:
        return pd.DataFrame()
    d["k"] = d["piid"].map(_key)
    d["amt"] = d.get("amount_total", pd.Series("", index=d.index)).map(_money_num)
    return d[d["k"].ne("")].drop_duplicates("k", keep="last").set_index("k")


def apply_full_details(bids: pd.DataFrame, c: Company) -> tuple[pd.DataFrame, dict]:
    """Award amount = the award's total obligated amount (all modifications) for each DISTINCT award # of the bid,
    never the same award counted twice. When an award's own record names a solicitation, only awards for the bid's
    solicitation are kept. Also fills winner, UEI, award date, offers, contract type, completion date, office."""
    d = full_details(c)
    info = {"rows": len(d), "applied": 0, "amount_changed": 0, "complete": int(d.get("complete", pd.Series(dtype=str)).eq("True").sum()) if len(d) else 0}
    if not len(d) or "award_piid" not in bids:
        return bids, info
    b = bids.copy()
    for col in b.columns:
        if isinstance(b[col].dtype, pd.CategoricalDtype):
            b[col] = b[col].astype(object)
    for col in ("contract_type", "completion_date", "winner_uei", "award_department", "award_agency", "award_office",
                "award_detail_source", "award_details_missing", "amount_source"):
        if col not in b:
            b[col] = ""
        b[col] = b[col].astype(object)
    sols = b["sol_key"].fillna("").astype(str).map(_key) if "sol_key" in b else pd.Series("", index=b.index)
    by_bid: dict[str, list] = {}
    for k, ids in d.get("bid_ids", pd.Series(dtype=str)).items():
        for x in str(ids).split(";"):
            if x.strip():
                by_bid.setdefault(x.strip().upper(), []).append(k)
    bid_ids = b["bid_id"].fillna("").astype(str).str.strip().str.upper() if "bid_id" in b else pd.Series("", index=b.index)
    for i, piids in b["award_piid"].fillna("").astype(str).items():
        ks = [_key(p) for p in piids.split(";") if _key(p) in d.index]
        if not ks and str(b.at[i, "status"]) in ("Won", "Lost", "Award Status Unknown", "Not Awarded Yet"):
            ks = by_bid.get(bid_ids[i], [])          # award found by solicitation # (SAM.gov) for a bid with no award #
        if not ks:
            continue
        rows = d.loc[list(dict.fromkeys(ks))]
        same = rows[rows["sol_no"].map(_key).eq(sols[i])] if "sol_no" in rows else rows.iloc[0:0]
        if len(same):
            rows = same                      # drop awards that belong to another solicitation
        amt = rows["amt"].dropna()
        if len(amt):
            old = pd.to_numeric(pd.Series([b.at[i, "award_total"]]), errors="coerce").iloc[0] if "award_total" in b else None
            new = float(amt.sum())
            if old is None or pd.isna(old) or abs(old - new) > 0.5:
                info["amount_changed"] += 1
            b.at[i, "award_total"] = new
            b.at[i, "amount_source"] = "Award details: total obligated, all modifications" + (
                f" ({len(amt)} awards)" if len(amt) > 1 else "")
        f = lambda col: "; ".join(dict.fromkeys(x for x in rows.get(col, pd.Series(dtype=str)) if str(x).strip()))  # noqa: E731
        if str(b.at[i, "status"]) in ("Award Status Unknown", "Not Awarded Yet") and f("outcome") == "Lost":
            b.at[i, "status"] = "Lost"                # the award record names another company
            info["resolved_lost"] = info.get("resolved_lost", 0) + 1
        b.at[i, "award_piid"] = "; ".join(rows["piid"])
        if f("winner") and str(b.at[i, "status"]) != "Won":
            b.at[i, "winners"] = f("winner")
            b.at[i, "winner_count"] = len([x for x in f("winner").split("; ") if x])
        for src, dst in (("winner_uei", "winner_uei"), ("contract_type", "contract_type"),
                         ("completion_date", "completion_date"), ("department", "award_department"),
                         ("agency", "award_agency"), ("office", "award_office"), ("source", "award_detail_source"),
                         ("missing", "award_details_missing")):
            if f(src):
                b.at[i, dst] = f(src)
        if f("award_date"):
            b.at[i, "award_date"] = pd.to_datetime(rows["award_date"], errors="coerce").min()
        off = pd.to_numeric(rows.get("offers", pd.Series(dtype=str)), errors="coerce").dropna()
        if len(off):
            b.at[i, "offers_received"] = off.max()
        o = str(b.at[i, "office"]) if "office" in b else ""
        if f("office") and (not o.strip() or o.strip().lower() in ("unknown", "nan", "none", "not on sam")):
            b.at[i, "office"] = f("office")
        if f("description") and "award_description" in b and not str(b.at[i, "award_description"] or "").strip():
            b.at[i, "award_description"] = f("description")
        info["applied"] += 1
    return b, info


def award_descriptions(c: Company) -> pd.Series:
    """Award descriptions from usa_awards.csv (read-only), joined per bid_id. Used only to derive brand / product type."""
    p = c.data_dir / "usa_awards.csv"
    if not p.exists():
        return pd.Series(dtype=str)
    try:
        a = pd.read_csv(p, dtype=str, encoding_errors="replace")
    except Exception:
        return pd.Series(dtype=str)
    if "bid_id" not in a:
        return pd.Series(dtype=str)
    cols = [x for x in ("description", "desc_full", "base_description", "award_description", "transaction_description") if x in a]
    if not cols:
        return pd.Series(dtype=str)
    txt = a[cols].fillna("").astype(str).agg(" ".join, axis=1)
    return txt.groupby(a["bid_id"].astype(str).str.upper()).agg(lambda x: " | ".join(dict.fromkeys(x))[:4000])


# ---------------------------------------------------------------------------------------------
# Award file = source of truth for wins and award amounts (data\<company>\input\awards, read-only)
# ---------------------------------------------------------------------------------------------
NOT_IN_FILE = "Won - not in award file"
SAME_AWARD = "Won - same award as another bid"


def _key(v) -> str:
    import re
    return re.sub(r"[^A-Z0-9]", "", str(v or "").upper())


_COLS = {
    "piid": ["award_id_piid", "award_id", "piid", "award_number", "contract_award_id", "contract_number", "order_number"],
    "mod": ["modification_number", "mod", "modification", "mod_number"],
    "name": ["recipient_name", "recipient_name_raw", "awardee", "recipient", "awardee_name", "vendor_name"],
    "uei": ["recipient_uei", "uei", "unique_entity_id"],
    "date": ["action_date", "award_date", "date_signed", "initial_date_signed", "period_of_performance_start_date",
             "start_date", "award_signed_date", "base_obligation_date"],
    "txn": ["federal_action_obligation", "transaction_amount", "action_obligation", "obligated_amount"],
    "award_amt": ["current_total_value_of_award", "base_and_exercised_options_value", "award_amount", "total_obligation",
                  "total_dollars_obligated", "total_obligated_amount", "obligations", "amount"],
    "ceiling": ["potential_total_value_of_award", "base_and_all_options_value"],
    "sol": ["solicitation_identifier", "solicitation_number", "solicitation_id", "solicitation"],
    "agency": ["awarding_agency_name", "awarding_agency", "agency"],
    "sub": ["awarding_sub_agency_name", "awarding_sub_agency", "sub_agency"],
    "office": ["awarding_office_name", "awarding_office", "contracting_office_name", "contracting_office", "office"],
    "desc": ["prime_award_base_transaction_description", "transaction_description", "award_description", "description"],
    "offers": ["number_of_offers_received", "offers_received"],
    "link": ["usaspending_permalink", "award_link", "evidence"],
}
_BASE_MODS = {"", "0", "00", "000", "0000", "00000", "000000", "NAN", "NONE"}


def _money_num(v):
    t = str(v or "").replace("$", "").replace(",", "").strip()
    if t in ("", "--", "-", "nan", "None"):
        return None
    if t.startswith("(") and t.endswith(")"):
        t = "-" + t[1:-1]
    x = pd.to_numeric(t, errors="coerce")
    return float(x) if pd.notna(x) else None


def _ours(c: Company):
    """Identity check: the dashboard's own rule (UEI or exact legal name / alias) when available, else exact legal name."""
    try:
        cfg = importlib.import_module("company_config")
        return lambda name, uei: bool(cfg.own_recipient(name, uei))
    except Exception:
        target = {_key(c.legal_name), _key(c.name)}
        return lambda name, uei: _key(name) in target or _key(name).startswith(_key(c.name))


def award_file(c: Company):
    """Our own awards from data\\<company>\\input\\awards (CSV/XLSX USAspending exports), read-only.
    One record per contract (PIID): modifications are folded into their contract and never count as a new win.
    Award date = date of the base award (modification 0). Amount = the contract's current total when the export has it,
    else the sum of the transaction amounts (base + modifications), else the base amount."""
    folder = c.data_dir / "input" / "awards"
    paths = sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".csv", ".xlsx")) if folder.exists() else []
    if not paths:
        return None
    import re
    ours = _ours(c)
    tx = []
    for p in paths:
        try:
            df = (pd.read_excel(p, dtype=str, keep_default_na=False) if p.suffix.lower() == ".xlsx"
                  else pd.read_csv(p, dtype=str, keep_default_na=False, encoding="utf-8-sig"))
        except Exception:
            continue
        df.columns = [re.sub(r"[^a-z0-9]+", "_", str(x).lower()).strip("_") for x in df.columns]
        pick = {k: next((n for n in v if n in df.columns), None) for k, v in _COLS.items()}
        if not pick["piid"]:
            continue
        if not pick["txn"] and not pick["award_amt"]:      # any other money column ('Transaction Obligated Amount', ...)
            pick["txn"] = next((x for x in df.columns if re.search(r"amount|obligat|dollar|value", x)
                                and "potential" not in x and "ceiling" not in x and "outlay" not in x), None)
        for _, r in df.iterrows():
            g = lambda k: str(r[pick[k]]).strip() if pick[k] else ""  # noqa: E731
            if not g("piid") or not ours(g("name"), g("uei")):
                continue
            tx.append({"piid": g("piid"), "mod": g("mod").upper(), "date": pd.to_datetime(g("date"), errors="coerce"),
                       "txn": _money_num(g("txn")), "award_amt": _money_num(g("award_amt")), "ceiling": _money_num(g("ceiling")),
                       "sol": g("sol"), "agency": g("agency"), "sub": g("sub"), "office": g("office"), "desc": g("desc"), "name": g("name"),
                       "offers": _money_num(g("offers")), "link": g("link"), "file": p.name})
    if not tx:
        return []
    t = pd.DataFrame(tx)
    t["k"] = t["piid"].map(_key)
    t = t.drop_duplicates(["k", "mod", "date", "txn", "award_amt"])            # same transaction in two files
    out = []
    for k, g in t.groupby("k", sort=False):
        g = g.sort_values("date", na_position="last")
        base = g[g["mod"].isin(_BASE_MODS)]
        b0 = base.iloc[0] if len(base) else g.iloc[0]
        first = lambda col: next((v for v in list(base[col]) + list(g[col]) if v not in ("", None) and v == v), "")  # noqa: E731
        # amount: never let a blank / zero row from a second export hide a real amount
        cur = g[g["award_amt"].fillna(0) > 0]
        txn_pos = g["txn"].fillna(0)
        base_pos = base["txn"].dropna() if len(base) else pd.Series(dtype=float)
        base_pos = base_pos[base_pos > 0]
        if len(cur):
            amt, src = float(cur["award_amt"].iloc[-1]), "Award file: contract total"
        elif txn_pos.sum() > 0:
            amt = float(txn_pos.sum())
            src = "Award file: base award" if (txn_pos != 0).sum() == 1 else "Award file: base + modifications"
        elif len(base_pos):
            amt, src = float(base_pos.max()), "Award file: base award"
        else:
            amt, src = None, ""
        out.append({"piid": b0["piid"], "sol": first("sol"), "signed": b0["date"], "agency": first("agency"),
                    "sub": first("sub"), "office": first("office"), "description": first("desc"), "name": b0["name"], "link": first("link"),
                    "offers": first("offers") or None, "amount": amt, "amount_source": src,
                    "rows": [{"File": x["file"], "Mod": x["mod"] or "0", "Date": x["date"], "Transaction amount": x["txn"],
                              "Contract total": x["award_amt"], "Recipient": x["name"]} for _, x in g.iterrows()],
                    "mods": int((~g["mod"].isin(_BASE_MODS)).sum()), "ceiling": g["ceiling"].dropna().max()
                    if g["ceiling"].notna().any() else None})
    return out


def _agency_tokens(a) -> frozenset:
    import re
    return frozenset(re.findall(r"[A-Z]+", str(a).upper())) - {"DEPARTMENT", "DEPT", "OF", "THE", "AND", "U", "S"}


def _same_agency(a, known: pd.Series) -> str:
    """'Department of the Interior' -> 'INTERIOR, DEPARTMENT OF THE' when the bid sheet spells it that way."""
    t = _agency_tokens(a)
    for k in pd.unique(known.dropna().astype(str)):
        if t and _agency_tokens(k) == t:
            return k
    return a


def fill_missing_amounts(awards: list[dict], notices, c: Company) -> None:
    """An award whose file rows carry no amount gets it from the SAM.gov award notice (same award number), else from
    the dashboard's usa_awards.csv / our_awards.csv (same PIID). Read-only."""
    need = [r for r in awards if r.get("amount") is None]
    if not need:
        return
    found = {}
    if notices is not None and len(notices) and {"award_number", "award_amount"} <= set(notices.columns):
        n = notices[pd.to_numeric(notices["award_amount"], errors="coerce").gt(0)]
        for k, v in zip(n["award_number"].map(_key), pd.to_numeric(n["award_amount"], errors="coerce")):
            found.setdefault(k, (float(v), "SAM.gov award notice amount"))
    for fname in (DETAIL_FILE, "usa_awards.csv", "our_awards.csv", "award_details.csv"):
        p = c.data_dir / fname
        if not p.exists():
            continue
        try:
            a = pd.read_csv(p, dtype=str, encoding_errors="replace")
        except Exception:
            continue
        a.columns = [str(x).lower() for x in a.columns]
        pc = next((x for x in ("piid", "award_piid", "award_id", "award_number") if x in a.columns), None)
        ac = next((x for x in ("amount_total", "award_amount", "amount", "obligation", "total_obligation", "exercised", "award_total",
                               "current_total_value", "base_and_exercised") if x in a.columns), None)
        if not pc or not ac:
            continue
        for k, v in zip(a[pc].map(_key), a[ac].map(_money_num)):
            if v and v > 0:
                found.setdefault(k, (float(v), f"{fname} amount"))
    for r in need:
        hit = found.get(_key(r["piid"]))
        if hit:
            r["amount"], r["amount_source"] = hit


def verify_wins(bids: pd.DataFrame, awards: list[dict]) -> tuple[pd.DataFrame, dict]:
    """Award-centric wins: every award in the award file is exactly ONE win.
    - It is tied to the bid the dashboard linked to it (same PIID), else to a bid with the same solicitation #.
    - Several bid rows tied to one award: the earliest is the win, the others get status SAME_AWARD (not counted).
    - An award with no bid row is still a verified win: a row is added, labelled 'No bid row'.
    - Dashboard wins with no award in the file get status NOT_IN_FILE (not counted)."""
    b = bids.copy()
    # the dashboard stores some columns (status, ...) as Categorical: make them plain so new values can be written
    for col in b.columns:
        if isinstance(b[col].dtype, pd.CategoricalDtype):
            b[col] = b[col].astype(object)
    for col in ("award_total", "award_piid", "amount_source", "award_link", "award_date", "award_source"):
        if col not in b:
            b[col] = pd.NA
    b["award_link_status"] = ""
    piids = b["award_piid"].fillna("").astype(str).map(lambda x: {_key(y) for y in x.split(";")} - {""})
    sols = {col: b[col].fillna("").astype(str).map(_key) for col in ("sol_key", "sol_no") if col in b}
    order = pd.to_datetime(b["bid_date"], errors="coerce") if "bid_date" in b else pd.Series(pd.NaT, index=b.index)
    claimed, new_rows, linked_n = set(), [], 0
    for r in awards:
        k = _key(r["piid"])
        cand = b.index[piids.map(lambda s: k in s).astype(bool)]
        if not len(cand) and r.get("sol"):
            sk = _key(r["sol"])
            cand = b.index[pd.concat([v.eq(sk) for v in sols.values()], axis=1).any(axis=1)] if sols else cand
        cand = [i for i in cand if i not in claimed and str(b.at[i, "status"]) != "Cancelled"]
        if cand:
            cand = sorted(cand, key=lambda i: (str(b.at[i, "status"]) != "Won", order.get(i, pd.NaT) if pd.notna(order.get(i, pd.NaT)) else pd.Timestamp.max))
            i = cand[0]
            for j in cand[1:]:
                b.at[j, "status"] = SAME_AWARD
                b.at[j, "award_link_status"] = f"Same award as bid {b.at[i, 'bid_id']}"
                claimed.add(j)
            b.at[i, "status"] = "Won"
            b.at[i, "award_link_status"] = "Linked to bid"
            claimed.add(i)
            linked_n += 1
        else:
            i = f"AWARD-{k}"
            new_rows.append({"bid_id": i, "sol_no": r.get("sol") or r["piid"], "sol_key": r.get("sol") or r["piid"],
                             "title": r.get("description") or "(award with no bid row)",
                             "item": r.get("description") or "(award with no bid row)", "agency": r.get("agency", ""),
                             "sub_tier": r.get("sub", ""), "office": r.get("office", ""), "status": "Won", "agent": "",
                             "bid_date": r.get("signed"), "award_link_status": "No bid row"})
        tgt = new_rows[-1] if not cand else None
        vals = {"award_total": r.get("amount") if r.get("amount") is not None else float("nan"),
                "amount_source": r.get("amount_source") or "Award file: amount not reported", "award_piid": r["piid"],
                "award_link": r.get("link") or "", "award_date": r.get("signed"), "winners": r.get("name", ""),
                "winner_count": 1, "award_source": "Award file (input\\awards)",
                "award_description": r.get("description") or ""}
        if r.get("offers"):
            vals["offers_received"] = r["offers"]
        if tgt is not None:
            tgt.update(vals)
        else:
            if r.get("amount") is None and pd.to_numeric(pd.Series([b.at[i, "award_total"]]), errors="coerce").gt(0).iloc[0]:
                vals.pop("award_total")          # keep the dashboard's own amount rather than blanking it
                vals["amount_source"] = "Bid dashboard award amount (award file row had none)"
            o = str(b.at[i, "office"]) if "office" in b else ""
            if r.get("office") and (not o.strip() or o.strip().lower() in ("unknown", "nan", "none", "not on sam")):
                vals["office"] = r["office"]        # the award file names the office the bid sheet did not
            for col, v in vals.items():
                if col in b or col in ("winners", "winner_count", "offers_received", "award_description"):
                    b.at[i, col] = v
    stray = b["status"].astype(str).eq("Won") & ~b.index.isin(list(claimed))
    b.loc[stray, "status"] = NOT_IN_FILE
    b.loc[stray, "award_link_status"] = "Not in award file"
    if new_rows:
        add = pd.DataFrame(new_rows)
        add["agency"] = add["agency"].map(lambda a: _same_agency(a, b["agency"] if "agency" in b else pd.Series(dtype=str)))
        b = pd.concat([b, add], ignore_index=True)
    b["award_verified"] = b["award_link_status"].isin(["Linked to bid", "No bid row"])
    amts = [r["amount"] for r in awards if r.get("amount") is not None]
    info = {"awards_in_file": len(awards), "verified_wins": len(awards), "linked": linked_n, "no_bid_row": len(new_rows),
            "not_in_file": int(stray.sum()), "same_award": int(b["status"].eq(SAME_AWARD).sum()),
            "file_total": float(sum(amts)), "unlinked": pd.DataFrame(
                [{"PIID": r["piid"], "Agency": r.get("agency", ""), "Sub agency": r.get("sub", ""),
                  "Award date": r.get("signed"), "Award amount": r.get("amount")} for r in awards
                 if f"AWARD-{_key(r['piid'])}" in set(b["bid_id"])])}
    info["parsed"] = pd.DataFrame([{"PIID": r["piid"], "Award date": r.get("signed"), "Amount used": r.get("amount"),
                                    "Amount from": r.get("amount_source") or "No amount in any file row",
                                    "Modifications": r.get("mods", 0), "File rows read": len(r.get("rows", [])),
                                    "Files": ", ".join(sorted({x["File"] for x in r.get("rows", [])}))} for r in awards])
    info["parsed_rows"] = pd.DataFrame([dict(PIID=r["piid"], **x) for r in awards for x in r.get("rows", [])])
    return b, info
