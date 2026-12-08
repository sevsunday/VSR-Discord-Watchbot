from types import SimpleNamespace

import discord
import pytest

from watchbot.cogs.games import Games
from watchbot.cogs.notify import Notify
from watchbot.cogs.watch import Watch, format_duration
from watchbot.store import GuildSettings, Store
from watchbot.tracker import Tracker
from tests.fakes import forbidden
from tests.fixtures import HOSTS, SEV, make_response, make_session


class Response:
    def __init__(self):
        self.sent = []

    async def send_message(self, content=None, **kwargs):
        self.sent.append((content, kwargs))

    def is_done(self):
        return bool(self.sent)


class FakeRole:
    def __init__(self, role_id, mentionable=True, position=1):
        self.id = role_id
        self.mentionable = mentionable
        self.managed = False
        self.position = position
        self.mention = f"<@&{role_id}>"

    def is_default(self):
        return False

    def __ge__(self, other):
        return self.position >= other.position


class FakeMember:
    def __init__(self, roles=(), forbid=False):
        self.roles = {r.id: r for r in roles}
        self.forbid = forbid

    def get_role(self, role_id):
        return self.roles.get(role_id)

    async def add_roles(self, role, reason=None):
        if self.forbid:
            raise forbidden()
        self.roles[role.id] = role

    async def remove_roles(self, role, reason=None):
        if self.forbid:
            raise forbidden()
        self.roles.pop(role.id, None)


def perms(**overrides):
    values = dict(view_channel=True, send_messages=True, embed_links=True, read_message_history=True,
                  create_public_threads=True, send_messages_in_threads=True)
    values.update(overrides)
    return SimpleNamespace(**values)


def channel(channel_id=10, **perm_overrides):
    return SimpleNamespace(id=channel_id, mention=f"<#{channel_id}>",
                           permissions_for=lambda me: perms(**perm_overrides))


def interaction(bot, owner=True, user=None, roles=()):
    role_map = {r.id: r for r in roles}
    me = SimpleNamespace(guild_permissions=SimpleNamespace(mention_everyone=False),
                         top_role=SimpleNamespace(position=5))
    guild = SimpleNamespace(id=1, me=me, get_role=role_map.get)

    async def is_owner(_user):
        return owner

    return SimpleNamespace(guild=guild, guild_id=1, user=user or FakeMember(), response=Response(),
                           client=SimpleNamespace(is_owner=is_owner))


@pytest.fixture
async def bot():
    store = await Store.open(":memory:")
    yield SimpleNamespace(store=store, tracker=Tracker(), started_at=0.0, guilds=[])
    await store.close()


def text(inter):
    return inter.response.sent[-1][0]


async def test_setup_saves_channel_and_role(bot):
    cog = Watch(bot)
    inter = interaction(bot)
    await cog.setup.callback(cog, inter, channel(10), FakeRole(42))
    assert await bot.store.get_settings(1) == GuildSettings(1, 10, 42, True, False)
    assert "<#10>" in text(inter) and "⚠️" not in text(inter)


async def test_setup_refuses_channel_it_cannot_post_in(bot):
    cog = Watch(bot)
    inter = interaction(bot)
    await cog.setup.callback(cog, inter, channel(10, embed_links=False), None)
    assert "Embed Links" in text(inter)
    assert await bot.store.get_settings(1) is None


async def test_setup_warns_about_threads_and_unmentionable_role(bot):
    cog = Watch(bot)
    inter = interaction(bot)
    await cog.setup.callback(cog, inter, channel(10, create_public_threads=False), FakeRole(42, mentionable=False,
                                                                                          position=9))
    message = text(inter)
    assert "Create Public Threads" in message and "Allow anyone to @mention" in message
    assert "drag" in message.lower()


async def test_options_need_setup_first_then_save(bot):
    cog = Watch(bot)
    inter = interaction(bot)
    await cog.options.callback(cog, inter, False, None)
    assert "/watch setup" in text(inter)
    await bot.store.save_settings(GuildSettings(1, 10))
    await cog.options.callback(cog, inter, False, True)
    assert await bot.store.get_settings(1) == GuildSettings(1, 10, None, False, True)


