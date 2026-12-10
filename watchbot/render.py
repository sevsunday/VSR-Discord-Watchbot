"""Builds the Discord messages WatchBot posts: game cards, buttons and text lines."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import quote, unquote

import discord

from watchbot import api, maps
from watchbot.join import JoinButton, custom_id_for, web_join_url
from watchbot.api import ApiResponse, Label, Session
from watchbot.tracker import RoundRecord, Snapshot

VSR_SITE = maps.VSR_SITE
GREEN = 0x2ECC71
BLUE = 0x3498DB
RED = 0xE74C3C
GREY = 0x95A5A6
PURPLE = 0x5865F2

CONTENT_LIMIT = 2000
FIELD_LIMIT = 1024
THREAD_NAME_LIMIT = 100

FOOTER_TEXT = "GameWatch · Last updated"
BROWSER_URL = f"{VSR_SITE}/gw/"
TROUBLE_LINE = f"Trouble joining? [How to switch game versions]({VSR_SITE}/beta)"
# The session ID rides along, out of sight, in the View in Browser link's fragment,
# so cards can be matched to games again if the database is lost.
BROWSER_ID = re.compile(re.escape(BROWSER_URL) + r"#game=([^)\s]+)")
LEGACY_FOOTER_ID = re.compile(r"GameWatch · ID (\S+)")  # cards posted before the ID left the footer
BLANK = "​"


def _code(value) -> str:
    return f"`{str(value).replace('`', 'ˋ')}`"


def status_text(session: Session) -> str:
    mins = api.minutes(session)
    match api.state(session):
        case "PreGame":
            return f"In-Lobby ({mins} mins)"
        case "InGame":
            return f"In-Game ({mins} mins)"
        case None:
            return "Unknown"
        case other:
            return other


def status_dot(session: Session) -> str:
    return {"InGame": "🟢", "PreGame": "🔵"}.get(api.state(session) or "", "⚪")


def status_color(session: Session) -> int:
    return GREEN if api.state(session) == "InGame" else BLUE


def browser_link(session: Session) -> str:
    """The View in Browser link, carrying the session ID in its fragment."""
    return f"[View in Browser]({BROWSER_URL}#game={quote(str(session.get('ID', '')), safe='')})"


def session_id_from_embed(embed: discord.Embed) -> str | None:
    """Read the session ID back from a card (used to recover after data loss)."""
    if match := BROWSER_ID.search(embed.description or ""):
        return unquote(match.group(1)) or None
    match = LEGACY_FOOTER_ID.search((embed.footer.text if embed.footer else None) or "")
    return match.group(1) if match else None


def _footer(embed: discord.Embed, now: datetime | None) -> None:
    """Discord shows the embed timestamp beside the footer in each viewer's own time zone."""
    embed.set_footer(text=FOOTER_TEXT)
    embed.timestamp = now or datetime.now(timezone.utc)


def _nat_type(session: Session) -> str:
    return (session.get("Address") or {}).get("NAT_TYPE") or "Unknown"


def _version(session: Session) -> str:
    return (session.get("Game") or {}).get("Version") or "Unknown"


PlayerRow = tuple[dict, Label, bool]  # (player, label, left before the end)
TEAM_FIELDS = ("👥 TEAM 1", "👥 TEAM 2")


def _live_rows(session: Session, response: ApiResponse | None) -> list[PlayerRow]:
    return [(player, api.player_label(player, response), False) for player in session.get("Players") or []]


def _record_rows(record: RoundRecord) -> list[PlayerRow]:
    return [(seen.player, seen.label, key not in record.present) for key, seen in record.players.items()]


