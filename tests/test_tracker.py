from watchbot import tracker as t
from tests.fixtures import (ALICE, BOB, CAROL, DAVE, HOSTS, SEV, XOHM, make_response, make_session,
                            steam_player)


def kinds(events):
    return [type(e).__name__ for e in events]


def changes(events):
    out = []
    for e in events:
        if isinstance(e, t.RosterChanged):
            out.append([(label[0], action) for label, action in e.changes])
    return out


def poll(tr, *sessions):
    return tr.update(make_response(*sessions), HOSTS)


def test_new_watched_game_starts():
    tr = t.Tracker()
    assert kinds(poll(tr, make_session([SEV]))) == ["GameStarted"]
    assert kinds(poll(tr, make_session([SEV]))) == ["GameUpdated"]


def test_unlisted_host_is_ignored():
    assert poll(t.Tracker(), make_session([ALICE, SEV])) == []


def test_non_strat_and_test_games_are_ignored():
    tr = t.Tracker()
    assert poll(tr, make_session([SEV], mode="MPI")) == []
    assert poll(tr, make_session([SEV], name=" Test ")) == []


def test_single_join():
    tr = t.Tracker()
    poll(tr, make_session([SEV]))
    assert changes(poll(tr, make_session([SEV, ALICE]))) == [[("Alice", "joined")]]


def test_swap_reports_join_then_leave():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE]))
    assert changes(poll(tr, make_session([SEV, BOB]))) == [[("Bob", "joined"), ("Alice", "left")]]


def test_multiple_joins_in_api_order():
    tr = t.Tracker()
    poll(tr, make_session([SEV]))
    events = poll(tr, make_session([SEV, ALICE, BOB, CAROL]))
    assert changes(events) == [[("Alice", "joined"), ("Bob", "joined"), ("Carol", "joined")]]


def test_duplicate_names_tracked_by_steam_id():
    first = steam_player("Player", "76561190000000011", 2)
    second = steam_player("Player", "76561190000000012", 3)
    tr = t.Tracker()
    poll(tr, make_session([SEV, first]))
    (change,) = poll(tr, make_session([SEV, first, second]))[1:]
    assert change.changes == [(("Player", "https://steamcommunity.com/profiles/76561190000000012/"), "joined")]


def test_count_ahead_of_player_list_waits_for_roster():
    tr = t.Tracker()
    poll(tr, make_session([SEV]))
    assert changes(poll(tr, make_session([SEV], count=2))) == []
    assert changes(poll(tr, make_session([SEV, ALICE], count=2))) == [[("Alice", "joined")]]


def test_filtered_session_keeps_baseline_fresh():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE]))
    assert poll(tr, make_session([SEV, BOB], mode="MPI")) == []
    assert poll(tr, make_session([SEV, BOB, CAROL], mode="MPI")) == []
    assert changes(poll(tr, make_session([SEV, BOB, CAROL, DAVE]))) == [[("Dave", "joined")]]


def test_leave_uses_name_from_previous_poll():
    renamed = steam_player("Alice", "76561190000000001", 2, nickname="AliceSteam")
    tr = t.Tracker()
    poll(tr, make_session([SEV, renamed]))
    assert changes(poll(tr, make_session([SEV]))) == [[("AliceSteam", "left")]]


def test_two_games_tracked_separately():
    tr = t.Tracker()
    g1 = lambda p: make_session(p, session_id="G1", name="vsr")
    g2 = lambda p: make_session(p, session_id="G2", name="vsr 2")
    poll(tr, g1([SEV]), g2([XOHM]))
    events = [e for e in poll(tr, g1([SEV, ALICE]), g2([XOHM, BOB])) if isinstance(e, t.RosterChanged)]
    assert [(e.snapshot.session_id, e.changes[0][0][0]) for e in events] == [("G1", "Alice"), ("G2", "Bob")]


def test_one_missed_poll_keeps_session():
    tr = t.Tracker()
    poll(tr, make_session([SEV]))
    assert poll(tr) == []
    assert kinds(poll(tr, make_session([SEV]))) == ["GameUpdated"]


def test_two_missed_polls_end_session_with_last_view():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE]))
    poll(tr)
    (ended,) = poll(tr)
    assert isinstance(ended, t.SessionEnded)
    assert ended.snapshot.session["Players"] == [SEV, ALICE]
    assert "Rebellion:G1" not in tr.active_ids


def test_ingame_to_pregame_ends_round_and_starts_new_one():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE], state="InGame", seconds=600))
    events = poll(tr, make_session([SEV, ALICE], state="PreGame"))
    assert kinds(events) == ["RoundEnded", "RoundStarted"]
    assert events[0].snapshot.session["Time"]["Seconds"] == 600


def test_mods_are_remembered_across_polls():
    tr = t.Tracker()
    poll(tr, make_session([SEV]))
    response = make_response(make_session([SEV]))
    response["Mods"] = {}
    (updated,) = tr.update(response, HOSTS)
    assert "1325933293" in updated.snapshot.mods


def names(record):
    return {seen.label[0]: key in record.present for key, seen in record.players.items()}


def test_record_keeps_players_who_left_and_the_peak():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE], state="InGame"))
    poll(tr, make_session([SEV, ALICE, BOB], state="InGame"))
    poll(tr, make_session([SEV], state="InGame"))
    poll(tr)
    (ended,) = poll(tr)
    assert isinstance(ended, t.SessionEnded)
    assert names(ended.record) == {"Sev": True, "Alice": False, "Bob": False}
    assert ended.record.peak == 3


