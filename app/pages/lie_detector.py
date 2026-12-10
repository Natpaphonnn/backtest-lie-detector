import altair as alt
import pandas as pd
import streamlit as st

from app.hero import hero_extras, load_hero, render_hero
from app.common import (AFTER_ALL, AMBER, BORDER, GREY, INK, RED, STEP, attribution, blotter, fmt_est, kpi_tiles,
                        load_results, pct, pct_plain, posthoc_panel, provenance, relabel, require, risk_note, section)

TAGLINE = "Not another backtester. A lie detector for the one you have."
SUBTITLE = ("A pre-registered study of 22,612 Solana launch pools measured three ways a backtest overstates itself and "
            "found a fourth. Paste your own pools and the checker flags the same problems in your trades.")

st.title("Backtest Lie Detector")
data = load_results()
_size = float((data.get("headline") or {}).get("headline_size_usd", 500.0))
st.markdown(f'<p class="tagline">{TAGLINE}</p><p class="lede">{SUBTITLE}</p>', unsafe_allow_html=True)
st.markdown(f'<p class="lede">How much of your Solana backtest is real? Buy ${_size:,.0f} two hours after launch, '
            'sell 30 days later.</p>', unsafe_allow_html=True)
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
    asof = str((data.get("run_meta") or {}).get("snapshot_at", ""))[:10]

    # ---------------------------------------------------------------- hero: the graveyard
    hero = load_hero()
    if hero:
        # ?autoplay=0 (for recording the demo clip): the hero waits for clicks; visitors get the autoplay as before
        render_hero(hero, hero_extras(fl, data.get("posthoc_d4")), autoplay=st.query_params.get("autoplay") != "0")

    # ---------------------------------------------------------------- KPI tiles (small); the hero carries the win rates
    tiles = [("Pools dead today", f"as of {asof}" if asof else "at snapshot",
              pct_plain(1 - uni["alive"].mean()) if uni is not None else "—", ""),
             ("Positions stopped trading before exit", "pool went quiet before day 30",
              pct_plain(hd.get("share_stopped_before_exit")), "")]
    if mf.get("dead"):
        tiles.append((f"A live-pool search (megafilter) lists {pct_plain(mf['dead']['share'])} of the dead pools — "
                      "CoinGecko's trade and candle endpoints still serve them.",
                      f"{mf['dead']['k']:,} of {mf['dead']['n']:,} dead pools", pct_plain(mf["dead"]["share"]), ""))
    art = fl.get("artefact") or {}
    if art.get("trades_above_100x_gross"):
        tiles.append(("Trades with an impossible price",
                      f"gross return above 100×, {art['of_which_dead_today']} in dead pools. The pre-registered mean "
                      "is shown, not used: see \"Mean return as pre-registered\" below",
                      f"{art['trades_above_100x_gross']:,}", ""))
    kpi_tiles(tiles, small=True)
    try:
        st.page_link("app/pages/check.py", label="Check your own backtest against these rules →")
    except Exception:  # page run on its own (tests): no navigation registry
        st.markdown("Check your own backtest against these rules: **Check your backtest** in the menu.")
    d4 = data.get("posthoc_d4") or {}
    if d4.get("never_entered_pools"):
        st.caption(f"{d4['never_entered_pools']:,} of {d4['cohort_pools']:,} pools had no trade at all after the "
                   "2-hour mark, so no position could be opened.")

    # ---------------------------------------------------------------- below the fold: the numbers
    st.subheader(f"The numbers · survivorship test · Solana · ${size:,.0f} · 30d hold")

    # ---------------------------------------------------------------- 2. step-down chart
    section("Win rate, step by step")
    W = 0.13  # half bar width, in step units
    bars = pd.DataFrame({"i": [0, 1, 2], "rate": [surv, allg, alln], "colour": [AMBER, STEP, STEP],
                         "value": [pct_plain(surv), pct_plain(allg), pct_plain(alln)],
                         "step": ["Alive pools only, before costs", "Add the pools that died",
                                  "Add fees, price impact and a 1-hour delay"]})
    bars["x0"], bars["x1"] = bars.i - W, bars.i + W
    cut = pd.DataFrame({"i": [1, 2], "top": [surv, allg], "bot": [allg, alln],
                        "pts": [f"−{100 * (surv - allg):.1f} pts", f"−{100 * (allg - alln):.1f} pts"],
                        "what": ["SURVIVORSHIP", "FEES + IMPACT + 1H DELAY"]})
    cut["bx"], cut["tx"], cut["from_x"] = cut.i - W - 0.07, cut.i - W - 0.11, cut.i - 1 + W
    cut["mid"] = (cut.top + cut.bot) / 2
    ys = alt.Scale(domain=[0, max(surv * 1.15, 0.05)])
    xs = alt.Scale(domain=[-0.55, 2.45])
    xaxis = alt.Axis(values=[0, 1, 2], title=None, grid=False, ticks=False, domainColor=BORDER, labelPadding=10,
                     labelColor=INK, labelFontSize=11, labelLimit=400,
                     labelExpr="datum.value == 0 ? ['ALIVE POOLS ONLY', 'BEFORE COSTS'] : datum.value == 1 ? "
                               "['+ DEAD POOLS', ''] : ['+ FEES, IMPACT', '+ 1H DELAY']")
    yaxis = alt.Axis(format=".0%", title=None, tickCount=4, gridColor="#1A1B1E", domain=False, ticks=False,
                     labelColor=GREY, labelFontSize=10)
    tip = [alt.Tooltip("step:N", title="Step"), alt.Tooltip("value:N", title="Win rate")]
    b = alt.Chart(bars)
    layers = [
        b.mark_bar().encode(x=alt.X("x0:Q", scale=xs, axis=xaxis), x2="x1:Q",
                            y=alt.Y("rate:Q", scale=ys, axis=yaxis), y2=alt.datum(0), color=alt.Color("colour:N", scale=None),
                            tooltip=tip),
        b.mark_text(dy=-9, fontSize=15, fontWeight=500, color=INK).encode(x=alt.X("i:Q", scale=xs),
                                                                          y=alt.Y("rate:Q", scale=ys),
                                                                          text="value:N"),
    ]
    c = alt.Chart(cut)
    layers += [
        c.mark_rule(color=GREY, strokeDash=[2, 3], opacity=0.6).encode(x=alt.X("from_x:Q", scale=xs), x2="bx:Q",
                                                                      y=alt.Y("top:Q", scale=ys)),
        c.mark_rule(color=RED, strokeWidth=1.5).encode(x=alt.X("bx:Q", scale=xs), y=alt.Y("top:Q", scale=ys),
                                                       y2="bot:Q"),
        c.mark_tick(color=RED, thickness=1.5, size=10, orient="horizontal").encode(
            x=alt.X("bx:Q", scale=xs), y=alt.Y("top:Q", scale=ys)),
        c.mark_tick(color=RED, thickness=1.5, size=10, orient="horizontal").encode(
            x=alt.X("bx:Q", scale=xs), y=alt.Y("bot:Q", scale=ys)),
        c.mark_text(align="right", dy=-7, fontSize=14, fontWeight=500, color=RED).encode(
            x=alt.X("tx:Q", scale=xs), y=alt.Y("mid:Q", scale=ys), text="pts:N"),
        c.mark_text(align="right", dy=9, fontSize=10, color=RED).encode(
            x=alt.X("tx:Q", scale=xs), y=alt.Y("mid:Q", scale=ys), text="what:N"),
    ]
    st.altair_chart(alt.layer(*layers).properties(height=330).configure_view(stroke=None)
                    .configure_axis(labelFont="IBM Plex Mono", titleFont="IBM Plex Mono")
                    .configure_text(font="IBM Plex Mono"), width="stretch")
    st.caption(f"Share of ${size:,.0f} trades with a return above zero. Amber: the survivor-only backtest. "
               "Red: what each correction removed.")

    # ---------------------------------------------------------------- 3. what was tested
    bullets = [
        f"**Rule.** Buy ${size:,.0f} of each sampled pool 2 hours after launch; sell 30 days later.",
        (f"**Cohort.** A sample of {len(uni):,} pools launched April–June 2025, dead ones included, from CoinGecko's "
         "on-chain API." if uni is not None else "**Cohort.** A sample of pools launched April–June 2025, dead ones "
         "included, from CoinGecko's on-chain API."),
        (f"**Why backtests miss it.** A live-pool search (megafilter) for their launch hour returns "
         f"{pct_plain(mf['dead']['share'])} of the dead pools." if mf else
         "**Why backtests miss it.** Live-pool searches return mostly live pools.")]
    st.markdown("\n".join(f"- {x}" for x in bullets))

    # ---------------------------------------------------------------- 4. statistical details (collapsed)
    with st.expander("Statistical detail"):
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
            + (f"- **Live-pool search.** A megafilter query for their launch hour returns "
               f"{pct_plain(mf['dead']['share'])} [{pct_plain(mf['dead']['ci_low'])}, "
               f"{pct_plain(mf['dead']['ci_high'])}] of dead pools and {pct_plain(mf['alive']['share'])} of live "
               "ones.\n" if mf else "")
            + f"- **The mean return.** The pre-registered primary metric is the mean return. It is dominated by "
            f"{fl['artefact']['trades_above_100x_gross']} trades with impossible prices and is not a return anyone "
            "could earn. It is shown in full, unchanged, in the next section.")
        if d4:
            r = {x["id"]: x for x in d4["rows"]}
            ub = r["e_no_impact"]["share"]
            st.markdown(":orange-badge[post-hoc · D4] Upper bound: with zero price impact on both entry and exit, the "
                        f"all-pool win rate is {pct_plain(ub)} (about 1 in {round(1 / ub)}) — still "
                        f"{d4['gap_pts_no_impact']:.0f} pts below the {pct_plain(d4['survivors_gross_on_time'])} "
                        "backtest.")
            st.caption(f"The bound buys and sells any size at the printed price, dust prints included. Beside it, "
                       f"depth from data we have: {pct_plain(r['a_exit_hour_volume']['share'])} (exit hour's volume) "
                       f"or {pct_plain(r['b_reserve_at_snapshot']['share'])} (reserve at snapshot); entry depth held "
                       f"to the exit: {pct_plain(r['c_entry_depth_held']['share'])}; pre-registered: "
                       f"{pct_plain(r['pre_registered']['share'])}. Same trades; only the depth at the fill changes. "
                       "These diagnostics were computed post-hoc, not blind, before D4 was written (10 Dec, prereg §9 "
                       "D4). D4 is the last post-hoc block.")
        provenance(data)

    # ---------------------------------------------------------------- 5. the mean, exactly as pre-registered
    with st.expander("Mean return as pre-registered, and why it misleads"):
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
            blotter(pd.DataFrame([{
                "pool": f"{r['pool_address'][:6]}…" + (" (exhibit)" if r.get("exhibit") else ""),
                "before the print": r["drain"], "print (UTC)": r["print_time_utc"],
                "print size": f"${r['print_usd']:,.2f}",
                "× last real close": f"{r['times_previous_close']:,}", "transaction": r["solscan_tx"]}
                for r in ac["pools"]]), right=["print size", "× last real close"], hide_index=True,
                column_config={"transaction": st.column_config.LinkColumn("TRANSACTION", display_text="Solscan")})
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
                              scale=alt.Scale(type="symlog"), axis=alt.Axis(format="%", gridColor="#1A1B1E")))
                  + wb.mark_rule(color=INK, strokeWidth=1.5).encode(x="lo:Q", x2="hi:Q")
                  + wb.mark_text(align="left", dx=8, dy=-14, color=INK).encode(x="level:Q", text="text:N"))
        st.altair_chart(wchart.properties(height=230).configure_view(stroke=None)
                        .configure_axis(labelFont="IBM Plex Mono", titleFont="IBM Plex Mono"),
                        width="stretch")
        tbl = prim.assign(label=prim.label.map(relabel),
                          level=[fmt_est(r.estimate, r.ci_low, r.ci_high, r.estimable, indicative=r.indicative)
                                 for r in prim.itertuples()],
                          change=[fmt_est(r.delta_estimate, r.delta_ci_low, r.delta_ci_high,
                                          bool(r.delta_estimable) if pd.notna(r.delta_estimable) else False)
                                  if r.step > 0 else "" for r in prim.itertuples()],
                          orders=[f"{pct(r.whisker_min)} … {pct(r.whisker_max)}" if pd.notna(r.whisker_min) else ""
                                  for r in prim.itertuples()])
        blotter(tbl[["label", "level", "change", "orders", "n"]].rename(
            columns={"orders": "range over the 6 orders", "n": "trades"}), signed=["level", "change"],
            right=["level", "change", "range over the 6 orders", "trades"], fmt={"trades": "{:,.0f}"},
            hide_index=True)
        s = shap[(shap.rule == "R4") & (shap.size_usd == size) & (shap.variant == "primary")]
        st.markdown("**Shapley shares** (average effect of each correction over the 6 orders)")
        blotter(pd.DataFrame({
            "Correction": s["label"],
            "Average effect [95% CI]": [fmt_est(r.shapley_estimate, r.shapley_ci_low, r.shapley_ci_high,
                                                r.shapley_estimable) for r in s.itertuples()],
            "Range over orders": [f"{pct(r.whisker_min)} … {pct(r.whisker_max)}" for r in s.itertuples()]}),
            signed=["Average effect [95% CI]"], right=["Average effect [95% CI]", "Range over orders"],
            hide_index=True)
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
