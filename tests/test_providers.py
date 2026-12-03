from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from market_data_mcp.providers import (
    CachedProvider,
    MarketDataProvider,
    SyntheticProvider,
    make_provider,
)

START, END = date(2024, 1, 1), date(2024, 3, 31)


def test_synthetic_is_deterministic_and_symbol_specific():
    p = SyntheticProvider()
    a = p.history("AAPL", START, END)
    pd.testing.assert_frame_equal(a, SyntheticProvider().history("AAPL", START, END))
    assert not a["close"].equals(p.history("MSFT", START, END)["close"])
    assert a.index.min() >= pd.Timestamp(START)
    assert a.index.max() <= pd.Timestamp(END)
    assert list(a.columns) == ["open", "high", "low", "close", "volume"]
    assert (a["high"] >= a[["open", "close"]].max(axis=1)).all()
    assert p.synthetic is True


class CountingProvider:
    name = "counting"
    synthetic = False

    def __init__(self):
        self.calls = 0

    def history(self, symbol, start, end):
        self.calls += 1
        return pd.DataFrame({"close": [1.0]})


def test_cache_respects_ttl():
    now = [0.0]
    inner = CountingProvider()
    cached = CachedProvider(inner, ttl=60, clock=lambda: now[0])
    cached.history("A", START, END)
    cached.history("A", START, END)
    assert inner.calls == 1
    assert cached.hits == 1
    now[0] = 61
    cached.history("A", START, END)
    assert inner.calls == 2
    cached.history("B", START, END)
    assert inner.calls == 3
    assert isinstance(cached, MarketDataProvider)
    assert (cached.name, cached.synthetic) == ("counting", False)


def test_cache_returns_copies_and_evicts():
    inner = CountingProvider()
    cached = CachedProvider(inner, ttl=60, max_entries=2)
    frame = cached.history("A", START, END)
    frame.loc[0, "close"] = 99.0
    assert cached.history("A", START, END)["close"].iloc[0] == 1.0
    cached.history("B", START, END)
    cached.history("C", START, END)
    assert len(cached._store) == 2


def test_make_provider():
    assert make_provider("synthetic").synthetic is True
    assert make_provider("yfinance").name == "yfinance"
    assert make_provider("alpaca").name == "alpaca"
    with pytest.raises(ValueError):
        make_provider("other")
