"""Small stand-ins for discord.py channels, messages and threads."""

import itertools

import discord

_ids = itertools.count(1000)


class FakeHTTPResponse:
    def __init__(self, status):
        self.status = status
        self.reason = "fake"


def not_found():
    return discord.NotFound(FakeHTTPResponse(404), "Unknown Message")


def forbidden():
    return discord.Forbidden(FakeHTTPResponse(403), "Missing Permissions")


class FakeMessage:
    def __init__(self, world, channel, content=None, embed=None, view=None, allowed_mentions=None, **kw):
        self.world = world
        self.id = next(_ids)
        self.channel = channel
        self.content = content
        self.embeds = [embed] if embed else []
        self.view = view
        self.allowed_mentions = allowed_mentions
        self.kwargs = kw
        self.deleted = False

    async def create_thread(self, name, auto_archive_duration=1440):
        if self.world.threads_forbidden:
            raise forbidden()
        thread = FakeChannel(self.world, self.id, name=name)
        self.world.channels[thread.id] = thread
        return thread


class FakePartial:
    def __init__(self, channel, message_id):
        self.channel = channel
        self.id = message_id

    async def edit(self, **kwargs):
        message = self.channel.messages.get(self.id)
        if message is None or message.deleted:
            raise not_found()
        self.channel.world.edits.append((self.id, kwargs))
        if "embed" in kwargs:
            message.embeds = [kwargs["embed"]]
        if "view" in kwargs:
            message.view = kwargs["view"]


class FakeChannel:
    def __init__(self, world, channel_id=None, name="feed"):
        self.world = world
        self.id = channel_id or next(_ids)
        self.name = name
        self.messages = {}
        self.archived = False
        self.locked = False
        self.lock_forbidden = False

    async def send(self, content=None, **kwargs):
        message = FakeMessage(self.world, self, content=content, **kwargs)
        self.messages[message.id] = message
        self.world.sent.append((self.id, message))
        return message

    def get_partial_message(self, message_id):
        return FakePartial(self, message_id)

    async def fetch_message(self, message_id):
        message = self.messages.get(message_id)
        if message is None or message.deleted:
            raise not_found()
        return message

    async def edit(self, archived=None, locked=None):
        if locked and self.lock_forbidden:
            raise forbidden()
        if archived is not None:
            self.archived = archived
        if locked is not None:
            self.locked = locked


class World:
    """Every fake channel and thread, plus a log of what was sent and edited."""

    def __init__(self):
        self.channels = {}
        self.sent = []
        self.edits = []
        self.threads_forbidden = False

    def channel(self, name="feed"):
        ch = FakeChannel(self, name=name)
        self.channels[ch.id] = ch
        return ch

    async def resolve(self, channel_id):
        return self.channels.get(channel_id)

    def contents(self, channel):
        return [m.content for cid, m in self.sent if cid == channel.id]
