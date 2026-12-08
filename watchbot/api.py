"""Fetching and reading the BZ2 multiplayer session list API.

The helpers here are ported from bz2-watchbot's main.py. They work on the raw
JSON dicts the API returns, so they are easy to test without a network.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import aiohttp

log = logging.getLogger(__name__)

Session = dict[str, Any]
ApiResponse = dict[str, Any]
Label = tuple[str, str | None]  # (display name, profile URL or None)

STEAM_JOIN_BASE = "steam://rungame/624970/76561198955218468/-connect-mp%20"
WEB_JOIN_BASE = "https://battlezonescrapfield.github.io/BZCC-Website/?join="
STEAM_PROFILE_BASE = "https://steamcommunity.com/profiles/"
STOCK_MOD_ID = "0"
API_TIMEOUT = aiohttp.ClientTimeout(total=20)


async def fetch_sessions(http: aiohttp.ClientSession, url: str) -> ApiResponse | None:
    """Return the API's JSON, or None (and log why) if the request fails."""
    try:
        async with http.get(url, timeout=API_TIMEOUT) as response:
            if response.status != 200:
                log.error("Session API returned HTTP %s", response.status)
                return None
            return await response.json(content_type=None)
    except asyncio.TimeoutError:
        log.error("Session API timed out after %ss", API_TIMEOUT.total)
    except aiohttp.ClientError as exc:
        log.error("Session API network error: %s", exc)
    except ValueError as exc:
        log.error("Session API returned invalid JSON: %s", exc)
    return None


# --- Join links -------------------------------------------------------------

def clean_join_text(value: Any) -> str:
    """Match the Game Watch site's clean(): strip HTML, collapse whitespace."""
    if value is None:
        return "Undefined"
    stripped = re.sub(r"<[^>]*>", "", str(value))
    cleaned = re.sub(r"\s+", " ", stripped).strip()
    return cleaned or "Invalid Input"


def string_to_hex(text: str) -> str:
    return "".join(f"{ord(char):02x}" for char in text)


def join_args(session: Session) -> str:
    """The hex-encoded connect arguments shared by the Steam and web join links."""
    name = session.get("Name")
    name_len = str(len(name)) if name else "0"

    game = session.get("Game") or {}
    game_mod = game.get("Mod")
    extra_mods = game.get("Mods")
    if extra_mods is not None:
        extra = ";".join(str(mod) for mod in extra_mods)
        prefix = str(game_mod) if game_mod is not None else "undefined"
        mod_list = f"{prefix};{extra}"
    elif game_mod is not None:
        mod_list = str(game_mod)
    else:
        mod_list = ""

    nat = (session.get("Address") or {}).get("NAT") or ""
    plain = ",".join([
        "N", name_len, clean_join_text(name),
        str(len(mod_list)) if mod_list else "0", mod_list,
        nat, "0",
    ]) + ","
    return string_to_hex(plain)


def steam_join_url(session: Session) -> str:
    return STEAM_JOIN_BASE + join_args(session)


def web_join_url(session: Session) -> str:
    return WEB_JOIN_BASE + join_args(session)


# --- Players ----------------------------------------------------------------

_MARKDOWN_SPECIAL = re.compile(r"([\\*_~`|\[\]()<>#])")


def escape_markdown(text: Any) -> str:
    return _MARKDOWN_SPECIAL.sub(r"\\\1", str(text))


def player_steam_id(player: dict | None) -> str | None:
    steam_id = (((player or {}).get("IDs") or {}).get("Steam") or {}).get("ID")
    return str(steam_id) if steam_id else None


def player_gog_id(player: dict | None) -> str | None:
    gog_id = (((player or {}).get("IDs") or {}).get("Gog") or {}).get("ID")
    return str(gog_id) if gog_id else None


def player_cache(api: ApiResponse | None) -> dict:
    return (((api or {}).get("DataCache") or {}).get("Players") or {}).get("IDs") or {}


