table_to_specs = {
    "earnings_table":
        "ticker TEXT NOT NULL, "
        "fiscal_quarter TEXT NOT NULL, "
        "earnings_date DATE NOT NULL, "
        "eps_estimate NUMERIC(12, 4), "
        "reported_eps NUMERIC(12, 4), "
        "surprise_pct NUMERIC(12, 4), "
        "PRIMARY KEY (ticker, fiscal_quarter)",
    "tracked_tickers":
        "ticker TEXT PRIMARY KEY, "
        "added_date DATE NOT NULL DEFAULT CURRENT_DATE",
}
