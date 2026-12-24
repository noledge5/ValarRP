"""The player's words set out for a place, and the character arrives there (decision 318)."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.german.test_german_places import put, status
from tests.helpers import FakeTransport


def at(conn, place, day_minutes, circle="wardstone"):
    put(conn, place)
    conn.execute("UPDATE player SET circle = ? WHERE campaign_id = ?", (circle, CAMPAIGN))
    conn.execute("UPDATE campaign SET game_minutes = ? WHERE campaign_id = ?", (day_minutes, CAMPAIGN))


DAY = 21 * 60  # day 2, 15:00 (the game begins on day 1 at 18:00)
NIGHT = 28 * 60  # day 2, 22:00


@pytest.mark.parametrize("words, place", [
    ("Ich gehe mit Ida zum See spazieren.", "lake_shore"), ("Ich schlendere in den Hof und sehe mich um.", "sturmfels"),
    ("Ich nehme Ida mit in die Sturmhalle.", "storm_hall"), ("Ich laufe zum Sturmturm.", "storm_tower"),
    ("Ich mache mich auf den Weg zum Seetor.", "ferry_landing"),
    ("Ich gehe morgen zum See.", None), ("Ich frage Ida, ob sie mit zum See geht.", None), ("Ich schaue aus dem Fenster auf den See.", None),
    ("Ich gehe nicht in die Sturmhalle.", None), ("„Gehen wir zum See?“, frage ich.", None), ("Wenn Ida kommt, gehe ich zum See.", None),
    ("Ich erzähle Ida vom See.", None), ("Ich gehe auf Ida zu.", None),
    ("Ich gehe zum Alten Flügel und sehe mir die Tür an.", None),
])
def test_where_the_words_set_out_for(conn, words, place):
    at(conn, "library", DAY)
    assert teller(conn, FakeTransport())._heads_for(words) == place


def test_the_code_goes_there_when_the_reply_forgets_the_move(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("Du gehst die Stufen hinunter, und der Kies knirscht."))
    teller(conn, transport).play("t1", "Ich gehe zum See.")
    assert "set out for Shingle Shore" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == "lake_shore"


def test_another_move_of_the_reply_counts(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("Im Hof hält dich jemand am Ärmel fest.", [{"type": "move", "to": "Gate Court"}]))
    teller(conn, transport).play("t1", "Ich gehe zum See.")
    assert status(conn).location_id == "sturmfels"


def test_the_named_place_grows_no_twin_even_with_a_neighbour(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("Du gehst hinunter, und der Kies knirscht.", [
        {"type": "move", "to": "Seetor", "new_place": "Ein altes Tor am Wasser.", "near": "Shingle Shore"}]))
    teller(conn, transport).play("t1", "Ich gehe zum Seetor.")
    assert status(conn).location_id == "ferry_landing"


def test_after_curfew_the_way_is_the_dies_and_the_story_is_told_so(conn):
    at(conn, "wardstone_room", NIGHT)
    transport = FakeTransport(story("Du ziehst die Stiefel aus und nimmst sie in die Hand."))
    teller(conn, transport).play("t1", "Ich schleiche in die Bibliothek.")
    assert "whether the character reaches Library unseen is the die's" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == "wardstone_room" and "schleichen" in status(conn).open_roll.reason
