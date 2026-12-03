"""Tool implementations as plain functions. ``server.py`` exposes them over MCP; tests call
them directly. Every function takes a ``Deps`` object so providers, brokers and the clock can
be swapped for fakes."""

from __future__ import annotations

import dataclasses
import inspect
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import pandas as pd
from backtester.broker import FixedBpsSlippage, OrderRejected, PercentCommission
from backtester.engine import run_backtest as engine_run
from backtester.events import OrderEvent, OrderType, Side
from backtester.strategies import STRATEGIES, BuyAndHold, build_strategy, strategy_param_types

from market_data_mcp import indicators as ind
from market_data_mcp.config import Settings
from market_data_mcp.providers import MarketDataProvider, make_provider
from market_data_mcp.schemas import (
    SYNTHETIC_NOTE,
    Backtest,
    History,
    Indicators,
    OrderResult,
    Quote,
    StrategyInfo,
    StrategyList,
    StrategyParam,
    TradeSummary,
)
from market_data_mcp.validation import (
    InputError,
    resample,
    validate_interval,
    validate_range,
    validate_symbol,
)

logger = logging.getLogger(__name__)

HARD_MAX_ROWS = 5000
MAX_ORDER_QTY = 100_000


def _default_broker() -> Any:
    from backtester.broker.alpaca_paper import AlpacaPaperBroker

    return AlpacaPaperBroker()  # always the paper endpoint


@dataclass
class Deps:
    settings: Settings = field(default_factory=Settings.from_env)
    provider: MarketDataProvider | None = None
    broker_factory: Callable[[], Any] = _default_broker
    today: Callable[[], date] = date.today

    def __post_init__(self) -> None:
        if self.provider is None:
            self.provider = make_provider(self.settings.provider, self.settings.cache_ttl)


def _note(provider: MarketDataProvider) -> str:
    return SYNTHETIC_NOTE if provider.synthetic else ""


def _clean(value: Any) -> Any:
    """JSON-safe number: NaN/inf become None, numpy scalars become Python floats."""
    if value is None:
        return None
    value = float(value)
    return None if math.isnan(value) or math.isinf(value) else value


def _round(value: Any, digits: int = 4) -> float | None:
    cleaned = _clean(value)
    return None if cleaned is None else round(cleaned, digits)


def _load(deps: Deps, symbol: str, start: date, end: date) -> pd.DataFrame:
    frame = deps.provider.history(symbol, start, end)  # type: ignore[union-attr]
    if frame is None or frame.empty:
        raise InputError(f"no data for {symbol} between {start} and {end}")
    return frame


