"""
Binance Futures Testnet REST client.

Wraps raw HTTP calls to the USDT-M Futures testnet API with:
- HMAC-SHA256 request signing
- Timestamped requests
- Structured logging of every request / response / error
- Configurable retry on transient network errors
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from decimal import Decimal
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .logging_config import get_logger

logger = get_logger("client")

TESTNET_BASE_URL = "https://testnet.binancefuture.com"
RECV_WINDOW = 5000  # ms


class BinanceClientError(Exception):
    """Raised when the Binance API returns an error payload."""

    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(f"Binance API error {code}: {message}")


class BinanceFuturesClient:
    """
    Lightweight USDT-M Futures testnet client.

    Parameters
    ----------
    api_key:    Testnet API key
    api_secret: Testnet API secret
    base_url:   Override for non-testnet use (optional)
    timeout:    HTTP timeout in seconds
    """

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        base_url: str = TESTNET_BASE_URL,
        timeout: int = 10,
    ):
        if not api_key or not api_secret:
            raise ValueError("api_key and api_secret must not be empty.")

        self._api_key = api_key
        self._api_secret = api_secret
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._session = self._build_session()

        logger.info("BinanceFuturesClient initialised → %s", self._base_url)

    # ── Session / transport ───────────────────────────────────────────────────

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update(
            {
                "X-MBX-APIKEY": self._api_key,
                "Content-Type": "application/x-www-form-urlencoded",
            }
        )
        retry = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "POST", "DELETE"],
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    # ── Signing helpers ───────────────────────────────────────────────────────

    def _sign(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Add timestamp + HMAC-SHA256 signature to a params dict."""
        params["timestamp"] = int(time.time() * 1000)
        params["recvWindow"] = RECV_WINDOW
        query_string = urlencode(params)
        signature = hmac.new(
            self._api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        params["signature"] = signature
        return params

    # ── HTTP helpers ──────────────────────────────────────────────────────────

    def _handle_response(self, response: requests.Response) -> Dict[str, Any]:
        """Parse response; raise BinanceClientError on API-level errors."""
        logger.debug(
            "Response [%s] %s → %s",
            response.status_code,
            response.url,
            response.text[:500],
        )
        try:
            data = response.json()
        except json.JSONDecodeError:
            response.raise_for_status()
            return {}

        if isinstance(data, dict) and "code" in data and data["code"] != 200:
            raise BinanceClientError(data["code"], data.get("msg", "Unknown error"))

        response.raise_for_status()
        return data

    def _get(self, endpoint: str, params: Optional[Dict] = None, sign: bool = True) -> Any:
        params = params or {}
        if sign:
            params = self._sign(params)
        url = f"{self._base_url}{endpoint}"
        logger.debug("GET %s | params=%s", url, {k: v for k, v in params.items() if k != "signature"})
        try:
            response = self._session.get(url, params=params, timeout=self._timeout)
            return self._handle_response(response)
        except requests.RequestException as exc:
            logger.error("Network error on GET %s: %s", url, exc)
            raise

    def _post(self, endpoint: str, params: Dict, sign: bool = True) -> Any:
        if sign:
            params = self._sign(params)
        url = f"{self._base_url}{endpoint}"
        logger.debug(
            "POST %s | body=%s",
            url,
            {k: v for k, v in params.items() if k != "signature"},
        )
        try:
            response = self._session.post(url, data=params, timeout=self._timeout)
            return self._handle_response(response)
        except requests.RequestException as exc:
            logger.error("Network error on POST %s: %s", url, exc)
            raise

    # ── Public API ────────────────────────────────────────────────────────────

    def get_server_time(self) -> int:
        """Return Binance server time in milliseconds."""
        data = self._get("/fapi/v1/time", sign=False)
        return data["serverTime"]

    def get_exchange_info(self, symbol: Optional[str] = None) -> Dict:
        """Fetch exchange info (all symbols or a specific one)."""
        params = {}
        if symbol:
            params["symbol"] = symbol
        return self._get("/fapi/v1/exchangeInfo", params=params, sign=False)

    def get_account_info(self) -> Dict:
        """Fetch account / balance information (requires auth)."""
        return self._get("/fapi/v2/account")

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: Decimal,
        price: Optional[Decimal] = None,
        stop_price: Optional[Decimal] = None,
        time_in_force: str = "GTC",
        reduce_only: bool = False,
    ) -> Dict:
        """
        Place a new order on Binance Futures.

        Parameters
        ----------
        symbol       : Trading pair (e.g. BTCUSDT)
        side         : BUY | SELL
        order_type   : MARKET | LIMIT | STOP_MARKET
        quantity     : Order size (base asset)
        price        : Limit price (required for LIMIT)
        stop_price   : Stop trigger price (required for STOP_MARKET)
        time_in_force: GTC | IOC | FOK  (LIMIT only)
        reduce_only  : If True, order can only reduce position size
        """
        params: Dict[str, Any] = {
            "symbol": symbol,
            "side": side,
            "type": order_type,
            "quantity": str(quantity),
        }

        if order_type == "LIMIT":
            if price is None:
                raise ValueError("price is required for LIMIT orders.")
            params["price"] = str(price)
            params["timeInForce"] = time_in_force

        if order_type == "STOP_MARKET":
            if stop_price is None:
                raise ValueError("stop_price is required for STOP_MARKET orders.")
            params["stopPrice"] = str(stop_price)

        if reduce_only:
            params["reduceOnly"] = "true"

        logger.info(
            "Placing order → symbol=%s side=%s type=%s qty=%s price=%s",
            symbol,
            side,
            order_type,
            quantity,
            price,
        )
        result = self._post("/fapi/v1/order", params)
        logger.info("Order placed → orderId=%s status=%s", result.get("orderId"), result.get("status"))
        return result

    def cancel_order(self, symbol: str, order_id: int) -> Dict:
        """Cancel an open order by orderId."""
        params = {"symbol": symbol, "orderId": order_id}
        logger.info("Cancelling order → symbol=%s orderId=%s", symbol, order_id)
        result = self._post("/fapi/v1/order", params)  # DELETE verb via requests
        # Binance cancel uses DELETE; re-route
        params = self._sign({"symbol": symbol, "orderId": order_id})
        url = f"{self._base_url}/fapi/v1/order"
        response = self._session.delete(url, params=params, timeout=self._timeout)
        return self._handle_response(response)

    def get_open_orders(self, symbol: Optional[str] = None) -> list:
        """Fetch all open orders, optionally filtered by symbol."""
        params = {}
        if symbol:
            params["symbol"] = symbol
        return self._get("/fapi/v1/openOrders", params)

    def get_order_status(self, symbol: str, order_id: int) -> Dict:
        """Query a specific order's current status."""
        params = {"symbol": symbol, "orderId": order_id}
        return self._get("/fapi/v1/order", params)
