"""Builders for fake session API data, ported from bz2-watchbot's tests."""

PROFILE = "https://steamcommunity.com/profiles/"


def steam_player(name, steam_id, slot, nickname=None, team="1", leader=False):
    return {
        "Name": name,
        "Type": "Player",
        "Team": {"ID": team, "SubTeam": {"ID": str(slot)}, "Leader": leader},
        "IDs": {"Slot": {"ID": slot}, "BZRNet": {"ID": f"S{steam_id}"}, "Steam": {"Raw": steam_id, "ID": steam_id}},
        "Stats": {"Kills": 1, "Deaths": 2, "Score": 3},
        "_nickname": nickname or name,
    }


def gog_player(name, gog_id, slot):
    return {
        "Name": name,
        "Type": "Player",
        "Team": {"ID": "1", "SubTeam": {"ID": str(slot)}},
        "IDs": {"Slot": {"ID": slot}, "BZRNet": {"ID": "G123"}, "Gog": {"Raw": "123", "ID": gog_id}},
    }


SEV = steam_player("Sev", "76561199653748651", 1)
XOHM = steam_player("Xohm", "76561198846500539", 1)
ALICE = steam_player("Alice", "76561190000000001", 2)
BOB = steam_player("Bob", "76561190000000002", 3)
CAROL = steam_player("Carol", "76561190000000003", 4)
DAVE = steam_player("Dave", "76561190000000004", 5)

HOSTS = {"76561199653748651", "76561198846500539"}  # Sev, Xohm


def make_session(players, session_id="Rebellion:G1", name="vsr", mode="STRAT", state="PreGame",
                 count=None, seconds=0, locked=False):
    return {
        "ID": session_id,
        "Name": name,
        "PlayerTypes": [{"Types": ["Player"], "Max": 10}],
        "PlayerCount": {"Player": len(players) if count is None else count},
        "Level": {"MapFile": "vsreuropa25.bzn", "GameMode": {"ID": mode}, "Name": "VSR: Europa",
                  "Image": "https://example.test/europa.png"},
        "Status": {"State": state, "IsLocked": locked},
        "Players": players,
        "Address": {"NAT": "abc", "NAT_TYPE": "FULL CONE"},
        "Game": {"Mod": "1325933293", "Version": "2.0"},
        "Time": {"Seconds": seconds},
    }


def make_response(*sessions, gog=None):
    steam = {}
    for session in sessions:
        for player in session["Players"]:
            steam_id = player["IDs"].get("Steam", {}).get("ID")
            if steam_id:
                steam[steam_id] = {"Nickname": player["_nickname"],
                                   "ProfileUrl": f"https://steamcommunity.com/id/vanity{steam_id}/"}
    return {
        "Sessions": list(sessions),
        "Mods": {"0": {"Name": "Stock"}, "1325933293": {"Name": "VSR", "Url": "https://example.test/vsr"}},
        "DataCache": {"Players": {"IDs": {"Steam": steam, "Gog": gog or {}}}},
    }


def link(name, steam_id):
    return f"[{name}]({PROFILE}{steam_id}/)"
