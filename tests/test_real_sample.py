"""Render every session from a real API response captured by bz2-watchbot."""

import json
from pathlib import Path

from watchbot import render
from watchbot.tracker import Snapshot

SAMPLE = json.loads((Path(__file__).parent / "sample_response.json").read_text(encoding="utf-8"))


def test_every_real_session_renders_within_discord_limits():
    sessions = SAMPLE["Sessions"]
    assert sessions
    for session in sessions:
        snap = Snapshot(session, SAMPLE, SAMPLE.get("Mods") or {})
        embed = render.game_embed(snap)
        assert len(embed) <= 6000
        assert all(0 < len(f.value) <= 1024 for f in embed.fields)
        assert render.session_id_from_embed(embed) == session["ID"]
        assert render.game_view(session).children
        assert render.ended_embed(snap, "Session Ended").title.startswith("❌")
