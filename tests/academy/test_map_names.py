"""The button on the map's card writes a sentence the game understands (decisions 345 and 359)."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import webview
from valar.content import CONTENT
from valar.setting import said_bare, words


def test_a_tap_writes_an_english_sentence():
    assert webview.go_prompt("Library", True, "library") == "I go to the Library."
    assert webview.go_prompt("Kesselhaven", True, "kesselhaven") == "I go to Kesselhaven."
    assert webview.go_prompt("The Plank Alehouse", True, "sturmhagen_alehouse") == "I go to the Plank Alehouse."
    assert said_bare() | set(words("places")) <= set(CONTENT.locations)


def test_the_game_understands_the_sentence_a_tap_writes(conn):
    conn.execute("UPDATE player SET location_id = 'crystal_shoals' WHERE campaign_id = ? AND player_id = ?", (CAMPAIGN, PLAYER))
    master = teller(conn, FakeTransport())
    said = {key: webview.go_prompt(place.name, True, key) for key, place in CONTENT.locations.items() if key != "crystal_shoals"}
    understood = {key: master._place_named(words.removeprefix("I go ").rstrip(".")) for key, words in said.items()}
    assert {key: (said[key], found) for key, found in understood.items() if key != found} == {}
