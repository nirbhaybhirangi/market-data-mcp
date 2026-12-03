from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from market_data_mcp.config import Settings
from market_data_mcp.validation import (
    InputError,
    resample,
    validate_interval,
    validate_range,
    validate_symbol,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("aapl", "AAPL"), (" SPY ", "SPY"), ("BRK.B", "BRK.B"), ("BF-B", "BF-B")],
)
def test_valid_symbols(raw, expected):
    assert validate_symbol(raw) == expected


@pytest.mark.parametrize("raw", ["", "1ABC", "TOOLONGSYM", "AAPL;DROP", "../etc", "A B", 42])
def test_invalid_symbols(raw):
    with pytest.raises(InputError):
        validate_symbol(raw)


def test_date_ranges():
    today = date(2025, 6, 30)
    assert validate_range("2024-01-01", "2024-12-31", today) == (
        date(2024, 1, 1),
        date(2024, 12, 31),
    )
    assert validate_range("2024-01-01", None, today)[1] == today
    assert validate_range("2024-01-01", "2030-01-01", today)[1] == today  # future end clamped
    bad_ranges = [
        ("2024-13-01", None),
        ("2024-02-01", "2024-01-01"),
        ("1980-01-01", None),
        ("1990-01-01", "2025-01-01"),
    ]
    for start, end in bad_ranges:
        with pytest.raises(InputError):
            validate_range(start, end, today=today)


def test_interval_and_resample():
    assert validate_interval("1wk") == "1wk"
    with pytest.raises(InputError):
        validate_interval("5m")
    idx = pd.bdate_range("2024-01-01", periods=10)  # Mon 1 Jan .. Fri 12 Jan
    daily = pd.DataFrame(
        {
            "open": range(1, 11),
            "high": range(2, 12),
            "low": range(0, 10),
            "close": range(1, 11),
            "volume": [10] * 10,
        },
        index=idx,
        dtype=float,
    )
    weekly = resample(daily, "1wk")
    assert len(weekly) == 2
    first = weekly.iloc[0]
    assert (first["open"], first["high"], first["low"], first["close"]) == (1, 6, 0, 5)
    assert first["volume"] == 50
    assert resample(daily, "1d") is daily


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "YFinance")
    monkeypatch.setenv("MARKET_DATA_MCP_ALLOW_ORDERS", "yes")  # only "true" enables orders
    monkeypatch.setenv("MARKET_DATA_MCP_MAX_NOTIONAL", "2500")
    s = Settings.from_env()
    assert (s.provider, s.allow_orders, s.max_notional) == ("yfinance", False, 2500.0)
    monkeypatch.setenv("MARKET_DATA_MCP_ALLOW_ORDERS", "TRUE")
    assert Settings.from_env().allow_orders is True
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "bloomberg")
    with pytest.raises(ValueError):
        Settings.from_env()
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "synthetic")
    monkeypatch.setenv("MARKET_DATA_MCP_CACHE_TTL", "soon")
    with pytest.raises(ValueError, match="number"):
        Settings.from_env()
