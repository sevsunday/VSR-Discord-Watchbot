"""Settings from environment variables (and an optional .env file) plus watchbot.toml."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# Discord buttons can't hold steam:// links, so Join Game opens this page,
# which hands {args} to Steam. Set JOIN_URL_TEMPLATE empty to turn it off.
DEFAULT_JOIN_URL_TEMPLATE = "https://vsr.bz/join/?args={args}"

DEFAULT_API_URL = (
    "https://multiplayersessionlist.iondriver.com/api/1.0/sessions"
    "?game=bigboat:battlezone_combat_commander"
)

# Game rules carried over from bz2-watchbot.
WATCHED_GAME_MODE = "STRAT"
SKIPPED_GAME_NAME = "test"
SESSION_END_GRACE_POLLS = 2


class ConfigError(Exception):
    """Raised when a required setting is missing or invalid."""


@dataclass(frozen=True)
class SeedHost:
    steam_id: str
    name: str


@dataclass(frozen=True)
class Settings:
    token: str
    db_path: Path = Path("data/watchbot.db")
    log_dir: Path = Path("data/logs")
    port: int = 8080
    check_interval: int = 30
    api_url: str = DEFAULT_API_URL
    config_path: Path = Path("watchbot.toml")
    dev_guild_id: int | None = None
    join_url_template: str | None = DEFAULT_JOIN_URL_TEMPLATE
    seed_hosts: tuple[SeedHost, ...] = field(default_factory=tuple)


def load_dotenv(path: Path = Path(".env")) -> None:
    """Load KEY=VALUE lines from .env without overriding variables already set."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def load_seed_hosts(path: Path) -> tuple[SeedHost, ...]:
    """Read the [[hosts]] list from watchbot.toml. A missing file means no seed hosts."""
    if not path.is_file():
        return ()
    with path.open("rb") as f:
        data = tomllib.load(f)
    hosts = []
    for entry in data.get("hosts", []):
        steam_id = str(entry.get("steam_id", "")).strip()
        if not (steam_id.isdigit() and len(steam_id) == 17):
            raise ConfigError(f"{path}: invalid steam_id {steam_id!r} in [[hosts]]")
        hosts.append(SeedHost(steam_id=steam_id, name=str(entry.get("name") or steam_id)))
    return tuple(hosts)


def _int(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, got {value!r}") from exc


def load_settings() -> Settings:
    load_dotenv()
    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise ConfigError("DISCORD_TOKEN is not set. Put it in .env or the environment.")

    config_path = Path(os.environ.get("WATCHBOT_CONFIG", "watchbot.toml"))
    dev_guild = os.environ.get("DEV_GUILD_ID", "").strip()
    interval = _int("CHECK_INTERVAL", 30)
    if interval < 10:
        raise ConfigError("CHECK_INTERVAL must be at least 10 seconds")

    join_template = os.environ.get("JOIN_URL_TEMPLATE", DEFAULT_JOIN_URL_TEMPLATE).strip() or None
    if join_template and (not join_template.startswith("https://") or "{args}" not in join_template):
        raise ConfigError("JOIN_URL_TEMPLATE must start with https:// and contain {args}")

    return Settings(
        token=token,
        db_path=Path(os.environ.get("DB_PATH", "data/watchbot.db")),
        log_dir=Path(os.environ.get("LOG_DIR", "data/logs")),
        port=_int("PORT", 8080),
        check_interval=interval,
        api_url=os.environ.get("API_URL", DEFAULT_API_URL),
        config_path=config_path,
        dev_guild_id=int(dev_guild) if dev_guild.isdigit() else None,
        join_url_template=join_template,
        seed_hosts=load_seed_hosts(config_path),
    )
