# Running WatchBot with Docker (optional)

> **Informational only.** WatchBot's supported setups are plain Python under systemd (see the [operator guide](OPERATOR_GUIDE.md)) and a Render background worker. This repo ships no Dockerfile or compose file, and Docker isn't tested in CI. This guide is a convenience for anyone who prefers containers.

## What you need

- Docker Engine 24 or newer, with the Compose plugin (`docker compose version` should work).
- A clone of this repo.
- A Discord bot token. See the [operator guide](OPERATOR_GUIDE.md) for creating the application.

## 1. Create a `Dockerfile`

Put this in the repo root:

```dockerfile
FROM python:3.12-slim

# uv installs the exact versions pinned in uv.lock
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN uv sync --frozen --no-dev

ENV DB_PATH=/app/data/watchbot.db \
    PORT=8080 \
    PYTHONUNBUFFERED=1

# Run as a non-root user
RUN useradd --create-home watchbot && mkdir -p /app/data && chown -R watchbot /app/data
USER watchbot

EXPOSE 8080
CMD ["uv", "run", "--no-sync", "python", "-m", "watchbot"]
```

Add a `.dockerignore` next to it, so your token and local data never end up inside the image:

```
.env
data/
.venv/
.git/
```

## 2. Create a `docker-compose.yml`

```yaml
services:
  watchbot:
    build: .
    container_name: watchbot
    restart: unless-stopped
    env_file: .env
    volumes:
      - ./data:/app/data        # SQLite database, backups and logs survive rebuilds
    ports:
      - "127.0.0.1:8080:8080"   # /health, reachable from this machine only
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8080/health')"]
      interval: 60s
      timeout: 5s
      retries: 3
```

## 3. Add your settings

Copy the example environment file and fill in the token:

```bash
cp .env.example .env
# edit .env and set DISCORD_TOKEN=...
mkdir -p data
```

`.env` is gitignored. Never commit it.

> **Linux permissions:** the container runs as a non-root user. If it can't write to `./data`, run `sudo chown -R 1000:1000 data` on the host.

## 4. Start it

```bash
docker compose up -d --build
docker compose logs -f watchbot     # watch it connect, then Ctrl+C
curl http://127.0.0.1:8080/health   # should report connected
```

`restart: unless-stopped` brings the bot back after a crash or reboot, as long as Docker starts on boot (`sudo systemctl enable docker`).

## Everyday tasks

| Task | Command |
| --- | --- |
| Update to the latest code | `git pull && docker compose up -d --build` |
| Restart | `docker compose restart watchbot` |
| Stop | `docker compose down` |
| View logs | `docker compose logs -f watchbot` |
| Back up the database | `cp data/watchbot.db data/watchbot-$(date +%F).db` |
| Remove old images | `docker image prune -f` |

## Moving between setups

All of WatchBot's state is in `data/watchbot.db`. To move from the systemd setup, from Render, or back:

1. Stop the bot where it runs now.
2. Copy `watchbot.db` into the new setup's data folder.
3. Start the bot in the new place.

**Run only one copy per bot token.** Two running copies would post every game twice.

## Troubleshooting

- **Exits right away:** check `docker compose logs watchbot`. The usual cause is a missing or wrong `DISCORD_TOKEN`.
- **`unable to open database file`:** `./data` isn't writable. See the permissions note in step 3.
- **Healthcheck shows unhealthy:** the bot is up but can't reach Discord or the BZ2 API. The logs say which.
