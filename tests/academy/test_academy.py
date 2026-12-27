"""The academy (decision 254): setting, cast, timetable, Circles, moves across the campus, time, the one-call turn.

Runs with VALAR_SETTING=academy (tests/test_academy_suite.py starts it). Content here is the academy's own data."""

import json
import sqlite3
from datetime import UTC, datetime

import pytest

from tests.helpers import FakeTransport, chat
from valar import apply, db, gm, llm, queries, rules, schedule, turn_pipeline, wiki
from valar.content import CONTENT
from valar.models import JoinCircle, Move, PassTime, Sleep
from valar.setting import SETTING
from valar.turns import submit_turn

CAMPAIGN = "c"
SETTINGS = llm.ModelSettings(provider=(llm.ProviderSettings(name="frei", base_url="https://frei.example/v1", model="m",
                                                            key_env="FREI_KEY"),))


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "spiel.db")
    db.init_schema(connection)
    apply.create_campaign_from_content(connection, CAMPAIGN, CONTENT, seed=7)
    yield connection
    connection.close()


PLAYER = CONTENT.start_player.player_id


def turn(conn, request_id, action):
    revision = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).revision
    return submit_turn(conn, campaign_id=CAMPAIGN, player_id=PLAYER, request_id=request_id, expected_revision=revision,
                       action=action, content=CONTENT)


def where(conn, npc_id):
    return conn.execute("SELECT location_id FROM npc WHERE npc_id = ?", (npc_id,)).fetchone()[0]


def clock(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock


SURE = {"open": False, "costs": False, "why": "it cannot fail here"}  # a blow or a theft told without a roll (377)


def story(text="The wind tears at the lanterns.", changes=(), roll=None, die=None):
    return chat(json.dumps(({"die": die} if die else {}) | {"text": text, "changes": list(changes), "roll": roll, "ideas": []}))


def teller(conn, transport):
    client = llm.ModelClient(SETTINGS, llm.Ledger(conn), transport=transport, environ={"FREI_KEY": "k"},
                             now=lambda: datetime(2026, 11, 29, tzinfo=UTC))
    return turn_pipeline.Storyteller(conn, client, campaign_id=CAMPAIGN, player_id=PLAYER, content=CONTENT)


def test_the_academy_setting_loads_with_its_own_wiki():
    assert SETTING.name == "academy" and SETTING.rules.language == "English"
    assert rules.MEALS_PROVIDED and rules.MULTI_HOP_MOVES and rules.TURN_MINUTES == 5
    report = wiki.scan(wiki.DEFAULT_ROOT)
    assert wiki.DEFAULT_ROOT == SETTING.wiki_dir
    assert report.errors == [] and report.warnings == []
    assert len(CONTENT.circles) == 5 and len(CONTENT.locations) == 49
    assert sum(m.role == "student" for m in CONTENT.cast) == 8 and sum(m.role == "teacher" for m in CONTENT.cast) == 6


def test_the_cast_is_created_where_the_timetable_puts_them(conn):
    assert conn.execute("SELECT setting FROM campaign").fetchone()[0] == "academy"
    assert where(conn, "achterberg") == "ferry_landing"  # the arrival
    assert where(conn, "kaltenbach") == "practice_hall"  # free time before the feast
    assert conn.execute("SELECT secret FROM npc WHERE npc_id = 'raabe'").fetchone()[0].startswith("She keeps")
    lines = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).agenda
    assert lines[0] == "Today: Sunday, day 1" and "Arrival" in lines[1] and "Opening Feast" in lines[2]


def test_the_timetable_skips_supper_on_the_feast_day_and_knows_the_curfew():
    assert [e.what for e in schedule.on_day(CONTENT, 1)] == [
        "Breakfast", "Lunch", "Arrival: the ferry crossing and the climb up the Hundred Steps",
        "Opening Feast and the Trial of the Circles"]
    assert schedule.weekday_name(CONTENT, 2) == "Monday" and schedule.curfew(CONTENT, 23 * 60)
    student = next(m for m in CONTENT.cast if m.npc_id == "kessler")
    assert schedule.where(CONTENT, student, 2, 9 * 60) == "formulae_room"
    assert schedule.where(CONTENT, student, 2, 23 * 60) == "farsight_room"


def test_a_move_crosses_the_campus_the_shortest_way(conn):
    result = turn(conn, "r1", Move(destination_id="storm_hall"))
    assert result.status == "accepted"
    assert clock(conn).time == "18:12"  # 10 minutes of steps, 2 across the court


def test_when_time_passes_the_cast_follows_the_timetable_but_companions_stay(conn):
    conn.execute("UPDATE npc SET follows = ? WHERE npc_id = 'pfaff'", (PLAYER,))
    turn(conn, "r1", PassTime(minutes=120))  # 20:00, the feast
    assert where(conn, "achterberg") == "storm_hall" and where(conn, "raabe") == "storm_hall"
    assert where(conn, "pfaff") == "ferry_landing"


def test_a_circle_is_chosen_once(conn):
    assert turn(conn, "r1", JoinCircle(circle_id="nowhere")).reject_code == "unknown_circle"
    assert turn(conn, "r2", JoinCircle(circle_id="farsight")).status == "accepted"
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).circle == "Farsight"
    assert turn(conn, "r3", JoinCircle(circle_id="ironwind")).reject_code == "already_in_circle"


def test_the_school_feeds_everyone_so_a_night_needs_no_rations(conn):
    turn(conn, "r1", Move(destination_id="farsight_room"))
    result = turn(conn, "r2", Sleep())
    assert result.status == "accepted"
    assert clock(conn).day == 2 and queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).condition.hunger == 0


