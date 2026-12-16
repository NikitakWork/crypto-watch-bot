from types import SimpleNamespace

from aiogram.filters import CommandObject

from bot import handlers
from bot.providers import ProviderError, Quote, TxEvent

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"


class Msg:
    def __init__(self, chat_id=1):
        self.chat = SimpleNamespace(id=chat_id)
        self.out: list[str] = []

    async def answer(self, text):
        self.out.append(text)


class P:
    async def prices(self, ids):
        return {i: Quote(i, 95000.0, 2.0) for i in ids if i != "nonexistent"}


class Chain:
    """Fake address lookup: returns canned history, or fails like mempool.space does for a bad address."""
    def __init__(self, events=(), error=None):
        self.events, self.error = list(events), error

    async def address_txs(self, address):
        if self.error:
            raise ProviderError(self.error)
        return self.events


def cmd(args):
    return CommandObject(command="x", args=args)


async def test_price_and_alert_flow(db):
    m = Msg()
    await handlers.price_cmd(m, cmd("btc"), P())
    assert "$95,000.00" in m.out[-1] and "+2.00%" in m.out[-1]

    await handlers.alert_cmd(m, cmd("BTC > 100,000"), db, P())
    assert "a1" in m.out[-1]
    await handlers.alert_cmd(m, cmd("nonexistent < 5"), db, P())
    assert "Unknown coin" in m.out[-1]
    await handlers.alert_cmd(m, cmd("garbage"), db, P())
    assert "Usage" in m.out[-1]

    await handlers.list_cmd(m, db)
    assert "a1" in m.out[-1]
    await handlers.unwatch_cmd(m, cmd("a1"), db)
    assert m.out[-1] == "Removed."
    await handlers.unwatch_cmd(m, cmd("a1"), db)
    assert "Not found" in m.out[-1]


async def test_watch_validation_and_isolation(db):
    m1, m2 = Msg(1), Msg(2)
    chain = Chain()
    await handlers.watch_cmd(m1, cmd("0xdeadbeef"), db, chain)
    assert "Usage" in m1.out[-1]
    await handlers.watch_cmd(m1, cmd(ADDR), db, chain)
    assert "Watching" in m1.out[-1]
    await handlers.watch_cmd(m1, cmd(ADDR), db, chain)
    assert "already" in m1.out[-1]
    await handlers.unwatch_cmd(m2, cmd("w1"), db)  # other chat must not delete it
    assert "Not found" in m2.out[-1]


async def test_watch_rejects_address_the_api_rejects(db):
    m = Msg()
    await handlers.watch_cmd(m, cmd(ADDR), db, Chain(error="HTTP 400 from mempool.space"))
    assert "not added" in m.out[-1] and "HTTP 400" in m.out[-1]
    assert await db.wallets(1) == []


async def test_watch_records_baseline_immediately(db):
    """A transaction already in the history when /watch is sent must never be reported as new."""
    m = Msg()
    old = TxEvent("aa" * 32, 1000, True)
    await handlers.watch_cmd(m, cmd(ADDR), db, Chain([old]))
    w = (await db.wallets(1))[0]
    assert w["initialized"] == 1
    assert await db.seen_txids(w["id"]) == {old.txid}
