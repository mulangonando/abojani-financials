# Deploying Abojani Insight to Render

The app ships as **one combined web service**: the Flask API also serves the
built React dashboard, so there's a single URL and no CORS to manage. It builds
from the [`Dockerfile`](./Dockerfile) and is wired by [`render.yaml`](./render.yaml).

## What's in the repo vs. provided at runtime

| Thing | Where it comes from |
|---|---|
| API + SPA | Built by the Dockerfile (Python deps + `npm run build`). |
| Data (`data/abojani.db`, ~14 MB) | Committed to the repo; shipped read-only in the image. |
| TabPFN weights (~836 MB) | Tracked via **Git LFS** on `main`; seeded once onto a Render disk, then served from the disk so later deploys don't re-fetch them. |
| Secrets (API key) | Render dashboard env vars — never committed. |

## Branch strategy (so weights transfer only once)

| Branch | Role |
|---|---|
| `main` | Archive — keeps **everything**, including the weights (Git LFS). Not deployed. |
| `deploy` | What Render tracks. Starts as a copy of `main` (weights present) for the first deploy, then has the weights removed so every later build pulls no LFS object. |

The persistent disk belongs to the **service**, not the branch, so the weights
survive once seeded. A fresh clone of `main` still has the weights.

## One-time setup

1. **Push `main`** (with the LFS weights) and create the `deploy` branch from it:
   ```bash
   git push -u origin main
   git switch -c deploy && git push -u origin deploy && git switch main
   ```
2. In Render: **New → Blueprint**, and point it at the **`deploy`** branch. Render
   reads `render.yaml` and creates the `abojani-insight` service (Docker, Standard
   plan, 2 GB disk at `/var/tabpfn-weights`), fetching the LFS weights for this
   first build only.
3. Set the dashboard env vars marked `sync: false`:
   - `ABOJANI_API_KEY` — a strong key (the backend requires it on API calls).
   - `VITE_API_KEY` — **the same value** (baked into the SPA so the browser sends it).
4. **Deploy #1.** On boot the container copies the weights onto the disk (look for
   `seeded TabPFN weights` in the logs). TabPFN now runs offline from the disk.

### Slim the `deploy` branch (after deploy #1 succeeds)

Remove the weights from `deploy` only — `main` keeps them. The `.gitkeep` keeps
the folder so the Docker `COPY` still works:

```bash
git switch deploy
git rm --cached pretrained_weights/TabPFN/tabpfn-v3.5-20260909.safetensors
git commit -m "Slim deploy branch: weights now served from the Render disk"
git push
git switch main
```

From here, every `deploy` build pulls **no** LFS object (fast, no bandwidth), and
the app keeps loading the weights from the disk. Redeploy only pulls weights
again if you ever recreate the disk.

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
