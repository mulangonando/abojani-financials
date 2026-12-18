# Deploying Abojani Insight to Render

The app ships as **one combined web service**: the Flask API also serves the
built React dashboard, so there's a single URL and no CORS to manage. It builds
from the [`Dockerfile`](./Dockerfile) and is wired by [`render.yaml`](./render.yaml).

## What's in the repo vs. provided at runtime

| Thing | Where it comes from |
|---|---|
| API + SPA | Built by the Dockerfile (Python deps + `npm run build`). |
| Data (`data/abojani.db`, ~14 MB) | Committed to the repo; shipped read-only in the image. |
| TabPFN weights (~836 MB) | **Not** in git (GitHub LFS is disabled for this account). Uploaded once to the Render disk; loaded from there offline. |
| Secrets (API key) | Render dashboard env vars — never committed. |

The weights are kept out of git (`pretrained_weights/` is ignored; only a
`.gitkeep` is tracked so the Docker `COPY` succeeds). They live on your machine
and on the Render disk. A single branch (`main`) deploys — no branch juggling.

## One-time setup

1. **Push `main`** (already done):
   ```bash
   git push -u origin main
   ```
2. In Render: **New → Blueprint**, point it at this repo / `main`. Render reads
   `render.yaml` and creates the `abojani-insight` service (Docker, Standard
   plan, 2 GB disk at `/var/tabpfn-weights`).
3. Set the dashboard env vars marked `sync: false`:
   - `ABOJANI_API_KEY` — a strong key (the backend requires it on API calls).
   - `VITE_API_KEY` — **the same value** (baked into the SPA so the browser sends it).
4. **Deploy.** The app comes up fully except TabPFN, which reports unavailable
   and falls back to the other models until its weights are on the disk.

### Upload the TabPFN weights (once)

With the service running, get its SSH target from **Settings → SSH**, then from
this repo root:

```bash
rsync -avz --progress \
  pretrained_weights/TabPFN/tabpfn-v3.5-20260909.safetensors \
  <srv>@ssh.<region>.render.com:/var/tabpfn-weights/
```

Restart the service. The entrypoint finds the file at `ABOJANI_TABPFN_WEIGHTS`
and TabPFN loads **offline, no token** — exactly as it runs locally. It only
needs re-uploading if you delete/recreate the disk.

> If GitHub Git LFS later gets enabled for the account, you can instead track
> `pretrained_weights/**/*.safetensors` with LFS and bake the weights into the
> image — but the disk upload above needs neither LFS nor a token.

## Notes & tradeoffs

- **Memory:** TabPFN needs PyTorch, so the Standard plan (2 GB) is the floor. If
  you later drop TabPFN, remove `tabpfn` from `pyproject.toml`, delete the
  `COPY pretrained_weights/` line from the Dockerfile, and you can run on the
  cheap Starter plan — every other model still works.
- **The API key is visible in the browser bundle** in this combined setup. It
  deters casual use; it is not a true secret. For real protection, split the UI
  into a separate private static site.
- **Updating the data:** rebuild `data/abojani.db` locally
  (`poetry run python scripts/load_financials.py` etc.), commit it, and push —
  Render redeploys with the new DB.
- **Health check:** `GET /health` (open, no key) — used by Render.

## Local parity

Run the production shape locally with Docker:

```bash
docker build -t abojani-insight --build-arg VITE_API_KEY=dev .
docker run -p 8000:8000 -e ABOJANI_API_KEY=dev -e PORT=8000 abojani-insight
# open http://localhost:8000
```

Or the dev workflow (two processes) is unchanged — see [`ui/README.md`](./ui/README.md).

---

# Live nowcast via a scheduled recompute (Phase 5)

The same-half nowcast (`services/nowcast_live.py`) produces a daily **belief** about each
ticker's in-progress half. The best model, **TabPFN-quantile**, needs PyTorch + the
836 MB weights — too heavy to load on every web request. But the belief only changes
**once a day**, so it is *precomputed on a schedule* and the web tier serves the result
statically (the same idea as `serving_cache.pkl`).

**The recompute is two commands:**

```bash
# 1) bring the numeric series current (FX from CBK, global macro from FRED)
ABOJANI_FRED_API_KEY=… poetry run python scripts/refresh_daily.py
# 2) fit the quantile nowcast and write data/nowcast_cache.json
poetry run python scripts/build_nowcast_cache.py --method tabpfn_quantile --threshold 0.40
```

`build_nowcast_cache.py` falls back to `lightgbm_quantile @0.30` automatically if TabPFN
/ torch isn't present, so the same command works on a slim box (just without TabPFN's
edge). Output: `data/nowcast_cache.json` — per-ticker direction, P(down), point/downside
levels, interval, plus `as_of` and `stale_sources`.

## The one architectural fact that decides everything

**A Render disk attaches to exactly ONE service.** A separate cron/worker and the web
service therefore cannot share a disk — the recomputed belief has to reach the web tier
through a *shared store*. That gives two shapes; **start with Path A**, move to Path B
only when you want a truly live, Render-native loop.

