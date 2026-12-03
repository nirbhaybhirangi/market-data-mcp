"""Structured tool outputs. MCP clients receive these as JSON with a published output schema."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SYNTHETIC_NOTE = "SYNTHETIC data (seeded random walk), not real market prices"


class DataSource(BaseModel):
    provider: str = Field(description="synthetic, yfinance or alpaca")
    synthetic: bool = Field(description="true when prices are generated, not real")


class Quote(DataSource):
    symbol: str
    price: float = Field(description="close of the latest daily bar")
    previous_close: float | None
    change: float | None
    change_pct: float | None = Field(description="percent change vs previous close")
    as_of: str = Field(description="date of the latest daily bar, YYYY-MM-DD")
    note: str = ""


class History(DataSource):
    symbol: str
    interval: str
    start: str
    end: str
    rows: int
    truncated: bool = Field(description="true if older rows were dropped to respect max_rows")
    columns: list[str]
    data: list[list[Any]] = Field(description="one row per bar, values in `columns` order")
    note: str = ""


class Indicators(DataSource):
    symbol: str
    as_of: str
    params: dict[str, Any] = Field(description="parameters actually used per indicator")
    latest: dict[str, float | None] = Field(description="value of every output on the last bar")
    columns: list[str]
    recent: list[list[Any]] = Field(description="the last `lookback` bars, in `columns` order")
    note: str = ""


class TradeSummary(BaseModel):
    count: int
    wins: int
    losses: int
    avg_return_pct: float | None
    open_position: dict[str, Any] | None
    recent: list[dict[str, Any]]


class Backtest(DataSource):
    symbol: str
    strategy: str
    params: dict[str, Any]
    start: str
    end: str
    bars: int
    costs: dict[str, Any]
    metrics: dict[str, float | None]
    trades: TradeSummary
    benchmark: dict[str, float | None] | None = Field(
        description="buy-and-hold metrics on the same bars and costs"
    )
    disclaimer: str = "Backtest results do not predict future returns. Not investment advice."
    note: str = ""


class StrategyParam(BaseModel):
    name: str
    type: str
    default: Any


class StrategyInfo(BaseModel):
    name: str
    class_name: str
    description: str
    params: list[StrategyParam]


class StrategyList(BaseModel):
    strategies: list[StrategyInfo]


class OrderResult(BaseModel):
    status: Literal["refused", "submitted", "rejected"]
    reasons: list[str] = Field(description="why the order was refused or rejected")
    would_submit: str = Field(description="the order exactly as it would be sent")
    estimated_price: float | None
    estimated_notional: float | None
    max_notional: float
    broker_order_id: str | None = None
    paper: bool = True
