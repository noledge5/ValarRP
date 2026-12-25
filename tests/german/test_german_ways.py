"""The player's words set out for a place, and the character arrives there (decision 318)."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.german.test_german_places import put, status
from tests.helpers import FakeTransport, chat
from valar import changes, queries, speech, turn_pipeline
from valar.llm import ModelError
from valar.web import left_a_turn


def at(conn, place, day_minutes, circle="wardstone"):
    put(conn, place)
    conn.execute("UPDATE player SET circle = ? WHERE campaign_id = ?", (circle, CAMPAIGN))
    conn.execute("UPDATE campaign SET game_minutes = ? WHERE campaign_id = ?", (day_minutes, CAMPAIGN))


DAY = 21 * 60  # day 2, 15:00 (the game begins on day 1 at 18:00)
NIGHT = 28 * 60  # day 2, 22:00


@pytest.mark.parametrize("words, place", [
    ("Ich gehe mit Ida zum See spazieren.", "lake_shore"), ("Ich schlendere in den Hof und sehe mich um.", "sturmfels"),
    ("Ich nehme Ida mit in die Sturmhalle.", "storm_hall"), ("Ich laufe zum Sturmturm.", "storm_tower"),
    ("Ich mache mich auf den Weg zum Seetor.", "ferry_landing"),
    ("Ich gehe morgen zum See.", None), ("Ich frage Ida, ob sie mit zum See geht.", None), ("Ich schaue aus dem Fenster auf den See.", None),
    ("Ich gehe nicht in die Sturmhalle.", None), ("„Gehen wir zum See?“, frage ich.", None), ("Wenn Ida kommt, gehe ich zum See.", None),
    ("Ich erzähle Ida vom See.", None), ("Ich gehe auf Ida zu.", None),
    ("Ich gehe zum Alten Flügel und sehe mir die Tür an.", "sturmfels"),
])
def test_where_the_words_set_out_for(conn, words, place):
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")  # beside them: no need to go to her (336)
    assert teller(conn, FakeTransport())._heads_for(words) == place


def test_the_code_goes_there_when_the_reply_forgets_the_move(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("Du gehst die Stufen hinunter, und der Kies knirscht."))
    teller(conn, transport).play("t1", "Ich gehe zum See.")
    assert "set out for Kiesufer" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == "lake_shore"


def test_another_move_of_the_reply_counts(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("Dir ist kalt, und du drehst um zum Krankensaal.", [{"type": "move", "to": "Krankensaal"}]))
    teller(conn, transport).play("t1", "Ich gehe zum See.")
    assert status(conn).location_id == "infirmary"


def test_a_stop_on_the_way_is_the_way(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("Du trittst in den Hof hinaus, der Wind ist kalt.", [{"type": "move", "to": "Gate Court"}]))
    teller(conn, transport).play("t1", "Ich gehe zum See.")
    assert status(conn).location_id == "lake_shore"


def test_going_to_bed_ends_the_day_when_the_reply_forgets_it(conn):
    at(conn, "storm_hall", DAY + 5 * 60)  # 20:00
    transport = FakeTransport(story("Du steigst die Treppe hinauf und löschst die Kerze."))
    teller(conn, transport).play("t1", "Ich gehe schlafen.")
    assert "goes to bed for the night" in transport.requests[0]["body"]["messages"][1]["content"]
    now = status(conn)
    assert (now.location_id, now.clock.day, now.clock.time) == ("wardstone_room", 3, "06:30")


def test_in_the_evening_nobody_is_sent_to_bed_for_talking_of_it(conn):
    at(conn, "storm_hall", DAY + 5 * 60)
    transport = FakeTransport(story("Sie lacht und schüttelt den Kopf über dich."))
    teller(conn, transport).play("t1", "Ich frage Ida, warum sie nicht schlafen kann.")
    assert status(conn).clock.day == 2


def test_nobody_lends_more_than_they_have(conn):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 20 WHERE npc_id = 'pfaff'")
    before = conn.execute("SELECT money_pennies FROM player").fetchone()[0]
    transport = FakeTransport(story("Wendel kramt in der Tasche und zählt.", [
        {"type": "borrow", "lender": "Wendel Pfaff", "amount": "5 Groschen", "due": "übermorgen"}]))
    result = teller(conn, transport).play("t1", "Ich leihe mir von Wendel 5 Groschen.")
    assert "people here have Wendel Pfaff" in transport.requests[0]["body"]["messages"][1]["content"]
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == before + 20
    assert len(result.corrections) == 1 and result.corrections[0].startswith("Gekürzt: Wendel Pfaff gibt nur")


def test_a_refusal_is_told_in_german(conn):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 0 WHERE npc_id = 'pfaff'")
    transport = FakeTransport(story("Wendel kramt in der Tasche und zählt.", [
        {"type": "borrow", "lender": "Wendel Pfaff", "amount": "5 Pfennig"}]))
    result = teller(conn, transport).play("t1", "Ich leihe mir von Wendel etwas.")
    assert result.corrections == ("Nicht geschehen: 5 Pfennig von Wendel Pfaff leihen (so viel Geld ist nicht da)",)


@pytest.mark.parametrize("raw, told", [
    ("}Ida blickt auf.", "Ida blickt auf."), ("[[Ida Kessler]]„Ja.“", "[[Ida Kessler]]„Ja.“"),
    ("Ida Kessler s Finger zucken.", "Ida Kesslers Finger zucken."), ("{ \n Der Wind.", "Der Wind."),
])
def test_what_is_left_of_broken_json_is_not_shown(raw, told):
    assert turn_pipeline._story(raw) == told


def test_the_named_place_grows_no_twin_even_with_a_neighbour(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("Du gehst hinunter, und der Kies knirscht.", [
        {"type": "move", "to": "Seetor", "new_place": "Ein altes Tor am Wasser.", "near": "Shingle Shore"}]))
    teller(conn, transport).play("t1", "Ich gehe zum Seetor.")
    assert status(conn).location_id == "ferry_landing"


def test_after_curfew_the_way_is_the_dies_and_the_story_is_told_so(conn):
    at(conn, "wardstone_room", NIGHT)
    transport = FakeTransport(story("Du ziehst die Stiefel aus und nimmst sie in die Hand."))
    teller(conn, transport).play("t1", "Ich schleiche in die Bibliothek.")
    assert "whether the character reaches Bibliothek unseen is the die's" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == "wardstone_room" and "schleichen" in status(conn).open_roll.reason


def test_five_groschen_are_not_five_pfennig(conn):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 60 WHERE npc_id = 'pfaff'")
    transport = FakeTransport(story("Wendel zählt dir die Münzen in die Hand.", [
        {"type": "borrow", "lender": "Wendel Pfaff", "amount": 5, "owed": 6}]))
    teller(conn, transport).play("t1", "Ich leihe mir von Wendel 5 Groschen.")
    assert tuple(conn.execute("SELECT lent, owed FROM debt").fetchone()) == (50, 60)


def test_breakfast_is_also_a_verb(conn):
    at(conn, "wardstone_room", 36 * 60 + 30)  # day 3, 06:30
    transport = FakeTransport(story("Der Haferbrei dampft, und die Halle summt."))
    teller(conn, transport).play("t1", "Ich gehe frühstücken.")
    now = status(conn)
    assert now.location_id == "storm_hall" and now.clock.time >= "07:00"


@pytest.mark.parametrize("words, who", [
    ("Ich suche Wendel und zahle ihm die Groschen zurück.", "Wendel Pfaff"), ("Ich gehe zu Wendel.", "Wendel Pfaff"),
    ("Ich gehe jetzt schnell zu Wendel Pfaff hinüber.", "Wendel Pfaff"), ("Ich frage Ida nach Wendel.", None),
    ("Ich suche Wendels Mütze.", None), ("Ich suche morgen Wendel auf.", None), ("Ich suche Streit mit Wendel.", None),
    ("Ich denke an Wendel.", None),
])
def test_whom_the_words_go_to_find(conn, words, who):
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")  # beside them: no need to go to her (336)
    conn.execute("UPDATE npc SET location_id = 'beast_yard' WHERE npc_id = 'pfaff'")
    game = teller(conn, FakeTransport())
    # his timetable takes him to the cellar while the character walks: they meet him there (decision 328)
    assert game._heads_for(words) == ("brewing_cellar" if who else None) and game._sought == who


def test_whoever_is_sought_is_met_where_they_are_and_gets_their_money_back(conn):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 60 WHERE npc_id = 'pfaff'")
    teller(conn, FakeTransport(story("Wendel zählt dir die Münzen in die Hand.", [
        {"type": "borrow", "lender": "Wendel Pfaff", "amount": "5 Groschen"}]))).play("t1", "Ich leihe mir von Wendel 5 Groschen.")
    put(conn, "library")
    where = conn.execute("SELECT location_id FROM npc WHERE npc_id = 'pfaff'").fetchone()[0]  # his timetable took him on
    transport = FakeTransport(story("Wendel nimmt die Münzen und nickt dir zu.", [
        {"type": "pay", "amount": "5 Groschen", "to": None, "reason": "zurück"}]))
    teller(conn, transport).play("t2", "Ich suche Wendel und zahle ihm die 5 Groschen zurück.")
    assert "Wendel Pfaff, whom they look for, is there" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == where != "library"
    assert conn.execute("SELECT owed FROM debt").fetchone()[0] == 0


def test_sentences_of_the_last_turns_do_not_come_back(conn):
    old = "Der Nebel über dem See hat sich zu zähen Schwaden aufgelöst. Am Ufer steht eine einsame Gestalt in einem groben Mantel."
    new = "Du steigst die Treppe hinauf, und das Holz knarrt unter dir. Oben im Schlafsaal brennt noch eine einzige Laterne für dich."
    said = "[[Wendel Pfaff]]„Der Nebel über dem See hat sich zu zähen Schwaden aufgelöst.“"
    assert turn_pipeline._unrepeated(f"{old} {new}", f"You: x\n{old}") == new
    assert turn_pipeline._unrepeated(f"{said} {new}", old) == f"{said} {new}"
    assert turn_pipeline._unrepeated(f"{said} {old} {new}", old) == f"{said} {new}"
    half = "Drinnen sitzt „der Graf“ mit verschränkten Armen an dem langen Tisch. "
    assert turn_pipeline._unrepeated(half + new, half) == half + new  # only whole sentences go
    assert turn_pipeline._unrepeated(old, old) == old  # nothing would be left
    game = teller(conn, FakeTransport(story(old), story(f"{old} {new}")))
    game.play("t1", "Ich sehe mich um.")
    assert game.play("t2", "Ich warte einen Moment.").narration == new


def test_a_marked_name_with_an_s_is_a_genitive():
    assert turn_pipeline._story("[[Ida Kessler]]s Finger zucken über den Einband.").startswith("Ida Kesslers Finger zucken")


ASKED = "Du setzt dich zu Wendel an den Tisch. Er legt den Löffel hin und sieht dich lange an."


def ask(conn, text, answer, narrated=ASKED):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'pfaff'")
    transport = FakeTransport(chat(json.dumps({"text": narrated, "changes": [], "roll": None, "answer": answer})))
    return teller(conn, transport).play("t1", text).narration, transport.requests[0]["body"]


def test_whoever_is_asked_answers(conn):
    told, body = ask(conn, "Ich frage Wendel, was ich ihm schulde.", {"who": "Wendel", "words": "„Fünf Groschen. Bis Dienstag.“"})
    assert told == ASKED + " [[Wendel Pfaff]]„Fünf Groschen. Bis Dienstag.“"
    schema = body["response_format"]["json_schema"]["schema"]
    assert "answer" in schema["required"] and schema["properties"]["answer"]["type"] == "object"


@pytest.mark.parametrize("answer, narrated", [
    (None, ASKED), ({"who": "Wendel", "words": ""}, ASKED), ({"who": "ich", "words": "Was schulde ich dir?"}, ASKED),
    ({"who": "Wendel", "words": "Fünf Groschen, das weißt du."}, ASKED + " [[Wendel Pfaff]]„Zu viel.“"), ("kaputt", ASKED),
])
def test_an_answer_that_is_there_or_empty_changes_nothing(conn, answer, narrated):
    assert ask(conn, "Ich frage Wendel, was ich ihm schulde.", answer, narrated)[0] == narrated


def test_without_talk_no_answer_is_asked_for(conn):
    told, body = ask(conn, "Ich sehe aus dem Fenster.", {"who": "Wendel", "words": "Ja, ja, ist gut."})
    assert told == ASKED and "answer" not in body["response_format"]["json_schema"]["schema"]["properties"]


def test_by_day_to_bed_is_a_nap_in_ones_bed(conn):
    at(conn, "library", DAY)
    before = status(conn).clock
    teller(conn, FakeTransport(story("Du gehst hinauf in den Schlafsaal, legst dich hin und schläfst eine Weile."))).play(
        "t1", "Ich gehe ins Bett.")
    now = status(conn)
    assert now.location_id == "wardstone_room" and now.clock.day == before.day and now.clock.time > before.time


def test_a_name_in_a_sentence_is_no_speaker():
    told = turn_pipeline._story("[[ein älterer Student]]„Wieder spät dran?“Drinnen sitzt [[Casimir von Dornhagen]] mit verschränkten Armen am Tisch.")
    assert told == "[[ein älterer Student]]„Wieder spät dran?“ Drinnen sitzt Casimir von Dornhagen mit verschränkten Armen am Tisch."


def test_who_speaks_without_a_mark_is_not_answered_twice(conn):
    told = ASKED + " „Dann lass uns gehen, aber ich warne dich“, sagt er."
    assert ask(conn, "Ich frage Wendel, ob er mitkommt.", {"who": "Wendel", "words": "Jetzt? Ich habe Hunger."}, told)[0] == told


@pytest.mark.parametrize("words, assault", [
    ("Ich schlage Rosamund spielerisch gegen die Schulter und grinse.", False), ("Ich schlage Wendel auf die Schulter.", False),
    ("Ich schlage Rosamund ins Gesicht.", True), ("Ich schlage Rosamund spielerisch ins Gesicht.", True),
    ("Ich schlage Rosamund spielerisch auf den Hintern.", True), ("Ich schlage Rosamund.", True),
])
def test_a_cuff_among_friends_is_no_assault(words, assault):
    assert turn_pipeline.unwanted_act(words) is assault


def test_early_to_bed_sleeps_through_the_curfew(conn):
    at(conn, "wardstone_room", 23 * 60 + 35)  # day 2, 17:35: twelve hours would end at 05:35
    teller(conn, FakeTransport(story("Du legst dich hin, ziehst die Decke hoch und schläfst sofort ein."))).play("t1", "Ich gehe schlafen.")
    now = status(conn).clock
    assert (now.day, now.time) == (3, "06:30")


def test_who_listens_at_a_locked_door_stands_before_it(conn):
    at(conn, "practice_hall", DAY)
    transport = FakeTransport(story("Du legst das Ohr an das Holz. Nichts rührt sich dahinter, kein Laut.", [
        {"type": "move", "to": "Old Wing", "new_place": None, "near": None}]))
    game = teller(conn, transport)
    result = game.play("t1", "Ich schleiche mich zum alten Flügel und lausche an der Tür.")
    assert status(conn).location_id == "sturmfels" and result.turn is None
    assert "The locked door to Alter Flügel is there" in transport.requests[0]["body"]["messages"][1]["content"]
    put(conn, "practice_hall")
    assert game._heads_for("Ich gehe zum alten Flügel und knacke das Schloss.") is None


def rolled(conn, text, **roll):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 600 WHERE npc_id = 'dornhagen'")
    proposal = {"skill": "Überreden", "difficulty": "average", "against": None, "reason": "Casimir überreden", "duration": "moment",
                "win": "money", "item": None, "source": "Casimir von Dornhagen", "worth": 3, "loss": False, "formula": None} | roll
    reply = chat(json.dumps({"text": "Du beugst dich vor und senkst die Stimme, bis nur er dich hört.", "changes": [], "roll": proposal}))
    result = teller(conn, FakeTransport(reply)).play("t1", text)
    assert result.turn is not None and result.turn.status == "awaiting_roll", result.corrections
    return conn.execute("SELECT on_success_json FROM open_roll").fetchone()[0]


def test_a_roll_for_a_loan_wins_no_money_beside_it(conn):
    assert "add_money" not in rolled(conn, "Ich bitte Casimir, mir drei Groschen zu leihen.")


def test_what_a_roll_wins_counts_in_the_coin_that_was_named(conn):
    assert '"pennies": 30' in rolled(conn, "Ich wette mit Casimir um drei Groschen, dass ich den Turm hochklettere.").replace("\":3", "\": 3")


def test_the_reply_is_told_who_is_there_on_arrival(conn):
    at(conn, "library", 22 * 60 + 30)  # day 2, 16:30
    transport = FakeTransport(story("Du trittst in den Übungssaal."))
    game = teller(conn, transport)
    game.play("t1", "Ich gehe in den Übungssaal.")
    asked = transport.requests[0]["body"]["messages"][1]["content"]
    line = next(line for line in asked.splitlines() if "There when they arrive" in line)
    here = [n.name for n in queries.look(conn, campaign_id=CAMPAIGN, player_id=PLAYER).npcs]
    assert here and all(name in line for name in here) and "Ida Kessler" not in line


def test_nobody_waits_at_the_lake(conn):
    at(conn, "library", 22 * 60 + 30)
    transport = FakeTransport(story("Der See liegt still."))
    teller(conn, transport).play("t1", "Ich gehe zum See.")
    assert "Nobody with a name is there when they arrive" in transport.requests[0]["body"]["messages"][1]["content"]


@pytest.mark.parametrize("words, place", [
    ("Ich gehe in den Gemeinschaftsraum und setze mich ans Feuer.", "wardstone_room"), ("Ich gehe in mein Zimmer.", "wardstone_room"),
    ("Ich gehe in den Gemeinschaftsraum von Emberhold.", "emberhold_room"), ("Ich frage Ida nach ihrem Zimmer.", None), ("Ich gehe in Idas Zimmer.", None),
])
def test_the_common_room_is_their_own(conn, words, place):
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")  # beside them: no need to go to her (336)
    assert teller(conn, FakeTransport())._heads_for(words) == place


def test_a_lesson_names_its_teacher_and_who_sits_there(conn):  # decision 332
    at(conn, "library", 14 * 60 + 20)  # day 2, 08:20: Formelkunde at 08:30
    transport = FakeTransport(story("Die Tür zum Formelsaal steht offen."))
    teller(conn, transport).play("t1", "Ich gehe in die Formelkunde.")
    asked = transport.requests[0]["body"]["messages"][1]["content"]
    line = next(line for line in asked.splitlines() if line.startswith("Timetable: the player's words name"))
    there = [n.name for n in queries.look(conn, campaign_id=CAMPAIGN, player_id=PLAYER).npcs]
    met = line.split("There when they arrive: ")[1]
    assert met.startswith("Magister Ruprecht Kaltenbach") and "Magister Ruprecht Kaltenbach" in there and all(name in met for name in there)


def test_a_turn_asked_again_without_its_roll_keeps_its_hints(conn):  # decision 333
    at(conn, "library", DAY)
    transport = FakeTransport(*[story("Der See liegt still, und ein Funke tanzt über das Wasser.") for _ in range(8)])
    teller(conn, transport).play("t1", "Ich gehe zum See und zaubere einen Funken.")
    asked = [r["body"]["messages"] for r in transport.requests]
    first, last = asked[0][1]["content"], asked[-1][1]["content"]
    assert len(asked) > 1 and first != last
    assert "set out for Kiesufer" in last and "Nobody with a name is there" in last
    assert status(conn).location_id == "lake_shore"


def lent(conn, pennies=30):
    conn.execute("INSERT INTO debt (campaign_id, player_id, npc_id, lent, owed, due_day, terms, game_minutes)"
                 " VALUES (?, ?, 'pfaff', ?, ?, 9, '', 0)", (CAMPAIGN, PLAYER, pennies, pennies))


def owed(conn):
    return conn.execute("SELECT owed FROM debt").fetchone()[0]


def with_wendel(conn):
    """Day 2, 08:50, in the infirmary's lesson of the test: Wendel stands beside the character."""
    at(conn, "library", DAY)
    here = status(conn).location_id
    conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = 'pfaff'", (here,))
    lent(conn)
    return here