## Path A — scheduled recompute → commit → auto-deploy (start here, no new infra)

Fits the existing "rebuild data locally, commit, push, Render redeploys" flow. The
recompute runs **where the TabPFN weights already are** (your machine, which has
`pretrained_weights/TabPFN/…`), and the committed JSON is the shared store.

1. **Run the two recompute commands** above on your machine (weights already present →
   real TabPFN).
2. **Commit the cache** and push to `main`:
   ```bash
   git add data/nowcast_cache.json && git commit -m "Refresh live nowcast" && git push
   ```
   Render `autoDeploy: true` redeploys with the new belief. (The web tier needs **no**
   torch here — it only reads the JSON.)
3. **Automate it** with a local cron entry (runs daily at 06:30, logs to a file):
   ```cron
   30 6 * * *  cd /path/to/financial && /usr/local/bin/poetry run python scripts/refresh_daily.py && /usr/local/bin/poetry run python scripts/build_nowcast_cache.py --method tabpfn_quantile --threshold 0.40 && git commit -am "Refresh live nowcast" && git push >> /tmp/abojani_nowcast.log 2>&1
   ```
   (Set `ABOJANI_FRED_API_KEY` in the cron environment; never inline the key.) A GitHub
   Actions scheduled workflow works too, but it would have to download/cache the 836 MB
   weights — running where they already live is simpler.

*Remaining wiring (small, additive):* a read-only `GET /nowcast/live` route that returns
`data/nowcast_cache.json`, and a dashboard card. Until then the JSON is the deliverable.

## Path B — Render Cron Job + managed Postgres (truly live, Render-native)

