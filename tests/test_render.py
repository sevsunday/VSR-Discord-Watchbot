from datetime import datetime, timezone

import discord

from watchbot import render
from watchbot.tracker import Snapshot
from tests.fixtures import ALICE, PROFILE, SEV, make_response, make_session, steam_player

NOW = datetime(2026, 12, 8, 2, 52, tzinfo=timezone.utc)


def snap(session):
    response = make_response(session)
    return Snapshot(session=session, response=response, mods=response["Mods"])


def fields(embed):
    return {f.name: f.value for f in embed.fields}


def test_game_card_layout():
    leader = steam_player("Sev", "76561199653748651", 1, leader=True)
    opponent = steam_player("Alice", "76561190000000001", 2, team="2")
    embed = render.game_embed(snap(make_session([leader, opponent], state="InGame", seconds=130)), NOW)
    f = fields(embed)
    assert embed.title == "🟢 vsr"
    assert embed.color.value == render.GREEN
    assert f["Host"] == "`Sev`"
    assert f["Players"] == "`2/10`"
    assert f["Status"] == "`In-Game (2 mins)`"
    assert f["👥 TEAM 1"] == f"C: [Sev]({PROFILE}76561199653748651/) (1/2/3)"
    assert f["👥 TEAM 2"].startswith("[Alice]")
    assert f["Map"].startswith("Europa (vsreuropa)")
    assert f["Game Mod/Version"] == "[VSR](https://example.test/vsr) · 2.0"
    assert embed.thumbnail.url == "https://example.test/europa.png"
    assert embed.footer.text == "GameWatch · ID Rebellion:G1"
    assert embed.timestamp == NOW


def test_lobby_card_is_blue_and_mpi_shows_computer():
    embed = render.game_embed(snap(make_session([SEV], mode="MPI")), NOW)
    assert embed.title.startswith("🔵")
    assert embed.color.value == render.BLUE
    assert fields(embed)["👥 TEAM 2"] == "**Computer**"


def test_footer_session_id_round_trips():
    embed = render.game_embed(snap(make_session([SEV], session_id="B:abc123")), NOW)
    assert render.session_id_from_embed(embed) == "B:abc123"


def test_join_button_then_vsr_links():
    view = render.game_view(make_session([SEV]))
    join, browser, map_details = view.children
    assert join.item.label == "Join Game" and join.item.custom_id == "join:Rebellion:G1"
    assert join.item.style == discord.ButtonStyle.success
    assert (browser.label, browser.url) == ("View in Browser", "https://vsr.bz/gw/")
    assert (map_details.label, map_details.url) == ("Map details", "https://vsr.bz/map/vsreuropa/")


def test_card_has_no_website_join_link():
    embed = render.game_embed(snap(make_session([SEV])), NOW)
    assert embed.url is None
    assert "battlezonescrapfield" not in str(embed.to_dict())


def test_overlong_session_id_drops_the_join_button():
    view = render.game_view(make_session([SEV], session_id="x" * 120))
    assert [type(item).__name__ for item in view.children] == ["Button", "Button"]


def test_ended_card_is_trimmed_and_red():
    embed = render.ended_embed(snap(make_session([SEV, ALICE], seconds=34 * 60)), "Session Ended", NOW)
    assert embed.title == "❌ Session Ended · vsr"
    assert embed.color.value == render.RED
    assert fields(embed) == {"Host": "`Sev`", "Players": "`2/10`", "Result": "`Played 34 mins`"}


def test_mark_existing_embed_ended():
    live = render.game_embed(snap(make_session([SEV], state="InGame")), NOW)
    ended = render.mark_embed_ended(live, "Session Ended")
    assert ended.title == "❌ Session Ended · vsr"
    assert ended.url is None and ended.color.value == render.RED
    assert render.session_id_from_embed(ended) == "Rebellion:G1"


def test_game_up_pings_only_with_a_role():
    s = snap(make_session([SEV]))
    assert render.game_up_content(s, 42) == "🆕 Game Up (Host: Sev) <@&42>"
    assert render.game_up_content(s, None) == "🆕 Game Up (Host: Sev)"


def test_roster_line_in_thread_and_channel():
    s = snap(make_session([SEV, ALICE], name="vsr_fun"))
    changes = [(("Alice", f"{PROFILE}1/"), "joined"), (("Bob", None), "left")]
    assert render.roster_line(s, changes, in_thread=True) == f"**2/10** · [Alice]({PROFILE}1/) joined, Bob left"
    assert render.roster_line(s, changes, in_thread=False) == f"**vsr\\_fun** 2/10 ([Alice]({PROFILE}1/) joined, Bob left)"


def test_overlong_roster_line_falls_back_to_plain_names():
    s = snap(make_session([SEV]))
    changes = [((("N" * 200) + str(i), f"{PROFILE}{i}/"), "joined") for i in range(12)]
    line = render.roster_line(s, changes, in_thread=False)
    assert len(line) <= render.CONTENT_LIMIT
    assert PROFILE not in line


def test_thread_name_fits_discord_limit():
    name = render.thread_name(make_session([SEV], name="y" * 150), 2)
    assert len(name) <= 100 and name.endswith(" · round 2")


def test_games_list_marks_watched_games():
    response = make_response(make_session([SEV], session_id="A"), make_session([ALICE], session_id="B", name="other"))
    embed = render.games_list_embed(response, {"A"})
    assert embed.title == "2 BZ2 games right now"
    assert "**vsr** ⭐" in embed.description and "**other** ·" in embed.description
    assert render.games_list_embed({"Sessions": []}, set()).title == "No BZ2 games right now"
