"""Offline, deterministic SYNTHETIC prices (seeded GBM with regimes). Not real market data."""

from __future__ import annotations

import zlib
from datetime import date
from functools import lru_cache

import pandas as pd
from backtester.data.synthetic import Regime, generate_synthetic_ohlcv

CALENDAR_START = "2010-01-04"
CALENDAR_DAYS = 5600  # business days, roughly 2010-01-04 to 2031-06
REGIMES = (
    Regime("bull", drift=0.15, volatility=0.16),
    Regime("bear", drift=-0.15, volatility=0.28),
    Regime("sideways", drift=0.03, volatility=0.12),
)


@lru_cache(maxsize=64)
def _series(symbol: str, seed: int) -> pd.DataFrame:
    # Each symbol gets its own stable seed and starting price, so "AAPL" and "MSFT" differ
    # but every run returns the same bars for the same symbol.
    digest = zlib.crc32(symbol.encode("utf-8"))
    frame = generate_synthetic_ohlcv(
        symbols=[symbol],
        start=CALENDAR_START,
        periods=CALENDAR_DAYS,
        seed=seed + digest % 100_000,
        regimes=REGIMES,
        initial_price=20.0 + digest % 180,
    )
    frame = frame.set_index(pd.DatetimeIndex(frame["date"], name="timestamp"))
    return frame[["open", "high", "low", "close", "volume"]].astype(float)


class SyntheticProvider:
    """Default provider. Works offline and returns identical data on every call."""

    name = "synthetic"
    synthetic = True

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed

    def history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        frame = _series(symbol, self.seed)
        return frame.loc[pd.Timestamp(start) : pd.Timestamp(end)].copy()
