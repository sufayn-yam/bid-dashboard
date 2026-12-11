"""fmt.py - number formatting and spreadsheet-safe text."""
from __future__ import annotations

import pandas as pd

NA = "Not Available"


def _bad(x) -> bool:
    try:
        return x is None or pd.isna(x)
    except (TypeError, ValueError):
        return False


def money(x, na: str = NA) -> str:
    if _bad(x):
        return na
    a = abs(x)
    if a >= 1_000_000:
        return f"${x / 1_000_000:,.1f}M"
    if a >= 10_000:
        return f"${x / 1_000:,.0f}K"
    return f"${x:,.0f}"


def pct(x, d: int = 1, na: str = NA) -> str:
    return na if _bad(x) else f"{x:.{d}f}%"


def num(x, d: int = 0, na: str = NA) -> str:
    return na if _bad(x) else f"{x:,.{d}f}"


def safe_cell(v):
    """Prevent spreadsheet formula injection in exports."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def sanitize(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    for c in d.columns:
        if pd.api.types.is_object_dtype(d[c]) or pd.api.types.is_string_dtype(d[c]):
            d[c] = d[c].map(safe_cell)
    return d


def rate(won, decided, na: str = NA) -> str:
    """'1 of 68 (1.5%)'"""
    try:
        w, n = int(won), int(decided)
    except (TypeError, ValueError):
        return na
    return f"{w} of {n} ({w / n * 100:.1f}%)" if n else na
