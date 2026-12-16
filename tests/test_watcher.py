from bot.providers import Quote, TxEvent
from bot.watcher import check_alerts, check_wallets


class FakeProviders:
    def __init__(self):
        self.price = 100.0
        self.txs: list[TxEvent] = []

    async def prices(self, ids):
        return {i: Quote(i, self.price, 0.0) for i in ids}

    async def address_txs(self, address):
        return list(self.txs)


class Sink:
    def __init__(self):
        self.msgs = []

    async def __call__(self, chat_id, text):
        self.msgs.append((chat_id, text))


async def test_alert_fires_once(db):
    p, sink = FakeProviders(), Sink()
    await db.add_alert(1, "bitcoin", "BTC", "above", 150)
    assert await check_alerts(db, p, sink) == 0
    p.price = 151
    assert await check_alerts(db, p, sink) == 1
    assert await check_alerts(db, p, sink) == 0  # deactivated
    assert len(sink.msgs) == 1 and "BTC" in sink.msgs[0][1]


async def test_alert_below(db):
    p, sink = FakeProviders(), Sink()
    await db.add_alert(1, "bitcoin", "BTC", "below", 90)
    p.price = 89
    assert await check_alerts(db, p, sink) == 1


async def test_wallet_baseline_then_new_tx_only(db):
    p, sink = FakeProviders(), Sink()
    wid = await db.add_wallet(7, "bc1qxyz" + "a" * 30)
    p.txs = [TxEvent("old2", 10, True), TxEvent("old1", 20, True)]
    assert await check_wallets(db, p, sink, pause=0) == 0  # baseline: no spam about history
    assert await check_wallets(db, p, sink, pause=0) == 0
    p.txs = [TxEvent("new1", 5000, False)] + p.txs
    assert await check_wallets(db, p, sink, pause=0) == 1
    assert await check_wallets(db, p, sink, pause=0) == 0  # not repeated
    assert sink.msgs[0][0] == 7 and "Incoming" in sink.msgs[0][1] and "new1" in sink.msgs[0][1]
    assert await db.seen_txids(wid) == {"old1", "old2", "new1"}


async def test_duplicate_wallet_rejected(db):
    assert await db.add_wallet(1, "a") is not None
    assert await db.add_wallet(1, "a") is None
    assert await db.add_wallet(2, "a") is not None
