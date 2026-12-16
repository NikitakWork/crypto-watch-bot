"""Polling logic. Pure functions over (db, providers, notify) so they can be unit-tested without Telegram."""
from __future__ import annotations

import asyncio
import html
import logging
from collections.abc import Awaitable, Callable

from .db import Database
from .providers import Providers, ProviderError, TxEvent

log = logging.getLogger("watcher")
Notify = Callable[[int, str], Awaitable[None]]


def fmt_usd(x: float) -> str:
    return f"${x:,.2f}" if x >= 1 else f"${x:,.6f}".rstrip("0").rstrip(".")


def fmt_btc(sats: int) -> str:
    return f"{sats / 1e8:+.8f} BTC"


def short(addr: str) -> str:
    return addr if len(addr) <= 16 else f"{addr[:8]}…{addr[-6:]}"


async def check_alerts(db: Database, providers: Providers, notify: Notify) -> int:
    """Fire price alerts whose condition is met. Each alert fires once, then is deactivated."""
    alerts = await db.active_alerts()
    if not alerts:
        return 0
    quotes = await providers.prices([a["coin_id"] for a in alerts])
    fired = 0
    for a in alerts:
        q = quotes.get(a["coin_id"])
        if q is None:
            continue
        hit = q.usd >= a["target"] if a["direction"] == "above" else q.usd <= a["target"]
        if not hit:
            continue
        arrow = "above" if a["direction"] == "above" else "below"
        await notify(
            a["chat_id"],
            f"🔔 <b>{html.escape(a['symbol'])}</b> is now {fmt_usd(q.usd)}, "
            f"{arrow} your target {fmt_usd(a['target'])} (alert #{a['id']}, now removed).",
        )
        await db.deactivate_alert(a["id"])
        fired += 1
    return fired


def format_tx(address: str, ev: TxEvent) -> str:
    direction = "⬇️ Incoming" if ev.net_sats > 0 else "⬆️ Outgoing" if ev.net_sats < 0 else "↔️ Self-transfer"
    status = "confirmed" if ev.confirmed else "in mempool (unconfirmed)"
    return (
        f"{direction} <b>{fmt_btc(ev.net_sats)}</b>\n"
        f"Wallet: <code>{html.escape(short(address))}</code>\n"
        f"Status: {status}\n"
        f"<a href=\"https://mempool.space/tx/{ev.txid}\">View transaction</a>"
    )


async def check_wallets(db: Database, providers: Providers, notify: Notify, pause: float = 0.5) -> int:
    """Notify about transactions not seen before. First poll of a new wallet only records a baseline."""
    sent = 0
    for w in await db.wallets():
        try:
            events = await providers.address_txs(w["address"])
        except ProviderError as e:
            log.warning("wallet %s skipped: %s", short(w["address"]), e)
            continue
        seen = await db.seen_txids(w["id"])
        new = [e for e in events if e.txid not in seen]
        if w["initialized"]:
            for ev in reversed(new):  # API returns newest first; notify oldest first
                await notify(w["chat_id"], format_tx(w["address"], ev))
                sent += 1
        if new or not w["initialized"]:
            await db.mark_seen(w["id"], [e.txid for e in new])
        await asyncio.sleep(pause)
    return sent


async def run_loop(name: str, interval: int, fn: Callable[[], Awaitable[object]]) -> None:
    while True:
        try:
            await fn()
        except ProviderError as e:
            log.warning("%s: %s", name, e)
        except asyncio.CancelledError:
            raise
        except Exception:  # keep the loop alive no matter what
            log.exception("%s failed", name)
        await asyncio.sleep(interval)
