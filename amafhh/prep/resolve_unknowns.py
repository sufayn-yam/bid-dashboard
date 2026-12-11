"""
resolve_unknowns.py (AMAFHH) - looks for the award of every bid that is still "Award Status Unknown" or
"Not Awarded Yet" and saves the evidence (where it was found, award #, winner, amount, date).

Sources, cheapest first. A source is skipped when you have not set it up.
  1. Your local search database (the 7 GB .db file)      free, fast, no internet
       - exact solicitation # in the USAspending award rows
       - SAM.gov award / cancellation notices for the solicitation
       - award # made from the solicitation # (only the 9th character changes)
       - a word / NSN / part # search that only gives "please check" candidates
  2. USAspending.gov API (no key)                         awards newer than your local files
  3. SAM.gov Contract Awards API (your SAM key)           exact solicitation # search, several bids per call
  4. SAM.gov Opportunities API (your SAM key)             award / cancellation notices posted recently

Writes
  data\\award_evidence.csv   one row per award found for a bid (the proof)
  data\\award_checks.csv     one row per bid: what was searched, when, and what is still missing
  data\\unknowns_review.csv  the short list of bids that need a person (with what to do)
  data\\status_by_agent.csv  Won / Lost / Not Awarded Yet / Unknown counts per agent after this run

Run (from C:\\bid-dashboard\\amafhh, in your .venv)
  python prep\\resolve_unknowns.py --test-key     check the SAM.gov key only
  python prep\\resolve_unknowns.py                search (uses the shared database and key of the main folder)

Your SAM.gov key and daily limit are read from sam_search.local (this folder first, then C:\\bid-dashboard). It is never printed or saved anywhere else.

Every answer is cached in data\\cache\\award_search\\, so you can stop and run again: bids searched in
the last --recheck-days days are skipped, which saves your daily SAM.gov limit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from company_config import DATA, own_recipient  # noqa: E402  (AMAFHH name, UEI and data folder)

CACHE = DATA / "cache" / "award_search"
STATE = CACHE / "state.json"
MAIN = ROOT.parent              # C:\bid-dashboard (the YAM folder): shared SAM.gov key and search database
DEFAULT_DB = MAIN / "data" / "bid_search" / "search.sqlite3"
PIID_LETTERS = "PFCDAVM"        # award instrument letters that replace the solicitation's 9th character
DOD_DELAY_DAYS = 90             # DoD contract awards become public 90 days after signing
UNRESOLVED = ("Award Status Unknown", "Not Awarded Yet")
EVIDENCE_COLS = ["bid_id", "sol_no", "level", "outcome", "source", "match_on", "award_piid", "winner", "winner_uei",
                 "amount", "amount_basis", "award_date", "offers", "link", "note", "found_at"]
SAM_AWARDS = "https://api.sam.gov/contract-awards/v1/search"
SAM_OPPS = "https://api.sam.gov/opportunities/v2/search"
USA = "https://api.usaspending.gov/api/v2"
_STOP = set("""WITH THAT THIS FROM WILL SHALL ITEM ITEMS EACH QUANTITY DESCRIPTION PURCHASE ORDER CONTRACT AWARD
NOTICE SOLICITATION REQUEST QUOTE QUOTATION BRAND NAME EQUAL PART NUMBER MANUFACTURER SUPPLY SUPPLIES DELIVERY
SERVICE SERVICES PROVIDE REQUIRED REQUIREMENT PROCUREMENT ACTION FUNDING FIRM FIXED PRICE NONE ATTACHED ATTACHMENT
PLEASE COMBINED SYNOPSIS AMENDMENT MODIFICATION UNITED STATES DEPARTMENT OFFICE CENTER NEEDED UNITS ASSEMBLY
KIT SET VARIOUS GENERAL OTHER EQUIPMENT MATERIAL MATERIALS""".split())
_NSN = re.compile(r"\b(\d{4})-?(\d{2})-?(\d{3})-?(\d{4})\b")
_PART = re.compile(r"\b(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9][A-Z0-9-]{5,}\b")


def key(s) -> str:
    s = "" if s is None or (isinstance(s, float) and pd.isna(s)) else str(s)
    return "" if s.strip().upper() in ("", "NA", "NAN", "NONE") else re.sub(r"[^A-Z0-9]", "", s.upper())


def txt(v) -> str:
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


def num(v):
    try:
        x = float(str(v).replace(",", "").replace("$", ""))
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def day(v):
    d = pd.to_datetime(txt(v)[:10] or None, errors="coerce")
    return None if pd.isna(d) else d.normalize()


def is_dod(r) -> bool:
    a = txt(r.get("agency")).upper()
    if any(w in a for w in ("DEFENSE", "ARMY", "NAVY", "AIR FORCE", "MARINE")):
        return True
    return bool(re.match(r"^(W[0-9A-Z]|N[0-9]|FA|SP[0-9EM]|M[0-9]|H9|HQ|HT)", key(r.get("sol_key"))))


def piid_candidates(sk: str) -> list[str]:
    if len(sk) >= 12 and sk[8].isalpha():
        return [sk[:8] + c + sk[9:] for c in PIID_LETTERS if c != sk[8]]
    return []


def evidence(bid, **kw) -> dict:
    row = {c: "" for c in EVIDENCE_COLS}
    row.update(bid_id=bid["bid_id"], sol_no=txt(bid.get("sol_no")), found_at=datetime.now().strftime("%Y-%m-%d %H:%M"))
    row.update({k: ("" if v is None else v) for k, v in kw.items()})
    if not row["outcome"]:
        ours = bool(txt(row["winner"])) and bool(own_recipient(txt(row["winner"]), txt(row["winner_uei"]) or None))
        row["outcome"] = "Ours" if ours else "Other company"
    return row


# ------------------------------------------------------------------------------------------------
# 1. local search database
# ------------------------------------------------------------------------------------------------
class LocalDB:
    COLS = "id,kind,sol,piid,title,agency,recipient,event_date,amount,offers,link,status,sol_key,piid_key"

    def __init__(self, path: Path):
        self.con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        self.con.row_factory = sqlite3.Row
        idx = {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        # The diagnostic showed SQLite picking date_idx for these lookups (slow). Force the right index.
        pick = lambda *names: next((f"INDEXED BY {n}" for n in names if n in idx), "")  # noqa: E731
        self.sol_hint = pick("sol_kind_idx", "sol_idx")
        self.piid_hint = pick("piid_kind_idx", "piid_idx")
        self.fts = bool(self.con.execute("SELECT 1 FROM sqlite_master WHERE name='search_text'").fetchone())
        if self.fts:
            self.fts = self._fts_rowids_match()

    def _fts_rowids_match(self) -> bool:
        """The word search only works if search_text row N describes records row N. Check a few rows."""
        try:
            rows = self.con.execute("SELECT r.title, s.title FROM records r JOIN search_text s ON s.rowid = r.id "
                                    "WHERE r.kind='Award' AND r.title<>'' LIMIT 20").fetchall()
        except sqlite3.Error:
            return False
        ok = sum(1 for a, b in rows if txt(a)[:30].upper() == txt(b)[:30].upper())
        if rows and ok < len(rows) * 0.8:
            print("  local DB: word search table does not line up with the records table; word search skipped")
            return False
        return bool(rows)

    def by_sol(self, sk: str) -> list[sqlite3.Row]:
        return self.con.execute(f"SELECT {self.COLS} FROM records {self.sol_hint} WHERE sol_key=?", (sk,)).fetchall()

    def by_piid(self, pk: str) -> list[sqlite3.Row]:
        return self.con.execute(f"SELECT {self.COLS} FROM records {self.piid_hint} WHERE piid_key=?", (pk,)).fetchall()

    def words(self, query: str, limit: int = 400) -> list[sqlite3.Row]:
        try:
            ids = [r[0] for r in self.con.execute(
                "SELECT rowid FROM search_text WHERE search_text MATCH ? LIMIT ?", (query, limit))]
        except sqlite3.Error:
            return []
        if not ids:
            return []
        q = ",".join("?" * len(ids))
        return self.con.execute(f"SELECT {self.COLS} FROM records WHERE id IN ({q}) AND kind='Award'", ids).fetchall()

    def self_test(self) -> str:
        """How well our bids' solicitation #s line up with the database's sol_key (catches format differences)."""
        rows = self.con.execute("SELECT sol, sol_key FROM records WHERE kind='Our bid' AND sol<>'' LIMIT 200").fetchall()
        same = sum(1 for s, k in rows if key(s) == txt(k))
        return f"{same}/{len(rows)} of your bid rows use the same solicitation key format"


def db_version(db: "LocalDB", p: Path) -> str:
    """Version of the award / notice files inside the database (our own bid rows are ignored, they change every
    run). It changes only when new SAM / USAspending files were loaded."""
    try:
        m = json.loads(db.con.execute("SELECT value FROM meta WHERE key='manifest'").fetchone()[0])
        src = sorted((k, v) for k, v in m.items()
                     if not (Path(k.replace("\\", "/")).parent.name == "data"
                             and Path(k.replace("\\", "/")).name in ("sam_bids.csv", "bid_results.csv")))
        return hashlib.sha1(json.dumps(src).encode()).hexdigest()[:16]
    except Exception:  # noqa: BLE001 - older database without a manifest
        st = p.stat()
        return f"{st.st_size}-{int(st.st_mtime)}"


def summarize_award_rows(rows) -> dict[str, dict]:
    """Transaction rows -> one summary per award # (earliest action = original award)."""
    out: dict[str, dict] = {}
    for r in sorted(rows, key=lambda x: txt(x["event_date"])):
        pk = txt(r["piid_key"]) or key(r["piid"])
        if not pk:
            continue
        a = out.setdefault(pk, {"piid": txt(r["piid"]), "recipient": "", "date": txt(r["event_date"])[:10],
                                "amount": num(r["amount"]), "offers": "", "link": "", "sol": "", "status": ""})
        for f, col in (("recipient", "recipient"), ("offers", "offers"), ("link", "link"), ("sol", "sol_key")):
            if not a[f] and txt(r[col]):
                a[f] = txt(r[col])
        if a["amount"] is None:
            a["amount"] = num(r["amount"])
        a["status"] += " " + txt(r["status"]).upper()
    return out


