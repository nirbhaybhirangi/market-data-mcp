"""MCP client <-> server sessions: in-memory (in-process) and over stdio (subprocess)."""

from __future__ import annotations

import json
import os
import sys

import pytest
from conftest import TODAY
from mcp import Client, StdioServerParameters

from market_data_mcp.config import Settings
from market_data_mcp.providers import CachedProvider, SyntheticProvider
from market_data_mcp.server import build_server, main
from market_data_mcp.tools import Deps

pytestmark = pytest.mark.anyio

EXPECTED_TOOLS = {
    "get_quote",
    "get_history",
    "compute_indicators",
    "run_backtest",
    "list_strategies",
    "place_paper_order",
}


@pytest.fixture
def server():
    deps = Deps(
        settings=Settings(), provider=CachedProvider(SyntheticProvider()), today=lambda: TODAY
    )
    return build_server(deps)


async def test_lists_tools_with_schemas(server):
    async with Client(server) as client:
        listed = {t.name: t for t in (await client.list_tools()).tools}
    assert set(listed) == EXPECTED_TOOLS
    history = listed["get_history"]
    props = history.input_schema["properties"]
    assert history.input_schema["required"] == ["symbol", "start"]
    assert props["interval"]["enum"] == ["1d", "1wk", "1mo"]
    assert props["max_rows"]["maximum"] == 5000
    assert "OHLCV" in history.description
    assert history.output_schema["properties"]["data"]["type"] == "array"
    order = listed["place_paper_order"]
    assert order.annotations.read_only_hint is False
    assert listed["get_quote"].annotations.read_only_hint is True


async def test_run_backtest_and_indicators_over_mcp(server):
    async with Client(server) as client:
        bt = await client.call_tool(
            "run_backtest",
            {
                "symbol": "AAPL",
                "strategy": "sma",
                "params": {"fast": 20, "slow": 50},
                "start": "2024-01-01",
                "end": "2024-12-31",
            },
        )
        ind = await client.call_tool(
            "compute_indicators", {"symbol": "AAPL", "indicators": ["rsi", "macd"]}
        )
    assert not bt.is_error
    result = bt.structured_content
    assert result["symbol"] == "AAPL"
    assert result["synthetic"] is True
    assert set(result["benchmark"]) >= {"sharpe", "total_return", "max_drawdown"}
    assert json.loads(bt.content[0].text)["metrics"] == result["metrics"]
    assert set(ind.structured_content["latest"]) == {
        "rsi_14",
        "macd",
        "macd_signal",
        "macd_histogram",
    }


async def test_validation_errors_reach_the_model(server):
    async with Client(server) as client:
        bad_symbol = await client.call_tool("get_quote", {"symbol": "AAPL;rm"})
        bad_schema = await client.call_tool("get_history", {"symbol": "AAPL", "start": "yesterday"})
    assert bad_symbol.is_error
    assert "invalid symbol" in bad_symbol.content[0].text
    assert bad_schema.is_error


async def test_paper_order_refused_by_default(server):
    async with Client(server) as client:
        out = await client.call_tool(
            "place_paper_order", {"symbol": "AAPL", "side": "buy", "qty": 1, "confirm": True}
        )
    assert not out.is_error
    assert out.structured_content["status"] == "refused"
    assert out.structured_content["paper"] is True


async def test_resource_and_prompt(server):
    async with Client(server) as client:
        resource = await client.read_resource("strategies://list")
        prompt = await client.get_prompt("analyze_symbol", {"symbol": "msft"})
    names = [s["name"] for s in json.loads(resource.contents[0].text)["strategies"]]
    assert names == ["sma", "rsi", "buyhold"]
    text = prompt.messages[0].content.text
    assert "MSFT" in text
    assert "run_backtest" in text


@pytest.mark.slow
async def test_stdio_subprocess_session():
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "market_data_mcp.server"],
        env={**os.environ, "MARKET_DATA_PROVIDER": "synthetic"},
    )
    async with Client(params) as client:
        tools = await client.list_tools()
        quote = await client.call_tool("get_quote", {"symbol": "SPY"})
    assert {t.name for t in tools.tools} == EXPECTED_TOOLS
    assert quote.structured_content["provider"] == "synthetic"


def test_describe_flag(capsys):
    assert main(["--describe", "--env-file", "does-not-exist.env"]) == 0
    assert set(json.loads(capsys.readouterr().out)) == EXPECTED_TOOLS
