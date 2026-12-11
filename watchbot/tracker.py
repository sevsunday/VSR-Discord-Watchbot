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
class Seen:
    """One player as last seen during a round."""
    player: dict
    label: Label


@dataclass
class RoundRecord:
    """Everyone seen in-game during one round, so an ended card shows the game as it was played.

    Players who leave stay in the record with their last team and stats. Only
    In-Game polls are recorded, so people passing through the lobby are left out.
    """
    players: dict[str, Seen] = field(default_factory=dict)  # player_key -> last view, first-seen order
    present: set[str] = field(default_factory=set)  # keys in the latest In-Game poll
    peak: int = 0  # most players seen in-game at once

    def observe(self, session: Session, response: ApiResponse | None) -> None:
        present: set[str] = set()
        for player in session.get("Players") or []:
            key = api.player_key(player)
            if key in present:
                continue
            present.add(key)
            self.players[key] = Seen(player, api.player_label(player, response))
        self.present = present
        self.peak = max(self.peak, api.player_count(session), len(present))

    def to_json(self) -> dict:
        return {
            "players": [[key, seen.player, list(seen.label)] for key, seen in self.players.items()],
            "present": sorted(self.present),
            "peak": self.peak,
        }

    @classmethod
    def from_json(cls, data: dict) -> "RoundRecord":
        players = {key: Seen(player, (label[0], label[1])) for key, player, label in data.get("players") or []}
        return cls(players, set(data.get("present") or []), int(data.get("peak") or 0))


@dataclass
class GameStarted:
    """A watched session appeared. Post a card and ping."""
    snapshot: Snapshot


@dataclass
class RoundEnded:
    """The game went from In-Game back to the lobby. Close the old card."""
    snapshot: Snapshot  # the last In-Game view of the round
    record: RoundRecord | None = None  # everyone who played the round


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
    record: RoundRecord | None = None  # everyone who played the last round


@dataclass
class SessionRelisted:
    """The host restarted the lobby, so the same game came back under a new session ID.

    The session ID comes from the host's network address, so a restarted lobby
    gets a new one. Move the old ID's cards to the new ID instead of ending them.
    """
    snapshot: Snapshot  # the new listing
    old_id: str


Event = GameStarted | RoundEnded | RoundStarted | GameUpdated | RosterChanged | SessionEnded | SessionRelisted


@dataclass
class _Tracked:
    snapshot: Snapshot
    roster: dict[str, Label]
    record: RoundRecord = field(default_factory=RoundRecord)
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
    _restored: dict[str, RoundRecord] = field(default_factory=dict)

    @property
    def active_ids(self) -> set[str]:
        return set(self._tracked)

    def snapshot(self, session_id: str) -> Snapshot | None:
        tracked = self._tracked.get(session_id)
        return tracked.snapshot if tracked else None

    def records(self) -> dict[str, RoundRecord]:
        """Round records worth saving: active sessions that have had someone in-game."""
        return {sid: t.record for sid, t in self._tracked.items() if t.record.players}

    def restore(self, saved: dict[str, RoundRecord]) -> None:
        """Pick up round records saved before a restart. Used only by the next update():
        a record carries over if its session is still in-game, otherwise it is dropped."""
        self._restored = dict(saved)

    def update(self, response: ApiResponse, hosts: Iterable[str]) -> list[Event]:
        try:
            return self._update(response, hosts)
        finally:
            self._restored = {}

    def _update(self, response: ApiResponse, hosts: Iterable[str]) -> list[Event]:
        hosts = set(hosts)
        self.latest_response = response
        self.known_mods = {**self.known_mods, **(response.get("Mods") or {})}
        sessions = [s for s in response.get("Sessions") or [] if s.get("ID")]
        present = {s["ID"] for s in sessions}
        events: list[Event] = self._adopt_relisted(sessions, present, response, hosts)

        for session_id in list(self._tracked):
            tracked = self._tracked[session_id]
            if session_id in present:
                tracked.missed = 0
                continue
            tracked.missed += 1
            if tracked.missed >= self.grace_polls:
                events.append(SessionEnded(tracked.snapshot, tracked.record))
                del self._tracked[session_id]

        for session in sessions:
            events.extend(self._process(session, response, hosts))
        return events

    def _adopt_relisted(self, sessions: list[Session], present: set[str], response: ApiResponse,
                        hosts: set[str]) -> list[Event]:
        """Hand a tracked session that dropped off the list to the same host's new watched session.

        Runs before the grace-period check, so the old card is moved, not ended. If
        both listings are up at once they stay separate games with their own cards.
        """
        gone = {sid: t for sid, t in self._tracked.items() if sid not in present}
        events: list[Event] = []
        for session in sessions:
            new_id = session["ID"]
            if not gone or new_id in self._tracked or not is_watched(session, hosts):
                continue
            host = api.host_steam_id(session)
            old_id = next((sid for sid, t in gone.items() if host and api.host_steam_id(t.snapshot.session) == host),
                          None)
            if old_id is None:
                continue
            tracked = gone.pop(old_id)
            del self._tracked[old_id]
            tracked.missed = 0
            self._tracked[new_id] = tracked
            events.append(SessionRelisted(Snapshot(session=session, response=response, mods=dict(self.known_mods)),
                                          old_id))
        return events

    def _process(self, session: Session, response: ApiResponse, hosts: set[str]) -> list[Event]:
        session_id = session["ID"]
        previous = self._tracked.get(session_id)
        watched = is_watched(session, hosts)
        if previous is None and not watched:
            return []

        snapshot = Snapshot(session=session, response=response, mods=dict(self.known_mods))
        roster = api.build_roster(session, response)
        in_game = api.state(session) == "InGame"
        round_over = (previous is not None and api.state(previous.snapshot.session) == "InGame"
                      and api.state(session) == "PreGame")
        if previous is None:
            # After a restart, carry on the saved record if the same round is still being played.
            restored = self._restored.pop(session_id, None)
            record = restored if restored is not None and in_game else RoundRecord()
        elif round_over:
            record = RoundRecord()
        else:
            record = previous.record
        if in_game:
            record.observe(session, response)
        # Commit the new baseline first, so changes seen while a session is
        # filtered out are never replayed later.
        self._tracked[session_id] = _Tracked(snapshot=snapshot, roster=roster, record=record)

        if previous is None:
            return [GameStarted(snapshot)]
        if not watched:
            return []

        events: list[Event] = []
        if round_over:
            events += [RoundEnded(previous.snapshot, previous.record), RoundStarted(snapshot)]
        else:
            events.append(GameUpdated(snapshot))

        joined, left = api.diff_rosters(previous.roster, roster)
        if joined or left:
            changes = [(roster[key], "joined") for key in joined]
            changes += [(previous.roster[key], "left") for key in left]
            events.append(RosterChanged(snapshot, changes))
        return events
