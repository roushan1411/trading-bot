# Binance Futures Testnet Trading Bot

A clean, production-structured Python CLI application for placing orders on the Binance USDT-M Futures Testnet.

---

## Features

- **Order types**: MARKET, LIMIT, STOP\_MARKET (bonus)
- **Both sides**: BUY and SELL
- **Full CLI** with `argparse` — validated inputs with helpful error messages
- **Layered architecture**: `client.py` (HTTP/signing) → `orders.py` (business logic) → `cli.py` (user interface)
- **Structured logging** to `logs/trading_bot_<date>.log` (DEBUG detail) + console (INFO)
- **Exception handling**: validation errors, Binance API errors, network failures
- **Zero external dependencies** beyond `requests`

---

## Project Structure

```
trading_bot/
├── bot/
│   ├── __init__.py
│   ├── client.py          # Binance REST client (signing, retries, HTTP)
│   ├── orders.py          # Order placement logic + OrderResult dataclass
│   ├── validators.py      # Input validation (symbol, side, qty, price…)
│   └── logging_config.py  # File + console logging setup
├── cli.py                 # CLI entry point (argparse sub-commands)
├── logs/
│   └── trading_bot_YYYYMMDD.log
├── requirements.txt
└── README.md
```

---

## Setup

### 1. Get Testnet Credentials

1. Visit [https://testnet.binancefuture.com](https://testnet.binancefuture.com)
2. Log in with your GitHub account
3. Click **API Key** → **Generate Key**
4. Copy the API Key and Secret — the secret is shown only once

### 2. Install Dependencies

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Set Credentials

**Recommended — environment variables:**

```bash
export BINANCE_API_KEY=your_testnet_api_key
export BINANCE_API_SECRET=your_testnet_api_secret
```

**Alternative — pass inline (not recommended for production):**

```bash
python cli.py --api-key KEY --api-secret SECRET place-order ...
```

---

## Usage

### Place a MARKET order

```bash
# Buy 0.01 BTC at market price
python cli.py place-order \
  --symbol BTCUSDT \
  --side BUY \
  --type MARKET \
  --quantity 0.01
```

**Output:**
```
  ┌─ Order Request ───────────────────────────────
  │  Symbol     : BTCUSDT
  │  Side       : BUY
  │  Type       : MARKET
  │  Quantity   : 0.01
  └───────────────────────────────────────────────

  ┌─ Order Confirmation ──────────────────────────
  │  Order ID       : 4751832904
  │  Client OID     : x-Cb7ytekJaLFXuLMzWAUJE
  │  Symbol         : BTCUSDT
  │  Side           : BUY
  │  Type           : MARKET
  │  Status         : FILLED
  │  Original Qty   : 0.01
  │  Executed Qty   : 0.01
  │  Avg Fill Price : 83412.50
  └───────────────────────────────────────────────

  ✓ Order placed successfully!
```

---

### Place a LIMIT order

```bash
# Sell 0.01 BTC with a limit price of 85,000 USDT
python cli.py place-order \
  --symbol BTCUSDT \
  --side SELL \
  --type LIMIT \
  --quantity 0.01 \
  --price 85000
```

Optional: specify time-in-force (default `GTC`):

```bash
python cli.py place-order \
  --symbol BTCUSDT --side BUY --type LIMIT \
  --quantity 0.01 --price 80000 \
  --time-in-force IOC
```

---

### Place a STOP\_MARKET order (bonus)

Triggers a market order when the price hits your stop level:

```bash
python cli.py place-order \
  --symbol BTCUSDT \
  --side BUY \
  --type STOP_MARKET \
  --quantity 0.01 \
  --stop-price 80000
```

---

### View account balances

```bash
python cli.py account
```

---

### List open orders

```bash
# All symbols
python cli.py open-orders

# Filtered by symbol
python cli.py open-orders --symbol BTCUSDT
```

---

### Debug logging

Pass `--log-level DEBUG` to see full request/response detail on the console
(always written to the log file regardless):

```bash
python cli.py --log-level DEBUG place-order \
  --symbol ETHUSDT --side BUY --type MARKET --quantity 0.1
```

---

## Validation Examples

The CLI validates all inputs before making any API call:

```bash
# Missing price for LIMIT order
python cli.py place-order --symbol BTCUSDT --side BUY --type LIMIT --quantity 0.01
#   ✗ Validation errors:
#     • A price is required for LIMIT orders. Pass --price <value>.

# Invalid side
python cli.py place-order --symbol BTCUSDT --side HODL --type MARKET --quantity 0.01
#   ✗ Validation errors:
#     • Invalid side 'HODL'. Must be one of: BUY, SELL.

# Zero quantity
python cli.py place-order --symbol BTCUSDT --side BUY --type MARKET --quantity 0
#   ✗ Validation errors:
#     • Quantity must be greater than zero, got 0.
```

---

## Log Files

Logs are written to `logs/trading_bot_YYYYMMDD.log`:

- **File handler**: always DEBUG level — full request params, raw response bodies, stack traces
- **Console handler**: INFO level by default (override with `--log-level`)

Sample log entries:
```
2025-03-19T08:12:01 | INFO     | trading_bot.orders | MARKET order request → symbol=BTCUSDT side=BUY type=MARKET qty=0.01
2025-03-19T08:12:02 | DEBUG    | trading_bot.client | Response [200] → {"orderId":4751832904,"status":"FILLED",...}
2025-03-19T08:12:02 | INFO     | trading_bot.client | Order placed → orderId=4751832904 status=FILLED
```

---

## Architecture

```
cli.py  (argparse, user I/O)
  └── bot/orders.py  (validate → call client → return OrderResult)
        ├── bot/validators.py  (pure validation, no side effects)
        └── bot/client.py      (HMAC signing, HTTP, retry logic)
              └── bot/logging_config.py  (shared logger setup)
```

**Key design decisions:**

| Decision | Rationale |
|---|---|
| No `python-binance` dependency | Demonstrates signing/API understanding; fewer transitive deps |
| `OrderResult` dataclass | Decouples CLI presentation from order logic; easy to test |
| `Decimal` for prices/quantities | Avoids float precision bugs in financial math |
| `urllib3` Retry adapter | Automatic back-off on 429/5xx without manual loops |
| Child loggers (`trading_bot.client`, etc.) | Granular filtering; single log file per run date |

---

## Assumptions

- The testnet base URL is `https://testnet.binancefuture.com` (USDT-M futures)
- Testnet uses the same REST API as production — only the URL and credentials differ
- `reduceOnly` defaults to `False` (position-opening orders)
- Testnet accounts start with pre-funded balances; no deposit needed
- Python 3.8+ is required (uses `from __future__ import annotations`)

---

## Requirements

```
requests>=2.31.0
urllib3>=2.0.0
```
