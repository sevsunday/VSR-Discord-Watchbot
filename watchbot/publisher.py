"""Turns tracker events into Discord posts, edits and thread messages for every server."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Iterable

import discord

from watchbot import render
from watchbot.store import Card, GuildSettings, Store
from watchbot.tracker import (Event, GameStarted, GameUpdated, RosterChanged, RoundEnded, RoundRecord,
                              RoundStarted, SessionEnded, SessionRelisted, Snapshot)

log = logging.getLogger(__name__)

ChannelResolver = Callable[[int], Awaitable[Any]]
NO_MENTIONS = discord.AllowedMentions.none()


class Publisher:
    def __init__(self, store: Store, resolve_channel: ChannelResolver):
        self.store = store
        self.resolve_channel = resolve_channel
        # Last round number per (session, guild), so a new round's thread is numbered.
        self._rounds: dict[tuple[str, int], int] = {}

    async def handle(self, events: Iterable[Event]) -> None:
        for event in events:
            try:
                await self._dispatch(event)
            except Exception:
                log.exception("Failed to publish %s for %s", type(event).__name__, event.snapshot.session_id)

    async def _dispatch(self, event: Event) -> None:
        snapshot = event.snapshot
        match event:
            case GameStarted():
                await self._for_each_guild(lambda s: self._show(snapshot, s, ping=True))
            case GameUpdated():
                await self._for_each_guild(lambda s: self._show(snapshot, s, ping=False))
            case RoundEnded(record=record):
                await self._end_all(snapshot, "Game Ended", record)
            case RoundStarted():
                await self._for_each_guild(lambda s: self._post(snapshot, s, ping=False, new_round=True))
            case RosterChanged(changes=changes):
                await self._for_each_guild(lambda s: self._roster(snapshot, s, changes))
            case SessionRelisted(old_id=old_id):
                moved = await self.store.move_cards(old_id, snapshot.session_id)
                for key in [k for k in self._rounds if k[0] == old_id]:
                    self._rounds[(snapshot.session_id, key[1])] = self._rounds.pop(key)
                log.info("Game %s re-listed as %s, moved %d card(s)", old_id, snapshot.session_id, moved)
            case SessionEnded(record=record):
                await self._end_all(snapshot, "Session Ended", record)
                for key in [k for k in self._rounds if k[0] == snapshot.session_id]:
                    del self._rounds[key]

    async def _for_each_guild(self, action: Callable[[GuildSettings], Awaitable[None]]) -> None:
        for settings in await self.store.all_settings():
            try:
                await action(settings)
            except discord.HTTPException as exc:
                log.warning("Discord error in server %s: %s", settings.guild_id, exc)

    # --- cards --------------------------------------------------------------

    async def _show(self, snapshot: Snapshot, settings: GuildSettings, ping: bool) -> None:
        """Edit this server's card for the session, or post one if it has none."""
        card = await self.store.get_card(snapshot.session_id, settings.guild_id)
        if card:
            if await self._edit(card, snapshot):
                return
            await self.store.delete_card(card.session_id, card.guild_id)
            ping = False  # the game was already announced here
        await self._post(snapshot, settings, ping=ping)

    async def _edit(self, card: Card, snapshot: Snapshot) -> bool:
        """Refresh a card. Returns False if the message is gone and should be reposted."""
        channel = await self.resolve_channel(card.channel_id)
        if channel is None:
            return False
        try:
            await channel.get_partial_message(card.message_id).edit(
                embed=render.game_embed(snapshot), view=render.game_view(snapshot.session))
        except discord.NotFound:
            log.warning("Card for %s in server %s was deleted, reposting", card.session_id, card.guild_id)
            return False
        return True

    async def _post(self, snapshot: Snapshot, settings: GuildSettings, ping: bool, new_round: bool = False) -> None:
        if await self.store.get_card(snapshot.session_id, settings.guild_id):
            return
        channel = await self.resolve_channel(settings.channel_id)
        if channel is None:
            log.warning("Feed channel %s for server %s is unavailable", settings.channel_id, settings.guild_id)
            return

        key = (snapshot.session_id, settings.guild_id)
        round_number = self._rounds.get(key, 0) + 1 if new_round else max(self._rounds.get(key, 1), 1)
        role_id = settings.role_id if ping else None
        content = render.new_round_content(snapshot) if new_round else render.game_up_content(snapshot, role_id)
        mentions = (discord.AllowedMentions(everyone=False, users=False, roles=[discord.Object(role_id)])
                    if role_id else NO_MENTIONS)
        message = await channel.send(content=content, embed=render.game_embed(snapshot),
                                     view=render.game_view(snapshot.session), allowed_mentions=mentions)

        thread_id = None
        if settings.threads:
            try:
                thread = await message.create_thread(
                    name=render.thread_name(snapshot.session, round_number), auto_archive_duration=1440)
                await thread.send(render.thread_intro(snapshot.session, round_number), allowed_mentions=NO_MENTIONS)
                thread_id = thread.id
            except discord.HTTPException as exc:
                log.warning("Could not create a thread in server %s: %s", settings.guild_id, exc)

        self._rounds[key] = round_number
        await self.store.save_card(Card(snapshot.session_id, settings.guild_id, channel.id,
                                        message.id, thread_id, round_number))
        log.info("Posted %s for %s in server %s", "new round" if new_round else "game",
                 snapshot.session.get("Name"), settings.guild_id)

    async def _end_all(self, snapshot: Snapshot, label: str, record: RoundRecord | None = None) -> None:
        for card in await self.store.cards_for_session(snapshot.session_id):
            try:
                await self._end(card, embed=render.ended_embed(snapshot, label, record))
            except discord.HTTPException as exc:
                log.warning("Could not end card for %s in server %s: %s", card.session_id, card.guild_id, exc)
            self._rounds[(card.session_id, card.guild_id)] = card.round
            await self.store.delete_card(card.session_id, card.guild_id)

    async def end_orphan(self, card: Card, label: str = "Session Ended", record: RoundRecord | None = None) -> None:
        """End a card whose game vanished while the bot was offline, using the posted embed
        and the round record saved before the restart, if there is one."""
        try:
            channel = await self.resolve_channel(card.channel_id)
            if channel is not None:
                message = await channel.fetch_message(card.message_id)
                if message.embeds:
                    await self._end(card, embed=render.mark_embed_ended(message.embeds[0], label, record))
        except discord.HTTPException as exc:
            log.warning("Could not end old card for %s: %s", card.session_id, exc)
        await self.store.delete_card(card.session_id, card.guild_id)

    async def _end(self, card: Card, embed: discord.Embed) -> None:
        channel = await self.resolve_channel(card.channel_id)
        if channel is None:
            return
        try:
            await channel.get_partial_message(card.message_id).edit(embed=embed, view=None)
        except discord.NotFound:
            pass
        if card.thread_id:
            await self._close_thread(card.thread_id)

    async def _close_thread(self, thread_id: int) -> None:
        thread = await self.resolve_channel(thread_id)
        if thread is None:
            return
        try:
            await thread.edit(archived=True, locked=True)
        except discord.Forbidden:
            # Locking needs Manage Threads. Archiving our own thread does not.
            try:
                await thread.edit(archived=True)
            except discord.HTTPException as exc:
                log.warning("Could not archive thread %s: %s", thread_id, exc)
        except discord.HTTPException as exc:
            log.warning("Could not archive thread %s: %s", thread_id, exc)

    # --- join/leave ---------------------------------------------------------

    async def _roster(self, snapshot: Snapshot, settings: GuildSettings, changes) -> None:
        card = await self.store.get_card(snapshot.session_id, settings.guild_id)
        if card is None:
            return
        target = None
        in_thread = settings.threads and card.thread_id is not None
        if in_thread:
            target = await self.resolve_channel(card.thread_id)
            in_thread = target is not None
        if target is None:
            target = await self.resolve_channel(card.channel_id)
        if target is None:
            return
        await target.send(render.roster_line(snapshot, changes, in_thread=in_thread),
                          allowed_mentions=NO_MENTIONS, suppress_embeds=True)
