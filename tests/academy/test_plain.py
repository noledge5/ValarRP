"""Plain and short, and a school that makes sense (decision 366)."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_edges import alone_with, seen
from tests.helpers import FakeTransport
from valar import bench, context, queries, schedule, turn_pipeline
from valar.bench import minute
from valar.content import CONTENT
from valar.setting import SETTING


def last_words(transport, call=0):
    """What stands after "# Now" in the call: the length and the player's words."""
    return json.dumps(transport.requests[call], ensure_ascii=False).rsplit("# Now", 1)[1]


def at(conn, day, hour, minute_, place, circle="wardstone"):
    scene = bench.Scene("x", "", place, minute(day, hour, minute_), (), circle=circle)
    conn.execute("UPDATE campaign SET game_minutes = ?", (scene.at,))
    conn.execute("UPDATE player SET location_id = ?, circle = ?", (place, circle))
    for member in CONTENT.cast:
        conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = ?",
                     (schedule.where(CONTENT, member, day, hour * 60 + minute_), member.npc_id))


def clock(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.time


@pytest.mark.parametrize("words, closer", [
    ("I look around the hall.", True), ("I examine the lock.", True), ("What can I see here?", True),
    ("I take a closer look at the map.", True), ("I sit down.", False), ("I say: “Look around you, who is here?”", False),
    ("I eat something and listen.", False),
])
def test_the_story_is_short_unless_the_player_looks(conn, words, closer):
    alone_with(conn)
    transport = FakeTransport(story())
    teller(conn, transport).play("t1", words)
    said = last_words(transport)
    assert ("The player looks closely" in said) is closer and ("One to three short sentences" in said) is not closer


def test_a_seat_taken_does_not_skip_the_lesson_but_waiting_does(conn):
    at(conn, 2, 8, 35, "formulae_room")
    skip = [{"type": "time", "passes": "until_next"}]
    teller(conn, FakeTransport(story("You sit down on the last bench.", skip))).play("t1", "I take a seat in the back.")
    assert clock(conn) == "08:50"  # a quarter of an hour at most (394)
    here = {row[0] for row in conn.execute("SELECT npc_id FROM npc WHERE location_id = 'formulae_room'")}
    assert {"kaltenbach", "pfaff", "eck"} <= here
    teller(conn, FakeTransport(story("The lesson goes on until the bell.", skip))).play("t2", "I wait until the lesson is over.")
    assert clock(conn) >= "09:55"  # to its end; the turn before took five minutes


def test_in_the_evening_the_common_rooms_are_lived_in():
    evening = 20 * 60
    for circle in CONTENT.circles.values():
        for day in range(2, 9):
            here = [m for m in CONTENT.cast if schedule.where(CONTENT, m, day, evening) == circle.common_room]
            assert here and all(m.role != "teacher" for m in here), (circle.name, day)
    pfaff = next(m for m in CONTENT.cast if m.npc_id == "pfaff")
    assert len({schedule.where(CONTENT, pfaff, day, evening) for day in range(2, 12)}) == 2  # not the same every evening


def test_only_who_is_spoken_to_brings_what_lies_beneath(conn):
    alone_with(conn, "pfaff", "brandt")
    sheet = seen(conn)
    assert "Beneath, never shown unasked" not in sheet and "Wendel Pfaff" in sheet

    def built(words):
        return context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input=words,
                                     narration="Wendel sits by the shelf.").render()

    assert "Beneath" not in built("I say: “Anyone up for cards?”")
    assert built("I hit him.").count("Beneath") == 1 and built("I ask Matthis for the salt.").count("Beneath") == 1
    alone_with(conn, "pfaff")
    assert "Beneath, never shown unasked: Wants:" in seen(conn)


def test_the_place_and_the_hour_stand_right_before_the_players_words(conn):
    at(conn, 7, 12, 0, "kesselhaven")
    transport = FakeTransport(story())
    teller(conn, transport).play("t1", "I look around.")
    assert "It is 12:00; the character is here: Kesselhaven" in last_words(transport)


def test_the_rules_for_the_storyteller_stay_short():
    rules = turn_pipeline.PROMPT_PATH.read_text(encoding="utf-8")
    assert len(rules.split()) < 950 and len(SETTING.world.split()) < 600  # decision 399: it was 2,470 words
