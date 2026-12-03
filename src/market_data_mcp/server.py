"""MCP server definition (official ``mcp`` Python SDK, ``MCPServer``) and the CLI entry point.

``MCPServer`` is the 2.x name of the SDK's high-level server, called ``FastMCP`` in 1.x.
Tool parameters are typed with ``Annotated`` + pydantic ``Field`` so clients receive a
JSON schema with descriptions and bounds; return types are pydantic models, so results are
also published as structured content with an output schema.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal, TypeVar

from backtester.credentials import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from market_data_mcp import __version__, tools
from market_data_mcp.schemas import (
    Backtest,
    History,
    Indicators,
    OrderResult,
    Quote,
    StrategyList,
)
from market_data_mcp.tools import Deps
from market_data_mcp.validation import InputError

logger = logging.getLogger("market_data_mcp")

INSTRUCTIONS = """\
Market data, technical indicators, strategy backtests and guarded paper trading.
Check `provider`/`synthetic` in every result: with the default synthetic provider the prices
are generated, not real, and must not be presented as real market data.
place_paper_order only ever uses Alpaca PAPER trading, is off unless the server operator
enables it, and needs confirm=true, which you may only send after the user approves the
exact order."""

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
T = TypeVar("T")

Symbol = Annotated[
    str,
    Field(description="Ticker symbol, e.g. AAPL, SPY or BRK.B", min_length=1, max_length=10),
]
DateStr = Annotated[
    str, Field(description="Date in YYYY-MM-DD format", pattern=r"^\d{4}-\d{2}-\d{2}$")
]


def _guard(fn: Callable[[], T]) -> T:
    """Turn input errors into MCP tool errors whose message the model can act on."""
    try:
        return fn()
    except (InputError, ValueError) as exc:
        raise ToolError(str(exc)) from exc


def build_server(deps: Deps | None = None) -> MCPServer:
    """Create the server. ``deps`` is built from the environment on first use if omitted."""
    state: dict[str, Deps] = {}

    def get_deps() -> Deps:
        if "deps" not in state:
            state["deps"] = deps or Deps()
        return state["deps"]

    mcp = MCPServer(
        name="market-data-mcp",
        version=__version__,
        instructions=INSTRUCTIONS,
    )

    @mcp.tool(annotations=READ_ONLY)
    def get_quote(symbol: Symbol) -> Quote:
        """Latest daily price for a symbol: last close, previous close and percent change.

        This is the close of the most recent daily bar, not a real-time tick.
        """
        return _guard(lambda: tools.get_quote(get_deps(), symbol))

    @mcp.tool(annotations=READ_ONLY)
    def get_history(
        symbol: Symbol,
        start: DateStr,
        end: Annotated[str | None, Field(description="YYYY-MM-DD, default today")] = None,
        interval: Annotated[
            Literal["1d", "1wk", "1mo"], Field(description="Bar size: daily, weekly or monthly")
        ] = "1d",
        max_rows: Annotated[
            int, Field(description="Most recent rows to return (server caps this)", ge=1, le=5000)
        ] = 500,
    ) -> History:
        """OHLCV bars between two dates as compact rows [date, open, high, low, close, volume].

        If there are more bars than max_rows, the oldest are dropped and truncated=true.
        """
        return _guard(lambda: tools.get_history(get_deps(), symbol, start, end, interval, max_rows))

    @mcp.tool(annotations=READ_ONLY)
    def compute_indicators(
        symbol: Symbol,
        indicators: Annotated[
            list[Literal["sma", "ema", "rsi", "macd", "bollinger", "atr"]] | None,
            Field(description="Indicators to compute; default all six"),
        ] = None,
        params: Annotated[
            dict[str, dict[str, float]] | None,
            Field(
                description=(
                    'Per-indicator parameters, e.g. {"sma": {"window": 50}, '
                    '"rsi": {"period": 10}}. Keys: sma.window, ema.span, rsi.period, '
                    "macd.fast/slow/signal, bollinger.window/num_std, atr.period"
                )
            ),
        ] = None,
        end: Annotated[
            str | None, Field(description="Last bar date YYYY-MM-DD, default today")
        ] = None,
        lookback: Annotated[int, Field(description="Recent bars to include", ge=1, le=60)] = 5,
    ) -> Indicators:
        """Technical indicators on daily bars: SMA, EMA, RSI, MACD, Bollinger Bands and ATR.

        RSI and ATR use Wilder smoothing. Returns the latest value of every output and the
        last few bars.
        """
        return _guard(
            lambda: tools.compute_indicators(
                get_deps(), symbol, list(indicators) if indicators else None, params, end, lookback
            )
        )

    @mcp.tool(annotations=READ_ONLY)
    def run_backtest(
        symbol: Symbol,
        strategy: Annotated[
            Literal["sma", "rsi", "buyhold"],
            Field(description="Strategy name from list_strategies"),
        ] = "sma",
        params: Annotated[
            dict[str, float] | None,
            Field(description='Strategy parameters, e.g. {"fast": 20, "slow": 50}'),
        ] = None,
        start: DateStr = "2015-01-01",
        end: Annotated[str | None, Field(description="YYYY-MM-DD, default today")] = None,
        cash: Annotated[float, Field(description="Starting cash", ge=1000, le=1e9)] = 100_000.0,
        commission: Annotated[
            float, Field(description="Commission as a fraction of notional", ge=0, le=0.01)
        ] = 0.0005,
        slippage_bps: Annotated[float, Field(description="Slippage in bps", ge=0, le=100)] = 2.0,
        include_benchmark: Annotated[
            bool, Field(description="Also run buy-and-hold on the same data")
        ] = True,
    ) -> Backtest:
        """Backtest a strategy on daily bars with the event-driven trading-backtester engine.

        Orders fill at the next bar's open (no look-ahead). Returns Sharpe, Sortino, CAGR,
        max drawdown and other metrics, a trade summary and buy-and-hold benchmark metrics.
        """
        return _guard(
            lambda: tools.run_backtest(
                get_deps(),
                symbol,
                strategy,
                params,
                start,
                end,
                cash,
                commission,
                slippage_bps,
                include_benchmark,
            )
        )

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def list_strategies() -> StrategyList:
        """Strategies available to run_backtest, with their parameters and defaults."""
        return tools.list_strategies()

    @mcp.tool(
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
        )
    )
    def place_paper_order(
        symbol: Symbol,
        side: Annotated[Literal["buy", "sell"], Field(description="buy or sell")],
        qty: Annotated[int, Field(description="Whole shares", ge=1, le=100_000)],
        type: Annotated[
            Literal["market", "limit"], Field(description="market or limit")
        ] = "market",
        limit_price: Annotated[
            float | None, Field(description="Required for limit orders", gt=0)
        ] = None,
        confirm: Annotated[
            bool,
            Field(description="Must be true, and only after the user approved this exact order"),
        ] = False,
    ) -> OrderResult:
        """Place an order on Alpaca PAPER trading (never a live account).

        Refused unless the server has MARKET_DATA_MCP_ALLOW_ORDERS=true AND confirm=true, and
        the estimated notional is within MARKET_DATA_MCP_MAX_NOTIONAL. A refusal returns
        status="refused", the reasons, and the exact order that would have been sent.
        """
        return _guard(
            lambda: tools.place_paper_order(
                get_deps(), symbol, side, qty, type, limit_price, confirm
            )
        )

    @mcp.resource(
        "strategies://list",
        name="strategies",
        description="Strategies available to run_backtest (JSON)",
        mime_type="application/json",
    )
    def strategies_resource() -> str:
        return tools.list_strategies().model_dump_json(indent=2)

    @mcp.prompt()
    def analyze_symbol(symbol: str, start: str = "2024-01-01") -> str:
        """Ask the model to analyse a symbol with the server's tools."""
        return (
            f"Analyse {symbol.upper()} using the market-data tools.\n"
            f"1. Call get_quote and get_history from {start} (weekly interval is enough).\n"
            "2. Call compute_indicators and explain trend (SMA/EMA, MACD), momentum (RSI) and "
            "volatility (ATR, Bollinger width).\n"
            f"3. Call run_backtest for strategy 'sma' and 'rsi' from {start} and compare each "
            "with the buy-and-hold benchmark it returns.\n"
            "State whether the data is synthetic (see the `synthetic` field). Do not place "
            "orders. End with the caveat that backtests do not predict future returns."
        )

    return mcp


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="market-data-mcp", description="MCP server for market data and backtests."
    )
    parser.add_argument(
        "--transport", choices=["stdio", "streamable-http"], default="stdio", help="default stdio"
    )
    parser.add_argument("--host", default="127.0.0.1", help="HTTP host (streamable-http)")
    parser.add_argument("--port", type=int, default=8000, help="HTTP port (streamable-http)")
    parser.add_argument("--env-file", default=".env", help="optional .env file to load")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--describe", action="store_true", help="print tool names and exit")
    args = parser.parse_args(argv)

    load_dotenv(Path(args.env_file))
    # stdout belongs to the MCP protocol on stdio, so logs go to stderr.
    logging.basicConfig(
        level=os.environ.get("MARKET_DATA_MCP_LOG_LEVEL", "INFO").upper(),
        stream=sys.stderr,
        format="%(levelname)s %(name)s: %(message)s",
    )
    server = build_server()
    if args.describe:
        import anyio

        names = anyio.run(_tool_names, server)
        print(json.dumps(names))
        return 0
    if args.transport == "stdio":
        server.run("stdio")
    else:
        logger.info("serving streamable HTTP on http://%s:%d/mcp", args.host, args.port)
        server.run("streamable-http", host=args.host, port=args.port)
    return 0


async def _tool_names(server: MCPServer) -> list[str]:
    return [t.name for t in await server.list_tools()]


if __name__ == "__main__":
    sys.exit(main())
