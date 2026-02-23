# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Async Python (aiohttp + asyncpg) service that tracks quarterly earnings dates and EPS data using yfinance as the data source and PostgreSQL for persistence. Modelled after the sibling `spot-fixings` project.

## Running the Service

```bash
# activate venv first
python -m service          # starts on http://localhost:5001
```

Port is configurable via `EARNINGS_PORT` env var (default 5001).

## Database Setup

PostgreSQL must be running. Credentials live in `db_secrets.json` (git-ignored) or env vars `EARNINGS_DB_USER` / `EARNINGS_DB_PASSWORD`. The service auto-creates the `earnings` database and both tables (`earnings_table`, `tracked_tickers`) on startup.

Initialise tables without starting the server: `python -m db_main`

## Architecture

All I/O is async. yfinance (synchronous) is called via `asyncio.to_thread`.

- **service.py** — aiohttp app factory, all route handlers, scheduled refresh background task
- **data_push.py** — `update_ticker` (fetch one ticker from yfinance → upsert) and `refresh_all` (iterate tracked tickers with rate-limit delay)
- **data_source.py** — `load_earnings` wraps `yfinance.Ticker.get_earnings_dates()`; `date_to_quarter` maps a date to its calendar quarter label (e.g. `2025Q1`)
- **db_stuff.py** — all asyncpg queries; `upsert_earning` uses `ON CONFLICT DO UPDATE` with `COALESCE` on nullable numeric columns so NULLs don't overwrite existing values
- **db_def.py** — table schemas keyed by table name
- **db_constants.py / db_secrets.py / service_constants.py** — configuration, all overridable via env vars

## Key Design Decisions

- **Primary key** is `(ticker, fiscal_quarter)` where `fiscal_quarter` is the calendar quarter of the *reporting date* (e.g. earnings on 2025-01-30 → `2025Q1`), not the fiscal period being reported on, to avoid fiscal-year-end ambiguity across companies.
- **Upsert with COALESCE** — `earnings_date` always overwrites; `eps_estimate`, `reported_eps`, `surprise_pct` only overwrite when the new value is non-NULL.
- **Fetch-on-miss** — `/ticker`, `/entry`, `/entry_json`, `/date` endpoints automatically query yfinance if the ticker has no data in the database.
- **Scheduled refresh** — background asyncio task runs daily at `EARNINGS_REFRESH_HOUR:EARNINGS_REFRESH_MINUTE` (default 06:00). The `/refresh` endpoint triggers the same logic on demand.
- **Tracked tickers** — a separate `tracked_tickers` table controls which tickers are refreshed. Use `/add/{ticker}` and `/remove/{ticker}` to manage. Fetch-on-miss does *not* auto-track.

## Dependencies

aiohttp, asyncpg, yfinance (see requirements.txt). Python 3.9+ required (`asyncio.to_thread`).
