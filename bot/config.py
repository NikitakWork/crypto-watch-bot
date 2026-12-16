from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    bot_token: str
    price_poll_seconds: int = 60
    wallet_poll_seconds: int = 60
    db_path: str = "watch.db"
    allowed_user_ids: frozenset[int] = frozenset()


def load_settings() -> Settings:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("BOT_TOKEN is empty. Copy .env.example to .env and set the token from @BotFather.")
    allowed = frozenset(
        int(x) for x in os.getenv("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x
    )
    return Settings(
        bot_token=token,
        price_poll_seconds=max(30, int(os.getenv("PRICE_POLL_SECONDS", "60"))),
        wallet_poll_seconds=max(30, int(os.getenv("WALLET_POLL_SECONDS", "60"))),
        db_path=os.getenv("DB_PATH", "watch.db"),
        allowed_user_ids=allowed,
    )
