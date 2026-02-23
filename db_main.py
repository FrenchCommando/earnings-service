import asyncio

from db_stuff import connect_to_database, build_table, get_all
from db_constants import earnings_database, earnings_table_name, tracked_tickers_table_name


async def get_pool():
    return await connect_to_database(earnings_database)


async def init_tables():
    """Create database and tables if they don't exist."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await build_table(conn, earnings_table_name)
        await build_table(conn, tracked_tickers_table_name)
    await pool.close()


async def get_all_main():
    """Print all earnings records (utility)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        records = await get_all(conn, earnings_table_name)
        for r in records:
            print(dict(r))
    await pool.close()


if __name__ == "__main__":
    asyncio.run(init_tables())
