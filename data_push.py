import asyncio
import logging

from db_stuff import upsert_earning, get_tracked_tickers
from db_constants import earnings_table_name, tracked_tickers_table_name
from data_source import load_earnings

logger = logging.getLogger(__name__)

# Delay between successive yfinance requests to avoid rate-limiting.
FETCH_DELAY_SECONDS = 1.0


async def update_ticker(conn, ticker: str, limit: int = 12) -> int:
    """Fetch earnings for *ticker* from yfinance and upsert into the database.

    Returns the number of records upserted.
    """
    logger.info("Fetching earnings for %s (limit=%d)", ticker, limit)
    records = await asyncio.to_thread(load_earnings, ticker, limit)
    count = 0
    for rec in records:
        await upsert_earning(conn, earnings_table_name, **rec)
        count += 1
    logger.info("Upserted %d earnings records for %s", count, ticker)
    return count


async def refresh_all(conn) -> list[str]:
    """Refresh earnings data for every tracked ticker.

    Iterates through the ``tracked_tickers`` table, fetches the latest
    data from yfinance for each, and upserts into the database.
    A short delay is inserted between tickers to avoid rate-limiting.

    Returns the list of tickers that were refreshed.
    """
    rows = await get_tracked_tickers(conn, tracked_tickers_table_name)
    tickers = [r["ticker"] for r in rows]
    logger.info("Refreshing %d tickers: %s", len(tickers), tickers)
    for ticker in tickers:
        try:
            await update_ticker(conn, ticker)
        except Exception as e:
            logger.error("Error refreshing %s: %s", ticker, e)
        if len(tickers) > 1:
            await asyncio.sleep(FETCH_DELAY_SECONDS)
    return tickers
