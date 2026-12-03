"""Guardrails on place_paper_order: env switch, confirm flag, notional cap, paper-only."""

from __future__ import annotations

import pytest
from conftest import TODAY, FakeBroker, RealPriceProvider

from market_data_mcp import tools
from market_data_mcp.config import Settings
from market_data_mcp.providers import CachedProvider, SyntheticProvider
from market_data_mcp.tools import Deps
from market_data_mcp.validation import InputError


def make_deps(allow=True, max_notional=1_000_000.0, synthetic=False, broker=None):
    inner = SyntheticProvider() if synthetic else RealPriceProvider()
    broker = broker or FakeBroker()
    deps = Deps(
        settings=Settings(allow_orders=allow, max_notional=max_notional),
        provider=CachedProvider(inner),
        broker_factory=lambda: broker,
        today=lambda: TODAY,
    )
    return deps, broker


def test_refused_when_orders_disabled_even_with_confirm():
    deps, broker = make_deps(allow=False)
    out = tools.place_paper_order(deps, "AAPL", "buy", 1, confirm=True)
    assert out.status == "refused"
    assert any("MARKET_DATA_MCP_ALLOW_ORDERS" in r for r in out.reasons)
    assert broker.orders == []
    assert out.would_submit.startswith("BUY 1 AAPL market")
    assert "PAPER" in out.would_submit


def test_refused_without_confirm():
    deps, broker = make_deps(allow=True)
    out = tools.place_paper_order(deps, "AAPL", "buy", 1)
    assert out.status == "refused"
    assert out.reasons == ["confirm must be true; ask the user to approve this exact order first"]
    assert broker.orders == []


def test_all_failed_guards_are_reported_together():
    deps, _ = make_deps(allow=False)
    out = tools.place_paper_order(deps, "AAPL", "buy", 1, confirm=False)
    assert len(out.reasons) == 2


def test_notional_cap():
    deps, broker = make_deps(max_notional=500.0)
    out = tools.place_paper_order(deps, "AAPL", "buy", 10, "limit", limit_price=100.0, confirm=True)
    assert out.status == "refused"
    assert out.estimated_notional == 1000.0
    assert "exceeds the limit of $500.00" in out.reasons[0]
    assert broker.orders == []
    ok = tools.place_paper_order(deps, "AAPL", "buy", 4, "limit", limit_price=100.0, confirm=True)
    assert ok.status == "submitted"
    assert broker.orders[0].limit_price == 100.0


def test_market_order_priced_from_quote_and_submitted():
    deps, broker = make_deps()
    out = tools.place_paper_order(deps, "msft", "sell", 3, confirm=True)
    quote = tools.get_quote(deps, "MSFT").price
    assert out.status == "submitted"
    assert out.broker_order_id == "paper-1"
    assert out.estimated_notional == pytest.approx(3 * quote, abs=0.01)
    (order,) = broker.orders
    summary = (order.symbol, order.side.value, order.quantity, order.order_type.value)
    assert summary == ("MSFT", "sell", 3, "market")


def test_market_order_refused_on_synthetic_prices():
    deps, broker = make_deps(synthetic=True)
    out = tools.place_paper_order(deps, "AAPL", "buy", 1, confirm=True)
    assert out.status == "refused"
    assert any("SYNTHETIC" in r for r in out.reasons)
    assert broker.orders == []


def test_paper_only_enforced_by_broker():
    pytest.importorskip("alpaca")
    from backtester.broker.alpaca_paper import AlpacaPaperBroker

    class LiveClient:
        _base_url = "https://api.alpaca.markets"

    deps, _ = make_deps()
    deps.broker_factory = lambda: AlpacaPaperBroker(client=LiveClient())
    out = tools.place_paper_order(deps, "AAPL", "buy", 1, "limit", limit_price=10.0, confirm=True)
    assert out.status == "rejected"
    assert "refuses non-paper" in out.reasons[0]


def test_default_broker_is_alpaca_paper(monkeypatch):
    pytest.importorskip("alpaca")
    monkeypatch.setenv("ALPACA_API_KEY", "k")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "s")
    broker = tools._default_broker()
    assert broker.client._base_url.value == "https://paper-api.alpaca.markets"


def test_broker_errors_become_rejections():
    class Failing:
        def submit_order(self, order):
            raise RuntimeError("Alpaca keys not found")

    deps, _ = make_deps(broker=Failing())
    out = tools.place_paper_order(deps, "AAPL", "buy", 1, "limit", limit_price=10.0, confirm=True)
    assert out.status == "rejected"
    assert "keys" in out.reasons[0]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"side": "short"},
        {"qty": 0},
        {"qty": 1.5},
        {"qty": True},
        {"type": "stop"},
        {"type": "limit"},
        {"limit_price": 10.0},
    ],
)
def test_invalid_orders_raise(kwargs):
    deps, _ = make_deps()
    args = {"symbol": "AAPL", "side": "buy", "qty": 1, "confirm": True, **kwargs}
    with pytest.raises(InputError):
        tools.place_paper_order(deps, **args)