def test_whoever_is_sought_and_stands_right_here_is_met_here(conn):  # decision 334
    here = with_wendel(conn)
    transport = FakeTransport(story("Du gehst in die Sturmhalle, wo Wendel an seinem Tisch sitzt.", [
        {"type": "move", "to": "Storm Hall"}, {"type": "pay", "amount": 3, "to": "Wendel Pfaff", "reason": "zurück"}]))
    teller(conn, transport).play("t1", "Ich suche Wendel und zahle ihm die 3 Groschen zurück.")
    assert "Wendel Pfaff, whom they look for, is right here" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == here and owed(conn) == 0


@pytest.mark.parametrize("words, left", [
    ("Ich zahle Wendel die 3 Groschen zurück.", 0),
    ("Ich gebe Wendel einen Groschen zurück.", 20),
    ("Ich begleiche meine Schulden bei Wendel.", 0),
    ("Ich verspreche Wendel, ihm die 3 Groschen morgen zurückzuzahlen.", 30),
    ("Ich zahle Wendel die 3 Groschen nicht zurück.", 30),
    ("Ich gebe Wendel sein Buch zurück.", 30),
    ("Ich sage zu Wendel: „Ich zahle dir die 3 Groschen zurück.“", 30),
])
def test_money_the_player_pays_back_is_paid_where_the_reply_forgets_it(conn, words, left):  # decision 334
    with_wendel(conn)
    teller(conn, FakeTransport(story("Wendel sieht auf und nickt dir zu, die Hände voller Mehl."))).play("t1", words)
    assert owed(conn) == left


