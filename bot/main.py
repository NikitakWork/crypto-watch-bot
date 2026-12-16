from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from aiogram import Bot, BaseMiddleware, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, TelegramObject

from .config import Settings, load_settings
from .db import Database
from .handlers import router
from .providers import Providers
from .watcher import check_alerts, check_wallets, run_loop

log = logging.getLogger("bot")


class AllowList(BaseMiddleware):
    """If ALLOWED_USER_IDS is set, ignore everybody else."""

    def __init__(self, allowed: frozenset[int]):
        self.allowed = allowed

    async def __call__(self, handler: Callable[[TelegramObject, dict], Awaitable[Any]], event: TelegramObject, data: dict):
        user = data.get("event_from_user")
        if self.allowed and (user is None or user.id not in self.allowed):
            return None
        return await handler(event, data)


async def run(settings: Settings) -> None:
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True))
    db, providers = Database(settings.db_path), Providers()
    await db.open()

    async def notify(chat_id: int, text: str) -> None:
        try:
            await bot.send_message(chat_id, text)
        except Exception:
            log.exception("could not deliver a notification to %s", chat_id)

    dp = Dispatcher()
    dp.update.outer_middleware(AllowList(settings.allowed_user_ids))
    dp.include_router(router)
    dp["db"], dp["providers"] = db, providers

    await bot.set_my_commands([
        BotCommand(command="price", description="Current price: /price BTC ETH"),
        BotCommand(command="alert", description="Price alert: /alert BTC > 100000"),
        BotCommand(command="watch", description="Watch a BTC address"),
        BotCommand(command="list", description="Your alerts and addresses"),
        BotCommand(command="unwatch", description="Remove: /unwatch a1 or w1"),
        BotCommand(command="help", description="Help"),
    ])
    tasks = [
        asyncio.create_task(run_loop("price-alerts", settings.price_poll_seconds, partial(check_alerts, db, providers, notify))),
        asyncio.create_task(run_loop("wallets", settings.wallet_poll_seconds, partial(check_wallets, db, providers, notify))),
    ]
    try:
        log.info("bot started")
        await dp.start_polling(bot)
    finally:
        for t in tasks:
            t.cancel()
        await providers.aclose()
        await db.close()
        await bot.session.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(run(load_settings()))


if __name__ == "__main__":
    main()
