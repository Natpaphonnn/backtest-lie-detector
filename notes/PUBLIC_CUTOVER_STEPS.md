# Public cut-over, 12–13 Dec (Nat's steps; internal, never in the public tree)

Replaces DEPLOY.md section B. The prepared folder is `~/Projects/graveyard-backtester-public`, built on 10 Dec by
`scripts/build_public_tree.sh` from private `main` (the build prints the hash). Nothing here touches the private
repo `Natpaphonnn/graveyard-backtester`; it stays private with its full history and notes.

Streamlit facts these steps rely on (docs read 10 Dec): an app cannot be moved to another repository, so it is
redeployed; an app's URL (subdomain) can be changed in **Settings → General**; Python cannot be changed after
deploy; only one *private* app is allowed per account, and an app from a public repo is public.

## 0. Is the folder still current? (1 min)
In Terminal:
```bash
cd ~/Projects/CoinGecko-LongTail && git log -1 --format=%h main
```
If that hash is not the one the build printed (main changed after 10 Dec), rebuild the folder:
```bash
mv ~/Projects/graveyard-backtester-public ~/Projects/_to_delete/graveyard-backtester-public-old
bash scripts/build_public_tree.sh ~/Projects/CoinGecko-LongTail ~/Projects/graveyard-backtester-public
```
It must end with `built … at <hash> from private main <hash>`. A line saying MISMATCH, CHANGED or BLOB means stop.

## 1. Check the folder (3 min)
```bash
cd ~/Projects/graveyard-backtester-public
bash scripts/prepush_check.sh          # must print: prepush_check: OK
ls notes                               # K_DIAGNOSTIC.md endpoints.md prereg.md — nothing else
git tag                                # 7 tags: posthoc-d4 posthoc-v1 prereg-v1 … prereg-v2.3
```

## 2. Create the public GitHub repo (3 min)
1. github.com, signed in as **Natpaphonnn** → **+** (top right) → **New repository**.
2. Owner **Natpaphonnn**. Repository name exactly **backtest-lie-detector** (the README's clone line uses it).
3. Description: `Not another backtester. A lie detector for the one you have.`
4. Choose **Public**. Leave **Add a README**, **.gitignore** and **license** all off (the repo must be empty).
5. **Create repository**.

## 3. Push the folder (1 min)
```bash
cd ~/Projects/graveyard-backtester-public
git remote add origin https://github.com/Natpaphonnn/backtest-lie-detector.git
git push -u origin main --tags
```
On the GitHub page: the README shows with its four screenshots; **Tags** shows 7. Then ask me to run the clean-clone
test against GitHub (clone, fresh venv, `pytest -q` → `156 passed, 1 deselected`, app opens without a key).

## 4. Deploy the public app next to the private one (5 min)
The private app keeps running at backtest-lie-detector.streamlit.app until step 6.
1. share.streamlit.io → **Create app** (top right) → deploy from GitHub.
2. Repository **Natpaphonnn/backtest-lie-detector**, branch **main**, main file **streamlit_app.py**.
3. App URL: a temporary one, e.g. **backtest-lie-detector-pub**.
4. **Advanced settings**: Python **3.12**; Secrets: paste the one line `COINGECKO_API_KEY = "…"` with the key between
   the quotes (paste it yourself; nowhere else). **Save** → **Deploy**.
5. When it is up, open it in a **private browser window, signed out**: page 1 loads; Check your backtest shows the
   demo; paste `Czfq3xZZDmsdGdUyrNLtRhGc47cXcZtLG4crryfu44zE` → Check → NO FLAG. If the window asks you to sign in,
   the app is not public: app **⋮ → Settings → Sharing** → "This app is public and searchable".

## 5. Move the address to the public app (3 min)
1. Private app: **⋮ → Settings → General → App URL** → change to something else, e.g. `bld-private-old` → **Save**.
2. Public app: **⋮ → Settings → General → App URL** → `backtest-lie-detector` → **Save**.
   If it says the subdomain is taken, wait a minute and try again; if it still fails, keep the temporary URL and tell
   me (the README link changes, nothing else).
3. Open https://backtest-lie-detector.streamlit.app signed out: it must be the public app.

## 6. Delete the private Trading app (1 min)
Private app (now at `bld-private-old`): **⋮ → Delete** → confirm. This frees the one private-app slot for the
Analytics project.

## 7. Fill the links (with me, 10 min)
`{{LIVE_APP_URL}}` and `{{DEMO_VIDEO_URL}}` in the README, `{{REPO_URL}}`, `{{X_POST_URL}}` in the internal notes.
I make the commit on private `main`, cherry-pick it into the public folder, run `scripts/check_release.py`
(must print OK) and `pytest -m release`, and you push the public folder (`git push`, a normal push).

## 8. Every day 14–22 Dec
Open https://backtest-lie-detector.streamlit.app once, signed out, so it does not sleep.
