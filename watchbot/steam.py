"""Parsing Steam IDs from what people paste into commands."""

from __future__ import annotations

import re

_STEAM_ID = re.compile(r"\b(7656119\d{10})\b")
_VANITY = re.compile(r"steamcommunity\.com/id/([^/\s]+)", re.I)


class SteamIdError(ValueError):
    pass


def parse_steam_id(text: str) -> str:
    """Accept a 17-digit Steam ID or a steamcommunity.com/profiles/<id> URL."""
    text = text.strip()
    if match := _STEAM_ID.search(text):
        return match.group(1)
    if _VANITY.search(text):
        raise SteamIdError(
            "That's a custom profile URL, which doesn't contain the Steam ID. "
            "Paste the 17-digit ID instead (steamid.io can look it up), "
            "or a link like steamcommunity.com/profiles/7656119…"
        )
    raise SteamIdError("That doesn't look like a Steam ID. It should be 17 digits starting with 7656119.")


def profile_url(steam_id: str) -> str:
    return f"https://steamcommunity.com/profiles/{steam_id}/"
