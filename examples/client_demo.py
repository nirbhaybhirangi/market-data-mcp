"""Spawn the server over stdio with the MCP Python client, list its tools and call two of them.

Runs fully offline: the server is started with MARKET_DATA_PROVIDER=synthetic, so all prices
are SYNTHETIC (seeded random walk), not real market data.

    python examples/client_demo.py
"""

from __future__ import annotations

import asyncio
import os
import sys

from mcp import Client, StdioServerParameters


def fmt(value: float | None, pct: bool = False) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.2f}%" if pct else f"{value:.2f}"


async def main() -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "market_data_mcp.server"],
        env={
            **os.environ,
            "MARKET_DATA_PROVIDER": "synthetic",
            "MARKET_DATA_MCP_LOG_LEVEL": "WARNING",
        },
    )
    async with Client(params) as client:
        tools = (await client.list_tools()).tools
        print(f"Server exposes {len(tools)} tools:")
        for tool in tools:
            print(f"  - {tool.name}: {(tool.description or '').splitlines()[0]}")

        print("\ncompute_indicators(AAPL, [rsi, macd, bollinger], end=2024-12-31)")
        result = await client.call_tool(
            "compute_indicators",
            {"symbol": "AAPL", "indicators": ["rsi", "macd", "bollinger"], "end": "2024-12-31"},
        )
        ind = result.structured_content
        print(f"  provider={ind['provider']} synthetic={ind['synthetic']} as_of={ind['as_of']}")
        for name, value in ind["latest"].items():
            print(f"  {name:<16} {fmt(value)}")

        print("\nrun_backtest(AAPL, sma fast=20 slow=50, 2020-01-01..2024-12-31)")
        result = await client.call_tool(
            "run_backtest",
            {
                "symbol": "AAPL",
                "strategy": "sma",
                "params": {"fast": 20, "slow": 50},
                "start": "2020-01-01",
                "end": "2024-12-31",
            },
        )
        bt = result.structured_content
        m, b = bt["metrics"], bt["benchmark"]
        print(f"  bars={bt['bars']} trades={bt['trades']['count']} (wins {bt['trades']['wins']})")
        print(f"  {'metric':<14}{'SMA 20/50':>12}{'buy & hold':>12}")
        for key, pct in [
            ("total_return", True),
            ("cagr", True),
            ("sharpe", False),
            ("max_drawdown", True),
        ]:
            print(f"  {key:<14}{fmt(m[key], pct):>12}{fmt(b[key], pct):>12}")
        print(f"  note: {bt['note']}")


if __name__ == "__main__":
    asyncio.run(main())
