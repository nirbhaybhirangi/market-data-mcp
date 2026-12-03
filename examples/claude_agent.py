"""Let Claude answer a market question by calling this server's MCP tools.

Requires ANTHROPIC_API_KEY and the `agent` extra:  pip install -e ".[agent]"

    python examples/claude_agent.py
    python examples/claude_agent.py "Backtest RSI 14 30/70 on SPY since 2020 and explain it"
    python examples/claude_agent.py --dry-run    # convert the tools and exit, no API call

The server is spawned over stdio. Its MCP tools are converted with the Anthropic SDK's MCP
helpers (`async_mcp_tool`) and run by the SDK's tool runner, which loops until Claude stops
calling tools. place_paper_order is deliberately not given to the model here.
The provider defaults to synthetic unless MARKET_DATA_PROVIDER is set in your environment.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from mcp import Client, StdioServerParameters

MODEL = "claude-opus-5-5"
DEFAULT_QUESTION = "Backtest SMA 20/50 on AAPL for 2024 and compare it with buy-and-hold."
SYSTEM = (
    "You are a careful quantitative research assistant. Use the market-data tools to answer. "
    "Report whether the data is synthetic (the `synthetic` field). Quote numbers from tool "
    "results only. Finish with one sentence noting that backtests do not predict future returns."
)
EXCLUDED_TOOLS = {"place_paper_order"}


async def run(question: str, dry_run: bool) -> None:
    from anthropic import AsyncAnthropic
    from anthropic.lib.tools.mcp import async_mcp_tool

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "market_data_mcp.server"],
        env={**os.environ, "MARKET_DATA_MCP_LOG_LEVEL": "WARNING"},
    )
    async with Client(params) as mcp_client:
        listed = (await mcp_client.list_tools()).tools
        tools = [async_mcp_tool(t, mcp_client) for t in listed if t.name not in EXCLUDED_TOOLS]
        print(f"converted {len(tools)} MCP tools: {', '.join(t.name for t in tools)}")
        if dry_run:
            return

        client = AsyncAnthropic()  # reads ANTHROPIC_API_KEY
        runner = client.beta.messages.tool_runner(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            tools=tools,
            messages=[{"role": "user", "content": question}],
        )
        async for message in runner:
            for block in message.content:
                if block.type == "tool_use":
                    print(f"\n[tool call] {block.name}({block.input})")
                elif block.type == "text":
                    print(f"\n{block.text}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("question", nargs="?", default=DEFAULT_QUESTION)
    parser.add_argument("--dry-run", action="store_true", help="convert tools, skip the API")
    args = parser.parse_args()
    if not args.dry_run and not os.environ.get("ANTHROPIC_API_KEY"):
        print("error: set ANTHROPIC_API_KEY (or use --dry-run)", file=sys.stderr)
        return 2
    asyncio.run(run(args.question, args.dry_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