def local_search(db: LocalDB, bid) -> tuple[list[dict], list[dict]]:
    """Returns (evidence rows that can be applied, candidate rows for a person to check)."""
    sk, found, cands = bid["sol_key"], [], []
    bid_day = day(bid.get("bid_date")) or day(bid.get("first_posted"))
    rows = db.by_sol(sk) if sk else []
    awards = [r for r in rows if r["kind"] == "Award"]
    notices = [r for r in rows if r["kind"] == "SAM"]
    for pk, a in summarize_award_rows(awards).items():
        found.append(evidence(bid, level="Exact", source="Local DB: USAspending archive", match_on="Solicitation #",
                              award_piid=a["piid"], winner=a["recipient"], amount=a["amount"],
                              amount_basis="first transaction obligation", award_date=a["date"], offers=a["offers"],
                              link=a["link"], outcome="Cancelled" if "TERMINAT" in a["status"] else ""))
    for r in notices:
        t = (txt(r["title"]) + " " + txt(r["status"])).upper()
        if re.search(r"\bCANCEL", t) and "AWARD" not in txt(r["status"]).upper():
            found.append(evidence(bid, level="Exact", source="Local DB: SAM.gov notice", match_on="Solicitation #",
                                  outcome="Cancelled", award_date=txt(r["event_date"])[:10], link=txt(r["link"]),
                                  note=txt(r["title"])[:200]))
        elif txt(r["recipient"]) or txt(r["piid"]):
            extra = summarize_award_rows(db.by_piid(key(r["piid"]))) if key(r["piid"]) else {}
            a = next(iter(extra.values()), {})
            found.append(evidence(bid, level="Exact", source="Local DB: SAM.gov award notice", match_on="Solicitation #",
                                  award_piid=txt(r["piid"]), winner=txt(r["recipient"]) or a.get("recipient", ""),
                                  amount=num(r["amount"]) if num(r["amount"]) else a.get("amount"),
                                  amount_basis="SAM.gov award notice", award_date=txt(r["event_date"])[:10],
                                  offers=a.get("offers", ""), link=txt(r["link"])))
    if found:
        return found, cands
    # award # made from the solicitation #
    for pk in piid_candidates(sk):
        for _, a in summarize_award_rows([r for r in db.by_piid(pk) if r["kind"] == "Award"]).items():
            if a["sol"] and a["sol"] != sk:
                continue                       # the award names a different solicitation
            if bid_day is not None and day(a["date"]) is not None and day(a["date"]) < bid_day - timedelta(days=1):
                continue                       # award is older than our bid
            found.append(evidence(bid, level="Strong", source="Local DB: USAspending archive",
                                  match_on="Award # from solicitation #", award_piid=a["piid"], winner=a["recipient"],
                                  amount=a["amount"], amount_basis="first transaction obligation",
                                  award_date=a["date"], offers=a["offers"], link=a["link"]))
    if found or not db.fts:
        return found, cands
    return found, word_candidates(db, bid, bid_day)


