"""Fill the {{RESULT_*}} slots in README.md, notes/DEMO_SCRIPT.md and notes/X_POST.md from data/results (aggregates
only). URL / wallet slots ({{LIVE_APP_URL}}, {{DEMO_VIDEO_URL}}, {{REPO_URL}}, {{DEMO_WALLET}}) are left for the
release. Win-rate slots only: no mean-return slot exists (FABLE R4 Q4 / prereg D3).

  .venv/bin/python scripts/fill_results.py           # dry run: print the values and any slot it cannot fill
  .venv/bin/python scripts/fill_results.py --write   # fill in place
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from graveyard import config  # noqa: E402

FILES = ("README.md", "notes/DEMO_SCRIPT.md", "notes/X_POST.md", "notes/SUBMIT_FORM.md")
SLOT = re.compile(r"\{\{(RESULT_[A-Z0-9_]+)\}\}")
_W = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
      "seventeen eighteen nineteen").split()
_T = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def words(n: int) -> str:
    if n < 20:
        return _W[n]
    if n < 100:
        return _T[n // 10] + ("" if n % 10 == 0 else "-" + _W[n % 10])
    return f"{n:,}"


def posthoc_values(res: Path) -> dict[str, str]:
    ph = res / "headline_posthoc.json"
    if not ph.exists():
        return {}
    h = json.loads(ph.read_text())
    rows = {r["bracket_end"]: r for r in h["rows"]}
    k = "share winning, all pools, after all three corrections"
    return {"RESULT_POSTHOC_STRANDED": f"{100 * h['stranded_share']['1']:.1f}%",
            "RESULT_POSTHOC_WIN_LOW": f"{100 * rows['low'][k]:.1f}%",
            "RESULT_POSTHOC_WIN_HIGH": f"{100 * rows['high'][k]:.1f}%"}


def values(res: Path) -> dict[str, str]:
    fl = json.loads((res / "fourth_lie.json").read_text())
    hl = json.loads((res / "headline.json").read_text())
    lead, a, mf = fl["lead_win_rates"], fl["artefact"], hl["megafilter_finding"]
    uni = pd.read_parquet(res / "universe_public.parquet", columns=["alive"])
    p = lambda x, d=1: f"{100 * x:.{d}f}%"  # noqa: E731
    surv, allg, alln = (lead[k]["estimate"] for k in ("survivors_gross_on_time", "all_gross_on_time",
                                                      "all_after_corrections"))
    gg = lead["gap_gross_on_time"]
    br = pd.read_parquet(res / "bracket.parquet")
    b = br[(br.rule == "R4") & (br.size_usd == hl["headline_size_usd"]) & (br.bound == "net_dead_minus_100")].iloc[0]
    wf = pd.read_parquet(res / "waterfall.parquet")
    f1 = wf[(wf.variant == "primary") & (wf.rule == "R4") & (wf.size_usd == hl["headline_size_usd"])
            & (wf.kind == "fragility") & wf.label.str.contains("1%")].iloc[0]
    ph = res / "headline_posthoc.json"
    posthoc = (json.loads(ph.read_text()).get("demo_line") if ph.exists() else None) or (
        f'"Take out the top 1% of trades and the pre-registered mean is {100 * f1.estimate:+.1f}%. The fourth lie '
        'is that large."'.replace(f"{100 * f1.estimate:+.1f}", f"{100 * f1.estimate:+.1f}".replace("-", "−")))
    n_tr = lead["all_after_corrections"]["n"]
    ss = json.loads((res / "sampling_summary.json").read_text())
    calls = int(ss.get("build_calls", 0)) + int(ss.get("calls_after_stop", 0))
    return {
        "RESULT_N_TRADES": f"{n_tr:,}", "RESULT_N_TRADES_WORDS": f"{n_tr:,}",
        "RESULT_N_TRADES_ALIVE": str(lead["survivors_gross_on_time"]["n"]),
        "RESULT_COHORT_N": f"{len(uni):,}", "RESULT_ALIVE_N": str(int(uni.alive.sum())),
        "RESULT_WIN_ALIVE": p(surv), "RESULT_WIN_ALL_GROSS": p(allg), "RESULT_WIN_ALL_NET": p(alln),
        "RESULT_ONE_IN_ALIVE": str(round(1 / surv)), "RESULT_ONE_IN_NET": str(round(1 / alln)),
        "RESULT_ONE_IN_ALIVE_WORDS": words(round(1 / surv)), "RESULT_ONE_IN_NET_WORDS": words(round(1 / alln)),
        "RESULT_GAP_GROSS": f"{100 * gg['estimate']:+.1f} pp [{100 * gg['ci_low']:+.1f}, {100 * gg['ci_high']:+.1f}]",
        "RESULT_MEDIAN_ALL_GROSS": f"{100 * lead['median_all_gross_on_time']['estimate']:+.0f}%".replace("-", "−"),
        "RESULT_STOPPED_SHARE": p(hl["share_stopped_before_exit"]),
        "RESULT_STOPPED_SHARE_ROUND": p(hl["share_stopped_before_exit"], 0),
        "RESULT_ARTEFACT_N": str(a["trades_above_100x_gross"]), "RESULT_ARTEFACT_DEAD": str(a["of_which_dead_today"]),
        "RESULT_MEGAFILTER_DEAD_SHARE": p(mf["dead"]["share"]), "RESULT_MEGAFILTER_ALIVE_SHARE": p(mf["alive"]["share"]),
        "RESULT_MEGAFILTER_DEAD_SHARE_ROUND": p(mf["dead"]["share"], 0),
        "RESULT_NOT_EXECUTABLE_500": p(hl["not_executable_share_at_500"]),
        "RESULT_BRACKET_LOSS": f"{abs(100 * b.estimate):.0f}%",
        "RESULT_POSTHOC_LINE": posthoc,
        **posthoc_values(res),
        "RESULT_MEGAFILTER_DEAD_N": f"{mf['dead']['n']:,}", "RESULT_MEGAFILTER_DEAD_K": str(mf["dead"]["k"]),
        "RESULT_MEGAFILTER_ALIVE_N": str(mf["alive"]["n"]), "RESULT_MEGAFILTER_ALIVE_K": str(mf["alive"]["k"]),
        "RESULT_SNAPSHOT_DATE": str(mf.get("queried", "")),
        "RESULT_API_CALLS": f"{calls:,} for the cohort, labels and candles (plus about 2,800 for probes)",
    }


def main(argv: list[str]) -> int:
    v = values(config.RESULTS_DIR)
    missing = set()
    for f in FILES:
        path = ROOT / f
        if not path.exists():
            continue
        text = path.read_text()
        missing |= {m for m in SLOT.findall(text) if m not in v}
        if "--write" in argv:
            path.write_text(SLOT.sub(lambda m: v.get(m.group(1), m.group(0)), text))
    for k, x in v.items():
        print(f"{k:38s} {x}")
    if missing:
        print("cannot fill:", ", ".join(sorted(missing)))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