async def test_hosts_commands_are_owner_only(bot):
    cog = Watch(bot)
    inter = interaction(bot, owner=False)
    await cog.hosts_add.callback(cog, inter, "76561190000000001", "Alice")
    assert "owner" in text(inter)
    assert await bot.store.host_ids() == set()


async def test_hosts_add_list_remove(bot):
    cog = Watch(bot)
    inter = interaction(bot)
    await cog.hosts_add.callback(cog, inter, "https://steamcommunity.com/profiles/76561190000000001/", "Alice")
    assert text(inter).startswith("Added **Alice**")
    await cog.hosts_list.callback(cog, inter)
    assert "Alice" in inter.response.sent[-1][1]["embed"].description
    choices = await cog._hosts_autocomplete(inter, "ali")
    assert [c.value for c in choices] == ["76561190000000001"]
    await cog.hosts_remove.callback(cog, inter, "76561190000000001")
    assert text(inter).startswith("Removed **Alice**")
    assert await bot.store.host_ids() == set()


async def test_hosts_add_rejects_vanity_url(bot):
    cog = Watch(bot)
    inter = interaction(bot)
    await cog.hosts_add.callback(cog, inter, "https://steamcommunity.com/id/sev", "Sev")
    assert "custom profile URL" in text(inter)


async def test_notify_toggles_role(bot):
    role = FakeRole(42)
    await bot.store.save_settings(GuildSettings(1, 10, 42))
    cog = Notify(bot)
    member = FakeMember()
    inter = interaction(bot, user=member, roles=[role])
    await cog.notify.callback(cog, inter)
    assert member.get_role(42) and text(inter).startswith("🔔")
    await cog.notify.callback(cog, inter)
    assert member.get_role(42) is None and text(inter).startswith("🔕")


async def test_notify_without_role_or_permission(bot):
    cog = Notify(bot)
    inter = interaction(bot)
    await cog.notify.callback(cog, inter)
    assert "doesn't have a game ping role" in text(inter)
    await bot.store.save_settings(GuildSettings(1, 10, 42))
    inter = interaction(bot, user=FakeMember(forbid=True), roles=[FakeRole(42)])
    await cog.notify.callback(cog, inter)
    assert "Manage Roles" in text(inter)


async def test_games_before_and_after_first_poll(bot):
    cog = Games(bot)
    inter = interaction(bot)
    await cog.games.callback(cog, inter)
    assert "haven't fetched" in text(inter)
    bot.tracker.update(make_response(make_session([SEV])), HOSTS)
    await cog.games.callback(cog, inter)
    assert inter.response.sent[-1][1]["embed"].title == "1 BZ2 game right now"
    assert inter.response.sent[-1][1]["ephemeral"] is True


async def test_game_lookup_and_autocomplete(bot):
    cog = Games(bot)
    bot.tracker.update(make_response(make_session([SEV])), HOSTS)
    inter = interaction(bot)
    choices = await cog._game_autocomplete(inter, "vs")
    assert [c.value for c in choices] == ["Rebellion:G1"]
    await cog.game.callback(cog, inter, "Rebellion:G1")
    assert inter.response.sent[-1][1]["embed"].title == "🔵 vsr"
    await cog.game.callback(cog, inter, "nope")
    assert "isn't running" in text(inter)


async def test_map_lookup(bot):
    cog = Games(bot)
    inter = interaction(bot)
    assert (await cog._map_autocomplete(inter, "dune"))[0].value == "vsr4pool"
    await cog.map.callback(cog, inter, "vsr4pool")
    assert inter.response.sent[-1][1]["embed"].title == "DuneNight"
    await cog.map.callback(cog, inter, "zzzz-not-a-map")
    assert "No VSR map" in text(inter)


async def test_help_links_to_guides(bot):
    cog = Games(bot)
    inter = interaction(bot)
    await cog.help.callback(cog, inter)
    view = inter.response.sent[-1][1]["view"]
    assert [b.label for b in view.children] == ["User guide", "Admin guide"]


def test_format_duration():
    assert format_duration(90061) == "1d 1h 1m"
    assert format_duration(59) == "0m"
