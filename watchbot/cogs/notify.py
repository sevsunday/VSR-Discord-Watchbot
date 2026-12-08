"""/notify: people opt in or out of the new-game ping role themselves."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

if TYPE_CHECKING:
    from watchbot.bot import WatchBot

log = logging.getLogger(__name__)


class Notify(commands.Cog):
    def __init__(self, bot: "WatchBot"):
        self.bot = bot

    @app_commands.command(name="notify", description="Turn pings for new games on or off for yourself")
    @app_commands.guild_only()
    async def notify(self, interaction: discord.Interaction) -> None:
        settings = await self.bot.store.get_settings(interaction.guild_id)
        role = interaction.guild.get_role(settings.role_id) if settings and settings.role_id else None
        if role is None:
            await interaction.response.send_message(
                "This server doesn't have a game ping role. An admin can add one with `/watch setup`.",
                ephemeral=True)
            return

        member = interaction.user
        has_role = member.get_role(role.id) is not None
        try:
            if has_role:
                await member.remove_roles(role, reason="Opted out of game pings with /notify")
            else:
                await member.add_roles(role, reason="Opted in to game pings with /notify")
        except discord.Forbidden:
            log.warning("Could not change role %s in server %s", role.id, interaction.guild_id)
            await interaction.response.send_message(
                f"I'm not allowed to hand out {role.mention}. An admin needs to give WatchBot the Manage Roles "
                "permission and drag the WatchBot role above that role.", ephemeral=True)
            return

        if has_role:
            message = f"🔕 Pings off. You won't get {role.mention} for new games."
        else:
            message = f"🔔 Pings on. You'll get {role.mention} when a new game goes up. Run `/notify` again to stop."
        await interaction.response.send_message(message, ephemeral=True)


async def setup(bot: "WatchBot") -> None:
    await bot.add_cog(Notify(bot))