def word_candidates(db: LocalDB, bid, bid_day) -> list[dict]:
    text = (txt(bid.get("item")) + " " + txt(bid.get("title"))).upper()
    nsns = {" ".join(m) for m in _NSN.findall(text)}
    parts = {p for p in _PART.findall(_NSN.sub(" ", text)) if key(p) != bid["sol_key"] and len(key(p)) >= 6}
    words = sorted({w for w in re.findall(r"[A-Z]{5,}", text) if w not in _STOP}, key=len, reverse=True)[:4]
    if nsns:
        q, strength = " OR ".join(f'"{n}"' for n in nsns), 3
    elif parts:
        q, strength = " OR ".join('"' + " ".join(re.findall(r"[A-Z0-9]+", p)) + '"' for p in parts), 2
    elif len(words) >= 3:
        q, strength = " AND ".join(f'"{w}"' for w in words), 1
    else:
        return []
    office = bid["sol_key"][:6]
    scored = []
    for pk, a in summarize_award_rows(db.words(q)).items():
        d = day(a["date"])
        if bid_day is not None and (d is None or d < bid_day - timedelta(days=1) or d > bid_day + timedelta(days=270)):
            continue
        if a["sol"] and a["sol"] != bid["sol_key"]:
            continue
        score = strength + (2 if key(a["piid"]).startswith(office) else 0)
        if score >= 3:
            scored.append((score, d or pd.Timestamp.max, a))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [evidence(bid, level="Candidate", source="Local DB: word search", match_on=f"Item match (score {s})",
                     award_piid=a["piid"], winner=a["recipient"], amount=a["amount"], award_date=a["date"],
                     offers=a["offers"], link=a["link"]) for s, _, a in scored[:3]]


# ------------------------------------------------------------------------------------------------
# web helpers
# ------------------------------------------------------------------------------------------------
class Quota(Exception):
    pass


def http(url: str, body: dict | None = None, pause: float = 1.0) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "Accept": "application/json",
                                                         "User-Agent": "bid-dashboard/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                time.sleep(pause)
                return json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise Quota("daily limit reached")
            if e.code in (500, 502, 503, 504) and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        except urllib.error.URLError:
            if attempt < 2:
                time.sleep(5)
                continue
            raise
    return {}


def cache_json(name: str, payload: dict) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / f"{name}.json").write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")


def dig(obj, *names):
    """First value found under any of the given key names, anywhere in a nested JSON object."""
    stack = [obj]
    while stack:
        o = stack.pop(0)
        if isinstance(o, dict):
            for n in names:
                if n in o and o[n] not in (None, "", [], {}):
                    return o[n]
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)
    return None


def path(obj, p: str):
    for part in p.split("."):
        if not isinstance(obj, dict):
            return None
        obj = obj.get(part)
    return obj


