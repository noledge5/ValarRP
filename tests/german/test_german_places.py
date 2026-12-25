"""German words for places, the morning after the curfew, and the memory in German (decisions 314 and 316)."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import models, queries, recall, resolve, schedule
from valar.content import CONTENT


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def put(conn, place):
    conn.execute("UPDATE player SET location_id = ? WHERE campaign_id = ? AND player_id = ?", (place, CAMPAIGN, PLAYER))


@pytest.mark.parametrize("said, place", [
    ("Bibliothek", "library"), ("die Bibliothek", "library"), ("zum Seetor", "ferry_landing"), ("Alten Flügel", "old_wing"),
    ("Library", "library"), ("Krankenflügel", "infirmary"), ("ans Seeufer", "lake_shore"), ("Mondpalast", None),
])
def test_a_place_goes_by_its_german_name(conn, said, place):
    put(conn, "storm_hall")
    assert teller(conn, FakeTransport())._place_named(said) == place


def test_the_hall_of_a_far_town_is_not_the_storm_hall(conn):
    put(conn, "hohenbrueck")
    game = teller(conn, FakeTransport())
    assert game._place_named("die Halle") is None and game._place_named("Storm Hall") == "storm_hall"


def test_a_new_place_elsewhere_stays_a_new_place(conn):
    put(conn, "storm_hall")
    game = teller(conn, FakeTransport())
    assert game._place_named("Stall", near="Kesselhaven") is None and game._place_named("Stall", near="Beast Yard") == "beast_yard"


def test_a_move_to_the_german_name_goes_there_and_grows_no_twin(conn):
    put(conn, "sturmfels")
    transport = FakeTransport(story("Du gehst hinunter ans Wasser, der Nebel liegt still.", [{
        "type": "move", "to": "Seetor", "new_place": "Ein altes Tor über dem Wasser.", "near": None}]))
    teller(conn, transport).play("t1", "Ich gehe hinunter.")
    assert status(conn).location_id == "ferry_landing"


def test_nobody_wakes_into_the_curfew(conn):
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 240 WHERE campaign_id = ?", (CAMPAIGN,))
    done = resolve.resolve(conn, campaign_id=CAMPAIGN, player_id=PLAYER, action=models.Sleep(), content=CONTENT)
    minutes = next(e.minutes for e in done.effects if isinstance(e, models.AdvanceTime))
    start = conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] + CONTENT.start_minute_of_day
    assert not schedule.curfew(CONTENT, (start + minutes) % 1440)


def test_the_codes_own_rolls_speak_german(conn):
    put(conn, "storm_hall")
    done = resolve.resolve(conn, campaign_id=CAMPAIGN, player_id=PLAYER, action=models.Move(destination_id="old_wing"), content=CONTENT)
    assert "überwinden" in done.effects[0].reason and "Get past" not in done.effects[0].reason


def test_words_are_found_in_another_form():
    assert recall.terms("Was war noch mal mit den verschwundenen Kristallen?") == ["verschwunden", "kristall"]
    assert recall.terms("Weißt du noch, was Ida gesagt hat?") == ["ida"]


def test_a_compound_is_found_by_its_first_word(conn):
    conn.execute("INSERT INTO recall (text, campaign_id, player_id, source, minutes, day) VALUES (?, ?, ?, 'note', 0, 1)",
                 ("Die Kristallkammer war offen, das Schloss zerkratzt.", CAMPAIGN, PLAYER))
    found = recall.recall(conn, CAMPAIGN, PLAYER, "Was war mit den Kristallen?", start_minute=0)
    assert [r.text for r in found] == ["Die Kristallkammer war offen, das Schloss zerkratzt."]
