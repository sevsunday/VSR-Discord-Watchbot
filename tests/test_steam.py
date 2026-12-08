import pytest

from watchbot.steam import SteamIdError, parse_steam_id


@pytest.mark.parametrize("text", [
    "76561199653748651",
    " 76561199653748651 ",
    "https://steamcommunity.com/profiles/76561199653748651/",
    "steamcommunity.com/profiles/76561199653748651",
])
def test_accepts_ids_and_profile_urls(text):
    assert parse_steam_id(text) == "76561199653748651"


def test_vanity_url_explains_what_to_do():
    with pytest.raises(SteamIdError, match="custom profile URL"):
        parse_steam_id("https://steamcommunity.com/id/sev/")


@pytest.mark.parametrize("text", ["", "123", "Sev", "86561199653748651"])
def test_rejects_other_text(text):
    with pytest.raises(SteamIdError):
        parse_steam_id(text)