# ------------------------------------------------------------------------------------------------
# 2. USAspending API: award #s made from the solicitation #
# ------------------------------------------------------------------------------------------------
def usaspending_search(bids: list, log) -> tuple[list[dict], set]:
    want = {pk: b for b in bids for pk in piid_candidates(b["sol_key"])}
    found, checked = [], set()
    keys = list(want)
    for i in range(0, len(keys), 50):
        chunk = keys[i:i + 50]
        body = {"filters": {"award_type_codes": ["A", "B", "C", "D"], "award_ids": chunk,
                            "time_period": [{"start_date": "2025-10-01", "end_date": date.today().isoformat()}]},
                "fields": ["Award ID", "Recipient Name", "Award Amount", "Start Date", "generated_internal_id"],
                "limit": 100, "page": 1}
        try:
            res = http(f"{USA}/search/spending_by_award/", body, pause=0.5).get("results", [])
        except Exception as e:  # noqa: BLE001 - keep going without this source
            log(f"  USAspending: stopped ({e})")
            break
        checked |= {want[p]["bid_id"] for p in chunk}
        for r in res:
            pk = key(r.get("Award ID"))
            if pk not in want:
                continue                      # partial match on another award
            b, gid = want[pk], r.get("generated_internal_id")
            try:
                d = http(f"{USA}/awards/{urllib.parse.quote(str(gid))}/", pause=0.5) if gid else {}
            except Exception:  # noqa: BLE001
                d = {}
            c = d.get("latest_transaction_contract_data") or {}
            sol = key(c.get("solicitation_identifier"))
            if sol and sol != b["sol_key"]:
                continue
            aday, bday = day(r.get("Start Date") or d.get("date_signed")), day(b.get("bid_date"))
            if aday is not None and bday is not None and aday < bday - timedelta(days=1):
                continue
            found.append(evidence(b, level="Exact" if sol else "Strong", source="USAspending API",
                                  match_on="Solicitation #" if sol else "Award # from solicitation #",
                                  award_piid=r.get("Award ID"), winner=r.get("Recipient Name"),
                                  amount=num(d.get("base_and_all_options_value")) or num(r.get("Award Amount")),
                                  amount_basis="base and all options value" if d.get("base_and_all_options_value")
                                  else "award amount (obligated)",
                                  award_date=txt(d.get("date_signed") or r.get("Start Date"))[:10],
                                  offers=txt(c.get("number_of_offers_received")),
                                  link=f"https://www.usaspending.gov/award/{gid}" if gid else ""))
    return found, checked


# ------------------------------------------------------------------------------------------------
# 3. SAM.gov Contract Awards API: exact solicitation #, several per call
# ------------------------------------------------------------------------------------------------
def sam_awards_search(bids: list, api_key: str, budget: list, batch: int, log) -> tuple[list[dict], set]:
    by_sol = {}
    for b in bids:
        by_sol.setdefault(b["sol_key"], []).append(b)
    sols, found, checked, i = list(by_sol), [], set(), 0
    while i < len(sols) and budget[0] > 0:
        chunk = sols[i:i + batch]
        items, offset, total, ok = [], 0, None, True
        while budget[0] > 0:
            q = urllib.parse.urlencode({"api_key": api_key, "solicitationID": "~".join(chunk), "limit": 100,
                                        "offset": offset}, safe="~")
            budget[0] -= 1
            try:
                res = http(f"{SAM_AWARDS}?{q}")
            except Quota:
                budget[0] = 0
                log("  SAM.gov: daily limit reached; run again tomorrow (finished bids are remembered)")
                ok = False
                break
            except urllib.error.HTTPError as e:
                if e.code == 400 and batch > 1:
                    log("  SAM.gov Contract Awards did not accept several solicitation #s per call; using one per call")
                    batch, ok = 1, False
                    break
                log(f"  SAM.gov Contract Awards: error {e.code}; skipping {', '.join(chunk)}")
                ok = None
                break
            except Exception as e:  # noqa: BLE001 - no internet etc.
                log(f"  SAM.gov Contract Awards: stopped ({e})")
                budget[0], ok = 0, False
                break
            cache_json("sam_awards_" + hashlib.md5("~".join(chunk).encode()).hexdigest()[:12], res)
            page = res.get("awardSummary") or res.get("data") or []
            items += page
            total = int(res.get("totalRecords") or len(items))
            offset += 1
            if len(items) >= total or not page:
                break
        if not ok and batch == 1 and budget[0] > 0 and len(chunk) > 1:
            continue                            # retry same position one at a time
        if ok is None:
            i += len(chunk)
            continue
        if not ok:
            break
        checked |= {b["bid_id"] for s in chunk for b in by_sol[s]}
        found += parse_sam_awards(items, by_sol)
        i += len(chunk)
    return found, checked


