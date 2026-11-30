"""A flexible cast (decision 284): people met in play live by the timetable, the vanished can be found again.

Runs with VALAR_SETTING=academy."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn, where  # noqa: F401 (fixture)
from tests.academy.test_threads import at, seen, setup
from tests.helpers import FakeTransport
from valar import context, resolve, schedule
from valar.content import CONTENT
from valar.models import AdvanceTime, FindNpc, IntroduceNpc


def meet(conn, name, template="student", circle=None, request_id="m1"):
    result = turn(conn, request_id, IntroduceNpc(template_id=template, name=name, description="A round-faced boy.",
                                                 circle=circle))
    assert result.status == "accepted", result.message
    return conn.execute("SELECT * FROM npc WHERE name = ?", (name,)).fetchone()


def moves_at(conn, minutes):
    now = conn.execute("SELECT game_minutes FROM campaign").fetchone()[0]
    return {m.npc_id: m.location_id for m in resolve._cast_moves(conn, CAMPAIGN, CONTENT, [AdvanceTime(minutes=minutes - now)])}


def test_a_student_met_in_play_lives_by_the_timetable(conn):
    setup(conn, "library", at(3, 10))
    row = meet(conn, "Bertram Ohl", circle="the Wardstone Circle")
    assert (row["role"], row["circle"]) == ("student", "wardstone")
    assert row["home"] == CONTENT.circles["wardstone"].common_room
    lunch = [e for e in schedule.active(CONTENT, 3, 12 * 60 + 15)][0].location_id
    assert moves_at(conn, at(3, 12, 15)).get(row["npc_id"]) == lunch  # to lunch with everyone
    assert moves_at(conn, at(3, 23)).get(row["npc_id"]) == CONTENT.circles["wardstone"].common_room  # to bed


def test_a_villager_stays_where_they_were_met(conn):
    setup(conn, "library", at(3, 10))
    row = meet(conn, "Hanne Specht", template="villager")
    assert row["role"] is None
    assert row["npc_id"] not in moves_at(conn, at(3, 12, 15))


def test_the_people_met_belong_to_the_roster(conn):
    setup(conn, "library", at(3, 10))
    row = meet(conn, "Bertram Ohl", circle="Wardstone")
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = ?", (row["npc_id"],))
    assert "Bertram Ohl" in seen(conn).split("Also at school: ", 1)[1]
    named = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="Where is Bertram?").render()
    assert "Bertram Ohl (student, Wardstone): A round-faced boy." in named


def test_a_vanished_person_can_be_found_again_but_not_the_dead(conn):
    setup(conn, "library", at(3, 10))
    conn.execute("UPDATE npc SET gone = 'vanished', gone_why = 'x', location_id = 'gone' WHERE npc_id = 'hagedorn'")
    conn.execute("UPDATE npc SET gone = 'dead', gone_why = 'x', location_id = 'gone' WHERE npc_id = 'moorbeck'")
    back = turn(conn, "f1", FindNpc(npc_id="hagedorn", why="He was asleep in the cellar passage, cold to the bone."))
    assert back.status == "accepted" and where(conn, "hagedorn") == "library"
    assert conn.execute("SELECT gone FROM npc WHERE npc_id = 'hagedorn'").fetchone()[0] is None
    assert "Jorin Hagedorn has been found" in seen(conn)
    assert turn(conn, "f2", FindNpc(npc_id="moorbeck", why="x")).reject_code == "not_vanished"


def test_nobody_is_found_without_a_won_roll(conn):
    setup(conn, "library", at(3, 10))
    conn.execute("UPDATE npc SET gone = 'vanished', gone_why = 'x', location_id = 'gone' WHERE npc_id = 'hagedorn'")
    transport = FakeTransport(story("Jorin steps out from behind the shelves.",
                                    [{"type": "found", "who": "Jorin", "why": "He was hiding."}]))
    result = teller(conn, transport).play("r1", "I look for Jorin.")
    assert where(conn, "hagedorn") == "gone"
    assert any("only as the win of a roll" in c for c in result.corrections)
