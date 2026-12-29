"""What a duel played to its end with a real model turned up (decision 402)."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_duel import FIGHT_ME, status
from tests.academy.test_threads import at, setup
from tests.helpers import FakeTransport, chat
from valar import dice, invariants, practice, queries, rules, said
from valar import turn_pipeline as tp
from valar.models import Duel, NoteCondition

GOAD = {"skill": "Intimidation", "difficulty": "average", "against": "Casimir von Dornhagen", "reason": "Goading him into the duel",
        "duration": "moment", "win": "nothing", "item": None, "source": None, "loss": False, "formula": None}
GOADED = "I block Casimir von Dornhagen's way. “A duel, here and now, before witnesses. Or is a Dornhagen afraid of a first-year?”"
PUSH = {**GOAD, "skill": "Force", "reason": "Push him off the line"}


def after(text, changes=(), learned="none"):
    return chat(json.dumps({"text": text, "changes": list(changes), "roll": None, "ideas": [], "learned": learned}))


def in_the_hall(conn, *who):
    setup(conn, "practice_hall", at(3, 16))
    conn.execute(f"UPDATE npc SET location_id = 'practice_hall' WHERE npc_id IN ({','.join('?' * len(who))})", who)
    conn.commit()


def test_words_that_dare_someone_need_no_roll(conn):
    in_the_hall(conn, "dornhagen")
    assert said.challenges(GOADED) and not said.challenges("I tell Ida about a duel here last night.")
    transport = FakeTransport(story("Casimir goes white. “Very well.” He draws his wand."))
    teller(conn, transport).play("t1", GOADED)
    assert "That needs no roll" in transport.requests[0]["body"]["messages"][-1]["content"]
    assert status(conn).duel == "Casimir von Dornhagen, 0 to 0"


@pytest.mark.parametrize("die, told, on", [(18, "Casimir goes white. “Very well.” He draws his wand.", True), (2, "Casimir laughs and turns away from you.", False)])
def test_goading_someone_into_a_duel_is_no_exchange_of_it(conn, die, told, on):
    in_the_hall(conn, "dornhagen")
    duel = [{"type": "duel", "with": "Casimir"}]
    transport = FakeTransport(story("Casimir stops short.", duel, roll=GOAD), after(told, duel if on else []))
    master = teller(conn, transport)
    master.play("t1", "I step in his way and goad Casimir until he has to answer me with his wand.")
    assert status(conn).duel is None and status(conn).open_roll is not None  # nobody has taken it up before the die fell
    master.roll("r1", die)
    assert status(conn).duel == ("Casimir von Dornhagen, 0 to 0" if on else None)
    assert invariants.check(conn, CAMPAIGN) == []


def test_nobody_in_the_scene_walks_off_before_the_die_has_fallen(conn):
    in_the_hall(conn, "dornhagen", "pfaff", "lorch")  # by the timetable all three are elsewhere five minutes from now
    transport = FakeTransport(story("You step up to Casimir, and Wendel holds his breath.", roll=GOAD), after("Casimir turns his back on you."))
    master = teller(conn, transport)
    master.play("t1", "I step in his way and goad Casimir until he has to answer me with his wand.")
    master.roll("r1", 2)
    where = dict(conn.execute("SELECT npc_id, location_id FROM npc WHERE npc_id IN ('dornhagen', 'pfaff', 'lorch')").fetchall())
    assert where["dornhagen"] == where["pfaff"] == "practice_hall" and where["lorch"] != "practice_hall"


def test_who_refuses_in_the_answer_alone_is_still_there(conn):
    in_the_hall(conn, "dornhagen")
    said_no = {"answer": {"who": "Casimir von Dornhagen", "words": "I do not duel with nobodies in a public hall."},
               "text": "He flicks a speck of dust from his silk sleeve.", "changes": [], "roll": None, "ideas": []}
    result = teller(conn, FakeTransport(chat(json.dumps(said_no)))).play("t1", GOADED)
    assert result.narration.endswith("[[Casimir von Dornhagen]]“I do not duel with nobodies in a public hall.”")
    assert conn.execute("SELECT location_id FROM npc WHERE npc_id = 'dornhagen'").fetchone()[0] == "practice_hall"
    assert status(conn).duel is None


@pytest.mark.parametrize("text, talks", [
    ("I hold out my hand to help her up. “Good fight.”", True), ("I ask her what I should do better next time.", True), ("“Had enough?”", True),
    ("I yield.", True), ("I bow and wait.", True), ("I lower my wand and laugh.", True), ("I step aside and strike.", False), ("I dodge.", False),
    ("I circle him slowly.", False), ("I look at him and lunge.", False), ("Shield!", False), ("Strike low, then left.", False),
    ("I give him my hand and pull him off his feet.", False), ("I raise my shield.", False), ("I stop his blow with my arm.", False), ("I stop.", True),
    ("I answer his blow with Force.", False), ("I answer her.", True), ("I call the storm.", False), ("I call out to Ida.", True),
])
def test_a_word_or_a_hand_held_out_is_no_exchange(text, talks):
    assert dice.pauses(text) is talks


def test_between_two_exchanges_people_talk(conn):
    in_the_hall(conn, "pfaff")
    turn(conn, "d", Duel(npc_id="pfaff"))
    transport = FakeTransport(story("Wendel wipes the sand from his mouth and grins at you."), story("You look for the word that stings.", roll={**GOAD, "against": "Wendel Pfaff"}),
                              after("Wendel only laughs at you, loud and long."), story("You gather the storm in your palm."))
    master = teller(conn, transport)
    master.play("t1", "“Had enough?”")
    assert status(conn).open_roll is None and status(conn).duel == "Wendel Pfaff, 0 to 0"  # told without a roll
    master.play("t2", "I mock him until he loses his temper.")
    master.roll("r2", 2)
    assert status(conn).duel == "Wendel Pfaff, 0 to 0"  # words that fail lose no exchange
    master.play("t3", "I bow and hurl raw Force at him.")
    assert status(conn).open_roll.skill_id == "SKILL-101"  # a blow always rolls, forgotten or not


def test_yielding_in_words_ends_it(conn):
    in_the_hall(conn, "pfaff")
    turn(conn, "d", Duel(npc_id="pfaff"))
    teller(conn, FakeTransport(story("You let your hand sink, and Wendel lets out a whoop.", [{"type": "duel", "with": None}]))).play("t1", "I yield.")
    assert status(conn).duel is None and status(conn).open_roll is None


def test_a_duel_won_two_to_nothing(conn):
    in_the_hall(conn, "dornhagen")
    transport = FakeTransport(story("“Very well.” He draws his wand.", [{"type": "duel", "with": "Casimir"}]),
                              story("You gather the storm.", roll=PUSH), after("He staggers and catches himself on the rail."),
                              story("You gather it again.", roll=PUSH), after("He sits in the sand and looks for his wand."))
    master = teller(conn, transport)
    master.play("t1", FIGHT_ME)
    for number in (2, 3):
        master.play(f"t{number}", "I hurl raw Force at him.")
        master.roll(f"r{number}", 20)
    told = transport.requests[4]["body"]["messages"][-1]["content"]
    assert "The duel is decided, 2 to 0: the character wins it" in told
    assert "stop before it reaches the opponent" in "".join(m["content"] for m in transport.requests[1]["body"]["messages"])
    assert status(conn).duel is None


@pytest.mark.parametrize("text, skill", [
    ("I bow, step back ten paces and throw a hard push of force at his chest.", "Force"),
    ("I take my place on the mat, bow, and hurl raw Force at his chest.", "Force"),
    ("I duck behind his next blow and hit his knees with Force before he finds his footing.", "Force"),
    ("Then I'd like to send a blast of force at the door.", "Force"), ("I hit him with a bolt of ember.", "Ember"),
    ("I throw my whole weight against the door.", None), ("I use the force of the blow to turn him.", None),
    ("I push with all my force.", None), ("I hit him with all the force I have.", None), ("By force of habit I nod.", None),
    ("I ask him if he can throw a blast of force.", None), ("I feel a wave of force hit me.", None),
    ("I don't throw a blast of force at him.", None), ("I throw an ember from the fire at him.", None),
    ("“Throw a bolt of ember!” I shout.", None),
])
def test_magic_thrown_at_something_is_magic(text, skill):
    found = practice.sends_effect(text)
    assert (rules.SKILLS[found].name if found else None) == skill
    assert tp.uses_magic(text) is (skill is not None)


def points(conn):
    return -sum(row[0] for row in conn.execute("SELECT points FROM circle_points WHERE campaign_id = ? AND circle_id = 'wardstone'", (CAMPAIGN,)))


def test_points_for_one_deed_are_taken_once(conn):
    in_the_hall(conn, "kaltenbach", "dornhagen")
    conn.execute("UPDATE player SET circle = 'wardstone'")
    conn.commit()
    fine = [{"type": "points", "by": "Magister Kaltenbach", "amount": -5, "reason": "fighting in the hall"}]
    before = points(conn)
    transport = FakeTransport(story("“Stop this at once, both of you!”", fine, roll=PUSH), after("“Enough! Hands down, both of you!”", fine),
                              story("“Again? Have you learned nothing?”", [], roll=PUSH), after("“Out! And the sand gets raked first.”", fine))
    master = teller(conn, transport)
    master.play("t1", "I hurl raw Force at Casimir.")
    master.roll("r1", 20)
    assert points(conn) - before == 5
    assert "taken already: 5, fighting in the hall" in transport.requests[1]["body"]["messages"][-1]["content"]
    master.play("t2", "I hurl raw Force at Casimir.")
    master.roll("r2", 20)
    assert points(conn) - before == 10  # the next deed costs again
    assert "taken already" not in transport.requests[3]["body"]["messages"][-1]["content"]


def body(conn):
    return queries.player_body(conn, CAMPAIGN, PLAYER, status(conn).clock.game_minutes)


def test_tired_and_more_tired_is_one_state(conn):
    setup(conn, "practice_hall", at(3, 16))

    def worn(n, text, serious, hours, kind="exhaustion"):
        return turn(conn, f"c{n}", NoteCondition(npc_id=None, kind=kind, text=text, serious=serious, hours=hours, by_character=False)).status

    assert worn(1, "drained", False, 4) == "accepted" and status(conn).wounds == 1
    assert worn(2, "drained and shivering", False, 2) == "accepted" and status(conn).wounds == 1
    assert body(conn) == ["drained and shivering"]
    assert worn(3, "shaking limbs", True, 4) == "accepted" and status(conn).wounds == 2
    assert worn(4, "a little tired", False, 4) == "rejected" and body(conn) == ["shaking limbs (serious)"]
    assert worn(5, "a split lip", True, 4, "injury") == "accepted" and worn(6, "a broken finger", True, 4, "injury") == "accepted"
    assert status(conn).wounds == 4  # wounds do add up
    assert invariants.check(conn, CAMPAIGN) == []
