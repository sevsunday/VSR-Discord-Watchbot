import re
from types import SimpleNamespace

from watchbot.join import JoinButton, custom_id_for, join_instructions
from watchbot.tracker import Tracker
from tests.fixtures import HOSTS, SEV, make_response, make_session


class Response:
    def __init__(self):
        self.sent = []

    async def send_message(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


def click(button, tracker):
    interaction = SimpleNamespace(client=SimpleNamespace(tracker=tracker), response=Response())
    return interaction


async def test_click_sends_private_steam_command():
    tracker = Tracker()
    tracker.update(make_response(make_session([SEV], name="vsr_night")), HOSTS)
    button = JoinButton("Rebellion:G1")
    interaction = click(button, tracker)
    await button.callback(interaction)
    (content, kwargs), = interaction.response.sent
    assert kwargs == {"ephemeral": True}
    assert content.startswith("**Join vsr\\_night**")
    command = re.search(r"```\n(.+)\n```", content).group(1)
    assert command.startswith("steam://rungame/624970/76561198955218468/-connect-mp%20")
    assert "http" not in content


async def test_click_on_ended_game_says_so():
    tracker = Tracker()
    tracker.update(make_response(), HOSTS)
    button = JoinButton("gone")
    interaction = click(button, tracker)
    await button.callback(interaction)
    assert "isn't running" in interaction.response.sent[0][0]


async def test_button_is_rebuilt_from_its_custom_id_after_restart():
    match = re.fullmatch(JoinButton.__discord_ui_compiled_template__, "join:B:abc:123")
    button = await JoinButton.from_custom_id(None, None, match)
    assert button.session_id == "B:abc:123"


def test_custom_id_limit():
    assert custom_id_for("abc") == "join:abc"
    assert custom_id_for("x" * 96) is None


def test_instructions_mention_how_to_use_the_command():
    text = join_instructions(make_session([SEV]))
    assert "Win+R" in text and "address bar" in text
