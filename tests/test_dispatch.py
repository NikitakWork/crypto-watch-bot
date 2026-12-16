"""Wiring test: real aiogram Dispatcher + handlers + middleware, with Telegram replaced by a recording session."""
from datetime import datetime

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import SendMessage
from aiogram.types import Chat, Message, Update, User

from bot.handlers import router
from bot.main import AllowList
from bot.providers import Quote


class RecordingSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent: list[str] = []

    async def close(self): ...

    async def stream_content(self, *a, **k): ...

    async def make_request(self, bot, method, timeout=None):
        if isinstance(method, SendMessage):
            self.sent.append(method.text)
            return Message(message_id=1, date=datetime.now(), chat=Chat(id=method.chat_id, type="private"), text=method.text)
        return True


class P:
    async def prices(self, ids):
        return {i: Quote(i, 42.0, None) for i in ids}


def update(text, uid=5):
    return Update(update_id=1, message=Message(
        message_id=1, date=datetime.now(), chat=Chat(id=uid, type="private"),
        from_user=User(id=uid, is_bot=False, first_name="t"), text=text,
        entities=[{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}],
    ))


async def test_commands_through_dispatcher(db):
    session = RecordingSession()
    bot = Bot("1:TEST", session=session)
    dp = Dispatcher()
    dp.update.outer_middleware(AllowList(frozenset({5})))
    dp.include_router(router)
    await dp.feed_update(bot, update("/price btc"), db=db, providers=P())
    await dp.feed_update(bot, update("/alert btc > 100"), db=db, providers=P())
    await dp.feed_update(bot, update("/list"), db=db, providers=P())
    await dp.feed_update(bot, update("/price btc", uid=99), db=db, providers=P())  # not allowed: ignored
    assert len(session.sent) == 3
    assert "$42.00" in session.sent[0] and "a1" in session.sent[1] and "a1" in session.sent[2]