# ---------------------------------------------------------------------------- quote
def get_quote(deps: Deps, symbol: str) -> Quote:
    symbol = validate_symbol(symbol)
    today = deps.today()
    frame = _load(deps, symbol, today - timedelta(days=14), today)
    last = frame.iloc[-1]
    prev = frame["close"].iloc[-2] if len(frame) > 1 else None
    change = None if prev is None else float(last["close"] - prev)
    return Quote(
        symbol=symbol,
        price=round(float(last["close"]), 4),
        previous_close=_round(prev),
        change=_round(change),
        change_pct=None if prev is None else round(change / prev * 100, 4),
        as_of=frame.index[-1].date().isoformat(),
        provider=deps.provider.name,  # type: ignore[union-attr]
        synthetic=deps.provider.synthetic,  # type: ignore[union-attr]
        note=_note(deps.provider),  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------------------- history
def get_history(
    deps: Deps,
    symbol: str,
    start: str,
    end: str | None = None,
    interval: str = "1d",
    max_rows: int = 500,
) -> History:
    symbol = validate_symbol(symbol)
    interval = validate_interval(interval)
    start_d, end_d = validate_range(start, end, deps.today())
    cap = min(max(int(max_rows), 1), deps.settings.max_rows, HARD_MAX_ROWS)
    frame = resample(_load(deps, symbol, start_d, end_d), interval)
    truncated = len(frame) > cap
    frame = frame.iloc[-cap:]
    data = [
        [ts.date().isoformat(), *(round(float(v), 4) for v in row[:4]), int(row[4])]
        for ts, row in zip(frame.index, frame.to_numpy(), strict=True)
    ]
    return History(
        symbol=symbol,
        interval=interval,
        start=start_d.isoformat(),
        end=end_d.isoformat(),
        rows=len(data),
        truncated=truncated,
        columns=["date", "open", "high", "low", "close", "volume"],
        data=data,
        provider=deps.provider.name,  # type: ignore[union-attr]
        synthetic=deps.provider.synthetic,  # type: ignore[union-attr]
        note=_note(deps.provider),  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------------------- indicators
DEFAULT_PARAMS: dict[str, dict[str, Any]] = {
    "sma": {"window": 20},
    "ema": {"span": 20},
    "rsi": {"period": 14},
    "macd": {"fast": 12, "slow": 26, "signal": 9},
    "bollinger": {"window": 20, "num_std": 2.0},
    "atr": {"period": 14},
}


def _indicator_columns(name: str, frame: pd.DataFrame, p: dict[str, Any]) -> pd.DataFrame:
    close = frame["close"]
    if name == "sma":
        return pd.DataFrame({f"sma_{p['window']}": ind.sma(close, p["window"])})
    if name == "ema":
        return pd.DataFrame({f"ema_{p['span']}": ind.ema(close, p["span"])})
    if name == "rsi":
        return pd.DataFrame({f"rsi_{p['period']}": ind.rsi(close, p["period"])})
    if name == "macd":
        out = ind.macd(close, p["fast"], p["slow"], p["signal"])
        return out.add_prefix("macd_").rename(columns={"macd_macd": "macd"})
    if name == "bollinger":
        return ind.bollinger(close, p["window"], p["num_std"]).add_prefix("bb_")
    return pd.DataFrame(
        {f"atr_{p['period']}": ind.atr(frame["high"], frame["low"], close, p["period"])}
    )


def _merge_params(names: list[str], params: dict[str, dict[str, Any]] | None) -> dict:
    params = params or {}
    unknown = set(params) - set(names)
    if unknown:
        raise InputError(f"params given for indicators not requested: {sorted(unknown)}")
    merged = {}
    for name in names:
        base = dict(DEFAULT_PARAMS[name])
        extra = params.get(name, {})
        bad = set(extra) - set(base)
        if bad:
            raise InputError(f"{name} accepts params {sorted(base)}, got {sorted(bad)}")
        for key, value in extra.items():
            base[key] = float(value) if key == "num_std" else int(value)
            if base[key] <= 0 or base[key] > 500:
                raise InputError(f"{name}.{key} must be between 1 and 500")
        merged[name] = base
    return merged


def compute_indicators(
    deps: Deps,
    symbol: str,
    indicators: list[str] | None = None,
    params: dict[str, dict[str, Any]] | None = None,
    end: str | None = None,
    lookback: int = 5,
) -> Indicators:
    symbol = validate_symbol(symbol)
    names = [n.lower() for n in (indicators or list(ind.INDICATORS))]
    unknown = [n for n in names if n not in ind.INDICATORS]
    if unknown:
        raise InputError(f"unknown indicators {unknown}; choose from {list(ind.INDICATORS)}")
    names = list(dict.fromkeys(names))
    merged = _merge_params(names, params)
    lookback = min(max(int(lookback), 1), 60)

    end_d = validate_range("2000-01-01", end, deps.today())[1]
    longest = max(max(int(v) for v in p.values()) for p in merged.values())
    # Enough history for the longest window to warm up (MACD needs slow + signal bars).
    calendar_days = int((longest * 3 + lookback) * 1.6) + 30
    frame = _load(deps, symbol, end_d - timedelta(days=calendar_days), end_d)

    table = pd.concat([_indicator_columns(n, frame, merged[n]) for n in names], axis=1)
    recent = table.iloc[-lookback:]
    return Indicators(
        symbol=symbol,
        as_of=frame.index[-1].date().isoformat(),
        params=merged,
        latest={c: _round(table[c].iloc[-1]) for c in table.columns},
        columns=["date", "close", *table.columns],
        recent=[
            [ts.date().isoformat(), _round(frame["close"].loc[ts]), *(_round(v) for v in row)]
            for ts, row in zip(recent.index, recent.to_numpy(), strict=True)
        ],
        provider=deps.provider.name,  # type: ignore[union-attr]
        synthetic=deps.provider.synthetic,  # type: ignore[union-attr]
        note=_note(deps.provider),  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------------------- strategies
def list_strategies() -> StrategyList:
    out = []
    for key, cls in STRATEGIES.items():
        types = strategy_param_types(cls)
        params = [
            StrategyParam(name=f.name, type=types[f.name].__name__, default=f.default)
            for f in dataclasses.fields(cls)  # type: ignore[arg-type]
        ]
        doc = inspect.getdoc(cls) or ""
        out.append(
            StrategyInfo(
                name=key,
                class_name=cls.__name__,
                description=" ".join(doc.split("\n\n")[0].split()),
                params=params,
            )
        )
    return StrategyList(strategies=out)


# ---------------------------------------------------------------------------- backtest
def _trade_summary(result: Any) -> TradeSummary:
    trades = result.trades
    recent = []
    for row in trades.tail(10).itertuples():
        recent.append(
            {
                "entry": row.entry_time.date().isoformat(),
                "exit": row.exit_time.date().isoformat(),
                "quantity": int(row.quantity),
                "entry_price": round(float(row.entry_price), 4),
                "exit_price": round(float(row.exit_price), 4),
                "pnl": round(float(row.pnl), 2),
                "return_pct": round(float(row.return_pct) * 100, 3),
            }
        )
    open_position = None
    if result.open_trades:
        t = result.open_trades[0]
        open_position = {
            "entry": t["entry_time"].date().isoformat(),
            "quantity": int(t["quantity"]),
            "avg_cost": round(float(t["avg_cost"]), 4),
            "unrealized_pnl": round(float(t["unrealized_pnl"]), 2),
        }
    pnl = trades["pnl"] if not trades.empty else pd.Series(dtype=float)
    return TradeSummary(
        count=len(trades),
        wins=int((pnl > 0).sum()),
        losses=int((pnl < 0).sum()),
        avg_return_pct=_round(trades["return_pct"].mean() * 100, 3) if len(trades) else None,
        open_position=open_position,
        recent=recent,
    )


def _metrics(result: Any) -> dict[str, float | None]:
    return {k: _round(v, 6) for k, v in result.metrics.items()}


def run_backtest(
    deps: Deps,
    symbol: str,
    strategy: str = "sma",
    params: dict[str, float] | None = None,
    start: str = "2015-01-01",
    end: str | None = None,
    cash: float = 100_000.0,
    commission: float = 0.0005,
    slippage_bps: float = 2.0,
    include_benchmark: bool = True,
) -> Backtest:
    symbol = validate_symbol(symbol)
    start_d, end_d = validate_range(start, end, deps.today())
    if not 1_000 <= cash <= 1_000_000_000:
        raise InputError("cash must be between 1,000 and 1,000,000,000")
    if not 0 <= commission <= 0.01:
        raise InputError("commission is a fraction of notional between 0 and 0.01 (1%)")
    if not 0 <= slippage_bps <= 100:
        raise InputError("slippage_bps must be between 0 and 100")
    try:
        strat = build_strategy(strategy, params or {})
    except ValueError as exc:
        raise InputError(str(exc)) from None

    # Fetch extra bars before `start` so indicators are warm when trading begins.
    warmup_days = int(strat.warmup * 1.6) + 10
    frame = _load(deps, symbol, start_d - timedelta(days=warmup_days), end_d)
    traded = frame.loc[pd.Timestamp(start_d) :]
    if len(traded) < 2:
        raise InputError("need at least 2 bars between start and end")
    trade_start = traded.index[0]
    costs = {
        "commission": PercentCommission(commission),
        "slippage": FixedBpsSlippage(slippage_bps),
    }
    frames = {symbol: frame}
    result = engine_run(frames, strat, initial_cash=cash, trade_start=trade_start, **costs)
    benchmark = None
    if include_benchmark and strategy != "buyhold":
        bench = engine_run(
            frames, BuyAndHold(), initial_cash=cash, trade_start=trade_start, **costs
        )
        benchmark = _metrics(bench)
    return Backtest(
        symbol=symbol,
        strategy=strat.name,
        params=strat.params,
        start=trade_start.date().isoformat(),
        end=frame.index[-1].date().isoformat(),
        bars=len(result.equity_curve),
        costs={"commission_rate": commission, "slippage_bps": slippage_bps, "initial_cash": cash},
        metrics=_metrics(result),
        trades=_trade_summary(result),
        benchmark=benchmark,
        provider=deps.provider.name,  # type: ignore[union-attr]
        synthetic=deps.provider.synthetic,  # type: ignore[union-attr]
        note=_note(deps.provider),  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------------------- paper orders
def place_paper_order(
    deps: Deps,
    symbol: str,
    side: str,
    qty: int,
    type: str = "market",
    limit_price: float | None = None,
    confirm: bool = False,
) -> OrderResult:
    """Guarded Alpaca paper order. Every guard is checked and all failures are reported."""
    symbol = validate_symbol(symbol)
    side = side.strip().lower()
    order_type = type.strip().lower()
    if side not in ("buy", "sell"):
        raise InputError("side must be 'buy' or 'sell'")
    if order_type not in ("market", "limit"):
        raise InputError("type must be 'market' or 'limit'")
    if not isinstance(qty, int) or isinstance(qty, bool) or not 0 < qty <= MAX_ORDER_QTY:
        raise InputError(f"qty must be a whole number of shares between 1 and {MAX_ORDER_QTY}")
    if order_type == "limit" and (limit_price is None or limit_price <= 0):
        raise InputError("limit orders need a positive limit_price")
    if order_type == "market" and limit_price is not None:
        raise InputError("limit_price is only allowed with type='limit'")

    settings = deps.settings
    reasons: list[str] = []
    if not settings.allow_orders:
        reasons.append(
            "orders are disabled on this server; the operator must set "
            "MARKET_DATA_MCP_ALLOW_ORDERS=true"
        )
    if confirm is not True:
        reasons.append("confirm must be true; ask the user to approve this exact order first")

    price: float | None = limit_price
    if order_type == "market":
        if deps.provider.synthetic:  # type: ignore[union-attr]
            reasons.append(
                "a market order cannot be priced from SYNTHETIC data; use a real data provider "
                "(MARKET_DATA_PROVIDER=yfinance or alpaca) or a limit order"
            )
        try:
            price = get_quote(deps, symbol).price
        except Exception as exc:
            reasons.append(f"could not price the order: {exc}")
            price = None
    notional = None if price is None else round(price * qty, 2)
    if notional is not None and notional > settings.max_notional:
        reasons.append(
            f"estimated notional ${notional:,.2f} exceeds the limit of "
            f"${settings.max_notional:,.2f} (MARKET_DATA_MCP_MAX_NOTIONAL)"
        )

    price_text = f" @ limit {limit_price}" if order_type == "limit" else ""
    approx = f" (~${notional:,.2f})" if notional is not None else ""
    would_submit = (
        f"{side.upper()} {qty} {symbol} {order_type}{price_text}{approx}, "
        "time in force DAY, on Alpaca PAPER"
    )
    base = {
        "would_submit": would_submit,
        "estimated_price": price,
        "estimated_notional": notional,
        "max_notional": settings.max_notional,
    }
    if reasons:
        logger.warning("refused paper order: %s (%s)", would_submit, "; ".join(reasons))
        return OrderResult(status="refused", reasons=reasons, **base)

    order = OrderEvent(
        timestamp=pd.Timestamp(deps.today()),
        symbol=symbol,
        side=Side(side),
        quantity=qty,
        order_type=OrderType(order_type),
        limit_price=limit_price,
    )
    try:
        broker = deps.broker_factory()
        order_id = broker.submit_order(order)
    except OrderRejected as exc:
        return OrderResult(status="rejected", reasons=[exc.reason], **base)
    except Exception as exc:
        return OrderResult(status="rejected", reasons=[str(exc)], **base)
    logger.warning("submitted paper order %s: %s", order_id, would_submit)
    return OrderResult(status="submitted", reasons=[], broker_order_id=order_id, **base)
