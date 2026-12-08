from aiohttp.test_utils import TestClient, TestServer

from watchbot.web import make_app


async def fetch(status):
    async with TestClient(TestServer(make_app(lambda: status))) as client:
        response = await client.get("/health")
        return response.status, await response.json()


async def test_healthy_returns_200():
    assert await fetch({"ok": True, "games": 2}) == (200, {"ok": True, "games": 2})


async def test_unhealthy_returns_503():
    status, body = await fetch({"ok": False, "reason": "not connected"})
    assert status == 503 and body["reason"] == "not connected"
