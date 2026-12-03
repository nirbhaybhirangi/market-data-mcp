from __future__ import annotations

from datetime import date

import pytest

from market_data_mcp.config import Settings
from market_data_mcp.providers import CachedProvider, SyntheticProvider
from market_data_mcp.tools import Deps

TODAY = date(2025, 6, 30)


class FakeBroker:
    """Records submitted orders instead of calling Alpaca."""

    def __init__(self) -> None:
        self.orders = []

    def submit_order(self, order):
        self.orders.append(order)
        return f"paper-{len(self.orders)}"


class RealPriceProvider(SyntheticProvider):
    """Synthetic bars flagged as real data, so market orders can be priced in tests."""

    name = "fake-real"
    synthetic = False


@pytest.fixture
def deps() -> Deps:
    return Deps(
        settings=Settings(), provider=CachedProvider(SyntheticProvider()), today=lambda: TODAY
    )


@pytest.fixture
def anyio_backend():
    return "asyncio"
