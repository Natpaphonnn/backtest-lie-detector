import altair as alt
import pandas as pd
import streamlit as st

from app.common import (AFTER_ALL, attribution, fmt_est, load_results, pct, pct_plain, posthoc_panel, provenance,
                        relabel, require, risk_note)

st.title("Backtest Lie Detector")
st.markdown("#### How much of your Solana backtest is real?")

data = load_results()
if require(data, "waterfall", "grid", "shapley", "fourth_lie"):
    wf, shap, fl = data["waterfall"], data["shapley"], data["fourth_lie"]
    hd = data.get("headline") or {}
    lead = fl["lead_win_rates"]
    surv, allg, alln = (lead[k]["estimate"] for k in ("survivors_gross_on_time", "all_gross_on_time",
                                                      "all_after_corrections"))
    n_all, n_surv = lead["all_after_corrections"]["n"], lead["survivors_gross_on_time"]["n"]
    size = float(hd.get("headline_size_usd", 500.0))

    # ---------------------------------------------------------------- above the fold (R4 Q4)
    st.markdown(f"### Alive-today pools: 1 trade in {round(1 / surv)} wins. All pools, real costs: "
                f"1 in {round(1 / alln)}.")
    bars = pd.DataFrame({
        "label": ["Pools alive today", "All pools, before costs",
                  "All pools, after costs and a 1-hour delay"],
        "rate": [surv, allg, alln], "order": [0, 1, 2]})
    base = alt.Chart(bars).encode(
        y=alt.Y("label:N", sort=alt.SortField("order"), title=None, axis=alt.Axis(labelLimit=320)),
        x=alt.X("rate:Q", title="Share of trades that made money", axis=alt.Axis(format="%"),
                scale=alt.Scale(domain=[0, max(0.4, surv * 1.15)])))
    chart = (base.mark_bar(color="#5b8def", size=34)
             + base.mark_text(align="left", dx=6, color="#d7e3da", fontSize=15).encode(
                 text=alt.Text("rate:Q", format=".1%")))
    st.altair_chart(chart.properties(height=190), width="stretch")
    gg, ga = lead["gap_gross_on_time"], lead["gap_after_corrections"]
    st.markdown(
        f"Share of trades that made money. Rule R4: buy 2 hours after launch, hold 30 days, ${size:,.0f}. "
        f"Pools alive today: **{pct_plain(surv)}**. All pools, before costs: **{pct_plain(allg)}**. All pools, after "
        f"fees, price impact and a 1-hour delay: **{pct_plain(alln)}**. n = {n_all:,} trades, {n_surv} in pools "
        "alive today.")
    st.caption(
        f"95% CIs on the gaps (cluster bootstrap): alive today vs all, before costs "
        f"{100 * gg['estimate']:+.1f} pp [{100 * gg['ci_low']:+.1f}, {100 * gg['ci_high']:+.1f}]; alive today vs all, "
        f"both after costs and delay {100 * ga['estimate']:+.1f} pp [{100 * ga['ci_low']:+.1f}, "
        f"{100 * ga['ci_high']:+.1f}]. Pre-registered secondary metric (§11.5). The pre-registered primary, the mean "
        f"return, is shown below. It is dominated by {fl['artefact']['trades_above_100x_gross']} trades with "
        "impossible prices and should not be read as a return.")

    mf = hd.get("megafilter_finding") or {}
    c1, c2, c3 = st.columns(3)
    c1.metric("Stopped trading before exit", pct_plain(hd.get("share_stopped_before_exit")),
              help=f"{pct_plain(hd.get('share_stopped_before_exit'))} of positions were in a pool that stopped "
                   "trading before the planned exit (pre-registered fallback headline, §10.7; it applies because the "
                   "mean survivor gap's interval covers zero).")
    if mf:
        c2.metric("Dead pools visible to a default query", pct_plain(mf["dead"]["share"]),
                  help=f"{pct_plain(mf['alive']['share'])} of live ones. " + mf.get("text", ""))
    c3.metric("Median trade, before costs", pct(lead["median_all_gross_on_time"]["estimate"], 0),
              help=f"All pools, gross, on time (R4, ${size:,.0f}).")
    m = data.get("run_meta") or {}
    uni = data.get("universe_public")
    cohort = f"{len(uni):,} pools, {int(uni['alive'].sum())} alive" if uni is not None else "?"
    st.caption(f"n = {n_all:,} trades, {n_surv} alive · cohort {cohort} · pre-registered, run once, commit "
               f"`{str(m.get('git_commit', '?'))[:7]}` · Data by CoinGecko API")

    # ---------------------------------------------------------------- the fourth lie
    st.divider()
    st.subheader("The fourth lie: last-print exits")
    a, ex = fl["artefact"], fl["exhibit_trade"]
    st.markdown(
        "Survivorship, costs and delay were the three planned corrections. The run found a fourth. A backtest that "
        "marks a dead position at the last printed price can book a gain no one could take: after a pool is "
        "drained, a trade of a few dollars can print a price thousands of times the last real one, and the exit "
        f"sells at it. In R4 at ${size:,.0f}, **{a['trades_above_100x_gross']} trades** show a gross return above "
        f"100×; **{a['of_which_dead_today']}** of them are in pools that are dead today.")
    ac = data.get("artefact_check") or {}
    if ac.get("pools"):
        st.markdown(f"Checked on chain for three of these pools ({ac['checked']}): " + ac.get("summary", ""))
        st.dataframe(pd.DataFrame([{
            "pool": f"{r['pool_address'][:6]}…" + (" (exhibit)" if r.get("exhibit") else ""),
            "before the print": r["drain"], "print (UTC)": r["print_time_utc"], "print size": f"${r['print_usd']:,.2f}",
            "× last real close": f"{r['times_previous_close']:,}", "transaction": r["solscan_tx"]}
            for r in ac["pools"]]), hide_index=True, width="stretch",
            column_config={"transaction": st.column_config.LinkColumn("transaction", display_text="Solscan")})
    if ex:
        try:
            st.page_link("app/pages/trades.py", icon="🔎",
                         label=f"Open the exhibit trade (pool {ex['pool_address'][:6]}…) in the Trade explorer")
        except Exception:  # page run on its own (tests): no navigation registry
            st.markdown(f"Exhibit trade: pool `{ex['pool_address']}`, pinned in the Trade explorer.")

    # ---------------------------------------------------------------- the mean, exactly as pre-registered
    st.subheader("The mean, exactly as pre-registered")
    st.warning("This is what the pre-registered rule produces, shown in full and unchanged on a log axis. It is not "
               "a return anyone could have earned: the last-print exits above dominate it.")
    prim = wf[(wf.variant == "primary") & (wf.rule == "R4") & (wf.size_usd == size)].sort_values("step")
    lv = prim[prim.kind == "level"].reset_index(drop=True)
    short = ["Naive (alive today, no costs, on time)", "+ dead pools", "+ fees & slippage",
             "+ 1 h late = " + AFTER_ALL]
    wdf = pd.DataFrame({"label": short[:len(lv)], "order": range(len(lv)), "level": lv.estimate,
                        "lo": lv.ci_low, "hi": lv.ci_high})
    wdf["text"] = wdf.level.map(lambda v: pct(v, 0))
    wb = alt.Chart(wdf).encode(y=alt.Y("label:N", sort=alt.SortField("order"), title=None,
                                       axis=alt.Axis(labelLimit=420)))
    wchart = (wb.mark_bar(color="#8a8f98").encode(
                  x=alt.X("level:Q", title="Mean return per trade (symmetric log axis)",
                          scale=alt.Scale(type="symlog"), axis=alt.Axis(format="%")))
              + wb.mark_rule(color="#d7e3da").encode(x="lo:Q", x2="hi:Q")
              + wb.mark_text(align="left", dx=8, dy=-10, color="#d7e3da").encode(x="level:Q", text="text:N"))
    st.altair_chart(wchart.properties(height=230), width="stretch")
    tbl = prim.assign(label=prim.label.map(relabel),
                      level=[fmt_est(r.estimate, r.ci_low, r.ci_high, r.estimable, indicative=r.indicative)
                             for r in prim.itertuples()],
                      change=[fmt_est(r.delta_estimate, r.delta_ci_low, r.delta_ci_high,
                                      bool(r.delta_estimable) if pd.notna(r.delta_estimable) else False)
                              if r.step > 0 else "" for r in prim.itertuples()],
                      orders=[f"{pct(r.whisker_min)} … {pct(r.whisker_max)}" if pd.notna(r.whisker_min) else ""
                              for r in prim.itertuples()])
    st.dataframe(tbl[["label", "level", "change", "orders", "n"]].rename(
        columns={"orders": "range over the 6 orders", "n": "trades"}), hide_index=True, width="stretch")
    s = shap[(shap.rule == "R4") & (shap.size_usd == size) & (shap.variant == "primary")]
    st.markdown("**Shapley shares** (average effect of each correction over the 6 orders)")
    st.dataframe(pd.DataFrame({
        "Correction": s["label"],
        "Average effect [95% CI]": [fmt_est(r.shapley_estimate, r.shapley_ci_low, r.shapley_ci_high,
                                            r.shapley_estimable) for r in s.itertuples()],
        "Range over orders": [f"{pct(r.whisker_min)} … {pct(r.whisker_max)}" for r in s.itertuples()]}),
        hide_index=True, width="stretch")
    br = data.get("bracket")
    if br is not None:
        b = br[(br.rule == "R4") & (br.size_usd == size)].set_index("bound")
        if "net_dead_minus_100" in b.index:
            r = b.loc["net_dead_minus_100"]
            st.markdown(f"**If a dead pool is a total loss** (pre-registered outer bound, §11.4), the average trade "
                        f"returns **{pct(r.estimate)}** [{pct(r.ci_low)}, {pct(r.ci_high)}].")
    frag = prim[(prim.kind == "fragility") & prim.label.str.contains("1%")]
    if len(frag):
        r = frag.iloc[0]
        st.markdown(f"**Without the top 1% of trades** (fragility check, §11.3): {pct(r.estimate)} "
                    f"[{pct(r.ci_low)}, {pct(r.ci_high)}].")
    st.caption((hd.get("statements") or {}).get("run_once", ""))

    posthoc_panel(data)
    provenance(data)

attribution()
risk_note()
