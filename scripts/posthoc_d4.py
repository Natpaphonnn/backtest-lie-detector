"""Post-hoc robustness check D4 (prereg §9 D4, written 10 Dec 2026 after the results were seen).

Question: how much does the pre-registered exit-depth model (Q = k × V24 / 2, prereg §5) drive the all-pool win rate
after all three corrections (R4, $500, k q50, net, 1 h late)? §10.4 flagged in advance that this proxy is circular
for dying pools (V24 → 0 ⇒ the modelled exit approaches −100%). The pre-registered trades and entries are unchanged;
only the depth (or price impact) used at the fill is swapped.

Cache-only (no API calls). Re-runs the committed engine, checks it reproduces the published trades exactly, then
writes ONE aggregate file, data/results/posthoc_d4.json (counts and shares only, no prices). Never touches the
pre-registered result files.

  .venv/bin/python scripts/posthoc_d4.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard.cache import Cache  # noqa: E402
from graveyard.costs import CostModel, execute_buy, execute_sell  # noqa: E402
from graveyard.engine import H, RULES, _arrays, _entry, _v24_before, backtest_pool  # noqa: E402
from graveyard.report import cost_model  # noqa: E402
from graveyard.universe import DATA_DAYS_AFTER_LAUNCH, decision_time  # noqa: E402

OUT = config.RESULTS_DIR / "posthoc_d4.json"
SIZE, LAG = 500.0, 1
ZERO_DEPTH_V24_USD = 1.0  # "no depth at exit": under $1 traded in the 24 h before the exit fill
VARIANTS = {
    "pre_registered": "Pre-registered: exit depth = k × 24 h volume before the fill (§5)",
    "a_exit_hour_volume": "Exit depth = k × 24 h volume including the exit hour's own trades",
    "b_reserve_at_snapshot": "Where the exit hour had no depth: depth = pool reserve at the snapshot / 2",
    "c_entry_depth_held": "Depth at exit = depth at entry (held for 30 days)",
    "d_no_exit_impact": "No price impact when selling (fees only)",
    "e_no_impact": "No price impact at all, buying or selling (fees only)",
}


def main() -> None:
    uni = pd.read_parquet(config.WORK_DIR / "universe.parquet")
    pub = pd.read_parquet(config.RESULTS_DIR / "trades_public.parquet")
    pub = pub[(pub.rule == "R4") & (pub.size_usd == SIZE) & (pub.lag_bars == LAG)].set_index("pool_address")
    cm = cost_model(json.loads((config.RESULTS_DIR / "calibration_age.json").read_text()), "q50")
    free = CostModel(k=1e18)  # effectively unlimited depth: fees only
    cache, rule = Cache(), RULES["R4"]

    def load(p: dict) -> pd.DataFrame | None:
        t0 = pd.Timestamp(p["pool_created_at"])
        s, e = t0.floor("h"), t0 + pd.Timedelta(DATA_DAYS_AFTER_LAUNCH, unit="D")
        return cache.read("ohlcv", f"{p['pool_address']}_hour1_{int(s.timestamp())}_{int(e.timestamp())}")

    wins = {k: 0 for k in VARIANTS}
    never_entered, n = 0, 0
    for p in uni.to_dict("records"):
        df = load(p)
        td = int(decision_time(pd.Timestamp(p["pool_created_at"])).timestamp())
        if df is None or df.empty or int(df["ts"].max()) < td:
            never_entered += 1
        if p["pool_address"] not in pub.index:
            continue
        n += 1
        tr = backtest_pool(p, df, rule, cm, SIZE, "last_price", LAG)
        if abs(tr["ret_net"] - pub.at[p["pool_address"], "ret_net"]) > 1e-12:
            sys.exit(f"engine does not reproduce the published trade for {p['pool_address']}")
        ts, o, h, c, vc = _arrays(df)
        f, _, t0s, v24_in, age_in = _entry(p, ts, o, h, c, vc, rule, LAG)
        fee = p.get("pool_fee_pct")
        buy = execute_buy(SIZE, o[f], v24_in, fee, cm, age_in)
        mid, fill_t = tr["exit_mid"], int(pd.Timestamp(tr["exit_ts"]).timestamp())
        at_open = not tr["stopped_trading_before_exit"]
        age_out, v24_out = (fill_t - t0s) / H, _v24_before(ts, vc, fill_t)

        def net(q: float) -> float:
            g = max(0.0, buy.tokens * mid)
            s_ = g - g * cm.fee_frac(fee)
            out = s_ if q == float("inf") else (s_ * q / (q + s_) if q > 0 else 0.0)
            return max(0.0, out - cm.network_fee_usd) / SIZE - 1.0

        reserve = p.get("now_reserve_usd")
        q_b = (reserve / 2.0 if reserve == reserve and reserve is not None else 0.0) \
            if v24_out < ZERO_DEPTH_V24_USD else cm.quote_reserve(v24_out, age_out)
        b_free = execute_buy(SIZE, o[f], 1.0, fee, free)
        r = {"pre_registered": tr["ret_net"],
             "a_exit_hour_volume": net(cm.quote_reserve(_v24_before(ts, vc, fill_t + H) if at_open else v24_out, age_out)),
             "b_reserve_at_snapshot": net(q_b),
             "c_entry_depth_held": net(cm.quote_reserve(v24_in, age_in)),
             "d_no_exit_impact": net(float("inf")),
             "e_no_impact": execute_sell(b_free.tokens, mid, 1.0, fee, free).usd / SIZE - 1.0}
        for k, v in r.items():
            wins[k] += int(v > 0)

    lead = json.loads((config.RESULTS_DIR / "fourth_lie.json").read_text())["lead_win_rates"]
    surv = lead["survivors_gross_on_time"]["estimate"]
    if wins["pre_registered"] != round(lead["all_after_corrections"]["estimate"] * n) or n != len(pub):
        sys.exit("pre-registered count does not match fourth_lie.json")
    rows = [{"id": k, "label": v, "wins": wins[k], "n": n, "share": wins[k] / n} for k, v in VARIANTS.items()]
    out = {"deviation": "D4", "written": "2026-12-10", "post_hoc": True,
           "scope": "R4, $500, k q50, all pools, net, 1 h late; the 9,494 pre-registered paired executable trades",
           "question": "How much does the pre-registered exit-depth model drive the all-pool win rate after all three "
                       "corrections? (§10.4 flagged the proxy as circular for dying pools before any backtest.)",
           "rows": rows, "survivors_gross_on_time": surv,
           "gap_pts_no_impact": 100 * (surv - wins["e_no_impact"] / n),
           "never_entered_pools": never_entered, "cohort_pools": int(len(uni)),
           "never_entered_note": "Cohort pools with no trade at or after the first decision time (launch hour + 2 h): "
                                 "no entry is possible, so they are outside every backtest (prereg §5, engine)."}
    OUT.write_text(json.dumps(out, indent=1))
    for r_ in rows:
        print(f"{r_['share']:7.2%}  {r_['wins']:5d}  {r_['label']}")
    print(f"survivors gross on time {surv:.1%}; gap to no-impact {out['gap_pts_no_impact']:.1f} pts; "
          f"never entered {never_entered:,} of {len(uni):,}")


if __name__ == "__main__":
    main()
