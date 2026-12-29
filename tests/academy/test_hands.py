"""Laying hands on someone (decision 299): a body roll, and a success at a wrong stays a wrong."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, SURE, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_backstop import attitude
from tests.academy.test_edges import alone_with
from tests.helpers import FakeTransport
from valar import queries
from valar.said import after_hidden
from valar.turn_pipeline import laid_hands


def points(conn):
    return conn.execute("SELECT COALESCE(SUM(points), 0) FROM circle_points WHERE circle_id = 'ironwind'").fetchone()[0]


def known(conn, text):
    return any(text in f.text for f in queries.facts(conn, campaign_id=CAMPAIGN, player_id=PLAYER))


def with_grete(conn, *others):
    alone_with(conn, "sommerfeld", *others)
    conn.execute("UPDATE player SET circle = 'ironwind'")
    conn.execute("UPDATE npc SET secret = 'She sells exam papers to the League.' WHERE npc_id = 'sommerfeld'")


def test_a_grope_is_rolled_on_the_body_and_its_success_wins_no_favour_and_no_secret(conn):
    with_grete(conn)
    before = attitude(conn, "sommerfeld")
    transport = FakeTransport(
        story("You reach for her as she turns toward the stair.",
              roll={"skill": "Persuasion", "difficulty": "average", "reason": "whether she lets it happen",
                    "against": "Grete Sommerfeld"}),
        story("Your hand lands. She goes very still, and then she smiles at you.",
              [{"type": "bond", "who": "Grete Sommerfeld", "memory": "Liked the boldness.", "attitude": "better"}]))
    master = teller(conn, transport)
    master.play("t1", "Grab grete Sommerfell and grope her ass")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll.skill_id == "SKILL-401"
    master.roll("t2", 20)
    assert attitude(conn, "sommerfeld") == max(-2, before - 1)
    assert not known(conn, "exam papers")
    assert points(conn) == -20  # she is a prefect, and took nothing herself


def test_words_still_win_a_secret(conn):
    with_grete(conn)
    transport = FakeTransport(
        story("You lower your voice and ask her what she is really doing for the League.",
              roll={"skill": "Persuasion", "difficulty": "average", "reason": "she tells you",
                    "against": "Grete Sommerfeld"}),
        story("She looks at you a long moment and then tells you, very quietly."))
    master = teller(conn, transport)
    master.play("t1", "I ask Grete what she is hiding.")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll.skill_id == "SKILL-301"
    master.roll("t2", 20)
    assert known(conn, "exam papers") and points(conn) == 0


@pytest.mark.parametrize("words", ["I flatter Grete a little.", "I press her to let me off the detention.",
                                   "I lean back and say: \"Fuck off, Grete.\""])
def test_flattery_and_cheek_win_no_secret(conn, words):
    """The bench told it: a teacher gave away in class whom he works for, because an insult was rolled as Persuasion and won (400)."""
    with_grete(conn)
    transport = FakeTransport(
        story("She looks at you with one eyebrow raised.",
              roll={"skill": "Persuasion", "difficulty": "average", "reason": "how she takes it", "against": "Grete Sommerfeld"}),
        story("The corner of her mouth moves. “Go on, then.”"))
    master = teller(conn, transport)
    master.play("t1", words)
    master.roll("t2", 20)
    assert not known(conn, "exam papers") and "exam papers" not in transport.requests[-1]["body"]["messages"][-1]["content"]


@pytest.mark.parametrize("words, sought", [
    ("I press Kaltenbach about the count.", True), ("“Tell me the truth, Casimir.”", True), ("“You are lying to me.”", True),
    ("I try to get her to talk.", True), ("I read him.", True), ("What are you up to?", True), ("What do you know about the fire?", True),
    ("I tell Ida the truth: I am lost.", False), ("I read Ida my letter.", False), ("I hide behind the shelves.", False),
    ("I press him for a loan.", False), ("I look up to him.", False), ("I admit it.", False), ("I keep quiet.", False),
])
def test_what_is_after_something_hidden(words, sought):
    assert after_hidden(words) is sought


def test_a_slap_that_needs_no_roll_is_still_answered(conn):
    with_grete(conn, "pfaff")
    before = attitude(conn, "pfaff")
    teller(conn, FakeTransport(story("Your palm cracks across Wendel's cheek. He does not see it coming.",
                                     [{"type": "bond", "who": "Wendel Pfaff", "memory": "Laughed it off.",
                                       "attitude": "same"}], die=SURE))).play("t1", "I slap Wendel.")
    assert attitude(conn, "pfaff") == max(-2, before - 1) and points(conn) == -20


def test_an_assault_never_earns_points_whoever_admires_it(conn):
    with_grete(conn, "pfaff")
    teller(conn, FakeTransport(story("Your fist lands. \"Five for nerve,\" says Grete.",
                                     [{"type": "points", "by": "Grete Sommerfeld", "amount": 5, "reason": "nerve"}], die=SURE))
           ).play("t1", "I punch Wendel.")
    assert points(conn) == -20


def test_without_anyone_in_charge_nobody_takes_points(conn):
    alone_with(conn, "pfaff")
    conn.execute("UPDATE player SET circle = 'ironwind'")
    teller(conn, FakeTransport(story("Your palm cracks across Wendel's cheek in the empty library.", die=SURE))).play(
        "t1", "I slap Wendel.")
    assert attitude(conn, "pfaff") < 1 and points(conn) == 0


def test_the_words_that_lay_hands_on_someone():
    here = {"sommerfeld": "Grete Sommerfeld", "kaltenbach": "Magister Kaltenbach"}
    assert laid_hands("I grab Grete's bum", here) == {"sommerfeld": "I grab Grete's bum"}
    assert laid_hands("I punch Kaltenbach", here) == {"kaltenbach": "I punch Kaltenbach"}
    assert laid_hands("I ask Grete about the feast", here) == {}
    # a touch that was not rolled may be wanted; only a contest (a roll against them) makes it unwanted
    assert laid_hands("I grab Grete by the arm", here) == {}
    assert laid_hands("I kiss Kaltenbach", here) == {}
    # words that only look like blows
    assert laid_hands("I hit on Grete all evening", here) == {}
    assert laid_hands("I strike up a talk with Kaltenbach", here) == {}
    assert laid_hands("I'm a bit scared of Grete", here) == {}


def test_a_welcome_touch_that_is_not_rolled_costs_nothing(conn):
    with_grete(conn, "pfaff")
    before = attitude(conn, "pfaff")
    teller(conn, FakeTransport(story("Wendel takes your hand and holds it a moment longer than he needs to.",
                                     [{"type": "bond", "who": "Wendel Pfaff", "memory": "She took his hand.",
                                       "attitude": "better"}]))).play("t1", "I take Wendel's offered hand and squeeze it.")
    assert attitude(conn, "pfaff") >= before and points(conn) == 0


def test_a_null_amount_is_no_money_and_an_unknown_change_is_left_out():
    """The law bench crashed on "amount": null; "idea_note" failed whole replies (decision 299)."""
    from valar import rules
    from valar.changes import StoryReply
    assert rules.parse_money(None) == 0
    reply = StoryReply.model_validate({"text": "x" * 80, "changes": [
        {"type": "idea_note", "text": "?"},
        {"type": "receive", "giver": "Traudel Kemp", "amount": None, "reason": "change"},
        {"type": "borrow", "lender": "Casimir", "amount": "3 Groschen", "due": "by the end of next week at the latest",
         "terms": "y" * 300}]})
    assert [c.type for c in reply.changes] == ["receive", "borrow"]
    assert reply.changes[0].amount == 0 and len(reply.changes[1].terms) == 120