def _teams(rows: list[PlayerRow], linked: bool) -> dict[str, list[str]]:
    teams: dict[str, list[tuple[bool, str]]] = {}
    for player, label, left in rows:
        team = player.get("Team") or {}
        team_id = str(team.get("ID", (team.get("SubTeam") or {}).get("ID", -1)))
        leader = team.get("Leader") is True
        stats = player.get("Stats") or {}
        line = (f"{'C: ' if leader else ''}{api.format_label(label, linked)} "
                f"({stats.get('Kills', 0)}/{stats.get('Deaths', 0)}/{stats.get('Score', 0)})"
                f"{' · left' if left else ''}")
        teams.setdefault(team_id, []).append((leader, line))
    return {tid: [line for _, line in sorted(rows, key=lambda r: not r[0])] for tid, rows in teams.items()}


def _team_value(lines: list[str]) -> str:
    return "\n".join(lines) if lines else "*Empty*"


def _team_values(mode: str, rows: list[PlayerRow]) -> tuple[str, str] | None:
    """Team 1 and Team 2 field values, or None for modes without teams."""
    if mode not in ("STRAT", "MPI"):
        return None
    teams = _teams(rows, linked=True)
    team1 = _team_value(teams.get("1", []))
    team2 = "**Computer**" if mode == "MPI" else _team_value(teams.get("2", []))
    if len(team1) > FIELD_LIMIT or len(team2) > FIELD_LIMIT:
        plain = _teams(rows, linked=False)
        team1 = _team_value(plain.get("1", []))[:FIELD_LIMIT]
        if mode != "MPI":
            team2 = _team_value(plain.get("2", []))[:FIELD_LIMIT]
    return team1, team2


def _add_team_fields(embed: discord.Embed, mode: str, rows: list[PlayerRow]) -> None:
    values = _team_values(mode, rows)
    if values:
        embed.add_field(name=TEAM_FIELDS[0], value=values[0])
        embed.add_field(name=TEAM_FIELDS[1], value=values[1])
        embed.add_field(name=BLANK, value=BLANK)


def game_embed(snapshot: Snapshot, now: datetime | None = None) -> discord.Embed:
    """The live card for a game, ported from bz2-watchbot's embed layout."""
    session, response = snapshot.session, snapshot.response
    name = session.get("Name") or "Unnamed"
    embed = discord.Embed(
        title=f"{status_dot(session)} {name}"[:256],
        url=web_join_url(session),
        description=f"{browser_link(session)}\n{TROUBLE_LINE}",
        color=status_color(session),
    )
    embed.add_field(name="Host", value=_code(api.host_name(session, response)))
    embed.add_field(name="Players", value=_code(f"{api.player_count(session)}/{api.max_players(session)}"))
    embed.add_field(name="Status", value=_code(status_text(session)))
    embed.add_field(name="Mode", value=_code(api.game_mode(session)))
    embed.add_field(name="NAT Type", value=_code(_nat_type(session)))
    embed.add_field(name="Version", value=_code(_version(session)))

    _add_team_fields(embed, api.game_mode(session), _live_rows(session, response))

    file = api.map_file(session)
    vsr_map = maps.by_file(file)
    map_line = f"{api.map_name(session)} ({file})"
    if vsr_map:
        extras = [x for x in (vsr_map.size, f"{vsr_map.pools} pools" if vsr_map.pools else None) if x]
        if extras:
            map_line += " · " + " · ".join(extras)
    embed.add_field(name="Map", value=map_line, inline=False)

    mod_name, mod_url = api.mod_info(session, snapshot.mods)
    mod = f"[{api.escape_markdown(mod_name)}]({mod_url})" if mod_url else api.escape_markdown(mod_name)
    embed.add_field(name="Game Mod", value=mod)
    embed.add_field(name="Locked", value=_code("Yes" if api.is_locked(session) else "No"))

    image = (session.get("Level") or {}).get("Image")
    if image:
        embed.set_thumbnail(url=image)
    _footer(embed, now)
    return embed


