"""Settings read from environment variables (and an optional local ``.env`` file)."""

from __future__ import annotations

import os
from dataclasses import dataclass

PROVIDERS = ("synthetic", "yfinance", "alpaca")


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number, got {raw!r}") from None


@dataclass(frozen=True)
class Settings:
    provider: str = "synthetic"
    cache_ttl: float = 300.0
    max_rows: int = 2000
    allow_orders: bool = False
    max_notional: float = 1000.0

    @classmethod
    def from_env(cls) -> Settings:
        provider = os.environ.get("MARKET_DATA_PROVIDER", "synthetic").strip().lower()
        if provider not in PROVIDERS:
            raise ValueError(f"MARKET_DATA_PROVIDER must be one of {PROVIDERS}, got {provider!r}")
        return cls(
            provider=provider,
            cache_ttl=_float("MARKET_DATA_MCP_CACHE_TTL", 300.0),
            max_rows=int(_float("MARKET_DATA_MCP_MAX_ROWS", 2000)),
            # Only the exact string "true" enables orders; anything else keeps them off.
            allow_orders=os.environ.get("MARKET_DATA_MCP_ALLOW_ORDERS", "").strip().lower()
            == "true",
            max_notional=_float("MARKET_DATA_MCP_MAX_NOTIONAL", 1000.0),
        )
