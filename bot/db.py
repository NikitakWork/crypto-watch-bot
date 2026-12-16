"""SQLite storage: price alerts, watched BTC addresses and already-seen txids."""
from __future__ import annotations

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    coin_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('above', 'below')),
    target REAL NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS wallets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    address TEXT NOT NULL,
    initialized INTEGER NOT NULL DEFAULT 0,
    UNIQUE (chat_id, address)
);
CREATE TABLE IF NOT EXISTS seen_txs (
    wallet_id INTEGER NOT NULL REFERENCES wallets(id) ON DELETE CASCADE,
    txid TEXT NOT NULL,
    PRIMARY KEY (wallet_id, txid)
);
"""


class Database:
    def __init__(self, path: str):
        self.path = path
        self._db: aiosqlite.Connection | None = None

    async def open(self) -> None:
        self._db = await aiosqlite.connect(self.path)
        self._db.row_factory = aiosqlite.Row
        await self._db.execute("PRAGMA foreign_keys = ON")
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db:
            await self._db.close()

    @property
    def db(self) -> aiosqlite.Connection:
        assert self._db is not None, "Database.open() was not called"
        return self._db

    # ---- alerts
    async def add_alert(self, chat_id: int, coin_id: str, symbol: str, direction: str, target: float) -> int:
        cur = await self.db.execute(
            "INSERT INTO alerts (chat_id, coin_id, symbol, direction, target) VALUES (?,?,?,?,?)",
            (chat_id, coin_id, symbol, direction, target),
        )
        await self.db.commit()
        return cur.lastrowid

    async def active_alerts(self, chat_id: int | None = None) -> list[aiosqlite.Row]:
        q = "SELECT * FROM alerts WHERE active = 1"
        args: tuple = ()
        if chat_id is not None:
            q += " AND chat_id = ?"
            args = (chat_id,)
        async with self.db.execute(q + " ORDER BY id", args) as cur:
            return await cur.fetchall()

    async def deactivate_alert(self, alert_id: int) -> None:
        await self.db.execute("UPDATE alerts SET active = 0 WHERE id = ?", (alert_id,))
        await self.db.commit()

    async def delete_alert(self, chat_id: int, alert_id: int) -> bool:
        cur = await self.db.execute("DELETE FROM alerts WHERE id = ? AND chat_id = ?", (alert_id, chat_id))
        await self.db.commit()
        return cur.rowcount > 0

    # ---- wallets
    async def add_wallet(self, chat_id: int, address: str) -> int | None:
        """Returns the new wallet id, or None if this chat already watches the address."""
        try:
            cur = await self.db.execute("INSERT INTO wallets (chat_id, address) VALUES (?, ?)", (chat_id, address))
        except aiosqlite.IntegrityError:
            return None
        await self.db.commit()
        return cur.lastrowid

    async def wallets(self, chat_id: int | None = None) -> list[aiosqlite.Row]:
        q = "SELECT * FROM wallets"
        args: tuple = ()
        if chat_id is not None:
            q += " WHERE chat_id = ?"
            args = (chat_id,)
        async with self.db.execute(q + " ORDER BY id", args) as cur:
            return await cur.fetchall()

    async def delete_wallet(self, chat_id: int, wallet_id: int) -> bool:
        cur = await self.db.execute("DELETE FROM wallets WHERE id = ? AND chat_id = ?", (wallet_id, chat_id))
        await self.db.commit()
        return cur.rowcount > 0

    async def seen_txids(self, wallet_id: int) -> set[str]:
        async with self.db.execute("SELECT txid FROM seen_txs WHERE wallet_id = ?", (wallet_id,)) as cur:
            return {r["txid"] for r in await cur.fetchall()}

    async def mark_seen(self, wallet_id: int, txids: list[str]) -> None:
        await self.db.executemany(
            "INSERT OR IGNORE INTO seen_txs (wallet_id, txid) VALUES (?, ?)", [(wallet_id, t) for t in txids]
        )
        await self.db.execute("UPDATE wallets SET initialized = 1 WHERE id = ?", (wallet_id,))
        await self.db.commit()
