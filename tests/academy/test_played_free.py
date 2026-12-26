"""Three plays with Gemini's free quota (decision 351)."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_night import night_reply
from tests.academy.test_taking import put
from tests.helpers import FakeTransport, chat
from valar import changes, queries, said, turn_pipeline


@pytest.mark.parametrize("words, on", [
    ("I promise him that I will help him after class tomorrow.", False), ("I wait until tomorrow.", True),
    ("The next morning I go to breakfast.", True), ("Early in the morning I get up.", True), ("We meet tomorrow at the lake.", False),
    ("I nod.", False),
])
def test_when_words_go_on_to_the_next_day(words, on):
    assert turn_pipeline._to_morning(words) is on


def test_a_promise_for_tomorrow_does_not_skip_the_night(conn):
    put(conn, "storm_hall", pfaff="storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60 + 35,))
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.time == "19:35"
    day = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.day
    teller(conn, FakeTransport(story("Wendel nods slowly and breathes out.", [{"type": "time", "passes": "until_next"}]))).play(
        "t1", "I promise Wendel that I will help him with his homework after class tomorrow.")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.day == day


@pytest.mark.parametrize("words, missing", [
    ("I give him my apple pie.", "apple pie"), ("I give Wendel my old knife.", "old knife"),
    ("I give him my letter.", None), ("I give him my hand.", None), ("I give her my coat.", None),
    ("I'll give him my cake tomorrow.", None), ("I eat my apple pie.", None), ("I give him my word.", None),
])
def test_giving_what_is_not_in_the_pack(words, missing):
    assert said.gives_missing(words, ["letter from home"]) == missing


def test_a_long_answer_is_cut_after_a_sentence_and_still_told(conn):
    put(conn, "kesselhaven_inn", harms="kesselhaven_inn")
    words = "The men talk of sinking water at the Glassground. " * 9
    reply = {"text": "Rieke Harms keeps wiping her glass and does not look up.", "changes": [], "roll": None,
             "answer": {"who": "Rieke Harms", "words": words}}
    told = teller(conn, FakeTransport(chat(json.dumps(reply)))).play("t1", "I say: “What is new in town?”").narration
    assert "[[" in told and told.endswith("at the Glassground.”") and len(words) > changes.ANSWER_CHARS


def test_who_leaves_by_the_timetable_remembers_the_turn_all_the_same(conn):
    """The minutes of the turn come before the memories: Ida left for the library and forgot what was said (352)."""
    from valar import schedule
    from valar.content import CONTENT
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60 + 20,))
    people = lambda: {row[0] for row in conn.execute("SELECT npc_id FROM npc WHERE location_id = 'storm_hall'")}  # noqa: E731
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'kessler'")
    assert "kessler" in people() and schedule.agenda(CONTENT, 2, 19 * 60 + 20) is not None
    teller(conn, FakeTransport(story("Ida nods at you briefly and then gets up.", [
        {"type": "bond", "who": "Ida Kessler", "memory": "They asked me about the tower.", "attitude": "same"},
        {"type": "time", "passes": "hour"}]))).play("t1", "I ask Ida about the tower.")
    assert "kessler" not in people()
    assert conn.execute("SELECT count(*) FROM npc_memory WHERE npc_id = 'kessler' AND text LIKE '%about the tower%'").fetchone()[0] == 1


@pytest.mark.parametrize("words, steals", [
    ("I secretly try to pull the purse out of the next student's pocket.", True), ("I rob Casimir.", True),
    ("I pull the pouch out of his coat.", True), ("I try to steal the book.", True),
    ("I pull the letter out of my pocket.", False), ("I pull my purse out of my pocket and pay.", False), ("I stand up.", False),
])
def test_what_counts_as_stealing(words, steals):
    assert bool(turn_pipeline.STEAL_WORDS.search(words)) is steals


def test_a_stolen_purse_has_money_in_it(conn):
    put(conn, "storm_hall")
    grab = {"skill": "Sleight of Hand", "difficulty": "average", "against": None, "reason": "pulling the purse from the pocket",
            "duration": "moment", "win": "nothing", "item": None, "source": None, "loss": False}
    before = conn.execute("SELECT money_pennies FROM player").fetchone()[0]
    master = teller(conn, FakeTransport(story("Your hand glides to the stranger's coat pocket.", roll=grab),
                                        story("The pouch lies heavy in your hand, nobody saw it.")))
    master.play("t1", "I secretly try to pull the purse out of the next student's pocket.")
    master.roll("t2", 19)
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] > before


def test_a_room_rented_from_the_street_takes_them_into_the_inn(conn):
    """Measured: "Ich miete ein Zimmer in der Versunkenen Glocke" in the town: slept in the street, nothing paid (353)."""
    put(conn, "kesselhaven")
    conn.execute("UPDATE campaign SET game_minutes = ?", (27 * 60,))
    fake = FakeTransport(story("Rieke Harms names you the price.", [{"type": "sleep"}]))
    teller(conn, fake).play("t1", "I rent a room at the Drowned Bell and sleep there.")
    assert conn.execute("SELECT location_id FROM player").fetchone()[0] == "kesselhaven_inn"
    assert "a bed for the night costs" in str(fake.requests[0]["body"])
    assert conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] < 28 * 60  # the price first, then the night


def climb(skill):
    return {"skill": skill, "difficulty": "average", "against": None, "reason": "climbing down the wall",
            "duration": "moment", "win": "nothing", "item": None, "source": None, "loss": False}


@pytest.mark.parametrize("named, rolled", [("Crystal Lore", "Athletics"), ("Acrobatics", "Acrobatics"), ("Stealth", "Stealth")])
def test_a_climb_is_rolled_on_the_body(conn, named, rolled):
    from valar import rules
    put(conn, "practice_hall")
    master = teller(conn, FakeTransport(story("You swing your legs over the ledge. Now the die decides.", roll=climb(named))))
    result = master.play("t1", "I climb out of the window and down the wall.")
    row = conn.execute("SELECT * FROM open_roll").fetchone()
    assert rules.SKILLS[row["skill_id"]].name == rolled
    assert result.narration.count("Now the die decides") == 1


@pytest.mark.parametrize("words, missing", [
    ("I sell the crystal to the trader.", "crystal"), ("I sell him the secret.", None),
    ("I sell the letter.", None), ("Should I sell the crystal?", None), ("I buy the crystal.", None),
])
def test_what_is_not_there_is_not_sold(words, missing):
    assert said.gives_missing(words, ["letter from home"]) == missing


def offered(conn, words, asked):
    """The turn before: a price named, with the player's words that asked for it."""
    teller(conn, FakeTransport(story(words))).play("t0", asked)


