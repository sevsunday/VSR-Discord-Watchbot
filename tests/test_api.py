from watchbot import api
from tests.fixtures import ALICE, SEV, gog_player, make_response, make_session, steam_player


def test_join_args_match_game_watch_site_encoding():
    session = {"Name": "vsr", "Game": {"Mod": "1325933293"}, "Address": {"NAT": "abc"}}
    plain = "N,3,vsr,10,1325933293,abc,0,"
    assert api.join_args(session) == plain.encode().hex()
    assert api.steam_join_url(session).endswith(plain.encode().hex())
    assert api.web_join_url(session).startswith("https://battlezonescrapfield.github.io/BZCC-Website/?join=")


def test_join_args_with_extra_mods_and_html_in_name():
    session = {"Name": "<b>big</b>   game", "Game": {"Mod": "1", "Mods": ["2", "3"]}, "Address": {}}
    plain = "N,17,big game,5,1;2;3,,0,"
    assert bytes.fromhex(api.join_args(session)).decode() == plain


def test_player_key_prefers_steam_then_gog_then_name():
    assert api.player_key(SEV) == "S76561199653748651"
    assert api.player_key(gog_player("g", "999", 2)) == "G999"
    assert api.player_key({"Name": "bot"}) == "name:bot"


def test_display_name_uses_steam_nickname_from_cache():
    renamed = steam_player("Alice", "76561190000000001", 2, nickname="AliceSteam")
    response = make_response(make_session([renamed]))
    assert api.player_display_name(renamed, response) == "AliceSteam"


def test_gog_profile_comes_from_cache():
    gog = gog_player("mueller43", "582", 2)
    response = make_response(make_session([gog]), gog={"582": {"Username": "M", "ProfileUrl": "https://gog/u/M"}})
    assert api.player_label(gog, response) == ("M", "https://gog/u/M")


def test_markdown_is_escaped_in_labels():
    assert api.format_label(("xX_A_Xx", "http://p")) == "[xX\\_A\\_Xx](http://p)"
    assert api.format_label(("a*b", "http://p"), linked=False) == "a\\*b"


def test_roster_diff_keeps_api_order():
    before = api.build_roster(make_session([SEV, ALICE]), None)
    after = api.build_roster(make_session([SEV]), None)
    assert api.diff_rosters(before, after) == ([], ["S76561190000000001"])


def test_session_field_helpers():
    session = make_session([SEV, ALICE], state="InGame", seconds=125, locked=True)
    assert api.host_steam_id(session) == "76561199653748651"
    assert api.player_count(session) == 2
    assert api.max_players(session) == 10
    assert api.game_mode(session) == "STRAT"
    assert api.minutes(session) == 2
    assert api.is_locked(session)
    assert api.map_file(session) == "vsreuropa"
    assert api.map_name(session) == "Europa"
    assert api.mod_info(session, make_response()["Mods"]) == ("VSR", "https://example.test/vsr")


def test_empty_session_is_safe():
    session = {"ID": "x"}
    assert api.host_name(session, None) == "Unknown"
    assert api.max_players(session) == 0
    assert api.map_file(session) == "unknown"
