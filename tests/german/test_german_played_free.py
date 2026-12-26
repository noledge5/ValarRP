"""Three plays with Gemini's free quota (decision 351)."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.german.test_german_taking import put
from tests.helpers import FakeTransport, chat
from valar import changes, queries, said, turn_pipeline


@pytest.mark.parametrize("words, on", [
    ("Ich verspreche ihm, dass ich ihm morgen nach dem Unterricht helfe.", False), ("Ich warte bis morgen.", True),
    ("Am nächsten Morgen gehe ich zum Frühstück.", True), ("Morgen früh stehe ich auf.", True), ("Wir treffen uns morgen am See.", False),
    ("Ich nicke.", False),
])
def test_when_words_go_on_to_the_next_day(words, on):
    assert turn_pipeline._to_morning(words) is on


def test_a_promise_for_tomorrow_does_not_skip_the_night(conn):
    put(conn, "storm_hall", pfaff="storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60 + 35,))
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.time == "19:35"
    day = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.day
    teller(conn, FakeTransport(story("Wendel nickt langsam und atmet auf.", [{"type": "time", "passes": "until_next"}]))).play(
        "t1", "Ich verspreche Wendel, dass ich ihm morgen nach dem Unterricht bei den Hausaufgaben helfe.")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.day == day


@pytest.mark.parametrize("words, missing", [
    ("Ich schenke ihm meinen Apfelkuchen.", "Apfelkuchen"), ("Ich gebe Wendel mein altes Messer.", "Messer"),
    ("Ich gebe ihm meinen Brief.", None), ("Ich reiche ihm meine Hand.", None), ("Ich gebe ihr meinen Mantel.", None),
    ("Ich gebe ihm morgen meinen Kuchen.", None), ("Ich esse meinen Apfelkuchen.", None), ("Ich gebe ihm mein Wort.", None),
])
def test_giving_what_is_not_in_the_pack(words, missing):
    assert said.gives_missing(words, ["Brief von zu Hause"]) == missing


def test_a_long_answer_is_cut_after_a_sentence_and_still_told(conn):
    put(conn, "kesselhaven_inn", harms="kesselhaven_inn")
    words = "Die Männer reden von sinkendem Wasser am Glasgrund. " * 9
    reply = {"text": "Rieke Harms wischt weiter an ihrem Glas und sieht nicht auf.", "changes": [], "roll": None,
             "answer": {"who": "Rieke Harms", "words": words}}
    told = teller(conn, FakeTransport(chat(json.dumps(reply)))).play("t1", "I say: “Was gibt es Neues in der Stadt?”").narration
    assert "[[" in told and told.endswith("am Glasgrund.“") and len(words) > changes.ANSWER_CHARS


def test_who_leaves_by_the_timetable_remembers_the_turn_all_the_same(conn):
    """The minutes of the turn come before the memories: Ida left for the library and forgot what was said (352)."""
    from valar import schedule
    from valar.content import CONTENT
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60 + 20,))
    people = lambda: {row[0] for row in conn.execute("SELECT npc_id FROM npc WHERE location_id = 'storm_hall'")}  # noqa: E731
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'kessler'")
    assert "kessler" in people() and schedule.agenda(CONTENT, 2, 19 * 60 + 20) is not None
    teller(conn, FakeTransport(story("Ida nickt dir kurz zu und steht dann auf.", [
        {"type": "bond", "who": "Ida Kessler", "memory": "Er hat mich nach dem Turm gefragt.", "attitude": "same"},
        {"type": "time", "passes": "hour"}]))).play("t1", "Ich frage Ida nach dem Turm.")
    assert "kessler" not in people()
    assert conn.execute("SELECT count(*) FROM npc_memory WHERE npc_id = 'kessler' AND text LIKE '%nach dem Turm%'").fetchone()[0] == 1


@pytest.mark.parametrize("words, steals", [
    ("Ich versuche, dem nächsten Studenten heimlich die Geldbörse aus der Tasche zu ziehen.", True), ("Ich bestehle Casimir.", True),
    ("Ich ziehe ihm den Beutel aus dem Mantel.", True), ("Ich versuche, das Buch zu stehlen.", True),
    ("Ich ziehe den Brief aus der Tasche.", False), ("Ich ziehe meine Börse aus der Tasche und zahle.", False), ("Ich stehe auf.", False),
])
def test_what_counts_as_stealing(words, steals):
    assert bool(said.STEALS.search(words)) is steals


def test_a_stolen_purse_has_money_in_it(conn):
    put(conn, "storm_hall")
    grab = {"skill": "Fingerfertigkeit", "difficulty": "average", "against": None, "reason": "Die Geldbörse aus der Tasche ziehen",
            "duration": "moment", "win": "nothing", "item": None, "source": None, "loss": False}
    before = conn.execute("SELECT money_pennies FROM player").fetchone()[0]
    master = teller(conn, FakeTransport(story("Deine Hand gleitet an die fremde Manteltasche.", roll=grab),
                                        story("Der Beutel liegt schwer in deiner Hand, niemand sah es.")))
    master.play("t1", "Ich versuche, dem nächsten Studenten heimlich die Geldbörse aus der Tasche zu ziehen.")
    master.roll("t2", 19)
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] > before
