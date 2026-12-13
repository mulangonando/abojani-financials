# Abojani Insight — dashboard (React + Vite)

A browser client for the forecasting engine: a portfolio overview plus a
per-company deep dive with explainability (drivers), a walk-forward backtest
track record, model comparison, history+forecast charts, and the macro/micro
factors behind each forecast.

It is a **separate client** — it only talks to the Flask JSON API over HTTP.

## Run (two processes)

1. **Backend** (from the repo root):
   ```bash
   poetry run flask --app abojani_insight.app run --port 8000
   ```
2. **Frontend** (from `ui/`):
   ```bash
   npm install      # first time only
   npm run dev      # → http://localhost:5173
   ```
   Open http://localhost:5173.

The dev server proxies `/api/*` to the backend on `:8000`, so the browser sees a
single origin. For a production build: `npm run build` (output in `dist/`).

## API key (local dev)

The backend's `@before_request` gate requires an `X-API-Key` header **only when
`ABOJANI_API_KEY` is set** (e.g. in the repo-root `.env`). Two options for dev:

- **Simplest:** run the backend with no key — `ABOJANI_API_KEY= poetry run flask
  --app abojani_insight.app run --port 8000` — and the dashboard works as-is.
- **Keep the key:** copy `ui/.env.example` to `ui/.env` and set `VITE_API_KEY` to
  the same value; the client then sends it on every request.

Other env (optional, `ui/.env`): `VITE_API_BASE` (default `/api`; set to
`http://127.0.0.1:8000` to bypass the proxy and rely on CORS). The backend's
allowed origins are configurable with `ABOJANI_CORS_ORIGINS`.

## Layout

- `src/api.ts` — typed fetch client for the endpoints.
- `src/views/Overview.tsx` — portfolio grid + "This half-year" macro card.
- `src/views/Ticker.tsx` — deep dive (history+forecast, drivers, backtest,
  model comparison, factors).
- `src/components/*` — the charts and panels (Recharts).
- `src/theme.ts` — the validated light/dark palette (see `skills/dataviz`).
