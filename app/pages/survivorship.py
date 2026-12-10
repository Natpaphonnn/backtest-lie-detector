import altair as alt
import pandas as pd
import streamlit as st

from app.common import (blotter, AFTER_ALL, AMBER, GREY, RULE_LABELS, attribution, fmt_est, load_results, pct, pct_plain, provenance,
                        require, risk_note, view_label)

st.title("Survivors vs everyone")
st.markdown("Each rule run twice: on the pools still alive today, and on every pool including the dead ones. "
            "Pick a trade size and a measure; dots are estimates, lines are 95% intervals.")

data = load_results()
if require(data, "grid"):
    g = data["grid"]
    c1, c2, c3 = st.columns(3)
    size = c1.selectbox("Trade size", sorted(g.size_usd.unique()), index=None, placeholder="$500",
                        format_func=lambda s: f"${s:,.0f}") or 500.0
    metric = c2.radio("Metric", ["hit", "median", "mean"], horizontal=True,
                      format_func={"mean": "mean return (pre-registered primary; see the fourth lie)",
                                   "median": "median return", "hit": "share of trades that made money"}.get)
    kq = c3.radio("Liquidity assumption (k)", ["q50", "q25", "q75"], horizontal=True,
                  format_func={"q50": "median", "q25": "thin (q25)", "q75": "deep (q75)"}.get)

    rows = []
    for label, costs, lag in (("Gross (no costs, on time)", False, 0), (f"Net (fees + slippage, 1 h late) = {AFTER_ALL}", True, 1)):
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
                y=alt.Y("rule:N", title=None, axis=alt.Axis(labelLimit=260, ticks=False, domain=False)),
                tooltip=["rule", "universe", alt.Tooltip("estimate:Q", format=fmt), "n"], color=alt.Color("universe:N", title=None,
                                                             scale=alt.Scale(domain=["survivors", "all"],
                                                                             range=[AMBER, GREY])),
                yOffset="universe:N")
            st.altair_chart((pts.mark_rule(strokeWidth=2).encode(x=alt.X("ci_low:Q", axis=alt.Axis(
                format=fmt, gridColor="#1A1B1E", tickCount=6), title={"hit": "Share of trades that made money", "median": "Median return",
                "mean": "Mean return"}[metric]), x2="ci_high:Q")
                             + pts.mark_point(filled=True, size=80).encode(x="estimate:Q")).properties(height=220),
                            width="stretch")
            gap = t[(t.view == view) & (t.universe == "gap")]
            blotter(pd.DataFrame({"Rule": gap.rule, "Survivors − all [95% CI]":
                                       [fmt_est(r.estimate, r.ci_low, r.ci_high, r.estimable, indicative=r.indicative)
                                        for r in gap.itertuples()], "n (smaller group)": gap.n}),
                         hide_index=True, width="stretch")

    br = data.get("bracket")
    if br is not None:
        with st.expander("Mean return if dead pools are a total loss (pre-registered bracket)"):
            b = br[br.size_usd == size].copy()
            b["value"] = [fmt_est(r.estimate, r.ci_low, r.ci_high, not pd.isna(r.estimate), indicative=bool(r.indicative))
                          for r in b.itertuples()]
            piv = b.pivot(index="rule", columns="bound", values="value").rename(columns={
                "gross": "Gross", "net": "Net (exit at last price)", "net_dead_minus_100": "Net, dead pools = −100%"})
            blotter(piv, signed=list(piv.columns))
            st.caption(f"Mean return {AFTER_ALL}, all pools. The net column inherits the last-print artefact (see the "
                       "Lie detector). The −100% column is the outer bound: a position in a pool that stopped trading is "
                       "booked as a total loss.")

    wr = data.get("win_rate_table")
    if wr is not None and len(wr):
        st.subheader("Survivors vs all: share of winning trades and median trade")
        st.caption("Alive = pools alive today; all = every pool, dead ones included. Means are not used here: the "
                   "pre-registered mean is dominated by last-print exits.")
        w = wr[wr.size_usd == size].copy()

        def _f(v, metric):
            return "not estimable" if pd.isna(v) else (pct_plain(v) if metric == "hit" else pct(v))
        flagged = [isinstance(f, str) and bool(f) for f in w.gap_after_corrections_flag]
        out = pd.DataFrame({
            "rule": w.rule.map(RULE_LABELS).fillna(w.rule),
            "metric": w.metric.map({"hit": "win share", "median": "median"}),
            "alive · gross": [_f(v, m) for v, m in zip(w.survivors_gross_on_time, w.metric)],
            "all · gross": [_f(v, m) for v, m in zip(w.all_gross_on_time, w.metric)],
            "all · net 1h": [_f(v, m) for v, m in zip(w.all_after_corrections, w.metric)],
            "gap, net (pp) [95% CI]": [
                ("not estimable" if pd.isna(r.gap_after_corrections) else
                 f"{100 * r.gap_after_corrections:+.1f} [{100 * r.gap_after_corrections_ci_low:+.1f}, "
                 f"{100 * r.gap_after_corrections_ci_high:+.1f}]") + (" *" if fl else "")
                for r, fl in zip(w.itertuples(), flagged)],
            "n alive": w.n_survivors.map("{:,}".format), "n all": w.n_all.map("{:,}".format)})
        blotter(out, signed=["alive · gross", "all · gross", "all · net 1h"], hide_index=True)
        if any(flagged):
            st.caption("\\* indicative (n < 100). Net 1h = after all three corrections (pre-registered): fees, "
                       "slippage, 1 h late.")
        st.download_button("Download win_rate_table.csv", wr.to_csv(index=False), "win_rate_table.csv", "text/csv")

    d1 = data.get("d1_sensitivity")
    if d1 is not None and len(d1):
        with st.expander("Does the definition of alive matter? (R4, headline size)"):
            st.markdown((data.get("headline") or {}).get("statements", {}).get("d1_data_informed", ""))
            d1 = d1.assign(view=d1.view.map(view_label),
                           gap=[fmt_est(r.estimate, r.ci_low, r.ci_high, bool(r.estimable), indicative=bool(r.indicative))
                                if r.estimable else f"not estimable: {r.n_survivors} survivors (< 30)"
                                for r in d1.itertuples()])
            blotter(d1.pivot_table(index=["definition", "n_survivors"], columns=["view", "metric"], values="gap",
                                        aggfunc="first"), width="stretch")

    terc = data.get("activity_terciles")
    if terc is not None and len(terc):
        with st.expander("Survivor gap by early-activity tercile (size-bias check, prereg §12.4)"):
            blotter(terc.assign(view=terc.view.map(view_label),
                                     gap=[fmt_est(r.estimate, r.ci_low, r.ci_high, bool(r.estimable),
                                                  indicative=bool(r.indicative))
                                          if r.estimable else f"not estimable: {r.n_survivors} survivors (< 30)"
                                          for r in terc.itertuples()])[["tercile", "view", "metric", "gap",
                                                                        "n_survivors", "n_all"]],
                         hide_index=True, width="stretch")

    ex = data.get("executability")
    if ex is not None:
        with st.expander("Trades excluded because the size exceeded modelled pool depth"):
            blotter(ex, hide_index=True, width="stretch")

    with st.expander("Per-DEX-group results (exploratory)"):
        tp = data.get("trades_public")
        if tp is not None:
            s = tp[(tp.size_usd == size) & (tp.lag_bars == 1)]
            blotter(s.assign(win=s.ret_net > 0).groupby(["rule", "stratum", "alive"])
                         .agg(trades=("ret_net", "size"), share_winning=("win", "mean"),
                              median_net=("ret_net", "median")).reset_index(), hide_index=True, width="stretch")
            st.caption(f"R4 only, {AFTER_ALL}. No CIs: per-group samples are small. Not a pre-registered test.")
    provenance(data)

attribution()
risk_note()
