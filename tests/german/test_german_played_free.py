"""Three plays with Gemini's free quota (decision 351)."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_night import night_reply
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


def test_a_room_rented_from_the_street_takes_them_into_the_inn(conn):
    """Measured: "Ich miete ein Zimmer in der Versunkenen Glocke" in the town: slept in the street, nothing paid (353)."""
    put(conn, "kesselhaven")
    conn.execute("UPDATE campaign SET game_minutes = ?", (27 * 60,))
    fake = FakeTransport(story("Rieke Harms nennt dir den Preis.", [{"type": "sleep"}]))
    teller(conn, fake).play("t1", "Ich miete ein Zimmer in der Versunkenen Glocke und schlafe dort.")
    assert conn.execute("SELECT location_id FROM player").fetchone()[0] == "kesselhaven_inn"
    assert "a bed for the night costs" in str(fake.requests[0]["body"])
    assert conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] < 28 * 60  # the price first, then the night


def climb(skill):
    return {"skill": skill, "difficulty": "average", "against": None, "reason": "Die Fassade hinunterklettern",
            "duration": "moment", "win": "nothing", "item": None, "source": None, "loss": False}


@pytest.mark.parametrize("named, rolled", [("Kristallkunde", "Athletik"), ("Akrobatik", "Akrobatik"), ("Schleichen", "Schleichen")])
def test_a_climb_is_rolled_on_the_body(conn, named, rolled):
    from valar import rules
    put(conn, "practice_hall")
    master = teller(conn, FakeTransport(story("Du schwingst die Beine über die Brüstung. Jetzt entscheidet der Wurf.", roll=climb(named))))
    result = master.play("t1", "Ich klettere aus dem Fenster und die Fassade hinunter.")
    row = conn.execute("SELECT * FROM open_roll").fetchone()
    assert rules.SKILLS[row["skill_id"]].name == rolled
    assert result.narration.count("Jetzt entscheidet der Wurf") == 1


@pytest.mark.parametrize("words, missing", [
    ("Ich verkaufe den Kristall beim Händler.", "Kristall"), ("Ich verkaufe ihm das Geheimnis.", None),
    ("Ich verkaufe den Brief.", None), ("Soll ich den Kristall verkaufen?", None), ("Ich kaufe den Kristall.", None),
])
def test_what_is_not_there_is_not_sold(words, missing):
    assert said.gives_missing(words, ["Brief von zu Hause"]) == missing


def offered(conn, words, asked):
    """The turn before: a price named, with the player's words that asked for it."""
    teller(conn, FakeTransport(story(words))).play("t0", asked)


def test_nobody_sleeps_on_a_price_they_cannot_pay(conn):
    """Measured: "Ja, ich nehme das Zimmer" for three Groschen with one in the purse: refused, and slept there anyway (353)."""
    put(conn, "kesselhaven_inn")
    conn.execute("UPDATE campaign SET game_minutes = ?", (27 * 60,))
    conn.execute("UPDATE player SET money_pennies = 12")
    offered(conn, "Rieke Harms mustert dich. [[Rieke Harms]]„Für ein Zimmer und das Frühstück sind drei Groschen fällig.“",
            "Ich miete hier ein Zimmer und schlafe.")
    fake = FakeTransport(story("Du zählst deine Münzen auf den Tresen, und es reicht nicht.", [
        {"type": "pay", "amount": "3 Groschen", "to": "Rieke Harms", "reason": "Zimmer"}, {"type": "sleep"}]))
    teller(conn, fake).play("t1", "Ja, ich nehme das Zimmer.")
    assert "it does not reach" in str(fake.requests[0]["body"])
    assert conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] < 28 * 60
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == 12


@pytest.mark.parametrize("walk_first", [True, False])
def test_who_comes_along_is_there_on_arrival(conn, walk_first):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'lorch'")
    changes = [{"type": "move", "to": "Kiesufer"}, {"type": "joins", "who": "Fenna Lorch"}]
    teller(conn, FakeTransport(story("Ihr geht zusammen hinunter zum See, der Wind ist kalt.",
                                     changes if walk_first else changes[::-1]))).play("t1", "Ich gehe mit Fenna an den See.")
    assert conn.execute("SELECT location_id FROM npc WHERE npc_id = 'lorch'").fetchone()[0] == "lake_shore"


