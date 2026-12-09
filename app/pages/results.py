import altair as alt
import pandas as pd
import streamlit as st

from app.common import METRIC_LABELS, RULE_LABELS, attribution, load_results, pct, require, risk_note

st.title("📉 Results: survivors-only vs full cohort")
st.markdown("Each pre-registered rule, run on **(a) only pools alive today** and **(b) the full cohort including "
            "dead pools**. The *gap* is (a) − (b). 95% CIs from 2,000 pool-bootstrap resamples (stratified by DEX "
            "group, paired). All rules are shown; none were tuned after seeing results.")

data = load_results()
if require(data, "gap", "trades", "universe"):
    gap, trades, meta = data["gap"], data["trades"], data.get("run_meta") or {}
    configs = list(dict.fromkeys(gap["config"]))
    c1, c2 = st.columns([2, 1])
    cfg = c1.selectbox("Cost / exit configuration", configs, index=0,
                       help="First entry is the pre-registered primary config; others vary one assumption.")
    scope = c2.selectbox("Scope", ["pooled"] + sorted(s for s in gap["scope"].unique() if s != "pooled"))
    st.caption(f"Config `{cfg}` · fee = pool fee per side (0.25% if missing) + $0.05/swap · slippage = "
               f"constant-product impact on reserve proxy k×24h-volume (k = {meta.get('k', float('nan')):.3g}) · "
               "dead-while-held = exit at last price minus slippage (or −100% in the total_loss config).")

    g = gap[(gap.config == cfg) & (gap.scope == scope)]
    rows = []
    for rule in sorted(g["rule"].unique()):
        r = g[g.rule == rule]
        row = {"Rule": RULE_LABELS.get(rule, rule), "Trades (all)": int(r["n_all"].iloc[0]),
               "Trades (survivors)": int(r["n_survivors"].iloc[0])}
        for m in ("mean_ret", "hit_rate", "worst_ret"):
            for u, lab in (("survivors", "Surv"), ("all", "All"), ("gap", "Gap")):
                x = r[(r.metric == m) & (r.universe == u)].iloc[0]
                row[f"{METRIC_LABELS[m]} · {lab}"] = (f"{pct(x.estimate)} [{pct(x.ci_low)}, {pct(x.ci_high)}]"
                                                      if lab == "Gap" else pct(x.estimate))
        rows.append(row)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    st.subheader("Survivor-bias gap with 95% CI")
    metric = st.radio("Metric", list(METRIC_LABELS), format_func=METRIC_LABELS.get, horizontal=True)
    gg = g[(g.metric == metric) & (g.universe == "gap")].assign(rule_label=lambda d: d.rule.map(RULE_LABELS))
    fmt = ".1%" if metric != "max_dd_units" else ".2f"
    base = alt.Chart(gg).encode(y=alt.Y("rule_label:N", title=None))
    chart = (base.mark_rule(strokeWidth=3).encode(x=alt.X("ci_low:Q", title=f"Gap (survivors − all): "
                                                                         f"{METRIC_LABELS[metric]}",
                                                         axis=alt.Axis(format=fmt)), x2="ci_high:Q")
             + base.mark_point(filled=True, size=90).encode(x="estimate:Q", tooltip=[
                 "rule", alt.Tooltip("estimate:Q", format=fmt), alt.Tooltip("ci_low:Q", format=fmt),
                 alt.Tooltip("ci_high:Q", format=fmt)])
             + alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(strokeDash=[4, 4]).encode(x="x:Q"))
    st.altair_chart(chart, width="stretch")
    st.caption("If a CI crosses the dashed zero line, the data cannot distinguish the gap from zero.")

    st.subheader("Equity curves (cumulative PnL in trade-size units)")
    rule = st.selectbox("Rule", sorted(trades["rule"].unique()), format_func=RULE_LABELS.get)
    t = trades[(trades.config == cfg) & (trades.rule == rule)]
    if scope != "pooled":
        t = t[t.stratum == scope]
    curves = []
    for lab, sub in (("All pools", t), ("Survivors only", t[t.alive])):
        s = sub.sort_values("exit_ts")
        curves.append(pd.DataFrame({"exit_ts": s["exit_ts"], "cum": s["ret_net"].cumsum(), "universe": lab}))
    cdf = pd.concat(curves)
    st.altair_chart(alt.Chart(cdf).mark_line(interpolate="step-after").encode(
        x=alt.X("exit_ts:T", title="Exit time"), y=alt.Y("cum:Q", title="Cumulative PnL (× trade size)"),
        color=alt.Color("universe:N", title=None)), width="stretch")

    with st.expander("Per-pool trades"):
        show = t[["pool_address", "stratum", "alive", "entry_ts", "exit_ts", "exit_reason", "ret_gross", "ret_net",
                  "fee_usd", "slippage_usd"]].sort_values("ret_net")
        st.dataframe(show, hide_index=True, width="stretch", column_config={
            "ret_gross": st.column_config.NumberColumn("Gross return", format="percent"),
            "ret_net": st.column_config.NumberColumn("Net return", format="percent"),
            "fee_usd": st.column_config.NumberColumn("Fees $", format="%.2f"),
            "slippage_usd": st.column_config.NumberColumn("Slippage $", format="%.2f")})

    if meta:
        st.caption(f"Run {meta.get('run_at', '?')[:19]} · commit {meta.get('git_commit', '?')[:8]} · "
                   f"{meta.get('prereg_tag')} · snapshot {meta.get('snapshot_at', '?')[:10]}")

attribution()
risk_note()
