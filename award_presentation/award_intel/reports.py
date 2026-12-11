"""
reports.py - every download: Excel workbook, CSV, PDF reports (reportlab), chart PNGs (matplotlib) and ZIP bundles.
All of them take the FILTERED master table, so they match what is on screen.
"""
from __future__ import annotations

import io
import zipfile
from datetime import datetime

import numpy as np
import pandas as pd

from award_intel import insights, kpi, quality
from award_intel import master as M
from award_intel.fmt import money, num, pct, sanitize

DEFINITIONS = pd.DataFrame([
    ("Decided bids", "Won + Lost. Pending, cancelled and no-award bids are excluded."),
    ("Win rate", "Won / Decided x 100"), ("Loss rate", "Lost / Decided x 100"),
    ("Price difference", "Our submitted price - winning award price (comparable lost bids only)"),
    ("Price gap %", "(Our price - winning price) / winning price x 100. Positive = we were higher."),
    ("Comparable price", "Single awardee, no scope/financial conflict flagged by the dashboard, both prices > 0."),
    ("Near miss", "Lost bid with comparable gap from 0% to under 5%. Exact-price losses are a subgroup; negative gaps excluded."),
    ("Lower-priced loss", "Lost bid where our comparable price was lower than the winning price."),
    ("Bids per win", "Decided bids / Won"),
    ("Estimated gross margin %", "(Our price - procurement cost) / our price x 100, from the bid sheet (estimated)."),
    ("Actual gross margin %", "Only where actual gross profit was entered in the supplement."),
    ("Competition level", "Low 1-3 offers, Medium 4-6, High 7+, Unknown if offers missing. Single offer analyzed separately."),
    ("Bidder eligibility", f"At least {kpi.MIN_DECIDED} decided bids for rankings and scorecards."),
    ("Awarded value", "Award amount of won bids with a unique award ID (no double counting of mods/multi-awards)."),
    ("Lost submitted value", "Our submitted price on lost bids. NOT guaranteed lost revenue."),
    ("Loss reason confidence", "Every reason is confirmed from our data; evidence strength is Strong (direct signal) or Moderate (best fit)."),
], columns=["Measure", "Definition"])


def kpi_frame(k: dict) -> pd.DataFrame:
    return pd.DataFrame([(a, b) for a, b in k.items()], columns=["KPI", "Value"])


def company_tables(m: pd.DataFrame) -> dict[str, pd.DataFrame]:
    k = kpi.kpis(m)
    t = {
        "KPIs": kpi_frame(k),
        "Master table": M.display_table(m),
        "Data quality": quality.checks(m),
        "Exceptions": quality.exceptions(m),
        "Loss by reason": kpi.loss_table(m, "loss_code"),
        "Loss by NAICS": kpi.loss_table(m, "naics"),
        "Loss by agency": kpi.loss_table(m, "agency"),
        "Loss by bidder": kpi.loss_table(m, "bidder"),
        "Price gap bands": kpi.gap_bands(m),
        "Price scenarios": kpi.scenario(m),
        "Near misses": near_miss_table(m),
        "Lower-priced losses": investigation_queue(m),
        "Competitors": kpi.competitors(m, top=0),
        "NAICS": insights.classify_naics(m),
        "Competition": kpi.ordered(kpi.group(m, "offer_band"), "offer_band", M.OFFER_BANDS + ["Unknown"]),
        "Agency": kpi.group(m, "agency"),
        "Set-aside": kpi.group(m, "set_aside"),
        "Value bands": kpi.ordered(kpi.group(m, "value_band"), "value_band", M.VALUE_BANDS + ["Unknown"]),
        "Monthly": kpi.monthly(m),
        "Bidders": kpi.bidders(m),
        "Recommendations": insights.company_recommendations(m),
        "Definitions": DEFINITIONS,
    }
    return t


def near_miss_table(m: pd.DataFrame) -> pd.DataFrame:
    d = m[m["near_miss"]].sort_values("price_gap_pct")
    return d[["sol_no", "item", "bidder", "agency", "naics", "our_price", "award_total", "price_diff", "price_gap_pct",
              "winning_company", "offers_received", "margin_pct", "other_loss_reasons", "price_fix", "corrective_action"]].rename(columns={
        "other_loss_reasons": "Why we still lost (beyond price)", "price_fix": "Price fix needed",
        "sol_no": "Solicitation #", "item": "Product", "bidder": "Bidder", "agency": "Agency", "naics": "NAICS",
        "our_price": "Our price", "award_total": "Winning price", "price_diff": "Difference $", "price_gap_pct": "Gap %",
        "winning_company": "Winner", "offers_received": "Offers", "margin_pct": "Est. margin %",
        "corrective_action": "Potential action"})


