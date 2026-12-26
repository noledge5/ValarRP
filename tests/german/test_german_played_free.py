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
