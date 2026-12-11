r"""
install_fast_usaspending.py - makes update_data.bat fast after a Submitted Bids change.

Run once from C:\bid-dashboard:
    .venv\Scripts\python.exe install_fast_usaspending.py

What it does, for the YAM dashboard (prep\build_usaspending.py) and the AMAFHH dashboard
(amafhh\prep\build_usaspending.py):
  1. copies usa_cache.py into the prep folder;
  2. backs up build_usaspending.py as build_usaspending_before_cache.py;
  3. replaces only its scan() step (the part that reads the FY2026 / FY2027 CSVs) with a version that
     reads a saved fast copy of the CSVs. Matching, results and every other step are unchanged.
It refuses to change a file whose scan() step is not the version it was written for.
Undo: copy build_usaspending_before_cache.py back over build_usaspending.py.
"""
import py_compile
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD_SCAN = 'def scan(bids: pd.DataFrame) -> pd.DataFrame:\n    files = sorted(SRC.rglob("*.csv"))\n    if not files:\n        sys.exit(f"No USAspending CSV files in {SRC}. Put the extracted archive CSVs in "\n                 "data\\\\input\\\\usaspending\\\\FY2026 and FY2027.")\n    sol_keys = set(bids["sol_key"]) - {""}\n    offices = set(bids["office_code"]) - {""}\n    piids = set()\n    if (DATA / "our_awards.csv").exists():\n        piids = {key(x) for x in pd.read_csv(DATA / "our_awards.csv", dtype=str)["award_id"]} - {""}\n    start = bids["bid_date"].min() - pd.Timedelta(days=7) if bids["bid_date"].notna().any() else None\n    pats = {p for p in (piid_pattern(k) for k in sol_keys) if p}\n\n    keep, cov = [], []\n    for f in files:\n        cols = resolve_columns(f)\n        if "piid" not in cols or "recipient" not in cols:\n            print(f"  skipped {f.name}: not a contract award file (no award_id_piid / recipient_name column)")\n            continue\n        t0, rows, kept, dmin, dmax = time.time(), 0, 0, pd.NaT, pd.NaT\n        print(f"  reading {f.parent.name}\\\\{f.name} ...", flush=True)\n        inv = {v: k for k, v in cols.items()}\n        for ch in pd.read_csv(f, usecols=list(cols.values()), dtype=str, chunksize=CHUNK,\n                              encoding_errors="replace", low_memory=False):\n            ch = ch.rename(columns=inv)\n            rows += len(ch)\n            if "action_date" in ch:\n                dts = pd.to_datetime(ch["action_date"], errors="coerce")\n                dmin = min(x for x in (dmin, dts.min()) if pd.notna(x)) if dts.notna().any() else dmin\n                dmax = max(x for x in (dmax, dts.max()) if pd.notna(x)) if dts.notna().any() else dmax\n            sk = ch["sol_id"].map(key) if "sol_id" in ch else pd.Series("", index=ch.index)\n            m = sk.isin(sol_keys)\n            if "office_code" in ch:\n                m |= ch["office_code"].fillna("").str.upper().isin(offices) & (\n                    pd.to_datetime(ch["action_date"], errors="coerce") >= start if start is not None else True)\n            pk = ch["piid"].map(key)\n            m |= pk.isin(piids)\n            m |= pk.map(piid_pattern).isin(pats)\n            if m.any():\n                part = ch[m].copy()\n                part["sol_key"] = sk[m]\n                part["source_file"] = f"{f.parent.name}/{f.name}"\n                keep.append(part)\n                kept += int(m.sum())\n        print(f"    {rows:,} rows, kept {kept:,}, award dates {dmin:%Y-%m-%d} to {dmax:%Y-%m-%d} "\n              f"({time.time() - t0:.0f}s)" if pd.notna(dmax) else f"    {rows:,} rows, kept {kept:,}", flush=True)\n        cov.append({"file": f"{f.parent.name}/{f.name}", "rows": rows, "min_action_date": dmin,\n                    "max_action_date": dmax})\n    pd.DataFrame(cov).to_csv(DATA / "usa_coverage.csv", index=False)\n    if not keep:\n        return pd.DataFrame(columns=list(COLS) + ["sol_key", "source_file"])\n    t = pd.concat(keep, ignore_index=True)\n    for c in COLS:\n        if c not in t:\n            t[c] = ""\n    return t\n\n\n'
NEW_SCAN = 'def _pattern_text(k: str) -> str:\n    """piid_pattern() as one comparable text (\'\' when there is none)."""\n    p = piid_pattern(k)\n    return "" if p is None else f"{p[0]}|{p[1]}|{p[2]}"\n\n\ndef _scan_keys(ch: pd.DataFrame) -> pd.DataFrame:\n    """Per-row keys scan() filters on. Saved in the USAspending cache so they are computed once per file."""\n    x = pd.DataFrame(index=ch.index)\n    x["sk"] = ch["sol_id"].map(key) if "sol_id" in ch else ""\n    if "office_code" in ch:\n        x["office"] = ch["office_code"].fillna("").str.upper()\n    if "action_date" in ch:\n        x["adate"] = pd.to_datetime(ch["action_date"], errors="coerce")\n    x["pk"] = ch["piid"].map(key)\n    x["pat"] = x["pk"].map(_pattern_text)\n    return x\n\n\ndef _keys_tag() -> str:\n    """Changes whenever the code behind the cached keys changes, so old cached keys are never reused."""\n    import inspect\n    return "".join(inspect.getsource(f) for f in (key, piid_pattern, _pattern_text, _scan_keys)) + pd.__version__\n\n\ndef scan(bids: pd.DataFrame) -> pd.DataFrame:\n    files = sorted(SRC.rglob("*.csv"))\n    if not files:\n        sys.exit(f"No USAspending CSV files in {SRC}. Put the extracted archive CSVs in "\n                 "data\\\\input\\\\usaspending\\\\FY2026 and FY2027.")\n    sol_keys = set(bids["sol_key"]) - {""}\n    offices = set(bids["office_code"]) - {""}\n    piids = set()\n    if (DATA / "our_awards.csv").exists():\n        piids = {key(x) for x in pd.read_csv(DATA / "our_awards.csv", dtype=str)["award_id"]} - {""}\n    start = bids["bid_date"].min() - pd.Timedelta(days=7) if bids["bid_date"].notna().any() else None\n    pats = {_pattern_text(k) for k in sol_keys} - {""}\n\n    try:\n        import usa_cache\n        use_cache = usa_cache.AVAILABLE\n        if not use_cache:\n            print("  (pyarrow not installed: reading the CSVs directly, no cache)")\n    except ImportError:\n        use_cache = False\n    if use_cache:\n        usa_cache.prune(SRC, files)\n        tag = _keys_tag()\n\n    keep, cov = [], []\n    for f in files:\n        cols = resolve_columns(f)\n        if "piid" not in cols or "recipient" not in cols:\n            print(f"  skipped {f.name}: not a contract award file (no award_id_piid / recipient_name column)")\n            continue\n        t0, rows, kept, dmin, dmax = time.time(), 0, 0, pd.NaT, pd.NaT\n        inv = {v: k for k, v in cols.items()}\n        cache = None\n        if use_cache:\n            try:\n                cache = usa_cache.CachedCsv(f, list(cols.values()), CHUNK, SRC,\n                                            derive=lambda raw: _scan_keys(raw.rename(columns=inv)), tag=tag)\n                print(f"  reading {f.parent.name}\\\\{f.name} ...", flush=True)\n                cache.open()\n                if cache.built:\n                    print(f"    saved a fast copy for next time ({time.time() - t0:.0f}s)", flush=True)\n            except Exception as exc:\n                print(f"    (fast copy not used: {exc}) reading the CSV directly ...", flush=True)\n                cache = None\n        else:\n            print(f"  reading {f.parent.name}\\\\{f.name} ...", flush=True)\n        if cache is not None:\n            groups = ((cache.extra(i), i) for i in range(cache.n_groups))\n        else:\n            groups = ((None, ch.rename(columns=inv)) for ch in pd.read_csv(\n                f, usecols=list(cols.values()), dtype=str, chunksize=CHUNK, encoding_errors="replace",\n                low_memory=False))\n        for x, ch in groups:\n            if x is None:\n                x = _scan_keys(ch)\n            rows += len(x)\n            if "adate" in x:\n                dts = x["adate"]\n                dmin = min(v for v in (dmin, dts.min()) if pd.notna(v)) if dts.notna().any() else dmin\n                dmax = max(v for v in (dmax, dts.max()) if pd.notna(v)) if dts.notna().any() else dmax\n            sk = x["sk"]\n            m = sk.isin(sol_keys)\n            if "office" in x:\n                m |= x["office"].isin(offices) & (x["adate"] >= start if start is not None else True)\n            m |= x["pk"].isin(piids)\n            m |= x["pat"].isin(pats)\n            if m.any():\n                if cache is not None:\n                    ch = cache.data(ch).rename(columns=inv)\n                part = ch[m].copy()\n                part["sol_key"] = sk[m]\n                part["source_file"] = f"{f.parent.name}/{f.name}"\n                keep.append(part)\n                kept += int(m.sum())\n        print(f"    {rows:,} rows, kept {kept:,}, award dates {dmin:%Y-%m-%d} to {dmax:%Y-%m-%d} "\n              f"({time.time() - t0:.0f}s)" if pd.notna(dmax) else f"    {rows:,} rows, kept {kept:,}", flush=True)\n        cov.append({"file": f"{f.parent.name}/{f.name}", "rows": rows, "min_action_date": dmin,\n                    "max_action_date": dmax})\n    pd.DataFrame(cov).to_csv(DATA / "usa_coverage.csv", index=False)\n    if not keep:\n        return pd.DataFrame(columns=list(COLS) + ["sol_key", "source_file"])\n    t = pd.concat(keep, ignore_index=True)\n    for c in COLS:\n        if c not in t:\n            t[c] = ""\n    return t\n\n\n'
MARK = "def _scan_keys("


