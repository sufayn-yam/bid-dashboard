"""Every lost bid gets a reason; rules fire on the right evidence."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_kpi import build, row  # noqa: E402


def r1(**kw):
    return build([row(**kw)]).iloc[0]


def test_every_loss_has_reason():
    from fixture import fake_bids
    from award_intel import companies, master as M
    import pandas as pd
    m = M.build(fake_bids(), companies.get("yam"), supplement=pd.DataFrame(columns=M.SUPPLEMENT_COLS))
    L = m[m["lost"]]
    assert L["loss_code"].ne("").all() and L["loss_reason"].ne("").all()
    assert L["loss_confidence"].eq("Confirmed").all() and L["evidence_strength"].isin(["Strong", "Moderate"]).all()


def test_single_offer_is_compliance():
    assert r1(offers_received=1, gross_sales=90.0, price_gap_pct=-10.0)["loss_code"] == "COMPLIANCE"


def test_supplier_cost_above_award_is_vendor():
    r = r1(gross_sales=130.0, cost=110.0, price_gap_pct=30.0)
    assert r["loss_code"] == "VENDOR" and r["evidence_strength"] == "Strong"


def test_regular_supplier_is_incumbent():
    r = r1(gross_sales=95.0, cost=80.0, price_gap_pct=-5.0, winner_office_awards=8)
    assert r["loss_code"] == "INCUMBENT"


def test_no_price_crowded_is_price_possible():
    r = r1(award_total=np.nan, price_gap_pct=np.nan, offers_received=9)
    assert (r["loss_code"], r["evidence_strength"]) == ("PRICE", "Moderate")


def test_restricted_set_aside():
    r = r1(gross_sales=95.0, cost=80.0, price_gap_pct=-5.0, set_aside="Service-Disabled Veteran-Owned Small Business (SDVOSB)")
    assert r["loss_code"] == "OUTSIDE JURISDICTION"


def _master():
    from fixture import fake_bids
    from award_intel import companies, master as M
    import pandas as pd
    return M.build(fake_bids(), companies.get("yam"), supplement=pd.DataFrame(columns=M.SUPPLEMENT_COLS))


def test_every_win_has_reason_and_factors():
    m = _master()
    W = m[m["won"]]
    assert len(W) and W["win_theme"].ne("").all() and W["win_reason"].ne("").all()
    assert m.loc[m["decided"], "bid_factors"].ne("").all()
    assert m.loc[m["lost"], "loss_theme"].ne("").all()


def test_higher_price_losses_have_price_fix_and_other_reasons():
    m = _master()
    hi = m[m["lost"] & m["price_position"].eq("HIGHER")]
    assert len(hi) and hi["price_fix"].ne("").all()
    nm = m[m["lost"] & m["near_miss"]]
    assert nm["other_loss_reasons"].str.contains("Near miss").all()


def test_factor_table_excludes_loss_only_tags():
    from award_intel import kpi
    ft = kpi.factor_table(_master())
    assert len(ft) and not ft["Factor"].isin(kpi.LOSS_ONLY_FACTORS).any()
    assert (ft["Won"] + ft["Lost"] == ft["Decided"]).all()


def test_agent_recommendations_and_where():
    from award_intel import insights
    m = _master()
    name = m.loc[m["lost"], "bidder"].value_counts().index[0]
    recs = insights.agent_recommendations(m, name)
    assert 1 <= len(recs) <= 6 and all(isinstance(t, str) and t for t in recs)
    assert insights.agent_where_lost(m, name)


def test_agent_keep_doing():
    from award_intel import insights
    m = _master()
    name = m.loc[m["won"], "bidder"].value_counts().index[0]
    keep = insights.agent_keep_doing(m, name)
    assert 1 <= len(keep) <= 5 and all(t for t in keep)


def test_keep_doing_for_agent_without_wins():
    from award_intel import insights
    m = _master()
    name = m.loc[m["lost"], "bidder"].value_counts().index[0]
    m = m[~(m["bidder"].eq(name) & m["won"])].copy()    # this agent has no wins at all
    keep = insights.agent_keep_doing(m, name)
    assert len(keep) >= 1 and not any(t.startswith("How you win") for t in keep)


def test_small_business_cert_never_qualifies_restricted_set_aside():
    from award_intel.reasons import _qualified
    assert not _qualified("Service-Disabled Veteran-Owned Small Business (SDVOSB)", ("Small Business",))
    assert not _qualified("Women-Owned Small Business (WOSB)", ("Small Business",))
    assert _qualified("SDVOSB", ("SDVOSB",))


def test_unknown_office_is_never_repeat_customer():
    from award_intel import master as M
    assert not M.office_known("Unknown") and not M.office_known("") and M.office_known("W6QK ACC-APG")


def test_agent_feedback_on_empty_and_sparse_groups_with_arrow_strings():
    import pandas as pd
    from fixture import fake_bids
    from award_intel import companies, master as M, insights, kpi
    m = M.build(fake_bids(), companies.get("amafhh"), supplement=pd.DataFrame(columns=M.SUPPLEMENT_COLS))
    bt = kpi.bidder_table(m) if hasattr(kpi, "bidder_table") else None
    for name in list(m["bidder"].astype(str).unique()) + ["Nobody"]:
        insights.agent_keep_doing(m, name)
        insights.agent_recommendations(m, name)
        insights.agent_where_lost(m, name)
    empty = m.iloc[0:0]
    insights.agent_keep_doing(empty, "Nobody")
