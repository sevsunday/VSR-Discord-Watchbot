"""Entry point: python -m watchbot"""

from __future__ import annotations

import sys

from watchbot.config import ConfigError, load_settings


def main() -> int:
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    from watchbot.logs import setup_logging
    from watchbot.bot import run

    setup_logging(settings.log_dir)
    run(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
