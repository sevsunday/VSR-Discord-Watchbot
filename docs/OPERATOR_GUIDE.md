# WatchBot operator guide

For the bot owner and whoever runs the machine it lives on. It covers creating the Discord application, installing on a Linux box, the Render fallback, managing hosts, and day-to-day upkeep.

## 1. Create the Discord application

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**. Name it `WatchBot`.
2. On **General Information**, upload the avatar and copy the **Application ID**.
3. On **Bot**:
   - Click **Reset Token** and copy the token. It's shown once. Treat it like a password.
   - Leave **Public Bot** on, so the server admins can use the invite link.
   - Leave every **Privileged Gateway Intent** off. WatchBot doesn't need them.
4. Build the invite link with your Application ID:

   ```
   https://discord.com/oauth2/authorize?client_id=<APP_ID>&scope=bot+applications.commands&permissions=309506165760
   ```

   Send it to server admins along with the [admin guide](ADMIN_GUIDE.md).

The "bot owner only" commands (`/watch hosts`, `/watch status`) check who owns this application, so there's no ID to configure.

## 2. Make a test server

Create a private Discord server, invite the bot with the link above, and run `/watch setup` there. Put the server's ID in `.env` as `DEV_GUILD_ID` (turn on Developer Mode, right-click the server, **Copy Server ID**). Slash commands then appear there instantly instead of taking up to an hour.

The `/watch` commands need **Manage Server**, so the test server is also a handy place to run `/watch hosts` if you aren't an admin in the other servers.

## 3. Install on the Linux box

Needs: a Linux machine with systemd, `git` and `curl`. No Docker, and no system Python changes: `uv` fetches Python 3.12 for this project only.

```bash
git clone https://github.com/sevsunday/VSR-Discord-Watchbot.git
cd VSR-Discord-Watchbot
./install.sh                 # installs uv, Python 3.12 and the locked dependencies, creates .env
nano .env                    # set DISCORD_TOKEN=...
.venv/bin/python -m watchbot # optional: try it in the foreground, Ctrl+C to stop
./install.sh --service       # install and start the systemd service (asks for sudo once)
```

Check it:

```bash
systemctl status watchbot
journalctl -u watchbot -f
curl http://localhost:8080/health
```

`/health` returns `"ok": true` once the bot is connected and polling.

### Nightly backup

Add this with `crontab -e` (adjust the path). It copies the database to `data/backups/` and keeps the last 7 days.

```
0 4 * * * cd /home/<user>/VSR-Discord-Watchbot && .venv/bin/python -m watchbot.backup >/dev/null
```

### Updating

```bash
./deploy.sh
```

It pulls the latest `main`, syncs dependencies and restarts the service.

### What to ask the box operator

1. Clone the repo, run `./install.sh`, and put the token in `.env`.
2. Run `./install.sh --service`.
3. At cutover, stop the old bz2-watchbot.

## 4. Fallback: Render

Use this if the box isn't available. It's a paid **background worker** ($7/month) with a **1 GB disk** ($0.25/month), defined in `render.yaml`. Render's free plan doesn't fit: it sleeps after 15 idle minutes and has no disk.

1. In Render, click **New > Blueprint** and pick this repository.
2. Paste `DISCORD_TOKEN` when asked. Everything else comes from `render.yaml`.
3. Deploy. Logs are on the service's **Logs** tab.

Render redeploys automatically when `main` changes.

## 5. Moving between the box and Render

All state is in one SQLite file.

1. Stop the bot where it runs now (`sudo systemctl stop watchbot`, or suspend the Render service).
2. Copy `data/watchbot.db` to the new place. On Render it lives at `/var/data/watchbot.db`. Use the service's **Shell** tab, or skip this step.
3. Start the bot in the new place.

If you skip copying the database, the bot rebuilds each server's feed channel, ping role and live cards from its own recent posts. It re-seeds hosts from `watchbot.toml`. Any hosts added later with `/watch hosts add` would need adding again.

**Never run two copies with the same token.** Every game would be posted twice.

## 6. Managing hosts

There's one host list for every server, stored in the database.

| Command | What it does |
| --- | --- |
| `/watch hosts add steam:<id or profile link> name:<name>` | Watch a host, or rename one. |
| `/watch hosts remove steam:<pick from list>` | Stop watching a host. |
| `/watch hosts list` | Show every host with a link to their Steam profile. |
| `/watch status` | Health, uptime, last poll, watched games, servers set up and host count. |

`steam` takes a 17-digit Steam ID or a `steamcommunity.com/profiles/...` link. A custom `steamcommunity.com/id/...` link doesn't contain the ID. Look it up on [steamid.io](https://steamid.io) first.

`watchbot.toml` only seeds the list the first time the bot starts with an empty database. Editing it later changes nothing unless the database is new.

## 7. Settings reference

Set these in `.env` on the box, or as environment variables on Render.

| Variable | Default | What it does |
| --- | --- | --- |
| `DISCORD_TOKEN` | required | The bot token. |
| `DB_PATH` | `data/watchbot.db` | Where the database lives. |
| `LOG_DIR` | `data/logs` | Rotating log files (5 x 1 MB). |
| `PORT` | `8080` | Port for `/health`. |
| `CHECK_INTERVAL` | `30` | Seconds between polls. At least 10. |
| `WATCHBOT_CONFIG` | `watchbot.toml` | The seed host file. |
| `DEV_GUILD_ID` | none | Test server where commands appear instantly. |
| `API_URL` | the BZCC session list | Only change this for testing. |
| `JOIN_URL_TEMPLATE` | `https://vsr.bz/join/?args={args}` | The page Join Game opens. It must start with `https://` and contain `{args}`, which the bot replaces with the game's hex join code. Set it empty and Join Game sends a private copy-paste Steam command instead. |

Game rules are fixed in code, the same as bz2-watchbot: STRAT games only, listed hosts only, games named `test` skipped, and a session ends after 2 missed polls.

## 8. Cutover from bz2-watchbot

1. Run the new bot in the test server for a few days next to the old one.
2. Install it on the box (or Render).
3. Send each server admin the invite link and the [admin guide](ADMIN_GUIDE.md). They run `/watch setup`.
4. When both servers show cards correctly, stop bz2-watchbot and have the admins delete its webhooks.
5. Archive the bz2-watchbot repository.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `Configuration error: DISCORD_TOKEN is not set` | Put the token in `.env`. |
| `Discord rejected DISCORD_TOKEN` | Reset the token in the Developer Portal and update `.env`. |
| `/health` says `"connected": false` | The bot can't reach Discord. Check the box's internet connection and the logs. |
| `last_poll_ok` is false | The BZCC session list didn't answer. It retries every poll. |
| Commands missing in a server | Global commands can take up to an hour to appear after the first start. |
| `Health page disabled, could not listen on port 8080` | Something else uses that port. Set `PORT` in `.env`. |

Logs live in `journalctl -u watchbot` and in `data/logs/watchbot.log`.

## Running with Docker

Not part of the supported setup, but see [DOCKER.md](DOCKER.md) if you prefer containers.
