"""The release check must catch every placeholder (so nothing fake ships). The real check is marked `release`
and runs with `pytest -m release` before the repo goes public."""
import subprocess
import sys

import pytest

from scripts.check_release import ROOT, problems


def test_checker_flags_placeholders_and_template_numbers(tmp_path):
    text = "naive {{RESULT_NAIVE}} per trade\nhonest is Y% and +X% here\nTODO fill\n![s](docs/none.png)\n"
    found = problems(text, tmp_path)
    assert any("{{RESULT_NAIVE}}" in p for p in found)
    assert any("Y%" in p for p in found) and any("X%" in p for p in found)
    assert any("TODO" in p for p in found) and any("missing image" in p for p in found)


def test_checker_accepts_real_numbers(tmp_path):
    (tmp_path / "a.png").write_bytes(b"x")
    assert problems("honest −12.3% [−20.1%, −4.0%], 95% CI, n = 312 · 0.25% fee\n![a](a.png)\n", tmp_path) == []


def test_script_exits_nonzero_on_placeholder(tmp_path):
    f = tmp_path / "x.md"
    f.write_text("value {{RESULT_A}}\n")
    r = subprocess.run([sys.executable, str(ROOT / "scripts/check_release.py"), str(f)], capture_output=True, text=True)
    assert r.returncode == 1 and "do not ship" in r.stdout


@pytest.mark.release
def test_release_ready():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/check_release.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