def investigation_queue(m: pd.DataFrame) -> pd.DataFrame:
    d = m[m["lower_priced_loss"]].sort_values("price_gap_pct")
    q = d[["bid_id", "sol_no", "item", "bidder", "agency", "naics", "our_price", "award_total", "price_gap_pct",
           "winning_company", "offers_received", "set_aside", "loss_confidence", "co_feedback", "dashboard_hints",
           "sol_url", "award_url"]].copy()
    q["Follow-up"] = "Request CO debrief; check technical acceptability, delivery, OEM authorization, scope/quantity"
    return q


# ------------------------------------------------------------------------------------------------
def excel(tables: dict[str, pd.DataFrame], header: list[str]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame({"": header}).to_excel(xw, sheet_name="About", index=False, header=False)
        for name, df in tables.items():
            if df is None:
                continue
            d = df.copy()
            for c in d.columns:
                if pd.api.types.is_datetime64_any_dtype(d[c]):
                    d[c] = d[c].dt.strftime("%Y-%m-%d")
            d = sanitize(d)
            d.to_excel(xw, sheet_name=name[:31], index=False)
            ws = xw.sheets[name[:31]]
            ws.freeze_panes = "A2"
            for i, col in enumerate(d.columns, 1):
                width = min(45, max(10, len(str(col)) + 2))
                ws.column_dimensions[ws.cell(1, i).column_letter].width = width
    return buf.getvalue()


def csv(df: pd.DataFrame) -> bytes:
    return sanitize(df).to_csv(index=False).encode("utf-8-sig")


# ------------------------------------------------------------------------------------------------
# matplotlib charts (for PDF and the PNG/SVG zip; works without a browser)
# ------------------------------------------------------------------------------------------------
def _mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False,
                         "axes.spines.right": False})
    return plt


def mpl_hbar(labels, values, title, foot, color="#1f3a5f", fmt="{:,.0f}", fmt_out="png") -> bytes:
    plt = _mpl()
    labels, values = list(labels)[::-1], list(values)[::-1]
    fig, ax = plt.subplots(figsize=(8, max(2.2, 0.35 * len(labels) + 1.2)), dpi=150)
    if labels:
        ax.barh([str(x)[:40] for x in labels], values, color=color)
        for i, v in enumerate(values):
            if pd.notna(v):
                ax.text(v, i, " " + fmt.format(v), va="center", fontsize=8)
    else:
        ax.text(0.5, 0.5, "No data", ha="center", transform=ax.transAxes)
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold", color="#1f3a5f")
    fig.text(0.01, 0.01, foot, fontsize=7, color="#666666")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    b = io.BytesIO()
    fig.savefig(b, format=fmt_out)
    plt.close(fig)
    return b.getvalue()


def mpl_stack(x, won, lost, title, foot, fmt_out="png") -> bytes:
    plt = _mpl()
    fig, ax = plt.subplots(figsize=(8, 3.4), dpi=150)
    xs = [str(v)[:10] for v in x]
    ax.bar(xs, won, color="#2e6b4f", label="Won")
    ax.bar(xs, lost, bottom=won, color="#a94442", label="Lost")
    ax.legend(frameon=False, loc="upper left")
    ax.tick_params(axis="x", rotation=45)
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold", color="#1f3a5f")
    fig.text(0.01, 0.01, foot, fontsize=7, color="#666666")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    b = io.BytesIO()
    fig.savefig(b, format=fmt_out)
    plt.close(fig)
    return b.getvalue()