def player_key(player: dict) -> str:
    """Stable identity: Steam ID, then GOG ID, then BZRNet ID, then in-game name."""
    if steam_id := player_steam_id(player):
        return f"S{steam_id}"
    if gog_id := player_gog_id(player):
        return f"G{gog_id}"
    bzr_id = ((player.get("IDs") or {}).get("BZRNet") or {}).get("ID")
    if bzr_id:
        return f"bzr:{bzr_id}"
    return f"name:{player.get('Name', '')}"


def player_display_name(player: dict | None, api: ApiResponse | None) -> str:
    cache = player_cache(api)
    if steam_id := player_steam_id(player):
        nickname = ((cache.get("Steam") or {}).get(steam_id) or {}).get("Nickname")
        if nickname:
            return nickname
    if gog_id := player_gog_id(player):
        username = ((cache.get("Gog") or {}).get(gog_id) or {}).get("Username")
        if username:
            return username
    return (player or {}).get("Name") or "Unknown"


def player_profile_url(player: dict, api: ApiResponse | None) -> str | None:
    if steam_id := player_steam_id(player):
        return f"{STEAM_PROFILE_BASE}{steam_id}/"
    if gog_id := player_gog_id(player):
        return ((player_cache(api).get("Gog") or {}).get(gog_id) or {}).get("ProfileUrl")
    return None


def player_label(player: dict, api: ApiResponse | None) -> Label:
    return player_display_name(player, api), player_profile_url(player, api)


def format_label(label: Label, linked: bool = True) -> str:
    name, url = label
    escaped = escape_markdown(name)
    return f"[{escaped}]({url})" if linked and url else escaped


def build_roster(session: Session, api: ApiResponse | None) -> dict[str, Label]:
    """Ordered {player_key: label} for every player in the session, in API order."""
    roster: dict[str, Label] = {}
    for player in session.get("Players") or []:
        key = player_key(player)
        if key not in roster:
            roster[key] = player_label(player, api)
    return roster


def diff_rosters(previous: dict, current: dict) -> tuple[list[str], list[str]]:
    joined = [key for key in current if key not in previous]
    left = [key for key in previous if key not in current]
    return joined, left


# --- Session fields ---------------------------------------------------------

def host_player(session: Session) -> dict | None:
    """The API lists the host first."""
    players = session.get("Players") or []
    return players[0] if players else None


def host_name(session: Session, api: ApiResponse | None) -> str:
    host = host_player(session)
    return player_display_name(host, api) if host else "Unknown"


def host_steam_id(session: Session) -> str | None:
    return player_steam_id(host_player(session))


def player_count(session: Session) -> int:
    return (session.get("PlayerCount") or {}).get("Player", 0) or 0


def max_players(session: Session) -> int:
    player_types = session.get("PlayerTypes") or [{}]
    return (player_types[0] or {}).get("Max", 0) or 0


def game_mode(session: Session) -> str:
    return ((session.get("Level") or {}).get("GameMode") or {}).get("ID") or "Unknown"


def state(session: Session) -> str | None:
    return (session.get("Status") or {}).get("State")


def minutes(session: Session) -> int:
    return ((session.get("Time") or {}).get("Seconds") or 0) // 60


def is_locked(session: Session) -> bool:
    return bool((session.get("Status") or {}).get("IsLocked"))


def map_file(session: Session) -> str:
    """The map's short file name, as vsr.bz uses it (no .bzn, no trailing 25)."""
    raw = ((session.get("Level") or {}).get("MapFile") or "unknown").lower().replace(".bzn", "")
    return raw[:-2] if raw.endswith("25") else raw


def map_name(session: Session) -> str:
    name = (session.get("Level") or {}).get("Name") or "Unknown"
    return name.split(":")[-1].strip() if ":" in name else name


def mod_info(session: Session, mods: dict) -> tuple[str, str | None]:
    mod_id = str((session.get("Game") or {}).get("Mod") or STOCK_MOD_ID)
    entry = mods.get(mod_id) or {}
    return entry.get("Name", "Unknown"), entry.get("Url")
