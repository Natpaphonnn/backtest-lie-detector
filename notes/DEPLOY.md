# Deploy on Streamlit Community Cloud (for Nat, 15 Dec 2026)

The app reads only the committed aggregates in `data/results/`. The API key is used only for live candles in the
trade explorer (max 10 calls per browser session) and the wallet check (≤ 25 pools per lookup). Without a key the
app shows "Live data is off … static results only" and everything else works.

Button labels below are as I understand the Community Cloud UI in Dec 2026; if a label differs, the step order is
the same.

## 0. Before deploying (in the repo)
1. Real results are committed: `data/results/` has `waterfall.parquet`, `grid.parquet`, `headline.json`, … from
   `scripts/run_backtests.py` (run only after your go).
2. `.venv/bin/python -m pytest -q` passes, and `.venv/bin/python -m pytest -m release` passes (no `{{…}}`
   placeholders, no template numbers, all 4 screenshots exist in `docs/screenshots/`).
3. `bash scripts/prepush_check.sh` says OK, then push.
4. GitHub → repo → Settings → General → Danger Zone → **Change repository visibility** → Public (15 Dec, after
   the final check). Deploying from the private repo also works if you allowed private-repo access when linking
   GitHub to Streamlit; public is simpler.

## 1. Create the app
1. Open https://share.streamlit.io and **Continue with GitHub** (the account that owns the repo).
2. Top right: **Create app** → **Deploy a public app from GitHub** ("Yup, I have an app").
3. Fill in:
   - Repository: `<your-github-user>/CoinGecko-LongTail`
   - Branch: `main`
   - Main file path: `streamlit_app.py`
   - App URL: e.g. `backtest-lie-detector` (becomes `https://backtest-lie-detector.streamlit.app`)
4. Click **Advanced settings**:
   - Python version: **3.12**
   - Secrets: paste exactly one line, with your key between the quotes:
     ```toml
     COINGECKO_API_KEY = "paste-key-here"
     ```
   - **Save**.
5. Click **Deploy**. The first build installs `requirements.txt` (pinned) and takes a few minutes.

## 2. Check the live app (2 minutes)
- First page: title, tagline, waterfall with switches, bottom caption **"Data by CoinGecko API"**, and the
  prereg-v1 … v2.2 hashes. Every page ends with the attribution line.
- Trade explorer: pick a trade → **Load hourly candles for this trade (live)** draws a chart (uses the key).
- Check a wallet: paste a Solana address → table of pools with Solscan links.
- Optional fallback test: app **⋮ → Settings → Secrets**, delete the line, save → the wallet page shows "Live data is
  off … static results only". Put the line back.

## 3. After deploy
- Put the app URL in README.md (`{{LIVE_APP_URL}}`) and in notes/X_POST.md, then rerun the screenshots against it:
  `.venv/bin/python scripts/screenshots.py --url https://<app>.streamlit.app` → `docs/screenshots/*.png`.
- Record the demo against the deployed app, not localhost (notes/DEMO_SCRIPT.md).
- Key rotation: app **⋮ → Settings → Secrets**. Never paste the key anywhere else.
- If the app sleeps after inactivity, open it once before judging starts (22 Dec).
