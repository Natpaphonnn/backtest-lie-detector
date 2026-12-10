"""scripts/verify_headline.py recomputes the three headline rates from the committed trades (FABLE R8 NICE 14)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location("verify_headline", ROOT / "scripts" / "verify_headline.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_headline_rates_reproduce_exactly_from_committed_trades():
    rows = _load().recompute()
    assert [(k, n) for _, k, n, _, _ in rows] == [(39, 116), (965, 9494), (341, 9494)]
    assert all(rate == published for *_, rate, published in rows)


def test_readme_shows_the_script_output():
    r = (ROOT / "README.md").read_text()
    assert "python scripts/verify_headline.py" in r and "OK: all three reproduce exactly." in r