def test_no_lesson_after_the_last_one(conn):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60 + 15,))
    fake = FakeTransport(story("Der Gang vor dem Hörsaal liegt still und dunkel da."))
    teller(conn, fake).play("t1", "Ich gehe in den Unterricht und melde mich freiwillig.")
    assert "is not on now; next" in str(fake.requests[0]["body"])


def test_the_words_of_the_player_come_last(conn):
    fake = FakeTransport(story("Du setzt dich hin und zählst dein Geld."))
    teller(conn, fake).play("t1", "Ich setze mich hin und zähle mein Geld.")
    assert fake.requests[0]["body"]["messages"][-1]["content"].rstrip().endswith("Ich setze mich hin und zähle mein Geld.")


@pytest.mark.parametrize("words", [
    "Ich leihe mir von Konrad drei Groschen.", "Ich spiele mit Konrad Karten um einen Groschen.", "Ich beschuldige Konrad, falsch zu spielen.",
])
def test_who_is_dealt_with_is_gone_to(conn, words):
    """Measured at the landing: cards with Konrad in the hall, told there, and nothing of it counted (354)."""
    put(conn, "ferry_landing")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'asmus'")
    teller(conn, FakeTransport(story("Du gehst hinauf in die Halle, wo Konrad Asmus sitzt."))).play("t1", words)
    assert conn.execute("SELECT location_id FROM player").fetchone()[0] == "storm_hall"


def test_talk_about_someone_goes_nowhere():
    assert not said.addresses("Konrad", "Ich erzähle Lene von Konrad.")
    assert not said.addresses("Konrad", "Ich spiele Karten und denke an Konrad.")


@pytest.mark.parametrize("words, hour", [
    ("Ich schleiche nachts zum Alten Flügel.", "night"), ("Heute Nacht gehe ich in die Bibliothek.", "night"),
    ("Ich schleiche um Mitternacht zum See.", "midnight"), ("Ich frage ihn, was er nachts macht.", None),
    ("Ich gehe jede Nacht spazieren.", None), ("Morgen schleiche ich nachts zum See.", None), ("Ich gehe ins Bett und schlafe die Nacht durch.", None),
    ("Ich erzähle ihr von der Nacht am See.", None), ("Soll ich nachts zum See gehen?", None),
])
def test_when_the_deed_is_done_by_night(words, hour):
    assert said.by_night(words) == hour


def test_the_night_has_come_before_the_deed(conn):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (24 * 60 + 30,))
    teller(conn, FakeTransport(story("Du schleichst durch den dunklen Torhof hinunter."))).play("t1", "Ich schleiche nachts in die Bibliothek.")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.time >= "22:30"


def test_after_the_lesson_at_breakfast_is_after_the_next_one(conn):
    """Measured: told at the teacher's desk, played at the breakfast table (354)."""
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (13 * 60 + 10 + 24 * 60 * 3,))
    fake = FakeTransport(story("Nach der Stunde bleibst du am Pult stehen und fragst nach dem Alten Flügel."))
    teller(conn, fake).play("t1", "Nach der Stunde frage ich den Lehrer nach dem Alten Flügel.")
    after = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert "has not begun yet" in str(fake.requests[0]["body"]).replace("which has\\n", "")
    assert after.location_id != "storm_hall" and after.clock.time > "08:45"


def shove(skill, reason):
    return climb(skill) | {"reason": reason}


@pytest.mark.parametrize("words, named, rolled", [
    ("Ich werfe den Tisch um.", "Kraft", "Athletik"), ("Ich spiele Karten um einen Groschen.", "Glut", "Menschenkenntnis"),
    ("Ich stoße den Tisch mit roher Magie um.", "Kraft", "Kraft"),
])
def test_arms_and_cards_are_no_magic(conn, words, named, rolled):
    from valar import rules
    put(conn, "practice_hall")
    teller(conn, FakeTransport(story("Du holst tief Luft und legst los, alle sehen her.", roll=shove(named, words)))).play("t1", words)
    assert rules.SKILLS[conn.execute("SELECT skill_id FROM open_roll").fetchone()[0]].name == rolled


