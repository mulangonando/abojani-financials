# Event harvester — automated web-search catalyst ingestion (spec)

> Status: **spec, pre-code** (2026-12-15). Companion to `directional_modeling.md`

> **SCAFFOLD BUILT (2026-12-16).** The framework below is now coded and tested (11 tests),
> **inert until keys + a backend are configured** (no network on import/run). What exists:
> - `reference/watchlist.py` — WatchItem catalog (macro + 12 tickers), controlled vocab, source allowlist.
> - `connectors/web_search.py` — pluggable `search()`; **null** backend default; `register_backend()` seam
>   for Tavily/Brave/Bing (reads `ABOJANI_SEARCH_API_KEY`).
> - `connectors/event_extractor.py` — injection-safe `SYSTEM_PROMPT` (fixed in code), strict-JSON
>   `validate_candidates()` (controlled-vocab + date + source + confidence gate), pluggable LLM client
>   (**null** default; `register_client()` seam for the Claude API, `ABOJANI_LLM_API_KEY`).
> - `ingest/web_events.py` — `harvest()`: watchlist → search → allowlist → extract → as-of + confidence +
>   content-hash dedup → upsert `company_announcements`/`events` + `ingest_runs`. Backends injectable (tested
>   with fakes). Idempotent.
> - `scripts/harvest_events.py` — CLI (runs inert today).
> - Schema (`db.py`): `company_announcements`, `ingest_runs`, extended `events` — already live.
>
> **To go live (NOT done — needs user resources):** (1) register a real search backend + Claude-API client;
> (2) set the 4 env keys; (3) migrate to Postgres + a Render worker (§"Where it runs"); (4) extend the
> nowcast's event features to read the harvested `company_announcements` (today `features/persistence.py`
> reads the curated seed). The step-3a measurement says aim it at **fine name-specific catalysts** (profit
> warnings/guidance/M&A), since broad regimes gave no lift.


> (Phase 5 nowcasting). Specifies a scheduled web-search feature that discovers
> the macro/micro *catalysts* behind turning points, writes them to the DB as
> structured events, and feeds the nowcast's event/stress features so the belief
> updates within the half. This is the "TODO #2/#3" mechanism.

## Purpose & scope
- **In scope:** discrete **events / catalysts** — central-bank decisions (Fed, BoE,
  CBK), elections, profit warnings, results announcements, M&A, market entry,
  guidance/dividend changes, regulatory/legislative shifts (e.g. a rate cap).
- **Out of scope:** the numeric daily series (FX, rates, equity, Brent, USD index),
  which keep coming from the API connectors (`connectors/fred.py`, `cbk_fx.py`).
  The harvester **complements** them with the event layer they can't provide.
