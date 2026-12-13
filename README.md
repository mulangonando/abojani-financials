# Abojani Insight (MVP)

JSON analysis engine for Kenya-focused macro/policy/FX signals and half-year P&L baselines.

## Quickstart

1) Install dependencies with Poetry

```bash
poetry install
```

2) Configure environment

Create a `.env` file with:

```
ABOJANI_DB_PATH=./data/abojani.db
ABOJANI_API_KEY=change-me
ABOJANI_ECB_SERIES_KEY=<ecb_series_key>
ABOJANI_IMF_SERIES_KEY=<imf_series_key>
ABOJANI_ECB_SDMX_BASE=https://sdw.ecb.europa.eu/service
ABOJANI_IMF_SDMX_BASE=https://dataservices.imf.org/REST/SDMX_JSON.svc
```

3) Run the API

```bash
poetry run flask --app abojani_insight.app run --port 8000
```

## Endpoints (MVP)

- `GET /health`
- `POST /ingest/fx` (CSV upload)
- `POST /ingest/fx/remote` (CBK HTML scrape)
- `POST /ingest/events` (JSON)
- `POST /ingest/announcements` (JSON)
- `POST /ingest/announcements/csv` (CSV upload)
- `POST /ingest/announcements/remote` (fetch + extract)
- `POST /ingest/equities` (CSV upload)
- `POST /ingest/financials/half-year` (CSV upload)
- `POST /ingest/policy-rates/remote` (ECB + IMF SDMX)
- `GET /latest`
- `GET /fx?pair=USDKES&window=30d`
- `GET /signals?scope=fx`
- `GET /signals?scope=equities&ticker=SCOM&window=90d`
- `GET /forecast?scope=fx&horizon=30d`
- `GET /forecast?scope=financials&horizon=half-year&ticker=SCOM&target=net_profit`
- `GET /backtest?scope=financials&ticker=SCOM&target=net_profit`

## How to Run

Start the API:

```bash
poetry run flask --app abojani_insight.app run --port 8000
```

Fetch official FX and policy rates (CLI):

```bash
poetry run python scripts/fetch_cbk_fx.py
poetry run python scripts/fetch_policy_rates.py
```

## Via API

```bash
curl -H "X-API-Key: change-me" -X POST http://127.0.0.1:8000/ingest/fx/remote
curl -H "X-API-Key: change-me" -X POST http://127.0.0.1:8000/ingest/policy-rates/remote
curl -H "X-API-Key: change-me" "http://127.0.0.1:8000/forecast?scope=fx&horizon=30d"
```

Announcements (JSON, CSV, or remote URL):

```bash
curl -H "X-API-Key: change-me" -H "Content-Type: application/json" \
	-d '{"raw_text":"CBR was reduced by 0.50 percentage points to 8.75%","source_url":"https://www.centralbank.go.ke/"}' \
	http://127.0.0.1:8000/ingest/announcements

curl -H "X-API-Key: change-me" -H "Content-Type: application/json" \
	-d '{"url":"https://www.centralbank.go.ke/"}' \
	http://127.0.0.1:8000/ingest/announcements/remote
```

CSV columns supported for announcements:

```
event_type,decision_date,effective_date,value,delta,tone,source_url,raw_text
```

## Sample Data

- FX CSV: `data/samples/fx_rates_sample.csv`
- Equities CSV: `data/samples/equities_prices_sample.csv`
- Half-year financials CSV: `data/samples/financials_half_year_sample.csv`

Load them into SQLite:

```bash
poetry run python scripts/load_samples.py
```

## Tests

```bash
poetry run pytest
```
