"""
run_award_update.py - one click updates award status (find_awards.bat runs this).

  1. resolve_unknowns.py         local search database + USAspending + SAM.gov (your daily key limit)
  2. FPDS lookup script          public FPDS award feed for every bid still unknown
  3. import_lookup_results.py    puts the FPDS results into the dashboard
  4. award_full_details.py       full details for every award: local files, USAspending API, then
                                 SAM.gov (at most 5 calls, only if you type y)
Then refresh the dashboard (press R, or restart it) to see the new statuses.

Works for both dashboards; it figures out which one it is in.
    python prep\\run_award_update.py               all four steps
    python prep\\run_award_update.py --skip-fpds   steps 1 and 3 only (faster)
    python prep\\run_award_update.py --full        search every open bid again (ignores what was searched before)
    python prep\\run_award_update.py --full-index  rebuild the whole search database first
    python prep\\run_award_update.py --no-index    do not touch the search database
  Normal runs search only new bids, bids not searched against the current local database, and bids the FPDS
  lookup has not checked in the last 7 days.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

PREP = Path(__file__).resolve().parent
ROOT = PREP.parent
sys.path.insert(0, str(PREP))
from resolve_unknowns import DATA  # noqa: E402  (this dashboard's data folder)

AMAFHH = (ROOT / "company_config.py").exists()
LOOKUP_NAMES = (["amafhh_unknown_lookup.py"] if AMAFHH else ["fpds_unknown_lookup.py"])
LOOKUP_DIRS = [PREP, ROOT, ROOT / "unknown_research", ROOT.parent, ROOT.parent / "unknown_research"]
DB_PATHS = [ROOT / "data" / "bid_search" / "search.sqlite3", ROOT.parent / "data" / "bid_search" / "search.sqlite3"]


def find_index_tool() -> Path | None:
    """The folder that holds bid_search\\index.py (the search database tool), next to or below the dashboard."""
    for base in (ROOT, ROOT.parent):
        try:
            subs = sorted(x for x in base.iterdir() if x.is_dir())
        except OSError:
            subs = []
        for d in [base] + subs:
            if (d / "bid_search" / "index.py").exists():
                return d
    return None


def run(title: str, args: list[str], cwd: Path | None = None) -> bool:
    print(f"\n=== {title} ===", flush=True)
    t = time.time()
    ok = subprocess.call([sys.executable, *args], cwd=cwd or ROOT) == 0
    print(f"--- {'done' if ok else 'FAILED'} ({time.time() - t:.0f}s)", flush=True)
    return ok


FPDS_RECHECK_DAYS = 7


def fpds_todo(review: Path, full: bool) -> tuple[Path | None, int, int]:
    """Only bids FPDS has not looked at in the last 7 days go to the lookup. Returns (file to look up, n, skipped)."""
    import json
    from datetime import date
    import pandas as pd
    memo = DATA / "cache" / "fpds_checked.json"
    seen = json.loads(memo.read_text(encoding="utf-8")) if memo.exists() else {}
    df = pd.read_csv(review, dtype=str).fillna("")
    today = date.today()
    fresh = df["bid_id"].map(lambda b: (not full) and bool(seen.get(b)) and
                             (today - date.fromisoformat(seen[b])).days < FPDS_RECHECK_DAYS)
    todo = df[~fresh]
    if todo.empty:
        return None, 0, int(fresh.sum())
    out = review.with_name("unknowns_review_todo.csv")
    todo.to_csv(out, index=False)
    return out, len(todo), int(fresh.sum())


def fpds_merge(todo_file: Path, resolved: Path) -> None:
    """New FPDS answers + earlier answers for the bids that were skipped -> unknowns_review_RESOLVED.csv."""
    import json
    from datetime import date
    import pandas as pd
    new_f = todo_file.with_name(todo_file.stem + "_RESOLVED.csv")
    if not new_f.exists():
        return
    new = pd.read_csv(new_f, dtype=str)
    old = pd.read_csv(resolved, dtype=str) if resolved.exists() else new.iloc[0:0]
    current = set(pd.read_csv(todo_file.with_name("unknowns_review.csv"), dtype=str)["bid_id"].dropna())
    old = old[old["bid_id"].isin(current) & ~old["bid_id"].isin(new["bid_id"])]   # only bids still on the list
    out = pd.concat([old, new], ignore_index=True)
    out.to_csv(resolved, index=False)
    memo = DATA / "cache" / "fpds_checked.json"
    memo.parent.mkdir(parents=True, exist_ok=True)
    seen = json.loads(memo.read_text(encoding="utf-8")) if memo.exists() else {}
    seen.update({b: date.today().isoformat() for b in new["bid_id"].dropna()})
    memo.write_text(json.dumps(seen, indent=0), encoding="utf-8")


def main() -> None:
    skip_fpds = "--skip-fpds" in sys.argv
    full = "--full" in sys.argv
    print(f"{'AMAFHH' if AMAFHH else 'YAM TECH'} award update. Data folder: {DATA}")

    if "--no-index" in sys.argv:
        print("\nStep 0 skipped (--no-index): search database left as it is.")
    else:
        tool = find_index_tool()
        if tool is None:
            print("\nStep 0 skipped: the search database tool (bid_search\\index.py) was not found.")
        elif not run("Step 0 of 4: update the search database (only new files are loaded)",
                     ["-m", "bid_search.index"] + (["--full"] if "--full-index" in sys.argv else []), cwd=tool):
            print("Search database update failed; continuing with the database as it is.")
    db = next((p for p in DB_PATHS if p.exists()), None)
    # SAM.gov is used only in step 4, after you type y (at most 5 calls), so step 1 makes no SAM.gov calls
    step1 = [str(PREP / "resolve_unknowns.py"), "--sam-calls", "0"] + (["--db", str(db)] if db else []) \
        + (["--full"] if full else [])
    if not run("Step 1 of 4: local database and USAspending search (no SAM.gov calls here)", step1):
        sys.exit("Step 1 failed: see the message above.")

    review = DATA / "unknowns_review.csv"
    resolved = DATA / "unknowns_review_RESOLVED.csv"
    lookup = next((d / n for d in LOOKUP_DIRS for n in LOOKUP_NAMES if (d / n).exists()), None)
    if skip_fpds:
        print("\nStep 2 skipped (--skip-fpds): using the last FPDS results.")
    elif lookup is None:
        print(f"\nStep 2 skipped: {LOOKUP_NAMES[0]} not found (put it in the prep folder).")
    elif not review.exists():
        print("\nStep 2 skipped: no unknowns_review.csv (nothing unknown).")
    else:
        todo_file, n, skipped = fpds_todo(review, full)
        print(f"\nFPDS: {n} bid(s) to look up, {skipped} skipped (looked up in the last {FPDS_RECHECK_DAYS} days; "
              f"--full looks up all)")
        if todo_file is None:
            print("Step 2 skipped: every bid on the review list was looked up recently.")
        else:
            if not run(f"Step 2 of 4: FPDS lookup ({lookup.name}, {n} bids, a few seconds each)", [str(lookup), str(todo_file)]):
                print("FPDS lookup stopped early; importing the last complete results.")
            fpds_merge(todo_file, resolved)

    if resolved.exists():
        run("Step 3 of 4: add FPDS results to the dashboard",
            [str(PREP / "import_lookup_results.py"), str(resolved)])
    else:
        print("\nStep 3 skipped: no FPDS results file yet.")
    full = PREP / "award_full_details.py"
    if full.exists():
        extra = [a for a in sys.argv[1:] if a in ("--no-sam", "--no-internet", "--refresh")]
        run("Step 4 of 4: full award details (local files, USAspending API, then SAM.gov if you say y)",
            [str(full), *extra])
    else:
        print("\nStep 4 skipped: award_full_details.py not found in the prep folder.")
    print("\nAll done. Refresh the dashboard (press R in the browser, or restart it) to see the new statuses.")


if __name__ == "__main__":
    main()
