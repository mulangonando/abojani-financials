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