def parse_sam_awards(items: list, by_sol: dict) -> list[dict]:
    groups: dict[tuple, list] = {}
    for it in items:
        sol = key(path(it, "coreData.solicitationId") or dig(it, "solicitationId", "solicitationID"))
        piid = txt(path(it, "contractId.piid") or dig(it, "piid"))
        if sol in by_sol and piid:
            groups.setdefault((sol, key(piid)), []).append(it)
    out = []
    for (sol, _), rows in groups.items():
        rows.sort(key=lambda it: (txt(path(it, "contractId.modificationNumber") or dig(it, "modificationNumber")) not in
                                  ("0", "00", "000", ""), txt(dig(it, "dateSigned"))))
        base = rows[0]
        terminated = any("TERMINAT" in json.dumps(path(it, "contractId.reasonForModification") or "").upper()
                         for it in rows)
        amount = (num(dig(base, "baseAndAllOptionsValue")) or num(dig(base, "baseDollarsObligated"))
                  or num(dig(base, "actionObligation")))
        for b in by_sol[sol]:
            out.append(evidence(b, level="Exact", source="SAM.gov Contract Awards API", match_on="Solicitation #",
                                award_piid=txt(path(base, "contractId.piid") or dig(base, "piid")),
                                winner=txt(dig(base, "awardeeName", "awardeeLegalBusinessName")),
                                winner_uei=txt(dig(base, "uniqueEntityId")),
                                amount=amount, amount_basis="base and all options value (original award)",
                                award_date=txt(dig(base, "dateSigned"))[:10],
                                offers=txt(dig(base, "numberOfOffersReceived")),
                                outcome="Cancelled" if terminated else "",
                                link="https://sam.gov/search/?index=cont&q=" + urllib.parse.quote(txt(dig(base, "piid")))))
    return out


# ------------------------------------------------------------------------------------------------
# 4. SAM.gov Opportunities API: award / cancellation notices
# ------------------------------------------------------------------------------------------------
def sam_notice_search(bids: list, api_key: str, budget: list, log) -> tuple[list[dict], set]:
    found, checked = [], set()
    today = date.today()
    for b in bids:
        if budget[0] <= 0:
            break
        start = max(today - timedelta(days=364), (day(b.get("first_posted")) or day(b.get("bid_date"))
                                                  or pd.Timestamp(today - timedelta(days=364))).date() - timedelta(days=30))
        q = urllib.parse.urlencode({"api_key": api_key, "solnum": txt(b.get("sol_no")) or b["sol_key"],
                                    "postedFrom": start.strftime("%m/%d/%Y"), "postedTo": today.strftime("%m/%d/%Y"),
                                    "limit": 100})
        budget[0] -= 1
        try:
            res = http(f"{SAM_OPPS}?{q}")
        except Quota:
            budget[0] = 0
            log("  SAM.gov: daily limit reached; run again tomorrow (finished bids are remembered)")
            break
        except urllib.error.HTTPError as e:
            log(f"  SAM.gov Opportunities: error {e.code} for {b['bid_id']}")
            continue
        except Exception as e:  # noqa: BLE001 - no internet etc.
            log(f"  SAM.gov Opportunities: stopped ({e})")
            break
        cache_json(f"sam_notice_{b['sol_key']}", res)
        checked.add(b["bid_id"])
        for o in res.get("opportunitiesData") or []:
            if key(o.get("solicitationNumber")) != b["sol_key"]:
                continue
            kind, title = txt(o.get("type")).upper(), txt(o.get("title")).upper()
            aw = o.get("award") or {}
            if "AWARD" in kind and aw:
                found.append(evidence(b, level="Exact", source="SAM.gov Opportunities API (award notice)",
                                      match_on="Solicitation #", award_piid=txt(aw.get("number")),
                                      winner=txt((aw.get("awardee") or {}).get("name")),
                                      winner_uei=txt((aw.get("awardee") or {}).get("ueiSAM")),
                                      amount=num(aw.get("amount")), amount_basis="SAM.gov award notice",
                                      award_date=txt(aw.get("date"))[:10], link=txt(o.get("uiLink"))))
            elif "CANCEL" in kind or re.search(r"\bCANCEL", title):
                found.append(evidence(b, level="Exact", source="SAM.gov Opportunities API (notice)",
                                      match_on="Solicitation #", outcome="Cancelled",
                                      award_date=txt(o.get("postedDate"))[:10], link=txt(o.get("uiLink")),
                                      note=txt(o.get("title"))[:200]))
    return found, checked


# ------------------------------------------------------------------------------------------------
# main
# ------------------------------------------------------------------------------------------------
def local_config(path: str | None) -> dict:
    """Reads your sam_search.local file (KEY=value lines, an [ini] section or JSON all work).
    Looks for: an API key setting, a limit setting and an enabled/on setting. Nothing is printed."""
    names = ("sam_local_.env", "sam_local.env", "sam_search.local", ".env")
    cands = [Path(path)] if path else [d / n for n in names for d in (ROOT, DATA, ROOT / "prep", MAIN, Path.cwd())]
    f = next((c for c in cands if c.exists()), None)
    if f is None:
        if path:
            sys.exit(f"Settings file not found: {path}")
        return {}
    raw = f.read_text(encoding="utf-8-sig", errors="replace")
    pairs: dict[str, str] = {}
    try:
        j = json.loads(raw)
        stack = [j]
        while stack:
            o = stack.pop()
            if isinstance(o, dict):
                for k, v in o.items():
                    (stack.append(v) if isinstance(v, (dict, list)) else pairs.setdefault(str(k).lower(), str(v)))
            elif isinstance(o, list):
                stack.extend(o)
    except ValueError:
        for line in raw.splitlines():
            line = line.strip()
            if not line or line[0] in "#;[":
                continue
            m = re.match(r"^(?:set\s+|export\s+)?([\w.\- ]+?)\s*[=:]\s*(.*)$", line, re.I)
            if m:
                pairs.setdefault(m.group(1).strip().lower(), m.group(2).strip().strip('"').strip("'"))
    norm = {re.sub(r"[^a-z]", "", k): v for k, v in pairs.items()}
    out: dict = {"file": str(f)}
    for k, v in norm.items():
        if "key" in k and ("api" in k or "sam" in k) and v and "key" not in out:
            out["key"] = v
        elif "limit" in k and re.fullmatch(r"\d+", v) and "limit" not in out:
            out["limit"] = int(v)
        elif ("enable" in k or k in ("api", "useapi", "samapi", "online")) and "enabled" not in out:
            out["enabled"] = v.lower() not in ("0", "false", "no", "off", "disabled")
    return out


