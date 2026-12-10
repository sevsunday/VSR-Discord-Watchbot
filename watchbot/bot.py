"""The Discord client: wires the poller, tracker, store, publisher and commands together."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone

import aiohttp
import discord
from discord.ext import commands, tasks

from watchbot import __version__, api, recovery, web
from watchbot.config import Settings
from watchbot import join
from watchbot.join import JoinButton
from watchbot.publisher import Publisher
from watchbot.store import Store
from watchbot.tracker import RoundRecord, Tracker

log = logging.getLogger(__name__)

EXTENSIONS = ["watchbot.cogs.watch", "watchbot.cogs.games", "watchbot.cogs.notify"]

RESTART_NOTICE = (
    "WatchBot restarted. Relevant BZ2 strat games will be posted here when detected. "
    "For a game to be posted, its host must be on the host list.\n\n"
    "Each round gets its own card, updated live, with join/leave updates in a thread under it. "
    "Hosts who don't want a game posted can name it `test`."
)


class WatchBot(commands.Bot):
    def __init__(self, settings: Settings):
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions.none(),
            activity=discord.Activity(type=discord.ActivityType.watching, name="for BZ2 games"),
        )
        self.settings = settings
        self.tracker = Tracker()
        self.store: Store | None = None
        self.publisher: Publisher | None = None
        self.http_session: aiohttp.ClientSession | None = None
        self.started_at = time.time()
        self.last_poll: float | None = None
        self.last_poll_ok = False
        self._web: aiohttp.web.AppRunner | None = None
        self._recovered = False
        self._announced = False
        self._presence: str | None = None
        self._poll_lock = asyncio.Lock()

    # --- startup / shutdown -------------------------------------------------

    async def setup_hook(self) -> None:
        self.store = await Store.open(self.settings.db_path)
        seeded = await self.store.seed_hosts(self.settings.seed_hosts)
        if seeded:
            log.info("Seeded %d hosts from %s", seeded, self.settings.config_path)
        self.http_session = aiohttp.ClientSession(trust_env=True, headers={"User-Agent": f"VSR-Discord-WatchBot/{__version__}"})
        self.publisher = Publisher(self.store, self.resolve_channel)

        join.configure(self.settings.join_url_template)
        self.add_dynamic_items(JoinButton)
        for extension in EXTENSIONS:
            await self.load_extension(extension)
        self.tree.on_error = self._on_app_command_error
        await self._sync_commands()

        self._web = await web.start(self.health, self.settings.port)
        self.poll_loop.change_interval(seconds=self.settings.check_interval)
        self.poll_loop.start()

    async def _sync_commands(self) -> None:
        try:
            if self.settings.dev_guild_id:
                guild = discord.Object(self.settings.dev_guild_id)
                self.tree.copy_global_to(guild=guild)
                await self.tree.sync(guild=guild)
            synced = await self.tree.sync()
            log.info("Synced %d slash commands", len(synced))
        except discord.HTTPException as exc:
            log.error("Could not sync slash commands: %s", exc)

    async def _on_app_command_error(self, interaction: discord.Interaction,
                                    error: discord.app_commands.AppCommandError) -> None:
        if isinstance(error, discord.app_commands.CheckFailure):
            message = "You don't have permission to use that here."
        else:
            log.error("Command /%s failed", interaction.command.qualified_name if interaction.command else "?",
                      exc_info=error)
            message = "Something went wrong. The bot owner can check the logs."
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)

    async def on_ready(self) -> None:
        log.info("Connected as %s (id %s) in %d server(s)", self.user, self.user.id, len(self.guilds))
        if not self._announced:
            self._announced = True
            await self._send_restart_notices()

    async def on_guild_join(self, guild: discord.Guild) -> None:
        log.info("Joined server %s (%s). An admin needs to run /watch setup.", guild.name, guild.id)

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        log.info("Removed from server %s (%s), forgetting its settings", guild.name, guild.id)
        await self.store.forget_guild(guild.id)

    async def close(self) -> None:
        self.poll_loop.cancel()
        if self._web:
            await self._web.cleanup()
        if self.http_session:
            await self.http_session.close()
        if self.store:
            await self.store.close()
        await super().close()

    async def _send_restart_notices(self) -> None:
        embed = discord.Embed(title="WatchBot restarted", description=RESTART_NOTICE, color=0x2ECC71)
        for settings in await self.store.all_settings():
            if not settings.restart_notice:
                continue
            channel = await self.resolve_channel(settings.channel_id)
            if channel is None:
                continue
            try:
                await channel.send(embed=embed)
            except discord.HTTPException as exc:
                log.warning("Could not send restart notice to server %s: %s", settings.guild_id, exc)

    # --- helpers ------------------------------------------------------------

    async def resolve_channel(self, channel_id: int):
        """A channel or thread by ID, from cache or the API. None if it's gone or hidden."""
        channel = self.get_channel(channel_id)
        if channel is not None:
            return channel
        try:
            return await self.fetch_channel(channel_id)
        except (discord.NotFound, discord.Forbidden):
            return None

    def health(self) -> dict:
        connected = self.is_ready() and not self.is_closed()
        age = None if self.last_poll is None else round(time.time() - self.last_poll)
        polling = age is not None and age < self.settings.check_interval * 4
        starting = self.last_poll is None and time.time() - self.started_at < 120
        ok = connected and (polling or starting)
        return {
            "ok": ok,
            "connected": connected,
            "last_poll_seconds_ago": age,
            "last_poll_ok": self.last_poll_ok,
            "games": len(self.tracker.active_ids),
            "servers": len(self.guilds),
            "uptime_seconds": round(time.time() - self.started_at),
            "version": __version__,
        }

    # --- polling ------------------------------------------------------------

    @tasks.loop(seconds=30)
    async def poll_loop(self) -> None:
        try:
            await self.poll_once()
        except Exception:
            log.exception("Poll failed")

    @poll_loop.before_loop
    async def _before_poll(self) -> None:
        await self.wait_until_ready()

    async def poll_once(self) -> None:
        async with self._poll_lock:
            response = await api.fetch_sessions(self.http_session, self.settings.api_url)
            self.last_poll = time.time()
            self.last_poll_ok = response is not None
            if response is None:
                return

            saved: dict[str, RoundRecord] = {}
            if not self._recovered:
                if self.store.is_new:
                    await recovery.rebuild_from_discord(self.store, self.user.id, self.guilds)
                # Who played each game before a restart, so ended cards still list everyone.
                saved = {sid: RoundRecord.from_json(data)
                         for sid, data in (await self.store.load_round_records()).items()}
                self.tracker.restore(saved)

            events = self.tracker.update(response, await self.store.host_ids())

            if not self._recovered:
                self._recovered = True
                await recovery.reconcile(self.store, self.publisher, self.tracker.active_ids, saved)

            await self.publisher.handle(events)
            try:
                await self.store.sync_round_records(
                    {sid: record.to_json() for sid, record in self.tracker.records().items()})
            except Exception:
                log.exception("Could not save round records")
            await self._update_presence()

    async def _update_presence(self) -> None:
        count = len(self.tracker.active_ids)
        text = f"{count} game{'s' if count != 1 else ''}" if count else "for BZ2 games"
        if text == self._presence:
            return
        self._presence = text
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name=text))


def run(settings: Settings) -> None:
    bot = WatchBot(settings)
    log.info("Starting WatchBot %s at %s", __version__, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    try:
        bot.run(settings.token, log_handler=None)
    except discord.LoginFailure:
        log.error("Discord rejected DISCORD_TOKEN. Copy a fresh token from the Developer Portal into .env.")
        raise SystemExit(1)
    except discord.PrivilegedIntentsRequired:
        log.error("Discord refused the requested intents.")
        raise SystemExit(1)