def test_money_for_someone_who_is_elsewhere_stays_in_the_purse(conn):  # decision 334
    with_wendel(conn)
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'pfaff'")
    before = conn.execute("SELECT money_pennies FROM player").fetchone()[0]
    result = teller(conn, FakeTransport(story("Du legst die Münzen für ihn bereit.", [
        {"type": "pay", "amount": 3, "to": "Wendel Pfaff", "reason": "zurück"}]))).play("t1", "Ich lege Geld bereit.")
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == before and owed(conn) == 30
    assert any("Wendel Pfaff" in line for line in result.corrections)


def test_a_locked_place_under_a_longer_name_grows_no_double(conn):  # decision 334
    at(conn, "sturmfels", DAY)
    game = teller(conn, FakeTransport(story("Die Tür bleibt zu, und nur der Wind zieht durch den Gang.", [
        {"type": "move", "to": "Alter Flügel (zugemauert)", "new_place": "Ein feuchter Gang.", "near": "Storm Hall"}])))
    assert game._place_named("Alter Flügel (zugemauert)", "Storm Hall") == "old_wing"
    game.play("t1", "Ich sehe mich um.")
    assert conn.execute("SELECT count(*) FROM grown_place").fetchone()[0] == 0


def test_listening_at_a_locked_door_rolls_for_no_lock(conn):  # decision 334
    at(conn, "library", DAY)
    roll = {"skill": "Schlösser und Riegel", "difficulty": "average", "against": None, "duration": "moment",
            "reason": "das Schloss des Alten Flügels zu öffnen, ohne den Schlüssel zu haben", "win": "nothing", "item": None,
            "source": None, "worth": "0", "loss": False}
    teller(conn, FakeTransport(story("Du legst das Ohr an die Tür. Dahinter kratzt etwas über den Stein.", [
        {"type": "move", "to": "Old Wing"}], roll=roll))).play("t1", "Ich schleiche zum Alten Flügel und lausche an der Tür.")
    assert status(conn).open_roll is None and status(conn).location_id == "sturmfels"


