# Deploy on Streamlit Community Cloud: private today, public on 15 Dec

Checked against the Streamlit docs on 10 Dec 2026:
- https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
- https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management
- https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app
- https://docs.streamlit.io/deploy/streamlit-community-cloud/status

## What the docs say
- **Private repos work.** Streamlit "require[s] the additional `repo` OAuth scope from GitHub to work with your
  private repos". It reads the repo with a read-only deploy key. You need admin rights on the repo.
- **The app is private by default.** "Your app will inherit permissions from your GitHub repo … if your repo is
  private your app will be private." By default only developers in the workspace can see it.
- **Invited viewers.**
  - Invite: **Share** (top right of the app) → enter an email → **Invite**, or **App settings → Sharing**.
  - Sign-in: a viewer with a Google account signs in with Google; anyone else gets a single-use link by email.
- **One private app at a time.** "You are only allowed one private app at a time." To deploy a second app from a
  private repo, the first must be made public or deleted.
- **Secrets.**
  - At deploy time: **Advanced settings → Secrets**, paste TOML, then **Save**.
  - After deploy: change them in the app's settings.
- **Python.** The default is 3.12 (the version the tests ran on). It can be set in **Advanced settings**.
- **Going public is a separate step.** Making the repo public is not documented as changing the app. To make an
  app public: **Share → Make this app public**, or **App settings → Sharing → "This app is public and searchable"**.

The app reads only the committed aggregates in `data/results/`. Every page works without a key; this was checked
on 10 Dec. The key is used only for live candles in the trade explorer (at most 10 lookups per browser session) and
for the wallet check (at most 5 wallets per browser session). All live tools share one app-wide limit of 5,000
CoinGecko calls per UTC day; after that they say so and the static results keep working.

## A. Today: private app from the private repo `Natpaphonnn/graveyard-backtester`
1. Open https://share.streamlit.io and sign in with GitHub as **Natpaphonnn**.
2. If GitHub asks Streamlit for access to private repositories, approve it. Streamlit needs the `repo` scope for
   private repos. If `graveyard-backtester` does not appear in the repository list later, this access is missing.
3. Click **Create app**, then choose to deploy from GitHub.
4. Fill in the form:
   - Repository: `Natpaphonnn/graveyard-backtester`
   - Branch: `main`
   - Main file path: `streamlit_app.py`
   - App URL: leave it blank for now (see C.1).
5. Open **Advanced settings**:
   - Python version: **3.12**.
   - Secrets: paste this one line, with your key between the quotes. Paste it yourself; it must not go anywhere
     else.
     ```toml
     COINGECKO_API_KEY = "paste-key-here"
     ```
   - Click **Save**.
6. Click **Deploy**. The first build installs the pinned `requirements.txt` and takes a few minutes.
7. Check the app (2 minutes):
   - **Lie detector:** three win-rate bars (33.6 / 10.2 / 3.6%), three tiles, and "Data by CoinGecko API" at the
     bottom.
   - **Trade explorer:** the exhibit trade is pinned. **Load hourly candles for this trade (live)** draws a chart,
     which proves the key works.
   - **Check a wallet:** a public Solana address returns a table of pools.
8. To let someone see it before 15 Dec, use **Share** → their email → **Invite**. Otherwise only you can open it.
9. Send me the app URL. Screenshots: a headless browser cannot sign in to a private app, so the 4 README screenshots
   were captured on 10 Dec from a local run of the same code and data (`scripts/screenshots.py`). Once the app is
   public they can be re-captured with `--url`.

## B. 15 Dec: publish
The public repo is a NEW empty GitHub repo. It gets the prepared local folder `../graveyard-backtester-public`:
- the real history, with only the 12.4 MB `trades_public.parquet` from commit 442d8e7 removed;
- the prereg tags keep their hashes, and `posthoc-v1` is re-tagged on the rewritten commit;
- no internal notes in the final tree.

Nothing is force-pushed to the private repo `graveyard-backtester`, which keeps the full history and the internal
notes.

Order matters, because only one private app may exist at a time.
1. Bring the public folder up to date with the private repo's final state; I redo the one-blob rewrite on the
   final history. Fill the URL slots, then run `scripts/check_release.py` (must print OK),
   `bash scripts/prepush_check.sh` and `pytest -q` in that folder.
2. On GitHub, create a **new public** repo (for example `Natpaphonnn/backtest-lie-detector`). Leave it empty: no
   README and no licence. In the public folder, add it as a remote and push `main` and the tags:
   `git push -u origin main --tags`.
3. Deploy the public app from the new public repo, exactly as in A.3–A.6: same main file, Python 3.12, paste the
   key again in Secrets. An app from a public repo is public.
4. In the new app, check **Share** → it should say public. If not, choose **Make this app public**.
5. Delete the private Trading app (app menu → **Delete**), or make it public via **Share → Make this app public**.
   See C.4: this is required before the Analytics project can create its private app.
6. Put the public app URL into the README and the submit form. Run `scripts/check_release.py` again, then commit
   and push to the public repo (a normal push).
7. Open the app once in a private browser window, signed out, to confirm a stranger can see it.

## C. Notes
1. **App URL.** If you pick a subdomain for the private app today, the public app on 15 Dec cannot use it while
   the private app exists. The docs do not say whether a deleted app's subdomain is freed. So leave it blank today
   and choose the final subdomain in B.3 (for example `backtest-lie-detector`).
2. **Key rotation.** Change the key in **App settings → Secrets**. Never paste the key anywhere else.
3. **Sleeping apps.** The pages I read do not say how sleeping works. Judging runs 16–22 Dec (winners on 22 Dec).
   Open the public app once a day, signed out, from 14 to 22 Dec.
4. **One private app per account, and the Analytics project needs one.** Community Cloud allows "one private app
   at a time". The private Trading app from section A must be **deleted or made public before the Analytics
   project's private app is created**. Otherwise Streamlit will refuse the second private deploy. If Analytics
   needs its private app before 15 Dec, delete the Trading app first; redeploying it later takes about 5 minutes
   (section A).
