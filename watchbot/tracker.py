"""Turns successive polls of the session API into game events.

The tracker holds no Discord code. Each call to update() takes one API response
and returns the events that happened since the previous one, which the
publisher then turns into Discord messages. The rules match bz2-watchbot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from watchbot import api, config
from watchbot.api import ApiResponse, Label, Session


@dataclass
class Snapshot:
    """One session as seen in one poll, with what's needed to render it."""
    session: Session
    response: ApiResponse
    mods: dict

    @property
    def session_id(self) -> str:
        return self.session["ID"]


@dataclass
class GameStarted:
    """A watched session appeared. Post a card and ping."""
    snapshot: Snapshot


@dataclass
class RoundEnded:
    """The game went from In-Game back to the lobby. Close the old card."""
    snapshot: Snapshot  # the last In-Game view of the round


@dataclass
class RoundStarted:
    """A new round in the same session, after RoundEnded. Post a fresh card without a ping."""
    snapshot: Snapshot


@dataclass
class GameUpdated:
    """The session is still going. Refresh its card."""
    snapshot: Snapshot


@dataclass
class RosterChanged:
    snapshot: Snapshot
    changes: list[tuple[Label, str]]  # (player label, "joined" | "left"), joins first


@dataclass
class SessionEnded:
    """The session has been gone for the grace period. Close its card."""
    snapshot: Snapshot  # the last view of the session


Event = GameStarted | RoundEnded | RoundStarted | GameUpdated | RosterChanged | SessionEnded


@dataclass
class _Tracked:
    snapshot: Snapshot
    roster: dict[str, Label]
    missed: int = 0


def is_watched(session: Session, hosts: Iterable[str]) -> bool:
    """A session is posted when it's STRAT, not named "test", and hosted by a listed host."""
    if (session.get("Name") or "").strip().lower() == config.SKIPPED_GAME_NAME:
        return False
    if api.game_mode(session) != config.WATCHED_GAME_MODE:
        return False
    return api.host_steam_id(session) in set(hosts)


@dataclass
class Tracker:
    grace_polls: int = config.SESSION_END_GRACE_POLLS
    known_mods: dict = field(default_factory=dict)
    latest_response: ApiResponse | None = None
    _tracked: dict[str, _Tracked] = field(default_factory=dict)

    @property
    def active_ids(self) -> set[str]:
        return set(self._tracked)

    def snapshot(self, session_id: str) -> Snapshot | None:
        tracked = self._tracked.get(session_id)
        return tracked.snapshot if tracked else None

    def update(self, response: ApiResponse, hosts: Iterable[str]) -> list[Event]:
        hosts = set(hosts)
        self.latest_response = response
        self.known_mods = {**self.known_mods, **(response.get("Mods") or {})}
        sessions = [s for s in response.get("Sessions") or [] if s.get("ID")]
        present = {s["ID"] for s in sessions}
        events: list[Event] = []

        for session_id in list(self._tracked):
            tracked = self._tracked[session_id]
            if session_id in present:
                tracked.missed = 0
                continue
            tracked.missed += 1
            if tracked.missed >= self.grace_polls:
                events.append(SessionEnded(tracked.snapshot))
                del self._tracked[session_id]

        for session in sessions:
            events.extend(self._process(session, response, hosts))
        return events

    def _process(self, session: Session, response: ApiResponse, hosts: set[str]) -> list[Event]:
        session_id = session["ID"]
        previous = self._tracked.get(session_id)
        watched = is_watched(session, hosts)
        if previous is None and not watched:
            return []

        snapshot = Snapshot(session=session, response=response, mods=dict(self.known_mods))
        roster = api.build_roster(session, response)
        # Commit the new baseline first, so changes seen while a session is
        # filtered out are never replayed later.
        self._tracked[session_id] = _Tracked(snapshot=snapshot, roster=roster)

        if previous is None:
            return [GameStarted(snapshot)]
        if not watched:
            return []

        events: list[Event] = []
        if api.state(previous.snapshot.session) == "InGame" and api.state(session) == "PreGame":
            events += [RoundEnded(previous.snapshot), RoundStarted(snapshot)]
        else:
            events.append(GameUpdated(snapshot))

        joined, left = api.diff_rosters(previous.roster, roster)
        if joined or left:
            changes = [(roster[key], "joined") for key in joined]
            changes += [(previous.roster[key], "left") for key in left]
            events.append(RosterChanged(snapshot, changes))
        return events
