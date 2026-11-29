"""Threads that take the character's outcome, and the castle talking about the character (decision 267)."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_threads import at, seen, setup
from tests.helpers import FakeTransport
from valar.models import ChangeThread, GivePoints, RecordFact


def test_a_thread_takes_the_characters_outcome_only_with_the_truth_known(conn):
    setup(conn, "beast_yard", at(4, 10))
    assert turn(conn, "x0", ChangeThread(thread="stall", text="x")).reject_code == "truth_unknown"
    turn(conn, "f1", RecordFact(text="Scorched bars.", subject="stall"))
    turn(conn, "f2", RecordFact(text="Too much meat.", subject="stall"))
    assert '"type": "thread", "key": "stall"' in seen(conn)
    result = turn(conn, "x1", ChangeThread(thread="stall", text="The character told the Rector about the storm-cat;"
                                                               " the guild took it away."))
    assert result.status == "accepted"
    text = seen(conn)
    assert "The character changed this on day 4" in text and '"key": "stall"' not in text
    setup(conn, "storm_hall", at(6, 13))  # day 5's dead crystal hunter is after the outcome: never happens
    text = seen(conn)
    assert "crystal hunter was found dead" not in text and "the guild took it away" in text


def test_the_model_changes_a_thread_by_its_key(conn):
    setup(conn, "beast_yard", at(4, 10))
    turn(conn, "f1", RecordFact(text="Scorched bars.", subject="stall"))
    turn(conn, "f2", RecordFact(text="Too much meat.", subject="stall"))
    transport = FakeTransport(story("You tell Moorbeck you will keep his secret if he moves the beast.", [
        {"type": "thread", "key": "stall", "outcome": "Moorbeck moved the storm-cat to the lake caves."}]))
    teller(conn, transport).play("t1", "I promise to keep quiet if he moves the beast.")
    assert conn.execute("SELECT text FROM thread_outcome").fetchone()[0].startswith("Moorbeck moved")


def test_the_castle_talks_about_a_big_loss_of_points(conn):
    setup(conn, "library", at(3, 15))
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'raabe'")
    turn(conn, "p", GivePoints(npc_id="raabe", points=-20, reason="cheek in the library"))
    assert "Farsight lost 20 points because of" in seen(conn)
