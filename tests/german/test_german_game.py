"""A German game played with German words (decisions 310, 312, 313)."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_edges import alone_with
from tests.helpers import FakeTransport
from valar import queries, turn_pipeline
from valar.setting import SETTING


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def asked(transport, n=0):
    return transport.requests[n]["body"]["messages"]


def test_the_game_is_german():
    assert SETTING.rules.language == "German"


def test_a_blow_is_noticed_and_the_die_is_asked_for(conn):
    alone_with(conn, "dornhagen")
    transport = FakeTransport(story("Du holst aus, und er sieht dich an.", roll={"skill": "Athletik", "difficulty": "average", "reason": "ihn treffen",
                                                             "against": "Casimir von Dornhagen"}))
    teller(conn, transport).play("t1", "Ich schlage Casimir ins Gesicht.")
    assert "lays hands on Casimir von Dornhagen: the die decides" in asked(transport)[1]["content"]
    assert status(conn).open_roll.skill_id == "SKILL-401"


def test_him_is_the_only_one_here(conn):
    alone_with(conn, "dornhagen")
    transport = FakeTransport(story("Du holst aus und triffst ihn hart."))
    teller(conn, transport).play("t1", "Ich schlage ihn.")
    assert "lays hands on Casimir von Dornhagen" in asked(transport)[1]["content"]
    transport = FakeTransport(story("Ihr redet eine Weile darüber."))
    teller(conn, transport).play("t2", "Ich schlage ihm einen Handel vor.")
    assert "lays hands on" not in asked(transport)[1]["content"]


def test_leaving_someone_in_peace_is_no_magic(conn):
    transport = FakeTransport(story("Du gehst weiter und siehst dich um."))
    result = teller(conn, transport).play("t1", "Ich lasse sie in Ruhe und schaue mich um.")
    assert result.narration == "Du gehst weiter und siehst dich um." and len(transport.requests) == 1
    assert "The character uses magic in this turn" not in asked(transport)[1]["content"]
    assert turn_pipeline.uses_magic("Ich wirke Ruhe auf das Pferd")


def test_going_to_bed_in_the_evening_is_sleep(conn):
    conn.execute("UPDATE player SET circle = 'wardstone', location_id = 'storm_hall'")
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 1560")
    before = status(conn).clock
    transport = FakeTransport(story("Du schläfst ein, und dann ist es hell.",
                                    [{"type": "move", "to": "Wardstone Common Room"}, {"type": "sleep"}]))
    result = teller(conn, transport).play("t1", "Ich gehe ins Bett und schlafe bis zum Morgen.")
    assert status(conn).clock.day > before.day, result.corrections


def test_speech_without_quotation_marks_gets_them_and_the_history_teaches_the_right_form(conn):
    alone_with(conn, "kessler")
    transport = FakeTransport(story("[[Ida Kessler]]Nichts für dich. Sie schließt das Buch."), story("Du nickst, und sie nickt zurück."))
    result = teller(conn, transport).play("t1", "Ich frage Ida, was sie liest.")
    assert result.narration == "[[Ida Kessler]]„Nichts für dich.“ Sie schließt das Buch."
    conn.execute("UPDATE exchange SET narration = '[[Ida Kessler]]Nichts für dich. Sie schließt das Buch.'")  # an old save
    teller(conn, transport).play("t2", "Ich nicke.")
    assert "[[Ida Kessler]]„Nichts für dich.“" in asked(transport, 1)[1]["content"]
    assert "[[Lene Achterberg]]„Punkt acht.“" in asked(transport)[0]["content"]


def test_german_words_bring_a_thread_and_a_page_into_the_scene(conn):
    transport = FakeTransport(story("Sie zuckt mit den Schultern."))
    teller(conn, transport).play("t1", "Ich frage nach den verschwundenen Kristallen und der Kristallgilde.")
    content = asked(transport)[1]["content"]
    assert "The missing crystals" in content and "The Crystal Guild" in content
