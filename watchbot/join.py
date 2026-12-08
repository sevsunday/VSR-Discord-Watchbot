"""The Join Game button.

Discord link buttons only open http(s) links, so a button can't launch a
steam:// link directly. There are two modes:

- With JOIN_URL_TEMPLATE (default https://vsr.bz/join/?args={args}), Join
  Game is a link button to that page, which opens the steam:// link.
  {args} is the hex-encoded connect arguments from api.join_args().
- With JOIN_URL_TEMPLATE set empty, or when the page link would pass
  Discord's 512-character limit, Join Game is a regular button: clicking it
  sends the clicker a private reply with the raw Steam join command to paste
  into a browser's address bar or the Windows Run box. It's a dynamic item,
  so buttons on cards posted before a restart keep working.
"""

from __future__ import annotations

import discord

from watchbot import api

CUSTOM_ID_PREFIX = "join:"
CUSTOM_ID_LIMIT = 100
BUTTON_URL_LIMIT = 512

# Set once at startup from Settings.join_url_template.
join_url_template: str | None = None


def configure(template: str | None) -> None:
    global join_url_template
    join_url_template = template


def web_join_url(session: api.Session) -> str | None:
    """The one-click join page for a session, or None when no page is configured."""
    if not join_url_template:
        return None
    url = join_url_template.replace("{args}", api.join_args(session))
    return url if len(url) <= BUTTON_URL_LIMIT else None


def custom_id_for(session_id: str) -> str | None:
    custom_id = f"{CUSTOM_ID_PREFIX}{session_id}"
    return custom_id if len(custom_id) <= CUSTOM_ID_LIMIT else None


def join_instructions(session: api.Session) -> str:
    name = api.escape_markdown(session.get("Name") or "Unnamed")
    return (
        f"**Join {name}**\n"
        "Copy this, then paste it into your browser's address bar, or press **Win+R** and paste it there. "
        "Steam opens Battlezone II and connects you.\n"
        f"```\n{api.steam_join_url(session)}\n```"
    )


class JoinButton(discord.ui.DynamicItem[discord.ui.Button], template=r"join:(?P<session_id>.+)"):
    def __init__(self, session_id: str):
        super().__init__(discord.ui.Button(
            label="Join Game",
            emoji="▶️",
            style=discord.ButtonStyle.success,
            custom_id=f"{CUSTOM_ID_PREFIX}{session_id}",
        ))
        self.session_id = session_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(match["session_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        tracker = getattr(interaction.client, "tracker", None)
        response = tracker.latest_response if tracker else None
        session = next((s for s in (response or {}).get("Sessions") or [] if s.get("ID") == self.session_id), None)
        if session is None:
            await interaction.response.send_message(
                "That game isn't running any more. Try `/games` to see what's up now.", ephemeral=True)
            return
        await interaction.response.send_message(join_instructions(session), ephemeral=True)
