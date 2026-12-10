"""FABLE R4 / prereg D3: tables derived from the pre-registered result files (no rerun, no trimming).

win_rate_table.csv replaces the mean-based haircut.csv; fourth_lie.json holds the lead win rates with their grid
cells, the last-print artefact counts, the exhibit trade and the k sensitivity of hit rate and median.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .lies import win_rate_table

ARTEFACT_X = 100.0  # gross return above 100x = "impossible print" count in D3
AFTER_ALL = "after all three corrections (pre-registered)"


def cell(g: pd.DataFrame, universe: str, costs: bool, lag: int, metric: str = "hit", rule: str = "R4",
         size: float = 500.0, kq: str = "q50") -> dict:
    sel = g[(g.rule == rule) & (g.size_usd == size) & (g.k_q == kq) & (g["drop"] == "0") & (g.universe == universe)
            & (g.costs == costs) & (g.lag_bars == lag) & (g.metric == metric)]
    if not len(sel):
        return {"estimate": float("nan"), "ci_low": float("nan"), "ci_high": float("nan"), "n": 0,
                "estimable": False, "cell": None}
    c = sel.iloc[0]
    return {"estimate": float(c.estimate), "ci_low": float(c.ci_low), "ci_high": float(c.ci_high), "n": int(c.n),
            "estimable": bool(c.estimable),
            "cell": {"rule": rule, "size_usd": size, "k_q": kq, "drop": "0", "universe": universe,
                     "costs": "net" if costs else "gross", "lag_bars": lag, "metric": metric}}


def derive_r4(res: Path, no_candle: dict | None = None, statements: dict | None = None) -> dict:
    """Write win_rate_table.csv and fourth_lie.json from grid / trades_public / headline in `res`; remove
    haircut.csv; optionally replace headline.json statements (wording only, numbers unchanged)."""
    res = Path(res)
    g = pd.read_parquet(res / "grid.parquet")
    tp = pd.read_parquet(res / "trades_public.parquet")
    hl_path = res / "headline.json"
    hl = json.loads(hl_path.read_text())
    size = float(hl.get("headline_size_usd", 500.0))
    win_rate_table(g).to_csv(res / "win_rate_table.csv", index=False)
    (res / "haircut.csv").unlink(missing_ok=True)
    lead = {"survivors_gross_on_time": cell(g, "survivors", False, 0, size=size),
            "all_gross_on_time": cell(g, "all", False, 0, size=size),
            "all_after_corrections": cell(g, "all", True, 1, size=size),
            "survivors_after_corrections": cell(g, "survivors", True, 1, size=size),
            "gap_gross_on_time": cell(g, "gap", False, 0, size=size),
            "gap_after_corrections": cell(g, "gap", True, 1, size=size),
            "median_all_gross_on_time": cell(g, "all", False, 0, "median", size=size),
            "median_survivors_gross_on_time": cell(g, "survivors", False, 0, "median", size=size)}
    r4 = tp[(tp.rule == "R4") & (tp.size_usd == size)]
    g0, g1 = r4[r4.lag_bars == 0], r4[r4.lag_bars == 1]
    big = g0[g0.ret_gross > ARTEFACT_X]
    ex = g1.sort_values("ret_net", ascending=False).iloc[0] if len(g1) else None
    ksens = {f"{m}_{u}_{'net_1h' if c else 'gross_on_time'}": {k: cell(g, u, c, lag, m, size=size, kq=k)["estimate"]
                                                               for k in ("q25", "q50", "q75")}
             for m in ("hit", "median") for u in ("survivors", "all") for c, lag in ((False, 0), (True, 1))}
    path = res / "fourth_lie.json"
    if no_candle is None and path.exists():
        no_candle = json.loads(path.read_text()).get("no_candle_after_T_d")
    out = {"lead_win_rates": lead,
           "artefact": {"rule": "R4", "size_usd": size, "view": "gross, on time",
                        "threshold": f"gross return > {ARTEFACT_X:g}x", "trades_above_100x_gross": int(len(big)),
                        "of_which_dead_today": int((~big.alive).sum()), "trades": int(len(g0))},
           "exhibit_trade": None if ex is None else {"pool_address": ex.pool_address, "rule": "R4", "size_usd": size, "lag_bars": 1,
                             "reason": "largest net return " + AFTER_ALL,
                             "ret_gross": float(ex.ret_gross), "ret_net": float(ex.ret_net),
                             "exit_reason": ex.exit_reason, "entry_ts": str(ex.entry_ts), "exit_ts": str(ex.exit_ts),
                             "alive": bool(ex.alive)},
           "k_sensitivity_hit_median": ksens, "renamed": {"honest": AFTER_ALL},
           "no_candle_after_T_d": no_candle}
    path.write_text(json.dumps(out, indent=2, default=str))
    if statements is not None:
        hl["statements"] = {**statements}
        hl_path.write_text(json.dumps(hl, indent=2))
    return out
