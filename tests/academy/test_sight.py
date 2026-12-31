"""A picture shows what the character sees at the end of a turn (decision 415). Runs with VALAR_SETTING=academy."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, CONTENT, PLAYER, conn, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport, chat
from valar import apply, pictures, scene

SEEN = "Wendel Pfaff rubs his pale forehead over a wooden bowl. Behind him candles gutter along the table."


def told(conn, n, words, story, at="Day 2, 18:30: x"):
    conn.execute("INSERT INTO exchange (campaign_id, player_id, request_id, player_input, narration, chronicle) VALUES (?, ?, ?, ?, ?, ?)",
                 (CAMPAIGN, PLAYER, f"r{n}", words, story, at))


def looked(conn, transport, turn):
    return scene.look(teller(conn, transport).client, conn, CONTENT, CAMPAIGN, PLAYER, turn)


def supper(conn):
    conn.execute("UPDATE player SET location_id = 'storm_hall'")
    told(conn, 1, "I leave the library.", "Ida Kessler waves from her desk.")
    told(conn, 2, "I go to supper.", "Benches scrape. The clouds race over the glass.")
    told(conn, 3, "I sit down.", "You slide onto the bench beside Wendel Pfaff. Ida Kessler laughs at the far table.")
    told(conn, 4, '"What is wrong?"', '[[Wendel Pfaff]]“Just the stairs.” He rubs his pale forehead. Nobody mentions Ida Kessler.')
    told(conn, 5, "I get up.", "The hall is behind you.")


def test_the_model_reads_the_last_three_turns_up_to_this_one(conn):
    supper(conn)
    transport = FakeTransport(chat(json.dumps({"sight": SEEN})))
    assert looked(conn, transport, "r4") == SEEN
    system, asked = (m["content"] for m in transport.requests[0]["body"]["messages"])
    assert system == scene.SIGHT_PROMPT
    assert asked.index("Benches scrape") < asked.index("You slide onto") < asked.index("# The newest piece") < asked.index("Just the stairs")
    assert "waves from her desk" not in asked and "The hall is behind you" not in asked and "[[" not in asked
    assert "Storm Hall: The great hall" in asked and "The light: night" not in asked and "evening" in asked


def test_only_who_is_seen_is_described_and_followed(conn):
    supper(conn)
    apply.keep_sight(conn, campaign_id=CAMPAIGN, request_id="r4", sight=SEEN)
    fields = scene.fields(conn, CONTENT, CAMPAIGN, PLAYER, "r4")
    assert fields["sight"] == SEEN and "Wendel Pfaff:" in fields["people"] and "Ida Kessler" not in fields["people"] and fields["college"]
    assert [one.key for one in scene.references(conn, CONTENT, CAMPAIGN, PLAYER, "r4")] == ["storm_hall", "pfaff"]
    prompt = pictures.prompt_for("szenen", fields)
    assert f"at eye level: {SEEN}" in prompt and pictures.MAGIC in prompt and "Middle Ages" not in prompt


@pytest.mark.parametrize("reply", [chat("Sorry."), chat(json.dumps({"sight": ""})), chat(json.dumps({"view": SEEN}))])
def test_without_a_usable_answer_the_story_stands_for_it(conn, reply):
    supper(conn)
    assert looked(conn, FakeTransport(reply, reply, reply), "r4") == ""
    assert scene.fields(conn, CONTENT, CAMPAIGN, PLAYER, "r4")["sight"].startswith("He rubs his pale forehead.")


def test_a_turn_that_is_not_there_asks_nobody(conn):
    transport = FakeTransport()
    assert looked(conn, transport, "r9") == "" and not transport.requests


@pytest.mark.parametrize("place, college", [("library", True), ("sealed_stacks", True), ("sturmfels", True), ("kesselhaven_inn", False), ("lake_shore", False),
                                            (None, False), ("nowhere", False)])
def test_magic_is_at_home_in_the_college_only(place, college):
    assert scene.at_college(CONTENT, place) is college


def test_a_story_rewritten_by_hand_is_looked_at_anew(conn):
    supper(conn)
    apply.keep_sight(conn, campaign_id=CAMPAIGN, request_id="r4", sight=SEEN)
    conn.commit()
    assert apply.edit_narration(conn, CAMPAIGN, PLAYER, "r4", "The hall is empty and dark.")
    assert scene.fields(conn, CONTENT, CAMPAIGN, PLAYER, "r4")["sight"] == "The hall is empty and dark."


def test_a_turn_before_the_first_move_is_where_the_game_began(conn):
    teller(conn, FakeTransport(chat(json.dumps({"text": "Rain drums on the flagstones.", "changes": [], "roll": None})))).play("t1", "I look up.")
    teller(conn, FakeTransport(chat(json.dumps({"text": "You step into the library.", "changes": [{"type": "move", "to": "Library"}], "roll": None})))).play(
        "t2", "I go to the library.")
    assert scene.place_at(conn, CAMPAIGN, PLAYER, "t2", CONTENT.start_location_id) == "library"
    assert scene.place_at(conn, CAMPAIGN, PLAYER, "t1", CONTENT.start_location_id) == CONTENT.start_location_id != "library"
