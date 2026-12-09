"""Release check: FAILS (exit 1) while any placeholder, template number or missing screenshot remains in the
public-facing texts, so nothing fake can ship. Run before making the repo public / recording / posting:

  .venv/bin/python scripts/check_release.py            # README.md, notes/DEMO_SCRIPT.md, notes/X_POST.md
  .venv/bin/python scripts/check_release.py FILE ...   # specific files
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FILES = ("README.md", "notes/DEMO_SCRIPT.md", "notes/X_POST.md")
PATTERNS = {
    "placeholder": re.compile(r"\{\{[^{}]*\}\}"),
    "template number": re.compile(r"(?<![A-Za-z0-9_])[A-Z]%"),   # X%, Y%, N% ...
    "todo": re.compile(r"\b(TODO|TBD|FIXME)\b"),
    "repo placeholder": re.compile(r"<this repo>"),
}
IMAGE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")


def problems(text: str, base: Path | None = None) -> list[str]:
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        for name, pat in PATTERNS.items():
            for m in pat.finditer(line):
                out.append(f"line {i}: {name}: {m.group(0)}")
        if base is not None:
            for m in IMAGE.finditer(line):
                if not m.group(1).startswith("http") and not (base / m.group(1)).exists():
                    out.append(f"line {i}: missing image: {m.group(1)}")
    return out


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv] or [ROOT / f for f in DEFAULT_FILES]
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