def test_nobody_sleeps_on_a_price_they_cannot_pay(conn):
    """Measured: "Ja, ich nehme das Zimmer" for three Groschen with one in the purse: refused, and slept there anyway (353)."""
    put(conn, "kesselhaven_inn")
    conn.execute("UPDATE campaign SET game_minutes = ?", (27 * 60,))
    conn.execute("UPDATE player SET money_pennies = 12")
    offered(conn, "Rieke Harms looks you over. [[Rieke Harms]]“For a room and breakfast, three Groschen are due.”",
            "I rent a room here and sleep.")
    fake = FakeTransport(story("You count your coins onto the counter, and it is not enough.", [
        {"type": "pay", "amount": "3 Groschen", "to": "Rieke Harms", "reason": "room"}, {"type": "sleep"}]))
    teller(conn, fake).play("t1", "Yes, I'll take the room.")
    assert "it does not reach" in str(fake.requests[0]["body"])
    assert conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] < 28 * 60
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == 12


@pytest.mark.parametrize("walk_first", [True, False])
def test_who_comes_along_is_there_on_arrival(conn, walk_first):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'lorch'")
    changes = [{"type": "move", "to": "Shingle Shore"}, {"type": "joins", "who": "Fenna Lorch"}]
    teller(conn, FakeTransport(story("You walk down to the lake together, the wind is cold.",
                                     changes if walk_first else changes[::-1]))).play("t1", "I go to the lake with Fenna.")
    assert conn.execute("SELECT location_id FROM npc WHERE npc_id = 'lorch'").fetchone()[0] == "lake_shore"


