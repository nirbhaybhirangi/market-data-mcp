"""Market data providers, selected with the ``MARKET_DATA_PROVIDER`` environment variable."""

from __future__ import annotations

from market_data_mcp.providers.base import CachedProvider, MarketDataProvider
from market_data_mcp.providers.synthetic import SyntheticProvider


def make_provider(name: str, ttl: float = 300.0) -> CachedProvider:
    """Build the named provider (synthetic, yfinance or alpaca) wrapped in a TTL cache."""
    if name == "synthetic":
        inner: MarketDataProvider = SyntheticProvider()
    elif name == "yfinance":
        from market_data_mcp.providers.yfinance_provider import YFinanceProvider

        inner = YFinanceProvider()
    elif name == "alpaca":
        from market_data_mcp.providers.alpaca_provider import AlpacaProvider

        inner = AlpacaProvider()
    else:
        raise ValueError(f"unknown provider {name!r} (synthetic, yfinance, alpaca)")
    return CachedProvider(inner, ttl=ttl)


__all__ = ["CachedProvider", "MarketDataProvider", "SyntheticProvider", "make_provider"]