def test_the_one_call_turn_runs_the_school_day(conn):
    transport = FakeTransport(
        story("You climb the steps with the others into the Storm Hall.",
              [{"type": "move", "to": "Storm Hall"}, {"type": "time", "passes": "until_next"}]),
        story("The storm-glass turns violet under your hand; you name Farsight.",
              [{"type": "circle", "name": "farsight"}, {"type": "time", "passes": "until_next"},
               {"type": "new_person", "template": "student", "name": "Lene Achterberg", "description": "x" * 5,
                "wants": "w", "fears": "f"}]),
        story("You talk with Ida about Sturmhagen for a while."),
        story("You follow the others up to the tower and fall into bed.",
              [{"type": "move", "to": "Farsight Common Room"}, {"type": "time", "passes": "until_next"}]),
    )
    master = teller(conn, transport)

    master.play("r1", "I go up to the feast.")
    assert clock(conn).time == "20:00" and where(conn, "raabe") == "storm_hall"
    prompt = transport.requests[0]["body"]["messages"][1]["content"]
    assert "Also at school: " in prompt and "Henrike Vossberg" in prompt  # names only (decision 282)
    assert "Henrike Vossberg (she;" not in prompt and "Rector Mechthild Raabe" in prompt
    assert "\nCircles: Ironwind (Force)" in prompt

    chosen = master.play("r2", "I choose Farsight.")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).circle == "Farsight"
    assert chosen.corrections == ("Did not happen: skipping ahead (Opening Feast and the Trial of the Circles is going on here)",)
    assert conn.execute("SELECT COUNT(*) FROM npc WHERE name = 'Lene Achterberg'").fetchone()[0] == 1  # no double
    assert clock(conn).time == "20:05"

    master.play("r3", "I talk to Ida.")
    assert clock(conn).time == "20:10"  # a quiet turn takes five minutes
    assert "\nCircles: " not in transport.requests[2]["body"]["messages"][1]["content"]  # chosen once

    master.play("r4", "After the feast I go to bed.")
    assert (clock(conn).day, clock(conn).time) == (2, "06:30")  # when the curfew ends (316); waiting for tomorrow in the evening is sleep


def test_measured_slips_of_the_school_day(conn):
    """Measured (decision 254): a whole turn in Chinese, a night's sleep at half past eight in the morning, a made-up
    "History Room", and going where one already is."""
    conn.execute("UPDATE campaign SET game_minutes = ?", (14 * 60 + 30,))  # day 2, 08:30
    transport = FakeTransport(
        story("你离开Lecture Hall。 Then you walk on."),
        story("You head for the lecture hall, yawning.", [{"type": "move", "to": "History Room"},
                                                         {"type": "move", "to": "Lecture Hall"}, {"type": "sleep"}]),
    )
    result = teller(conn, transport).play("r1", "I go to History and nap.")
    assert len(transport.requests) == 2  # the Chinese reply was invalid and asked again
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).location_id == "lecture_hall"
    assert result.corrections == ("Did not happen: a night's sleep in the middle of the day",)
    assert clock(conn).day == 2


def test_text_while_a_roll_is_open_asks_for_the_roll_first(conn):
    attempt = {"skill": "Sensing", "difficulty": "hard", "against": None, "reason": "feel the storm in the glass",
               "duration": "moment", "win": "nothing", "item": None, "source": None, "loss": False}
    transport = FakeTransport(story("You reach out toward the storm-glass with your mind.", roll=attempt))
    master = teller(conn, transport)
    opened = master.play("r1", "I try to sense the storm in the glass.")
    assert opened.narration.endswith("You set out to: feel the storm in the glass. Now the die decides.")
    with pytest.raises(gm.RollFirst):
        master.play("r2", "I look around.")
    assert len(transport.requests) == 1


def test_a_save_of_another_setting_is_set_aside(tmp_path):
    path = tmp_path / "spiel.db"
    with sqlite3.connect(path) as old:
        old.executescript("CREATE TABLE campaign (campaign_id TEXT, seed INTEGER); INSERT INTO campaign VALUES ('c', 1);"
                          " PRAGMA user_version = 14;")
    old.close()
    moved = db.set_aside_other_setting(path, "academy")
    assert moved is not None and "-valar1-" in moved.name and not path.exists()
    assert db.set_aside_other_setting(path, "academy") is None


def test_waiting_sits_through_a_lesson_and_until_names_a_clock_time(conn):
    """Measured (decision 256): "after the lesson" was refused while the lesson ran; "in the evening" had no form."""
    conn.execute("UPDATE campaign SET game_minutes = ?", (14 * 60 + 40,))  # day 2, 08:40, Formulae runs to 10:00
    conn.execute("UPDATE player SET location_id = 'formulae_room'")
    transport = FakeTransport(story("The lesson drags on until the bell.", [{"type": "time", "passes": "until_next"}]),
                              story("You read until the light goes.", [{"type": "time", "passes": "until", "at": "19:30"}]),
                              story("You wait and watch the clouds.", [{"type": "time", "passes": "until", "at": "09:00"}]))
    master = teller(conn, transport)
    master.play("r1", "I sit through the lesson.")
    assert clock(conn).time == "10:00"
    master.play("r2", "In the evening I go on reading.")
    assert clock(conn).time == "19:30"
    result = master.play("r3", "I wait for nine o'clock.")
    assert result.corrections == ("Did not happen: waiting until 09:00 (that time has passed today)",)
