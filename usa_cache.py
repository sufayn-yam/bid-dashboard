"""
usa_cache.py - keeps a fast copy of the big USAspending archive CSVs so update_data.bat does not
re-read them every time the Submitted Bids sheet changes.

The first run after a USAspending CSV is added or replaced reads that CSV once (as before) and saves
the columns build_usaspending.py needs as a Parquet file in data\\cache\\usaspending_parquet\\.
Later runs read the Parquet copy instead, which is many times faster. Nothing else changes:
the rows, columns, chunk boundaries and values handed to the matching code are the same as reading
the CSV directly, so the results are the same.

A cached copy is used only while its CSV has the same name, size, modified time and first/last
1 MB of content. Change, replace or delete a CSV and its cache is rebuilt or removed automatically.
Delete the data\\cache\\usaspending_parquet folder at any time to force a full rebuild.
If pyarrow is missing or the cache cannot be written, the CSVs are read directly as before.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

VERSION = 1
FOLDER = "usaspending_parquet"

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
    AVAILABLE = True
except Exception:  # pragma: no cover - depends on the installed packages
    pa = pq = None
    AVAILABLE = False

# The dtype pandas gives a text column for read_csv(..., dtype=str) in this installation.
_STR = pd.read_csv(io.StringIO("a\nx\n"), dtype=str)["a"].dtype


def cache_root(src: Path) -> Path:
    """data\\input\\usaspending -> data\\cache\\usaspending_parquet (shared by YAM and AMAFHH)."""
    return Path(src).resolve().parents[1] / "cache" / FOLDER


def _slug(csv: Path, src: Path) -> str:
    try:
        rel = csv.resolve().relative_to(Path(src).resolve()).as_posix()
    except ValueError:
        rel = csv.name
    return re.sub(r"[^A-Za-z0-9._-]", "_", rel)


def _h(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, default=str).encode()).hexdigest()[:12]


def _fingerprint(csv: Path) -> str:
    st = csv.stat()
    d = hashlib.sha1(f"{st.st_size}|{st.st_mtime_ns}".encode())
    with open(csv, "rb") as fh:
        d.update(fh.read(1 << 20))
        if st.st_size > (2 << 20):
            fh.seek(-(1 << 20), os.SEEK_END)
            d.update(fh.read(1 << 20))
    return d.hexdigest()[:16]


def _as_csv_text(df: pd.DataFrame) -> pd.DataFrame:
    """Make Parquet text columns look exactly like read_csv(dtype=str) text columns (NaN for blanks)."""
    for c in df.columns:
        s = df[c]
        if s.dtype != _STR:
            s = s.astype(object)
            s = s.where(s.notna(), np.nan)
            df[c] = s.astype(_STR)
    return df


class _Writer:
    """Streams row groups to <path>.tmp and renames it to <path> only when complete."""

    def __init__(self, path: Path):
        self.path, self.tmp, self.w, self.schema = path, path.with_name(f"{path.name}.{os.getpid()}.tmp"), None, None

    def write(self, t) -> None:
        if self.w is None:
            self.schema = t.schema
            self.w = pq.ParquetWriter(self.tmp, self.schema, compression="snappy")
        t = t.cast(self.schema)
        self.w.write_table(t, row_group_size=max(1, t.num_rows))

    def finish(self, empty_schema=None) -> None:
        if self.w is None:
            self.w = pq.ParquetWriter(self.tmp, empty_schema, compression="snappy")
        self.w.close()
        os.replace(self.tmp, self.path)

    def abort(self) -> None:
        try:
            if self.w is not None:
                self.w.close()
        finally:
            self.tmp.unlink(missing_ok=True)


class CachedCsv:
    """One USAspending CSV, read as pd.read_csv(path, usecols=usecols, dtype=str, chunksize=chunksize,
    encoding_errors="replace", low_memory=False) would read it, but from a Parquet copy.

    derive / tag (optional): a function chunk -> DataFrame of extra per-row columns that is saved next to
    the data (for example parsed keys), and a text that changes whenever that function's logic changes.
    """

    def __init__(self, csv: Path, usecols: list[str], chunksize: int, src: Path, derive=None, tag: str = ""):
        self.csv, self.usecols, self.chunksize = Path(csv), list(usecols), int(chunksize)
        self.derive, self.tag = derive, tag
        self.dir = cache_root(src) / _slug(self.csv, src)
        self.colkey = _h(VERSION, sorted(self.usecols), self.chunksize)
        self.built = False

    # ---------- paths ----------
    def _paths(self, fp: str):
        data = self.dir / f"{self.colkey}-{fp}-data.parquet"
        extra = self.dir / f"{self.colkey}-{fp}-x{_h(self.tag)}.parquet" if self.derive else None
        return data, extra

    def _csv_chunks(self):
        return pd.read_csv(self.csv, usecols=self.usecols, dtype=str, chunksize=self.chunksize,
                           encoding_errors="replace", low_memory=False)

    # ---------- build / open ----------
    def open(self) -> "CachedCsv":
        fp = _fingerprint(self.csv)
        self.data_path, self.extra_path = self._paths(fp)
        need_data = not self.data_path.exists()
        need_extra = self.extra_path is not None and not self.extra_path.exists()
        if need_data or need_extra:
            self.dir.mkdir(parents=True, exist_ok=True)
            # drop older copies of this CSV made from a different version of the file
            keep = {self.data_path.name} | ({self.extra_path.name} if self.extra_path else set())
            for old in self.dir.glob(f"{self.colkey}-*.parquet"):
                if old.name not in keep:
                    old.unlink(missing_ok=True)
            self._build(need_data, need_extra)
            self.built = True
        self._data = pq.ParquetFile(self.data_path)
        self._extra = pq.ParquetFile(self.extra_path) if self.extra_path else None
        self.n_groups = self._data.num_row_groups
        if self._extra is not None and self._extra.num_row_groups != self.n_groups:
            raise RuntimeError(f"cache for {self.csv.name} is inconsistent")
        self.rows = self._data.metadata.num_rows
        return self

    def _build(self, need_data: bool, need_extra: bool) -> None:
        if need_data:
            source = self._csv_chunks()
        else:  # data already cached (e.g. by the other dashboard): only add the extra columns
            self._data = pq.ParquetFile(self.data_path)
            source = (self.data(i) for i in range(self._data.num_row_groups))
        header = [c for c in pd.read_csv(self.csv, nrows=0, encoding_errors="replace").columns
                  if c in set(self.usecols)]
        dw = _Writer(self.data_path) if need_data else None
        xw = _Writer(self.extra_path) if need_extra else None
        try:
            for ch in source:
                if dw:
                    dw.write(pa.Table.from_pandas(ch, schema=pa.schema([(c, pa.string()) for c in ch.columns]),
                                                  preserve_index=False))
                if xw:
                    xw.write(pa.Table.from_pandas(self.derive(ch).reset_index(drop=True), preserve_index=False))
            if dw:
                dw.finish(pa.schema([(c, pa.string()) for c in header]))
            if xw:
                empty = pd.DataFrame({c: pd.Series(dtype=_STR) for c in header})
                xw.finish(pa.Table.from_pandas(self.derive(empty), preserve_index=False).schema)
        except BaseException:
            for w in (dw, xw):
                if w:
                    w.abort()
            raise
        finally:
            if hasattr(self, "_data"):
                del self._data

    # ---------- read ----------
    def data(self, i: int, columns: list[str] | None = None) -> pd.DataFrame:
        f = self._data if hasattr(self, "_data") else pq.ParquetFile(self.data_path)
        df = _as_csv_text(f.read_row_group(i, columns=columns).to_pandas())
        df.index = pd.RangeIndex(i * self.chunksize, i * self.chunksize + len(df))
        return df

    def extra(self, i: int) -> pd.DataFrame:
        df = self._extra.read_row_group(i).to_pandas()
        df.index = pd.RangeIndex(i * self.chunksize, i * self.chunksize + len(df))
        return df

    def chunks(self):
        for i in range(self.n_groups):
            yield self.data(i)


def prune(src: Path, csv_files) -> None:
    """Remove cached copies of CSVs that are no longer in the USAspending folder."""
    root = cache_root(src)
    if not root.exists():
        return
    wanted = {_slug(Path(f), src) for f in csv_files}
    for d in root.iterdir():
        if d.is_dir() and d.name not in wanted:
            shutil.rmtree(d, ignore_errors=True)
    for tmp in root.glob("*/*.tmp"):
        tmp.unlink(missing_ok=True)


def read_csv_chunks(csv: Path, usecols: list[str], chunksize: int, src: Path):
    """Drop-in for pd.read_csv(csv, usecols=usecols, dtype=str, chunksize=chunksize,
    encoding_errors="replace", low_memory=False) that uses the cache when it can."""
    if AVAILABLE:
        try:
            c = CachedCsv(csv, usecols, chunksize, src).open()
        except Exception as exc:
            print(f"    (cache not used for {Path(csv).name}: {exc})", flush=True)
        else:
            yield from c.chunks()
            return
    yield from pd.read_csv(csv, usecols=usecols, dtype=str, chunksize=chunksize,
                           encoding_errors="replace", low_memory=False)