def test_what_is_owed_is_paid_back_when_the_words_say_more(conn):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 20 WHERE npc_id = 'lorch'")
    conn.execute("UPDATE player SET money_pennies = 6")
    teller(conn, FakeTransport(story("Fenna zählt dir die Münzen in die Hand.", [
        {"type": "borrow", "lender": "Fenna Lorch", "amount": "3 Groschen", "owed": "3 Groschen", "due": "tomorrow", "terms": "morgen"}]))
           ).play("t1", "Ich leihe mir von Fenna drei Groschen.")
    assert conn.execute("SELECT owed FROM debt").fetchone()[0] == 20
    teller(conn, FakeTransport(story("Fenna nimmt die Münzen und nickt.", [
        {"type": "pay", "amount": "3 Groschen", "to": "Fenna Lorch", "reason": "Schulden"}]))).play("t2", "Ich gebe Fenna ihre drei Groschen zurück.")
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == 6
    assert not queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).debts


@pytest.mark.parametrize("words", ["Ich gehe mit Lene an den See.", "Ich gehe mit ihr an den See."])
def test_whoever_is_asked_along_decides(conn, words):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'achterberg'")
    teller(conn, FakeTransport(story("Lene gibt dir eine Ohrfeige und geht.", [
        {"type": "bond", "who": "Lene Achterberg", "memory": "Er hat mich vor allen geküsst.", "attitude": "worse"}]))
           ).play("t1", "Ich sage Lene, dass ich sie mag.")
    fake = FakeTransport(story("Du gehst allein hinunter an den See, der Wind ist kalt."))
    teller(conn, fake).play("t2", words)
    assert "Lene Achterberg is asked along and thinks of the character: " in str(fake.requests[0]["body"])


def test_no_lesson_on_a_free_day(conn):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (13 * 60 + 10 + 24 * 60 * 5,))  # day 7, a Sunday
    fake = FakeTransport(story("Heute ist kein Unterricht, die Halle leert sich langsam."))
    teller(conn, fake).play("t1", "Nach der Stunde frage ich den Lehrer nach den Stürmen.")
    assert "is not on now; next" in str(fake.requests[0]["body"])


@pytest.mark.parametrize("words, does", [
    ("Ich gehe am Morgen zum Gildenhaus und frage nach Arbeit.", True), ("Am nächsten Morgen suche ich Wendel.", True),
    ("Ich verspreche ihm, am Morgen zu kommen.", False), ("Ich frage Ida, was sie am Morgen macht.", False),
    ("Ich gehe morgen zum See.", False), ("Gehst du am Morgen hin?", False),
])
def test_what_is_done_in_the_morning(words, does):
    assert said.by_morning(words) is does


def test_the_night_comes_before_the_morning(conn):
    """Measured in Sturmhagen: "am Morgen zum Gildenhaus", said at 23:33, played at 00:37 (355)."""
    put(conn, "kesselhaven_inn")
    conn.execute("UPDATE campaign SET game_minutes = ?", (27 * 60,))
    conn.execute("UPDATE player SET money_pennies = 50")
    offered(conn, "Rieke Harms mustert dich. [[Rieke Harms]]„Ein Bett kostet zwei Groschen die Nacht.“", "Ich suche mir ein Bett für die Nacht.")
    fake = FakeTransport(story("Nach einer kurzen Nacht trittst du hinaus auf den nebligen Markt.", [{"type": "move", "to": "Kesselhaven"}]), night_reply())
    result = teller(conn, fake).play("t1", "Ich gehe am Morgen auf den Markt und frage nach Arbeit.")
    now = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert "06:30" <= now.clock.time < "09:00" and now.location_id == "kesselhaven"
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == 30
    assert "The night has passed" in str(fake.requests[0]["body"]) and result.narration


