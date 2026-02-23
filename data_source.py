import datetime as dt
import math
import logging
from typing import Optional

import yfinance as yf

logger = logging.getLogger(__name__)


def date_to_quarter(d: dt.date) -> str:
    """Convert a date to its calendar quarter label.

    The quarter corresponds to when the earnings report happens, not
    the fiscal period being reported on (which varies by company).
    Example: 2024-01-25 -> '2024Q1', 2024-07-31 -> '2024Q3'.
    """
    quarter = (d.month - 1) // 3 + 1
    return f"{d.year}Q{quarter}"


def _clean(val) -> Optional[float]:
    """Convert NaN / pandas NA to None for database storage."""
    if val is None:
        return None
    try:
        if math.isnan(val):
            return None
    except TypeError:
        pass
    return float(val)


def load_earnings(ticker: str, limit: int = 12) -> list[dict]:
    """Fetch earnings dates and EPS data from yfinance.

    Returns a list of dicts sorted in chronological order with keys:
        ticker, fiscal_quarter, earnings_date, eps_estimate,
        reported_eps, surprise_pct

    The ``limit`` parameter controls how many earnings events yfinance
    returns (default 12, roughly 3 years of quarterly data).
    """
    try:
        t = yf.Ticker(ticker)
        df = t.get_earnings_dates(limit=limit)
        if df is None or df.empty:
            logger.warning("No earnings data for %s", ticker)
            return []

        results = []
        for idx in sorted(df.index):
            row = df.loc[idx]
            earnings_date = (
                idx.date() if hasattr(idx, "date") else idx
            )
            quarter = date_to_quarter(earnings_date)
            results.append(
                {
                    "ticker": ticker.upper(),
                    "fiscal_quarter": quarter,
                    "earnings_date": earnings_date,
                    "eps_estimate": _clean(row.get("EPS Estimate")),
                    "reported_eps": _clean(row.get("Reported EPS")),
                    "surprise_pct": _clean(row.get("Surprise(%)")),
                }
            )
        return results
    except Exception as e:
        logger.error("Error fetching earnings for %s: %s", ticker, e)
        return []
