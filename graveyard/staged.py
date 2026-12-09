"""Staged universe pull with the pre-registered stopping rule (prereg §12.2, §12.7).

Per stage: scan 200 new one-minute windows -> resolve new pools (pools/multi) -> pre-T_d qualification (§12.1)
-> eligibility for every new candidate (no cap) -> provisional D1 label + R4 entry check at both lags ($500).
N = eligible provisional-D1 survivors whose R4 entry is executable at $500 under lag 0 and lag 1.
Stop at N >= 100, 1,400 windows or 120k universe-building calls (checked at the end of each stage).

Only labels and entry-time fields are used between stages: no exit is simulated and no return is computed.
After the stop: S = end of the last stage; all labels are taken once at S; then megafilter visibility (§11.10a),
pre-T_d minute activity (§12.4) and the SOL reference pool (§11.10b).

Resumable: API responses are cached; progress and call counts are checkpointed to <work>/staged/state.json.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

from . import universe as U
from .costs import CostModel
from .engine import RULES, entry_check
from .fetch import Fetcher
from .pipeline import (eligible, naive_universe_share, pre_td_activity, provisional_alive, qualify, resolve,
                       scan_windows, sol_reference, survival)

log = logging.getLogger(__name__)
CHUNK = 100  # candidates per eligibility checkpoint


class StagedPull:
    def __init__(self, f: Fetcher, work: Path, cm: CostModel, size_usd: float = 500.0,
                 max_windows: int = U.MAX_WINDOWS, max_calls: int = U.MAX_BUILD_CALLS,
                 target: int = U.TARGET_SURVIVORS, stage_windows=None, k_version: str = "v2.2"):
        self.f, self.cm, self.size, self.k_version = f, cm, size_usd, k_version
        self.max_windows, self.max_calls, self.target = max_windows, max_calls, target
        self.stage_windows = stage_windows or U.stage_windows
        self.dir = Path(work) / "staged"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        self.state = (json.loads(self.state_path.read_text()) if self.state_path.exists()
                      else {"stages": [], "calls_total": 0, "stopped": None, "S": None, "calls_after_stop": 0})
        self._calls_seen = f.client.calls_made

    # ------------------------------------------------------------------ bookkeeping
    def _tick(self, phase: str = "build") -> None:
        new = self.f.client.calls_made - self._calls_seen
        self._calls_seen = self.f.client.calls_made
        self.state["calls_total"] += new
        if phase == "final":
            self.state["calls_after_stop"] += new
        self.state_path.write_text(json.dumps(self.state, indent=2, default=str))

    def _read(self, name: str) -> pd.DataFrame:
        p = self.dir / f"{name}.parquet"
        return pd.read_parquet(p) if p.exists() else pd.DataFrame()

    def _write(self, name: str, df: pd.DataFrame) -> None:
        df.to_parquet(self.dir / f"{name}.parquet", index=False)

    @property
    def build_calls(self) -> int:
        """Calls counted toward the 120k cap, incl. calls made outside this process (prereg §13.4)."""
        return self.state["calls_total"] - self.state["calls_after_stop"] + self.state.get("calls_external", 0)

    @property
    def windows_drawn(self) -> int:
        return sum(s["windows"] for s in self.state["stages"])

    # ------------------------------------------------------------------ one stage
    def run_stage(self, stage: int) -> dict:
        f = self.f
        windows = self.stage_windows(stage)
        seen_s, n_trunc = scan_windows(f, windows)
        seen = pd.concat([self._read("seen"), seen_s], ignore_index=True).drop_duplicates(
            ["pool_address", "window_start"])
        self._write("seen", seen)
        self._tick()

        meta = self._read("meta")
        unresolved = set(self._read("unresolved").get("pool_address", pd.Series(dtype=str)))
        known = set(meta.get("pool_address", pd.Series(dtype=str))) | unresolved
        new_meta, new_unres = resolve(f, seen_s["pool_address"], known)
        if len(new_meta):
            meta = pd.concat([meta, new_meta], ignore_index=True).drop_duplicates("pool_address")
            self._write("meta", meta)
        if new_unres:
            dex = seen_s.drop_duplicates("pool_address").set_index("pool_address")["pool_dex"]
            u = pd.DataFrame({"pool_address": new_unres, "pool_dex": [dex.get(a) for a in new_unres], "stage": stage})
            self._write("unresolved", pd.concat([self._read("unresolved"), u], ignore_index=True))
        self._tick()

        cand = qualify(seen, meta)
        ulog_df = self._read("ulog")
        done = set(ulog_df.get("pool_address", pd.Series(dtype=str)))
        new_cand = cand[~cand["pool_address"].isin(done)] if len(cand) else cand
        elig = self._read("eligible")
        n_new_elig = 0
        for i in range(0, len(new_cand), CHUNK):
            part = new_cand.iloc[i:i + CHUNK]
            ulog = U.UniverseLog()
            e = eligible(f, part, None, ulog)
            if len(e):
                e = e.reset_index(drop=True)
                e["prov_alive"] = provisional_alive(f, e).to_numpy()
                for lag in (0, 1):
                    e[f"exec_lag{lag}"] = [self._executable(row, lag) for row in e.to_dict("records")]
                e["stage"] = stage
                elig = pd.concat([elig, e], ignore_index=True).drop_duplicates("pool_address", keep="last")
                n_new_elig += len(e)
                self._write("eligible", elig)
            ulog_df = pd.concat([ulog_df, ulog.frame().assign(stage=stage)], ignore_index=True)
            self._write("ulog", ulog_df)
            self._tick()

        n = int((elig["prov_alive"] & elig["exec_lag0"] & elig["exec_lag1"]).sum()) if len(elig) else 0
        rec = {"stage": stage, "windows": len(windows), "windows_cum": self.windows_drawn + len(windows),
               "seen_rows": int(len(seen_s)), "truncated_windows": int(n_trunc), "new_resolved": int(len(new_meta)),
               "new_unresolved": len(new_unres), "new_candidates": int(len(new_cand)),
               "new_eligible": n_new_elig, "eligible_cum": int(len(elig)),
               "eligible_by_stratum": ({k: int(v) for k, v in elig.groupby("stratum").size().items()}
                                       if len(elig) else {}),
               "N_survivors_executable_both_lags": n, "k_version": self.k_version,
               "finished_at": pd.Timestamp.now(tz="UTC").isoformat()}
        self.state["stages"].append(rec)
        rec["build_calls_cum"] = self.build_calls
        self._tick()
        log.info("stage %d: %s", stage, rec)
        return rec

    def _executable(self, pool: dict, lag: int) -> bool:
        """R4 entry at `lag`, executable at the stopping-rule size. Entry-time fields only."""
        t0 = pd.Timestamp(pool["pool_created_at"])
        o = self.f.ohlcv_window(pool["pool_address"], t0.floor("h"),
                                t0 + pd.Timedelta(days=U.DATA_DAYS_AFTER_LAUNCH))
        e = entry_check(pool, o, RULES["R4"], self.cm, self.size, lag)
        return bool(e and e["executable"])

    def count_n(self, upto_stage: int | None = None) -> int:
        """Prereg §13.5: N recounted with THIS pull's k (self.cm) over the eligible pools of stages <= upto_stage.
        Provisional labels and entry-time fields only (cached candles); no exit, no return."""
        elig = self._read("eligible")
        if not len(elig):
            return 0
        if upto_stage is not None:
            elig = elig[elig["stage"] <= upto_stage]
        rows = elig[elig["prov_alive"].astype(bool)].to_dict("records")
        return int(sum(self._executable(r, 0) and self._executable(r, 1) for r in rows))

    def trim_incomplete(self) -> dict:
        """Prereg §13.5: drop rows of a stage that never finished (its windows are not counted as drawn).
        The next run_stage() redoes that stage from the cache."""
        done = len(self.state["stages"])
        allowed = [pd.Timestamp(t) for s in range(1, done + 1) for t in self.stage_windows(s)]
        dropped = {}
        seen = self._read("seen")
        if len(seen):
            keep = pd.to_datetime(seen["window_start"], utc=True).isin(allowed)
            if (~keep).any():
                dropped["seen"] = int((~keep).sum())
                self._write("seen", seen[keep])
        for name in ("eligible", "ulog", "unresolved"):
            df = self._read(name)
            if len(df) and "stage" in df and (df["stage"] > done).any():
                dropped[name] = int((df["stage"] > done).sum())
                self._write(name, df[df["stage"] <= done])
        if dropped:
            log.info("trimmed incomplete stage %d: %s", done + 1, dropped)
        return dropped

    # ------------------------------------------------------------------ stopping rule
    def stop_reason(self) -> str | None:
        if not self.state["stages"]:
            return None
        last = self.state["stages"][-1]
        # §13.5: the stopping count uses the k this pull runs with, recounted (the logged N may be from an older k)
        last["N_current_k"] = self.count_n(last["stage"])
        last["k_version_current"] = self.k_version
        if last["N_current_k"] >= self.target:
            return f"N >= {self.target}"
        if self.windows_drawn >= self.max_windows:
            return f"windows >= {self.max_windows}"
        if self.build_calls >= self.max_calls:
            return f"calls >= {self.max_calls}"
        return None

    def run(self) -> dict:
        if self.state["stopped"] is None:
            self.trim_incomplete()
        while self.state["stopped"] is None:
            reason = self.stop_reason()
            if reason:
                self.state["stopped"] = reason
                self.state["S"] = self.state["stages"][-1]["finished_at"]  # §12.7: end of the last stage
                self._tick()
                break
            self.run_stage(len(self.state["stages"]) + 1)
        return self.state

    # ------------------------------------------------------------------ after the stop
    def finalize(self, sol_window: tuple[pd.Timestamp, pd.Timestamp] | None = None) -> pd.DataFrame:
        if self.state["stopped"] is None:
            raise RuntimeError("finalize() before the stopping rule fired")
        f = self.f
        S = pd.Timestamp(self.state["S"])
        elig = self._read("eligible").drop(columns=["prov_alive", "exec_lag0", "exec_lag1"], errors="ignore")
        # clusters from the earliest qualifying window over ALL windows drawn (§12.1)
        cand = qualify(self._read("seen"), self._read("meta")).set_index("pool_address")
        elig["window_start"] = elig["pool_address"].map(cand["window_start"])
        elig["cluster"] = elig["stratum"] + "|" + pd.to_datetime(elig["window_start"], utc=True).map(
            lambda t: t.isoformat())
        uni_path = self.dir / "universe_labelled.parquet"
        if uni_path.exists():
            uni = pd.read_parquet(uni_path)
        else:
            uni = survival(f, elig, snapshot=S)
            uni.to_parquet(uni_path, index=False)
        self._tick("final")
        if "in_megafilter" not in uni:
            uni = naive_universe_share(f, uni)
            uni.to_parquet(uni_path, index=False)
            self._tick("final")
        if "active_minutes_pre_td" not in uni:
            uni["active_minutes_pre_td"] = pre_td_activity(f, uni).to_numpy()
            uni.to_parquet(uni_path, index=False)
            self._tick("final")
        uni["windows_drawn"] = self.windows_drawn
        if sol_window is not None and not (self.dir / "sol_ohlcv.parquet").exists():
            addr, sol = sol_reference(f, *sol_window)
            sol.to_parquet(self.dir / "sol_ohlcv.parquet", index=False)
            self.state["sol_reference_pool"] = addr
            self._tick("final")
        return uni

    def public_summary(self) -> dict:
        """Counts only (no prices): stage table, stop reason, S, truncated windows, unresolved pools."""
        unres = self._read("unresolved")
        return {"stages": self.state["stages"], "stopped": self.state["stopped"], "snapshot_S": self.state["S"],
                "windows_drawn": self.windows_drawn, "build_calls": self.build_calls,
                "calls_after_stop": self.state["calls_after_stop"],
                "truncated_windows": sum(s["truncated_windows"] for s in self.state["stages"]),
                "unresolved_pools": int(len(unres)),
                "usdc_usdt_quoted_pools": 0,  # §12.6: unreachable through wSOL trades, zero by design
                "rule": "prereg §12.2: stop at N >= 100, 1,400 windows or 120k calls"}
