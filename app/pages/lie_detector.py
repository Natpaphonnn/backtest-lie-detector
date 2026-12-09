import altair as alt
import pandas as pd
import streamlit as st

from app.common import (NAIVE_LABELS, attribution, fmt_est, load_results, pct, pct_plain, provenance,
                        require, risk_note)

st.title("Backtest Lie Detector")
st.markdown("#### How much of your Solana backtest is real?")

data = load_results()
if require(data, "waterfall", "grid", "shapley"):
    wf, grid, shap = data["waterfall"], data["grid"], data["shapley"]
    prim = wf[wf.variant == "primary"]
    combos = sorted({(r, s) for r, s in zip(prim.rule, prim.size_usd)})
    hd = data.get("headline") or {}
    hsize = float(hd.get("headline_size_usd", 500.0))
    default = combos.index(("R4", hsize)) if ("R4", hsize) in combos else 0

    left, right = st.columns([3, 1])
    with right:
        rule, size = st.selectbox("Strategy & trade size", combos, index=default,
                                  format_func=lambda c: f"{c[0]} · ${c[1]:,.0f}")
        st.markdown("**Switches**")
        dead_on = st.toggle("Include dead pools", True)
        costs_on = st.toggle("Fees & slippage", True)
        late_on = st.toggle("1 h late execution", True)
        frag = st.radio("Fragility check", ["none", "5", "1pct"],
                        format_func={"none": "keep all trades", "5": "drop top-5 trades",
                                     "1pct": "drop top 1% of trades"}.get)
    w = prim[(prim.rule == rule) & (prim.size_usd == size)].sort_values("step")
    lv = w[w.kind == "level"].reset_index(drop=True)
    naive, honest = lv.iloc[0], lv.iloc[-1]

    # headline sentence
    if naive.estimable and honest.estimable and naive.estimate > 0:
        left_share = honest.estimate / naive.estimate
        sentence = (f"Of the naive **{pct(naive.estimate)}** per trade, **{pct_plain(max(left_share, 0))}** is left "
                    f"after dead pools, costs and a 1 h delay: honest **{pct(honest.estimate)}**.")
    elif naive.estimable and honest.estimable:
        sentence = f"Naive backtest: **{pct(naive.estimate)}** per trade. Honest: **{pct(honest.estimate)}**."
    else:
        h = data.get("headline") or {}
        sentence = (f"The survivors-only group is too small to estimate (n < 30). Instead: "
                    f"**{pct_plain(h.get('share_stopped_before_exit'))}** of positions were in a pool that stopped "
                    f"trading before the planned exit; removing the best 5 of {h.get('n', '?')} trades moves the mean "
                    f"from **{pct(h.get('mean_all'))}** to **{pct(h.get('mean_without_top5'))}**.")
    with left:
        st.markdown(sentence)
        ne = w["not_executable_share"].iloc[0] if "not_executable_share" in w else None
        note = (f"Naive universe: **{NAIVE_LABELS.get(hd.get('naive_universe'), hd.get('naive_universe'))}** "
                "(fixed order, prereg §12.3)")
        if ne is not None and pd.notna(ne):
            note += f" · **{pct_plain(ne)}** of entries larger than modelled pool depth were excluded (not executable)"
        if hsize != 500.0 and size == hsize:
            note += " · headline size is $100 because over half of $500 trades were not executable (prereg §12.9)"
        st.caption(note)

        # waterfall: floating bars between consecutive levels; fragility bars hatched-look (dashed outline)
        bars, prev = [], None
        for _, r in w.iterrows():
            if r.kind == "level" and prev is None:
                bars.append({"label": r.label, "start": 0.0, "end": r.estimate, "kind": "naive",
                             "lo": r.ci_low, "hi": r.ci_high})
            elif r.kind == "level":
                bars.append({"label": r.label, "start": prev, "end": r.estimate,
                             "kind": "honest" if r.step == 3 else "correction",
                             "lo": prev + r.whisker_min if pd.notna(r.whisker_min) else None,
                             "hi": prev + r.whisker_max if pd.notna(r.whisker_max) else None})
            else:
                bars.append({"label": r.label.replace("Fragility: ", "Fragility · "), "start": honest.estimate,
                             "end": r.estimate, "kind": "fragility", "lo": r.ci_low, "hi": r.ci_high})
            if r.kind == "level":
                prev = r.estimate
        b = pd.DataFrame(bars)
        b["order"] = range(len(b))
        short = ["Naive", "+ dead|pools", "+ fees &|slippage", "+ 1 h late|= honest", "fragility:|− top-5",
                 "fragility:|− top 1%"]
        b["label"] = short[:len(b)]
        colors = alt.Scale(domain=["naive", "correction", "honest", "fragility"],
                           range=["#5b8def", "#e5484d", "#39d98a", "#8a8f98"])
        base = alt.Chart(b).encode(x=alt.X("label:N", sort=alt.SortField("order"), title=None,
                                           axis=alt.Axis(labelAngle=0, labelLimit=160, labelOverlap=False,
                                                         labelExpr="split(datum.label, '|')")))
        chart = (base.mark_bar(size=46).encode(
                    y=alt.Y("start:Q", title="Mean net return per trade", axis=alt.Axis(format="%")), y2="end:Q",
                    color=alt.Color("kind:N", scale=colors, legend=None),
                    opacity=alt.condition(alt.datum.kind == "fragility", alt.value(0.35), alt.value(0.95)),
                    strokeDash=alt.condition(alt.datum.kind == "fragility", alt.value([4, 3]), alt.value([0])),
                    stroke=alt.value("#d7e3da"),
                    tooltip=["label", alt.Tooltip("end:Q", format="+.1%", title="level")])
                 + base.mark_rule(strokeWidth=2, color="#d7e3da").encode(y="lo:Q", y2="hi:Q")
                 + alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(strokeDash=[3, 3], color="#8a8f98").encode(y="y:Q"))
        st.altair_chart(chart.properties(height=380), width="stretch")
        st.caption("Bars move from one level to the next. Whiskers on the red bars = range of that correction's "
                   "effect over all 6 orders of applying the three corrections; on the blue/grey bars = 95% CI. "
                   "Grey dashed bars are a fragility check (removing the best trades), not a correction.")

        tbl = w.assign(level=[fmt_est(r.estimate, r.ci_low, r.ci_high, r.estimable, indicative=r.indicative)
                              for r in w.itertuples()],
                       change=[fmt_est(r.delta_estimate, r.delta_ci_low, r.delta_ci_high,
                                       bool(r.delta_estimable) if pd.notna(r.delta_estimable) else False)
                               if r.step > 0 else "" for r in w.itertuples()],
                       trades=w["n"])
        st.dataframe(tbl[["label", "level", "change", "trades"]], hide_index=True, width="stretch")

    # switch readout from the precomputed grid
    lag = 1 if late_on else 0
    cell = grid[(grid.rule == rule) & (grid.size_usd == size) & (grid.k_q == "q50") & (grid.lag_bars == lag)
                & (grid.costs == costs_on) & (grid["drop"] == ("0" if frag == "none" else frag))
                & (grid.universe == ("all" if dead_on else "survivors")) & (grid.metric == "mean")]
    with right:
        if len(cell):
            c = cell.iloc[0]
            st.metric("Mean net return / trade", pct(c.estimate) if c.estimable else "not estimable",
                      help="95% CI: " + fmt_est(c.estimate, c.ci_low, c.ci_high, c.estimable, indicative=c.indicative))
            st.caption(f"n = {int(c.n)} trades · CI {fmt_est(c.estimate, c.ci_low, c.ci_high, c.estimable)}")

    st.subheader("Who took the edge? (Shapley shares)")
    s = shap[(shap.rule == rule) & (shap.size_usd == size) & (shap.variant == "primary")]
    st.dataframe(pd.DataFrame({
        "Correction": s["label"],
        "Average effect over the 6 orders [95% CI]": [fmt_est(r.shapley_estimate, r.shapley_ci_low, r.shapley_ci_high,
                                                             r.shapley_estimable) for r in s.itertuples()],
        "Range over orders": [f"{pct(r.whisker_min)} … {pct(r.whisker_max)}" for r in s.itertuples()]}),
        hide_index=True, width="stretch")

    st.subheader("Survivors vs everyone: mean and median")
    g = grid[(grid.rule == rule) & (grid.size_usd == size) & (grid.k_q == "q50") & (grid.universe == "gap")
             & (grid["drop"] == "0") & grid.metric.isin(["mean", "median"])]
    rows = []
    for (costs, lag), sub in g.groupby(["costs", "lag_bars"]):
        if (costs, lag) not in ((False, 0), (True, 1)):
            continue
        r = {m: sub[sub.metric == m].iloc[0] for m in ("mean", "median") if (sub.metric == m).any()}
        rows.append({"view": "gross, on time" if not costs else "net, 1 h late",
                     **{f"{m} gap [95% CI]": fmt_est(x.estimate, x.ci_low, x.ci_high, x.estimable,
                                                    indicative=x.indicative) for m, x in r.items()}})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    uni = data.get("universe_public")
    if uni is not None:
        c1, c2, c3 = st.columns(3)
        c1.metric("Pools in cohort", f"{len(uni):,}")
        c2.metric("Dead at snapshot", pct_plain(1 - uni["alive"].mean()), help=hd.get("d1_tooltip"))
        if hd.get("naive_universe_share") is not None:
            c3.metric("Visible to a default megafilter pull", pct_plain(hd["naive_universe_share"]))
        if (hd.get("megafilter_finding") or {}).get("text"):
            st.caption(hd["megafilter_finding"]["text"])
    provenance(data)

attribution()
risk_note()