def company_charts(m: pd.DataFrame, period: str, fmt_out="png") -> dict[str, bytes]:
    k = kpi.kpis(m)
    foot = f"{period} · n = {k['decided']} decided bids"
    out = {}
    mo = kpi.monthly(m)
    if len(mo):
        out["01_monthly_wins_losses"] = mpl_stack(mo["month"].dt.strftime("%Y-%m"), mo["Won"], mo["Lost"],
                                                  f"{k['won']} wins, {k['lost']} losses by month", foot, fmt_out)
    lt = kpi.loss_table(m, "loss_code")
    if len(lt):
        out["02_loss_reasons"] = mpl_hbar(lt["loss_code"], lt["Losses"], f"Top loss reason: {lt.iloc[0]['loss_code']}",
                                          foot, "#a94442", fmt_out=fmt_out)
    gb = kpi.gap_bands(m)
    out["03_price_gap_bands"] = mpl_hbar(gb["Gap band"][::-1], gb["Lost bids"][::-1],
                                         f"{k['higher_priced_losses']} losses where we were priced higher",
                                         foot, "#a94442", fmt_out=fmt_out)
    co = kpi.competitors(m)
    if len(co):
        out["04_competitors"] = mpl_hbar(co["Competitor"], co["Wins against us"],
                                         f"{co.iloc[0]['Competitor']} beat us most often", foot, "#4a5d73", fmt_out=fmt_out)
    ng = kpi.group(m[m["decided"]], "naics", min_decided=3, drop_unknown=True).sort_values("Won", ascending=False).head(10)
    if len(ng):
        out["05_naics_wins"] = mpl_hbar(ng["naics"], ng["Won"], "Wins by NAICS (3+ decided bids)", foot, "#2e6b4f",
                                        fmt_out=fmt_out)
    nm = m[m["near_miss"]].sort_values("price_gap_pct").head(10)
    if len(nm):
        out["06_closest_losses"] = mpl_hbar(nm["sol_no"], nm["price_gap_pct"], f"{k['near_misses']} near misses (gap 0-5%)",
                                            foot, "#b88a2e", fmt="{:.1f}%", fmt_out=fmt_out)
    return out


def charts_zip(charts: dict[str, bytes], ext="png") -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in charts.items():
            z.writestr(f"{k}.{ext}", v)
    return b.getvalue()


# ------------------------------------------------------------------------------------------------
# PDF
# ------------------------------------------------------------------------------------------------
def pdf(title: str, header: list[str], sections: list[dict], confidential=False, draft=False) -> bytes:
    """sections: [{'h': heading, 'p': [paragraphs], 'table': DataFrame, 'img': png bytes}]"""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    ss = getSampleStyleSheet()
    ss["Title"].textColor = colors.HexColor("#1f3a5f")
    ss["Heading2"].textColor = colors.HexColor("#1f3a5f")
    small = ss["BodyText"].clone("small", fontSize=7.5, leading=9)
    buf = io.BytesIO()
    page = landscape(letter)

    def deco(c, d):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#666666"))
        c.drawString(0.5 * inch, 0.35 * inch, f"{header[0]} · {title} · generated {datetime.now():%Y-%m-%d %H:%M} · page {d.page}")
        if confidential:
            c.setFillColor(colors.HexColor("#a94442"))
            c.drawRightString(page[0] - 0.5 * inch, page[1] - 0.35 * inch, "CONFIDENTIAL – individual performance feedback")
        if draft:
            c.setFont("Helvetica-Bold", 54)
            c.setFillColor(colors.Color(0.93, 0.27, 0.28, alpha=0.15))
            c.translate(page[0] / 2, page[1] / 2)
            c.rotate(30)
            c.drawCentredString(0, 0, "DRAFT — NOT FULLY VALIDATED")
        c.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=0.5 * inch, rightMargin=0.5 * inch,
                            topMargin=0.5 * inch, bottomMargin=0.6 * inch, title=title)
    story = [Paragraph(escape(title), ss["Title"])]
    for h in header:
        story.append(Paragraph(escape(h), small))
    story.append(Spacer(1, 8))
    for s in sections:
        if s.get("break"):
            story.append(PageBreak())
        if s.get("h"):
            story.append(Paragraph(escape(s["h"]), ss["Heading2"]))
        for p in s.get("p", []):
            story.append(Paragraph("• " + escape(str(p)), ss["BodyText"]))
        if s.get("img"):
            img = Image(io.BytesIO(s["img"]))
            w = 8.5 * inch
            img.drawHeight = img.imageHeight * w / img.imageWidth
            img.drawWidth = w
            story.append(img)
        t = s.get("table")
        if t is not None and len(t):
            t = _fmt_table(t.head(s.get("rows", 25)))
            data = [[Paragraph(escape(str(c)), small) for c in t.columns]] + \
                   [[Paragraph(escape(str(v)), small) for v in row] for row in t.values.tolist()]
            tb = Table(data, repeatRows=1, colWidths=[(page[0] - inch) / len(t.columns)] * len(t.columns))
            tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
                                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d0d5dd")),
                                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f7fa")]),
                                    ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            # header text white
            for c in data[0]:
                c.style = small.clone("hdr", textColor=colors.white, fontName="Helvetica-Bold")
            story.append(tb)
        elif t is not None:
            story.append(Paragraph("Not enough data with the current filters.", small))
        story.append(Spacer(1, 10))
    doc.build(story, onFirstPage=deco, onLaterPages=deco)
    return buf.getvalue()


