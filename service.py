import json
import datetime as dt
import asyncio
import logging
from decimal import Decimal
from pathlib import Path

from aiohttp import web

from db_stuff import (
    connect_to_database,
    build_table,
    get_all,
    get_ticker,
    get_quarter,
    get_entry,
    get_entry_attribute,
    get_list,
    get_upcoming,
    get_tracked_tickers,
    insert_tracked_ticker,
    remove_tracked_ticker,
)
from db_constants import earnings_database, earnings_table_name, tracked_tickers_table_name
from data_push import update_ticker, refresh_all
from service_constants import port_number, refresh_hour, refresh_minute

logger = logging.getLogger(__name__)
base_dir = Path(__file__).parent


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class EarningsEncoder(json.JSONEncoder):
    """JSON encoder that handles date and Decimal types."""

    def default(self, obj):
        if isinstance(obj, dt.date):
            return str(obj)
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)


def format_record(rec) -> str:
    """Format a single asyncpg Record as a readable text line."""
    parts = []
    for key in rec.keys():
        val = rec[key]
        if isinstance(val, Decimal):
            parts.append(f"{key}: {val:.4f}")
        else:
            parts.append(f"{key}: {val}")
    return ",\t".join(parts)


def records_to_text(records) -> str:
    """Format a list of records as counted text output."""
    if not records:
        return "0 entries"
    lines = [format_record(r) for r in records]
    return f"{len(lines)} entries\n" + "\n".join(lines)


# ---------------------------------------------------------------------------
# Route handlers
# ---------------------------------------------------------------------------

async def handle_all(request):
    """Return every earnings record in the database."""
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        records = await get_all(conn, earnings_table_name)
    return web.Response(text=records_to_text(records))


async def handle_tickers(request):
    """Return the list of tracked tickers."""
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        records = await get_tracked_tickers(conn, tracked_tickers_table_name)
    tickers = sorted(r["ticker"] for r in records)
    return web.Response(text=f"{len(tickers)} tickers\n" + "\n".join(tickers))


async def handle_quarters(request):
    """Return all distinct fiscal quarters present in the database."""
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        records = await get_list(conn, earnings_table_name, "fiscal_quarter")
    quarters = sorted(r["fiscal_quarter"] for r in records)
    return web.Response(text=f"{len(quarters)} quarters\n" + "\n".join(quarters))


async def handle_upcoming(request):
    """Return earnings records with dates today or later."""
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        records = await get_upcoming(conn, earnings_table_name)
    return web.Response(text=records_to_text(records))


async def handle_ticker(request):
    """Return all earnings records for a specific ticker.

    If the ticker has no data in the database, a fetch-on-miss request
    to yfinance is triggered automatically (but the ticker is NOT added
    to the tracked list — use ``/add/{ticker}`` for that).
    """
    ticker = request.match_info["ticker"].upper()
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        records = await get_ticker(conn, earnings_table_name, ticker)
        if not records:
            await update_ticker(conn, ticker)
            records = await get_ticker(conn, earnings_table_name, ticker)
    return web.Response(text=records_to_text(records))


async def handle_quarter(request):
    """Return all earnings records for a specific fiscal quarter."""
    quarter = request.match_info["quarter"].upper()
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        records = await get_quarter(conn, earnings_table_name, quarter)
    return web.Response(text=records_to_text(records))


async def handle_entry(request):
    """Return a single earnings record as text (fetch-on-miss)."""
    ticker = request.match_info["ticker"].upper()
    quarter = request.match_info["quarter"].upper()
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        record = await get_entry(conn, earnings_table_name, ticker, quarter)
        if not record:
            await update_ticker(conn, ticker)
            record = await get_entry(conn, earnings_table_name, ticker, quarter)
        if not record:
            return web.Response(text="No entry found", status=404)
    return web.Response(text=format_record(record))


async def handle_entry_json(request):
    """Return a single earnings record as JSON (fetch-on-miss)."""
    ticker = request.match_info["ticker"].upper()
    quarter = request.match_info["quarter"].upper()
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        record = await get_entry(conn, earnings_table_name, ticker, quarter)
        if not record:
            await update_ticker(conn, ticker)
            record = await get_entry(conn, earnings_table_name, ticker, quarter)
        if not record:
            return web.json_response({"error": "No entry found"}, status=404)
    return web.json_response(
        dict(record),
        dumps=lambda x: json.dumps(x, cls=EarningsEncoder),
    )


async def handle_date(request):
    """Return only the earnings date for a given ticker and quarter."""
    ticker = request.match_info["ticker"].upper()
    quarter = request.match_info["quarter"].upper()
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        val = await get_entry_attribute(
            conn, earnings_table_name, ticker, quarter, "earnings_date"
        )
        if val is None:
            await update_ticker(conn, ticker)
            val = await get_entry_attribute(
                conn, earnings_table_name, ticker, quarter, "earnings_date"
            )
        if val is None:
            return web.Response(text="No entry found", status=404)
    return web.Response(text=str(val))


