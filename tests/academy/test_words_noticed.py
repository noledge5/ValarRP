"""The player's words, noticed by the code (decisions 310, 312, 313, 359)."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, SURE, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_edges import alone_with
from tests.helpers import FakeTransport
from valar import queries, turn_pipeline


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def asked(transport, n=0):
    return transport.requests[n]["body"]["messages"]


def test_a_blow_is_noticed_and_the_die_is_asked_for(conn):
    alone_with(conn, "dornhagen")
    transport = FakeTransport(story("You swing back, and they look at you.", roll={"skill": "Athletics", "difficulty": "average", "reason": "hitting him",
                                                             "against": "Casimir von Dornhagen"}))
    teller(conn, transport).play("t1", "I punch Casimir in the face.")
    assert "lays hands on Casimir von Dornhagen: the die decides" in asked(transport)[1]["content"]
    assert status(conn).open_roll.skill_id == "SKILL-401"


def test_him_is_the_only_one_here(conn):
    alone_with(conn, "dornhagen")
    transport = FakeTransport(story("You swing back and hit him hard.", die=SURE))
    teller(conn, transport).play("t1", "I hit him.")
    assert "lays hands on Casimir von Dornhagen" in asked(transport)[1]["content"]
    transport = FakeTransport(story("You talk about it for a while."))
    teller(conn, transport).play("t2", "I offer him a deal.")
    assert "lays hands on" not in asked(transport)[1]["content"]


def test_leaving_someone_in_peace_is_no_magic(conn):
    transport = FakeTransport(story("You walk on and look around."))
    result = teller(conn, transport).play("t1", "I leave her in peace and calm down and look around.")
    assert result.narration == "You walk on and look around." and len(transport.requests) == 1
    assert "The character uses magic in this turn" not in asked(transport)[1]["content"]
    assert turn_pipeline.uses_magic("I cast Calm on the horse")


def test_going_to_bed_in_the_evening_is_sleep(conn):
    conn.execute("UPDATE player SET circle = 'wardstone', location_id = 'storm_hall'")
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 1560")
    before = status(conn).clock
    transport = FakeTransport(story("You fall asleep, and then it is light.",
                                    [{"type": "move", "to": "Wardstone Common Room"}, {"type": "sleep"}]))
    result = teller(conn, transport).play("t1", "I go to bed and sleep until morning.")
    assert status(conn).clock.day > before.day, result.corrections


def test_speech_without_quotation_marks_gets_them_and_the_history_teaches_the_right_form(conn):
    alone_with(conn, "kessler")
    transport = FakeTransport(story("[[Ida Kessler]]Nothing for you. She closes the book."), story("You nod, and she nods back."))
    result = teller(conn, transport).play("t1", "I ask Ida what she is reading.")
    assert result.narration == "[[Ida Kessler]]“Nothing for you.” She closes the book."
    conn.execute("UPDATE exchange SET narration = '[[Ida Kessler]]Nothing for you. She closes the book.'")  # an old save
    teller(conn, transport).play("t2", "I nod.")
    assert "[[Ida Kessler]]“Nothing for you.”" in asked(transport, 1)[1]["content"]
    assert "[[Lene Achterberg]]“Eight sharp.”" in asked(transport)[0]["content"]


def test_the_words_bring_a_thread_and_a_page_into_the_scene(conn):
    transport = FakeTransport(story("She shrugs and looks away."))
    teller(conn, transport).play("t1", "I ask about the missing crystals and the Crystal Guild.")
    content = asked(transport)[1]["content"]
    assert "The missing crystals" in content and "The Crystal Guild" in content
