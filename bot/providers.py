"""Thin clients for two public, keyless APIs: CoinGecko (prices) and mempool.space (BTC addresses)."""
from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

COINGECKO = "https://api.coingecko.com/api/v3"
MEMPOOL = "https://mempool.space/api"

# Small static symbol map for the demo. Any other CoinGecko id can be passed as-is (e.g. "chainlink").
SYMBOLS: dict[str, str] = {
    "BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana", "TON": "the-open-network",
    "BNB": "binancecoin", "XRP": "ripple", "DOGE": "dogecoin", "TRX": "tron",
    "ADA": "cardano", "LTC": "litecoin", "USDT": "tether", "USDC": "usd-coin",
}

# Mainnet: legacy (1...), P2SH (3...), bech32/bech32m (bc1...). Format check only, not a checksum check.
BTC_ADDRESS_RE = re.compile(r"^(bc1[a-z0-9]{25,87}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})$")


class ProviderError(Exception):
    pass


def resolve_coin(text: str) -> tuple[str, str]:
    """'btc' -> ('bitcoin', 'BTC'); unknown names are treated as a CoinGecko id."""
    t = text.strip()
    if t.upper() in SYMBOLS:
        return SYMBOLS[t.upper()], t.upper()
    return t.lower(), t.upper()


def is_btc_address(text: str) -> bool:
    return bool(BTC_ADDRESS_RE.match(text.strip()))


@dataclass(frozen=True)
class Quote:
    coin_id: str
    usd: float
    change_24h: float | None


@dataclass(frozen=True)
class TxEvent:
    txid: str
    net_sats: int  # >0 incoming, <0 outgoing (relative to the watched address)
    confirmed: bool


class Providers:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(timeout=15, headers={"User-Agent": "crypto-watch-bot-demo"})

    async def aclose(self) -> None:
        await self.client.aclose()

    async def _get_json(self, url: str, **params):
        try:
            r = await self.client.get(url, params=params or None)
        except httpx.HTTPError as e:
            raise ProviderError(f"network error: {e.__class__.__name__}") from e
        if r.status_code == 429:
            raise ProviderError("rate limited by the public API, try again in a minute")
        if r.status_code >= 400:
            raise ProviderError(f"HTTP {r.status_code} from {url.split('/')[2]}")
        try:
            return r.json()
        except ValueError as e:
            raise ProviderError("unexpected non-JSON response") from e

    async def prices(self, coin_ids: list[str]) -> dict[str, Quote]:
        if not coin_ids:
            return {}
        data = await self._get_json(
            f"{COINGECKO}/simple/price",
            ids=",".join(sorted(set(coin_ids))), vs_currencies="usd", include_24hr_change="true",
        )
        out: dict[str, Quote] = {}
        for cid, v in data.items():
            if isinstance(v, dict) and "usd" in v:
                out[cid] = Quote(cid, float(v["usd"]), v.get("usd_24h_change"))
        return out

    async def address_txs(self, address: str) -> list[TxEvent]:
        """Latest transactions of a BTC address (mempool + first page of confirmed), as net effect on the address."""
        data = await self._get_json(f"{MEMPOOL}/address/{address}/txs")
        return parse_address_txs(address, data)


def parse_address_txs(address: str, txs: list[dict]) -> list[TxEvent]:
    events: list[TxEvent] = []
    for tx in txs:
        received = sum(o.get("value", 0) for o in tx.get("vout", []) if o.get("scriptpubkey_address") == address)
        spent = sum(
            (i.get("prevout") or {}).get("value", 0)
            for i in tx.get("vin", [])
            if (i.get("prevout") or {}).get("scriptpubkey_address") == address
        )
        events.append(TxEvent(tx["txid"], received - spent, bool(tx.get("status", {}).get("confirmed"))))
    return events
