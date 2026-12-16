import pytest_asyncio

from bot.db import Database


@pytest_asyncio.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "t.db"))
    await d.open()
    yield d
    await d.close()
