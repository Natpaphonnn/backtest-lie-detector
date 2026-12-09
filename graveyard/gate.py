"""Run gate (prereg §12 / FABLE R3): backtests run only from a commit that contains the newest prereg tag,
and that tag must be at least prereg-v2.3 (§13: k recalibrated before any backtest)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

MIN_TAG = (2, 3)


def _version(tag: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"prereg-v(\d+(?:\.\d+)*)", tag)
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def newest_prereg_tag(tags) -> str | None:
    vs = [(v, t) for t in tags if (v := _version(t)) is not None]
    return max(vs)[1] if vs else None


def check_gate(repo: Path) -> str:
    """Return the newest prereg tag; raise SystemExit if the gate fails."""
    def git(*a) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True)

    tag = newest_prereg_tag(git("tag", "-l", "prereg-v*").stdout.split())
    if tag is None or _version(tag) < MIN_TAG:
        raise SystemExit(f"run gate: newest prereg tag is {tag}; prereg-v{MIN_TAG[0]}.{MIN_TAG[1]} or later required")
    if git("merge-base", "--is-ancestor", tag, "HEAD").returncode != 0:
        raise SystemExit(f"run gate: HEAD does not contain {tag}")
    return tag
