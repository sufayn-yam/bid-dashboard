"""
deck.py - the Team Award Performance Presentation (.pptx), 18 core slides + appendix, built with python-pptx.
Charts are native, editable PowerPoint charts (not screenshots). Every slide shows its finding as the title,
its sample size, data source and reporting period, and carries speaker notes with timing and limitations.
All numbers come from kpi.py on the same filtered table as the dashboard, so totals reconcile.
"""
from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd
from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

from award_intel import insights, kpi
from award_intel import master as M
from award_intel.fmt import money, num, pct, rate

# Restrained, professional palette: navy / slate / gray, one green for wins, one muted red for losses,
# one muted amber for near misses. Same colors on every slide.
NAVY, INK, MUTED = RGBColor(0x1F, 0x3A, 0x5F), RGBColor(0x22, 0x2B, 0x36), RGBColor(0x5F, 0x6B, 0x7A)
C = {"won": RGBColor(0x2E, 0x6B, 0x4F), "lost": RGBColor(0xA9, 0x44, 0x42), "near": RGBColor(0xB8, 0x8A, 0x2E),
     "blue": RGBColor(0x1F, 0x3A, 0x5F), "purple": RGBColor(0x4A, 0x5D, 0x73), "gray": RGBColor(0xA6, 0xAD, 0xB4)}
LOSS_RGB = {"PRICE": C["blue"], "COMPLIANCE": C["lost"], "OUTSIDE JURISDICTION": RGBColor(0x7A, 0x86, 0x94),
            "INCUMBENT": C["near"], "VENDOR": RGBColor(0x6C, 0x8E, 0xAD), "UNKNOWN": C["gray"]}
W, H = Inches(13.333), Inches(7.5)


# ---- never print "Unknown" / blanks on a slide: give the reader a meaningful label instead ----
_BLANK = {"unknown", "nan", "none", "nat", "<na>", "not available", "n/a", "", "unk"}
_COL_LABELS = [("offer", "Offers not reported"), ("set", "Full & open (no set-aside listed)"),
               ("winner", "Winner not published"), ("competitor", "Winner not published"),
               ("agency", "Agency not listed on notice"), ("department", "Agency not listed on notice"),
               ("office", "—"), ("brand", "Generic / commodity buy"),
               ("naics", "NAICS not listed on notice"), ("psc", "PSC not listed on notice"),
               ("category", "General supplies & equipment"), ("product", "General supplies & equipment"),
               ("date", "Date not published"), ("reason", "Price / evaluation (no debrief published)"),
               ("theme", "Price / evaluation (no debrief published)"), ("lead", "No team lead recorded"),
               ("agent", "No agent recorded"), ("price", "Price not available"), ("$", "Not available in data"),
               ("gap", "Price not available"), ("amount", "Amount not in award file"), ("value", "Amount not in award file")]


def clean(v, col="") -> str:
    t = "" if v is None else str(v)
    if t.strip().lower() in _BLANK:
        c = str(col).lower()
        for k, lab in _COL_LABELS:
            if k in c:
                return lab
        return "Not published by agency"
    return re.sub(r"\bUnknown\b", "Not published", t)


def gap_text(r) -> str:
    """Gap shown on slides: always a number when both prices exist, else what is missing (never 'not available')."""
    g, raw = r.get("price_gap_pct"), r.get("raw_gap_pct")
    if pd.notna(g):
        return f"{g:+.1f}%"
    if pd.notna(raw):
        why = {"Split / multi-line award": "split award", "Different scope (flagged)": "scope differs"}.get(
            str(r.get("price_availability") or ""), "check scope")
        return f"{raw:+.1f}% ({why})"
    ours, win = r.get("our_price"), r.get("award_total")
    if not (pd.notna(ours) and ours > 0):
        return "Our price not logged"
    if not (pd.notna(win) and win > 0):
        return "Award $ not published"
    return "Prices not comparable"


