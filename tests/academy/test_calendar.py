"""Appointments, demerits and detention (decision 265)."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, clock, conn, story, teller, turn, where  # noqa: F401
from tests.helpers import FakeTransport
from valar import invariants, queries
from valar.models import Appoint, GivePoints, JoinCircle, Move, PassTime


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def test_an_appointment_is_kept_and_the_other_waits_there(conn):
    # day 1, 18:00: meet Lene at the library at 21:00
    assert turn(conn, "a1", Appoint(npc_id="achterberg", location_id="library", day=1, start=21 * 60,
                                    what="Look for the map with Lene")).status == "accepted"
    assert any("Appointment" in line and "Library" in line for line in status(conn).agenda)
    turn(conn, "a2", PassTime(minutes=170))  # 20:50
    assert where(conn, "achterberg") == "library"
    assert status(conn).appointments[0].now
    turn(conn, "a3", Move(destination_id="library"))
    assert conn.execute("SELECT status FROM appointment").fetchone()[0] == "kept"
    assert invariants.check(conn, CAMPAIGN) == []


def test_a_missed_appointment_is_remembered(conn):
    turn(conn, "a1", Appoint(npc_id="achterberg", location_id="library", day=1, start=19 * 60, what="Homework"))
    turn(conn, "a2", PassTime(minutes=180))
    assert conn.execute("SELECT status FROM appointment").fetchone()[0] == "missed"
    bond = conn.execute("SELECT attitude FROM npc_bond WHERE npc_id = 'achterberg'").fetchone()[0]
    memory = conn.execute("SELECT text FROM npc_memory WHERE npc_id = 'achterberg'").fetchone()[0]
    assert bond == -1 and "Waited in vain" in memory


def test_an_appointment_lies_ahead(conn):
    assert turn(conn, "a1", Appoint(location_id="library", day=1, start=17 * 60, what="x")).reject_code == "bad_appointment"
    assert turn(conn, "a2", Appoint(location_id="library", day=30, start=17 * 60, what="x")).reject_code == "bad_appointment"


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_three_demerits_bring_a_detention(conn):
    turn(conn, "c", JoinCircle(circle_id="farsight"))
    conn.execute("UPDATE npc SET location_id = 'ferry_landing' WHERE npc_id = 'raabe'")
    conn.commit()
    for n in range(2):
        turn(conn, f"p{n}", GivePoints(npc_id="raabe", points=-10, reason="cheek"))
    assert status(conn).demerits == 2
    turn(conn, "p2", GivePoints(npc_id="raabe", points=-5, reason="small"))  # too small to count
    assert status(conn).demerits == 2
    turn(conn, "p3", GivePoints(npc_id="raabe", points=-20, reason="cheek"))
    assert status(conn).demerits == 0
    [detention] = status(conn).appointments
    assert detention.kind == "detention" and detention.day == 2 and detention.who == "Ottilie Grimm"
    turn(conn, "w", PassTime(minutes=23 * 60))  # day 2, 17:00
    result = turn(conn, "w2", PassTime(minutes=4 * 60))  # 21:00: the detention is over
    assert conn.execute("SELECT status FROM appointment").fetchone()[0] == "missed"
    assert any(e.type == "award_points" and e.points == -20 for e in result.effects)


def test_the_model_makes_an_appointment_by_weekday(conn):
    transport = FakeTransport(story("Lene nods: tomorrow after supper in the library.", [
        {"type": "appointment", "who": "Lene", "place": "Library", "day": "tomorrow", "at": "19:45",
         "what": "Study with Lene"}]))
    teller(conn, transport).play("t1", "Shall we study tomorrow after supper?")
    [a] = status(conn).appointments
    assert a.day == 2 and a.time == "19:45" and a.who == "Lene Achterberg"