def purse(conn):
    return conn.execute("SELECT money_pennies FROM player").fetchone()[0]


def pack(conn):
    return dict(conn.execute("SELECT item_id, quantity FROM inventory WHERE quantity > 0").fetchall())


def test_a_purchase_takes_the_money_and_fills_the_pack(conn):  # decision 335
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    transport = FakeTransport(story("[[der Gerber]]„Zwei Groschen.“ Du zahlst und steckst die Handschuhe ein.", [
        {"type": "buy", "item": "Lederhandschuhe", "quantity": 1, "amount": 2, "seller": "der Gerber"}]))
    teller(conn, transport).play("t1", "Ich kaufe ein Paar Lederhandschuhe.")
    assert "The player's words ask to buy or order something" in transport.requests[0]["body"]["messages"][1]["content"]
    assert purse(conn) == before - 20 and pack(conn)["lederhandschuhe"] == 1
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'eck'")
    teller(conn, FakeTransport(story("Rosamund zieht sie an und nickt.", [
        {"type": "hand_over", "item": "Lederhandschuhe", "quantity": 1, "to": "Rosamund Eck"}]))).play(
            "t2", "Ich gebe Rosamund die Lederhandschuhe.")
    assert "lederhandschuhe" not in pack(conn)


def test_a_purchase_beyond_the_purse_gives_nothing(conn):  # decision 335
    at(conn, "kesselhaven", DAY)
    before = purse(conn), pack(conn)
    result = teller(conn, FakeTransport(story("Der Händler hält dir den Umhang hin.", [
        {"type": "buy", "item": "Seidenumhang", "quantity": 1, "amount": "90 Gulden", "seller": None}]))).play(
            "t1", "Ich kaufe den Seidenumhang.")
    assert (purse(conn), pack(conn)) == before and any("Seidenumhang" in line for line in result.corrections)


