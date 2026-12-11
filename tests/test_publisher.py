import pytest

from watchbot import render
from watchbot.publisher import Publisher
from watchbot.store import GuildSettings, Store
from watchbot.tracker import Tracker
from tests.fakes import World
from tests.fixtures import ALICE, BOB, HOSTS, SEV, make_response, make_session


@pytest.fixture
async def env():
    store = await Store.open(":memory:")
    world = World()
    feed = world.channel("feed")
    await store.save_settings(GuildSettings(guild_id=1, channel_id=feed.id, role_id=42))
    publisher = Publisher(store, world.resolve)
    tracker = Tracker()

    async def poll(*sessions):
        await publisher.handle(tracker.update(make_response(*sessions), HOSTS))

    yield store, world, feed, poll, publisher
    await store.close()


def card_messages(feed):
    return [m for m in feed.messages.values() if m.embeds]


async def test_new_game_posts_card_with_ping_and_thread(env):
    store, world, feed, poll, _ = env
    await poll(make_session([SEV]))
    (message,) = card_messages(feed)
    assert message.content == "🆕 Game Up (Host: Sev) <@&42>"
    assert [r.id for r in message.allowed_mentions.roles] == [42]
    assert message.embeds[0].title == "🔵 vsr"
    thread = world.channels[message.id]
    assert thread.name == "vsr · round 1"
    assert "Join/leave updates" in thread.messages[next(iter(thread.messages))].content
    card = await store.get_card("Rebellion:G1", 1)
    assert (card.message_id, card.thread_id, card.round) == (message.id, message.id, 1)


async def test_updates_edit_the_same_card_without_new_posts(env):
    _, world, feed, poll, _ = env
    await poll(make_session([SEV]))
    await poll(make_session([SEV], state="InGame"))
    assert len(card_messages(feed)) == 1
    assert world.edits[-1][1]["embed"].title == "🟢 vsr"


async def test_join_leave_goes_to_the_thread(env):
    _, world, feed, poll, _ = env
    await poll(make_session([SEV]))
    await poll(make_session([SEV, ALICE]))
    thread = world.channels[card_messages(feed)[0].id]
    line = list(thread.messages.values())[-1]
    assert line.content.startswith("**2/10** · [Alice]")
    assert line.kwargs["suppress_embeds"] is True
    assert line.allowed_mentions.roles is False


async def test_join_leave_goes_to_channel_when_threads_are_off(env):
    store, world, feed, poll, _ = env
    await store.save_settings(GuildSettings(1, feed.id, role_id=None, threads=False))
    await poll(make_session([SEV]))
    await poll(make_session([SEV, BOB]))
    assert world.contents(feed) == ["🆕 Game Up (Host: Sev)", "**vsr** 2/10 ([Bob](https://steamcommunity.com/profiles/76561190000000002/) joined)"]
    assert card_messages(feed)[0].id not in world.channels


async def test_round_end_closes_card_and_posts_new_round_without_ping(env):
    store, world, feed, poll, _ = env
    await poll(make_session([SEV, ALICE], state="InGame", seconds=1200))
    first = card_messages(feed)[0]
    await poll(make_session([SEV, ALICE], state="PreGame"))
    assert first.embeds[0].title == "❌ Game Ended · vsr"
    assert first.view is None
    assert world.channels[first.id].archived and world.channels[first.id].locked
    second = card_messages(feed)[1]
    assert second.content == "🔄 New round (Host: Sev)"
    assert world.channels[second.id].name == "vsr · round 2"
    assert (await store.get_card("Rebellion:G1", 1)).message_id == second.id


async def test_session_end_after_two_missed_polls(env):
    store, world, feed, poll, _ = env
    await poll(make_session([SEV]))
    await poll()
    assert card_messages(feed)[0].embeds[0].title == "🔵 vsr"
    await poll()
    assert card_messages(feed)[0].embeds[0].title == "❌ Session Ended · vsr"
    assert await store.all_cards() == []


async def test_deleted_card_is_reposted_without_ping(env):
    _, world, feed, poll, _ = env
    await poll(make_session([SEV]))
    card_messages(feed)[0].deleted = True
    await poll(make_session([SEV]))
    reposted = [m for m in card_messages(feed) if not m.deleted]
    assert len(reposted) == 1 and reposted[0].content == "🆕 Game Up (Host: Sev)"


async def test_every_configured_server_gets_its_own_card(env):
    store, world, feed, poll, _ = env
    other = world.channel("other-feed")
    await store.save_settings(GuildSettings(2, other.id))
    await poll(make_session([SEV]))
    assert len(card_messages(feed)) == 1 and len(card_messages(other)) == 1


async def test_server_with_missing_channel_does_not_block_others(env):
    store, world, feed, poll, _ = env
    await store.save_settings(GuildSettings(0, channel_id=999999))
    await poll(make_session([SEV]))
    assert len(card_messages(feed)) == 1


async def test_thread_permission_error_still_posts_card(env):
    store, world, feed, poll, _ = env
    world.threads_forbidden = True
    await poll(make_session([SEV]))
    await poll(make_session([SEV, ALICE]))
    assert (await store.get_card("Rebellion:G1", 1)).thread_id is None
    assert world.contents(feed)[-1].startswith("**vsr** 2/10")


async def test_thread_is_archived_even_if_locking_is_forbidden(env):
    _, world, feed, poll, _ = env
    await poll(make_session([SEV]))
    thread = world.channels[card_messages(feed)[0].id]
    thread.lock_forbidden = True
    await poll()
    await poll()
    assert thread.archived and not thread.locked


async def test_orphan_card_is_marked_ended_from_its_embed(env):
    store, world, feed, poll, publisher = env
    await poll(make_session([SEV]))
    card = await store.get_card("Rebellion:G1", 1)
    await publisher.end_orphan(card)
    assert card_messages(feed)[0].embeds[0].title == "❌ Session Ended · vsr"
    assert render.session_id_from_embed(card_messages(feed)[0].embeds[0]) == "Rebellion:G1"
    assert await store.all_cards() == []


async def test_relisted_game_keeps_its_card_and_thread(env):
    store, world, feed, poll, _ = env
    await poll(make_session([SEV], session_id="Rebellion:OLD"))
    (card_message,) = card_messages(feed)
    await poll(make_session([SEV, ALICE], session_id="Rebellion:NEW", name="Host Sev"))
    assert card_messages(feed) == [card_message]
    assert world.edits[-1][1]["embed"].title == "🔵 Host Sev"
    assert await store.get_card("Rebellion:OLD", 1) is None
    card = await store.get_card("Rebellion:NEW", 1)
    assert card.message_id == card_message.id
    thread = world.channels[card_message.id]
    assert "[Alice]" in list(thread.messages.values())[-1].content
    await poll(make_session([SEV, ALICE], session_id="Rebellion:NEW"))
    await poll(make_session([SEV, ALICE], session_id="Rebellion:NEW"))
    assert not card_message.embeds[0].title.startswith("❌")
