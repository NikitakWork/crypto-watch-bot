# crypto-watch-bot

Telegram bot that watches crypto prices and Bitcoin addresses and sends you a message when something happens. **Demo project**: small, read-only, built on free public APIs.

![Demo: /price, /alert firing, /watch and /list in Telegram](docs/demo.gif)

## What it does

| Command | Result |
|---|---|
| `/price BTC ETH` | Current USD price and 24h change (CoinGecko) |
| `/alert BTC > 100000` | One-shot alert when the price crosses a level (`>` or `<`) |
| `/watch <btc address>` | Notifies about new transactions of a Bitcoin mainnet address: direction, amount, confirmed or in mempool, link to mempool.space |
| `/list` | Your alerts (`a1`) and watched addresses (`w1`) |
| `/unwatch a1` / `/unwatch w1` | Remove an alert or an address |

Behaviour worth knowing:
- `/watch` makes one request to mempool.space before saving: an address with a bad checksum is rejected, and the current history is recorded as the baseline, so only **new** transactions are notified.
- An alert fires once and is then removed.
- A failing public API (rate limit, timeout) is logged and retried on the next poll; it does not stop the bot.
- Limits per chat: 20 alerts, 5 addresses. Optional `ALLOWED_USER_IDS` restricts the bot to given Telegram users.

## Stack

Python 3.10+, [aiogram 3](https://docs.aiogram.dev/), httpx, SQLite (aiosqlite). Data: CoinGecko public API (prices, no key) and mempool.space public API (Bitcoin addresses, no key). Long polling, no webhook or server needed.

## Run it

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token.
2. ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env      # put BOT_TOKEN into .env
   python -m bot
   ```
3. Open your bot in Telegram and send `/start`.

Tests (no network and no Telegram needed):
```bash
pip install -r requirements-dev.txt && pytest -q
```

15 tests. Two of them parse real mempool.space responses saved in `tests/fixtures/` (trimmed: witness and script fields removed), one with an incoming transaction and one with an outgoing, unconfirmed transaction.

## Checked against the live APIs

On 2026-12-17 (macOS, Python 3.15), calling the clients directly:
- `Providers.prices` against CoinGecko: BTC and ETH returned a USD price and a 24h change; an unknown coin id returned nothing, which the `/price` and `/alert` handlers report as "unknown coin".
- `Providers.address_txs` against `https://mempool.space/api/address/<addr>/txs`: the real response matches the fields the parser reads (`txid`, `status.confirmed`, `vin[].prevout`, `vout[]`). No parser change was needed. A request for a malformed address returns HTTP 400, which surfaces as a `ProviderError`.

Telegram, run by hand on 2026-12-17 with a real bot (`python -m bot`, long polling), commands sent from the Telegram desktop app:
- `/start`, `/price BTC ETH`, `/alert BTC > 100000`, `/alert ETH > 1`, `/watch <address>`, `/list`, `/unwatch a1`, `/unwatch w1` and a final `/list` all returned the expected replies; the bot log showed no errors or warnings.
- `/alert ETH > 1` (already true) fired within the 60 s poll: "ETH is now $1,345.69, above your target $1.00 (alert #2, now removed)", and the alert disappeared from `/list`.

- `/watch` with a well-formed address that has a broken checksum was rejected ("not added", HTTP 400 from mempool.space); an unknown coin in `/alert` created no alert; the baseline of 50 transactions was stored at `/watch` time.
- The new-transaction message was produced from live data by removing one real transaction from the stored baseline and polling again (one "Incoming +0.00019857 BTC" message, then nothing on the next poll). A real transaction arriving while the bot runs was **not** observed.

**Not checked:** a notification for a real, newly broadcast transaction; the exact Telegram text of the "unknown coin" replies (the log and the database confirm the behaviour); `ALLOWED_USER_IDS`; long-running behaviour. Commands sent in quick succession are handled concurrently, so a fast `/unwatch` can run before a slow `/watch` has finished.

## Security

No private keys, seed phrases or funds are ever involved: the bot only reads public blockchain data. The token lives in `.env`, which is git-ignored.

## Limitations (it is a demo)

- Addresses: Bitcoin mainnet only. EVM, TON and TRON addresses are not supported yet; adding them means one more provider class in `bot/providers.py` (EVM would need a free explorer API key).
- The address is checked by pattern and by one request to mempool.space (which rejects bad checksums); if mempool.space is down, `/watch` does not add the address.
- Polling every 60 s by default, so notifications are not instant. CoinGecko and mempool.space free tiers are rate limited, so the interval has a 30 s floor.
- Only the first page of transactions returned by the API is inspected per poll; an address with a very high tx rate can miss some.
- Single process, SQLite, no authentication beyond the optional allow-list.

## Layout

```
bot/config.py     settings from .env
bot/providers.py  CoinGecko + mempool.space clients, address/tx parsing
bot/db.py         SQLite: alerts, wallets, seen txids
bot/watcher.py    polling logic (price alerts, new transactions)
bot/handlers.py   Telegram commands
bot/main.py       wiring, polling loops
tests/            unit tests + a dispatcher wiring test with a fake Telegram session
```

## License

MIT
