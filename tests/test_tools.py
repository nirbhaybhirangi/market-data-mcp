"""Every tool function called directly against the offline synthetic provider."""

from __future__ import annotations

import pytest

from market_data_mcp import tools
from market_data_mcp.config import Settings
from market_data_mcp.validation import InputError


def test_get_quote(deps):
    q = tools.get_quote(deps, "aapl")
    assert q.symbol == "AAPL"
    assert q.synthetic is True
    assert "SYNTHETIC" in q.note
    assert q.as_of <= "2025-06-30"
    assert q.change == pytest.approx(q.price - q.previous_close, abs=1e-3)


def test_get_history_rows_and_cap(deps):
    h = tools.get_history(deps, "SPY", "2024-01-01", "2024-12-31")
    assert h.columns == ["date", "open", "high", "low", "close", "volume"]
    assert h.rows == len(h.data) > 200
    assert h.data[0][0] >= "2024-01-01"
    assert not h.truncated
    capped = tools.get_history(deps, "SPY", "2024-01-01", "2024-12-31", max_rows=10)
    assert capped.rows == 10
    assert capped.truncated
    assert capped.data[-1] == h.data[-1]  # keeps the most recent rows
    monthly = tools.get_history(deps, "SPY", "2024-01-01", "2024-12-31", interval="1mo")
    assert monthly.rows == 12


def test_get_history_server_cap(deps):
    deps.settings = Settings(max_rows=20)
    out = tools.get_history(deps, "SPY", "2020-01-01", "2024-12-31", max_rows=5000)
    assert out.rows == 20


def test_get_history_rejects_bad_input(deps):
    with pytest.raises(InputError):
        tools.get_history(deps, "SPY", "2024-12-31", "2024-01-01")
    with pytest.raises(InputError):
        tools.get_history(deps, "SPY", "2024-01-01", interval="1h")


def test_compute_indicators_defaults_and_params(deps):
    out = tools.compute_indicators(deps, "MSFT")
    expected = {
        "sma_20",
        "ema_20",
        "rsi_14",
        "macd",
        "macd_signal",
        "macd_histogram",
        "bb_middle",
        "bb_upper",
        "bb_lower",
        "atr_14",
    }
    assert set(out.latest) == expected
    assert all(v is not None for v in out.latest.values())
    assert len(out.recent) == 5
    assert len(out.recent[0]) == len(out.columns)
    assert 0 <= out.latest["rsi_14"] <= 100
    assert out.latest["bb_lower"] < out.latest["bb_middle"] < out.latest["bb_upper"]

    custom = tools.compute_indicators(
        deps, "MSFT", ["sma", "rsi"], {"sma": {"window": 50}}, lookback=3
    )
    assert set(custom.latest) == {"sma_50", "rsi_14"}
    assert custom.params == {"sma": {"window": 50}, "rsi": {"period": 14}}


def test_compute_indicators_matches_history(deps):
    out = tools.compute_indicators(deps, "SPY", ["sma"], {"sma": {"window": 5}}, end="2024-06-28")
    history = tools.get_history(deps, "SPY", "2024-06-01", "2024-06-28")
    closes = [row[4] for row in history.data]
    assert out.latest["sma_5"] == pytest.approx(sum(closes[-5:]) / 5, abs=1e-3)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"indicators": ["vwap"]},
        {"indicators": ["sma"], "params": {"rsi": {"period": 3}}},
        {"indicators": ["sma"], "params": {"sma": {"length": 3}}},
        {"indicators": ["sma"], "params": {"sma": {"window": 0}}},
    ],
)
def test_compute_indicators_rejects_bad_input(deps, kwargs):
    with pytest.raises(InputError):
        tools.compute_indicators(deps, "SPY", **kwargs)


def test_run_backtest_with_benchmark(deps):
    out = tools.run_backtest(
        deps, "AAPL", "sma", {"fast": 20, "slow": 50}, "2022-01-01", "2024-12-31"
    )
    assert out.start >= "2022-01-01"
    assert out.end <= "2024-12-31"
    assert (out.params["fast"], out.params["slow"]) == (20, 50)
    assert out.trades.count == out.metrics["num_trades"]
    assert out.trades.wins + out.trades.losses <= out.trades.count
    assert out.benchmark is not None
    assert "sharpe" in out.benchmark
    assert out.synthetic is True
    # Warm-up bars before `start` are history only; the equity curve covers start..end.
    history = tools.get_history(deps, "AAPL", "2022-01-01", "2024-12-31", max_rows=5000)
    assert out.bars == history.rows


def test_run_backtest_buyhold_and_rsi(deps):
    bh = tools.run_backtest(deps, "SPY", "buyhold", start="2024-01-01", end="2024-12-31")
    assert bh.benchmark is None
    assert bh.trades.open_position is not None
    rsi = tools.run_backtest(
        deps, "SPY", "rsi", {"period": 10, "lower": 25}, "2020-01-01", "2024-12-31"
    )
    assert rsi.strategy == "rsi_mean_reversion"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"strategy": "macd"},
        {"params": {"fast": 50, "slow": 20}},
        {"cash": 10},
        {"commission": 0.5},
        {"slippage_bps": -1},
    ],
)
def test_run_backtest_rejects_bad_input(deps, kwargs):
    args = {"start": "2024-01-01", "end": "2024-12-31", **kwargs}
    with pytest.raises(InputError):
        tools.run_backtest(deps, "SPY", **args)


def test_list_strategies():
    out = tools.list_strategies().strategies
    assert [s.name for s in out] == ["sma", "rsi", "buyhold"]
    sma = out[0]
    assert {p.name: p.default for p in sma.params} == {"fast": 20, "slow": 50, "allocation": 0.95}
    assert sma.description.startswith("Long while the fast SMA")
