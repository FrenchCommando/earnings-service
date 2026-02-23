# Earnings Service

Async Python service that tracks quarterly earnings dates and EPS data for
publicly traded companies, using **yfinance** as the data source and
**PostgreSQL** for storage.

Built with the same architecture as
[spot-fixings](https://github.com/FrenchCommando/spot-fixings) but tailored for earnings data.

![Demo page](indexpage.png)

---

## Prerequisites

| Software       | Version | Notes                                   |
| -------------- | ------- | --------------------------------------- |
| Python         | 3.9+    | `asyncio.to_thread` requires 3.9       |
| PostgreSQL     | 12+     | Running on localhost:5432 (configurable)|

---

## Setup

### 1. PostgreSQL — create a dedicated role

Open a SQL prompt connected as a superuser (`postgres`). You can use any of:

- **pgAdmin** (GUI bundled with the Windows installer) — right-click your
  server → Query Tool
- **SQL Shell (psql)** — search "SQL Shell" in the Start Menu; it ships with
  most PostgreSQL Windows installers
- **psql on the command line** — if it's not on your PATH, the executable is
  typically at `C:\Program Files\PostgreSQL\<version>\bin\psql.exe`.
  Make sure to connect as the `postgres` superuser (by default psql tries
  your OS username): `psql -U postgres`

Then run:

```sql
CREATE USER earnings_user WITH PASSWORD 'earnings_pass' CREATEDB;
```

The `CREATEDB` privilege lets the service auto-create its database on first
start.  If you prefer to create it manually:

```sql
CREATE DATABASE earnings OWNER earnings_user;
```

### 2. Configure credentials

Edit `db_secrets.json` in the project root. A template with default
values is committed for reference, but the file is marked with
`--assume-unchanged` so git will ignore your local edits (no risk of
accidentally committing real credentials):

```json
{
    "user": "earnings_user",
    "password": "earnings_pass"
}
```

Alternatively, skip the file and set environment variables instead:

```
EARNINGS_DB_USER=earnings_user
EARNINGS_DB_PASSWORD=earnings_pass
```

### 3. Python virtual environment

```bash
cd %USERPROFILE%\earnings-service   # or the path where you cloned the repo
python -m venv .venv
.venv\Scripts\activate              # Windows
# source .venv/bin/activate         # Linux / macOS
pip install -r requirements.txt
```

### 4. (Optional) Initialise the database and tables without starting the server

```bash
python -m db_main
```

This creates the `earnings` database plus the `earnings_table` and
`tracked_tickers` tables if they don't already exist.  The server does the
same on startup, so this step is optional.

### 5. Start the service

```bash
python -m service
```

Or on Windows, double-click `service.bat`.

The server starts on **http://localhost:5001** by default.
Open it in a browser to see the demo page.

---

## Configuration

All settings have sensible defaults and can be overridden with environment
variables:

| Variable                | Default         | Description                        |
| ----------------------- | --------------- | ---------------------------------- |
| `EARNINGS_PORT`         | `5001`          | HTTP server port                   |
| `EARNINGS_DB_NAME`      | `earnings`      | PostgreSQL database name           |
| `EARNINGS_DB_HOST`      | `localhost`     | PostgreSQL host                    |
| `EARNINGS_DB_PORT`      | `5432`          | PostgreSQL port                    |
| `EARNINGS_DB_USER`      | `earnings_user` | Fallback when db_secrets.json absent |
| `EARNINGS_DB_PASSWORD`  | `earnings_pass` | Fallback when db_secrets.json absent |
| `EARNINGS_REFRESH_HOUR` | `6`             | Hour (0-23) for the daily auto-refresh |
| `EARNINGS_REFRESH_MINUTE`| `0`            | Minute (0-59) for the daily auto-refresh |

---

## API Endpoints

| Method | Path                          | Description                                |
| ------ | ----------------------------- | ------------------------------------------ |
| GET    | `/`                           | Demo HTML page                             |
| GET    | `/all`                        | All earnings records                       |
| GET    | `/tickers`                    | List of tracked tickers                    |
| GET    | `/quarters`                   | Distinct fiscal quarters in the database   |
| GET    | `/upcoming`                   | Earnings with dates >= today               |
| GET    | `/ticker/{ticker}`            | All records for a ticker (fetch-on-miss)   |
| GET    | `/quarter/{quarter}`          | All records for a quarter (e.g. `2025Q1`)  |
| GET    | `/entry/{ticker}/{quarter}`   | Single record as text (fetch-on-miss)      |
| GET    | `/entry_json/{ticker}/{quarter}` | Single record as JSON (fetch-on-miss)   |
| GET    | `/date/{ticker}/{quarter}`    | Earnings date only (fetch-on-miss)         |
| GET    | `/add/{ticker}`               | Add ticker to tracked list & fetch data    |
| GET    | `/remove/{ticker}`            | Remove ticker from tracked list            |
| GET    | `/refresh`                    | Refresh all tracked tickers now            |
| GET    | `/health`                     | Health check (database connectivity)       |

Quarter format: `YYYYQn` — e.g. `2025Q1`, `2024Q4`.

---

## Data Model

### `earnings_table`

| Column           | Type            | Description                           |
| ---------------- | --------------- | ------------------------------------- |
| `ticker`         | TEXT (PK)       | Stock symbol (e.g. `AAPL`)            |
| `fiscal_quarter` | TEXT (PK)       | Calendar quarter of the report date   |
| `earnings_date`  | DATE            | Date the earnings were/will be reported |
| `eps_estimate`   | NUMERIC(12,4)   | Consensus EPS estimate (NULL if unavailable) |
| `reported_eps`   | NUMERIC(12,4)   | Actual reported EPS (NULL until reported) |
| `surprise_pct`   | NUMERIC(12,4)   | Surprise percentage (NULL until reported) |

**Primary key:** `(ticker, fiscal_quarter)`.

The `fiscal_quarter` is derived from the **calendar quarter of the earnings
date** (the date the company reports), not the fiscal period being reported
on.  This avoids ambiguity from differing fiscal-year-end conventions across
companies.

### `tracked_tickers`

| Column       | Type | Description                 |
| ------------ | ---- | --------------------------- |
| `ticker`     | TEXT (PK) | Ticker symbol          |
| `added_date` | DATE | Date the ticker was added   |

---

## When yfinance Is Queried

yfinance HTTP requests happen only at these moments:

1. **Fetch-on-miss** — when a `GET /ticker/{t}`, `/entry/{t}/{q}`,
   `/entry_json/{t}/{q}`, or `/date/{t}/{q}` request finds no data in the
   database for that ticker.  A single `yfinance.Ticker.get_earnings_dates()`
   call is made.

2. **`GET /add/{ticker}`** — immediately after the ticker is added to the
   tracked list, one yfinance call is made to seed the data.

3. **`GET /refresh`** — one yfinance call per tracked ticker, with a
   1-second delay between calls to avoid rate-limiting.

4. **Daily scheduled refresh** — same as `/refresh`, runs automatically at
   the configured time (default 06:00 local).  Logs to stdout.

All yfinance calls are **blocking I/O** executed via `asyncio.to_thread` so
the event loop is never blocked.

---

## Conflict / Upsert Strategy

When data is inserted, the service uses PostgreSQL
`ON CONFLICT (ticker, fiscal_quarter) DO UPDATE`:

* **`earnings_date`** is always overwritten with the newest value (handles
  rescheduled earnings).
* **`eps_estimate`, `reported_eps`, `surprise_pct`** use `COALESCE` — a new
  non-NULL value overwrites the old one, but a NULL in the incoming data
  will **not** erase an existing non-NULL value.  This means an early fetch
  that captures the estimate won't lose it when a later fetch arrives before
  actuals are published.

---

## Project Structure

```
earnings-service/
├── service.py              # aiohttp web server — all routes & lifecycle
├── data_push.py            # Business logic: fetch → upsert, refresh
├── data_source.py          # yfinance adapter (load_earnings, date_to_quarter)
├── db_stuff.py             # All database queries (async, asyncpg)
├── db_def.py               # Table schemas
├── db_main.py              # Standalone DB init utility
├── db_constants.py         # Database configuration
├── db_secrets.py           # Credential loader (JSON file or env vars)
├── db_secrets.json         # Credentials (git-ignored)
├── service_constants.py    # Service configuration (port, refresh schedule)
├── index.html              # Demo page with links to every endpoint
├── service.bat             # Windows launcher
├── requirements.txt        # Python dependencies
└── README.md
```