def test_no_lesson_after_the_last_one(conn):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60 + 15,))
    fake = FakeTransport(story("The passage outside the lecture hall lies still and dark."))
    teller(conn, fake).play("t1", "I go to class and volunteer.")
    assert "is not on now; next" in str(fake.requests[0]["body"])


def test_the_words_of_the_player_come_last(conn):
    fake = FakeTransport(story("You sit down and count your money."))
    teller(conn, fake).play("t1", "I sit down and count my money.")
    assert fake.requests[0]["body"]["messages"][-1]["content"].rstrip().endswith("I sit down and count my money.")


@pytest.mark.parametrize("words", [
    "I borrow three Groschen from Konrad.", "I play cards with Konrad for one Groschen.", "I accuse Konrad of cheating.",
])
def test_who_is_dealt_with_is_gone_to(conn, words):
    """Measured at the landing: cards with Konrad in the hall, told there, and nothing of it counted (354)."""
    put(conn, "ferry_landing")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'asmus'")
    teller(conn, FakeTransport(story("You go up into the hall, where Konrad Asmus sits."))).play("t1", words)
    assert conn.execute("SELECT location_id FROM player").fetchone()[0] == "storm_hall"


def test_talk_about_someone_goes_nowhere():
    assert not said.addresses("Konrad", "I tell Lene about Konrad.")
    assert not said.addresses("Konrad", "I play cards and think of Konrad.")


@pytest.mark.parametrize("words, hour", [
    ("I sneak to the Old Wing at night.", "night"), ("Tonight I go to the library.", "night"),
    ("I sneak to the lake at midnight.", "midnight"), ("I ask him what he does at night.", None),
    ("I go for a walk every night.", None), ("Tomorrow I sneak to the lake at night.", None), ("I go to bed and sleep through the night.", None),
    ("I tell her about the night at the lake.", None), ("Should I go to the lake at night?", None),
])
def test_when_the_deed_is_done_by_night(words, hour):
    assert said.by_night(words) == hour


def test_the_night_has_come_before_the_deed(conn):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (24 * 60 + 30,))
    teller(conn, FakeTransport(story("You creep down through the dark Gate Court."))).play("t1", "I sneak into the library at night.")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.time >= "22:30"


def test_after_the_lesson_at_breakfast_is_after_the_next_one(conn):
    """Measured: told at the teacher's desk, played at the breakfast table (354)."""
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (13 * 60 + 10 + 24 * 60 * 3,))
    fake = FakeTransport(story("After the lesson you stay at the desk and ask about the Old Wing."))
    teller(conn, fake).play("t1", "After the lesson I ask the teacher about the Old Wing.")
    after = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert "has not begun yet" in str(fake.requests[0]["body"]).replace("which has\\n", "")
    assert after.location_id != "storm_hall" and after.clock.time > "08:45"


def shove(skill, reason):
    return climb(skill) | {"reason": reason}


@pytest.mark.parametrize("words, named, rolled", [
    ("I knock over the table.", "Force", "Athletics"), ("I play cards for one Groschen.", "Ember", "Insight"),
    ("I tip over the table with raw magic.", "Force", "Force"),
])
def test_arms_and_cards_are_no_magic(conn, words, named, rolled):
    from valar import rules
    put(conn, "practice_hall")
    teller(conn, FakeTransport(story("You take a deep breath and begin, everyone looks at you.", roll=shove(named, words)))).play("t1", words)
    assert rules.SKILLS[conn.execute("SELECT skill_id FROM open_roll").fetchone()[0]].name == rolled


