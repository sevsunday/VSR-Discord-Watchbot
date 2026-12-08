#!/usr/bin/env bash
# Update WatchBot to the latest code on main and restart it.
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"
export PATH="$HOME/.local/bin:$PATH"

echo "==> Pulling latest code"
git pull --ff-only

echo "==> Syncing dependencies"
uv sync --frozen --no-dev

if systemctl list-unit-files watchbot.service >/dev/null 2>&1 && systemctl is-enabled watchbot >/dev/null 2>&1; then
  echo "==> Restarting service"
  sudo systemctl restart watchbot
  sleep 3
  systemctl --no-pager --lines=5 status watchbot || true
else
  echo "==> No watchbot service installed. Start the bot with: .venv/bin/python -m watchbot"
fi