async def handle_refresh(request):
    """Manually trigger a refresh of all tracked tickers from yfinance."""
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        tickers = await refresh_all(conn)
    return web.Response(
        text=f"Refreshed {len(tickers)} tickers: " + ", ".join(tickers)
    )


async def handle_add(request):
    """Add a ticker to the tracked list and immediately fetch its data."""
    ticker = request.match_info["ticker"].upper()
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        await insert_tracked_ticker(conn, tracked_tickers_table_name, ticker)
        count = await update_ticker(conn, ticker)
    return web.Response(text=f"Added {ticker} — fetched {count} earnings records")


async def handle_remove(request):
    """Remove a ticker from the tracked list (earnings data is kept)."""
    ticker = request.match_info["ticker"].upper()
    pool = request.app["pool"]
    async with pool.acquire() as conn:
        await remove_tracked_ticker(conn, tracked_tickers_table_name, ticker)
    return web.Response(text=f"Removed {ticker} from tracked tickers")


async def handle_health(request):
    """Simple health-check: verifies the database connection."""
    pool = request.app["pool"]
    try:
        async with pool.acquire() as conn:
            await conn.execute("SELECT 1")
        return web.json_response({"status": "ok", "database": "connected"})
    except Exception as e:
        return web.json_response(
            {"status": "error", "database": str(e)}, status=500
        )


async def index_handler(request):
    """Serve the demo HTML page."""
    html_path = base_dir / "index.html"
    if html_path.exists():
        return web.FileResponse(html_path)
    return web.Response(text="index.html not found", status=404)


# ---------------------------------------------------------------------------
# Lifecycle: pool creation, scheduled refresh, shutdown
# ---------------------------------------------------------------------------

async def scheduled_refresh(app):
    """Background task that refreshes all tracked tickers once per day.

    Runs at the hour/minute configured via EARNINGS_REFRESH_HOUR and
    EARNINGS_REFRESH_MINUTE (defaults to 06:00 local time).
    """
    try:
        while True:
            now = dt.datetime.now()
            target = now.replace(
                hour=refresh_hour, minute=refresh_minute,
                second=0, microsecond=0,
            )
            if target <= now:
                target += dt.timedelta(days=1)
            wait = (target - now).total_seconds()
            logger.info("Next scheduled refresh at %s (in %ds)", target, int(wait))
            await asyncio.sleep(wait)
            logger.info("Starting scheduled refresh")
            async with app["pool"].acquire() as conn:
                await refresh_all(conn)
            logger.info("Scheduled refresh complete")
    except asyncio.CancelledError:
        pass


async def create_db_pool(app):
    """Startup hook: create connection pool, build tables, start scheduler."""
    pool = await connect_to_database(earnings_database)
    app["pool"] = pool
    async with pool.acquire() as conn:
        await build_table(conn, earnings_table_name)
        await build_table(conn, tracked_tickers_table_name)
    logger.info("Database pool created and tables initialised")
    app["scheduler"] = asyncio.create_task(scheduled_refresh(app))


async def close_db_pool(app):
    """Cleanup hook: cancel scheduler and close pool."""
    app["scheduler"].cancel()
    try:
        await app["scheduler"]
    except asyncio.CancelledError:
        pass
    await app["pool"].close()
    logger.info("Database pool closed")


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------

def init_app() -> web.Application:
    app = web.Application()

    app.router.add_get("/", index_handler)
    app.router.add_get("/html", index_handler)
    app.router.add_get("/all", handle_all)
    app.router.add_get("/tickers", handle_tickers)
    app.router.add_get("/quarters", handle_quarters)
    app.router.add_get("/upcoming", handle_upcoming)
    app.router.add_get("/ticker/{ticker}", handle_ticker)
    app.router.add_get("/quarter/{quarter}", handle_quarter)
    app.router.add_get("/entry/{ticker}/{quarter}", handle_entry)
    app.router.add_get("/entry_json/{ticker}/{quarter}", handle_entry_json)
    app.router.add_get("/date/{ticker}/{quarter}", handle_date)
    app.router.add_get("/refresh", handle_refresh)
    app.router.add_get("/add/{ticker}", handle_add)
    app.router.add_get("/remove/{ticker}", handle_remove)
    app.router.add_get("/health", handle_health)

    app.on_startup.append(create_db_pool)
    app.on_cleanup.append(close_db_pool)
    return app


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )
    app = init_app()
    web.run_app(app, port=port_number)
