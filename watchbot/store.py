"""SQLite storage: the host list, each server's settings, the live game cards, and who played each live game."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import aiosqlite

from watchbot.config import SeedHost

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hosts (
    steam_id TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    added_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id       INTEGER PRIMARY KEY,
    channel_id     INTEGER NOT NULL,
    role_id        INTEGER,
    threads        INTEGER NOT NULL DEFAULT 1,
    restart_notice INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS cards (
    session_id TEXT    NOT NULL,
    guild_id   INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    thread_id  INTEGER,
    round      INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (session_id, guild_id)
);
CREATE TABLE IF NOT EXISTS round_records (
    session_id TEXT PRIMARY KEY,
    data       TEXT NOT NULL
);
"""


@dataclass
class GuildSettings:
    guild_id: int
    channel_id: int
    role_id: int | None = None
    threads: bool = True
    restart_notice: bool = False


@dataclass
class Card:
    session_id: str
    guild_id: int
    channel_id: int
    message_id: int
    thread_id: int | None = None
    round: int = 1


class Store:
    def __init__(self, db: aiosqlite.Connection, is_new: bool):
        self._db = db
        self.is_new = is_new
        self._saved_records: dict[str, str] | None = None  # session_id -> JSON as last written

    @classmethod
    async def open(cls, path: Path | str) -> "Store":
        path = Path(path)
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        is_new = str(path) == ":memory:" or not path.exists()
        db = await aiosqlite.connect(path)
        db.row_factory = aiosqlite.Row
        if str(path) != ":memory:":
            await db.execute("PRAGMA journal_mode=WAL")
        await db.executescript(SCHEMA)
        await db.commit()
        return cls(db, is_new)

    async def close(self) -> None:
        await self._db.close()

    # --- meta ---------------------------------------------------------------

    async def get_meta(self, key: str) -> str | None:
        async with self._db.execute("SELECT value FROM meta WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
        return row["value"] if row else None

    async def set_meta(self, key: str, value: str) -> None:
        await self._db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))
        await self._db.commit()

    # --- hosts --------------------------------------------------------------

    async def seed_hosts(self, hosts: Iterable[SeedHost]) -> int:
        """Load watchbot.toml's hosts once, into a database that has never been seeded."""
        if await self.get_meta("hosts_seeded"):
            return 0
        rows = [(h.steam_id, h.name) for h in hosts]
        await self._db.executemany("INSERT OR IGNORE INTO hosts (steam_id, name) VALUES (?, ?)", rows)
        await self._db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('hosts_seeded', '1')")
        await self._db.commit()
        return len(rows)

    async def host_ids(self) -> set[str]:
        async with self._db.execute("SELECT steam_id FROM hosts") as cur:
            return {row["steam_id"] async for row in cur}

    async def list_hosts(self) -> list[tuple[str, str]]:
        async with self._db.execute("SELECT steam_id, name FROM hosts ORDER BY name COLLATE NOCASE") as cur:
            return [(row["steam_id"], row["name"]) async for row in cur]

    async def add_host(self, steam_id: str, name: str) -> bool:
        """Add or rename a host. Returns True if the host is new."""
        existed = steam_id in await self.host_ids()
        await self._db.execute("INSERT OR REPLACE INTO hosts (steam_id, name) VALUES (?, ?)", (steam_id, name))
        await self._db.commit()
        return not existed

    async def remove_host(self, steam_id: str) -> bool:
        cur = await self._db.execute("DELETE FROM hosts WHERE steam_id = ?", (steam_id,))
        await self._db.commit()
        return cur.rowcount > 0

    # --- guild settings -----------------------------------------------------

    @staticmethod
    def _settings(row) -> GuildSettings:
        return GuildSettings(row["guild_id"], row["channel_id"], row["role_id"],
                             bool(row["threads"]), bool(row["restart_notice"]))

    async def get_settings(self, guild_id: int) -> GuildSettings | None:
        async with self._db.execute("SELECT * FROM guild_settings WHERE guild_id = ?", (guild_id,)) as cur:
            row = await cur.fetchone()
        return self._settings(row) if row else None

    async def all_settings(self) -> list[GuildSettings]:
        async with self._db.execute("SELECT * FROM guild_settings ORDER BY guild_id") as cur:
            return [self._settings(row) async for row in cur]

    async def save_settings(self, s: GuildSettings) -> None:
        await self._db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, channel_id, role_id, threads, restart_notice) "
            "VALUES (?, ?, ?, ?, ?)",
            (s.guild_id, s.channel_id, s.role_id, int(s.threads), int(s.restart_notice)),
        )
        await self._db.commit()

    async def forget_guild(self, guild_id: int) -> None:
        await self._db.execute("DELETE FROM guild_settings WHERE guild_id = ?", (guild_id,))
        await self._db.execute("DELETE FROM cards WHERE guild_id = ?", (guild_id,))
        await self._db.commit()

    # --- cards --------------------------------------------------------------

    @staticmethod
    def _card(row) -> Card:
        return Card(row["session_id"], row["guild_id"], row["channel_id"], row["message_id"],
                    row["thread_id"], row["round"])

    async def get_card(self, session_id: str, guild_id: int) -> Card | None:
        async with self._db.execute(
            "SELECT * FROM cards WHERE session_id = ? AND guild_id = ?", (session_id, guild_id)
        ) as cur:
            row = await cur.fetchone()
        return self._card(row) if row else None

    async def cards_for_session(self, session_id: str) -> list[Card]:
        async with self._db.execute("SELECT * FROM cards WHERE session_id = ?", (session_id,)) as cur:
            return [self._card(row) async for row in cur]

    async def all_cards(self) -> list[Card]:
        async with self._db.execute("SELECT * FROM cards") as cur:
            return [self._card(row) async for row in cur]

    async def save_card(self, card: Card) -> None:
        await self._db.execute(
            "INSERT OR REPLACE INTO cards (session_id, guild_id, channel_id, message_id, thread_id, round) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (card.session_id, card.guild_id, card.channel_id, card.message_id, card.thread_id, card.round),
        )
        await self._db.commit()

    async def move_cards(self, old_id: str, new_id: str) -> int:
        """Re-key every card of a session that came back under a new ID. Returns how many moved."""
        await self._db.execute("DELETE FROM cards WHERE session_id = ? AND guild_id IN "
                               "(SELECT guild_id FROM cards WHERE session_id = ?)", (new_id, old_id))
        cursor = await self._db.execute("UPDATE cards SET session_id = ? WHERE session_id = ?", (new_id, old_id))
        await self._db.commit()
        return cursor.rowcount

    async def delete_card(self, session_id: str, guild_id: int) -> None:
        await self._db.execute("DELETE FROM cards WHERE session_id = ? AND guild_id = ?", (session_id, guild_id))
        await self._db.commit()

    # --- round records (who played each live game, kept across restarts) ------

    async def load_round_records(self) -> dict[str, dict]:
        async with self._db.execute("SELECT session_id, data FROM round_records") as cur:
            rows = {row["session_id"]: row["data"] async for row in cur}
        self._saved_records = dict(rows)
        return {sid: json.loads(data) for sid, data in rows.items()}

    async def sync_round_records(self, records: dict[str, dict]) -> None:
        """Make the table hold exactly these records, writing only the ones that changed."""
        if self._saved_records is None:
            await self.load_round_records()
        saved = self._saved_records
        encoded = {sid: json.dumps(data, separators=(",", ":"), sort_keys=True) for sid, data in records.items()}
        changed = [(sid, data) for sid, data in encoded.items() if saved.get(sid) != data]
        gone = [(sid,) for sid in saved if sid not in encoded]
        if not changed and not gone:
            return
        await self._db.executemany("INSERT OR REPLACE INTO round_records (session_id, data) VALUES (?, ?)", changed)
        await self._db.executemany("DELETE FROM round_records WHERE session_id = ?", gone)
        await self._db.commit()
        self._saved_records = encoded