def ended_embed(snapshot: Snapshot, label: str, record: RoundRecord | None = None,
                now: datetime | None = None) -> discord.Embed:
    """The red card left behind when a round or session ends.

    With a round record it shows the game as it was played: the peak player
    count and everyone who played, marking those who left before the end.
    Without one (the game never left the lobby) it shows the last poll.
    """
    session, response = snapshot.session, snapshot.response
    name = session.get("Name") or "Unnamed"
    played = record is not None and bool(record.players)
    count = record.peak if played else api.player_count(session)
    embed = discord.Embed(title=f"❌ {label} · {name}"[:256], description=browser_link(session), color=RED)
    embed.add_field(name="Host", value=_code(api.host_name(session, response)))
    embed.add_field(name="Players", value=_code(f"{count}/{api.max_players(session)}"))
    embed.add_field(name="Status", value=_code(f"Ended ({api.minutes(session)} mins)"))
    embed.add_field(name="Mode", value=_code(api.game_mode(session)))
    embed.add_field(name="NAT Type", value=_code(_nat_type(session)))
    embed.add_field(name="Version", value=_code(_version(session)))
    _add_team_fields(embed, api.game_mode(session), _record_rows(record) if played else _live_rows(session, response))
    image = (session.get("Level") or {}).get("Image")
    if image:
        embed.set_thumbnail(url=image)
    _footer(embed, now)
    return embed


def mark_embed_ended(embed: discord.Embed, label: str, record: RoundRecord | None = None,
                     now: datetime | None = None) -> discord.Embed:
    """End an existing card when only the posted message is known (after a restart).

    A round record saved before the restart, if any, replaces the card's
    player count and team lists, so players who left are not lost.
    """
    ended = embed.copy()
    title = ended.title or ""
    name = title.split(" ", 1)[1] if title[:1] in "🟢🔵⚪" and " " in title else title
    ended.title = f"❌ {label} · {name}"[:256]
    ended.url = None
    ended.description = (match.group(0).join(("[View in Browser](", ")"))
                         if (match := BROWSER_ID.search(embed.description or "")) else None)
    ended.color = RED
    fields = {f.name: i for i, f in enumerate(ended.fields)}
    if (i := fields.get("Status")) is not None:
        played = re.search(r"\((\d+) mins\)", ended.fields[i].value or "")
        ended.set_field_at(i, name="Status", value=_code(f"Ended ({played.group(1)} mins)" if played else "Ended"))
    ended.timestamp = now or datetime.now(timezone.utc)
    if record is not None and record.players:
        _apply_record(ended, record)
    return ended


def _apply_record(embed: discord.Embed, record: RoundRecord) -> None:
    fields = {f.name: i for i, f in enumerate(embed.fields)}
    if (i := fields.get("Players")) is not None:
        _, _, max_part = embed.fields[i].value.strip("`").partition("/")
        embed.set_field_at(i, name="Players", value=_code(f"{record.peak}/{max_part or '?'}"))
    if TEAM_FIELDS[0] in fields and TEAM_FIELDS[1] in fields:
        mode = "MPI" if embed.fields[fields[TEAM_FIELDS[1]]].value == "**Computer**" else "STRAT"
        team1, team2 = _team_values(mode, _record_rows(record))
        embed.set_field_at(fields[TEAM_FIELDS[0]], name=TEAM_FIELDS[0], value=team1)
        embed.set_field_at(fields[TEAM_FIELDS[1]], name=TEAM_FIELDS[1], value=team2)


def game_view(session: Session) -> discord.ui.View:
    """Buttons under a card: Join Game, then two vsr.bz links."""
    view = discord.ui.View(timeout=None)
    if url := web_join_url(session):
        view.add_item(discord.ui.Button(label="Join Game", emoji="▶️", url=url))
    elif session.get("ID") and custom_id_for(session["ID"]):
        view.add_item(JoinButton(session["ID"]))
    view.add_item(discord.ui.Button(label="View in Browser", url=f"{VSR_SITE}/gw/"))
    view.add_item(discord.ui.Button(label="Map details", url=f"{VSR_SITE}/map/{api.map_file(session)}/"))
    return view