CONFIG: dict = {}


def sam_key() -> str:
    if CONFIG.get("key") and CONFIG.get("enabled", True):
        return CONFIG["key"]
    k = os.environ.get("SAM_API_KEY", "").strip()
    f = DATA / "api_keys.txt"
    if not k and f.exists():
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().upper().startswith("SAM_API_KEY="):
                k = line.split("=", 1)[1].strip()
    return k


def load_board():
    logging.getLogger("streamlit").setLevel(logging.ERROR)
    for n in list(logging.root.manager.loggerDict):
        if n.startswith("streamlit"):
            logging.getLogger(n).setLevel(logging.ERROR)
    from core import data
    b, _, _ = data.load(data.mtime(), date.today().isoformat())
    b = b.copy()
    b["status"] = b["status"].astype(str)
    return b


def counts(b) -> pd.Series:
    order = ["Won", "Lost", "Cancelled", "Open", "Not Awarded Yet", "Award Status Unknown"]
    return b["status"].value_counts().reindex(order, fill_value=0)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(DEFAULT_DB) if DEFAULT_DB.exists() else None,
                    help="search database (default: the shared one in the main bid-dashboard folder)")
    ap.add_argument("--sam-calls", type=int, default=None,
                    help="most SAM.gov calls this run (default: limit in sam_search.local, else 9)")
    ap.add_argument("--config", help="path to your sam_search.local file (found automatically in the dashboard folder)")
    ap.add_argument("--batch", type=int, default=10, help="solicitation #s per SAM.gov Contract Awards call")
    ap.add_argument("--recheck-days", type=int, default=7, help="skip bids searched online in the last N days")
    ap.add_argument("--no-internet", action="store_true", help="use the local database only")
    ap.add_argument("--full", action="store_true", help="search every open bid in the local database again")
    ap.add_argument("--limit", type=int, default=0, help="only the first N unresolved bids (for a test)")
    ap.add_argument("--test-key", action="store_true", help="only check your SAM.gov key and show SAM.gov's answer")
    args = ap.parse_args()
    if args.test_key:
        CONFIG.update(local_config(args.config))
        test_key()
        return
    t0 = time.time()
    log = lambda m: print(m, flush=True)  # noqa: E731
    CONFIG.update(local_config(args.config))
    if args.sam_calls is None:
        args.sam_calls = CONFIG.get("limit", 9)
    if CONFIG:
        log(f"Settings: {CONFIG['file']} (API key {'found' if CONFIG.get('key') else 'NOT found'}, "
            f"{'enabled' if CONFIG.get('enabled', True) else 'DISABLED'}, SAM.gov calls this run: {args.sam_calls})")

    b = load_board()
    before = counts(b)
    src = b["award_source"].fillna("").astype(str)
    todo = b[b["status"].isin(UNRESOLVED) | src.str.startswith("Award search:")].copy()
    todo = todo[todo["sol_key"].fillna("").ne("")]
    todo["_prio"] = todo["status"].eq("Award Status Unknown").astype(int) * 1e12 + pd.to_numeric(
        todo["gross_sales"], errors="coerce").fillna(0)
    todo = todo.sort_values("_prio", ascending=False)
    if args.limit:
        todo = todo.head(args.limit)
    bids = [r.to_dict() for _, r in todo.iterrows()]
    log(f"{len(bids)} bids to search ({(todo.status == 'Award Status Unknown').sum()} Unknown, "
        f"{(todo.status == 'Not Awarded Yet').sum()} Not Awarded Yet)")

    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    old = pd.read_csv(DATA / "award_evidence.csv", dtype=str) if (DATA / "award_evidence.csv").exists() \
        else pd.DataFrame(columns=EVIDENCE_COLS)
    ids = {x["bid_id"] for x in bids}
    keep_old = old[old["source"].fillna("").str.contains("API") & old["bid_id"].isin(ids)]   # online finds stay
    ev, cands, sources = [], [], {x["bid_id"]: set() for x in bids}

    # 1. local database
    if args.db:
        p = Path(args.db)
        if not p.exists():
            sys.exit(f"Database not found: {p}")
        db = LocalDB(p)
        log(f"Local DB: {db.self_test()}; word search {'on' if db.fts else 'off'}")
        # Only bids not yet searched against THIS version of the database. When the database gets new files
        # (it changes size / time), every open bid is searched again, because the new files may hold its award.
        fp = db_version(db, p)
        local_todo = bids if args.full else [x for x in bids if state.get(x["bid_id"], {}).get("_db") != fp]
        skipped = {x["bid_id"] for x in bids} - {x["bid_id"] for x in local_todo}
        if skipped:
            prev_local = old[old["bid_id"].isin(skipped) & old["source"].fillna("").str.startswith("Local DB")]
            keep_old = pd.concat([keep_old, prev_local], ignore_index=True)    # earlier local finds stay
        log(f"  {len(local_todo)} bid(s) to search (new, or the database changed); {len(skipped)} skipped "
            f"(already searched against this same database; use --full to search all)")
        t1 = time.time()
        for n, x in enumerate(local_todo, 1):
            f, c = local_search(db, x)
            ev += f
            cands += c
            sources[x["bid_id"]].add("local database")
            state.setdefault(x["bid_id"], {})["_db"] = fp
            if n % 100 == 0:
                log(f"  {n}/{len(local_todo)} searched ({time.time() - t1:.0f}s)")
        log(f"  local DB (this run): awards found for {len({e['bid_id'] for e in ev})} bids, "
            f"candidates to check for {len({c['bid_id'] for c in cands})}")
    else:
        log("Local DB: skipped (add --db \"path\\to\\search.db\")")

    def still_open(xs):
        hit = {e["bid_id"] for e in ev if e["level"] in ("Exact", "Strong")} | set(
            keep_old.loc[keep_old["level"].isin(["Exact", "Strong"]), "bid_id"])
        return [x for x in xs if x["bid_id"] not in hit]

    def due(x, name):
        last = state.get(x["bid_id"], {}).get(name)
        return not last or (date.today() - date.fromisoformat(last)).days >= args.recheck_days

    def mark(checked, name):
        for bid in checked:
            state.setdefault(bid, {})[name] = date.today().isoformat()
            sources[bid].add(name)

    for x in bids:          # remember what was searched earlier
        for name, d in state.get(x["bid_id"], {}).items():
            if not name.startswith("_"):
                sources[x["bid_id"]].add(f"{name} ({d})")

    if not args.no_internet:
        # 2. USAspending API
        cand_usa = [x for x in still_open(bids) if piid_candidates(x["sol_key"])]
        rest = [x for x in cand_usa if due(x, "USAspending API")]
        log(f"USAspending API: {len(cand_usa)} open bid(s) have a solicitation # an award # can be made from; "
            f"{len(cand_usa) - len(rest)} skipped (searched in the last {args.recheck_days} days)")
        if rest:
            log(f"USAspending API: checking award #s for {len(rest)} bids")
            f, chk = usaspending_search(rest, log)
            ev += f
            mark(chk, "USAspending API")
            log(f"  found {len({e['bid_id'] for e in f})}")
        k = sam_key()
        budget = [args.sam_calls]
        if budget[0] <= 0:
            log("SAM.gov: not used here (find_awards Step 4 asks you before any SAM.gov call)")
        elif not k:
            log("SAM.gov: no key (set SAM_API_KEY or data\\api_keys.txt); skipped")
        else:
            today = pd.Timestamp(date.today())
            def hidden_dod(x):   # DoD award signed less than 90 days ago cannot be public yet
                dl = day(x.get("deadline"))
                return is_dod(x) and dl is not None and (today - dl).days < DOD_DELAY_DAYS
            # 3. Contract Awards (not for DoD bids still inside the 90-day publication delay)
            rest = [x for x in still_open(bids) if not hidden_dod(x) and due(x, "SAM.gov Contract Awards")]
            if rest:
                log(f"SAM.gov Contract Awards: {len(rest)} bids, up to {budget[0]} calls")
                f, chk = sam_awards_search(rest, k, budget, max(1, args.batch), log)
                ev += f
                mark(chk, "SAM.gov Contract Awards")
                log(f"  searched {len(chk)}, found {len({e['bid_id'] for e in f})}")
            # 4. award notices: most useful for recent and DoD bids
            rest = [x for x in still_open(bids) if due(x, "SAM.gov notices")]
            if rest and budget[0] > 0:
                log(f"SAM.gov award notices: {len(rest)} bids, {budget[0]} calls left")
                f, chk = sam_notice_search(rest, k, budget, log)
                ev += f
                mark(chk, "SAM.gov notices")
                log(f"  searched {len(chk)}, found {len({e['bid_id'] for e in f})}")
    CACHE.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1), encoding="utf-8")

    # ---- save evidence -------------------------------------------------------------------------
    new = pd.DataFrame(ev + cands, columns=EVIDENCE_COLS)
    online_now = set(new.loc[new["source"].str.contains("API"), "bid_id"])
    keep_old = keep_old[~keep_old["bid_id"].isin(online_now)]
    untouched = old[~old["bid_id"].isin(ids)]          # bids already resolved elsewhere keep their rows
    out = pd.concat([untouched, keep_old, new], ignore_index=True).drop_duplicates(
        ["bid_id", "level", "source", "award_piid", "outcome"])
    DATA.mkdir(exist_ok=True)
    out.to_csv(DATA / "award_evidence.csv", index=False)

    checks = pd.DataFrame([{"bid_id": x["bid_id"], "searched": "; ".join(sorted(sources[x["bid_id"]])),
                            "last_run": date.today().isoformat(), "dod": is_dod(x)} for x in bids])
    if (DATA / "award_checks.csv").exists():
        prev = pd.read_csv(DATA / "award_checks.csv", dtype=str)
        checks = pd.concat([prev[~prev["bid_id"].isin(checks["bid_id"])], checks.astype(str)], ignore_index=True)
    checks.to_csv(DATA / "award_checks.csv", index=False)

    # ---- after: reload the dashboard data with the new evidence -----------------------------------
    b2 = load_board()
    after = counts(b2)
    write_review(b2, out)
    by_agent = pd.crosstab(b2["agent"].fillna("Unknown"), b2["status"]).reindex(columns=after.index, fill_value=0)
    by_agent["Total"] = by_agent.sum(axis=1)
    by_agent.sort_values("Total", ascending=False).to_csv(DATA / "status_by_agent.csv")

    log("\nStatus          before  after")
    for s in after.index:
        log(f"  {s:<22}{before[s]:>6}{after[s]:>7}")
    log(f"\nSaved data\\award_evidence.csv, award_checks.csv, unknowns_review.csv, status_by_agent.csv "
        f"({time.time() - t0:.0f}s)")