When you want the belief to refresh on Render itself without a redeploy. The **shared
store is Postgres** (a Render disk can't be shared; the free Render Postgres *expires*,
so use a persistent **Neon**/**Supabase** free tier or paid Render PG).

**This path is now coded** — `render.yaml` carries both services, and the belief handoff
lives in `services/beliefs_store.py`:
- `build_nowcast_cache.py` calls `beliefs_store.save_beliefs(payload)` — Postgres (an
  upsert into the single-row `nowcast_cache` table) when `DATABASE_URL` is set, else the
  local `data/nowcast_cache.json`.
- `GET /nowcast/live` calls `beliefs_store.load_beliefs()` — same selector, read-only, no
  torch on the web tier. `503` until the first recompute lands.
- The store is scoped **deliberately narrow: only the live belief** (and, later, the event
  harvester) goes to Postgres. The bulk historical corpus stays the shipped read-only
  SQLite — it is static, so a full `db.py`→Postgres migration is **intentionally out of
  scope** here (that remains the `event_harvester.md` §"Where it runs" item if the harvester
  ever needs server-side writes to the main tables).

Steps:
1. **Provision a persistent managed Postgres** (Neon/Supabase free tier, or paid Render PG
   — *not* Render's free PG, which expires). Copy its connection URL.
2. **Apply the blueprint.** `render.yaml` already declares the `type: cron`
   `abojani-nowcast-recompute` service (2 CPU / 4 GB "Pro" row — the floor for torch; billed
   only for the minutes/day it runs) alongside the web service. Push to GitHub and
   **New → Blueprint** (or let the existing blueprint re-sync). It runs
   `scripts/refresh_daily.py` then `build_nowcast_cache.py --method tabpfn_quantile
   --threshold 0.40` on its own box + weights disk, and `INSTALL_HEAVY=1` (exposed as a
   Docker build arg) makes its image install the `heavy` Poetry group so TabPFN is present —
   unlike the slim free-tier web image.
3. **Upload the weights to the cron job's disk** — same `rsync`-over-SSH step as the web
   service (see "Upload the TabPFN weights" above), but target the cron job's SSH host.
4. **Set `DATABASE_URL` on BOTH services** (the cron that writes, the web that reads) to the
   same URL, plus `ABOJANI_FRED_API_KEY` on the cron — all `sync: false`, set in the
   dashboard. Leave `DATABASE_URL` unset to fall back to Path A's JSON with no code change.

Result: the cron job wakes daily, refreshes the series, recomputes with TabPFN on its own
4 GB box + weights disk, upserts the belief into Postgres; the web service's `/nowcast/live`
reads it instantly with no torch and no redeploy.

## Which to run TabPFN on

- **Pro (2 CPU / 4 GB, $85/mo) is sufficient** to run TabPFN — RAM is the binding
  constraint and 4 GB clears it; our data is tiny so CPU is irrelevant. As a **cron job**
  it bills only for the minutes it runs, not $85/mo.
- **Standard (1 CPU / 2 GB, $25) is the risky floor** — torch + weights + pandas can brush
  2 GB; fine for a quick batch job, tight for anything concurrent.
- **Skip TabPFN** and the whole weights/disk/4 GB question disappears: `lightgbm_quantile`
  (no torch) runs anywhere and was the reversal-recall leader (86.8); TabPFN's edge is
  down-accuracy (84.8). `build_nowcast_cache.py` already falls back to it.

---

# Render + Neon — the live-nowcast dual setup

The live nowcast's belief store is **Neon Postgres**. `services/beliefs_store.py` picks the
backend by env: **Postgres when `DATABASE_URL` is set, else a local JSON file**. In
production the store is Neon, and Render's **web service always reads it** via
`GET /nowcast/live`. The "dual" part is only **where the daily recompute runs** — locally
(Shape 1) or on a Render cron (Shape 2). Both write to the *same* Neon table, so they can
even coexist (seed locally now, move to the cron later) with no code change.

## Shared pieces (both shapes)

- **Neon project:** `still-hall-72194565` (org `org-rough-fog-51175104`) — a *persistent*
  managed Postgres (not Render's free PG, which expires). Project/org IDs are identifiers,
  not secrets.
- **Belief table:** a single-row `nowcast_cache` (created on first write). **Only the live
  belief** goes to Neon; the historical corpus stays the shipped read-only SQLite.
- **Connection string** (pooled/PgBouncer endpoint — fine for the store's single
  INSERT/SELECT). Never commit it; `.env` is gitignored:
  ```bash
  neon connection-string --project-id still-hall-72194565 --pooled
  ```
- **Neon local tooling:** the `neon`/`neonctl` CLI (v9.19.3). `neon skills` needs Node
  ≥ 22.20 — the default `/usr/local/bin/node` is 22.16, so prefix
  `PATH="/opt/homebrew/bin:$PATH"` (Homebrew node 26) for skills commands. The Neon **MCP**
  is registered in project `.mcp.json` (`https://mcp.neon.tech/mcp`, OAuth on first use —
  **no API key stored**).
- **Prerequisite:** the Phase 5 code (`/nowcast/live` + `beliefs_store`, and for Shape 2 the
  `cron` block in `render.yaml`) must be on **`main`** — Render deploys from GitHub `main`.
  A Blueprint sync does nothing while that code is only on the `phase5-nowcast` branch.

## Shape 1 — local recompute → Neon (recommended; no paid cron, no weights upload)

The recompute runs on your machine (where the TabPFN weights already live) and writes the
belief straight to Neon; the Render web tier just reads it.

1. `DATABASE_URL` → your **local `.env`** (via the connection-string command) **and** the
   **Render web service**.
2. Recompute whenever you want it fresh (automate with a local cron if desired):
   ```bash
   export ABOJANI_TABPFN_WEIGHTS="$PWD/pretrained_weights/TabPFN/tabpfn-v3.5-20260909.safetensors"
   env -u VIRTUAL_ENV poetry run python scripts/refresh_daily.py
   env -u VIRTUAL_ENV poetry run python scripts/build_nowcast_cache.py --method tabpfn_quantile --threshold 0.40
   ```
   With `DATABASE_URL` set, `build_nowcast_cache` upserts to Neon (prints `store=postgres`).
3. The `cron` block in `render.yaml` can be **removed** for this shape so the Blueprint
   doesn't spin up the paid service.

## Shape 2 — Render-native cron → Neon (⚠️ not viable as-is; see note)

> **Render Cron Jobs do not support persistent disks**, so the 835 MB TabPFN weights
> can't live on a cron box — the `cron + disk` blueprint is rejected with *"disks not
> supported for cron jobs"*. A Render-native recompute would instead need a **Background
> Worker** (disks *are* allowed there) running its own scheduler, or fetching the weights
> at runtime. Since **Shape 1 already works**, the cron was removed from `render.yaml`;
> this section is kept only as a record of why.

## Env-var matrix

| Var | local `.env` | Render web | Render cron (Shape 2) |
|---|---|---|---|
| `DATABASE_URL` (Neon pooled) | Shape 1 | ✅ both shapes | ✅ |
| `ABOJANI_API_KEY` / `VITE_API_KEY` | — | ✅ | — |
| `ABOJANI_FRED_API_KEY` | Shape 1 | — | ✅ |
| `ABOJANI_ALPHAVANTAGE_API_KEY` | Shape 1 | — | ✅ |
| `ABOJANI_TABPFN_WEIGHTS` | Shape 1 (local path) | — | ✅ (disk path) |

All Render secrets are `sync: false` (set in the dashboard). The FX precedence
**CBK → Yahoo → Alpha Vantage** needs the FRED + Alpha Vantage keys *wherever the recompute
runs* — local `.env` for Shape 1, the cron for Shape 2.

## Verify

```bash
# which backend is active?
env -u VIRTUAL_ENV poetry run python -c "from dotenv import load_dotenv; load_dotenv(); from abojani_insight.services import beliefs_store; print('postgres:', beliefs_store.postgres_enabled())"

# live belief served? (503 until the first recompute lands)
curl -H "X-API-Key: <ABOJANI_API_KEY>" https://abojani-insight.onrender.com/nowcast/live
```