def test_what_is_owed_is_paid_back_when_the_words_say_more(conn):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall', money_pennies = 20 WHERE npc_id = 'lorch'")
    conn.execute("UPDATE player SET money_pennies = 6")
    teller(conn, FakeTransport(story("Fenna counts the coins into your hand.", [
        {"type": "borrow", "lender": "Fenna Lorch", "amount": "3 Groschen", "owed": "3 Groschen", "due": "tomorrow", "terms": "morgen"}]))
           ).play("t1", "I borrow three Groschen from Fenna.")
    assert conn.execute("SELECT owed FROM debt").fetchone()[0] == 20
    teller(conn, FakeTransport(story("Fenna takes the coins and nods.", [
        {"type": "pay", "amount": "3 Groschen", "to": "Fenna Lorch", "reason": "Debts"}]))).play("t2", "I give Fenna her three Groschen back.")
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == 6
    assert not queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).debts


@pytest.mark.parametrize("words", ["I go to the lake with Lene.", "I go to the lake with her."])
def test_whoever_is_asked_along_decides(conn, words):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'achterberg'")
    teller(conn, FakeTransport(story("Lene slaps you and leaves.", [
        {"type": "bond", "who": "Lene Achterberg", "memory": "They kissed me in front of everyone.", "attitude": "worse"}]))
           ).play("t1", "I tell Lene that I like her.")
    fake = FakeTransport(story("You walk down to the lake alone, the wind is cold."))
    teller(conn, fake).play("t2", words)
    assert "Lene Achterberg is asked along and thinks of the character: " in str(fake.requests[0]["body"])


def test_no_lesson_on_a_free_day(conn):
    put(conn, "storm_hall")
    conn.execute("UPDATE campaign SET game_minutes = ?", (13 * 60 + 10 + 24 * 60 * 5,))  # day 7, a Sunday
    fake = FakeTransport(story("There is no class today, the hall empties slowly."))
    teller(conn, fake).play("t1", "After the lesson I ask the teacher about the storms.")
    assert "is not on now; next" in str(fake.requests[0]["body"])


@pytest.mark.parametrize("words, does", [
    ("In the morning I go to the Guild House and ask for work.", True), ("The next morning I look for Wendel.", True),
    ("I promise him to come in the morning.", False), ("I ask Ida what she does in the morning.", False),
    ("I'll go to the lake tomorrow.", False), ("Do you go there in the morning?", False),
])
def test_what_is_done_in_the_morning(words, does):
    assert said.by_morning(words) is does


def test_the_night_comes_before_the_morning(conn):
    """Measured in Sturmhagen: "am Morgen zum Gildenhaus", said at 23:33, played at 00:37 (355)."""
    put(conn, "kesselhaven_inn")
    conn.execute("UPDATE campaign SET game_minutes = ?", (27 * 60,))
    conn.execute("UPDATE player SET money_pennies = 50")
    offered(conn, "Rieke Harms looks you over. [[Rieke Harms]]“A bed is two Groschen a night.”", "I look for a bed for the night.")
    fake = FakeTransport(story("After a short night you step out onto the misty market.", [{"type": "move", "to": "Kesselhaven"}]), night_reply())
    result = teller(conn, fake).play("t1", "In the morning I go to the market and ask for work.")
    now = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert "06:30" <= now.clock.time < "09:00" and now.location_id == "kesselhaven"
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == 30
    assert "The night has passed" in str(fake.requests[0]["body"]) and result.narration