@pytest.mark.parametrize("order", [1, -1])
def test_the_ferry_is_paid_once(conn, order):  # decision 335
    at(conn, "ferry_landing", DAY)
    before = purse(conn)
    changes = [{"type": "move", "to": "Kesselhaven"}, {"type": "pay", "amount": "2 Pfennig", "to": "der Fährmann", "reason": "Überfahrt"}]
    teller(conn, FakeTransport(story("Die Fähre setzt über.", changes[::order]))).play("t1", "Ich gehe nach Kesselhaven.")
    assert status(conn).location_id == "kesselhaven" and purse(conn) == before - 2


def test_who_is_quits_is_not_paid_again(conn):  # decision 335
    with_wendel(conn)
    conn.execute("UPDATE debt SET owed = 0")
    before = purse(conn)
    pay = [{"type": "pay", "amount": 3, "to": "Wendel Pfaff", "reason": "Schulden"}]
    teller(conn, FakeTransport(story("Wendel nickt. „Quitt.“", pay))).play("t1", "Ich frage Wendel, ob wir jetzt quitt sind.")
    assert purse(conn) == before
    conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = 'pfaff'", (status(conn).location_id,))
    teller(conn, FakeTransport(story("Wendel nimmt die Münzen.", pay))).play("t2", "Ich gebe Wendel 3 Pfennig für ein Brot.")
    assert purse(conn) == before - 3


@pytest.mark.parametrize("words, what", [
    ("Ich gehe in den Unterricht.", "Formelkunde"), ("Ich gehe zur nächsten Stunde.", "Formelkunde"),
    ("Ich mache mich auf den Weg zum Unterricht.", "Formelkunde"), ("Ich gehe nicht in den Unterricht.", None),
    ("Ich frage Ida nach dem Unterricht.", None), ("Morgen gehe ich in den Unterricht.", None),
    ("Ich gehe in die Tierkunde.", None), ("Nach dem Unterricht gehe ich zum See.", None),
])
def test_to_class_means_the_next_lesson(conn, words, what):  # decision 335
    at(conn, "library", 13 * 60 + 20)  # day 2, 07:20
    found = teller(conn, FakeTransport())._appointment(words)
    assert (found[0].what if found else None) == what


@pytest.mark.parametrize("words, meets", [
    ("Ich frage Lene, ob sie morgen Abend mit mir zum See geht.", True), ("„Triff mich heute Abend am See“, sage ich.", True),
    ("Ich bitte Ida, sich am Samstag mit mir zu treffen.", True), ("Ich frage Ida, ob sie mit mir zum See geht.", False),
    ("Ich frage Lene, wie morgen das Wetter wird.", False), ("Ich gehe morgen zum See.", False),
])
def test_who_asks_for_a_meeting(words, meets):  # decision 335
    assert turn_pipeline._says(turn_pipeline.MEET_WORDS, "ASKS_TO_MEET", words) is meets


def test_the_one_sought_is_met_and_not_in_a_made_up_room(conn):  # decision 335
    at(conn, "storm_hall", DAY)
    game = teller(conn, FakeTransport(story("In der Kammer wartet Wendel.", [
        {"type": "move", "to": "Schuldnerkammer", "new_place": "Eine enge Kammer.", "near": "Storm Hall"}])))
    goal = game._heads_for("Ich suche Wendel.")
    game.play("t1", "Ich suche Wendel.")
    assert goal is not None and status(conn).location_id == goal


@pytest.mark.parametrize("amount, told, paid", [
    (2, "Der Händler schiebt sie dir hin.", 20), ("zwei Groschen", "Der Händler nickt und greift hinter sich ins Regal.", 20), (2, "„Zwei Pfennig“, sagt er und hält die Hand auf.", 2),
    ("3 Pfennig", "Der Händler nickt und greift hinter sich ins Regal.", 3), ("2", "„Zwei Groschen, keinen Pfennig weniger.“", 20),
])
def test_what_a_price_means(conn, amount, told, paid):  # decision 335
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    teller(conn, FakeTransport(story(told, [
        {"type": "buy", "item": "Honigbonbon", "quantity": 1, "amount": amount, "seller": "der Händler"},
        {"type": "pay", "amount": "2 Groschen", "to": "der Händler", "reason": "Honigbonbon"}]))).play("t1", "Ich kaufe ein Honigbonbon.")
    assert purse(conn) == before - paid and pack(conn)["honigbonbon"] == 1


def test_the_same_meeting_is_kept_once(conn):  # decision 335
    at(conn, "beast_yard", DAY)
    meet = {"type": "appointment", "who": "Lene Achterberg", "place": "Shingle Shore", "day": "tomorrow", "at": "18:00", "what": "Spaziergang"}
    game = teller(conn, FakeTransport(story("Lene nickt und wirft Heu in die Krippe.", [meet]), story("Lene nickt noch einmal und lächelt dabei.", [meet])))
    game.play("t1", "Ich frage Lene, ob sie morgen Abend mit mir zum See geht.")
    result = game.play("t2", "Also abgemacht?")
    assert conn.execute("SELECT count(*) FROM appointment").fetchone()[0] == 1 and not result.corrections


@pytest.mark.parametrize("raw, clean", [
    ("Er schüttelt den Kopf. ,,Laternen führ ich nicht.“", "Er schüttelt den Kopf. „Laternen führ ich nicht.“"),
    ("Er nickt. „Frag den Schmied. Oder warte.[[der Händler]]“ Er geht.", "Er nickt. [[der Händler]]„Frag den Schmied. Oder warte.“ Er geht."),
    ("[[Ida]]„Ja.“ Dann [[Lene]]„Nein.“", "[[Ida]]„Ja.“ Dann [[Lene]]„Nein.“"),
])
def test_a_mark_behind_the_words_goes_before_them(raw, clean):  # decision 335
    assert speech.tidy(raw, "„", "“") == clean


