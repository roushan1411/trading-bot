#!/usr/bin/env python3
"""
cli.py – Command-line entry point for the Binance Futures Trading Bot.

Usage examples:
    python cli.py place-order --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01
    python cli.py place-order --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.01 --price 80000
    python cli.py place-order --symbol BTCUSDT --side BUY --type STOP_MARKET --quantity 0.01 --stop-price 75000
    python cli.py account
    python cli.py open-orders --symbol BTCUSDT

Set credentials via environment variables:
    export BINANCE_API_KEY=<your_testnet_key>
    export BINANCE_API_SECRET=<your_testnet_secret>
Or pass them as CLI flags (--api-key / --api-secret).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap

from bot.client import BinanceClientError, BinanceFuturesClient
from bot.logging_config import get_logger, setup_logging
from bot.orders import (
    OrderResult,
    place_limit_order,
    place_market_order,
    place_stop_market_order,
)
from bot.validators import (
    validate_order_type,
    validate_price,
    validate_quantity,
    validate_side,
    validate_stop_price,
    validate_symbol,
)

# ── Helpers ───────────────────────────────────────────────────────────────────


def _build_client(args: argparse.Namespace) -> BinanceFuturesClient:
    """Resolve credentials from CLI args or environment and build the client."""
    api_key = args.api_key or os.environ.get("BINANCE_API_KEY", "")
    api_secret = args.api_secret or os.environ.get("BINANCE_API_SECRET", "")

    if not api_key or not api_secret:
        print(
            "\n  ✗ Missing credentials.\n"
            "    Set BINANCE_API_KEY and BINANCE_API_SECRET environment variables,\n"
            "    or pass --api-key and --api-secret flags.\n",
            file=sys.stderr,
        )
        sys.exit(1)

    return BinanceFuturesClient(api_key=api_key, api_secret=api_secret)


def _print_request_summary(
    symbol: str,
    side: str,
    order_type: str,
    quantity: str,
    price: str | None = None,
    stop_price: str | None = None,
) -> None:
    """Print a formatted order request summary before submitting."""
    print()
    print("  ┌─ Order Request ───────────────────────────────")
    print(f"  │  Symbol     : {symbol.upper()}")
    print(f"  │  Side       : {side.upper()}")
    print(f"  │  Type       : {order_type.upper()}")
    print(f"  │  Quantity   : {quantity}")
    if price:
        print(f"  │  Price      : {price}")
    if stop_price:
        print(f"  │  Stop Price : {stop_price}")
    print("  └───────────────────────────────────────────────")


def _exit_with_result(result: OrderResult) -> None:
    """Print order result and exit with appropriate code."""
    print(result.pretty_print())
    if result.success:
        print("  ✓ Order placed successfully!\n")
        sys.exit(0)
    else:
        print(f"  ✗ Order failed: {result.error_message}\n", file=sys.stderr)
        sys.exit(1)


# ── Sub-command handlers ──────────────────────────────────────────────────────


def cmd_place_order(args: argparse.Namespace, logger) -> None:
    """Handle the `place-order` sub-command."""

    # ── Validate all inputs up-front for early feedback ──────────────────────
    errors = []
    try:
        symbol = validate_symbol(args.symbol)
    except ValueError as e:
        errors.append(str(e))
        symbol = args.symbol

    try:
        side = validate_side(args.side)
    except ValueError as e:
        errors.append(str(e))
        side = args.side

    try:
        order_type = validate_order_type(args.type)
    except ValueError as e:
        errors.append(str(e))
        order_type = args.type

    try:
        validate_quantity(args.quantity)
    except ValueError as e:
        errors.append(str(e))

    try:
        validate_price(args.price, getattr(args, "type", "MARKET"))
    except ValueError as e:
        errors.append(str(e))

    try:
        validate_stop_price(args.stop_price, getattr(args, "type", "MARKET"))
    except ValueError as e:
        errors.append(str(e))

    if errors:
        print("\n  ✗ Validation errors:", file=sys.stderr)
        for err in errors:
            print(f"    • {err}", file=sys.stderr)
        print()
        sys.exit(1)

    # ── Print request summary ─────────────────────────────────────────────────
    _print_request_summary(
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=args.quantity,
        price=args.price,
        stop_price=args.stop_price,
    )

    # ── Submit order ──────────────────────────────────────────────────────────
    client = _build_client(args)

    order_type_up = order_type.upper()

    if order_type_up == "MARKET":
        result = place_market_order(
            client=client,
            symbol=symbol,
            side=side,
            quantity=args.quantity,
        )
    elif order_type_up == "LIMIT":
        result = place_limit_order(
            client=client,
            symbol=symbol,
            side=side,
            quantity=args.quantity,
            price=args.price,
            time_in_force=args.time_in_force or "GTC",
        )
    elif order_type_up == "STOP_MARKET":
        result = place_stop_market_order(
            client=client,
            symbol=symbol,
            side=side,
            quantity=args.quantity,
            stop_price=args.stop_price,
        )
    else:
        # Should never reach here after validation, but be safe
        print(f"\n  ✗ Unsupported order type: {order_type_up}\n", file=sys.stderr)
        sys.exit(1)

    _exit_with_result(result)


def cmd_account(args: argparse.Namespace, logger) -> None:
    """Display account / balance information."""
    client = _build_client(args)
    try:
        info = client.get_account_info()
        assets = [a for a in info.get("assets", []) if float(a.get("walletBalance", 0)) > 0]
        print("\n  ┌─ Account Balances ─────────────────────────────")
        if assets:
            for a in assets:
                print(
                    f"  │  {a['asset']:<8} wallet={a['walletBalance']:>16}  "
                    f"unrealisedPnl={a.get('unrealizedProfit', 'N/A')}"
                )
        else:
            print("  │  No non-zero balances found.")
        print("  └───────────────────────────────────────────────\n")
    except BinanceClientError as exc:
        print(f"\n  ✗ API error: {exc}\n", file=sys.stderr)
        sys.exit(1)


def cmd_open_orders(args: argparse.Namespace, logger) -> None:
    """List open orders for a symbol (or all symbols)."""
    client = _build_client(args)
    try:
        orders = client.get_open_orders(symbol=args.symbol)
        if not orders:
            print("\n  No open orders.\n")
            return
        print(f"\n  Open orders ({len(orders)}):")
        for o in orders:
            print(
                f"    orderId={o.get('orderId')}  {o.get('symbol')}  "
                f"{o.get('side')} {o.get('type')}  "
                f"qty={o.get('origQty')}  price={o.get('price')}  "
                f"status={o.get('status')}"
            )
        print()
    except BinanceClientError as exc:
        print(f"\n  ✗ API error: {exc}\n", file=sys.stderr)
        sys.exit(1)


# ── Argument parser ───────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trading_bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=textwrap.dedent(
            """\
            Binance Futures Testnet Trading Bot
            ────────────────────────────────────
            Place MARKET, LIMIT, and STOP_MARKET orders on the USDT-M testnet.

            Credentials (choose one):
              Set env vars  : BINANCE_API_KEY / BINANCE_API_SECRET
              Pass as flags : --api-key / --api-secret
            """
        ),
    )

    # Global flags
    parser.add_argument("--api-key", metavar="KEY", help="Binance Testnet API key")
    parser.add_argument("--api-secret", metavar="SECRET", help="Binance Testnet API secret")
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Console log level (default: INFO)",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # ── place-order ───────────────────────────────────────────────────────────
    po = subparsers.add_parser(
        "place-order",
        help="Place a new futures order",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=textwrap.dedent(
            """\
            Place a MARKET, LIMIT, or STOP_MARKET order.

            Examples:
              python cli.py place-order --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01
              python cli.py place-order --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.01 --price 80000
              python cli.py place-order --symbol BTCUSDT --side BUY --type STOP_MARKET --quantity 0.01 --stop-price 75000
            """
        ),
    )
    po.add_argument("--symbol", required=True, metavar="SYMBOL", help="Trading pair, e.g. BTCUSDT")
    po.add_argument("--side", required=True, metavar="SIDE", help="BUY or SELL")
    po.add_argument("--type", required=True, metavar="TYPE", help="MARKET | LIMIT | STOP_MARKET")
    po.add_argument("--quantity", required=True, metavar="QTY", help="Order quantity (base asset)")
    po.add_argument("--price", default=None, metavar="PRICE", help="Limit price (required for LIMIT)")
    po.add_argument("--stop-price", default=None, metavar="STOP", dest="stop_price",
                    help="Stop trigger price (required for STOP_MARKET)")
    po.add_argument("--time-in-force", default="GTC", metavar="TIF", dest="time_in_force",
                    choices=["GTC", "IOC", "FOK"], help="Time-in-force for LIMIT orders (default: GTC)")

    # ── account ───────────────────────────────────────────────────────────────
    subparsers.add_parser("account", help="Show account balances")

    # ── open-orders ───────────────────────────────────────────────────────────
    oo = subparsers.add_parser("open-orders", help="List open orders")
    oo.add_argument("--symbol", default=None, metavar="SYMBOL", help="Filter by symbol")

    return parser


# ── Entry point ───────────────────────────────────────────────────────────────


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    # Initialise logging before anything else
    setup_logging(log_level=args.log_level)
    logger = get_logger("cli")
    logger.info("Command: %s | args: %s", args.command, vars(args))

    dispatch = {
        "place-order": cmd_place_order,
        "account": cmd_account,
        "open-orders": cmd_open_orders,
    }

    handler = dispatch.get(args.command)
    if handler is None:
        parser.print_help()
        sys.exit(1)

    handler(args, logger)


if __name__ == "__main__":
    main()
