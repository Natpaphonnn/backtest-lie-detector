import altair as alt
import pandas as pd
import streamlit as st

from app.common import (ACCENT, AFTER_ALL, GREY, INK, attribution, fmt_est, load_results, pct, pct_plain,
                        posthoc_panel, provenance, relabel, require, risk_note)

st.title("Backtest Lie Detector")
st.markdown("How much of your Solana backtest is real?")

data = load_results()
if require(data, "waterfall", "grid", "shapley", "fourth_lie"):
    wf, shap, fl = data["waterfall"], data["shapley"], data["fourth_lie"]
    hd = data.get("headline") or {}
    lead = fl["lead_win_rates"]
    surv, allg, alln = (lead[k]["estimate"] for k in ("survivors_gross_on_time", "all_gross_on_time",
                                                      "all_after_corrections"))
    n_all, n_surv = lead["all_after_corrections"]["n"], lead["survivors_gross_on_time"]["n"]
    size = float(hd.get("headline_size_usd", 500.0))
    uni = data.get("universe_public")
    mf = hd.get("megafilter_finding") or {}

    # ---------------------------------------------------------------- 1. hero
    st.markdown(f'<div class="hero">{pct_plain(surv)} <span class="arrow">→</span> {pct_plain(alln)}</div>',
                unsafe_allow_html=True)
    st.markdown(f'<p class="lede">Test the strategy only on pools that are still alive and 1 trade in '
                f'{round(1 / surv)} makes money. Include the pools that died and pay real trading costs, and it is '
                f'1 trade in {round(1 / alln)}.</p>', unsafe_allow_html=True)

    # ---------------------------------------------------------------- 2. step-down chart
    steps = pd.DataFrame({
        "step": ["Backtest on pools|alive today", "Add the pools|that died",
                 "Add fees, price impact|and a 1-hour delay"],
        "order": [0, 1, 2], "rate": [surv, allg, alln], "prev": [None, surv, allg],
        "value": [pct_plain(surv), pct_plain(allg), pct_plain(alln)],
        "removed": [None, f"−{100 * (surv - allg):.1f} points|survivor bias",
                    f"−{100 * (allg - alln):.1f} points|costs and delay"],
        "tip_removed": ["", f"{100 * (surv - allg):.1f} points removed by survivor bias",
                        f"{100 * (allg - alln):.1f} points removed by fees, price impact and a 1-hour delay"]})
    top = max(surv * 1.12, 0.05)
    x = alt.X("step:N", sort=list(steps.step), title=None,
              axis=alt.Axis(labelExpr="split(datum.label, '|')", labelAngle=0, labelFontSize=14, labelColor=INK,
                            labelLimit=320, labelPadding=10, ticks=False, domainColor="#d9d7d2"))
    y = alt.Y("rate:Q", axis=None, scale=alt.Scale(domain=[0, top]))
    tip = [alt.Tooltip("value:N", title="Trades that made money"), alt.Tooltip("tip_removed:N", title="Removed")]
    base = alt.Chart(steps).encode(x=x)
    removed = base.transform_filter("datum.prev != null").mark_bar(
        color=ACCENT, opacity=0.18, stroke=ACCENT, strokeWidth=1, strokeDash=[4, 3]).encode(
        y=y, y2="prev:Q", tooltip=tip)
    kept = base.mark_bar(color=GREY, cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(y=y, tooltip=tip)
    kept_lbl = base.mark_text(baseline="top", dy=10, color="#ffffff", fontSize=20, fontWeight=600).encode(
        y=y, text="value:N")
    rem_lbl = base.transform_filter("datum.prev != null").mark_text(
        baseline="top", dy=10, color=ACCENT, fontSize=14, fontWeight=500, lineHeight=18, lineBreak="|").encode(
        y=alt.Y("prev:Q", axis=None, scale=alt.Scale(domain=[0, top])), text="removed:N")
    chart = (removed + kept + kept_lbl + rem_lbl).properties(height=400).configure_view(stroke=None) \
        .configure_scale(bandPaddingInner=0.38)
    st.altair_chart(chart, width="stretch")
    st.caption(f"Share of ${size:,.0f} trades that made money. Grey: what is left. Red: what each step removed.")

    # ---------------------------------------------------------------- 3. what was tested
    n_pools = f"{len(uni):,}" if uni is not None else "the"
    n_alive = f" ({int(uni['alive'].sum())} still trade today)" if uni is not None else ""
    bullets = [
        f"**The rule:** put ${size:,.0f} into every new pool 2 hours after launch and sell 30 days later.",
        f"**The pools:** {n_pools} Solana pools launched April–June 2025, dead ones included{n_alive}. "
        f"{pct_plain(hd.get('share_stopped_before_exit'))} of the positions were in a pool that stopped trading "
        "before the 30 days were up.",
        "**The data:** CoinGecko's on-chain API, which still holds the full history of pools that have died."
        + (f" A default pool search today finds only {pct_plain(mf['dead']['share'])} of them, so most backtests "
           "never see them." if mf else "")]
    st.markdown("\n".join(f"- {b}" for b in bullets))

    # ---------------------------------------------------------------- 4. statistical details (collapsed)
    with st.expander("Statistical details"):
        gg, ga = lead["gap_gross_on_time"], lead["gap_after_corrections"]
        st.markdown(
            f"- **Metric.** Share of trades with a return above zero: the pre-registered secondary metric (§11.5). "
            f"n = {n_all:,} trades, {n_surv} of them in pools alive today.\n"
            f"- **Uncertainty.** 95% confidence intervals from 2,000 paired, stratified cluster-bootstrap resamples. "
            f"Gap between pools alive today and all pools: before costs {100 * gg['estimate']:+.1f} pp "
            f"[{100 * gg['ci_low']:+.1f}, {100 * gg['ci_high']:+.1f}]; both after costs and delay "
            f"{100 * ga['estimate']:+.1f} pp [{100 * ga['ci_low']:+.1f}, {100 * ga['ci_high']:+.1f}].\n"
            f"- **Median trade**, all pools before costs: "
            f"{pct(lead['median_all_gross_on_time']['estimate'], 0)}.\n"
            "- **Stopped before exit.** The share of positions in a pool that stopped trading before the planned "
            "exit is the pre-registered fallback headline (§10.7). It applies because the mean survivor gap's "
            "interval covers zero.\n"
            + (f"- **Default query.** A megafilter query for their launch hour returns "
               f"{pct_plain(mf['dead']['share'])} [{pct_plain(mf['dead']['ci_low'])}, "
               f"{pct_plain(mf['dead']['ci_high'])}] of dead pools and {pct_plain(mf['alive']['share'])} of live "
               "ones.\n" if mf else "")
            + f"- **The mean return.** The pre-registered primary metric is the mean return. It is dominated by "
            f"{fl['artefact']['trades_above_100x_gross']} trades with impossible prices and is not a return anyone "
            "could earn. It is shown in full, unchanged, in the next section.")
        provenance(data)

    # ---------------------------------------------------------------- 5. the mean, exactly as pre-registered
    with st.expander("The average return, exactly as pre-registered, and why it misleads"):
        a, ex = fl["artefact"], fl["exhibit_trade"]
        st.markdown(
            "**The fourth lie: last-print exits.** Survivorship, costs and delay were the three planned corrections. "
            "The run found a fourth. After a pool is drained, a trade of a few dollars can print a price thousands "
            "of times the last real one, and a backtest that exits at the last printed price books that gain. "
            f"In R4 at ${size:,.0f}, {a['trades_above_100x_gross']} trades show a gross return above 100×; "
            f"{a['of_which_dead_today']} of them are in pools that are dead today.")
        ac = data.get("artefact_check") or {}
        if ac.get("pools"):
            st.markdown(f"Checked on chain for three of these pools ({ac['checked']}): " + ac.get("summary", ""))
            st.dataframe(pd.DataFrame([{
                "pool": f"{r['pool_address'][:6]}…" + (" (exhibit)" if r.get("exhibit") else ""),
                "before the print": r["drain"], "print (UTC)": r["print_time_utc"],
                "print size": f"${r['print_usd']:,.2f}",
                "× last real close": f"{r['times_previous_close']:,}", "transaction": r["solscan_tx"]}
                for r in ac["pools"]]), hide_index=True, width="stretch",
                column_config={"transaction": st.column_config.LinkColumn("transaction", display_text="Solscan")})
        if ex:
            try:
                st.page_link("app/pages/trades.py",
                             label=f"Open the exhibit trade (pool {ex['pool_address'][:6]}…) in the Trade explorer")
            except Exception:  # page run on its own (tests): no navigation registry
                st.markdown(f"Exhibit trade: pool `{ex['pool_address']}`, pinned in the Trade explorer.")

        st.markdown("**The mean, exactly as pre-registered.** This is what the pre-registered rule produces, "
                    "unchanged, on a log axis. It is not a return anyone could have earned: the last-print exits "
                    "dominate it.")
        prim = wf[(wf.variant == "primary") & (wf.rule == "R4") & (wf.size_usd == size)].sort_values("step")
        lv = prim[prim.kind == "level"].reset_index(drop=True)
        short = ["Naive (alive today, no costs, on time)", "+ dead pools", "+ fees & slippage",
                 "+ 1 h late = " + AFTER_ALL]
        wdf = pd.DataFrame({"label": short[:len(lv)], "order": range(len(lv)), "level": lv.estimate,
                            "lo": lv.ci_low, "hi": lv.ci_high})
        wdf["text"] = wdf.level.map(lambda v: pct(v, 0))
        wb = alt.Chart(wdf).encode(y=alt.Y("label:N", sort=alt.SortField("order"), title=None,
                                           axis=alt.Axis(labelLimit=420, ticks=False, domain=False)))
        wchart = (wb.mark_bar(color=GREY, size=22).encode(
                      x=alt.X("level:Q", title="Mean return per trade (symmetric log axis)",
                              scale=alt.Scale(type="symlog"), axis=alt.Axis(format="%", gridColor="#ecebe7")))
                  + wb.mark_rule(color=INK, strokeWidth=1.5).encode(x="lo:Q", x2="hi:Q")
                  + wb.mark_text(align="left", dx=8, dy=-14, color=INK).encode(x="level:Q", text="text:N"))
        st.altair_chart(wchart.properties(height=230).configure_view(stroke=None), width="stretch")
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
                st.markdown(f"**If a dead pool is a total loss** (pre-registered outer bound, §11.4), the average "
                            f"trade returns **{pct(r.estimate)}** [{pct(r.ci_low)}, {pct(r.ci_high)}].")
        frag = prim[(prim.kind == "fragility") & prim.label.str.contains("1%")]
        if len(frag):
            r = frag.iloc[0]
            st.markdown(f"**Without the top 1% of trades** (fragility check, §11.3): {pct(r.estimate)} "
                        f"[{pct(r.ci_low)}, {pct(r.ci_high)}].")
        st.caption((hd.get("statements") or {}).get("run_once", ""))
        posthoc_panel(data)

attribution()
risk_note()
