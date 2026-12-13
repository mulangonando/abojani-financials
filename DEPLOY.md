# Deploying Abojani Insight to Render

The app ships as **one combined web service**: the Flask API also serves the
built React dashboard, so there's a single URL and no CORS to manage. It builds
from the [`Dockerfile`](./Dockerfile) and is wired by [`render.yaml`](./render.yaml).

## What's in the repo vs. provided at runtime

| Thing | Where it comes from |
|---|---|
| API + SPA | Built by the Dockerfile (Python deps + `npm run build`). |
| Data (`data/abojani.db`, ~14 MB) | Committed to the repo; shipped read-only in the image. |
| TabPFN weights (~836 MB) | **Not** in git. Uploaded once to a Render disk (see below). |
| Secrets (API key) | Render dashboard env vars — never committed. |

## One-time setup

1. **Push the repo** to GitHub (`main`).
2. In Render: **New → Blueprint**, select this repo. Render reads `render.yaml`
   and creates the `abojani-insight` web service (Docker, Standard plan, with a
   2 GB disk mounted at `/var/tabpfn-weights`).
3. Set the dashboard env vars marked `sync: false`:
   - `ABOJANI_API_KEY` — a strong key (the backend requires it on API calls).
   - `VITE_API_KEY` — **the same value** (baked into the SPA so the browser sends it).
4. **Deploy.** First build is slow (PyTorch). Once live, open the service URL —
   everything works except TabPFN, which reports unavailable until its weights
   are on the disk (every other model works; the engine falls back).

### Upload the TabPFN weights (once)

The 836 MB weights can't ride in git, so copy your local file onto the disk once.
With the service running, open its **Shell** in the Render dashboard (or use SSH),
then from your machine `scp`/`rsync` the file to the mount — it must keep the
exact filename `ABOJANI_TABPFN_WEIGHTS` points at:

```bash
# from the repo root on your machine (Render SSH must be enabled on the service)
rsync -avz --progress \
  pretrained_weights/TabPFN/tabpfn-v3.5-20260909.safetensors \
  <srv>@ssh.<region>.render.com:/var/tabpfn-weights/
```

After the file lands, restart the service. TabPFN now loads from the disk with
**no token and no network** — exactly as it runs locally.

## Notes & tradeoffs

- **Memory:** TabPFN needs PyTorch, so the Standard plan (2 GB) is the floor. If
  you don't need TabPFN in the cloud, remove `tabpfn` from `pyproject.toml`,
  drop the disk + `ABOJANI_TABPFN_WEIGHTS`, and you can run on the cheap Starter
  plan — every other model (drift, ridge, lightgbm, ols, varx, srmr) still works.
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