def game_up_content(snapshot: Snapshot, role_id: int | None) -> str:
    host = api.escape_markdown(api.host_name(snapshot.session, snapshot.response))
    ping = f" <@&{role_id}>" if role_id else ""
    return f"🆕 Game Up (Host: {host}){ping}"


def new_round_content(snapshot: Snapshot) -> str:
    host = api.escape_markdown(api.host_name(snapshot.session, snapshot.response))
    return f"🔄 New round (Host: {host})"


def roster_line(snapshot: Snapshot, changes: list[tuple[Label, str]], in_thread: bool) -> str:
    """One join/leave line. Inside a game's thread the game name is left out."""
    session = snapshot.session

    def build(linked: bool) -> str:
        count = f"{api.player_count(session)}/{api.max_players(session)}"
        text = ", ".join(f"{api.format_label(label, linked)} {action}" for label, action in changes)
        if in_thread:
            return f"**{count}** · {text}"
        return f"**{api.escape_markdown(session.get('Name') or 'Unnamed')}** {count} ({text})"

    content = build(linked=True)
    if len(content) > CONTENT_LIMIT:
        content = build(linked=False)[:CONTENT_LIMIT]
    return content


def thread_name(session: Session, round_number: int) -> str:
    name = (session.get("Name") or "Unnamed").strip() or "Unnamed"
    suffix = f" · round {round_number}"
    return name[: THREAD_NAME_LIMIT - len(suffix)] + suffix


def thread_intro(session: Session, round_number: int) -> str:
    return (f"Round {round_number} on **{api.escape_markdown(api.map_name(session))}**. "
            "Join/leave updates for this round show up here.")


def games_list_embed(response: ApiResponse | None, watched: set[str]) -> discord.Embed:
    """The private /games reply: every current game, watched ones marked."""
    sessions = [s for s in (response or {}).get("Sessions") or [] if s.get("ID")]
    if not sessions:
        return discord.Embed(title="No BZ2 games right now", color=PURPLE)
    lines = []
    for session in sessions[:25]:
        star = " ⭐" if session["ID"] in watched else ""
        lines.append(
            f"{status_dot(session)} **{api.escape_markdown(session.get('Name') or 'Unnamed')}**{star} · "
            f"{api.game_mode(session)} · {api.player_count(session)}/{api.max_players(session)} · {status_text(session)}"
        )
    more = len(sessions) - 25
    if more > 0:
        lines.append(f"…and {more} more")
    count = len(sessions)
    embed = discord.Embed(title=f"{count} BZ2 game{'s' if count != 1 else ''} right now",
                          description="\n".join(lines)[:4096], color=PURPLE)
    embed.set_footer(text="⭐ = posted by WatchBot")
    return embed


def map_embed(vsr_map: maps.VsrMap) -> discord.Embed:
    embed = discord.Embed(title=vsr_map.name, url=vsr_map.url,
                          description=(vsr_map.description or None) and vsr_map.description[:1000], color=PURPLE)
    embed.add_field(name="File", value=_code(vsr_map.file))
    if vsr_map.size:
        embed.add_field(name="Size", value=_code(vsr_map.size))
    if vsr_map.pools is not None:
        embed.add_field(name="Pools", value=_code(vsr_map.pools))
    if vsr_map.loose is not None:
        embed.add_field(name="Loose scrap", value=_code(vsr_map.loose))
    if vsr_map.base_to_base:
        embed.add_field(name="Base to base", value=_code(vsr_map.base_to_base))
    if vsr_map.author:
        embed.add_field(name="Author", value=_code(vsr_map.author))
    if vsr_map.image:
        embed.set_thumbnail(url=vsr_map.image)
    return embed


def map_view(vsr_map: maps.VsrMap) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="Map details", url=vsr_map.url))
    view.add_item(discord.ui.Button(label="Browse all maps", url=f"{VSR_SITE}/map"))
    return view
