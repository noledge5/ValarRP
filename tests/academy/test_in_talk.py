"""In the middle of a talk (decision 398): nobody is gone between two sentences, and the story knows who has left.
Runs with VALAR_SETTING=academy."""

import pytest

from tests.academy.test_academy import conn, story, teller, where  # noqa: F401 (fixture)
from tests.academy.test_taking import put
from tests.academy.test_threads import at, setup
from tests.helpers import FakeTransport
from valar import said, schedule
from valar.content import CONTENT

SATURDAY = 7  # a free afternoon: whoever likes takes the ferry to the village
SPEAKS = "He folds his arms. [[Casimir von Dornhagen]]“Say it again, and louder.”"


def here(conn):
    return conn.execute("SELECT location_id FROM player").fetchone()[0]


def hall(conn, minute=20):
    setup(conn, "practice_hall", at(SATURDAY, 15, minute))
    put(conn, "practice_hall", dornhagen="practice_hall")


def test_who_is_talking_with_the_character_stays_and_goes_when_the_talk_is_over(conn):
    hall(conn)
    transport = FakeTransport(story(SPEAKS), story("You look at the sand and the pillars for a while."), story("Nothing stirs in the hall any more."))
    master = teller(conn, transport)
    master.play("t1", "I say: “You talk a lot.”")
    assert where(conn, "dornhagen") == "practice_hall"
    master.play("t2", "I look at the pillars.")  # he spoke a moment ago
    assert where(conn, "dornhagen") == "practice_hall"
    master.play("t3", "I look at the pillars.")
    assert where(conn, "dornhagen") != "practice_hall"  # now he goes his own way


def test_whoever_comes_along_to_the_village_stays_along(conn):
    """The free afternoon is no lesson: company does not end on the landing (extends 397)."""
    setup(conn, "ferry_landing", at(SATURDAY, 14))
    put(conn, "ferry_landing", kessler="ferry_landing")
    conn.execute("UPDATE npc SET follows = (SELECT player_id FROM player) WHERE npc_id = 'kessler'")
    conn.commit()
    transport = FakeTransport(story("The skiff knocks against the planks, and the two of you climb out."))
    teller(conn, transport).play("t1", "I take the ferry to Kesselhaven.")
    assert here(conn) == where(conn, "kessler") == "kesselhaven"
    assert conn.execute("SELECT follows FROM npc WHERE npc_id = 'kessler'").fetchone()[0] is not None


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_a_lesson_calls_them_away_and_the_story_knows_it(conn):
    day = next(d for d in range(3, 15) if any(e.kind == "meal" for e in schedule.active(CONTENT, d, 12 * 60 + 5)))
    start = next(schedule.minute_of(e.start) for e in schedule.active(CONTENT, day, 12 * 60 + 5) if e.kind == "meal")
    setup(conn, "library", at(day, *divmod(start - 3, 60)))
    put(conn, "library", kessler="library")
    transport = FakeTransport(story("[[Ida Kessler]]“Is that the bell?”"), story("The library is quiet, and dust hangs in the light."))
    master = teller(conn, transport)
    master.play("t1", "I say: “What do you read?”")
    assert where(conn, "kessler") == "storm_hall"
    master.play("t2", "I read on.")
    prompt = "\n".join(m["content"] for m in transport.requests[-1]["body"]["messages"])
    assert "Spoke in the last lines but is not here now: Ida Kessler (now: Storm Hall)." in prompt


def test_walking_up_to_somebody_is_a_few_steps_and_no_journey(conn):
    hall(conn)
    put(conn, "practice_hall", dornhagen="kesselhaven")
    transport = FakeTransport(story("Only sand and pillars; he is not here."))
    teller(conn, transport).play("t1", "I walk up to Casimir and tell him I want a second duel.")
    assert here(conn) == "practice_hall"
    assert "Casimir von Dornhagen is not here now" in transport.requests[-1]["body"]["messages"][-1]["content"]


@pytest.mark.parametrize("words, seeks, addresses", [
    ("I walk up to Casimir.", False, True), ("I step over to Casimir.", False, True), ("I go straight up to Casimir.", False, True),
    ("I go to Casimir.", True, False), ("I look for Casimir.", True, False), ("I walk back to Casimir.", True, False),
])
def test_what_is_a_few_steps_and_what_is_a_search(words, seeks, addresses):
    assert (said.seeks("Casimir", words), said.addresses("Casimir", words)) == (seeks, addresses)
