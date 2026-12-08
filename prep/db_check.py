"""
db_check.py - health check and speed fix for your local search database (the 7 GB .db file).

    python prep\\db_check.py --db "D:\\search\\search.db"           check only (changes nothing)
    python prep\\db_check.py --db "D:\\search\\search.db" --fix     also make lookups fast (adds 2 indexes + ANALYZE)

What it checks
  1. quick_check: SQLite's own corruption check (time limited with --minutes, default 10).
     Your earlier diagnostic said "parameters are of unsupported type": that was a bug in the diagnostic
     script (PRAGMA quick_check cannot take a ? parameter), not a database problem and not a pass.
  2. Which index the solicitation # and award # lookups use. Your diagnostic showed date_idx, which makes
     SQLite read every row of a kind (slow). With --fix the lookups use (sol_key, kind) / (piid_key, kind).
--fix needs a few GB of free disk space and can take 10-30 minutes once. Close the dashboard first.
"""
from __future__ import annotations

import argparse
import sqlite3
import time
from pathlib import Path

LOOKUPS = {
    "solicitation #": "SELECT id FROM records WHERE kind='Award' AND sol_key='W912CH27RA030'",
    "award # (PIID)": "SELECT id FROM records WHERE kind='Award' AND piid_key='W912CH27C0001'",
}


def plans(con) -> None:
    for name, q in LOOKUPS.items():
        plan = " | ".join(r[-1] for r in con.execute("EXPLAIN QUERY PLAN " + q))
        t = time.time()
        con.execute(q).fetchall()
        ok = "date_idx" not in plan
        print(f"  {name:<16} {'OK  ' if ok else 'SLOW'} {plan}  ({time.time() - t:.2f}s)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--fix", action="store_true")
    ap.add_argument("--minutes", type=float, default=10)
    a = ap.parse_args()
    p = Path(a.db)
    if not p.exists():
        raise SystemExit(f"Not found: {p}")
    con = sqlite3.connect(f"file:{p.as_posix()}?mode={'rw' if a.fix else 'ro'}", uri=True)

    print(f"1. Corruption check (up to {a.minutes:g} minutes)")
    deadline = time.time() + a.minutes * 60
    con.set_progress_handler(lambda: 1 if time.time() > deadline else 0, 100_000)
    try:
        res = [r[0] for r in con.execute("PRAGMA quick_check(20)")]
        print("  PASSED: ok" if res == ["ok"] else "  PROBLEMS FOUND:\n    " + "\n    ".join(res))
    except sqlite3.OperationalError as e:
        print("  NOT FINISHED (time limit): run again with --minutes 60" if "interrupt" in str(e).lower()
              else f"  ERROR: {e}")
    con.set_progress_handler(None, 0)

    print("2. Lookup speed")
    plans(con)
    if not a.fix:
        print("  Run with --fix to make SLOW lookups fast.")
        return
    t = time.time()
    print("  adding indexes (one time, can take a while) ...", flush=True)
    con.execute("CREATE INDEX IF NOT EXISTS sol_kind_idx ON records(sol_key, kind)")
    con.execute("CREATE INDEX IF NOT EXISTS piid_kind_idx ON records(piid_key, kind)")
    print("  updating SQLite statistics (ANALYZE) ...", flush=True)
    con.execute("ANALYZE")
    con.commit()
    print(f"  done in {time.time() - t:.0f}s. After:")
    plans(con)


if __name__ == "__main__":
    main()
