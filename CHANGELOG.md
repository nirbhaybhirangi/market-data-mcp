# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-02

### Added
- MCP server (official `mcp` Python SDK, `MCPServer`) with stdio and streamable-HTTP transports and a `market-data-mcp` entry point.
- Tools: `get_quote`, `get_history`, `compute_indicators`, `run_backtest`, `list_strategies` and `place_paper_order`, with typed parameters and structured outputs.
- `strategies://list` resource and an `analyze_symbol` prompt template.
- Synthetic (default, offline), yfinance and Alpaca market data providers with a TTL cache.
- Input validation: symbol regex, date ranges, intervals and row caps.
- SMA, EMA, Wilder RSI, MACD, Bollinger Bands and Wilder ATR indicators.
- Backtesting through `trading-backtester` 1.0.0, with a buy-and-hold benchmark.
- Paper-order guardrails:
  - an operator environment switch
  - an explicit confirm flag
  - a notional cap
  - refusal to price market orders from synthetic data
  - an Alpaca paper-only broker
- Examples: a stdio client demo, and an agent driven by the Anthropic SDK tool runner.
