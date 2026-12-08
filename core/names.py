"""names.py - turns SAM.gov awardee text into a clean company name."""
import re

_SUFFIX = re.compile(r"^(.*?\b(?:L\.?L\.?C|INC|INCORPORATED|INCORPORATE|CORP|CORPORATION|CO|COMPANY|LTD|"
                     r"L\.?P|LLP|PLLC|PC|GROUP|ENTERPRISES?|SERVICES|SOLUTIONS|JV|J\.V)\b\.?)", re.I)
_TAIL = re.compile(r"\s+(?:[A-Z][\w.'-]*\s+){0,3}[A-Z]{2}\s+\d{5}(?:-\d{4})?\s+USA\s*$|\s+USA\s*$", re.I)


def clean_awardee(raw) -> str:
    """'ACME SUPPLY, LLC Elgin MN 55932 USA' -> 'ACME SUPPLY, LLC'."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    s = raw.strip()
    m = _SUFFIX.match(s)
    if m:
        s = m.group(1)
    else:
        s = _TAIL.sub("", s)
    s = re.sub(r"\s+", " ", s).strip(" ,")
    return s.upper()
