"""A small status page: GET /health returns JSON, with HTTP 503 when the bot is unhealthy."""

from __future__ import annotations

import logging
from typing import Any, Callable

from aiohttp import web

log = logging.getLogger(__name__)

StatusFn = Callable[[], dict[str, Any]]


def make_app(status: StatusFn) -> web.Application:
    async def health(_request: web.Request) -> web.Response:
        body = status()
        return web.json_response(body, status=200 if body.get("ok") else 503)

    app = web.Application()
    app.router.add_get("/health", health)
    app.router.add_get("/", health)
    return app


async def start(status: StatusFn, port: int) -> web.AppRunner | None:
    runner = web.AppRunner(make_app(status), access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "0.0.0.0", port).start()
    except OSError as exc:
        log.warning("Health page disabled, could not listen on port %s: %s", port, exc)
        await runner.cleanup()
        return None
    log.info("Health page on http://localhost:%s/health", port)
    return runner
