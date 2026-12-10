"""Release check: FAILS (exit 1) while any placeholder, template number or missing screenshot remains in the
public-facing texts, so nothing fake can ship, and while any line quotes a mean return outside its pre-registered
framing (prereg D3: the mean is dominated by last-print exits). Run before making the repo public / recording / posting:

  .venv/bin/python scripts/check_release.py            # README.md + DEMO_SCRIPT / X_POST / SUBMIT_FORM if present
  .venv/bin/python scripts/check_release.py FILE ...   # specific files
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FILES = ("README.md",)
# internal release notes: checked when present (the public repo does not carry X_POST / SUBMIT_FORM)
OPTIONAL_FILES = ("notes/DEMO_SCRIPT.md", "notes/X_POST.md", "notes/SUBMIT_FORM.md")
PATTERNS = {
    "placeholder": re.compile(r"\{\{[^{}]*\}\}"),
    "template number": re.compile(r"(?<![A-Za-z0-9_])[A-Z]%"),   # X%, Y%, N% ...
    "todo": re.compile(r"\b(TODO|TBD|FIXME)\b"),
    "repo placeholder": re.compile(r"<this repo>"),
}
# FABLE R4 Q4/Q5 + prereg D3: the mean is dominated by last-print exits, so no public text may quote a mean return
# except where the same line frames it as the pre-registered mean; "honest" must not label any number.
MEAN_WORD = re.compile(r"\b(mean|average|avg|per trade|a trade|/trade)\b", re.I)
PCT = re.compile(r"\d\s*%|\bpercent\b|\{\{RESULT_[A-Z0-9_]*(NAIVE|HONEST|MEAN|STEP|HAIRCUT)[A-Z0-9_]*\}\}", re.I)
MEAN_FIGURES = re.compile(r"1,?830\s*%|1,?222\s*%|12,?386,?737|1,?762\s*%|twelve million")
FRAMED = re.compile(r"pre-registered", re.I)
HONEST_NUM = re.compile(r"\bhonest\b[^.\n]*(\d\s*%|\{\{)", re.I)
IMAGE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")


def problems(text: str, base: Path | None = None) -> list[str]:
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        for name, pat in PATTERNS.items():
            for m in pat.finditer(line):
                out.append(f"line {i}: {name}: {m.group(0)}")
        framed = bool(FRAMED.search(line))
        if MEAN_WORD.search(line) and PCT.search(line) and not framed:
            out.append(f"line {i}: mean-return claim: {line.strip()[:80]}")
        elif MEAN_FIGURES.search(line) and not framed:
            out.append(f"line {i}: mean-return figure: {MEAN_FIGURES.search(line).group(0)}")
        if HONEST_NUM.search(line):
            out.append(f"line {i}: 'honest' labels a number (renamed in D3)")
        if base is not None:
            for m in IMAGE.finditer(line):
                if not m.group(1).startswith("http") and not (base / m.group(1)).exists():
                    out.append(f"line {i}: missing image: {m.group(1)}")
    return out


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv] or ([ROOT / f for f in DEFAULT_FILES]
                                        + [ROOT / f for f in OPTIONAL_FILES if (ROOT / f).exists()])
    bad = 0
    for f in files:
        if not f.exists():
            print(f"{f}: MISSING FILE")
            bad += 1
            continue
        for p in problems(f.read_text(), f.parent):
            print(f"{f.relative_to(ROOT) if f.is_relative_to(ROOT) else f}: {p}")
            bad += 1
    print("check_release: OK" if not bad else f"check_release: {bad} problem(s) — do not ship")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