def _fmt_table(t: pd.DataFrame) -> pd.DataFrame:
    t = t.copy()
    for c in t.columns:
        lc = str(c).lower()
        if pd.api.types.is_datetime64_any_dtype(t[c]):
            t[c] = t[c].dt.strftime("%Y-%m-%d").fillna("—")
        elif pd.api.types.is_bool_dtype(t[c]):
            t[c] = t[c].map({True: "Yes", False: "No"})
        elif pd.api.types.is_numeric_dtype(t[c]):
            if "%" in lc or "rate" in lc:
                t[c] = t[c].map(lambda v: pct(v, 1, "—"))
            elif "loss" not in lc and any(w in lc for w in ("value", "price", "$", "profit", "cost")):
                t[c] = t[c].map(lambda v: money(v, "—"))
            else:
                t[c] = t[c].map(lambda v: num(v, 1 if (pd.notna(v) and float(v) % 1) else 0, "—"))
        else:
            t[c] = t[c].fillna("—").astype(str).replace("", "—").str.slice(0, 80)
    return t


def header_lines(company: str, period: str, k: dict, source: str, filters: list[str]) -> list[str]:
    return [f"{company} — Award Intelligence & Bid Performance", period,
            f"Records analyzed: {k['bids']:,} bids · {k['decided']:,} decided · {k['comparable_losses']:,} comparable-price losses",
            "Active filters: " + ("; ".join(filters) if filters else "none"), source,
            "Definitions: win rate = won / (won + lost); near miss = lost, comparable gap 0% to <5%."]


def exec_summary_sections(m: pd.DataFrame) -> list[dict]:
    k = kpi.kpis(m)
    kt = pd.DataFrame([
        ("Bids submitted", num(k["bids"])), ("Decided (won + lost)", num(k["decided"])), ("Wins", num(k["won"])),
        ("Losses", num(k["lost"])), ("Pending", num(k["pending"])), ("Cancelled", num(k["cancelled"])),
        ("Win rate", pct(k["win_rate"], 1)), ("Total bid value", money(k["bid_value"])),
        ("Awarded value (unique award IDs)", money(k["awarded_value"])),
        ("Submitted value of lost bids", money(k["lost_submitted_value"])),
        ("Near misses / value", f"{k['near_misses']} / {money(k['near_miss_value'])}"),
        ("Lower-priced losses", num(k["lower_priced_losses"])), ("Bids per win", num(k["bids_per_win"], 1)),
        ("Average estimated margin", pct(k["avg_margin"], 1)),
    ], columns=["Measure", "Value"])
    return [{"h": "Headline numbers", "table": kt}, {"h": "Key findings", "p": insights.narrative(m, k)},
            {"h": "Top recommendations", "table": insights.company_recommendations(m)[
                ["Priority", "Finding", "Corrective action", "Responsible role", "Timeline"]] if len(
                insights.company_recommendations(m)) else pd.DataFrame()}]


def company_report_sections(m: pd.DataFrame, period: str) -> list[dict]:
    t = company_tables(m)
    ch = company_charts(m, period)
    s = exec_summary_sections(m)
    s += [{"h": "Wins and losses by month", "img": ch.get("01_monthly_wins_losses"), "break": True},
          {"h": "Loss reasons", "img": ch.get("02_loss_reasons"), "table": t["Loss by reason"]},
          {"h": "Price gap bands (higher-priced losses)", "img": ch.get("03_price_gap_bands"), "table": t["Price gap bands"][
              ["Gap band", "Lost bids", "Submitted value", "Winning value", "Avg gap %", "Top competitors"]], "break": True},
          {"h": "Near misses", "table": t["Near misses"]},
          {"h": "Lower-priced losses: investigation queue", "table": t["Lower-priced losses"][
              ["sol_no", "bidder", "agency", "our_price", "award_total", "price_gap_pct", "winning_company", "Follow-up"]]},
          {"h": "Competitors beating us", "img": ch.get("04_competitors"), "table": t["Competitors"][
              ["Competitor", "Wins against us", "Award value", "Avg gap % (our price vs theirs)", "Near misses",
               "Lower-priced losses", "Top NAICS"]] if len(t["Competitors"]) else pd.DataFrame(), "break": True},
          {"h": "NAICS performance", "table": t["NAICS"][["naics", "Decided", "Won", "Win rate", "Bid value", "Near misses",
                                                            "Main loss reason", "Class", "Recommendation"]]
           if len(t["NAICS"]) else pd.DataFrame(), "break": True},
          {"h": "Competition (offers received)", "table": t["Competition"][["offer_band", "Bids", "Decided", "Won", "Lost",
                                                                            "Win rate", "Awarded value"]]},
          {"h": "Data quality", "table": t["Data quality"], "break": True},
          {"h": "Definitions", "table": DEFINITIONS}]
    return s
