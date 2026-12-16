import httpx
import pytest

from bot.providers import Providers, ProviderError, is_btc_address, parse_address_txs, resolve_coin

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
OTHER = "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2"


def test_resolve_coin():
    assert resolve_coin("btc") == ("bitcoin", "BTC")
    assert resolve_coin("Chainlink") == ("chainlink", "CHAINLINK")


def test_btc_address_validation():
    assert is_btc_address(ADDR) and is_btc_address(OTHER)
    assert not is_btc_address("0x52908400098527886E0F7030069857D2E4169EE7")
    assert not is_btc_address("hello")


def test_parse_net_effect():
    txs = [
        {"txid": "in1", "status": {"confirmed": True},
         "vin": [{"prevout": {"scriptpubkey_address": OTHER, "value": 70000}}],
         "vout": [{"scriptpubkey_address": ADDR, "value": 50000}, {"scriptpubkey_address": OTHER, "value": 19000}]},
        {"txid": "out1", "status": {"confirmed": False},
         "vin": [{"prevout": {"scriptpubkey_address": ADDR, "value": 50000}}],
         "vout": [{"scriptpubkey_address": OTHER, "value": 40000}, {"scriptpubkey_address": ADDR, "value": 9000}]},
    ]
    ev = parse_address_txs(ADDR, txs)
    assert (ev[0].net_sats, ev[0].confirmed) == (50000, True)
    assert (ev[1].net_sats, ev[1].confirmed) == (-41000, False)


async def test_prices_and_errors():
    def handler(req: httpx.Request):
        if "simple/price" in str(req.url):
            return httpx.Response(200, json={"bitcoin": {"usd": 100000.5, "usd_24h_change": 1.5}})
        return httpx.Response(429)

    p = Providers(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    q = (await p.prices(["bitcoin", "nope"]))
    assert q["bitcoin"].usd == 100000.5 and "nope" not in q
    with pytest.raises(ProviderError, match="rate limited"):
        await p.address_txs(ADDR)


FIXTURES = __import__("pathlib").Path(__file__).parent / "fixtures"


def test_parse_real_mempool_incoming():
    """Real mempool.space response (trimmed: witness/scriptsig removed) for the genesis address, fetched 2026-12-17."""
    import json
    txs = json.loads((FIXTURES / "mempool_address_txs.json").read_text())
    ev = parse_address_txs("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", txs)
    assert [(e.net_sats, e.confirmed) for e in ev] == [(10140, True), (546, True), (10225, True)]


def test_parse_real_mempool_outgoing_and_unconfirmed():
    """Real response for a taproot address with an incoming and outgoing tx, both in the mempool, and one confirmed."""
    import json
    data = json.loads((FIXTURES / "mempool_spender_txs.json").read_text())
    ev = parse_address_txs(data["address"], data["txs"])
    assert [(e.net_sats, e.confirmed) for e in ev] == [(4569168, False), (-653365, False), (-957224, True)]