def norm(text):
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n")).strip()


def patch(prep):
    target = prep / "build_usaspending.py"
    if not target.exists():
        print(f"  {target}: not found, skipped")
        return True
    raw = target.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")
    shutil.copy2(HERE / "usa_cache.py", prep / "usa_cache.py")
    if MARK in text:
        print(f"  {target}: already uses the fast copy (usa_cache.py refreshed)")
        return True
    try:
        a = text.index("def scan(bids: pd.DataFrame)")
        b = text.index("def to_awards(")
    except ValueError:
        print(f"  {target}: scan() not found. NOT changed.")
        return False
    if norm(text[a:b]) != norm(OLD_SCAN):
        print(f"  {target}: scan() differs from the version this fix was written for. NOT changed.")
        return False
    for name in ("def key(", "def piid_pattern(", "def resolve_columns(", "CHUNK =", "COLS =", "SRC ="):
        if name not in text:
            print(f"  {target}: '{name}' not found. NOT changed.")
            return False
    new = text[:a] + NEW_SCAN + text[b:]
    backup = prep / "build_usaspending_before_cache.py"
    if not backup.exists():
        shutil.copy2(target, backup)
    tmp = prep / "build_usaspending.new.py"
    tmp.write_bytes((new.replace("\n", "\r\n") if crlf else new).encode("utf-8"))
    try:
        py_compile.compile(str(tmp), doraise=True)
    except py_compile.PyCompileError as exc:
        tmp.unlink()
        print(f"  {target}: patched file does not compile ({exc}). NOT changed.")
        return False
    tmp.replace(target)
    print(f"  {target}: done (backup: {backup.name})")
    return True


def main():
    try:
        import pyarrow  # noqa: F401
    except ImportError:
        print("pyarrow is not installed in this Python. Install it first:\n"
              "    .venv\\Scripts\\python.exe -m pip install pyarrow")
        return 1
    if not (HERE / "usa_cache.py").exists():
        print("usa_cache.py must be in the same folder as this installer.")
        return 1
    ok = True
    for label, prep in (("YAM", HERE / "prep"), ("AMAFHH", HERE / "amafhh" / "prep")):
        print(label)
        ok = patch(prep) and ok
    print("\nFinished." if ok else "\nFinished with problems (see above). Unchanged files still work as before.")
    print("The next update_data.bat run reads the CSVs once more and saves the fast copy;"
          " runs after that skip the CSV reading.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
