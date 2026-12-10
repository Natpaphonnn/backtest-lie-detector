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
    assert problems("share winning 3.6% [2.9%, 4.4%], 95% CI, n = 312 · 0.25% fee\n![a](a.png)\n", tmp_path) == []


def test_script_exits_nonzero_on_placeholder(tmp_path):
    f = tmp_path / "x.md"
    f.write_text("value {{RESULT_A}}\n")
    r = subprocess.run([sys.executable, str(ROOT / "scripts/check_release.py"), str(f)], capture_output=True, text=True)
    assert r.returncode == 1 and "do not ship" in r.stdout


@pytest.mark.parametrize("line", [
    "Naive hold: +1,222% per trade.",                       # mean figure + per trade
    "the average trade returns +1,830%",                    # mean word + %
    "Naive hold: {{RESULT_NAIVE_R4}}/trade.",               # old mean slot
    "Drop the 5 best trades and the honest number is 627%.",  # 'honest' labels a number
    "it came out at plus twelve million percent",           # spelled-out mean figure
])
def test_checker_flags_mean_return_claims(line):
    assert problems(line), line


@pytest.mark.parametrize("line", [
    "With the dead pools added, the pre-registered mean came out at plus twelve million percent.",
    "Book a dead pool as a total loss and the pre-registered mean says the average trade loses 74%.",
    "Pools still alive today: 33.6% of trades make money.",
])
def test_checker_allows_win_rates_and_framed_means(line):
    assert problems(line) == [], problems(line)


def test_demo_and_post_have_no_mean_claims():
    """Only slot/URL problems may remain in the public texts; never a mean-return claim (R4 FIX 5)."""
    for f in ("README.md", "notes/DEMO_SCRIPT.md", "notes/X_POST.md", "notes/SUBMIT_FORM.md"):
        if not (ROOT / f).exists():
            continue
        bad = [x for x in problems((ROOT / f).read_text()) if "mean-return" in x or "'honest'" in x]
        assert not bad, (f, bad)


@pytest.mark.release
def test_release_ready():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/check_release.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
