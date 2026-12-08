"""Commands for everyone: /games, /game, /map and /help. Replies are private."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from watchbot import maps, render
from watchbot.tracker import Snapshot

if TYPE_CHECKING:
    from watchbot.bot import WatchBot

REPO = "https://github.com/sevsunday/VSR-Discord-Watchbot/blob/main/docs"
USER_GUIDE = f"{REPO}/USER_GUIDE.md"
ADMIN_GUIDE = f"{REPO}/ADMIN_GUIDE.md"

HELP_TEXT = """\
WatchBot posts Battlezone II strat games hosted by known VSR hosts, and keeps each game's card up to date.

**On each game card**
• **Join Game** privately sends you the game's Steam join command. Paste it into your browser's address bar or the Win+R box.
• **View in Browser** opens the live game list on vsr.bz.
• **Map details** opens the map's page on vsr.bz.
• The thread under the card lists who joined and left.

**Commands**
`/games` · every BZ2 game running right now
`/game` · the full card for one game
`/map` · details for a VSR map
`/notify` · turn new-game pings on or off for yourself

**Admins** set the bot up with `/watch setup` and `/watch options`.
"""


class Games(commands.Cog):
    def __init__(self, bot: "WatchBot"):
        self.bot = bot

    def _sessions(self) -> list[dict]:
        return [s for s in (self.bot.tracker.latest_response or {}).get("Sessions") or [] if s.get("ID")]

    @app_commands.command(name="games", description="List every Battlezone II game running right now")
    async def games(self, interaction: discord.Interaction) -> None:
        if self.bot.tracker.latest_response is None:
            await interaction.response.send_message("I haven't fetched the game list yet. Try again in a minute.",
                                                    ephemeral=True)
            return
        embed = render.games_list_embed(self.bot.tracker.latest_response, self.bot.tracker.active_ids)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="game", description="Show the full card for one game")
    @app_commands.describe(name="Start typing a game name")
    async def game(self, interaction: discord.Interaction, name: str) -> None:
        response = self.bot.tracker.latest_response
        session = next((s for s in self._sessions() if s["ID"] == name), None) or next(
            (s for s in self._sessions() if (s.get("Name") or "").lower() == name.lower()), None)
        if session is None:
            await interaction.response.send_message("That game isn't running any more. Try `/games`.", ephemeral=True)
            return
        snapshot = Snapshot(session, response, {**self.bot.tracker.known_mods, **(response.get("Mods") or {})})
        await interaction.response.send_message(embed=render.game_embed(snapshot),
                                                view=render.game_view(session), ephemeral=True)

    @game.autocomplete("name")
    async def _game_autocomplete(self, interaction: discord.Interaction, current: str):
        current = current.lower()
        choices = []
        for session in self._sessions():
            label = f"{session.get('Name') or 'Unnamed'} · {render.status_text(session)}"
            if current in label.lower():
                choices.append(app_commands.Choice(name=label[:100], value=session["ID"][:100]))
        return choices[:25]

    @app_commands.command(name="map", description="Show details for a VSR map")
    @app_commands.describe(name="Start typing a map name")
    async def map(self, interaction: discord.Interaction, name: str) -> None:
        vsr_map = maps.by_file(name) or maps.find(name)
        if vsr_map is None:
            await interaction.response.send_message(
                f"No VSR map matches that. Browse them all at {maps.VSR_SITE}/map", ephemeral=True)
            return
        await interaction.response.send_message(embed=render.map_embed(vsr_map), view=render.map_view(vsr_map),
                                                ephemeral=True)

    @map.autocomplete("name")
    async def _map_autocomplete(self, interaction: discord.Interaction, current: str):
        return [app_commands.Choice(name=f"{m.name} ({m.file})"[:100], value=m.file) for m in maps.search(current)]

    @app_commands.command(name="help", description="How WatchBot works")
    async def help(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(title="WatchBot", description=HELP_TEXT, color=render.PURPLE)
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="User guide", url=USER_GUIDE))
        view.add_item(discord.ui.Button(label="Admin guide", url=ADMIN_GUIDE))
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


async def setup(bot: "WatchBot") -> None:
    await bot.add_cog(Games(bot))