@pytest.mark.parametrize("words, who", [
    ("Ich frage Casimir, ob er mir verzeiht.", "Casimir von Dornhagen"), ("Ich setze mich zu Lene und lese.", "Lene Achterberg"),
    ("Ich sage leise zu Ida: „Komm mit.“", "Ida Kessler"), ("Ich schenke Rosamund die Handschuhe.", "Rosamund Eck"),
    ("Ich küsse Lene.", "Lene Achterberg"), ("Ich stehle Casimir den Geldbeutel.", "Casimir von Dornhagen"),
    ("Ich frage nach Casimir.", None), ("Ich denke an Lene.", None), ("Ich frage morgen Casimir.", None),
    ("Ich frage Lene, ob sie morgen um 18 Uhr mit mir zum See geht.", "Lene Achterberg"),
    ("Wenn ich Lene sehe, frage ich Lene.", None), ("„Frag doch Casimir“, sage ich.", None),
])
def test_whoever_is_spoken_to_is_gone_to(conn, words, who):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id IN ('dornhagen', 'achterberg', 'kessler', 'eck')")
    game = teller(conn, FakeTransport())
    goal = game._heads_for(words)
    assert game._sought == who and (goal is not None) == (who is not None)


def test_whoever_is_far_away_does_not_turn_up(conn):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'grimm'")
    conn.execute("UPDATE npc SET location_id = 'hohenbrueck', follows = NULL WHERE npc_id = 'dornhagen'")
    game = teller(conn, transport := FakeTransport(story("Du siehst dich um, doch er ist nirgends zu sehen.")))
    game._met_at = lambda name, place: place
    game.play("t1", "Ich frage Casimir, ob er mir verzeiht.")
    assert "Casimir von Dornhagen is not here now" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == "library"


@pytest.mark.parametrize("words, time", [
    ("Ich warte bis 22 Uhr und lese.", "22:00"), ("Ich warte bis 17:30 Uhr.", "17:30"), ("Ich bleibe bis um sechs Uhr hier.", "18:00"),
    ("Ich warte nicht bis 22 Uhr.", None), ("Ich frage Ida, ob ich bis 22 Uhr warten soll.", None), ("Ich warte bis 15 Uhr.", None),
])
def test_waiting_until_an_hour(conn, words, time):  # decision 336
    at(conn, "library", DAY)
    game = teller(conn, transport := FakeTransport(*[story("Die Zeit vergeht, und die Schatten wandern über den Boden.") for _ in range(2)]))
    game.play("t1", words)
    asked = transport.requests[0]["body"]["messages"][1]["content"]
    assert (f"it is {time} now" in asked) if time else ("The character has waited" not in asked)
    assert not time or f"Day 2, {time}" in asked


def test_waiting_and_then_sneaking_meets_the_curfew(conn):  # decision 336
    at(conn, "storm_hall", DAY + 4 * 60)
    teller(conn, FakeTransport(story("Es schlägt zehn, und du schleichst zur Tür."))).play("t1", "Ich warte bis 22 Uhr und schleiche in die Bibliothek.")
    now = status(conn)
    assert now.clock.time >= "22:00" and now.open_roll is not None and now.location_id == "storm_hall"


def test_what_the_die_decides_has_not_happened_yet(conn):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    roll = {"skill": "Fingerfertigkeit", "difficulty": "hard", "against": "Casimir von Dornhagen", "duration": "moment",
            "reason": "den Geldbeutel stehlen", "win": "money", "item": None, "source": "Casimir von Dornhagen",
            "worth": "Casimirs Geldbeutel (unbekannter Inhalt)", "loss": False}
    before = pack(conn), conn.execute("SELECT count(*) FROM deed").fetchone()[0]
    transport = FakeTransport(story("Du schiebst die Hand unter den Tisch und tastest nach dem Beutel.", [
        {"type": "receive", "giver": "Casimir von Dornhagen", "what": "money", "item": None, "amount": 0, "reason": "gestohlen"},
        {"type": "hand_over", "item": "Brief von zu Hause", "quantity": 1, "to": None},
        {"type": "deed", "text": "Einem Mitschüler den Geldbeutel gestohlen."}], roll=roll))
    result = teller(conn, transport).play("t1", "Ich stehle Casimir heimlich den Geldbeutel.")
    assert len(transport.requests) == 1 and status(conn).open_roll is not None and not result.corrections
    assert (pack(conn), conn.execute("SELECT count(*) FROM deed").fetchone()[0]) == before


def test_a_challenge_is_answered_not_rolled(conn):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    transport = FakeTransport(story("[[Casimir von Dornhagen]]„Mit Vergnügen.“ Er zieht den Stab.", [{"type": "duel", "with": "Casimir von Dornhagen"}]))
    teller(conn, transport).play("t1", "Ich fordere Casimir zu einem formellen Duell heraus.")
    assert "challenge someone to a formal duel" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).duel is not None


def test_a_failed_story_waits_only_once(conn):  # decision 336
    at(conn, "library", DAY)
    words = "Ich warte bis 17 Uhr und lese."
    with pytest.raises(ModelError):
        teller(conn, FakeTransport(*[chat("nichts") for _ in range(4)])).play("t1", words)
    assert left_a_turn(conn, CAMPAIGN, "t1")  # so the input can be taken back
    transport = FakeTransport(story("Die Schatten wandern über den Boden, bis die Glocke schlägt."))
    result = teller(conn, transport).play("t1", words)
    assert result.narration and status(conn).clock.time == "17:05" and status(conn).clock.day == 2
    assert "The character has waited" in transport.requests[0]["body"]["messages"][1]["content"]


@pytest.mark.parametrize("words, offer, paid, got", [
    ("Ich kaufe zwei Honigbonbons.", "Honigbonbons sind drei Pfennig das Stück oder fünf das halbe Dutzend.", 6, 2),
    ("Ich gehe in den Laden und kaufe Ida zwei Honigbonbons.", "Zwei Honigbonbons, sagst du? Die kosten zusammen einen Groschen.", 10, 2),
    ("Ich kaufe ein Honigbonbon.", "Neun Groschen, keinen Pfennig weniger.", 0, 0),  # more than they have
    ("Ich kaufe zwei Honigbonbons.", "Ausverkauft, komm morgen wieder.", 0, 0),
])
@pytest.mark.parametrize("answer", ["„Ja, die nehme ich.“", "Ich bezahle.", "Einverstanden, ich lege das Geld hin."])
def test_a_purchase_is_settled_when_the_player_agrees_to_the_price(conn, words, offer, paid, got, answer):  # 336, 342
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    game = teller(conn, FakeTransport(story(f"Drinnen duftet es nach Zucker. [[die Verkäuferin]]„{offer}“"),
                                      story("Sie nickt und wischt den Tresen ab.")))
    game.play("t1", words)
    assert purse(conn) == before and not pack(conn).get("honigbonbons")
    game.play("t2", answer)
    assert purse(conn) == before - paid and sum(pack(conn).get(k, 0) for k in ("honigbonbon", "honigbonbons")) == got


