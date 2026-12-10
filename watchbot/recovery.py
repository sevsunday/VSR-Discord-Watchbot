"""Getting back in step with Discord after a restart.

Normally the database remembers every live card, so after the first poll the
bot only has to close cards whose game ended while it was offline. If the
database was lost (a fresh disk, or a free host with no disk), it can rebuild
each server's feed channel and live cards from its own recent posts, because
every card carries the session ID (in its View in Browser link; older cards in the footer).
"""

from __future__ import annotations

import logging
from typing import Iterable

import discord

from watchbot import render
from watchbot.publisher import Publisher
from watchbot.store import Card, GuildSettings, Store
from watchbot.tracker import RoundRecord

log = logging.getLogger(__name__)

SCAN_LIMIT = 30  # recent messages read per channel when rebuilding


async def reconcile(store: Store, publisher: Publisher, watched_ids: set[str],
                    records: dict[str, RoundRecord] | None = None) -> int:
    """End stored cards whose game is no longer being watched. Run once, after the first poll.

    `records` are the round records saved before the restart: a game that ended
    while the bot was offline still gets everyone who played on its final card.
    """
    ended = 0
    for card in await store.all_cards():
        if card.session_id not in watched_ids:
            log.info("Game %s ended while the bot was offline, closing its card", card.session_id)
            await publisher.end_orphan(card, record=(records or {}).get(card.session_id))
            ended += 1
    return ended


def _is_live(embed: discord.Embed) -> bool:
    return not (embed.title or "").startswith("❌")


async def rebuild_from_discord(store: Store, bot_user_id: int, guilds: Iterable[discord.Guild]) -> int:
    """Recreate settings and cards for servers the database knows nothing about.

    Returns how many servers were recovered.
    """
    recovered = 0
    for guild in guilds:
        if await store.get_settings(guild.id):
            continue
        found = await _scan_guild(guild, bot_user_id)
        if not found:
            continue
        settings, cards = found
        await store.save_settings(settings)
        for card in cards:
            await store.save_card(card)
        log.info("Recovered server %s: feed channel %s, %d live card(s)", guild.id, settings.channel_id, len(cards))
        recovered += 1
    return recovered


async def _scan_guild(guild: discord.Guild, bot_user_id: int) -> tuple[GuildSettings, list[Card]] | None:
    me = guild.me
    for channel in guild.text_channels:
        perms = channel.permissions_for(me)
        if not (perms.view_channel and perms.read_message_history):
            continue
        cards: dict[str, Card] = {}
        seen: set[str] = set()
        role_id = None
        any_thread = False
        seen_card = False
        try:
            async for message in channel.history(limit=SCAN_LIMIT):
                if message.author.id != bot_user_id or not message.embeds:
                    continue
                session_id = render.session_id_from_embed(message.embeds[0])
                if not session_id:
                    continue
                seen_card = True
                has_thread = message.flags.has_thread
                any_thread = any_thread or has_thread
                if role_id is None and message.raw_role_mentions:
                    role_id = message.raw_role_mentions[0]
                # History is newest first, so the first card per session is its current one.
                if session_id not in seen and _is_live(message.embeds[0]):
                    cards[session_id] = Card(session_id, guild.id, channel.id, message.id,
                                             message.id if has_thread else None)
                seen.add(session_id)
        except discord.HTTPException:
            continue
        if seen_card:
            return GuildSettings(guild.id, channel.id, role_id, threads=any_thread or not cards), list(cards.values())
    return None
