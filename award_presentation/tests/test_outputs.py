"""Generated files open and reconcile with the KPI engine (synthetic data)."""
import io
import os
import sys
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("BID_DASHBOARD_ROOT", str(Path(__file__).resolve().parent / "_tmp_root"))

from award_intel import companies, deck, kpi, reports  # noqa: E402
from award_intel import master as M  # noqa: E402
from fixture import fake_bids  # noqa: E402

C = companies.get("amafhh")
m = kpi.base(M.build(fake_bids(), C, supplement=pd.DataFrame(columns=M.SUPPLEMENT_COLS)))


def test_pptx_has_18_core_slides_and_reconciles():
    from pptx import Presentation
    p = Presentation(io.BytesIO(deck.build(m, "AMAFHH", "Reporting period: test", C.source, draft=True)))
    assert 18 <= len(p.slides) <= 22
    k = kpi.kpis(m)
    first = " ".join(sh.text_frame.text for sh in p.slides[0].shapes if sh.has_text_frame)
    assert f"{k['won']:,}" in first and f"{k['decided']:,}" in first
    for s in p.slides:
        assert s.has_notes_slide and "Speaking time" in s.notes_slide.notes_text_frame.text
        txt = " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame)
        assert "n = " in txt and "Reporting period" in txt and "Source" in txt


def test_excel_opens():
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(reports.excel(reports.company_tables(m), ["h"])))
    assert {"KPIs", "Master table", "Near misses", "Definitions"} <= set(wb.sheetnames)
    assert wb["Master table"].max_row == len(m) + 1


def test_pdf_and_zip():
    b = reports.pdf("t", ["h"], reports.company_report_sections(m, "p"), draft=True)
    assert b[:4] == b"%PDF" and len(b) > 5000
    z = zipfile.ZipFile(io.BytesIO(reports.charts_zip(reports.company_charts(m, "p"))))
    assert len(z.namelist()) >= 4


def test_agent_deck_max_two_slides_per_agent():
    from pptx import Presentation
    p = Presentation(io.BytesIO(deck.build_agents(m, "AMAFHH", "Reporting period: test", C.source, draft=True)))
    bt = kpi.bidders(m)
    active = bt[bt["Decided"] > 0]
    assert len(p.slides) <= 1 + 2 * len(active)
    titles = [next(sh.text_frame.text for sh in s.shapes if sh.has_text_frame and sh.text_frame.text) for s in p.slides]
    for name in active["Bidder"]:
        assert 1 <= sum(1 for t in titles if t.startswith(name) or t.startswith(f"Why {name}")) <= 2


def test_team_lead_deck_and_agent_deck_has_no_team_numbers():
    import io
    import sys
    from pptx import Presentation
    sys.path.insert(0, str(Path(__file__).parent))
    from test_reasons import _master
    from award_intel import deck, kpi
    m = kpi.base(_master())
    leads = deck.team_leads(m)
    assert leads
    p = Presentation(io.BytesIO(deck.build_team(m, leads[0], "YAM TECH", "FY", "src")))
    assert len(p.slides) == 7
    p = Presentation(io.BytesIO(deck.build_team(m, None, "YAM TECH", "FY", "src")))
    assert len(p.slides) == 7
    a = Presentation(io.BytesIO(deck.build_agents(m, "YAM TECH", "FY", "src")))
    text = " ".join(sh.text_frame.text for s in a.slides for sh in s.shapes if sh.has_text_frame).lower()
    assert "vs team" not in text and "team avg" not in text and "company " not in text.replace("company performance", "")