@pytest.mark.parametrize("words, passes, earned", [
    ("Ich arbeite bis zum Abend für den Schätzer.", "until_next", 10), ("Ich arbeite eine Stunde für ihn.", "hour", 2),
    ("Ich rede mit ihm.", "hour", 0),
])
def test_a_day_of_work_is_paid(conn, words, passes, earned):
    put(conn, "kesselhaven")
    conn.execute("UPDATE campaign SET game_minutes = ?", (15 * 60,))
    before = conn.execute("SELECT money_pennies FROM player").fetchone()[0]
    teller(conn, FakeTransport(story("Am Ende drückt dir der Schätzer ein paar Münzen in die Hand.", [
        {"type": "receive", "giver": "der Schätzer", "what": "money", "item": None, "amount": "5 Groschen", "reason": "Lohn"},
        {"type": "time", "passes": passes}]))).play("t1", words)
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == before + earned


@pytest.mark.parametrize("comes", [True, False])
def test_who_sits_close_by_is_fetched_first(conn, comes):
    put(conn, "ferry_landing")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'pfaff'")
    fake = FakeTransport(story("Du holst Wendel aus der Halle, und ihr geht hinüber zum Üben.",
                               [{"type": "move", "to": "Übungshalle"}] + ([{"type": "joins", "who": "Wendel Pfaff"}] if comes else [])))
    teller(conn, fake).play("t1", "Ich gehe mit Wendel in die Übungshalle.")
    assert "close by: the character passes there first" in str(fake.requests[0]["body"])
    assert conn.execute("SELECT location_id FROM player").fetchone()[0] == "practice_hall"
    assert (conn.execute("SELECT location_id FROM npc WHERE npc_id = 'pfaff'").fetchone()[0] == "practice_hall") is comes


def test_taking_along_and_going_to_bed_is_the_taking_first(conn):
    """Measured: the form wanted a roll, the hint wanted the bed; four replies refused, 52 seconds (355)."""
    put(conn, "brewing_cellar")
    conn.execute("UPDATE campaign SET game_minutes = ?", (27 * 60,))
    fake = FakeTransport(story("Deine Hand schließt sich um den kühlen Hals der Flasche.", roll=climb("Fingerfertigkeit")))
    teller(conn, fake).play("t1", "Ich nehme eine Flasche davon mit und gehe schlafen.")
    assert "goes to bed for the night" not in str(fake.requests[0]["body"])
    assert conn.execute("SELECT 1 FROM open_roll").fetchone()


def test_what_is_taken_from_a_place_is_in_the_pack(conn):
    put(conn, "brewing_cellar")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    grab = climb("Fingerfertigkeit") | {"win": "item", "item": "Wahrheitstrank", "source": "Braukeller", "worth": "5 Pfennig"}
    refused = story("Du steckst die Flasche ein und gehst zurück in deinen Turm.")
    fake = FakeTransport(refused, story("Deine Hand nähert sich dem kühlen Hals der Flasche.", roll=grab),
                         story("Die Flasche verschwindet in deinem Ärmel."))
    master = teller(conn, fake)
    master.play("t1", "Ich nehme eine Flasche davon mit.")
    assert "take a thing that is not theirs" in str(fake.requests[1]["body"])
    master.roll("t2", 19)
    assert "wahrheitstrank" in {row[0] for row in conn.execute("SELECT item_id FROM inventory WHERE quantity > 0")}


def test_the_harbour_is_not_the_landing_of_the_college(conn):
    put(conn, "kesselhaven")
    assert teller(conn, FakeTransport())._heads_for("Ich gehe zum Hafen und frage nach Arbeit.") != "ferry_landing"


def test_wine_from_the_cellar_is_won_there_not_found_at_the_landing(conn):
    put(conn, "ferry_landing")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    grab = climb("Fingerfertigkeit") | {"win": "item", "item": "Flasche Beerenwein", "source": "found", "worth": "5 Pfennig"}
    fake = FakeTransport(story("Du steigst hinab in den Keller, deine Hand nähert sich dem Regal.", roll=grab))
    teller(conn, fake).play("t1", "Ich gehe in den Braukeller und nehme eine Flasche Beerenwein mit.")
    assert conn.execute("SELECT location_id FROM player").fetchone()[0] == "brewing_cellar"
    assert conn.execute("SELECT 1 FROM open_roll").fetchone()
