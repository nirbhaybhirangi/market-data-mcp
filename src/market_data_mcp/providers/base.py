"""The ``MarketDataProvider`` protocol and a TTL cache that wraps any provider."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date
from typing import Protocol, runtime_checkable

import pandas as pd


@runtime_checkable
class MarketDataProvider(Protocol):
    """Returns daily OHLCV bars (columns ``open, high, low, close, volume``)."""

    name: str
    synthetic: bool  # True when the data is generated, not real market data

    def history(self, symbol: str, start: date, end: date) -> pd.DataFrame: ...


class CachedProvider:
    """Caches ``history`` results for ``ttl`` seconds, keyed by (symbol, start, end)."""

    def __init__(
        self,
        inner: MarketDataProvider,
        ttl: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
        max_entries: int = 256,
    ) -> None:
        self.inner = inner
        self.ttl = ttl
        self._clock = clock
        self._max_entries = max_entries
        self._store: dict[tuple[str, date, date], tuple[float, pd.DataFrame]] = {}
        self.hits = 0
        self.misses = 0

    @property
    def name(self) -> str:
        return self.inner.name

    @property
    def synthetic(self) -> bool:
        return self.inner.synthetic

    def history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        key = (symbol, start, end)
        now = self._clock()
        cached = self._store.get(key)
        if cached is not None and now - cached[0] < self.ttl:
            self.hits += 1
            return cached[1].copy()
        self.misses += 1
        frame = self.inner.history(symbol, start, end)
        if len(self._store) >= self._max_entries:
            oldest = min(self._store, key=lambda k: self._store[k][0])
            del self._store[oldest]
        self._store[key] = (now, frame)
        return frame.copy()
