from types import SimpleNamespace

import pytest

from watchbot import recovery, render
from watchbot.publisher import Publisher
from watchbot.store import Card, GuildSettings, Store
from watchbot.tracker import RoundRecord, Snapshot
from tests.fakes import World
from tests.fixtures import ALICE, SEV, make_response, make_session

BOT_ID = 777


def card_embed(session_id, ended=False):
    session = make_session([SEV], session_id=session_id)
    snap = Snapshot(session, make_response(session), {})
    return render.ended_embed(snap, "Session Ended") if ended else render.game_embed(snap)


def history_message(message_id, embed, author=BOT_ID, has_thread=False, roles=()):
    return SimpleNamespace(id=message_id, author=SimpleNamespace(id=author), embeds=[embed],
                           flags=SimpleNamespace(has_thread=has_thread), raw_role_mentions=list(roles))


class HistoryChannel:
    def __init__(self, channel_id, messages, readable=True):
        self.id = channel_id
        self._messages = messages  # newest first
        self.readable = readable

    def permissions_for(self, member):
        return SimpleNamespace(view_channel=self.readable, read_message_history=self.readable)

    async def history(self, limit):
        for message in self._messages[:limit]:
            yield message


def guild(guild_id, channels):
    return SimpleNamespace(id=guild_id, me=object(), text_channels=channels)


@pytest.fixture
async def store():
    s = await Store.open(":memory:")
    yield s
    await s.close()


async def test_reconcile_ends_only_cards_for_games_that_are_gone(store):
    world = World()
    feed = world.channel()
    live = await feed.send("up", embed=card_embed("LIVE"))
    gone = await feed.send("up", embed=card_embed("GONE"))
    await store.save_card(Card("LIVE", 1, feed.id, live.id))
    await store.save_card(Card("GONE", 1, feed.id, gone.id))
    ended = await recovery.reconcile(store, Publisher(store, world.resolve), {"LIVE"})
    assert ended == 1
    assert gone.embeds[0].title.startswith("❌ Session Ended")
    assert [c.session_id for c in await store.all_cards()] == ["LIVE"]


async def test_reconcile_uses_saved_record_for_games_that_ended_offline(store):
    world = World()
    feed = world.channel()
    gone = await feed.send("up", embed=card_embed("GONE"))
    await store.save_card(Card("GONE", 1, feed.id, gone.id))
    record = RoundRecord()
    full = make_session([SEV, ALICE], session_id="GONE", state="InGame")
    record.observe(full, make_response(full))
    record.observe(make_session([SEV], session_id="GONE", state="InGame"), None)
    await recovery.reconcile(store, Publisher(store, world.resolve), set(), {"GONE": record})
    players = {f.name: f.value for f in gone.embeds[0].fields}["Players"]
    assert players == "`2/10`"


async def test_rebuild_recovers_channel_role_and_live_cards(store):
    feed = HistoryChannel(50, [
        history_message(9, card_embed("A"), has_thread=True),
        history_message(8, card_embed("B", ended=True)),
        history_message(7, card_embed("B")),  # older round of B, already superseded
        history_message(6, card_embed("C"), author=123),  # someone else's message
        history_message(5, card_embed("A", ended=True), roles=[42]),
    ])
    other = HistoryChannel(40, [], readable=True)
    hidden = HistoryChannel(30, [history_message(1, card_embed("Z"))], readable=False)
    count = await recovery.rebuild_from_discord(store, BOT_ID, [guild(1, [hidden, other, feed])])
    assert count == 1
    assert await store.get_settings(1) == GuildSettings(1, 50, role_id=42, threads=True)
    assert await store.all_cards() == [Card("A", 1, 50, 9, 9, 1)]


async def test_rebuild_skips_servers_that_already_have_settings(store):
    await store.save_settings(GuildSettings(1, 99))
    feed = HistoryChannel(50, [history_message(9, card_embed("A"))])
    assert await recovery.rebuild_from_discord(store, BOT_ID, [guild(1, [feed])]) == 0
    assert (await store.get_settings(1)).channel_id == 99
