"""Input validation shared by every tool. Errors carry messages meant for the calling LLM."""

from __future__ import annotations

import re
from datetime import date

import pandas as pd

SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9]{0,5}([.\-][A-Z]{1,2})?$")
INTERVALS = ("1d", "1wk", "1mo")
EARLIEST_DATE = date(1990, 1, 1)
MAX_RANGE_DAYS = 366 * 30


class InputError(ValueError):
    """A tool argument is invalid. The message explains how to fix it."""


def validate_symbol(symbol: str) -> str:
    """Upper-case and check a US-style ticker such as ``AAPL``, ``BRK.B`` or ``SPY``."""
    if not isinstance(symbol, str):
        raise InputError("symbol must be a string such as 'AAPL'")
    cleaned = symbol.strip().upper()
    if not SYMBOL_RE.match(cleaned):
        raise InputError(
            f"invalid symbol {symbol!r}: use 1-6 letters/digits starting with a letter, "
            "optionally with a class suffix like BRK.B"
        )
    return cleaned


def parse_date(value: str, name: str) -> date:
    try:
        parsed = date.fromisoformat(value.strip())
    except (AttributeError, ValueError):
        raise InputError(f"{name} must be a date in YYYY-MM-DD format, got {value!r}") from None
    if parsed < EARLIEST_DATE:
        raise InputError(f"{name} must be on or after {EARLIEST_DATE.isoformat()}")
    return parsed


def validate_range(start: str, end: str | None, today: date | None = None) -> tuple[date, date]:
    """Parse and check a ``start``/``end`` pair; ``end`` defaults to today."""
    today = today or date.today()
    start_d = parse_date(start, "start")
    end_d = parse_date(end, "end") if end else today
    if end_d > today:
        end_d = today
    if start_d > end_d:
        raise InputError(f"start ({start_d}) must be on or before end ({end_d})")
    if (end_d - start_d).days > MAX_RANGE_DAYS:
        raise InputError("date range is limited to 30 years")
    return start_d, end_d


def validate_interval(interval: str) -> str:
    if interval not in INTERVALS:
        raise InputError(f"interval must be one of {INTERVALS}, got {interval!r}")
    return interval


def resample(frame: pd.DataFrame, interval: str) -> pd.DataFrame:
    """Aggregate daily OHLCV bars to weekly (``1wk``) or monthly (``1mo``) bars."""
    if interval == "1d" or frame.empty:
        return frame
    rule = {"1wk": "W-FRI", "1mo": "ME"}[interval]
    out = frame.resample(rule).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    return out.dropna(subset=["close"])