def withheld_candidates(b: pd.DataFrame) -> list[dict]:
    """Awards the dashboard already found but held back because some detail disagreed (the
    "Award match withheld" bids). They become Candidates so a person can Confirm or Reject them."""
    res = pd.read_csv(DATA / "bid_results.csv", dtype=str).drop_duplicates("bid_id").set_index("bid_id") \
        if (DATA / "bid_results.csv").exists() else pd.DataFrame()
    out = []
    w = b[b["status"].isin(UNRESOLVED) & b["review_candidate_piid"].fillna("").astype(str).ne("")]
    for _, r in w.iterrows():
        x = res.loc[r["bid_id"]] if r["bid_id"] in res.index else {}
        out.append(evidence(r.to_dict(), level="Candidate", source="USAspending files (match withheld)",
                            match_on="Withheld: " + txt(r.get("award_quality"))[:150],
                            award_piid=txt(r["review_candidate_piid"]), winner=txt(x.get("winner")) if len(x) else "",
                            amount=num(r.get("raw_award_amount")), award_date=txt(r.get("candidate_award_date"))[:10],
                            offers=txt(x.get("offers_received")) if len(x) else "",
                            link=txt(r.get("candidate_award_link"))))
    return out


def test_key() -> None:
    """Shows exactly what SAM.gov answers for your key (the key itself is never printed)."""
    k = sam_key()
    if not k:
        sys.exit("No SAM.gov key found (sam_search.local, SAM_API_KEY or data\\api_keys.txt).")
    print(f"Key found: {len(k)} characters" + (" - WARNING: it has spaces or quotes in it" if re.search(r"[\s'\"]", k) else ""))
    today = date.today()
    tests = {
        "Opportunities API": f"{SAM_OPPS}?" + urllib.parse.urlencode({
            "api_key": k, "limit": 1, "postedFrom": (today - timedelta(days=5)).strftime("%m/%d/%Y"),
            "postedTo": today.strftime("%m/%d/%Y")}),
        "Contract Awards API": f"{SAM_AWARDS}?" + urllib.parse.urlencode({"api_key": k, "limit": 1}),
    }
    for name, url in tests.items():
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json",
                                                                             "User-Agent": "bid-dashboard/1.0"}),
                                        timeout=60) as r:
                print(f"  {name}: OK (HTTP {r.status})")
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace").replace(k, "<key>")[:400]
            print(f"  {name}: HTTP {e.code} - {body}")
        except Exception as e:  # noqa: BLE001
            print(f"  {name}: could not connect - {str(e).replace(k, '<key>')}")
    print("Meaning: 401/403 API_KEY_INVALID = key wrong or expired (SAM.gov keys expire every 90 days: make a new one\n"
          "under SAM.gov > Account Details > API Key). 429 / OVER_RATE_LIMIT = today's limit used up.\n"
          "'could not connect' = internet, proxy or antivirus blocked the call.")


