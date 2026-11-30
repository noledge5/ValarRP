"""The game master remembers older moments when the player's words touch them (decision 283).

Runs with VALAR_SETTING=academy."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_threads import at, setup
from tests.helpers import FakeTransport


def lived(conn, n, said, narration, chronicle):
    conn.execute("INSERT INTO exchange (campaign_id, request_id, player_id, player_input, narration, chronicle)"
                 " VALUES (?, ?, ?, ?, ?, ?)", (CAMPAIGN, f"old{n}", PLAYER, said, narration, chronicle))


def test_an_old_moment_comes_back_when_the_player_asks_about_it(conn):
    setup(conn, "library", at(3, 10))
    lived(conn, 0, "Ida, where do you keep your letters?",
          "Ida glances round, then shows you the loose stone behind the Farsight hearth where she hides her letters.",
          "Talked with Ida in the common room.")
    for n in range(1, 9):
        lived(conn, n, "I eat.", "You eat your porridge while the rain beats on the glass.", "Ate.")
    transport = FakeTransport(story("You think of the hearth."), story("You chew slowly and watch the rain."))
    master = teller(conn, transport)

    master.play("r1", "Where did Ida hide her letters again?")
    prompt = transport.requests[0]["body"]["messages"][1]["content"]
    assert "# Remembered" in prompt and "loose stone behind the Farsight hearth" in prompt
    master.play("r2", "I eat my porridge.")
    prompt = transport.requests[1]["body"]["messages"][1]["content"]
    assert "loose stone" not in prompt  # the old moment is not touched; what is in view is not repeated