def test_a_bought_sweet_can_be_given_away(conn):  # decision 336
    at(conn, "kesselhaven", DAY)
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'kessler'")
    game = teller(conn, FakeTransport(
        story("Drinnen duftet es nach Zucker. [[die Verkäuferin]]„Drei Pfennig das Stück.“"),
        story("Sie zählt die Münzen und reicht dir die Tüte."),
        story("Ida nimmt es und lächelt.", [{"type": "hand_over", "item": "Honigbonbon", "quantity": 1, "to": "Ida Kessler"}])))
    game.play("t1", "Ich kaufe zwei Honigbonbons.")
    game.play("t1b", "Ich nehme sie.")
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'kessler'")  # her timetable called her away
    result = game.play("t2", "Ich schenke Ida ein Honigbonbon.")
    assert not result.corrections and pack(conn)["honigbonbons"] == 1


def test_a_stolen_purse_pays_once(conn):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    roll = {"skill": "Fingerfertigkeit", "difficulty": "easy", "against": "Casimir von Dornhagen", "duration": "moment",
            "reason": "den Geldbeutel stehlen", "win": "money", "item": None, "source": "Casimir von Dornhagen", "worth": 5, "loss": False}
    game = teller(conn, FakeTransport(
        story("Du tastest nach dem Beutel, während er liest.", roll=roll),
        story("Der Beutel gleitet in deine Tasche.", [{"type": "receive", "giver": "Casimir von Dornhagen", "what": "money",
                                                      "item": None, "amount": "3 Groschen", "reason": "gestohlen"}])))
    game.play("t1", "Ich stehle Casimir heimlich den Geldbeutel.")
    before = purse(conn)
    result = game.roll("t2", 19)
    gained = sum(e.pennies for r in (result.turn, *result.more) for e in r.effects if e.type == "add_money")
    assert purse(conn) - before == gained and sum(e.type == "add_money" for r in (result.turn, *result.more) for e in r.effects) == 1


@pytest.mark.parametrize("wins, talked", [(0, 0), (1, 1)])
def test_walking_away_ends_the_duel(conn, wins, talked):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    game = teller(conn, transport := FakeTransport(
        story("Er zieht den Stab und tritt in die Mitte des Raumes.", [{"type": "duel", "with": "Casimir von Dornhagen"}]),
        story("Du drehst dich um und gehst hinaus, der Wind ist kalt.")))
    game.play("t1", "Ich fordere Casimir zu einem formellen Duell heraus.")
    assert conn.execute("UPDATE duel SET wins = ?", (wins,)).rowcount == 1

    game.play("t2", "Ich gehe in den Hof.")
    assert status(conn).duel is None and status(conn).location_id == "sturmfels" and len(transport.requests) == 2
    assert conn.execute("SELECT count(*) FROM talk WHERE text LIKE '%duel%'").fetchone()[0] == talked


def test_the_theft_is_where_the_other_one_is(conn):  # decision 336
    at(conn, "wardstone_room", DAY + 2 * 60)
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'dornhagen'")
    roll = {"skill": "Fingerfertigkeit", "difficulty": "easy", "against": "Casimir von Dornhagen", "duration": "moment",
            "reason": "den Geldbeutel stehlen", "win": "money", "item": None, "source": "Casimir von Dornhagen", "worth": 5, "loss": False}
    move = {"type": "move", "to": "Gang vor der Sturmhalle", "new_place": "Ein leerer Gang.", "near": "Storm Hall"}
    game = teller(conn, FakeTransport(story("Er lehnt an einer Säule, und du schleichst heran.", [move], roll=roll)))
    game._met_at = lambda name, place: place
    game.play("t1", "Ich stehle Casimir heimlich den Geldbeutel.")
    assert status(conn).location_id == "storm_hall" and status(conn).open_roll is not None


@pytest.mark.parametrize("words, place", [
    ("Ich frage Lene, ob sie morgen um 18 Uhr mit mir zum See geht.", "lake_shore"),
    ("Ich frage Lene, ob wir uns morgen Abend in der Bibliothek treffen.", "library"),
    ("Ich frage Lene, ob wir uns morgen Abend treffen.", None),
])
def test_a_meeting_is_where_the_player_said(conn, words, place):  # decision 337
    at(conn, "beast_yard", DAY)
    meet = {"type": "appointment", "who": "Lene Achterberg", "place": "Shore Path", "day": "tomorrow", "at": "18:00", "what": "Spaziergang"}
    result = teller(conn, FakeTransport(story("Lene nickt und wirft Heu in die Krippe.", [meet]))).play("t1", words)
    found = [row[0] for row in conn.execute("SELECT location_id FROM appointment")]
    assert found == ([place] if place else []) and bool(result.corrections) == (place is None)


def test_the_rival_comes_along_to_the_duel(conn):  # decision 337
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'dornhagen'")
    result = teller(conn, FakeTransport(story("Er geht voraus in die Übungshalle und zieht den Stab.", [
        {"type": "move", "to": "Practice Hall"}, {"type": "duel", "with": "Casimir von Dornhagen"}]))).play(
            "t1", "Ich fordere Casimir zu einem formellen Duell heraus.")
    assert status(conn).location_id == "practice_hall" and status(conn).duel is not None and not result.corrections


@pytest.mark.parametrize("words, asked", [
    ("Ich stehle Casimir heimlich den Geldbeutel.", True), ("Ich stehle mich davon.", False), ("Ich will nicht stehlen.", False),
])
def test_stealing_asks_for_the_die(conn, words, asked):  # decision 337
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    transport = FakeTransport(story("Du stehst dicht hinter ihm und wartest auf den Augenblick."))
    teller(conn, transport).play("t1", words)
    assert ("The player's words steal" in transport.requests[0]["body"]["messages"][1]["content"]) == asked


@pytest.mark.parametrize("words, told, left", [
    ("Ich schenke Ida ein Honigbonbon.", "Ida nimmt es und lächelt kurz.", 2), ("Ich gebe Ida zwei Honigbonbons.", "Ida nickt und steckt sie ein.", 1),
    ("Ich schenke Ida alle Honigbonbons.", "Ida lacht laut auf.", 0), ("Ich schenke Ida ein Honigbonbon.", "Ida lehnt es mit einer Handbewegung ab.", 3),
    ("Ich schenke Ida morgen ein Honigbonbon.", "Ida hebt eine Augenbraue.", 3), ("Ich frage Ida, ob ich ihr ein Honigbonbon geben soll.", "Ida nickt.", 3),
])
def test_what_the_words_give_leaves_the_pack(conn, words, told, left):  # decision 338
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")
    game = teller(conn, FakeTransport(story("Der Händler zählt sie dir in die Hand.", [
        {"type": "buy", "item": "Honigbonbons", "quantity": 3, "amount": "9 Pfennig", "seller": "der Händler"}]),
        story(f"Du legst den Beutel auf den Tisch. {told}")))
    game.play("t1", "Ich kaufe Honigbonbons.")
    result = game.play("t2", words)
    assert pack(conn).get("honigbonbons", 0) == left and not result.corrections