def write_review(b: pd.DataFrame, ev: pd.DataFrame) -> None:
    """The short list for a person: unresolved bids outside the 90-day window, biggest first."""
    u = b[b["status"].eq("Award Status Unknown")].copy()
    cand = ev[ev["level"].eq("Candidate")].sort_values("match_on").drop_duplicates("bid_id").set_index("bid_id")
    rows = []
    for _, r in u.iterrows():
        c = cand.loc[r["bid_id"]] if r["bid_id"] in cand.index else None
        sk = str(r.get("sol_key") or "")
        if c is not None:
            todo = "Open the candidate award link. If it is the same item, choose Confirm on the Our bids page."
        elif str(r.get("unknown_category", "")).startswith("DoD award not public yet"):
            todo = "Nothing yet: DoD awards are published 90 days after signing. Run the search again later."
        elif sk.startswith("SP"):
            todo = "DLA buy: look up the solicitation on DIBBS (Awards tab). If not there, ask the buyer."
        else:
            todo = "Email the contracting officer for the award status (or a debrief)."
        rows.append({"bid_id": r["bid_id"], "agent": r.get("agent"), "sol_no": r.get("sol_no"), "item": r.get("item"),
                     "our_price": r.get("gross_sales"), "deadline": r.get("deadline"),
                     "why_unknown": r.get("pending_reason"), "what_to_do": todo,
                     "candidate_award": "" if c is None else c["award_piid"],
                     "candidate_winner": "" if c is None else c["winner"],
                     "candidate_amount": "" if c is None else c["amount"],
                     "candidate_date": "" if c is None else c["award_date"],
                     "candidate_link": "" if c is None else c["link"], "sam_link": r.get("link")})
    out = pd.DataFrame(rows)
    if len(out):
        out = out.sort_values("our_price", ascending=False)
    out.to_csv(DATA / "unknowns_review.csv", index=False)


if __name__ == "__main__":
    main()
