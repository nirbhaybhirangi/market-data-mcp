"""Technical indicators on pandas Series. Every function returns values aligned to the input
index, with ``NaN`` until enough bars exist.

Definitions:

* **SMA(n)**: mean of the last n closes
* **EMA(n)**: ``alpha = 2 / (n + 1)``, seeded with the SMA of the first n values, then
  ``ema_t = alpha * x_t + (1 - alpha) * ema_{t-1}``
* **RSI(n)** (Wilder): average gain/loss seeded with the simple mean of the first n changes,
  then ``avg_t = (avg_{t-1} * (n - 1) + x_t) / n``; ``RSI = 100 - 100 / (1 + gain / loss)``
* **MACD(fast, slow, signal)**: ``EMA(fast) - EMA(slow)``, signal = EMA(signal) of MACD,
  histogram = MACD - signal
* **Bollinger(n, k)**: SMA(n) +/- k * population standard deviation of the last n closes
* **ATR(n)** (Wilder): true range ``max(high - low, |high - prev close|, |low - prev close|)``
  smoothed like RSI, seeded with the mean of the first n true ranges
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _check_window(n: int, name: str = "window") -> None:
    if not isinstance(n, int) or n < 1:
        raise ValueError(f"{name} must be a positive integer, got {n!r}")


def sma(close: pd.Series, window: int = 20) -> pd.Series:
    _check_window(window)
    return close.rolling(window, min_periods=window).mean()


def _seeded_recursive(values: np.ndarray, n: int, weight_new: float, start: int = 0) -> np.ndarray:
    """Seed with the mean of ``values[start:start+n]`` then apply
    ``out_t = weight_new * x_t + (1 - weight_new) * out_{t-1}``. NaN before the seed."""
    out = np.full(len(values), np.nan)
    first = start + n - 1
    if first >= len(values):
        return out
    out[first] = values[start : start + n].mean()
    prev = float(out[first])
    for t in range(first + 1, len(values)):
        prev = weight_new * float(values[t]) + (1 - weight_new) * prev
        out[t] = prev
    return out


def ema(close: pd.Series, span: int = 20) -> pd.Series:
    _check_window(span, "span")
    values = close.to_numpy(dtype=float)
    valid = np.flatnonzero(~np.isnan(values))
    start = int(valid[0]) if len(valid) else len(values)
    return pd.Series(_seeded_recursive(values, span, 2 / (span + 1), start), index=close.index)


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    _check_window(period, "period")
    change = close.diff().to_numpy(dtype=float)
    gains = np.where(change > 0, change, 0.0)
    losses = np.where(change < 0, -change, 0.0)
    # Changes start at index 1 (index 0 has no previous close).
    avg_gain = _seeded_recursive(gains, period, 1 / period, start=1)
    avg_loss = _seeded_recursive(losses, period, 1 / period, start=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = avg_gain / avg_loss
        values = 100 - 100 / (1 + rs)
    values = np.where((avg_loss == 0) & (avg_gain > 0), 100.0, values)
    values = np.where((avg_loss == 0) & (avg_gain == 0), 50.0, values)
    values[np.isnan(avg_gain)] = np.nan
    return pd.Series(values, index=close.index)


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    if fast >= slow:
        raise ValueError("MACD needs fast < slow")
    line = ema(close, fast) - ema(close, slow)
    signal_line = ema(line, signal)
    return pd.DataFrame(
        {"macd": line, "signal": signal_line, "histogram": line - signal_line}, index=close.index
    )


def bollinger(close: pd.Series, window: int = 20, num_std: float = 2.0) -> pd.DataFrame:
    _check_window(window)
    mid = sma(close, window)
    std = close.rolling(window, min_periods=window).std(ddof=0)
    return pd.DataFrame(
        {"middle": mid, "upper": mid + num_std * std, "lower": mid - num_std * std},
        index=close.index,
    )


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev_close = close.shift(1)
    ranges = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1)
    tr = ranges.max(axis=1)
    tr.iloc[0] = high.iloc[0] - low.iloc[0]
    return tr


def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    _check_window(period, "period")
    tr = true_range(high, low, close).to_numpy(dtype=float)
    return pd.Series(_seeded_recursive(tr, period, 1 / period), index=close.index)


INDICATORS = ("sma", "ema", "rsi", "macd", "bollinger", "atr")
