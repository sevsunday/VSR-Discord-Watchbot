#!/usr/bin/env bash
# Install WatchBot on a Linux box.
#
#   ./install.sh            install uv, Python 3.12 and the locked dependencies
#   ./install.sh --service  also install and start the systemd service (uses sudo once)
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"
APP_DIR="$(pwd)"

if ! command -v uv >/dev/null 2>&1; then
  echo "==> Installing uv (Python package manager) for $(whoami)"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

echo "==> Installing Python 3.12 and dependencies into .venv"
uv sync --frozen --no-dev

mkdir -p data/logs data/backups

if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  echo "==> Created .env. Open it and set DISCORD_TOKEN before starting the bot."
fi

if [ "${1:-}" = "--service" ]; then
  if ! grep -Eq '^DISCORD_TOKEN=.+' .env; then
    echo "!! DISCORD_TOKEN is empty in .env. Set it, then run ./install.sh --service again." >&2
    exit 1
  fi
  echo "==> Installing systemd service (sudo needed)"
  sed -e "s|__USER__|$(whoami)|g" -e "s|__DIR__|$APP_DIR|g" watchbot.service \
    | sudo tee /etc/systemd/system/watchbot.service >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable --now watchbot
  echo "==> WatchBot is running. Follow the logs with: journalctl -u watchbot -f"
else
  echo
  echo "Done. Next steps:"
  echo "  1. Put the bot token in .env (DISCORD_TOKEN=...)"
  echo "  2. Try it in the foreground:   .venv/bin/python -m watchbot"
  echo "  3. Run it as a service:        ./install.sh --service"
fi
