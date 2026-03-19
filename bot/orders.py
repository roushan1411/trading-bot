"""
Order placement logic for the trading bot.

Provides high-level functions that:
1. Validate inputs via validators.py
2. Call the BinanceFuturesClient
3. Return a standardised OrderResult dataclass
4. Log everything (success + failure)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, Optional

from .client import BinanceClientError, BinanceFuturesClient
from .logging_config import get_logger
from .validators import (
    validate_order_type,
    validate_price,
    validate_quantity,
    validate_side,
    validate_stop_price,
    validate_symbol,
)

logger = get_logger("orders")


@dataclass
class OrderResult:
    """Normalised result returned to the CLI layer."""

    success: bool
    order_id: Optional[int] = None
    client_order_id: Optional[str] = None
    symbol: Optional[str] = None
    side: Optional[str] = None
    order_type: Optional[str] = None
    status: Optional[str] = None
    orig_qty: Optional[str] = None
    executed_qty: Optional[str] = None
    avg_price: Optional[str] = None
    price: Optional[str] = None
    raw_response: Dict = field(default_factory=dict)
    error_message: Optional[str] = None

    @classmethod
    def from_api_response(cls, response: Dict) -> "OrderResult":
        """Build an OrderResult from a raw Binance API order response."""
        return cls(
            success=True,
            order_id=response.get("orderId"),
            client_order_id=response.get("clientOrderId"),
            symbol=response.get("symbol"),
            side=response.get("side"),
            order_type=response.get("type"),
            status=response.get("status"),
            orig_qty=response.get("origQty"),
            executed_qty=response.get("executedQty"),
            avg_price=response.get("avgPrice"),
            price=response.get("price"),
            raw_response=response,
        )

    @classmethod
    def from_error(cls, message: str) -> "OrderResult":
        return cls(success=False, error_message=message)

    def pretty_print(self) -> str:
        """Return a human-readable summary of this result."""
        if not self.success:
            return f"\n  ✗ Order FAILED: {self.error_message}\n"

        lines = [
            "",
            "  ┌─ Order Confirmation ──────────────────────────",
            f"  │  Order ID       : {self.order_id}",
            f"  │  Client OID     : {self.client_order_id}",
            f"  │  Symbol         : {self.symbol}",
            f"  │  Side           : {self.side}",
            f"  │  Type           : {self.order_type}",
            f"  │  Status         : {self.status}",
            f"  │  Original Qty   : {self.orig_qty}",
            f"  │  Executed Qty   : {self.executed_qty}",
        ]
        if self.avg_price and self.avg_price != "0":
            lines.append(f"  │  Avg Fill Price : {self.avg_price}")
        if self.price and self.price != "0":
            lines.append(f"  │  Limit Price    : {self.price}")
        lines.append("  └───────────────────────────────────────────────")
        lines.append("")
        return "\n".join(lines)


# ── Public functions ───────────────────────────────────────────────────────────


def place_market_order(
    client: BinanceFuturesClient,
    symbol: str,
    side: str,
    quantity: str,
) -> OrderResult:
    """
    Place a MARKET order.

    Parameters
    ----------
    client   : Authenticated BinanceFuturesClient
    symbol   : e.g. 'BTCUSDT'
    side     : 'BUY' or 'SELL'
    quantity : Order size as string / float
    """
    try:
        sym = validate_symbol(symbol)
        sd = validate_side(side)
        qty = validate_quantity(quantity)

        logger.info(
            "MARKET order request → symbol=%s side=%s qty=%s", sym, sd, qty
        )

        response = client.place_order(
            symbol=sym,
            side=sd,
            order_type="MARKET",
            quantity=qty,
        )
        logger.info(
            "MARKET order response → %s", json.dumps(response, indent=2)
        )
        return OrderResult.from_api_response(response)

    except (ValueError, BinanceClientError) as exc:
        logger.error("MARKET order failed: %s", exc)
        return OrderResult.from_error(str(exc))
    except Exception as exc:
        logger.exception("Unexpected error placing MARKET order: %s", exc)
        return OrderResult.from_error(f"Unexpected error: {exc}")


def place_limit_order(
    client: BinanceFuturesClient,
    symbol: str,
    side: str,
    quantity: str,
    price: str,
    time_in_force: str = "GTC",
) -> OrderResult:
    """
    Place a LIMIT order.

    Parameters
    ----------
    client         : Authenticated BinanceFuturesClient
    symbol         : e.g. 'BTCUSDT'
    side           : 'BUY' or 'SELL'
    quantity       : Order size
    price          : Limit price
    time_in_force  : GTC | IOC | FOK
    """
    try:
        sym = validate_symbol(symbol)
        sd = validate_side(side)
        qty = validate_quantity(quantity)
        p = validate_price(price, "LIMIT")

        logger.info(
            "LIMIT order request → symbol=%s side=%s qty=%s price=%s tif=%s",
            sym, sd, qty, p, time_in_force,
        )

        response = client.place_order(
            symbol=sym,
            side=sd,
            order_type="LIMIT",
            quantity=qty,
            price=p,
            time_in_force=time_in_force,
        )
        logger.info(
            "LIMIT order response → %s", json.dumps(response, indent=2)
        )
        return OrderResult.from_api_response(response)

    except (ValueError, BinanceClientError) as exc:
        logger.error("LIMIT order failed: %s", exc)
        return OrderResult.from_error(str(exc))
    except Exception as exc:
        logger.exception("Unexpected error placing LIMIT order: %s", exc)
        return OrderResult.from_error(f"Unexpected error: {exc}")


def place_stop_market_order(
    client: BinanceFuturesClient,
    symbol: str,
    side: str,
    quantity: str,
    stop_price: str,
) -> OrderResult:
    """
    Place a STOP_MARKET order (bonus order type).

    Triggers a market order when the market price hits `stop_price`.

    Parameters
    ----------
    client      : Authenticated BinanceFuturesClient
    symbol      : e.g. 'BTCUSDT'
    side        : 'BUY' or 'SELL'
    quantity    : Order size
    stop_price  : Trigger price for the stop
    """
    try:
        sym = validate_symbol(symbol)
        sd = validate_side(side)
        qty = validate_quantity(quantity)
        sp = validate_stop_price(stop_price, "STOP_MARKET")

        logger.info(
            "STOP_MARKET order request → symbol=%s side=%s qty=%s stopPrice=%s",
            sym, sd, qty, sp,
        )

        response = client.place_order(
            symbol=sym,
            side=sd,
            order_type="STOP_MARKET",
            quantity=qty,
            stop_price=sp,
        )
        logger.info(
            "STOP_MARKET order response → %s", json.dumps(response, indent=2)
        )
        return OrderResult.from_api_response(response)

    except (ValueError, BinanceClientError) as exc:
        logger.error("STOP_MARKET order failed: %s", exc)
        return OrderResult.from_error(str(exc))
    except Exception as exc:
        logger.exception("Unexpected error placing STOP_MARKET order: %s", exc)
        return OrderResult.from_error(f"Unexpected error: {exc}")
