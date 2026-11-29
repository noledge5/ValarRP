"""Duels (decision 268): best of three exchanges, each a real roll."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_threads import at, seen, setup
from tests.helpers import FakeTransport
from valar import invariants, queries
from valar.models import AttemptAction, Duel, SubmitRoll


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def exchange(conn, n, die):
    turn(conn, f"a{n}", AttemptAction(skill_id="SKILL-101", difficulty="DIFF-03", duration="moment", reason="Push"))
    return turn(conn, f"r{n}", SubmitRoll(value=die))


def test_a_duel_is_won_in_two_exchanges_and_talked_about(conn):
    setup(conn, "practice_hall", at(3, 16))
    conn.execute("UPDATE npc SET location_id = 'practice_hall' WHERE npc_id = 'pfaff'")
    assert turn(conn, "d", Duel(npc_id="pfaff")).status == "accepted"
    assert status(conn).duel == "Wendel Pfaff, 0 to 0" and "DUEL on with Wendel Pfaff" in seen(conn)
    assert turn(conn, "d2", Duel(npc_id="pfaff")).reject_code == "duel_on"
    exchange(conn, 1, 20)
    assert status(conn).duel == "Wendel Pfaff, 1 to 0"
    exchange(conn, 2, 1)
    exchange(conn, 3, 20)
    assert status(conn).duel is None
    assert "beat Wendel Pfaff in a duel (2 to 1)" in seen(conn)
    assert invariants.check(conn, CAMPAIGN) == []


def test_yielding_ends_the_duel_as_a_loss(conn):
    setup(conn, "practice_hall", at(3, 16))
    conn.execute("UPDATE npc SET location_id = 'practice_hall' WHERE npc_id = 'pfaff'")
    assert turn(conn, "y0", Duel()).reject_code == "no_duel"
    turn(conn, "d", Duel(npc_id="pfaff"))
    turn(conn, "y", Duel())
    assert status(conn).duel is None and "Wendel Pfaff beat" in seen(conn)


def test_the_model_starts_a_duel_and_each_turn_must_roll(conn):
    setup(conn, "practice_hall", at(3, 16))
    conn.execute("UPDATE npc SET location_id = 'practice_hall' WHERE npc_id = 'pfaff'")
    conn.commit()
    transport = FakeTransport(
        story("Wendel bows mockingly and raises his hand.", [{"type": "duel", "with": "Wendel"}]),
        story("You step left and gather the storm in your palm.", [], roll={
            "skill": "Force", "difficulty": "average", "against": "Wendel Pfaff", "reason": "Push him off the line",
            "duration": "moment", "win": "nothing", "item": None, "source": None, "loss": False, "formula": None}),
    )
    master = teller(conn, transport)
    master.play("t1", "I challenge Wendel to a duel.")
    assert status(conn).duel is not None
    master.play("t2", "I step aside and strike.")
    assert "propose the roll (rule 15)" in transport.prompts()[-1]
    assert status(conn).open_roll is not None
