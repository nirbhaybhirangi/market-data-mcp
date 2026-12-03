"""Indicator math against values worked out by hand."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from market_data_mcp import indicators as ind


def s(values):
    return pd.Series([float(v) for v in values])


def test_sma():
    out = ind.sma(s([1, 2, 3, 4, 5]), 3)
    assert np.isnan(out[:2]).all()
    assert list(out[2:]) == [2.0, 3.0, 4.0]


def test_ema_seeded_with_sma():
    # span 3 -> alpha 0.5; seed = mean(1, 2, 3) = 2; then 0.5*4 + 0.5*2 = 3; 0.5*5 + 0.5*3 = 4
    out = ind.ema(s([1, 2, 3, 4, 5]), 3)
    assert np.isnan(out[:2]).all()
    assert list(out[2:]) == [2.0, 3.0, 4.0]
    # seed mean(2, 4, 6) = 4; 0.5*20 + 0.5*4 = 12
    assert ind.ema(s([2, 4, 6, 20]), 3).iloc[-1] == 12.0


def test_rsi_wilder():
    # period 3; first three changes -1 -> avg gain 0, avg loss 1 -> RSI 0.
    # then +1, +1, +1: gain 1/3, 5/9, 19/27; loss 2/3, 4/9, 8/27 -> RS 19/8 -> 70.370...
    out = ind.rsi(s([10, 9, 8, 7, 8, 9, 10]), 3)
    assert np.isnan(out[:3]).all()
    assert out[3] == 0.0
    assert out[4] == pytest.approx(100 - 100 / 1.5)
    assert out.iloc[-1] == pytest.approx(100 - 100 / (1 + 19 / 8))
    assert ind.rsi(s([1, 2, 3, 4]), 3).iloc[-1] == 100.0
    assert ind.rsi(s([5, 5, 5, 5]), 3).iloc[-1] == 50.0


def test_macd_on_a_straight_line():
    # On closes rising by 1 per bar: EMA(2) settles at x - 0.5, EMA(3) at x - 1,
    # so MACD = 0.5 from the first bar where both exist, signal = 0.5, histogram = 0.
    out = ind.macd(s(range(1, 11)), fast=2, slow=3, signal=2)
    assert out["macd"].iloc[2] == pytest.approx(0.5)
    assert out["macd"].iloc[-1] == pytest.approx(0.5)
    assert out["signal"].iloc[-1] == pytest.approx(0.5)
    assert out["histogram"].iloc[-1] == pytest.approx(0.0)
    assert math.isnan(out["signal"].iloc[2])  # signal needs two MACD values
    with pytest.raises(ValueError):
        ind.macd(s(range(10)), fast=5, slow=5)


def test_bollinger_uses_population_std():
    out = ind.bollinger(s([1, 2, 3]), window=3, num_std=2)
    std = math.sqrt(2 / 3)
    assert out["middle"].iloc[-1] == 2.0
    assert out["upper"].iloc[-1] == pytest.approx(2 + 2 * std)
    assert out["lower"].iloc[-1] == pytest.approx(2 - 2 * std)


def test_true_range_and_atr_with_gap():
    high, low, close = s([10, 11, 15]), s([8, 9, 13]), s([9, 10, 14])
    # TR: bar0 = 10-8 = 2; bar1 = max(2, |11-9|, |9-9|) = 2; bar2 = max(2, |15-10|, |13-10|) = 5
    assert list(ind.true_range(high, low, close)) == [2.0, 2.0, 5.0]
    out = ind.atr(high, low, close, period=2)
    assert math.isnan(out[0])
    assert out[1] == 2.0  # seed: mean(2, 2)
    assert out[2] == pytest.approx((2.0 * 1 + 5.0) / 2)  # Wilder: (prev * (n-1) + tr) / n


def test_invalid_windows():
    with pytest.raises(ValueError):
        ind.sma(s([1, 2]), 0)
    with pytest.raises(ValueError):
        ind.rsi(s([1, 2]), -1)


def test_short_series_is_all_nan():
    assert ind.ema(s([1, 2]), 5).isna().all()
    assert ind.atr(s([2]), s([1]), s([1.5]), 3).isna().all()
