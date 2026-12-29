"""The player's words set out for a place, and the character arrives there (decision 318)."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, SURE, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_places_said import put, status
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
    ("I go for a walk to the lake with Ida.", "lake_shore"), ("I stroll into the courtyard and look around.", "sturmfels"),
    ("I take Ida to the Storm Hall.", "storm_hall"), ("I run to the Ironwind tower.", "ironwind_room"),
    ("I make my way to the Lake Gate.", "ferry_landing"),
    ("I'll go to the lake tomorrow.", None), ("I ask Ida whether she comes along to the lake.", None), ("I look out of the window at the lake.", None),
    ("I do not go to the Storm Hall.", None), ("“Shall we go to the lake?” I ask.", None), ("When Ida comes, I go to the lake.", None),
    ("I tell Ida about the lake.", None), ("I walk up to Ida.", None),
    ("I go to the Old Wing and look at the door.", "sturmfels"),
])
def test_where_the_words_set_out_for(conn, words, place):
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")  # beside them: no need to go to her (336)
    assert teller(conn, FakeTransport())._heads_for(words) == place


def test_the_code_goes_there_when_the_reply_forgets_the_move(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("You go down the steps, and the shingle crunches."))
    teller(conn, transport).play("t1", "I go to the lake.")
    assert "set out for Shingle Shore" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == "lake_shore"


def test_another_move_of_the_reply_counts(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("You are cold, and you turn back to the Infirmary.", [{"type": "move", "to": "Infirmary"}]))
    teller(conn, transport).play("t1", "I go to the lake.")
    assert status(conn).location_id == "infirmary"


def test_a_stop_on_the_way_is_the_way(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("You step out into the yard, the wind is cold.", [{"type": "move", "to": "Gate Court"}]))
    teller(conn, transport).play("t1", "I go to the lake.")
    assert status(conn).location_id == "lake_shore"


def test_going_to_bed_ends_the_day_when_the_reply_forgets_it(conn):
    at(conn, "storm_hall", DAY + 5 * 60)  # 20:00
    transport = FakeTransport(story("You climb the stairs and put out the candle."))
    teller(conn, transport).play("t1", "I go to sleep.")
    assert "goes to bed for the night" in transport.requests[0]["body"]["messages"][1]["content"]
    now = status(conn)
    assert (now.location_id, now.clock.day, now.clock.time) == ("wardstone_room", 3, "06:30")


def test_in_the_evening_nobody_is_sent_to_bed_for_talking_of_it(conn):
    at(conn, "storm_hall", DAY + 5 * 60)
    transport = FakeTransport(story("She laughs and shakes her head at you."))
    teller(conn, transport).play("t1", "I ask Ida why she cannot sleep.")
    assert status(conn).clock.day == 2


def test_nobody_lends_more_than_they_have(conn):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 20 WHERE npc_id = 'pfaff'")
    before = conn.execute("SELECT money_pennies FROM player").fetchone()[0]
    transport = FakeTransport(story("Wendel digs in his pocket and counts.", [
        {"type": "borrow", "lender": "Wendel Pfaff", "amount": "5 Groschen", "due": "the day after tomorrow"}]))
    result = teller(conn, transport).play("t1", "I borrow 5 Groschen from Wendel.")
    assert "people here have Wendel Pfaff" in transport.requests[0]["body"]["messages"][1]["content"]
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == before + 20
    assert len(result.corrections) == 1 and result.corrections[0].startswith("Trimmed: Wendel Pfaff gives only")


def test_a_refusal_says_why(conn):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 0 WHERE npc_id = 'pfaff'")
    transport = FakeTransport(story("Wendel digs in his pocket and counts.", [
        {"type": "borrow", "lender": "Wendel Pfaff", "amount": "5 Pfennig"}]))
    result = teller(conn, transport).play("t1", "I borrow something from Wendel.")
    assert result.corrections == ("Did not happen: borrow 5 Pfennig from Wendel Pfaff (Wendel Pfaff does not have that much to lend.)",)


@pytest.mark.parametrize("raw, told", [
    ("}Ida looks up.", "Ida looks up."), ("[[Ida Kessler]]“Yes.”", "[[Ida Kessler]]“Yes.”"),
    ("Ida Kessler s fingers twitch.", "Ida Kessler's fingers twitch."), ("{ \n The wind.", "The wind."),
])
def test_what_is_left_of_broken_json_is_not_shown(raw, told):
    assert turn_pipeline._story(raw) == told


def test_the_named_place_grows_no_twin_even_with_a_neighbour(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("You walk down, and the shingle crunches.", [
        {"type": "move", "to": "Lake Gate", "new_place": "An old gate by the water.", "near": "Shingle Shore"}]))
    teller(conn, transport).play("t1", "I go to the Lake Gate.")
    assert status(conn).location_id == "ferry_landing"


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_after_curfew_the_way_is_the_dies_and_the_story_is_told_so(conn):
    at(conn, "wardstone_room", NIGHT)
    transport = FakeTransport(story("You pull off your boots and carry them in your hand."))
    teller(conn, transport).play("t1", "I sneak into the library.")
    assert "whether the character reaches Library unseen is the die's" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == "wardstone_room" and "Slip through" in status(conn).open_roll.reason


def test_five_groschen_are_not_five_pfennig(conn):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 60 WHERE npc_id = 'pfaff'")
    transport = FakeTransport(story("Wendel counts the coins into your hand.", [
        {"type": "borrow", "lender": "Wendel Pfaff", "amount": 5, "owed": 6}]))
    teller(conn, transport).play("t1", "I borrow 5 Groschen from Wendel.")
    assert tuple(conn.execute("SELECT lent, owed FROM debt").fetchone()) == (50, 60)


def test_breakfast_is_also_a_verb(conn):
    at(conn, "wardstone_room", 36 * 60 + 30)  # day 3, 06:30
    transport = FakeTransport(story("The porridge steams, and the hall hums."))
    teller(conn, transport).play("t1", "I go to breakfast.")
    now = status(conn)
    assert now.location_id == "storm_hall" and now.clock.time >= "07:00"


@pytest.mark.parametrize("words, who", [
    ("I look for Wendel and pay him the Groschen back.", "Wendel Pfaff"), ("I go to Wendel.", "Wendel Pfaff"),
    ("I quickly walk over to Wendel Pfaff now.", "Wendel Pfaff"), ("I ask Ida about Wendel.", None),
    ("I look for Wendel's cap.", None), ("I'll look for Wendel tomorrow.", None), ("I look for trouble with everyone.", None),
    ("I think of Wendel.", None),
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
    teller(conn, FakeTransport(story("Wendel counts the coins into your hand.", [
        {"type": "borrow", "lender": "Wendel Pfaff", "amount": "5 Groschen"}]))).play("t1", "I borrow 5 Groschen from Wendel.")
    put(conn, "library")
    where = conn.execute("SELECT location_id FROM npc WHERE npc_id = 'pfaff'").fetchone()[0]  # his timetable took him on
    transport = FakeTransport(story("Wendel takes the coins and nods at you.", [
        {"type": "pay", "amount": "5 Groschen", "to": None, "reason": "back"}]))
    teller(conn, transport).play("t2", "I look for Wendel and pay him the 5 Groschen back.")
    assert "Wendel Pfaff, whom they look for, is there" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == where != "library"
    assert conn.execute("SELECT owed FROM debt").fetchone()[0] == 0


def test_sentences_of_the_last_turns_do_not_come_back(conn):
    old = "The mist over the lake has thinned into sluggish swathes. On the shore stands a lonely figure in a coarse cloak."
    new = "You climb the stairs, and the wood creaks beneath you. Up in the dormitory a single lantern still burns for you."
    said = "[[Wendel Pfaff]]“The mist over the lake has thinned into sluggish swathes.”"
    assert turn_pipeline._unrepeated(f"{old} {new}", f"You: x\n{old}") == new
    assert turn_pipeline._unrepeated(f"{said} {new}", old) == f"{said} {new}"
    assert turn_pipeline._unrepeated(f"{said} {old} {new}", old) == f"{said} {new}"
    half = "Inside sits “the Count” with folded arms at the long table. "
    assert turn_pipeline._unrepeated(half + new, half) == half + new  # only whole sentences go
    assert turn_pipeline._unrepeated(old, old) == old  # nothing would be left
    game = teller(conn, FakeTransport(story(old), story(f"{old} {new}")))
    game.play("t1", "I look around.")
    assert game.play("t2", "I wait a moment.").narration == new


def test_a_marked_name_with_an_s_is_a_genitive():
    assert turn_pipeline._story("[[Ida Kessler]]s fingers twitch over the binding.").startswith("Ida Kessler's fingers twitch")


ASKED = "You sit down with Wendel at the table. He puts down the spoon and looks at you for a long time."


def ask(conn, text, answer, narrated=ASKED):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'pfaff'")
    transport = FakeTransport(chat(json.dumps({"text": narrated, "changes": [], "roll": None, "answer": answer})))
    return teller(conn, transport).play("t1", text).narration, transport.requests[0]["body"]


def test_whoever_is_asked_answers(conn):
    told, body = ask(conn, "I ask Wendel what I owe him.", {"who": "Wendel", "words": "“Five Groschen. By Tuesday.”"})
    assert told == ASKED + " [[Wendel Pfaff]]“Five Groschen. By Tuesday.”"
    schema = body["response_format"]["json_schema"]["schema"]
    assert "answer" in schema["required"] and schema["properties"]["answer"]["type"] == "object"


@pytest.mark.parametrize("answer, narrated", [
    (None, ASKED), ({"who": "Wendel", "words": ""}, ASKED), ({"who": "me", "words": "What do I owe you?"}, ASKED),
    ({"who": "Wendel", "words": "Five Groschen, you know that."}, ASKED + " [[Wendel Pfaff]]“Too much.”"), ("kaputt", ASKED),
])
def test_an_answer_that_is_there_or_empty_changes_nothing(conn, answer, narrated):
    assert ask(conn, "I ask Wendel what I owe him.", answer, narrated)[0] == narrated


def test_without_talk_no_answer_is_asked_for(conn):
    told, body = ask(conn, "I look out of the window.", {"who": "Wendel", "words": "Yes, yes, all right."})
    assert told == ASKED and "answer" not in body["response_format"]["json_schema"]["schema"]["properties"]


def test_by_day_to_bed_is_a_nap_in_ones_bed(conn):
    at(conn, "library", DAY)
    before = status(conn).clock
    teller(conn, FakeTransport(story("You go up to the dormitory, lie down and sleep for a while."))).play(
        "t1", "I go to bed.")
    now = status(conn)
    assert now.location_id == "wardstone_room" and now.clock.day == before.day and now.clock.time > before.time


def test_a_name_in_a_sentence_is_no_speaker():
    told = turn_pipeline._story("[[an older student]]“Late again?”Inside sits [[Casimir von Dornhagen]] with folded arms at the table.")
    assert told == "[[an older student]]“Late again?” Inside sits Casimir von Dornhagen with folded arms at the table."


def test_who_speaks_without_a_mark_is_not_answered_twice(conn):
    told = ASKED + " “Then let us go, but I warn you,” he says."
    assert ask(conn, "I ask Wendel whether he comes along.", {"who": "Wendel", "words": "Now? I am hungry."}, told)[0] == told


@pytest.mark.parametrize("words, assault", [
    ("I playfully hit Rosamund on the shoulder and grin.", False), ("I slap Wendel on the shoulder.", False),
    ("I hit Rosamund in the face.", True), ("I playfully hit Rosamund in the face.", True),
    ("I playfully slap Rosamund on the bottom.", True), ("I hit Rosamund.", True),
])
def test_a_cuff_among_friends_is_no_assault(words, assault):
    assert turn_pipeline.unwanted_act(words) is assault


def test_early_to_bed_sleeps_through_the_curfew(conn):
    at(conn, "wardstone_room", 23 * 60 + 35)  # day 2, 17:35: twelve hours would end at 05:35
    teller(conn, FakeTransport(story("You lie down, pull up the blanket and fall asleep at once."))).play("t1", "I go to sleep.")
    now = status(conn).clock
    assert (now.day, now.time) == (3, "06:30")


def test_who_listens_at_a_locked_door_stands_before_it(conn):
    at(conn, "practice_hall", DAY)
    transport = FakeTransport(story("You lay your ear against the wood. Nothing stirs behind it, not a sound.", [
        {"type": "move", "to": "Old Wing", "new_place": None, "near": None}]))
    game = teller(conn, transport)
    result = game.play("t1", "I sneak to the old wing and listen at the door.")
    assert status(conn).location_id == "sturmfels" and result.turn is None
    assert "The locked door to Old Wing is there" in transport.requests[0]["body"]["messages"][1]["content"]
    put(conn, "practice_hall")
    assert game._heads_for("I go to the old wing and pick the lock.") is None


def rolled(conn, text, **roll):
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 600 WHERE npc_id = 'dornhagen'")
    proposal = {"skill": "Persuasion", "difficulty": "average", "against": None, "reason": "talk Casimir round", "duration": "moment",
                "win": "money", "item": None, "source": "Casimir von Dornhagen", "worth": 3, "loss": False, "formula": None} | roll
    reply = chat(json.dumps({"text": "You lean forward and lower your voice until only he can hear you.", "changes": [], "roll": proposal}))
    result = teller(conn, FakeTransport(reply)).play("t1", text)
    assert result.turn is not None and result.turn.status == "awaiting_roll", result.corrections
    return conn.execute("SELECT on_success_json FROM open_roll").fetchone()[0]


def test_a_roll_for_a_loan_wins_no_money_beside_it(conn):
    assert "add_money" not in rolled(conn, "I ask Casimir to lend me three Groschen.")


def test_what_a_roll_wins_counts_in_the_coin_that_was_named(conn):
    assert '"pennies": 30' in rolled(conn, "I bet Casimir three Groschen that I can climb the tower.").replace("\":3", "\": 3")


def test_the_reply_is_told_who_is_there_on_arrival(conn):
    at(conn, "library", 22 * 60 + 30)  # day 2, 16:30
    transport = FakeTransport(story("You step into the Practice Hall."))
    game = teller(conn, transport)
    game.play("t1", "I go to the training room.")
    asked = transport.requests[0]["body"]["messages"][1]["content"]
    line = next(line for line in asked.splitlines() if "There when they arrive" in line)
    here = [n.name for n in queries.look(conn, campaign_id=CAMPAIGN, player_id=PLAYER).npcs]
    assert here and all(name in line for name in here) and "Ida Kessler" not in line


def test_nobody_waits_at_the_lake(conn):
    at(conn, "library", 22 * 60 + 30)
    transport = FakeTransport(story("The lake lies still."))
    teller(conn, transport).play("t1", "I go to the lake.")
    assert "Nobody with a name is there when they arrive" in transport.requests[0]["body"]["messages"][1]["content"]


@pytest.mark.parametrize("words, place", [
    ("I go to the common room and sit down by the fire.", "wardstone_room"), ("I go to my room.", "wardstone_room"),
    ("I go to the common room of Emberhold.", "emberhold_room"), ("I ask Ida about her room.", None), ("I go to Ida's room.", None),
])
def test_the_common_room_is_their_own(conn, words, place):
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")  # beside them: no need to go to her (336)
    assert teller(conn, FakeTransport())._heads_for(words) == place


def test_a_lesson_names_its_teacher_and_who_sits_there(conn):  # decision 332
    at(conn, "library", 14 * 60 + 20)  # day 2, 08:20: Formelkunde at 08:30
    transport = FakeTransport(story("The door to the Formulae Room stands open."))
    teller(conn, transport).play("t1", "I go to Formulae.")
    asked = transport.requests[0]["body"]["messages"][1]["content"]
    line = next(line for line in asked.splitlines() if line.startswith("Timetable: the player's words name"))
    there = [n.name for n in queries.look(conn, campaign_id=CAMPAIGN, player_id=PLAYER).npcs]
    met = line.split("There when they arrive: ")[1]
    assert met.startswith("Magister Ruprecht Kaltenbach") and "Magister Ruprecht Kaltenbach" in there and all(name in met for name in there)


def test_a_turn_asked_again_without_its_roll_keeps_its_hints(conn):  # decision 333
    at(conn, "library", DAY)
    lie = {"open": True, "costs": True, "why": "it is a lie"}  # the storyteller says itself that the die decides, and forgets the roll
    transport = FakeTransport(*[chat(json.dumps({"text": "The lake lies still, and nobody answers you.", "changes": [], "roll": None, "die": lie})) for _ in range(8)])
    teller(conn, transport).play("t1", "I go to the lake and pretend to be the Rector's messenger.")
    asked = [r["body"]["messages"] for r in transport.requests]
    first, last = asked[0][1]["content"], asked[-1][1]["content"]
    assert len(asked) > 1 and first != last
    assert "set out for Shingle Shore" in last and "Nobody with a name is there" in last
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
    transport = FakeTransport(story("You walk into the Storm Hall, where Wendel sits at his table.", [
        {"type": "move", "to": "Storm Hall"}, {"type": "pay", "amount": 3, "to": "Wendel Pfaff", "reason": "back"}]))
    teller(conn, transport).play("t1", "I look for Wendel and pay him the 3 Groschen back.")
    assert "Wendel Pfaff, whom they look for, is right here" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == here and owed(conn) == 0


@pytest.mark.parametrize("words, left", [
    ("I pay Wendel the 3 Groschen back.", 0),
    ("I give Wendel one Groschen back.", 20),
    ("I settle my debt with Wendel.", 0),
    ("I promise Wendel to pay the 3 Groschen back tomorrow.", 30),
    ("I do not pay Wendel the 3 Groschen back.", 30),
    ("I give Wendel his book back.", 30),
    ("I say to Wendel: “I pay you the 3 Groschen back.”", 30),
])
def test_money_the_player_pays_back_is_paid_where_the_reply_forgets_it(conn, words, left):  # decision 334
    with_wendel(conn)
    teller(conn, FakeTransport(story("Wendel looks up and nods at you, his hands full of flour."))).play("t1", words)
    assert owed(conn) == left


def test_money_for_someone_who_is_elsewhere_stays_in_the_purse(conn):  # decision 334
    with_wendel(conn)
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'pfaff'")
    before = conn.execute("SELECT money_pennies FROM player").fetchone()[0]
    result = teller(conn, FakeTransport(story("You lay the coins out for him.", [
        {"type": "pay", "amount": 3, "to": "Wendel Pfaff", "reason": "back"}]))).play("t1", "I lay out money.")
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == before and owed(conn) == 30
    assert any("Wendel Pfaff" in line for line in result.corrections)


def test_a_locked_place_under_a_longer_name_grows_no_double(conn):  # decision 334
    at(conn, "sturmfels", DAY)
    game = teller(conn, FakeTransport(story("The door stays shut, and only the wind moves through the passage.", [
        {"type": "move", "to": "Old Wing (bricked up)", "new_place": "A damp passage.", "near": "Storm Hall"}])))
    assert game._place_named("Old Wing (bricked up)", "Storm Hall") == "old_wing"
    game.play("t1", "I look around.")
    assert conn.execute("SELECT count(*) FROM grown_place").fetchone()[0] == 0


def test_listening_at_a_locked_door_rolls_for_no_lock(conn):  # decision 334
    at(conn, "library", DAY)
    roll = {"skill": "Locks and Latches", "difficulty": "average", "against": None, "duration": "moment",
            "reason": "opening the lock of the Old Wing without having the key", "win": "nothing", "item": None,
            "source": None, "worth": "0", "loss": False}
    teller(conn, FakeTransport(story("You lay your ear against the door. Behind it something scrapes over the stone.", [
        {"type": "move", "to": "Old Wing"}], roll=roll))).play("t1", "I sneak to the Old Wing and listen at the door.")
    assert status(conn).open_roll is None and status(conn).location_id == "sturmfels"


def purse(conn):
    return conn.execute("SELECT money_pennies FROM player").fetchone()[0]


def pack(conn):
    return dict(conn.execute("SELECT item_id, quantity FROM inventory WHERE quantity > 0").fetchall())


def test_a_purchase_takes_the_money_and_fills_the_pack(conn):  # decision 335
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    transport = FakeTransport(story("[[the tanner]]“Two Groschen.” You pay and pocket the gloves.", [
        {"type": "buy", "item": "leather gloves", "quantity": 1, "amount": 2, "seller": "the tanner"}]))
    teller(conn, transport).play("t1", "I buy a pair of leather gloves.")
    assert "The player's words ask to buy or order something" in transport.requests[0]["body"]["messages"][1]["content"]
    assert purse(conn) == before - 20 and pack(conn)["leather-gloves"] == 1
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'eck'")
    teller(conn, FakeTransport(story("Rosamund puts them on and nods.", [
        {"type": "hand_over", "item": "leather gloves", "quantity": 1, "to": "Rosamund Eck"}]))).play(
            "t2", "I give Rosamund the leather gloves.")
    assert "leather-gloves" not in pack(conn)


def test_a_purchase_beyond_the_purse_gives_nothing(conn):  # decision 335
    at(conn, "kesselhaven", DAY)
    before = purse(conn), pack(conn)
    result = teller(conn, FakeTransport(story("The trader holds out the cloak to you.", [
        {"type": "buy", "item": "silk cloak", "quantity": 1, "amount": "90 Gulden", "seller": None}]))).play(
            "t1", "I buy the silk cloak.")
    assert (purse(conn), pack(conn)) == before and any("silk cloak" in line for line in result.corrections)


@pytest.mark.parametrize("order", [1, -1])
def test_the_ferry_is_paid_once(conn, order):  # decision 335
    at(conn, "ferry_landing", DAY)
    before = purse(conn)
    changes = [{"type": "move", "to": "Kesselhaven"}, {"type": "pay", "amount": "2 Pfennig", "to": "the ferryman", "reason": "passage"}]
    teller(conn, FakeTransport(story("The ferry crosses over.", changes[::order]))).play("t1", "I go to Kesselhaven.")
    assert status(conn).location_id == "kesselhaven" and purse(conn) == before - 2


def test_who_is_quits_is_not_paid_again(conn):  # decision 335
    with_wendel(conn)
    conn.execute("UPDATE debt SET owed = 0")
    before = purse(conn)
    pay = [{"type": "pay", "amount": 3, "to": "Wendel Pfaff", "reason": "Debts"}]
    teller(conn, FakeTransport(story("Wendel nods. “Even.”", pay))).play("t1", "I ask Wendel whether we are even now.")
    assert purse(conn) == before
    conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = 'pfaff'", (status(conn).location_id,))
    teller(conn, FakeTransport(story("Wendel takes the coins.", pay))).play("t2", "I give Wendel 3 Pfennig for a loaf.")
    assert purse(conn) == before - 3


@pytest.mark.parametrize("words, what", [
    ("I go to class.", "Formulae"), ("I go to the next lesson.", "Formulae"),
    ("I make my way to class.", "Formulae"), ("I do not go to class.", None),
    ("I ask Ida about the lesson.", None), ("Tomorrow I go to class.", None),
    ("I go to Beast Lore.", None), ("After class I go to the lake.", None),
])
def test_to_class_means_the_next_lesson(conn, words, what):  # decision 335
    at(conn, "library", 13 * 60 + 20)  # day 2, 07:20
    found = teller(conn, FakeTransport())._appointment(words)
    assert (found[0].what if found else None) == what


@pytest.mark.parametrize("words, meets", [
    ("I ask Lene whether she goes to the lake with me tomorrow evening.", True), ("“Meet me at the lake tonight,” I say.", True),
    ("I ask Ida to meet me on Saturday.", True), ("I ask Ida whether she goes to the lake with me.", False),
    ("I ask Lene what the weather will be tomorrow.", False), ("I'll go to the lake tomorrow.", False),
])
def test_who_asks_for_a_meeting(words, meets):  # decision 335
    assert turn_pipeline._says(turn_pipeline.MEET_WORDS, words) is meets


def test_the_one_sought_is_met_and_not_in_a_made_up_room(conn):  # decision 335
    at(conn, "storm_hall", DAY)
    game = teller(conn, FakeTransport(story("Wendel is waiting in the chamber.", [
        {"type": "move", "to": "Debtors' Chamber", "new_place": "A narrow chamber.", "near": "Storm Hall"}])))
    goal = game._heads_for("I look for Wendel.")
    game.play("t1", "I look for Wendel.")
    assert goal is not None and status(conn).location_id == goal


@pytest.mark.parametrize("amount, told, paid", [
    (2, "The trader pushes them over to you.", 20), ("two Groschen", "The trader nods and reaches behind him to the shelf.", 20), (2, "“Two Pfennig,” he says and holds out his hand.", 2),
    ("3 Pfennig", "The trader nods and reaches behind him to the shelf.", 3), ("2", "“Two Groschen, not a Pfennig less.”", 20),
])
def test_what_a_price_means(conn, amount, told, paid):  # decision 335
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    teller(conn, FakeTransport(story(told, [
        {"type": "buy", "item": "honey sweet", "quantity": 1, "amount": amount, "seller": "the trader"},
        {"type": "pay", "amount": "2 Groschen", "to": "the trader", "reason": "honey sweet"}]))).play("t1", "I buy a honey sweet.")
    assert purse(conn) == before - paid and pack(conn)["honey-sweet"] == 1


def test_the_same_meeting_is_kept_once(conn):  # decision 335
    at(conn, "beast_yard", DAY)
    meet = {"type": "appointment", "who": "Lene Achterberg", "place": "Shingle Shore", "day": "tomorrow", "at": "18:00", "what": "walk"}
    game = teller(conn, FakeTransport(story("Lene nods and throws hay into the manger.", [meet]), story("Lene nods once more and smiles.", [meet])))
    game.play("t1", "I ask Lene whether she goes to the lake with me tomorrow evening.")
    result = game.play("t2", "Agreed, then?")
    assert conn.execute("SELECT count(*) FROM appointment").fetchone()[0] == 1 and not result.corrections


@pytest.mark.parametrize("raw, clean", [
    ("He shakes his head. ,,I carry no lanterns.“", "He shakes his head. “I carry no lanterns.”"),
    ("He nods. “Ask the smith. Or wait.[[the trader]]” He leaves.", "He nods. [[the trader]]“Ask the smith. Or wait.” He leaves."),
    ("[[Ida]]“Yes.” Then [[Lene]]“No.”", "[[Ida]]“Yes.” Then [[Lene]]“No.”"),
])
def test_a_mark_behind_the_words_goes_before_them(raw, clean):  # decision 335
    assert turn_pipeline._story(raw) == clean


@pytest.mark.parametrize("words, who", [
    ("I ask Casimir whether he forgives me.", "Casimir von Dornhagen"), ("I sit down beside Lene and read.", "Lene Achterberg"),
    ("I say quietly to Ida: “Come along.”", "Ida Kessler"), ("I give Rosamund the gloves.", "Rosamund Eck"),
    ("I kiss Lene.", "Lene Achterberg"), ("I steal the purse from Casimir.", "Casimir von Dornhagen"),
    ("I ask about Casimir.", None), ("I think of Lene.", None), ("I'll ask Casimir tomorrow.", None),
    ("I ask Lene whether she goes to the lake with me tomorrow at 18:00.", "Lene Achterberg"),
    ("When I see Lene, I ask Lene.", None), ("“Just ask Casimir,” I say.", None),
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
    game = teller(conn, transport := FakeTransport(story("You look around, but he is nowhere to be seen.")))
    game._met_at = lambda name, place: place
    game.play("t1", "I ask Casimir whether he forgives me.")
    assert "Casimir von Dornhagen is not here now" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).location_id == "library"


@pytest.mark.parametrize("words, time", [
    ("I wait until 22:00 and read.", "22:00"), ("I wait until 17:30.", "17:30"), ("I stay here until six o'clock.", "18:00"),
    ("I do not wait until 22:00.", None), ("I ask Ida whether I should wait until 22:00.", None), ("I wait until 15:00.", None),
])
def test_waiting_until_an_hour(conn, words, time):  # decision 336
    at(conn, "library", DAY)
    game = teller(conn, transport := FakeTransport(*[story("Time passes, and the shadows wander across the floor.") for _ in range(2)]))
    game.play("t1", words)
    asked = transport.requests[0]["body"]["messages"][1]["content"]
    assert (f"it is {time} now" in asked) if time else ("The character has waited" not in asked)
    assert not time or f"Day 2, {time}" in asked


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_waiting_and_then_sneaking_meets_the_curfew(conn):  # decision 336
    at(conn, "storm_hall", DAY + 4 * 60)
    teller(conn, FakeTransport(story("It strikes ten, and you creep to the door."))).play("t1", "I wait until 22:00 and sneak into the library.")
    now = status(conn)
    assert now.clock.time >= "22:00" and now.open_roll is not None and now.location_id == "storm_hall"


def test_what_the_die_decides_has_not_happened_yet(conn):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    roll = {"skill": "Sleight of Hand", "difficulty": "hard", "against": "Casimir von Dornhagen", "duration": "moment",
            "reason": "stealing the purse", "win": "money", "item": None, "source": "Casimir von Dornhagen",
            "worth": "Casimir's purse (contents unknown)", "loss": False}
    before = pack(conn), conn.execute("SELECT count(*) FROM deed").fetchone()[0]
    transport = FakeTransport(story("You slide your hand under the table and feel for the pouch.", [
        {"type": "receive", "giver": "Casimir von Dornhagen", "what": "money", "item": None, "amount": 0, "reason": "gestohlen"},
        {"type": "hand_over", "item": "letter from home", "quantity": 1, "to": None},
        {"type": "deed", "text": "Stole a fellow student's purse."}], roll=roll))
    result = teller(conn, transport).play("t1", "I secretly steal the purse from Casimir.")
    assert len(transport.requests) == 1 and status(conn).open_roll is not None and not result.corrections
    assert (pack(conn), conn.execute("SELECT count(*) FROM deed").fetchone()[0]) == before


def test_a_challenge_is_answered_not_rolled(conn):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    transport = FakeTransport(story("[[Casimir von Dornhagen]]“With pleasure.” He draws his wand.", [{"type": "duel", "with": "Casimir von Dornhagen"}]))
    teller(conn, transport).play("t1", "I challenge Casimir to a formal duel.")
    assert "challenge someone to a formal duel" in transport.requests[0]["body"]["messages"][1]["content"]
    assert status(conn).duel is not None


def test_a_failed_story_waits_only_once(conn):  # decision 336
    at(conn, "library", DAY)
    words = "I wait until 17:00 and read."
    with pytest.raises(ModelError):
        teller(conn, FakeTransport(*[chat("nichts") for _ in range(4)])).play("t1", words)
    assert left_a_turn(conn, CAMPAIGN, "t1")  # so the input can be taken back
    transport = FakeTransport(story("The shadows wander across the floor until the bell strikes."))
    result = teller(conn, transport).play("t1", words)
    assert result.narration and status(conn).clock.time == "17:05" and status(conn).clock.day == 2
    assert "The character has waited" in transport.requests[0]["body"]["messages"][1]["content"]


@pytest.mark.parametrize("words, offer, paid, got", [
    ("I buy two honey sweets.", "Honey sweets are three Pfennig apiece or five for half a dozen.", 6, 2),
    ("I go into the shop and buy Ida two honey sweets.", "Two honey sweets, you say? They cost a Groschen together.", 10, 2),
    ("I buy a honey sweet.", "Nine Groschen, not a Pfennig less.", 0, 0),  # more than they have
    ("I buy two honey sweets.", "Sold out, come back tomorrow.", 0, 0),
])
@pytest.mark.parametrize("answer", ["“Yes, I'll take them.”", "I pay.", "Agreed, I lay down the money."])
def test_a_purchase_is_settled_when_the_player_agrees_to_the_price(conn, words, offer, paid, got, answer):  # 336, 342
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    game = teller(conn, FakeTransport(story(f"Inside it smells of sugar. [[the shopkeeper]]“{offer}”"),
                                      story("She nods and wipes the counter.")))
    game.play("t1", words)
    assert purse(conn) == before and not pack(conn).get("honey-sweets")
    game.play("t2", answer)
    assert purse(conn) == before - paid and sum(pack(conn).get(k, 0) for k in ("honey-sweet", "honey-sweets")) == got


def test_a_bought_sweet_can_be_given_away(conn):  # decision 336
    at(conn, "kesselhaven", DAY)
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'kessler'")
    game = teller(conn, FakeTransport(
        story("Inside it smells of sugar. [[the shopkeeper]]“Three Pfennig apiece.”"),
        story("She counts the coins and hands you the bag."),
        story("Ida takes it and smiles.", [{"type": "hand_over", "item": "honey sweet", "quantity": 1, "to": "Ida Kessler"}])))
    game.play("t1", "I buy two honey sweets.")
    game.play("t1b", "I take them.")
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'kessler'")  # her timetable called her away
    result = game.play("t2", "I give Ida a honey sweet.")
    assert not result.corrections and pack(conn)["honey-sweets"] == 1


def test_a_stolen_purse_pays_once(conn):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    roll = {"skill": "Sleight of Hand", "difficulty": "easy", "against": "Casimir von Dornhagen", "duration": "moment",
            "reason": "stealing the purse", "win": "money", "item": None, "source": "Casimir von Dornhagen", "worth": 5, "loss": False}
    game = teller(conn, FakeTransport(
        story("You feel for the pouch while he reads.", roll=roll),
        story("The pouch slides into your pocket.", [{"type": "receive", "giver": "Casimir von Dornhagen", "what": "money",
                                                      "item": None, "amount": "3 Groschen", "reason": "gestohlen"}])))
    game.play("t1", "I secretly steal the purse from Casimir.")
    before = purse(conn)
    result = game.roll("t2", 19)
    gained = sum(e.pennies for r in (result.turn, *result.more) for e in r.effects if e.type == "add_money")
    assert purse(conn) - before == gained and sum(e.type == "add_money" for r in (result.turn, *result.more) for e in r.effects) == 1


@pytest.mark.parametrize("wins, talked", [(0, 0), (1, 1)])
def test_walking_away_ends_the_duel(conn, wins, talked):  # decision 336
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    game = teller(conn, transport := FakeTransport(
        story("He draws his wand and steps into the middle of the room.", [{"type": "duel", "with": "Casimir von Dornhagen"}]),
        story("You turn round and walk out, the wind is cold.")))
    game.play("t1", "I challenge Casimir to a formal duel.")
    assert conn.execute("UPDATE duel SET wins = ?", (wins,)).rowcount == 1

    game.play("t2", "I go to the courtyard.")
    assert status(conn).duel is None and status(conn).location_id == "sturmfels" and len(transport.requests) == 2
    assert conn.execute("SELECT count(*) FROM talk WHERE text LIKE '%duel%'").fetchone()[0] == talked


def test_the_theft_is_where_the_other_one_is(conn):  # decision 336
    at(conn, "wardstone_room", DAY + 2 * 60)
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'dornhagen'")
    roll = {"skill": "Sleight of Hand", "difficulty": "easy", "against": "Casimir von Dornhagen", "duration": "moment",
            "reason": "stealing the purse", "win": "money", "item": None, "source": "Casimir von Dornhagen", "worth": 5, "loss": False}
    move = {"type": "move", "to": "Passage outside the Storm Hall", "new_place": "An empty passage.", "near": "Storm Hall"}
    game = teller(conn, FakeTransport(story("He leans against a pillar, and you creep closer.", [move], roll=roll)))
    game._met_at = lambda name, place: place
    game.play("t1", "I secretly steal the purse from Casimir.")
    assert status(conn).location_id == "storm_hall" and status(conn).open_roll is not None


@pytest.mark.parametrize("words, place", [
    ("I ask Lene whether she goes to the lake with me tomorrow at 18:00.", "lake_shore"),
    ("I ask Lene whether we meet in the library tomorrow evening.", "library"),
    ("I ask Lene whether we meet tomorrow evening.", None),
])
def test_a_meeting_is_where_the_player_said(conn, words, place):  # decision 337
    at(conn, "beast_yard", DAY)
    meet = {"type": "appointment", "who": "Lene Achterberg", "place": "Shore Path", "day": "tomorrow", "at": "18:00", "what": "walk"}
    result = teller(conn, FakeTransport(story("Lene nods and throws hay into the manger.", [meet]))).play("t1", words)
    found = [row[0] for row in conn.execute("SELECT location_id FROM appointment")]
    assert found == ([place] if place else []) and bool(result.corrections) == (place is None)


def test_the_rival_comes_along_to_the_duel(conn):  # decision 337
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'dornhagen'")
    result = teller(conn, FakeTransport(story("He leads the way to the Practice Hall and draws his wand.", [
        {"type": "move", "to": "Practice Hall"}, {"type": "duel", "with": "Casimir von Dornhagen"}]))).play(
            "t1", "I challenge Casimir to a formal duel.")
    assert status(conn).location_id == "practice_hall" and status(conn).duel is not None and not result.corrections


@pytest.mark.parametrize("words, asked", [
    ("I secretly steal the purse from Casimir.", True), ("I steal away.", False), ("I do not want to steal.", False),
])
def test_stealing_asks_for_the_die(conn, words, asked):  # decision 337
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    transport = FakeTransport(story("You stand close behind him and wait for the moment.", die=SURE))
    teller(conn, transport).play("t1", words)
    assert ("The player's words steal" in transport.requests[0]["body"]["messages"][1]["content"]) == asked


@pytest.mark.parametrize("words, told, left", [
    ("I give Ida a honey sweet.", "Ida takes it and smiles briefly.", 2), ("I give Ida two honey sweets.", "Ida nods and pockets them.", 1),
    ("I give Ida all the honey sweets.", "Ida laughs out loud.", 0), ("I give Ida a honey sweet.", "Ida declines it with a wave of her hand.", 3),
    ("I'll give Ida a honey sweet tomorrow.", "Ida raises an eyebrow.", 3), ("I ask Ida whether I should give her a honey sweet.", "Ida nods.", 3),
])
def test_what_the_words_give_leaves_the_pack(conn, words, told, left):  # decision 338
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")
    game = teller(conn, FakeTransport(story("The trader counts them into your hand.", [
        {"type": "buy", "item": "honey sweets", "quantity": 3, "amount": "9 Pfennig", "seller": "the trader"}]),
        story(f"You put the pouch on the table. {told}")))
    game.play("t1", "I buy honey sweets.")
    result = game.play("t2", words)
    assert pack(conn).get("honey-sweets", 0) == left and not result.corrections


def test_nothing_is_handed_to_someone_elsewhere(conn):  # decision 338
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'kesselhaven' WHERE npc_id = 'kessler'")
    before = pack(conn)
    transport = FakeTransport(story("You put the letter for her on the table.", [
        {"type": "hand_over", "item": "letter from home", "quantity": 1, "to": "Ida Kessler"}]))
    result = teller(conn, transport).play("t1", "I put the letter down for Ida.")
    assert pack(conn) == before and result.corrections


def test_the_story_may_move_the_duel(conn):  # decision 338
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    game = teller(conn, FakeTransport(
        story("He draws his wand and steps into the middle of the room.", [{"type": "duel", "with": "Casimir von Dornhagen"}]),
        story("You face each other in the yard, the wind tears at your cloaks.", [{"type": "move", "to": "Gate Court"}],
              roll={"skill": "Athletics", "difficulty": "average", "against": "Casimir von Dornhagen", "reason": "leading the attack", "duration": "moment",
                    "win": "nothing", "item": None, "source": None, "worth": 0, "loss": False})))
    game.play("t1", "I challenge Casimir to a formal duel.")
    game.play("t2", "I attack.")
    where = conn.execute("SELECT location_id FROM npc WHERE npc_id = 'dornhagen'").fetchone()[0]
    assert status(conn).duel is not None and status(conn).location_id == where == "sturmfels"


def test_no_duel_to_yield_is_no_news(conn):  # decision 338
    at(conn, "library", DAY)
    result = teller(conn, FakeTransport(story("Nobody raises a wand, and it stays quiet.", [{"type": "duel", "with": None}]))).play("t1", "I read.")
    assert not result.corrections


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_the_patrol_takes_the_points_once(conn):  # decision 338
    at(conn, "storm_hall", NIGHT)
    conn.execute("UPDATE npc SET location_id = 'wardstone_room' WHERE npc_id = 'vossberg'")
    game = teller(conn, FakeTransport(
        story("You creep to the door and listen into the dark passage."),
        story("Henrike lifts the pen without looking at you. “Ten points.”", [
            {"type": "points", "amount": -10, "by": "Henrike Vossberg", "reason": "out after curfew"}])))
    game.play("t1", "I sneak into the library.")
    result = game.roll("t2", 2)
    taken = [e.points for r in (result.turn, *result.more) for e in r.effects if e.type == "award_points"]
    assert len(taken) == 1 and taken[0] < 0


@pytest.mark.parametrize("reply", [[], [{"type": "hand_over", "item": "honey sweets", "quantity": 1, "to": "Ida Kessler"}]])
def test_a_gift_at_supper_is_given_at_the_table(conn, reply):  # decision 338
    at(conn, "kesselhaven", DAY)
    game = teller(conn, FakeTransport(story("The trader counts them into your hand.", [
        {"type": "buy", "item": "honey sweets", "quantity": 2, "amount": "4 Pfennig", "seller": "the trader"}]),
        story("In the hall you sit down beside Ida and put a honey sweet in front of her.", reply)))
    game.play("t1", "I buy honey sweets.")
    result = game.play("t2", "I go back to the Storm Hall for supper and give Ida a honey sweet.")
    assert status(conn).location_id == "storm_hall" and pack(conn)["honey-sweets"] == 1 and not result.corrections


@pytest.mark.parametrize("told, paid", [("“They cost two Pfennig apiece.”", 4), ("“Two Groschen apiece.”", 40), ("He pushes them over to you.", 40)])
def test_a_price_for_each_piece(conn, told, paid):  # decision 338
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    teller(conn, FakeTransport(story(f"The grocer points at a jar. {told}", [
        {"type": "buy", "item": "honey sweet", "quantity": 2, "amount": 4, "seller": "the grocer"}]))).play("t1", "I buy two honey sweets.")
    assert purse(conn) == before - paid


def test_the_rival_comes_along_to_a_new_place(conn):  # decision 338
    at(conn, "storm_hall", DAY)
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'dornhagen'")
    game = teller(conn, FakeTransport(story("He draws his wand and nods at you.", [{"type": "duel", "with": "Casimir von Dornhagen"}])))
    game.play("t1", "I challenge Casimir to a formal duel.")
    game._walks_off = False
    out = game._apply("t2", (changes.MoveTo(to="Practice Yard", new_place="A yard of sand.", near="Storm Hall"),
                             changes.DuelChange.model_validate({"type": "duel", "with": "Casimir von Dornhagen"})), check=None)
    where = conn.execute("SELECT location_id FROM npc WHERE npc_id = 'dornhagen'").fetchone()[0]
    assert status(conn).duel is not None and status(conn).location_id == where != "storm_hall" and not out.corrections


@pytest.mark.parametrize("words, rolls", [
    ("I go to the library and ask about the Sealed Stacks.", False),
    ("I tell Ida about the Sealed Stacks.", False),
    ("I ask about the Sealed Stacks and then pick the lock.", True),
    ("I go to the Sealed Stacks.", True),
])
def test_asking_about_a_locked_place_does_not_try_its_lock(conn, words, rolls):  # decision 339
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")
    reply = story("Magister Weil lifts his head and puts down the pen without saying a word.", [{"type": "move", "to": "Sealed Stacks"}])
    teller(conn, FakeTransport(reply, reply, reply)).play("t1", words)  # a lock picked is asked for once more if the reply forgot the roll (395)
    assert (conn.execute("SELECT count(*) FROM open_roll").fetchone()[0] > 0) is rolls
