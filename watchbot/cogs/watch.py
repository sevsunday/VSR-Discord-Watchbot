"""/watch: server setup for admins, and the host list and status for the bot owner."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from watchbot.steam import SteamIdError, parse_steam_id, profile_url
from watchbot.store import GuildSettings

if TYPE_CHECKING:
    from watchbot.bot import WatchBot

log = logging.getLogger(__name__)

REQUIRED = {
    "view_channel": "View Channel",
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
    "read_message_history": "Read Message History",
}
FOR_THREADS = {
    "create_public_threads": "Create Public Threads",
    "send_messages_in_threads": "Send Messages in Threads",
}


def missing_permissions(perms: discord.Permissions, wanted: dict[str, str]) -> list[str]:
    return [label for attr, label in wanted.items() if not getattr(perms, attr)]


def role_problems(role: discord.Role, me: discord.Member) -> list[str]:
    problems = []
    if not role.mentionable and not me.guild_permissions.mention_everyone:
        problems.append(f"{role.mention} can't be pinged yet. In Server Settings > Roles, turn on "
                        "\"Allow anyone to @mention this role\".")
    if role >= me.top_role:
        problems.append(f"`/notify` can't hand out {role.mention} until the WatchBot role is dragged "
                        "above it in Server Settings > Roles.")
    return problems


def format_duration(seconds: float) -> str:
    seconds = int(seconds)
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    parts = [f"{days}d" if days else "", f"{hours}h" if hours else "", f"{minutes}m"]
    return " ".join(p for p in parts if p)


async def _owner_only(interaction: discord.Interaction) -> bool:
    if await interaction.client.is_owner(interaction.user):
        return True
    await interaction.response.send_message(
        "Only the bot's owner can do this, since every server shares one host list.", ephemeral=True)
    return False


@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
class Watch(commands.GroupCog, group_name="watch", group_description="Set up WatchBot for this server"):
    hosts = app_commands.Group(name="hosts", description="Manage the shared list of watched hosts (bot owner only)")

    def __init__(self, bot: "WatchBot"):
        self.bot = bot
        super().__init__()

    # --- server admins --------------------------------------------------------

    @app_commands.command(name="setup", description="Pick the channel for game cards and an optional ping role")
    @app_commands.describe(channel="Where game cards are posted",
                           ping_role="Role pinged when a new game goes up. Leave empty for no pings.")
    async def setup(self, interaction: discord.Interaction, channel: discord.TextChannel,
                    ping_role: discord.Role | None = None) -> None:
        me = interaction.guild.me
        perms = channel.permissions_for(me)
        missing = missing_permissions(perms, REQUIRED)
        if missing:
            await interaction.response.send_message(
                f"I can't post in {channel.mention} yet. Give the WatchBot role these permissions there: "
                f"**{', '.join(missing)}**. Then run `/watch setup` again.", ephemeral=True)
            return
        if ping_role is not None and (ping_role.is_default() or ping_role.managed):
            await interaction.response.send_message(
                "Pick a normal role for pings, not @everyone or a bot's own role.", ephemeral=True)
            return

        current = await self.bot.store.get_settings(interaction.guild_id)
        settings = GuildSettings(
            guild_id=interaction.guild_id,
            channel_id=channel.id,
            role_id=ping_role.id if ping_role else None,
            threads=current.threads if current else True,
            restart_notice=current.restart_notice if current else False,
        )
        await self.bot.store.save_settings(settings)
        log.info("Server %s set feed channel %s, ping role %s", interaction.guild_id, channel.id, settings.role_id)

        lines = [f"✅ Game cards will be posted in {channel.mention}."]
        lines.append(f"New games will ping {ping_role.mention}." if ping_role else "Pings are off.")
        warnings = []
        if settings.threads and (thread_missing := missing_permissions(perms, FOR_THREADS)):
            warnings.append(f"Join/leave threads need **{', '.join(thread_missing)}** in {channel.mention}. "
                            "Until then, join/leave lines go in the channel.")
        if ping_role is not None:
            warnings.extend(role_problems(ping_role, me))
        if warnings:
            lines.append("")
            lines.extend(f"⚠️ {w}" for w in warnings)
        lines.append("")
        lines.append("Games already running will show up within a minute.")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(name="options", description="Turn join/leave threads or the restart notice on or off")
    @app_commands.describe(threads="Put join/leave updates in a thread under each game (default on)",
                           restart_notice="Post a notice here when the bot restarts (default off)")
    async def options(self, interaction: discord.Interaction, threads: bool | None = None,
                      restart_notice: bool | None = None) -> None:
        settings = await self.bot.store.get_settings(interaction.guild_id)
        if settings is None:
            await interaction.response.send_message("Run `/watch setup` first.", ephemeral=True)
            return
        if threads is not None:
            settings.threads = threads
        if restart_notice is not None:
            settings.restart_notice = restart_notice
        await self.bot.store.save_settings(settings)
        await interaction.response.send_message(
            f"Join/leave threads: **{'on' if settings.threads else 'off'}**\n"
            f"Restart notice: **{'on' if settings.restart_notice else 'off'}**", ephemeral=True)

    # --- bot owner ----------------------------------------------------------

    @hosts.command(name="add", description="Watch a host's games, or rename a host")
    @app_commands.describe(steam="17-digit Steam ID or steamcommunity.com/profiles/… link",
                           name="Name to show in the host list")
    async def hosts_add(self, interaction: discord.Interaction, steam: str, name: str) -> None:
        if not await _owner_only(interaction):
            return
        try:
            steam_id = parse_steam_id(steam)
        except SteamIdError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        name = name.strip()[:64] or steam_id
        is_new = await self.bot.store.add_host(steam_id, name)
        verb = "Added" if is_new else "Renamed"
        log.info("%s host %s (%s)", verb, name, steam_id)
        await interaction.response.send_message(
            f"{verb} **{discord.utils.escape_markdown(name)}** ([{steam_id}]({profile_url(steam_id)})). "
            "Their STRAT games will be posted from the next poll.", ephemeral=True, suppress_embeds=True)

    @hosts.command(name="remove", description="Stop watching a host's games")
    @app_commands.describe(steam="Pick a host, or paste their Steam ID")
    async def hosts_remove(self, interaction: discord.Interaction, steam: str) -> None:
        if not await _owner_only(interaction):
            return
        try:
            steam_id = parse_steam_id(steam)
        except SteamIdError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        names = dict(await self.bot.store.list_hosts())
        if not await self.bot.store.remove_host(steam_id):
            await interaction.response.send_message("That host isn't on the list.", ephemeral=True)
            return
        log.info("Removed host %s (%s)", names.get(steam_id), steam_id)
        await interaction.response.send_message(
            f"Removed **{discord.utils.escape_markdown(names.get(steam_id, steam_id))}**. "
            "A game of theirs that's already posted keeps updating until it ends.", ephemeral=True)

    @hosts_remove.autocomplete("steam")
    async def _hosts_autocomplete(self, interaction: discord.Interaction, current: str):
        current = current.lower()
        return [
            app_commands.Choice(name=f"{name} ({steam_id})"[:100], value=steam_id)
            for steam_id, name in await self.bot.store.list_hosts()
            if current in name.lower() or current in steam_id
        ][:25]

    @hosts.command(name="list", description="Show every watched host")
    async def hosts_list(self, interaction: discord.Interaction) -> None:
        if not await _owner_only(interaction):
            return
        hosts = await self.bot.store.list_hosts()
        lines = [f"• {discord.utils.escape_markdown(name)} · [{sid}]({profile_url(sid)})" for sid, name in hosts]
        embed = discord.Embed(title=f"{len(hosts)} watched host{'s' if len(hosts) != 1 else ''}",
                              description="\n".join(lines)[:4096] or "No hosts yet. Add one with `/watch hosts add`.",
                              color=0x5865F2)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="status", description="Show what WatchBot is doing (bot owner only)")
    async def status(self, interaction: discord.Interaction) -> None:
        if not await _owner_only(interaction):
            return
        bot = self.bot
        health = bot.health()
        games = [bot.tracker.snapshot(sid) for sid in sorted(bot.tracker.active_ids)]
        game_lines = [f"• {discord.utils.escape_markdown(s.session.get('Name') or 'Unnamed')}" for s in games if s]
        server_lines = []
        for settings in await bot.store.all_settings():
            guild = bot.get_guild(settings.guild_id)
            server_lines.append(f"• {guild.name if guild else settings.guild_id} → <#{settings.channel_id}>")
        last = health["last_poll_seconds_ago"]
        embed = discord.Embed(title="WatchBot status", color=0x2ECC71 if health["ok"] else 0xE74C3C)
        embed.add_field(name="Health", value="OK" if health["ok"] else "Problem")
        embed.add_field(name="Uptime", value=format_duration(time.time() - bot.started_at))
        embed.add_field(name="Last poll", value="never" if last is None else
                        f"{last}s ago{'' if health['last_poll_ok'] else ' (failed)'}")
        embed.add_field(name=f"Watched games ({len(game_lines)})", value="\n".join(game_lines)[:1024] or "None",
                        inline=False)
        embed.add_field(name=f"Servers set up ({len(server_lines)} of {len(bot.guilds)})",
                        value="\n".join(server_lines)[:1024] or "None", inline=False)
        embed.add_field(name="Hosts", value=str(len(await bot.store.host_ids())))
        embed.set_footer(text=f"Version {health['version']}")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: "WatchBot") -> None:
    await bot.add_cog(Watch(bot))
