"""Real daily bars from Alpaca market data (``alpaca`` extra, needs free API keys)."""

from __future__ import annotations

from datetime import date

import pandas as pd
from backtester.data.alpaca_feed import AlpacaFeed


class AlpacaProvider:
    name = "alpaca"
    synthetic = False

    def __init__(self, feed: str = "iex") -> None:
        self.feed = feed

    def history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        bars = AlpacaFeed([symbol], start=start.isoformat(), end=end.isoformat(), feed=self.feed)
        return bars.load()[symbol]