- **Feeds:** the `evt_*` / `ann_*` features in `features/half_year.py`, aggregated
  over the as-of window of the current half → the nowcast belief (TODO #1).

## Data flow
```
watchlist queries ─▶ search backend ─▶ (fetch page) ─▶ LLM extractor ─▶ normalize
      │                 (date-bounded)                  (schema, injection-safe)   │
      └──────────────────────────────────────────────────────────────────────────┘
                                                                                   ▼
                              dedup + confidence filter + provenance ─▶ DB (events / company_announcements, ingest_runs)
                                                                                   ▼
                        features/half_year.py aggregates events ≤ as-of ─▶ daily nowcast re-run ─▶ belief updates
```

## Components (modules + interfaces)
1. **`reference/watchlist.py`** — the query catalog (config, not code logic):
   ```python
   @dataclass(frozen=True)
   class WatchItem:
       scope: str            # "macro" | "company"
       ticker: str | None    # set for company scope
       queries: tuple[str, ...]
       event_types: tuple[str, ...]      # allowed controlled-vocab types
       source_allowlist: tuple[str, ...] # reputable domains only
   WATCHLIST: list[WatchItem]  # macro items + one per entity
   ```
   e.g. macro: `"Federal Reserve interest rate decision {year}"`, `"Bank of England
   base rate decision"`, `"CBK MPC rate decision Kenya"`, `"Kenya general election"`;
   company: `"Safaricom profit warning"`, `"Safaricom Ethiopia loss"`, `"KCB Group
   half year results"`, `"Equity Group acquisition"`, `"EABL new market"`.
   Source allowlist: central-bank sites, NSE, Reuters, Business Daily, company IR.

2. **`connectors/web_search.py`** — pluggable search backend:
   ```python
   class SearchResult(TypedDict):
       title: str; url: str; snippet: str
       published_date: str | None   # ISO; from the result metadata
       source: str                  # domain
   def search(query: str, since: date | None, until: date | None,
              max_results: int = 10) -> list[SearchResult]: ...
   ```
   One implementation behind this interface (Tavily / Brave / Bing / SerpAPI),
   key from `ABOJANI_SEARCH_API_KEY`. Date-bounded to the half window so results
   are period-relevant.

3. **`connectors/event_extractor.py`** — LLM extraction to structured events:
   ```python
   @dataclass
   class CandidateEvent:
       scope: str; ticker: str | None
       event_type: str          # controlled vocab (below)
       event_date: str          # ISO — the REAL occurrence/announcement date
       tone: str                # hawkish|dovish|positive|negative|neutral
       magnitude: float | None  # e.g. rate delta in pp; else None
       headline: str; source_url: str; source_name: str
       confidence: float        # 0..1
       raw_excerpt: str
   def extract_events(result: SearchResult, page_text: str | None,
                      item: WatchItem) -> list[CandidateEvent]: ...
   ```
   Calls the Claude API (`ABOJANI_LLM_API_KEY`) with **structured JSON output** and
   an **injection-safe** system prompt (see Guardrails). Returns `[]` if it can't
   find a confident `event_type` + `event_date` + `source_url`.

4. **`ingest/web_events.py`** — orchestrator:
   ```python
   def harvest(window_start: date, window_end: date,
               watchlist=WATCHLIST) -> HarvestResult:
       run = start_ingest_run("web_harvester", window=(window_start, window_end))
       for item in watchlist:
           for q in item.queries:
               for r in search(q, since=window_start, until=window_end):
                   if r["source"] not in item.source_allowlist: continue
                   for c in extract_events(r, maybe_fetch(r["url"]), item):
                       if c.confidence < CONF_THRESHOLD: queue_review(c); continue
                       if not (window_start <= date.fromisoformat(c.event_date) <= window_end):
                           continue                      # as-of discipline
                       upsert_event(c)                   # dedup by content hash
       return finish_ingest_run(run, counts)
   ```

5. **`scripts/harvest_events.py`** + **cron** — run `harvest()` for the current
   in-progress half (or a given date range), on a schedule (daily / few-times-weekly).

6. **`features/half_year.py`** — extend `_event_features` and add
   `_announcement_features`, aggregating events with `event_date ≤ as_of`.

## DB schema additions
- **Extend `events`** (macro): add `tone`, `magnitude`, `source_url`, `source_name`,
  `confidence`, keep `event_type` (controlled vocab), `decision_date` = event_date.
- **New `company_announcements`** (ticker-keyed, spec A.4.7): `id, ticker,
  announcement_type, event_date, tone, magnitude, headline, source_url, source_name,
  confidence, raw_excerpt, ingest_run_id`. `UNIQUE(ticker, announcement_type,
  event_date, content_hash)` for idempotent dedup.
- **New `ingest_runs`** (lineage, ROADMAP Phase 1): `id, source, dataset, query,
  started_at, finished_at, status, rows_in, rows_loaded, rows_rejected, checksum,
  error`. Every harvest records a run; `fetched_at` lives here, never used as the
  event date.
- **Controlled vocab (`event_type` / `announcement_type`):** `policy_rate_fed`,
  `policy_rate_boe`, `policy_rate_cbr`, `election`, `rate_cap_regime`,
  `corp_results`, `corp_profit_warning`, `corp_guidance`, `corp_mna`,
  `corp_market_entry`, `corp_dividend`, `corp_regulatory`.

## Feature integration (how it updates the belief)
New/extended aggregates over `[half_start … as_of]`, grouped by type:
- Macro: `evt_fed_delta_sum` / `evt_fed_days_since`, `evt_boe_*`, `evt_cbr_*`
  (existing), `evt_election_flag` / `evt_election_days_since`, a net
  **hawkish−dovish** tone sum, and a composite **event-stress index**.
- Company: `ann_count`, `ann_net_tone` (Σ +1 positive / −1 negative),
  `ann_profit_warning_flag`, `ann_market_entry_flag`, `ann_mna_flag`,
  `ann_days_since_last`.
The daily nowcast re-run recomputes these from the DB, so a Fed hike + a local
profit-warning harvested in month 4 raise the tightening/negative features and the
nowcast shifts down for the affected names — the belief updates within the half.

## As-of / leakage discipline (critical)
- Each event carries its **real `event_date`**; features only use events dated
  **≤ the snapshot as-of date**. `fetched_at` (in `ingest_runs`) is never the date.
- **Training vs live split:** retroactive web search leaks hindsight (articles written
  *after* an outcome describing it). So for **historic training**, seed events from
  **curated/archival lists with true dates** (and the existing CBR derivation); use the
  **live harvester only going forward** for the current half. Backtests must only see
  events whose `event_date ≤ the anchor`.

## Persistence — decisions "hold through" a period (stock vs flow)
A rate decision, an election outcome, a legislative regime (e.g. the 2016 rate
cap), or a market entry sets a **state that persists until superseded** — it is a
*stock*, not a one-day *flow*. The model must read the **prevailing state over the
half**, and the state governing this half **may have been set by a decision in a
prior half** (no new decision ⇒ the old one still rules). Precise handling:

- **Effective interval per event:** store `effective_from` (= `event_date`, the date
  the decision/data pertains to — never the fetch date) and `effective_until` (= the
  `event_date` of the next same-type, same-scope event, or NULL = still in effect).
  The ordered events of a type form a **step-function** of the prevailing state.
- **Two feature families, computed as-of a snapshot date `d` in half T:**
  1. **Prevailing state (stock):** determined by the **most recent event with
     `effective_from ≤ d`** — which may predate half T. For states with a daily
     numeric series (CBR, US fed funds via FRED, FX), this is **already captured**
     by the windowed mean/level over `[half_start … d]` (the daily series carries the
     level forward), so "holds through" is automatic there. For states **without** a
     daily series (elections, rate-cap regime, market entry), build the step-function
     and compute **duration-weighted** features over `[half_start … d]`:
     `*_active_frac` (share of elapsed days in that state), `*_days_in_effect`,
     `*_days_since_onset`, and the prevailing level/flag itself.
  2. **Within-half change (flow):** only events with `effective_from ∈ [half_start … d]`
     — the *new* information this half: `*_change_count`, `Σ delta` (e.g. cumulative
     rate move this half), latest `tone` (hawkish/dovish), `days_since_last_change`,
     and a transition/direction flag.
- **As-of safety:** `effective_until` of the current open interval is unknown mid-half,
  so treat it as ongoing through `d`; never consult an event dated after `d`. The
  supersession (`effective_until`) is reconstructed from the ordered events at
  feature-build time, so backtests at anchor `d` only ever see events `≤ d`.
- **Prefer a daily series where one exists** (persistence comes free); use the
  harvested step-function for states that have no numeric series. For Fed/BoE,
  harvested decisions add **tone/surprise** on top of the FRED level series (add a
  BoE policy-rate daily series if/when available; else the step-function suffices).

## Guardrails & safety
- **Untrusted content / prompt injection:** fetched pages are data, never
  instructions. The extractor's system prompt forbids following any instruction in
  the content, requires strict schema output, and discards anything that reads like
  a directive. Validate the JSON; reject on parse failure.
- **Hallucination:** require a `source_url` + a parseable `event_date`; drop events
  without them; enforce a confidence threshold; never let the LLM invent magnitudes.
- **Source quality:** allowlist reputable domains; dedup by content hash; keep the
  most-authoritative source; low-confidence / high-impact items go to a review queue.
- **Reproducibility:** the DB + `ingest_runs` is canonical (web results are
  ephemeral); re-runs are idempotent.
- **Cost / rate limits:** cap queries/day, cache results, modest schedule.
- **Privacy:** queries contain only **public** entity names + macro terms — never
  the user's private/project data — sent to the search/LLM APIs.

## Where it runs — writable data path (DECIDED: Postgres + separate worker)
The live belief needs a **writable** DB. **Decision: a managed Postgres + a separate
Render Background Worker** for the harvester (the web service reads/writes the same
Postgres). Rationale: the harvest is a heavy, long-running periodic job (search +
LLM) that should not run inside the web process on a small instance; and a Render
**disk cannot be shared between services**, so a clean separate worker requires a
shared DB → Postgres. This also retires the "static read-only SQLite in the image +
cache regeneration + redeploy" pattern — the DB becomes a live read/write store.

- **Use a *persistent* managed Postgres:** Render's *free* Postgres **expires** — use
  **Neon** or **Supabase** free tier (persistent), or Render **paid** PG. Connect both
  the web service and the worker via a `DATABASE_URL` env var.
- **Migration (prerequisite):** `db.py` → connection from `DATABASE_URL`; SQLite-isms
  → Postgres (`INSERT OR IGNORE` → `ON CONFLICT DO NOTHING`, `AUTOINCREMENT` →
  `IDENTITY`, type tweaks). Feature-matrix / serving-cache fingerprint logic unchanged.
- After each harvest, the DB fingerprint changes → feature-matrix + serving caches
  recompute → the next nowcast reflects the new events.

## Env / keys (never committed)
`ABOJANI_SEARCH_API_KEY` (search backend), `ABOJANI_LLM_API_KEY` (extractor). Stored
in `credentials/`/Render env, like the FRED key.

## Build order
1. DB: add `company_announcements` + `ingest_runs` + extend `events`.
2. `web_search.py` (one backend) + `event_extractor.py` (LLM, schema, injection-safe).
3. `watchlist.py` for a few macro series + the 12 tickers.
4. `ingest/web_events.py` orchestrator + `scripts/harvest_events.py` + cron.
5. Extend `half_year.py` event/announcement features (as-of aggregates).
6. Seed historic events (curated) for training; run the live harvester for the
   current half; re-score the nowcast's directional accuracy with vs without events.