@pytest.mark.parametrize("words, passes, earned", [
    ("I work for the assessor until the evening.", "until_next", 10), ("I work for him for an hour.", "hour", 2),
    ("I talk with him.", "hour", 0),
])
def test_a_day_of_work_is_paid(conn, words, passes, earned):
    put(conn, "kesselhaven")
    conn.execute("UPDATE campaign SET game_minutes = ?", (15 * 60,))
    before = conn.execute("SELECT money_pennies FROM player").fetchone()[0]
    teller(conn, FakeTransport(story("In the end the assessor presses a few coins into your hand.", [
        {"type": "receive", "giver": "the assessor", "what": "money", "item": None, "amount": "5 Groschen", "reason": "wages"},
        {"type": "time", "passes": passes}]))).play("t1", words)
    assert conn.execute("SELECT money_pennies FROM player").fetchone()[0] == before + earned


@pytest.mark.parametrize("comes", [True, False])
def test_who_sits_close_by_is_fetched_first(conn, comes):
    put(conn, "ferry_landing")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'pfaff'")
    fake = FakeTransport(story("You fetch Wendel from the hall, and you walk over to practise.",
                               [{"type": "move", "to": "Practice Hall"}] + ([{"type": "joins", "who": "Wendel Pfaff"}] if comes else [])))
    teller(conn, fake).play("t1", "I go to the Practice Hall with Wendel.")
    assert "close by: the character passes there first" in str(fake.requests[0]["body"])
    assert conn.execute("SELECT location_id FROM player").fetchone()[0] == "practice_hall"
    assert (conn.execute("SELECT location_id FROM npc WHERE npc_id = 'pfaff'").fetchone()[0] == "practice_hall") is comes


def test_taking_along_and_going_to_bed_is_the_taking_first(conn):
    """Measured: the form wanted a roll, the hint wanted the bed; four replies refused, 52 seconds (355)."""
    put(conn, "brewing_cellar")
    conn.execute("UPDATE campaign SET game_minutes = ?", (27 * 60,))
    fake = FakeTransport(story("Your hand closes around the cool neck of the bottle.", roll=climb("Sleight of Hand")))
    teller(conn, fake).play("t1", "I take a bottle of it with me and go to sleep.")
    assert "goes to bed for the night" not in str(fake.requests[0]["body"])
    assert conn.execute("SELECT 1 FROM open_roll").fetchone()


def test_what_is_taken_from_a_place_is_in_the_pack(conn):
    put(conn, "brewing_cellar")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    grab = climb("Sleight of Hand") | {"win": "item", "item": "truth potion", "source": "Brewing Cellar", "worth": "5 Pfennig"}
    refused = story("You pocket the bottle and go back to your tower.")
    fake = FakeTransport(refused, story("Your hand nears the cool neck of the bottle.", roll=grab),
                         story("The bottle vanishes up your sleeve."))
    master = teller(conn, fake)
    master.play("t1", "I take a bottle of it with me.")
    assert "take a thing that is not theirs" in str(fake.requests[1]["body"])
    master.roll("t2", 19)
    assert "truth-potion" in {row[0] for row in conn.execute("SELECT item_id FROM inventory WHERE quantity > 0")}


def test_the_harbour_is_not_the_landing_of_the_college(conn):
    put(conn, "kesselhaven")
    assert teller(conn, FakeTransport())._heads_for("I go to the harbour and ask for work.") != "ferry_landing"


def test_wine_from_the_cellar_is_won_there_not_found_at_the_landing(conn):
    put(conn, "ferry_landing")
    conn.execute("UPDATE campaign SET game_minutes = ?", (25 * 60,))
    grab = climb("Sleight of Hand") | {"win": "item", "item": "bottle of berry wine", "source": "found", "worth": "5 Pfennig"}
    fake = FakeTransport(story("You climb down into the cellar, your hand nears the shelf.", roll=grab))
    teller(conn, fake).play("t1", "I go to the Brewing Cellar and take a bottle of berry wine with me.")
    assert conn.execute("SELECT location_id FROM player").fetchone()[0] == "brewing_cellar"
    assert conn.execute("SELECT 1 FROM open_roll").fetchone()