def test_nothing_is_handed_to_someone_elsewhere(conn):  # decision 338
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'kessler'")
    before = pack(conn)
    transport = FakeTransport(story("Du legst den Brief für sie auf den Tisch.", [
        {"type": "hand_over", "item": "Brief von zu Hause", "quantity": 1, "to": "Ida Kessler"}]))
    result = teller(conn, transport).play("t1", "Ich lege den Brief für Ida hin.")
    assert pack(conn) == before and result.corrections


def test_the_story_may_move_the_duel(conn):  # decision 338
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    game = teller(conn, FakeTransport(
        story("Er zieht den Stab und tritt in die Mitte des Raumes.", [{"type": "duel", "with": "Casimir von Dornhagen"}]),
        story("Ihr steht euch im Hof gegenüber, der Wind reißt an den Mänteln.", [{"type": "move", "to": "Gate Court"}],
              roll={"skill": "Athletik", "difficulty": "average", "against": "Casimir von Dornhagen", "reason": "den Angriff führen", "duration": "moment",
                    "win": "nothing", "item": None, "source": None, "worth": 0, "loss": False})))
    game.play("t1", "Ich fordere Casimir zu einem formellen Duell heraus.")
    game.play("t2", "Ich greife an.")
    where = conn.execute("SELECT location_id FROM npc WHERE npc_id = 'dornhagen'").fetchone()[0]
    assert status(conn).duel is not None and status(conn).location_id == where == "sturmfels"


def test_no_duel_to_yield_is_no_news(conn):  # decision 338
    at(conn, "library", DAY)
    result = teller(conn, FakeTransport(story("Niemand hebt den Stab, und es bleibt still.", [{"type": "duel", "with": None}]))).play("t1", "Ich lese.")
    assert not result.corrections


def test_the_patrol_takes_the_points_once(conn):  # decision 338
    at(conn, "storm_hall", NIGHT)
    conn.execute("UPDATE npc SET location_id = 'wardstone_room' WHERE npc_id = 'vossberg'")
    game = teller(conn, FakeTransport(
        story("Du schleichst zur Tür und lauschst in den dunklen Gang."),
        story("Henrike hebt den Stift, ohne dich anzusehen. „Zehn Punkte.“", [
            {"type": "points", "amount": -10, "by": "Henrike Vossberg", "reason": "nach der Sperrstunde unterwegs"}])))
    game.play("t1", "Ich schleiche in die Bibliothek.")
    result = game.roll("t2", 2)
    taken = [e.points for r in (result.turn, *result.more) for e in r.effects if e.type == "award_points"]
    assert len(taken) == 1 and taken[0] < 0


@pytest.mark.parametrize("reply", [[], [{"type": "hand_over", "item": "Honigbonbons", "quantity": 1, "to": "Ida Kessler"}]])
def test_a_gift_at_supper_is_given_at_the_table(conn, reply):  # decision 338
    at(conn, "kesselhaven", DAY)
    game = teller(conn, FakeTransport(story("Der Händler zählt sie dir in die Hand.", [
        {"type": "buy", "item": "Honigbonbons", "quantity": 2, "amount": "4 Pfennig", "seller": "der Händler"}]),
        story("In der Halle setzt du dich zu Ida und legst ihr ein Honigbonbon hin.", reply)))
    game.play("t1", "Ich kaufe Honigbonbons.")
    result = game.play("t2", "Ich gehe zurück in die Sturmhalle zum Abendessen und schenke Ida ein Honigbonbon.")
    assert status(conn).location_id == "storm_hall" and pack(conn)["honigbonbons"] == 1 and not result.corrections


@pytest.mark.parametrize("told, paid", [("„Kosten zwei Pfennig das Stück.“", 4), ("„Zwei Groschen das Stück.“", 40), ("Er schiebt sie dir hin.", 40)])
def test_a_price_for_each_piece(conn, told, paid):  # decision 338
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    teller(conn, FakeTransport(story(f"Der Krämer deutet auf ein Glas. {told}", [
        {"type": "buy", "item": "Honigbonbon", "quantity": 2, "amount": 4, "seller": "der Krämer"}]))).play("t1", "Ich kaufe zwei Honigbonbons.")
    assert purse(conn) == before - paid


def test_the_rival_comes_along_to_a_new_place(conn):  # decision 338
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'dornhagen'")
    game = teller(conn, FakeTransport(story("Er zieht den Stab und nickt dir zu.", [{"type": "duel", "with": "Casimir von Dornhagen"}])))
    game.play("t1", "Ich fordere Casimir zu einem formellen Duell heraus.")
    game._walks_off = False
    out = game._apply("t2", (changes.MoveTo(to="Übungshof", new_place="Ein Hof mit Sand.", near="Storm Hall"),
                             changes.DuelChange.model_validate({"type": "duel", "with": "Casimir von Dornhagen"})), check=None)
    where = conn.execute("SELECT location_id FROM npc WHERE npc_id = 'dornhagen'").fetchone()[0]
    assert status(conn).duel is not None and status(conn).location_id == where != "storm_hall" and not out.corrections


@pytest.mark.parametrize("words, rolls", [
    ("Ich gehe in die Bibliothek und frage nach dem Versiegelten Archiv.", False),
    ("Ich erzähle Ida vom Versiegelten Archiv.", False),
    ("Ich frage nach dem Versiegelten Archiv und knacke dann das Schloss.", True),
    ("Ich gehe ins Versiegelte Archiv.", True),
])
def test_asking_about_a_locked_place_does_not_try_its_lock(conn, words, rolls):  # decision 339
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")
    teller(conn, FakeTransport(story("Magister Weil hebt den Kopf und legt die Feder beiseite, ohne ein Wort zu sagen.", [
        {"type": "move", "to": "Versiegeltes Archiv"}]))).play("t1", words)
    assert (conn.execute("SELECT count(*) FROM open_roll").fetchone()[0] > 0) is rolls
