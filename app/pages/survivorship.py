import altair as alt
import pandas as pd
import streamlit as st

from app.common import RULE_LABELS, attribution, fmt_est, load_results, pct, provenance, require, risk_note

st.title("Survivors vs everyone")
st.markdown("The same rule, run on the pools still alive today and on the full launch cohort (dead pools included). "
            "Gross first (no costs), then net (fees, slippage, 1 h late).")

data = load_results()
if require(data, "grid"):
    g = data["grid"]
    c1, c2, c3 = st.columns(3)
    size = c1.selectbox("Trade size", sorted(g.size_usd.unique()), index=None, placeholder="$500",
                        format_func=lambda s: f"${s:,.0f}") or 500.0
    metric = c2.radio("Metric", ["mean", "median", "hit"], horizontal=True,
                      format_func={"mean": "mean return", "median": "median return", "hit": "hit rate"}.get)
    kq = c3.radio("Liquidity assumption (k)", ["q50", "q25", "q75"], horizontal=True,
                  format_func={"q50": "median", "q25": "thin (q25)", "q75": "deep (q75)"}.get)

    rows = []
    for label, costs, lag in (("Gross (no costs, on time)", False, 0), ("Net (fees + slippage, 1 h late)", True, 1)):
        sub = g[(g.size_usd == size) & (g.k_q == kq) & (g.costs == costs) & (g.lag_bars == lag)
                & (g["drop"] == "0") & (g.metric == metric)]
        for r in sub.itertuples():
            rows.append({"view": label, "rule": RULE_LABELS.get(r.rule, r.rule), "universe": r.universe,
                         "estimate": r.estimate, "ci_low": r.ci_low, "ci_high": r.ci_high, "n": r.n,
                         "estimable": r.estimable, "indicative": r.indicative})
    t = pd.DataFrame(rows)
    if t.empty:
        st.info("No grid cells for this selection.")
    else:
        for view in t.view.unique():
            st.subheader(view)
            v = t[(t.view == view) & (t.universe != "gap")]
            fmt = "%" if metric != "hit" else ".0%"
            pts = alt.Chart(v.dropna(subset=["estimate"])).encode(
                y=alt.Y("rule:N", title=None), color=alt.Color("universe:N", title=None,
                                                             scale=alt.Scale(domain=["survivors", "all"],
                                                                             range=["#5b8def", "#39d98a"])),
                yOffset="universe:N")
            st.altair_chart((pts.mark_rule(strokeWidth=2).encode(x=alt.X("ci_low:Q", axis=alt.Axis(format=fmt),
                                                                         title=metric), x2="ci_high:Q")
                             + pts.mark_point(filled=True, size=80).encode(x="estimate:Q")).properties(height=220),
                            width="stretch")
            gap = t[(t.view == view) & (t.universe == "gap")]
            st.dataframe(pd.DataFrame({"Rule": gap.rule, "Survivors − all [95% CI]":
                                       [fmt_est(r.estimate, r.ci_low, r.ci_high, r.estimable, indicative=r.indicative)
                                        for r in gap.itertuples()], "n (smaller group)": gap.n}),
                         hide_index=True, width="stretch")

    br = data.get("bracket")
    if br is not None:
        st.subheader("How bad can dead pools get? (bracket)")
        b = br[br.size_usd == size].copy()
        b["value"] = [fmt_est(r.estimate, r.ci_low, r.ci_high, not pd.isna(r.estimate), indicative=bool(r.indicative))
                      for r in b.itertuples()]
        piv = b.pivot(index="rule", columns="bound", values="value").rename(columns={
            "gross": "Gross", "net": "Net (exit at last price)", "net_dead_minus_100": "Net, dead pools = −100%"})
        st.dataframe(piv, width="stretch")
        st.caption("Honest (all pools, 1 h late) mean return. The −100% column is the outer bound: a position in a "
                   "pool that stopped trading is booked as a total loss.")

    hc = data.get("haircut")
    if hc is not None:
        st.subheader("Haircut table")
        st.markdown("If your backtest used survivors only, no costs and on-time fills, subtract this:")
        st.dataframe(hc.assign(rule=hc.rule.map(RULE_LABELS).fillna(hc.rule),
                               naive=hc.estimate_naive.map(pct), honest=hc.estimate_honest.map(pct),
                               haircut=hc.haircut_pts.map(pct))[["rule", "size_usd", "naive", "honest", "haircut"]],
                     hide_index=True, width="stretch")
        st.download_button("Download haircut.csv", hc.to_csv(index=False), "haircut.csv", "text/csv")

    d1 = data.get("d1_sensitivity")
    if d1 is not None and len(d1):
        st.subheader("Does the alive threshold matter? (R4, headline size)")
        st.markdown((data.get("headline") or {}).get("statements", {}).get("d1_data_informed", ""))
        d1 = d1.assign(gap=[fmt_est(r.estimate, r.ci_low, r.ci_high, bool(r.estimable), indicative=bool(r.indicative))
                            for r in d1.itertuples()])
        st.dataframe(d1.pivot_table(index=["definition", "n_survivors"], columns=["view", "metric"], values="gap",
                                    aggfunc="first"), width="stretch")
    terc = data.get("activity_terciles")
    if terc is not None and len(terc):
        with st.expander("Survivor gap by early-activity tercile (size-bias check, prereg §12.4)"):
            st.dataframe(terc.assign(gap=[fmt_est(r.estimate, r.ci_low, r.ci_high, bool(r.estimable))
                                          for r in terc.itertuples()])[["tercile", "view", "metric", "gap",
                                                                        "n_survivors", "n_all"]],
                         hide_index=True, width="stretch")

    ex = data.get("executability")
    if ex is not None:
        with st.expander("Trades excluded because the size exceeded modelled pool depth"):
            st.dataframe(ex, hide_index=True, width="stretch")

    with st.expander("Per-DEX-group results (exploratory)"):
        tp = data.get("trades_public")
        if tp is not None:
            s = tp[(tp.size_usd == size) & (tp.lag_bars == 1)]
            st.dataframe(s.groupby(["rule", "stratum", "alive"]).agg(trades=("ret_net", "size"),
                                                                    mean_net=("ret_net", "mean"),
                                                                    median_net=("ret_net", "median"))
                         .reset_index(), hide_index=True, width="stretch")
            st.caption("No CIs: per-group samples are small. Not a pre-registered test.")
    provenance(data)

attribution()
risk_note()
