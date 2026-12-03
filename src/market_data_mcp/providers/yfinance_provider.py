"""Real daily bars from Yahoo Finance (``yfinance`` extra), split/dividend adjusted."""

from __future__ import annotations

from datetime import date

import pandas as pd
from backtester.data.yfinance_feed import YFinanceFeed


class YFinanceProvider:
    name = "yfinance"
    synthetic = False

    def history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        feed = YFinanceFeed([symbol], start=start.isoformat(), end=end.isoformat())
        return feed.load()[symbol]