def test_record_keeps_last_seen_stats_and_team():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE], state="InGame"))
    moved = {**ALICE, "Team": {"ID": "2"}, "Stats": {"Kills": 9, "Deaths": 0, "Score": 50}}
    poll(tr, make_session([SEV, moved], state="InGame"))
    poll(tr, make_session([SEV], state="InGame"))
    record = tr.records()["Rebellion:G1"]
    alice = record.players["S76561190000000001"].player
    assert alice["Team"]["ID"] == "2" and alice["Stats"]["Kills"] == 9


def test_lobby_polls_are_not_recorded():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE]))
    poll(tr, make_session([SEV, BOB]))
    assert tr.records() == {}
    poll(tr)
    (ended,) = poll(tr)
    assert ended.record.players == {}


def test_new_round_gets_a_fresh_record():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE], state="InGame"))
    poll(tr, make_session([SEV, ALICE, BOB], state="InGame"))
    events = poll(tr, make_session([SEV], state="PreGame"))
    assert kinds(events) == ["RoundEnded", "RoundStarted", "RosterChanged"]
    round_ended = events[0]
    assert set(names(round_ended.record)) == {"Sev", "Alice", "Bob"}
    assert round_ended.record.peak == 3
    poll(tr, make_session([SEV, CAROL], state="InGame"))
    assert set(names(tr.records()["Rebellion:G1"])) == {"Sev", "Carol"}


def test_record_survives_json_round_trip():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE], state="InGame"))
    poll(tr, make_session([SEV], state="InGame"))
    record = tr.records()["Rebellion:G1"]
    assert t.RoundRecord.from_json(record.to_json()) == record


def test_restored_record_used_while_game_still_running():
    before = t.Tracker()
    poll(before, make_session([SEV, ALICE, BOB], state="InGame"))
    poll(before, make_session([SEV], state="InGame"))
    saved = {sid: t.RoundRecord.from_json(r.to_json()) for sid, r in before.records().items()}

    after = t.Tracker()
    after.restore(saved)
    poll(after, make_session([SEV, CAROL], state="InGame"))
    record = after.records()["Rebellion:G1"]
    assert names(record) == {"Sev": True, "Alice": False, "Bob": False, "Carol": True}
    assert record.peak == 3


def test_restored_record_dropped_when_game_is_back_in_lobby():
    before = t.Tracker()
    poll(before, make_session([SEV, ALICE], state="InGame"))
    after = t.Tracker()
    after.restore(before.records())
    poll(after, make_session([SEV]))
    assert after.records() == {}
    # The restore only applies to the first poll.
    poll(after, make_session([SEV], state="InGame"))
    assert names(after.records()["Rebellion:G1"]) == {"Sev": True}


def test_session_watched_again_after_host_list_change():
    tr = t.Tracker()
    assert tr.update(make_response(make_session([ALICE])), set()) == []
    assert kinds(tr.update(make_response(make_session([ALICE])), {"76561190000000001"})) == ["GameStarted"]


# --- re-listed lobbies -------------------------------------------------------

def test_relisted_game_takes_over_the_old_session():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE], session_id="Rebellion:OLD"))
    events = poll(tr, make_session([SEV, ALICE, BOB], session_id="Rebellion:NEW", name="Host Sev"))
    assert kinds(events) == ["SessionRelisted", "GameUpdated", "RosterChanged"]
    assert events[0].old_id == "Rebellion:OLD" and events[0].snapshot.session_id == "Rebellion:NEW"
    assert changes(events) == [[("Bob", "joined")]]
    assert tr.active_ids == {"Rebellion:NEW"}
    assert kinds(poll(tr, make_session([SEV, ALICE, BOB], session_id="Rebellion:NEW"))) == ["GameUpdated"]


def test_relist_after_one_missed_poll():
    tr = t.Tracker()
    poll(tr, make_session([SEV], session_id="Rebellion:OLD"))
    assert poll(tr) == []
    assert kinds(poll(tr, make_session([SEV], session_id="Rebellion:NEW"))) == ["SessionRelisted", "GameUpdated"]


def test_relist_keeps_the_round_record():
    tr = t.Tracker()
    poll(tr, make_session([SEV, ALICE], session_id="Rebellion:OLD", state="InGame"))
    poll(tr, make_session([SEV], session_id="Rebellion:NEW", state="InGame"))
    assert list(tr.records()) == ["Rebellion:NEW"]
    assert len(tr.records()["Rebellion:NEW"].players) == 2


def test_second_listing_while_the_first_is_up_is_its_own_game():
    tr = t.Tracker()
    poll(tr, make_session([SEV], session_id="Rebellion:OLD"))
    events = poll(tr, make_session([SEV], session_id="Rebellion:OLD"), make_session([SEV], session_id="Rebellion:NEW"))
    assert kinds(events) == ["GameUpdated", "GameStarted"]


def test_other_hosts_game_does_not_take_over():
    tr = t.Tracker()
    poll(tr, make_session([SEV], session_id="Rebellion:OLD"))
    assert kinds(poll(tr, make_session([XOHM], session_id="Rebellion:NEW"))) == ["GameStarted"]
    assert kinds(poll(tr, make_session([XOHM], session_id="Rebellion:NEW"))) == ["SessionEnded", "GameUpdated"]