class Deck:
    def __init__(self, company: str, period: str, source: str, draft: bool):
        self.p = Presentation()
        self.p.slide_width, self.p.slide_height = W, H
        self.company, self.period, self.source, self.draft = company, period, source, draft
        self.count = 0

    # ---------------- primitives ----------------
    def slide(self, title: str, takeaway: str, n_text: str, notes: str, minutes: float):
        s = self.p.slides.add_slide(self.p.slide_layouts[6])
        self.count += 1
        bar = s.shapes.add_shape(1, 0, 0, W, Inches(0.12))
        bar.fill.solid()
        bar.fill.fore_color.rgb = NAVY
        bar.line.fill.background()
        self.text(s, title, Inches(0.5), Inches(0.25), Inches(12.3), Inches(1.0),
                  24 if len(title) <= 75 else 20 if len(title) <= 105 else 17, True, NAVY)
        if takeaway:
            self.text(s, takeaway, Inches(0.5), Inches(1.25), Inches(12.3), Inches(0.45), 14, False, MUTED)
        foot = f"{n_text}  ·  {self.period}  ·  {self.source}"
        self.text(s, foot, Inches(0.5), Inches(7.0), Inches(11.6), Inches(0.35), 9, False, MUTED)
        self.text(s, str(self.count), Inches(12.4), Inches(7.0), Inches(0.5), Inches(0.35), 9, False, MUTED, PP_ALIGN.RIGHT)
        if self.draft:
            wm = self.text(s, "DRAFT — NOT FULLY VALIDATED", Inches(8.6), Inches(0.05), Inches(4.6), Inches(0.3), 11, True,
                           C["lost"], PP_ALIGN.RIGHT)
        s.notes_slide.notes_text_frame.text = (f"Speaking time: about {minutes:g} min.\n\n{notes}\n\n"
                                               f"Sample: {n_text}. {self.period}.")
        return s

    def text(self, s, txt, x, y, w, h, size=14, bold=False, color=INK, align=None):
        tb = s.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = clean(txt)
        p.font.size, p.font.bold, p.font.color.rgb = Pt(size), bold, color
        p.font.name = "Segoe UI"
        if align is not None:
            p.alignment = align
        return tb

    def bullets(self, s, items, x=Inches(0.5), y=Inches(1.8), w=Inches(12.3), h=Inches(5), size=16):
        tb = s.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        for i, it in enumerate(items or ["Not enough data for this slide with the current filters."]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = "•  " + clean(it)
            p.font.size, p.font.color.rgb, p.font.name = Pt(size), INK, "Segoe UI"
            p.space_after = Pt(10)
        return tb

    def kpis(self, s, items, y=Inches(1.8)):
        wbox = Inches(12.3) / len(items)
        for i, (lab, val, col) in enumerate(items):
            x = Inches(0.5) + wbox * i
            box = s.shapes.add_shape(1, x + Inches(0.05), y, wbox - Inches(0.1), Inches(1.3))
            box.fill.solid()
            box.fill.fore_color.rgb = RGBColor(0xF5, 0xF7, 0xFA)
            box.line.color.rgb = RGBColor(0xD0, 0xD5, 0xDD)
            self.text(s, val, x + Inches(0.15), y + Inches(0.1), wbox - Inches(0.3), Inches(0.7), 26, True, col or NAVY)
            self.text(s, lab, x + Inches(0.15), y + Inches(0.8), wbox - Inches(0.3), Inches(0.4), 12, False, MUTED)

    def bar(self, s, cats, series: dict, x=Inches(0.5), y=Inches(1.8), w=Inches(12.3), h=Inches(5.0), horizontal=True,
            stacked=False, colors=None, fmt='#,##0', point_colors=None, legend=None):
        cd = CategoryChartData()
        cats = [clean(c)[:60] for c in cats]
        if horizontal:   # PowerPoint draws the first category at the bottom; reverse so largest is on top
            cats = cats[::-1]
            series = {k: list(v)[::-1] for k, v in series.items()}
            if point_colors:
                point_colors = point_colors[::-1]
        cd.categories = cats
        for k, v in series.items():
            cd.add_series(k, [None if (vv is None or pd.isna(vv)) else float(vv) for vv in v])
        if horizontal:
            t = XL_CHART_TYPE.BAR_STACKED if stacked else XL_CHART_TYPE.BAR_CLUSTERED
        else:
            t = XL_CHART_TYPE.COLUMN_STACKED if stacked else XL_CHART_TYPE.COLUMN_CLUSTERED
        ch = s.shapes.add_chart(t, x, y, w, h, cd).chart
        ch.font.size, ch.font.name = Pt(11), "Segoe UI"
        ch.has_legend = legend if legend is not None else len(series) > 1
        ch.has_title = False
        if ch.has_legend:
            ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
        pl = ch.plots[0]
        pl.gap_width = 60
        if stacked:
            pl.overlap = 100
        pl.has_data_labels = True
        pl.data_labels.number_format, pl.data_labels.number_format_is_linked = fmt, False
        pl.data_labels.font.size = Pt(10)
        if not stacked:
            pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        for i, ser in enumerate(pl.series):
            col = (colors or [C["blue"]] * 9)[i % len(colors or [1])] if colors else C["blue"]
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = col
            if point_colors and i == 0:
                for j, pc in enumerate(point_colors):
                    pt = ser.points[j]
                    pt.format.fill.solid()
                    pt.format.fill.fore_color.rgb = pc
        ch.value_axis.has_major_gridlines = False
        ch.value_axis.tick_labels.font.size = Pt(9)
        ch.category_axis.tick_labels.font.size = Pt(10)
        return ch

    def table(self, s, df: pd.DataFrame, x=Inches(0.5), y=Inches(1.8), w=Inches(12.3), size=11, max_rows=12):
        df = df.head(max_rows)
        rows, cols = len(df) + 1, len(df.columns)
        tb = s.shapes.add_table(rows, cols, x, y, w, Inches(0.35) * rows).table
        for j, c in enumerate(df.columns):
            cell = tb.cell(0, j)
            cell.text = str(c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY
            f = cell.text_frame.paragraphs[0].font
            f.size, f.bold, f.color.rgb = Pt(size), True, RGBColor(0xFF, 0xFF, 0xFF)
        for i, row in enumerate(df.itertuples(index=False), 1):
            for j, v in enumerate(row):
                cell = tb.cell(i, j)
                cell.text = clean(v, df.columns[j])
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor(0xF3, 0xF5, 0xF8) if i % 2 else RGBColor(0xFF, 0xFF, 0xFF)
                f = cell.text_frame.paragraphs[0].font
                f.size, f.color.rgb = Pt(size), INK

    def save(self) -> bytes:
        b = io.BytesIO()
        self.p.save(b)
        return b.getvalue()


# --------------------------------------------------------------------------------------------------
def build(m: pd.DataFrame, company: str, period: str, source: str, draft: bool = True) -> bytes:
    k = kpi.kpis(m)
    d = Deck(company, period, source.replace("Source: ", "Source: "), draft)
    nd = f"n = {k['decided']:,} decided bids ({k['bids']:,} submitted)"
    L = m[m["lost"]]

    # 1 Executive opening
    title = (f"{company} won {k['won']:,} of {k['decided']:,} decided bids ({pct(k['win_rate'])}) "
             f"and {money(k['awarded_value'])} in confirmed award value") if k["decided"] else f"{company}: no decided bids in this period"
    s = d.slide(title, insights.narrative(m, k)[1] if len(insights.narrative(m, k)) > 1 else "", nd,
                "Open with the headline. Win rate uses decided bids only (won + lost). Awarded value counts only wins "
                "with a unique award ID, so it can be lower than the submitted value of won bids "
                f"({money(k['won_submitted_value'])}).", 1.5)
    d.kpis(s, [("Bids submitted", num(k["bids"]), None), ("Wins", num(k["won"]), C["won"]),
               ("Losses", num(k["lost"]), C["lost"]), (f"Win rate ({k['won']:,} of {k['decided']:,} decided)", pct(k["win_rate"]), None)])
    d.kpis(s, [("Dollar value bid", money(k["bid_value"]), None), ("Awarded value", money(k["awarded_value"]), C["won"]),
               ("Pending", num(k["pending"]), None), ("Cancelled", num(k["cancelled"]), None)], y=Inches(3.4))
    d.bullets(s, insights.narrative(m, k)[:1] + [f"Lost bids represent {money(k['lost_submitted_value'])} in submitted value "
                                                  "(not guaranteed lost revenue)."], y=Inches(5.0), h=Inches(1.8), size=14)

    # 2 Company performance
    mo = kpi.monthly(m)
    best = mo.sort_values("Won", ascending=False).iloc[0] if len(mo) and mo["Won"].max() > 0 else None
    t2 = (f"Most wins came in {best['month']:%B %Y} ({int(best['Won'])} wins)" if best is not None
          else "No monthly wins recorded in this period")
    s = d.slide(t2, f"Monthly wins vs losses; overall win rate {pct(k['win_rate'])}.", nd,
                "Wins and losses are dated by our bid date. Months with few decided bids swing widely: avoid over-reading "
                "single months. Pending bids are not shown.", 1.5)
    if len(mo):
        d.bar(s, mo["month"].dt.strftime("%b %Y"), {"Won": mo["Won"], "Lost": mo["Lost"]}, horizontal=False, stacked=True,
              colors=[C["won"], C["lost"]])

    # 3 Where we win
    ng = kpi.group(m[m["decided"]], "naics", min_decided=1, drop_unknown=True).sort_values(["Won", "Win rate"], ascending=False)
    ng = ng[ng["Won"] > 0].head(8)
    t3 = (f"NAICS {ng.iloc[0]['naics']} produced the most wins ({int(ng.iloc[0]['Won'])} of {int(ng.iloc[0]['Decided'])} decided)"
          if len(ng) else "Not enough wins to rank markets")
    s = d.slide(t3, "Wins by NAICS (left) and by agency (right); label = number of wins.", nd,
                "Markets ranked by number of wins. Rates on small samples (<5 decided) are shown in the appendix only.", 1.5)
    if len(ng):
        d.bar(s, ng["naics"], {"Wins": ng["Won"]}, w=Inches(6), colors=[C["won"]])
    ag = kpi.group(m[m["decided"]], "agency", drop_unknown=True).sort_values("Won", ascending=False)
    ag = ag[ag["Won"] > 0].head(8)
    if len(ag):
        d.bar(s, ag["agency"], {"Wins": ag["Won"]}, x=Inches(6.8), w=Inches(6), colors=[C["won"]])

    # 4 Why we win
    wf = insights.winning_formula(m)
    wt = kpi.theme_table(m, "win_theme", "won")
    t4 = (f"Why we win: '{wt.iloc[0]['win_theme']}' explains {int(wt.iloc[0]['Bids'])} of {k['won']} wins "
          f"({pct(wt.iloc[0]['% of bids'])})" if len(wt) else "No wins in this period")
    s = d.slide(t4, "Reason for every win (left); segments where we win most often (right).", f"n = {k['won']:,} won bids",
                "Each win gets one reason from the data, in this order: only offer received; supplied the brand the agency "
                "named; low competition (2-3 offers); repeat customer office; sharp price; lowest price in a crowded field; "
                "otherwise lowest acceptable / best value. Segments on the right need 5+ decided bids and 5+ points above "
                "the company win rate (correlation, not proof).", 2)
    if len(wt):
        d.bar(s, wt["win_theme"].head(8), {"Wins": wt["Bids"].head(8)}, w=Inches(6.3), colors=[C["won"]], legend=False)
    d.bullets(s, [_short(f["text"], 140) for f in wf[:5]] or ["No segment met the minimum sample and difference thresholds."],
              x=Inches(7.0), w=Inches(5.8), size=13)

    # 5 Why we lose
    lt = kpi.loss_table(m, "loss_code")
    conf = k["confirmed_losses"]
    _lt = kpi.theme_table(m, "loss_theme", "lost")
    t5 = (f"Why we lose: '{_lt.iloc[0]['loss_theme']}' on {int(_lt.iloc[0]['Bids'])} of {k['lost']} losses; "
          f"{lt.iloc[0]['loss_code']} is the top category ({pct(lt.iloc[0]['% of losses'])})" if len(lt) and len(_lt)
          else "No losses in this period")
    s = d.slide(t5, f"All {conf} loss reasons confirmed from our data · strong evidence {k['likely_losses']} · "
                    f"moderate evidence {k['possible_losses']}",
                f"n = {k['lost']:,} lost bids",
"Every reason is confirmed from our data. STRONG evidence = direct signal (price gap, regular supplier, supplier cost above award, single offer counted). MODERATE = best fit when prices cannot be compared or we were cheaper.", 2)
    lth = kpi.theme_table(m, "loss_theme", "lost")
    if len(lth):
        d.bar(s, lth["loss_theme"].head(10), {"Losses": lth["Bids"].head(10)}, w=Inches(7.5), colors=[C["lost"]], legend=False)
    if len(lt):
        d.table(s, lt[["loss_code", "Losses", "Strong evidence", "Moderate evidence"]].rename(
            columns={"loss_code": "Reason"}), x=Inches(8.3), w=Inches(4.5), size=10)

    # 5b What drives wins and losses (bid factors)
    ft = kpi.factor_table(m)
    ft5 = ft[ft["Decided"] >= 5].sort_values("Win rate", ascending=False)
    t5b = (f"'{ft5.iloc[0]['Factor']}' wins {pct(ft5.iloc[0]['Win rate'])}; '{ft5.iloc[-1]['Factor']}' only "
           f"{pct(ft5.iloc[-1]['Win rate'])}" if len(ft5) > 1 else "What drives wins and losses")
    s = d.slide(_short(t5b, 120), f"Win rate when each factor is present (company {pct(k['win_rate'])}); 5+ decided bids.", nd,
                "Factors are facts about the buy: offers received, brand-name buy, agency brand preference, set-aside, "
                "simplified acquisition, repeat customer, winner is office's regular supplier, price position. A bid can "
                "carry several factors.", 2)
    if len(ft5):
        top = ft5.head(12)
        d.bar(s, top["Factor"], {"Won": top["Won"], "Lost": top["Lost"]}, w=Inches(7.3), stacked=True,
              colors=[C["won"], C["lost"]])
        d.table(s, pd.DataFrame({"Factor": top["Factor"].map(lambda t: _short(t, 40)), "Win rate": [rate(a, b) for a, b in zip(top["Won"], top["Decided"])]}), x=Inches(8.0), w=Inches(4.8), size=9, max_rows=12)

    # 6 Pricing competitiveness
    pt = kpi.price_position_table(m)
    nh = int(pt.loc[pt["Category"].eq("Our price was higher"), "Lost bids"].sum())
    miss = pt[~pt["Category"].isin(kpi.PRICE_CATS[:3])]
    s = d.slide(f"We were priced higher on {nh} of {k['lost']} losses; {int(miss['Lost bids'].sum())} cannot be compared",
                ("Not comparable because: " + ", ".join(f"{c.lower()} ({int(n)})" for c, n in zip(miss["Category"], miss["Lost bids"])))
                if len(miss) else f"Median gap on higher-priced losses: {pct(k['median_gap'], 1)}.", f"n = {k['lost']:,} lost bids",
                "Comparable = single awardee, no scope or financial conflict, both prices known. The other groups say which "
                "price is missing (ours on the bid sheet, or the winner's in the award data).", 1.5)
    pc = {"Our price was higher": C["lost"], "Prices were equal": C["near"], "Our price was lower": C["purple"]}
    d.bar(s, pt["Category"], {"Lost bids": pt["Lost bids"]}, w=Inches(6.5), legend=False,
          point_colors=[pc.get(c, C["gray"]) for c in pt["Category"]])
    gb = kpi.gap_bands(m)
    d.bar(s, gb["Gap band"], {"Higher-priced losses": gb["Lost bids"]}, x=Inches(7.2), w=Inches(5.6), colors=[C["lost"]])

    # 6b Beyond price: higher-priced losses and near misses
    hi_mask = m["price_position"].eq("HIGHER") & ~m["near_miss"]
    t_hi, t_nm = kpi.other_reason_table(m, hi_mask), kpi.other_reason_table(m, m["near_miss"])
    Lh = L[L["price_position"].eq("HIGHER")]
    fx = Lh["price_fix"].str.split(":").str[0].value_counts()
    mk, so = int(fx.get("Markup issue", 0)), int(fx.get("Sourcing issue", 0))
    s = d.slide(f"Beyond price: {mk} higher-priced losses were winnable with a smaller markup, {so} needed a cheaper supplier",
                "Other reasons on losses where we were 5%+ higher (left) and on near misses under 5% (right).",
                f"n = {len(Lh):,} higher-priced losses ({int(m['near_miss'].sum())} near misses)",
                "Markup issue = a price at the winning amount still covers our supplier cost. Sourcing issue = our supplier "
                "cost alone was at or above the award. Other reasons come from the data: winner's awards at the office, "
                "brand-name notice, set-aside, contract over $250K (best value), amendment, response window, offers.", 2)
    if len(t_hi):
        d.bar(s, t_hi["Reason"].head(8), {"Lost bids": t_hi["Lost bids"].head(8)}, w=Inches(6.0), colors=[C["lost"]], legend=False)
    if len(t_nm):
        d.bar(s, t_nm["Reason"].head(8), {"Near misses": t_nm["Lost bids"].head(8)}, x=Inches(6.8), w=Inches(6.0),
              colors=[C["near"]], legend=False)

    # 7 Lower-priced losses
    lp = L[L["lower_priced_loss"]]
    t_lp = kpi.other_reason_table(m, m["lower_priced_loss"])
    s = d.slide(f"{len(lp)} losses where our price was LOWER: non-price factors decided them" if len(lp) else
                "No lower-priced losses in this period",
                "Non-price factors: technical acceptability, brand/OEM authorization, incumbency or delivery (see reasons).",
                f"n = {k['comparable_losses']:,} comparable-price losses",
                "Reasons are confirmed from our data. A CO debrief can add detail.", 1.5)
    if len(lp):
        tl = lp["loss_theme"].value_counts().head(8)
        d.bar(s, tl.index, {"Lower-priced losses": tl.values}, w=Inches(6.5), colors=[C["purple"]], legend=False)
        d.bullets(s, [f"Total submitted value: {money(lp['our_price'].sum(min_count=1))}",
                      f"Average price advantage: {pct(-lp['price_gap_pct'].mean(), 1)}",
                      f"Reasons confirmed from data: {len(lp)} of {len(lp)}"] +
                  [f"{r} on {int(n)}" for r, n in zip(t_lp["Reason"].head(3), t_lp["Lost bids"].head(3))] +
                  ["Action: request debrief within 7 days of each award"], x=Inches(7.3), w=Inches(5.5), size=13)

    # 8 Near misses
    sc = kpi.scenario(m)
    s = d.slide(f"{k['near_misses']} losses were within 5% of the winner ({money(k['near_miss_value'])} submitted)",
                "Hypothetical: bids a price cut of x% would have matched (not guaranteed wins).",
                f"n = {k['comparable_losses']:,} comparable-price losses",
                "The scenario only counts losses where the winning price is known and comparable. A lower price would "
                "not necessarily have won (other factors), and margins at those prices are shown in the dashboard.", 1.5)
    d.bar(s, sc["Price cut"], {"Gaps closed": sc["Gaps closed"]}, horizontal=False, w=Inches(7), colors=[C["near"]])
    nb = m[m["near_miss"]]["price_gap_pct"]
    bands = pd.cut(nb, [0, 1, 2, 3, 4, 5], right=False, labels=M.NEAR_BANDS).value_counts().reindex(M.NEAR_BANDS).fillna(0)
    d.bar(s, bands.index, {"Near misses": bands.values}, x=Inches(7.8), w=Inches(5), horizontal=False, colors=[C["near"]])

    # 9 NAICS performance
    cl = insights.classify_naics(m)
    elig = cl[cl["Class"].ne("INSUFFICIENT DATA")] if len(cl) else cl
    s = d.slide((f"NAICS {elig.sort_values('Win rate', ascending=False).iloc[0]['naics']} is our strongest market; "
                 f"{elig.sort_values('Win rate').iloc[0]['naics']} our weakest" if len(elig) >= 2 else
                 "Too few decided bids per NAICS to compare markets"),
                "Win rate by NAICS (5+ decided bids), with the main loss reason.",
                f"n = {int(elig['Decided'].sum()) if len(elig) else 0} decided bids in {len(elig)} NAICS",
                "Classification thresholds are configurable on the NAICS page. A 100% win rate on one bid is never "
                "treated as a proven market.", 1.5)
    if len(elig):
        e = elig.sort_values("Win rate", ascending=False).head(10)
        d.bar(s, [f"{a} ({int(b)})" for a, b in zip(e["naics"], e["Decided"])], {"Win rate %": e["Win rate"]},
              w=Inches(7), fmt='0.0"%"', point_colors=[{"PRIORITIZE": C["won"], "GROW": C["blue"], "IMPROVE": C["near"],
                                                        "SELECTIVE BIDDING": C["lost"]}.get(c, C["gray"]) for c in e["Class"]])
        d.table(s, e[["naics", "Class", "Main loss reason"]].rename(columns={"naics": "NAICS"}), x=Inches(7.8),
                w=Inches(5), size=10, max_rows=10)

    # 10 Most competitive
    dec = m[m["decided"] & m["offers_received"].notna()]
    hi = dec.sort_values("offers_received", ascending=False).head(10)
    s = d.slide((f"Our most crowded bids drew up to {int(hi['offers_received'].max())} offers; "
                 f"we won {int(hi['won'].sum())} of the top {len(hi)}" if len(hi) else "Offer counts not available"),
                "Highest offers received, with set-aside, value band and outcome.", f"n = {len(dec):,} decided bids with offer counts",
                "Offer counts come from USAspending (number of offers received). Definitions differ across agencies.", 1.5)
    if len(hi):
        d.table(s, pd.DataFrame({"Solicitation": hi["sol_no"], "Offers": hi["offers_received"].astype(int),
                                 "Result": hi["status"], "Set-aside": hi["set_aside"].str[:25], "Value": hi["value_band"],
                                 "Agency": hi["agency"].str[:28], "Gap %": [("We won" if r["won"] else gap_text(r)) if r["decided"] else "Pending" for _, r in hi.iterrows()]}),
                size=10, max_rows=10)

    # 11 Low competition / single offer
    cg = kpi.ordered(kpi.group(m[m["decided"]], "offer_band"), "offer_band", M.OFFER_BANDS + ["Unknown"])
    cg = cg[cg["Decided"] > 0]
    s = d.slide((f"Single-offer bids: {k['single_offer_won']} wins of {k['single_offer_bids']} "
                 f"({pct(k['single_offer_win_rate'])}) vs {pct(k['win_rate'])} overall"),
                "Win rate by number of offers received.", nd,
                "Single-offer losses are flagged for review (possible data inconsistency, ineligible submission, or a "
                "different offer-count definition). Historical offer counts may not repeat.", 1.5)
    if len(cg):
        d.bar(s, cg["offer_band"], {"Win rate %": cg["Win rate"]}, horizontal=False, fmt='0.0"%"', colors=[C["blue"]])

    # 12 Competitors
    co = kpi.competitors(m)
    s = d.slide((f"{co.iloc[0]['Competitor']} beat us {int(co.iloc[0]['Wins against us'])} times"
                 if len(co) else "No competitor wins recorded"),
                "Top 10 companies winning bids we lost (names normalized).", f"n = {k['lost']:,} lost bids",
                "Counts only bids we lost where the winner is known. We do not assume competitors bid on solicitations we won.", 1.5)
    if len(co):
        d.bar(s, co["Competitor"], {"Wins against us": co["Wins against us"]}, w=Inches(7.5), colors=[C["purple"]])
        d.table(s, pd.DataFrame({"Competitor": co["Competitor"].str[:24],
                                 "Avg gap": co["Avg gap % (our price vs theirs)"].map(lambda v: pct(v, 1, "—")),
                                 "Near misses": co["Near misses"]}), x=Inches(8.3), w=Inches(4.5), size=10, max_rows=10)

    # 13 Agency / set-aside
    ag = kpi.group(m[m["decided"]], "agency", min_decided=5, drop_unknown=True).sort_values("Win rate", ascending=False)
    sa = kpi.group(m[m["decided"]], "set_aside", min_decided=5).sort_values("Win rate", ascending=False)
    s = d.slide((f"{ag.iloc[0]['agency']} is our best agency at {pct(ag.iloc[0]['Win rate'])} win rate"
                 if len(ag) else "Too few decided bids per agency to compare"),
                "Agencies and set-asides with 5+ decided bids.", nd, "Agency = top-level department from SAM.gov.", 1.5)
    if len(ag):
        d.bar(s, ag["agency"].head(8), {"Win rate %": ag["Win rate"].head(8)}, w=Inches(6.3), fmt='0.0"%"')
    if len(sa):
        d.bar(s, sa["set_aside"].head(8), {"Win rate %": sa["Win rate"].head(8)}, x=Inches(7), w=Inches(5.8), fmt='0.0"%"')

    # 14 Bidder leaderboard
    bt = kpi.bidders(m)
    el = bt[bt["Eligible"]] if len(bt) else bt
    s = d.slide((f"{len(el)} bidders have {kpi.MIN_DECIDED}+ decided bids; "
                 f"{el.sort_values('Won', ascending=False).iloc[0]['Bidder']} has the most wins" if len(el) else
                 f"No bidder has {kpi.MIN_DECIDED}+ decided bids yet"),
                f"Ranked bidders only (≥{kpi.MIN_DECIDED} decided bids). Weighted company win rate {pct(k['win_rate'])}.",
                f"n = {int(el['Decided'].sum()) if len(el) else 0} decided bids by ranked bidders",
                "Counts and rates are both shown so high-volume bidders are not penalized. No composite score is used.", 1.5)
    if len(el):
        e = el.sort_values("Won", ascending=False)
        d.table(s, pd.DataFrame({"Bidder": e["Bidder"], "Bids": e["Bids"], "Wins": e["Won"],
                                 "Win rate": [rate(a, b) for a, b in zip(e["Won"], e["Decided"])],
                                 "Awarded value": e["Awarded value"].map(money), "Near misses": e["Near misses"]}),
                size=11, max_rows=12)

    # 15 Losses by bidder
    s = d.slide("Loss reasons by bidder (team view, no individual feedback)", "Stacked by primary loss reason.",
                f"n = {int(el['Lost'].sum()) if len(el) else 0} losses by ranked bidders",
                "Aggregate view only. Individual scorecards are distributed privately.", 1.5)
    if len(el):
        e = el.sort_values("Lost", ascending=False)
        codes = [c for c in M.LOSS_CODES if f"{c} losses" in e and e[f"{c} losses"].sum() > 0]
        if codes:
            d.bar(s, e["Bidder"], {c: e[f"{c} losses"] for c in codes}, stacked=True,
                  colors=[LOSS_RGB[c] for c in codes], fmt='#,##0;;')

    # 16 Closest lost opportunities
    nm = m[m["lost"] & m["price_comparable"] & m["price_gap_pct"].ge(0)].sort_values("price_gap_pct").head(10)
    s = d.slide((f"Our 10 closest losses were within {pct(nm['price_gap_pct'].max(), 1)} of the winner" if len(nm)
                 else "No comparable non-negative price gaps"),
                "Ten smallest comparable non-negative gaps: bidder, our price vs winning price.",
                f"n = {k['comparable_losses']:,} comparable-price losses",
                "Use these as concrete examples in the pricing review; check scope and quantity before blaming price.", 2)
    if len(nm):
        labels = [f"{a} · {b or 'Unattributed'} · {money(c)} vs {money(e)}" for a, b, c, e in
                  zip(nm["sol_no"], nm["bidder"], nm["our_price"], nm["award_total"])]
        d.bar(s, labels, {"Gap %": nm["price_gap_pct"]}, fmt='0.0"%"', colors=[C["near"]], legend=False)

    # 17 Mistakes and recommendations
    mk = insights.mistakes(m)
    rc = insights.company_recommendations(m)
    s = d.slide((f"Most common issue: {mk.iloc[0]['Issue'].lower()} ({int(mk.iloc[0]['Bids'])} bids)" if len(mk)
                 else "No recurring documented issues"),
                "Three most common issues and five prioritized recommendations tied to metrics.", nd,
                "Issues marked 'Observed' come from data, not from documented debriefs.", 2)
    d.bullets(s, [f"{r['Issue']}: {int(r['Bids'])} ({r['Evidence']})" for _, r in mk.head(3).iterrows()],
              w=Inches(5.5), size=13)
    d.bullets(s, [f"[{r['Priority']}] {r['Corrective action']} — {r['Supporting KPI']}: {r['Current']}"
                  for _, r in rc.head(5).iterrows()], x=Inches(6.3), w=Inches(6.6), size=12)

    # 18 Action plan
    rm = insights.roadmap(rc)
    s = d.slide("Next season: score every bid, log data at submission, review wins and losses monthly",
                "Responsibilities, targets and follow-up.", nd,
                "Close with owners and dates. The bid/no-bid scorecard is a management decision rule, not a probability.", 2)
    plan = ["Bid/no-bid scorecard before every bid (NAICS, price, suppliers, competition, compliance).",
            "Log at submission: bidder and team lead.",
            "Monthly win/loss review: near misses, lower-priced losses, loss-reason codes with evidence."]
    for h_, items in rm.items():
        plan += [f"{h_}: {it}" for it in items[:2]]
    d.bullets(s, plan, size=13)

    # Appendix
    s = d.slide("Appendix — definitions and data quality (not part of the timed presentation)", "", nd,
                "Reference only.", 0)
    from award_intel import quality
    q = quality.checks(m)
    d.table(s, pd.DataFrame({"Field": q["Field"], "In scope": q["Records in scope"], "Missing": q["Missing"],
                             "Complete": q["Complete %"].map(lambda v: pct(v))}), size=9, max_rows=14)
    return d.save()


def _short(t: str, n: int) -> str:
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " …"


# --------------------------------------------------------------------------------------------------
# Agent deck: one overview slide, then at most TWO slides per agent
# --------------------------------------------------------------------------------------------------
def build_agents(m: pd.DataFrame, company: str, period: str, source: str, draft: bool = True) -> bytes:
    from award_intel import insights
    k = kpi.kpis(m)
    bt = kpi.bidders(m)
    d = Deck(company, period, source, draft)
    team = kpi.team_benchmark(bt) if len(bt) else {}
    active = bt[bt["Decided"] > 0].sort_values("Bids", ascending=False) if len(bt) else bt
    # contents only: no team or company numbers in the individual deck
    s = d.slide(f"{company} agent performance: one section per agent",
                "Each agent gets two slides: (1) results and what to keep doing, (2) why and where they lost and what to "
                "change. Every number is that agent's own.",
                f"{len(active)} agents", "Show each agent only their own two slides (about 2 minutes per agent).", 0.5)
    names = list(active["Bidder"]) if len(active) else []
    half = (len(names) + 1) // 2
    d.bullets(s, names[:half] or ["No agent has a decided bid in this period."], w=Inches(6), size=14)
    if names[half:]:
        d.bullets(s, names[half:], x=Inches(6.8), w=Inches(6), size=14)
    for _, me in active.iterrows():
        name = me["Bidder"]
        x = m[m["bidder"].eq(name)]
        fb = insights.bidder_feedback(m, name, bt)
        small = "" if me["Eligible"] else f"  (small sample: {int(me['Decided'])} decided bids)"
        nd = f"n = {int(me['Decided'])} decided bids ({int(me['Bids'])} submitted) by {name}"
        # ---- slide A: results ----
        title = f"{name}: {int(me['Won'])} wins of {int(me['Decided'])} decided bids ({pct(me['Win rate'])})"
        wt = x[x["won"]]["win_theme"].value_counts().head(3)
        why_win = ("Why they win: " + "; ".join(f"{t} ({n})" for t, n in wt.items())) if len(wt) else "No wins yet"
        s = d.slide(title, _short(why_win, 150) + small, nd,
                    f"Results for {name}: their own bids only. Win rate = wins / (wins + losses).", 1)
        d.kpis(s, [("Bids", num(me["Bids"]), None), ("Wins", num(me["Won"]), C["won"]), ("Losses", num(me["Lost"]), C["lost"]),
                   (f"Win rate ({int(me['Won'])} of {int(me['Decided'])} decided)", pct(me["Win rate"]), None), ("Awarded value", money(me["Awarded value"]), C["won"]),
                   ("Near misses", num(me["Near misses"]), C["near"])])
        g = kpi.group(x[x["decided"]], "naics", drop_unknown=True).sort_values("Decided", ascending=False).head(6)
        if len(g):
            d.bar(s, [f"NAICS {a}" for a in g["naics"]], {"Won": g["Won"], "Lost": g["Lost"]}, y=Inches(3.5), w=Inches(6.6),
                  h=Inches(3.6), stacked=True, colors=[C["won"], C["lost"]])
        keep = insights.agent_keep_doing(m, name, max_items=5)
        vs = [f"Won and lost by NAICS ({int(me['Bids'])} bids, {int(me['Bids'] - me['Decided'])} not decided yet)"]
        d.text(s, "KEEP DOING (your strengths, from our data)", Inches(7.4), Inches(3.3), Inches(5.5), Inches(0.3), 12, True, C["won"])
        d.bullets(s, [_short(t, 170) for t in keep] or ["Not enough wins yet to show a pattern: see slide 2 for what to change."],
                  x=Inches(7.4), y=Inches(3.6), w=Inches(5.5), h=Inches(3.3), size=11)
        if vs:
            d.text(s, vs[0], Inches(0.5), Inches(3.15), Inches(6.5), Inches(0.3), 11, False, MUTED)
        # ---- slide B: why lost + actions (only if there are losses) ----
        L = x[x["lost"]]
        if not len(L):
            continue
        lc = L["loss_theme"].value_counts().head(5)
        ot = kpi.other_reason_table(x)
        beyond = (f"Beyond price: {ot.iloc[0]['Reason']} on {int(ot.iloc[0]['Lost bids'])} of {len(L)} losses"
                  if len(ot) else "Why, where and what to change")
        detail = "\n".join(f"- {r.sol_no} | {r.agency} | ours {money(r.our_price)} vs {money(r.award_total)} | "
                            f"{r.loss_reason} | Other: {r.other_loss_reasons or 'none'}"
                            for r in L.sort_values("our_price", ascending=False).head(25).itertuples())
        s = d.slide(_short(f"Why {name} lost: {lc.index[0]} on {int(lc.iloc[0])} of {len(L)} losses", 110), beyond + small,
                    f"n = {len(L)} lost bids by {name}",
                    "Left: why and where this agent lost. Right: the actions, ranked by how many losses each addresses. "
                    "Reasons are confirmed from our data. "
                    "Lost bids (largest first):\n" + detail, 1.5)
        d.text(s, "WHY YOU LOST", Inches(0.5), Inches(1.65), Inches(5.6), Inches(0.3), 12, True, C["lost"])
        d.bar(s, [_short(t, 40) for t in lc.index], {"Losses": lc.values}, y=Inches(1.95), w=Inches(5.6), h=Inches(2.2),
              colors=[C["lost"]], legend=False)
        where = insights.agent_where_lost(m, name)
        other = [f"{r} ({int(n)} losses)" for r, n in zip(ot["Reason"].head(2), ot["Lost bids"].head(2))]
        nm = L[L["near_miss"]].sort_values("price_gap_pct").head(1)
        closest = ([f"Closest loss: {nm.iloc[0]['sol_no']}, {nm.iloc[0]['price_gap_pct']:.1f}% above "
                    f"{_short(str(nm.iloc[0]['winning_company']), 30)}"] if len(nm) else [])
        d.text(s, "WHERE YOU LOST", Inches(0.5), Inches(4.25), Inches(5.6), Inches(0.3), 12, True, C["lost"])
        d.bullets(s, [_short(t, 95) for t in where + [f"Also: {o}" for o in other] + closest],
                  y=Inches(4.55), w=Inches(5.6), h=Inches(2.4), size=11)
        recs = insights.agent_recommendations(m, name, include_keep=False)
        d.text(s, "WHAT TO CHANGE", Inches(6.4), Inches(1.65), Inches(6.5), Inches(0.3), 12, True, C["won"])
        d.bullets(s, [f"{i}. {_short(t, 200)}" for i, t in enumerate(recs, 1)] +
                  ([f"Target next period: win rate from {pct(me['Win rate'])} to {pct(min(100, me['Win rate'] + 5))}; "
                    f"turn {int(me['Near misses'])} near misses into wins"] if pd.notna(me["Win rate"]) else []),
                  x=Inches(6.4), y=Inches(1.95), w=Inches(6.5), h=Inches(5), size=11)
    return d.save()


def team_leads(m: pd.DataFrame) -> list[str]:
    """Team leads with at least one bid (from the bid sheet 'approved by' column or the fill-in)."""
    t = m["team_lead"].astype(str)
    return sorted(t[t.ne("") & t.ne("Unknown")].unique())


def build_team(m: pd.DataFrame, lead: str | None, company: str, period: str, source: str, draft: bool = True) -> bytes:
    """Team lead deck (7 slides): results, agents side by side, why and where the team lost, what to keep doing,
    the team lead's actions and the bids to review this week. lead=None = all bids (no team leads recorded)."""
    from award_intel import insights
    x = m if lead is None else m[m["team_lead"].eq(lead)]
    team = f"Team {lead}" if lead else f"{company} (all agents)"
    k = kpi.kpis(x)
    d = Deck(company, period, source, draft)
    nd = f"n = {k['decided']:,} decided bids ({k['bids']:,} submitted) by {team}"
    L = x[x["lost"]]
    bt = kpi.bidders(x)
    active = bt[bt["Bids"] > 0].sort_values("Bids", ascending=False) if len(bt) else bt

    # 1 Team results
    s = d.slide(f"{team}: {k['won']:,} wins of {k['decided']:,} decided bids ({pct(k['win_rate'])}), "
                f"{money(k['awarded_value'])} awarded",
                f"{len(active)} agents · {k['near_misses']} near misses · {k['pending']} bids still pending", nd,
                "Team results for the period. Win rate = wins / (wins + losses). Awarded value counts each award once.", 1.5)
    d.kpis(s, [("Bids", num(k["bids"]), None), ("Wins", num(k["won"]), C["won"]), ("Losses", num(k["lost"]), C["lost"]),
               (f"Win rate ({k['won']:,} of {k['decided']:,} decided)", pct(k["win_rate"]), None), ("Awarded value", money(k["awarded_value"]), C["won"]),
               ("Near misses", num(k["near_misses"]), C["near"])])
    mo = kpi.monthly(x)
    if len(mo):
        d.bar(s, mo["month"].dt.strftime("%b %Y"), {"Won": mo["Won"], "Lost": mo["Lost"]}, y=Inches(3.3), h=Inches(3.6),
              horizontal=False, stacked=True, colors=[C["won"], C["lost"]])

    # 2 Agents side by side
    rows = []
    for _, me in active.iterrows():
        a = x[x["bidder"].eq(me["Bidder"])]
        la = a[a["lost"]]
        rows.append({"Agent": me["Bidder"], "Bids": int(me["Bids"]), "Wins": int(me["Won"]), "Losses": int(me["Lost"]),
                     "Win rate": rate(me["Won"], me["Decided"]), "Near misses": int(me["Near misses"]),
                     "Awarded": money(me["Awarded value"]),
                     "Main loss reason": _short(la["loss_theme"].value_counts().index[0], 32) if len(la) else "-"})
    best = active.dropna(subset=["Win rate"]).sort_values("Win rate", ascending=False) if len(active) else active
    t2 = (f"{best.iloc[0]['Bidder']} leads the team at {pct(best.iloc[0]['Win rate'])}; "
          f"{best.iloc[-1]['Bidder']} is at {pct(best.iloc[-1]['Win rate'])}" if len(best) > 1 else f"{team}: agents")
    s = d.slide(t2, "Each agent's results and main loss reason. Small samples (<5 decided) swing widely.", nd,
                "Use this table to decide who needs coaching on what. Main loss reason = most common loss theme.", 2)
    if rows:
        d.table(s, pd.DataFrame(rows), size=10, max_rows=8)
        ch = active.head(8)
        d.bar(s, ch["Bidder"], {"Won": ch["Won"], "Lost": ch["Lost"]}, y=Inches(1.8 + 0.35 * (min(len(rows), 8) + 1) + 0.2),
              h=Inches(max(1.8, 6.4 - (1.8 + 0.35 * (min(len(rows), 8) + 1) + 0.2))), stacked=True, colors=[C["won"], C["lost"]])
    unn = int(x["bidder"].eq("").sum())
    if unn:
        d.text(s, f"{unn} bids have no agent name.", Inches(0.5), Inches(6.6), Inches(12), Inches(0.3), 11, False, MUTED)

    # 3 Why the team lost
    lth = kpi.theme_table(x, "loss_theme", "lost")
    Lh = L[L["price_position"].eq("HIGHER")]
    fx = Lh["price_fix"].str.split(":").str[0].value_counts()
    ot = kpi.other_reason_table(x)
    s = d.slide((f"Why {team} lost: '{lth.iloc[0]['loss_theme']}' on {int(lth.iloc[0]['Bids'])} of {len(L)} losses"
                 if len(lth) else f"{team}: no losses in this period"),
                "Main reason per loss (left); other reasons beyond price (right).", f"n = {len(L):,} lost bids",
"Every reason is confirmed from our data. STRONG evidence = direct signal (price gap, regular supplier, supplier cost above award, single offer counted). MODERATE = best fit when prices cannot be compared or we were cheaper.", 2)
    if len(lth):
        d.bar(s, [_short(t, 40) for t in lth["loss_theme"].head(8)], {"Losses": lth["Bids"].head(8)}, w=Inches(6.3),
              colors=[C["lost"]], legend=False)
    items = []
    if len(Lh):
        items.append(f"Higher-priced losses: {len(Lh)}. {int(fx.get('Markup issue', 0))} winnable with a smaller markup, "
                     f"{int(fx.get('Sourcing issue', 0))} needed a cheaper supplier.")
    items += [f"{r}: {int(n)} losses ({pct(p)})" for r, n, p in
              zip(ot["Reason"].head(6), ot["Lost bids"].head(6), ot["% of these losses"].head(6))]
    d.text(s, "BEYOND PRICE", Inches(7.0), Inches(1.65), Inches(5.8), Inches(0.3), 12, True, C["lost"])
    d.bullets(s, items or ["No other reasons found."], x=Inches(7.0), y=Inches(1.95), w=Inches(5.8), size=12)

    # 4 Where the team lost
    dec = x[x["decided"]]
    gn = kpi.group(dec, "naics", drop_unknown=True).sort_values("Lost", ascending=False).head(6)
    ga = kpi.group(dec, "agency", drop_unknown=True).sort_values("Lost", ascending=False).head(6)
    comp = L[L["winning_company"].astype(str).ne("")].groupby("winning_company").agg(
        n=("bid_id", "size"), gap=("price_gap_pct", "median")).sort_values("n", ascending=False).head(4)
    s = d.slide((_short(f"Most losses: NAICS {gn.iloc[0]['naics']} ({int(gn.iloc[0]['Lost'])}) and {ga.iloc[0]['agency']} "
                        f"({int(ga.iloc[0]['Lost'])})", 110) if len(gn) and len(ga) else f"Where {team} lost"),
                "Won and lost by NAICS (left) and agency (right); competitors who beat the team most (bottom).", nd,
                "Look for markets with many losses and few wins: bid them only with a strong supplier price.", 2)
    if len(gn):
        d.bar(s, [f"NAICS {a}" for a in gn["naics"]], {"Won": gn["Won"], "Lost": gn["Lost"]}, w=Inches(6.1), h=Inches(3.6),
              stacked=True, colors=[C["won"], C["lost"]])
    if len(ga):
        d.bar(s, [_short(a, 30) for a in ga["agency"]], {"Won": ga["Won"], "Lost": ga["Lost"]}, x=Inches(6.8), w=Inches(6.1),
              h=Inches(3.6), stacked=True, colors=[C["won"], C["lost"]])
    if len(comp):
        d.bullets(s, ["Lost most to: " + "; ".join(
            f"{_short(str(c), 28)} ({int(r.n)}" + (f", median gap {r.gap:+.1f}%)" if pd.notna(r.gap) else ")")
            for c, r in comp.iterrows())], y=Inches(5.6), h=Inches(1), size=12)

    # 5 Keep doing
    keep = insights.agent_keep_doing(m, "", max_items=5, x=x, own="team")
    per = []
    for nm_ in active["Bidder"].head(10) if len(active) else []:
        kd = insights.agent_keep_doing(m, nm_, max_items=1)
        if kd:
            per.append(f"{nm_}: {_short(kd[0], 110)}")
    s = d.slide(f"What {team} should keep doing", "Team strengths (left) and each agent's top strength (right), from our data.",
                nd, "Start the meeting with what works. Every line is backed by the team's or agent's own record.", 1.5)
    d.text(s, "TEAM STRENGTHS", Inches(0.5), Inches(1.65), Inches(6), Inches(0.3), 12, True, C["won"])
    d.bullets(s, [_short(t, 170) for t in keep] or ["Not enough decided bids yet."], y=Inches(1.95), w=Inches(6), size=12)
    d.text(s, "EACH AGENT", Inches(6.8), Inches(1.65), Inches(6), Inches(0.3), 12, True, C["won"])
    d.bullets(s, per or ["-"], x=Inches(6.8), y=Inches(1.95), w=Inches(6.1), size=11)

    # 6 Team lead actions
    recs = insights.agent_recommendations(m, "", max_items=5, include_keep=False, x=x)
    coach, used = [], {t.split(":")[0] for t in recs[:1]}
    for nm_ in active["Bidder"].head(10) if len(active) else []:
        r = [t for t in insights.agent_recommendations(m, nm_, max_items=6, include_keep=False) if not t.startswith("No losses")]
        pick = next((t for t in r if t.split(":")[0] not in used), r[0] if r else "")
        if pick:
            used.add(pick.split(":")[0])
            coach.append(f"{nm_}: {_short(pick, 115)}")
    s = d.slide(f"What the team lead should change next period", "Team actions ranked by losses addressed (left); "
                "one coaching point per agent (right).", nd,
                "Agree an owner and a date for each action. Review progress at the next team meeting.", 2)
    d.text(s, "TEAM ACTIONS", Inches(0.5), Inches(1.65), Inches(6), Inches(0.3), 12, True, C["blue"])
    d.bullets(s, [f"{i}. {_short(t, 190)}" for i, t in enumerate(recs, 1)] or ["No losses: keep the current approach."],
              y=Inches(1.95), w=Inches(6), size=11)
    d.text(s, "COACHING PER AGENT", Inches(6.8), Inches(1.65), Inches(6), Inches(0.3), 12, True, C["blue"])
    d.bullets(s, coach or ["-"], x=Inches(6.8), y=Inches(1.95), w=Inches(6.1), size=11)

    # 7 Bids to review
    rv = L[L["near_miss"] | L["lower_priced_loss"] | L["loss_theme"].eq("Only 1 offer counted (our quote not counted)")]
    rv = rv.sort_values("our_price", ascending=False).head(12)
    s = d.slide(f"{len(rv)} lost bids to review with the agents" if len(rv) else "No lost bids need a special review",
                "Near misses, losses where we were cheaper, and quotes that were not counted: ask for a CO debrief.",
                f"n = {len(L):,} lost bids",
                "Go through each with the agent: confirm the reason, log CO feedback, and note the fix.", 2)
    if len(rv):
        d.table(s, pd.DataFrame({"Solicitation": rv["sol_no"].map(lambda t: _short(str(t), 22)),
                                 "Agent": rv["bidder"].replace("", "No agent on bid sheet"), "Agency": rv["agency"].map(lambda t: _short(str(t), 18)),
                                 "Ours": rv["our_price"].map(lambda v: money(v, "Not logged")),
                                 "Winner": rv["award_total"].map(lambda v: money(v, "Not published")),
                                 "Gap": [gap_text(r) for _, r in rv.iterrows()],
                                 "Why": rv["loss_theme"].map(lambda t: _short(str(t), 36))}), size=9, max_rows=12)
    return d.save()
