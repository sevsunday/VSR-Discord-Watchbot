# VSR Discord WatchBot

A Discord bot that watches [Battlezone II: Combat Commander](https://store.steampowered.com/app/624970/Battlezone_Combat_Commander/) multiplayer games and posts live game cards for the BZ2 Vet Strat (VSR) community.

It's the successor to [bz2-watchbot](https://github.com/sevsunday/bz2-watchbot), rebuilt as a real Discord bot with slash commands instead of webhooks. Game data comes from Nielk1's [MultiplayerSessionList API](https://github.com/Nielk1).

## What it does

- Polls the BZCC session list every 30 seconds and posts STRAT games hosted by players on the host list.
- Keeps each game's card up to date, with **Join Game**, **View in Browser** and **Map details** buttons.
- Puts join/leave updates in a thread under each card.
- Turns a card red when its round or session ends, and posts a fresh card for the next round.
- Pings an optional role for new games. People opt in with `/notify`.
- Serves every server it's in from one poll. Each server picks its own channel and ping role with `/watch setup`.
- Survives restarts: it remembers its cards in SQLite and closes any that ended while it was offline.

## Guides

| Guide | For |
| --- | --- |
| [User guide](docs/USER_GUIDE.md) | Everyone: game cards, buttons, threads, `/games`, `/game`, `/map`, `/notify` |
| [Admin guide](docs/ADMIN_GUIDE.md) | Server admins: inviting the bot, permissions, `/watch setup`, ping roles |
| [Operator guide](docs/OPERATOR_GUIDE.md) | The bot owner and box operator: install, Render, hosts, backups, troubleshooting |
| [Docker](docs/DOCKER.md) | Optional and informational: running it in Docker |

## Quick start (Linux)

```bash
git clone https://github.com/sevsunday/VSR-Discord-Watchbot.git
cd VSR-Discord-Watchbot
./install.sh               # uv, Python 3.12 and dependencies
nano .env                  # DISCORD_TOKEN=...
./install.sh --service     # run it under systemd
```

See the [operator guide](docs/OPERATOR_GUIDE.md) for creating the Discord application and the invite link.

## Development

```bash
uv sync           # install with dev dependencies
uv run pytest     # run the tests (no network or Discord needed)
uv run python -m watchbot
```

| Path | What's there |
| --- | --- |
| `watchbot/api.py` | Fetching the session list and reading players, hosts and join links |
| `watchbot/tracker.py` | Turns each poll into events: game started, updated, round ended, roster changed, session ended |
| `watchbot/render.py` | Game cards, buttons and join/leave lines |
| `watchbot/publisher.py` | Posts, edits and ends cards in every configured server |
| `watchbot/store.py` | SQLite: hosts, server settings and live cards |
| `watchbot/recovery.py` | Catching up after a restart, or rebuilding from Discord if the database is lost |
| `watchbot/cogs/` | Slash commands |
| `watchbot/bot.py` | Wires it all together |
| `watchbot.toml` | The host list used to seed a new database |

## License

[MIT](LICENSE)
