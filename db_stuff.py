import datetime as dt
import asyncpg
import logging

from db_def import table_to_specs
from db_constants import host, pg_port_number
from db_secrets import postgres_user, postgres_password

logger = logging.getLogger(__name__)


async def connect_to_database(database: str) -> asyncpg.Pool:
    """Create connection pool, auto-creating database if it doesn't exist."""
    try:
        pool = await asyncpg.create_pool(
            user=postgres_user,
            password=postgres_password,
            host=host,
            port=pg_port_number,
            database=database,
        )
        return pool
    except asyncpg.InvalidCatalogNameError:
        sys_conn = await asyncpg.connect(
            user=postgres_user,
            password=postgres_password,
            host=host,
            port=pg_port_number,
            database="postgres",
        )
        await sys_conn.execute(f'CREATE DATABASE "{database}"')
        await sys_conn.close()
        pool = await asyncpg.create_pool(
            user=postgres_user,
            password=postgres_password,
            host=host,
            port=pg_port_number,
            database=database,
        )
        return pool


async def build_table(conn: asyncpg.Connection, table_name: str):
    """Create table if it doesn't exist."""
    specs = table_to_specs[table_name]
    await conn.execute(f"CREATE TABLE IF NOT EXISTS {table_name} ({specs})")


async def upsert_earning(conn: asyncpg.Connection, table_name: str, **kwargs):
    """Insert or update an earnings record.

    Uses ON CONFLICT DO UPDATE so newer data overwrites older data.
    Numeric fields use COALESCE so that a NULL in the new data does not
    erase an existing non-NULL value (e.g. an estimate already stored
    won't be wiped when the actual hasn't been reported yet).
    """
    fields = list(kwargs.keys())
    values = list(kwargs.values())
    placeholders = ", ".join(f"${i + 1}" for i in range(len(fields)))
    field_str = ", ".join(fields)

    coalesce_fields = {"eps_estimate", "reported_eps", "surprise_pct"}
    update_parts = []
    for f in fields:
        if f in ("ticker", "fiscal_quarter"):
            continue
        if f in coalesce_fields:
            update_parts.append(f"{f} = COALESCE(EXCLUDED.{f}, {table_name}.{f})")
        else:
            update_parts.append(f"{f} = EXCLUDED.{f}")
    update_str = ", ".join(update_parts)

    query = (
        f"INSERT INTO {table_name} ({field_str}) VALUES ({placeholders}) "
        f"ON CONFLICT (ticker, fiscal_quarter) DO UPDATE SET {update_str}"
    )
    await conn.execute(query, *values)


async def insert_tracked_ticker(conn: asyncpg.Connection, table_name: str, ticker: str):
    """Add a ticker to the tracked list (no-op if already present)."""
    await conn.execute(
        f"INSERT INTO {table_name} (ticker) VALUES ($1) ON CONFLICT DO NOTHING",
        ticker,
    )


async def remove_tracked_ticker(conn: asyncpg.Connection, table_name: str, ticker: str):
    """Remove a ticker from the tracked list."""
    await conn.execute(f"DELETE FROM {table_name} WHERE ticker = $1", ticker)


async def get_tracked_tickers(conn: asyncpg.Connection, table_name: str):
    """Get all tracked tickers, sorted alphabetically."""
    return await conn.fetch(f"SELECT ticker FROM {table_name} ORDER BY ticker")


async def get_all(conn: asyncpg.Connection, table_name: str):
    """Get all earnings records."""
    return await conn.fetch(
        f"SELECT * FROM {table_name} ORDER BY ticker, fiscal_quarter"
    )


async def get_ticker(conn: asyncpg.Connection, table_name: str, ticker: str):
    """Get all earnings records for a given ticker."""
    return await conn.fetch(
        f"SELECT * FROM {table_name} WHERE ticker = $1 ORDER BY fiscal_quarter",
        ticker,
    )


async def get_quarter(conn: asyncpg.Connection, table_name: str, quarter: str):
    """Get all earnings records for a given fiscal quarter."""
    return await conn.fetch(
        f"SELECT * FROM {table_name} WHERE fiscal_quarter = $1 ORDER BY ticker",
        quarter,
    )


async def get_entry(
    conn: asyncpg.Connection, table_name: str, ticker: str, quarter: str
):
    """Get a single earnings record by ticker and quarter."""
    return await conn.fetchrow(
        f"SELECT * FROM {table_name} WHERE ticker = $1 AND fiscal_quarter = $2",
        ticker,
        quarter,
    )


async def get_entry_attribute(
    conn: asyncpg.Connection,
    table_name: str,
    ticker: str,
    quarter: str,
    attribute: str,
):
    """Get a single attribute for a given ticker and quarter."""
    row = await conn.fetchrow(
        f"SELECT {attribute} FROM {table_name}"
        f" WHERE ticker = $1 AND fiscal_quarter = $2",
        ticker,
        quarter,
    )
    return row[attribute] if row else None


async def get_list(conn: asyncpg.Connection, table_name: str, column_str: str):
    """Get distinct values for a column."""
    return await conn.fetch(f"SELECT DISTINCT {column_str} FROM {table_name}")


async def get_upcoming(
    conn: asyncpg.Connection, table_name: str, from_date: dt.date = None
):
    """Get earnings with dates on or after from_date (defaults to today)."""
    if from_date is None:
        from_date = dt.date.today()
    return await conn.fetch(
        f"SELECT * FROM {table_name}"
        f" WHERE earnings_date >= $1 ORDER BY earnings_date, ticker",
        from_date,
    )


async def truncate_table(conn: asyncpg.Connection, table_name: str):
    """Remove all rows from a table."""
    await conn.execute(f"TRUNCATE {table_name}")


async def drop_table(conn: asyncpg.Connection, table_name: str):
    """Drop a table."""
    await conn.execute(f"DROP TABLE IF EXISTS {table_name}")
