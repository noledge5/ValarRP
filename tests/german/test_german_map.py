"""The painted maps in German (decision 345)."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import webview
from valar.content import CONTENT
from valar.setting import german_words


def test_a_tap_on_any_place_writes_a_german_sentence():
    ways = german_words("ways")
    assert set(ways) == {key for key in CONTENT.locations} - {"dornwacht_dungeon", "hohenbrueck_gaol"}  # nobody goes to a cell
    assert webview.go_prompt("Bibliothek", True, "library") == "Ich gehe in die Bibliothek."
    assert webview.go_prompt("Nische am Fenster", True, "grown-nische") == "Ich gehe dorthin: Nische am Fenster."
    assert [drawn.title for drawn in CONTENT.maps] == ["Sturmfels von innen", "Der Sturmsee", "Das Land"]


def test_the_game_understands_the_sentence_a_tap_writes(conn):
    conn.execute("UPDATE player SET location_id = 'crystal_shoals' WHERE campaign_id = ? AND player_id = ?", (CAMPAIGN, PLAYER))
    master = teller(conn, FakeTransport())
    understood = {key: master._place_named(way[0]) for key, way in german_words("ways").items() if key != "crystal_shoals"}
    assert {key: found for key, found in understood.items() if key != found} == {}
