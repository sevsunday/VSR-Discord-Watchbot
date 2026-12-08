from types import SimpleNamespace

import pytest

from watchbot import bot as bot_module
from watchbot import render
from watchbot.config import Settings
from watchbot.publisher import Publisher
from watchbot.store import Card, GuildSettings, Store
from watchbot.tracker import Snapshot
from tests.fakes import World
from tests.fixtures import HOSTS, SEV, make_response, make_session


@pytest.fixture
async def harness(tmp_path, monkeypatch):
    settings = Settings(token="x", db_path=tmp_path / "w.db")
    bot = bot_module.WatchBot(settings)
    bot.store = await Store.open(settings.db_path)
    for steam_id in HOSTS:
        await bot.store.add_host(steam_id, "host")
    world = World()
    feed = world.channel()
    await bot.store.save_settings(GuildSettings(1, feed.id))
    bot.publisher = Publisher(bot.store, world.resolve)
    bot._connection.user = SimpleNamespace(id=1)

    responses = []

    async def fake_fetch(_http, _url):
        return responses.pop(0)

    async def no_presence():
        return None

    monkeypatch.setattr(bot_module.api, "fetch_sessions", fake_fetch)
    monkeypatch.setattr(bot, "_update_presence", no_presence)
    yield bot, world, feed, responses
    await bot.store.close()


async def test_first_poll_closes_stale_cards_and_adopts_live_ones(harness):
    bot, world, feed, responses = harness
    stale = await feed.send("old", embed=None)
    old_session = make_session([SEV], session_id="OLD")
    stale.embeds = [render.game_embed(Snapshot(old_session, make_response(old_session), {}))]
    live = await feed.send("live")
    await bot.store.save_card(Card("OLD", 1, feed.id, stale.id))
    await bot.store.save_card(Card("Rebellion:G1", 1, feed.id, live.id))
    live.embeds = []

    responses.append(make_response(make_session([SEV])))
    await bot.poll_once()

    assert stale.embeds[0].title.startswith("❌ Session Ended")
    assert live.embeds[0].title == "🔵 vsr"  # adopted and refreshed, not reposted
    assert len(world.sent) == 2  # only the two messages this test created
    assert bot.last_poll_ok


async def test_failed_fetch_is_recorded_and_skipped(harness):
    bot, world, feed, responses = harness
    responses.append(None)
    await bot.poll_once()
    assert bot.last_poll is not None and not bot.last_poll_ok
    assert world.sent == []


async def test_health_reports_not_connected_before_login(harness):
    bot, *_ = harness
    status = bot.health()
    assert status["ok"] is False and status["connected"] is False
