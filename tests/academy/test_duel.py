"""Duels (decision 268): best of three exchanges, each a real roll."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_threads import at, seen, setup
from tests.helpers import FakeTransport
from valar import invariants, queries, said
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
    assert "propose the roll and stop at the run-up" in transport.prompts()[-1]
    assert status(conn).open_roll is not None


FIGHT_ME = "“Casimir, you talk a lot. Fight me, here and now, before witnesses.”"  # decision 396


@pytest.mark.parametrize("text, dares", [
    (FIGHT_ME, True), ("I challenge Casimir to a duel.", True), ("I challenge him.", True), ("“Duel me tonight.”", True),
    ("“Let's settle this with wands.”", True), ("“Draw your wand, Dornhagen.”", True), ("I demand satisfaction.", True),
    ("I ask Casimir whether he would duel with me.", True), ("I challenge her opinion of the war.", False),
    ("I ask Weil about the last duel.", False), ("“I won't fight you.”", False), ("“Face me when I talk to you.”", False),
    ("I watch the duel with Ida.", False), ("I tell Ida about my duel with Casimir.", False), ("I step aside and strike.", False),
])
def test_what_words_are_a_challenge(text, dares):
    assert said.challenges(text) is dares


@pytest.mark.parametrize("told, on", [
    ("[[Casimir von Dornhagen]]“I see no reason to deny you.” He draws his wand.", True),
    ("[[Casimir von Dornhagen]]“Fight you? Here and now? But if you insist, I suppose I can oblige.”", True),
    ("[[Casimir von Dornhagen]]“Not today, farm boy.” He turns back to his friends.", False),
    ("Casimir raises his wand, but Magister Kaltenbach steps between you and forbids it.", False),
    ("Casimir looks you over from head to foot and says nothing for a while.", False),
])
def test_a_challenge_taken_up_in_the_story_is_a_duel(conn, told, on):
    setup(conn, "practice_hall", at(3, 16))
    conn.execute("UPDATE npc SET location_id = 'practice_hall' WHERE npc_id = 'dornhagen'")
    conn.commit()
    transport = FakeTransport(story(told))
    teller(conn, transport).play("t1", FIGHT_ME)
    assert (status(conn).duel is not None) is on and status(conn).open_roll is None
    assert "challenge someone to a formal duel" in transport.requests[0]["body"]["messages"][-1]["content"]


def test_the_storyteller_hears_who_took_the_exchange_and_who_won(conn):  # decision 396
    setup(conn, "practice_hall", at(3, 16))
    conn.execute("UPDATE npc SET location_id = 'practice_hall' WHERE npc_id = 'pfaff'")
    conn.commit()
    push = {"skill": "Force", "difficulty": "average", "against": "Wendel Pfaff", "reason": "Push him off the line",
            "duration": "moment", "win": "nothing", "item": None, "source": None, "loss": False, "formula": None}
    transport = FakeTransport(story("Wendel bows mockingly.", [{"type": "duel", "with": "Wendel"}]),
                              story("You gather the storm in your palm.", roll=push), story("He slips past it and you feel sand between your teeth."),
                              story("You gather the storm once more, lower this time.", roll=push), story("You lie on your back and look at the beams of the hall."))
    master = teller(conn, transport)
    master.play("t1", "I challenge Wendel to a duel.")
    master.play("t2", "I push him.")
    master.roll("r2", 2)
    told = transport.requests[2]["body"]["messages"][-1]["content"]
    assert "This exchange goes to Wendel Pfaff; the duel stands 0 to 1" in told and "duel is decided" not in told
    master.play("t3", "I push him again.")
    master.roll("r3", 2)
    told = transport.requests[4]["body"]["messages"][-1]["content"]
    assert "The duel is decided, 0 to 2: Wendel Pfaff wins it, the character is beaten" in told
    assert status(conn).duel is None
