from __future__ import annotations

import html
import re

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from .db import Database
from .providers import Providers, ProviderError, is_btc_address, resolve_coin
from .watcher import fmt_usd, short

router = Router()
MAX_ALERTS, MAX_WALLETS = 20, 5

HELP = (
    "<b>Crypto watch bot</b> (demo)\n\n"
    "/price BTC ETH: current USD price and 24h change\n"
    "/alert BTC &gt; 100000: notify once when the price crosses a level (use &gt; or &lt;)\n"
    "/watch &lt;btc address&gt;: notify about new transactions of a Bitcoin address\n"
    "/list: your alerts and watched addresses\n"
    "/unwatch a1 or w1: remove alert #1 or address #1\n\n"
    "Public APIs only (CoinGecko, mempool.space). Read-only: the bot never asks for keys or funds."
)
ALERT_RE = re.compile(r"^(?P<coin>[\w-]+)\s*(?P<op>>=?|<=?|above|below)\s*\$?(?P<num>[\d.,]+)$", re.I)


@router.message(Command("start", "help"))
async def help_cmd(m: Message):
    await m.answer(HELP)


@router.message(Command("price"))
async def price_cmd(m: Message, command: CommandObject, providers: Providers):
    names = (command.args or "BTC ETH").split()[:8]
    resolved = {resolve_coin(n)[0]: resolve_coin(n)[1] for n in names}
    try:
        quotes = await providers.prices(list(resolved))
    except ProviderError as e:
        return await m.answer(f"Could not fetch prices: {html.escape(str(e))}")
    lines = []
    for cid, sym in resolved.items():
        q = quotes.get(cid)
        if q is None:
            lines.append(f"{html.escape(sym)}: unknown coin")
            continue
        ch = f" ({q.change_24h:+.2f}% 24h)" if q.change_24h is not None else ""
        lines.append(f"<b>{html.escape(sym)}</b> {fmt_usd(q.usd)}{ch}")
    await m.answer("\n".join(lines))


@router.message(Command("alert"))
async def alert_cmd(m: Message, command: CommandObject, db: Database, providers: Providers):
    match = ALERT_RE.match((command.args or "").strip())
    if not match:
        return await m.answer("Usage: /alert BTC &gt; 100000  or  /alert ETH &lt; 2000")
    coin_id, symbol = resolve_coin(match["coin"])
    direction = "above" if match["op"].lower().startswith((">", "above")) else "below"
    try:
        target = float(match["num"].replace(",", ""))
    except ValueError:
        return await m.answer("Could not read the price level.")
    if len(await db.active_alerts(m.chat.id)) >= MAX_ALERTS:
        return await m.answer(f"Limit of {MAX_ALERTS} active alerts reached. Remove one with /unwatch a<id>.")
    try:
        quotes = await providers.prices([coin_id])  # validates the coin id and shows the current price
    except ProviderError as e:
        return await m.answer(f"Could not verify the coin right now: {html.escape(str(e))}")
    q = quotes.get(coin_id)
    if q is None:
        return await m.answer(f"Unknown coin “{html.escape(match['coin'])}”. Use a ticker like BTC or a CoinGecko id.")
    aid = await db.add_alert(m.chat.id, coin_id, symbol, direction, target)
    await m.answer(
        f"Alert <b>a{aid}</b> set: {html.escape(symbol)} {'&gt;' if direction == 'above' else '&lt;'} "
        f"{fmt_usd(target)}. Current price: {fmt_usd(q.usd)}."
    )


@router.message(Command("watch"))
async def watch_cmd(m: Message, command: CommandObject, db: Database, providers: Providers):
    addr = (command.args or "").strip()
    if not is_btc_address(addr):
        return await m.answer("Usage: /watch &lt;Bitcoin mainnet address&gt; (bc1…, 1… or 3…).")
    if len(await db.wallets(m.chat.id)) >= MAX_WALLETS:
        return await m.answer(f"Limit of {MAX_WALLETS} watched addresses reached. Remove one with /unwatch w<id>.")
    try:  # one real request: rejects addresses with a bad checksum and records the current history as the baseline
        events = await providers.address_txs(addr)
    except ProviderError as e:
        return await m.answer(f"Could not check this address, not added: {html.escape(str(e))}")
    wid = await db.add_wallet(m.chat.id, addr)
    if wid is None:
        return await m.answer("This address is already on your list.")
    await db.mark_seen(wid, [e.txid for e in events])
    await m.answer(
        f"Watching <b>w{wid}</b> <code>{html.escape(short(addr))}</code>. "
        "Existing history is ignored; you will be notified about new transactions."
    )


@router.message(Command("list"))
async def list_cmd(m: Message, db: Database):
    alerts, wallets = await db.active_alerts(m.chat.id), await db.wallets(m.chat.id)
    if not alerts and not wallets:
        return await m.answer("Nothing yet. Try /alert BTC &gt; 100000 or /watch &lt;address&gt;.")
    lines = [f"<b>a{a['id']}</b> {html.escape(a['symbol'])} {'&gt;' if a['direction']=='above' else '&lt;'} {fmt_usd(a['target'])}" for a in alerts]
    lines += [f"<b>w{w['id']}</b> <code>{html.escape(short(w['address']))}</code>" for w in wallets]
    await m.answer("\n".join(lines))


@router.message(Command("unwatch"))
async def unwatch_cmd(m: Message, command: CommandObject, db: Database):
    arg = (command.args or "").strip().lower()
    match = re.fullmatch(r"([aw])(\d+)", arg)
    if not match:
        return await m.answer("Usage: /unwatch a1 (alert) or /unwatch w1 (address). See /list.")
    kind, num = match[1], int(match[2])
    ok = await (db.delete_alert(m.chat.id, num) if kind == "a" else db.delete_wallet(m.chat.id, num))
    await m.answer("Removed." if ok else "Not found. See /list.")
