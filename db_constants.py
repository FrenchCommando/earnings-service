import os

earnings_database = os.environ.get("EARNINGS_DB_NAME", "earnings")
earnings_table_name = "earnings_table"
tracked_tickers_table_name = "tracked_tickers"
host = os.environ.get("EARNINGS_DB_HOST", "localhost")
pg_port_number = int(os.environ.get("EARNINGS_DB_PORT", "5432"))
