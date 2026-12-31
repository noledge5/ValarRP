"""A life far from the college, played with real models: a ship asked for, a cart that takes them along, work in a strange town (decision 413).

Runs with VALAR_SETTING=academy."""

import pytest

from tests.academy.test_academy import CONTENT, SURE, clock, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_free_days import OPEN, asked, at, money, now, where
from tests.academy.test_taking import put
from tests.helpers import FakeTransport
from valar import said, travel

ASK = {"skill": "Persuasion", "difficulty": "easy", "against": None, "reason": "finding a captain who sails north", "duration": "moment", "win": "nothing",
       "item": None, "source": None, "worth": 0, "loss": False}
TO_KALDVIK = {"type": "move", "to": "Kaldvik", "by": "ship", "takes": "six days"}


def tells(text, *changes, roll=None, die=SURE):
    return story(text, changes, roll=roll, die=die)


def rich(conn, pennies=3000):
    conn.execute("UPDATE player SET money_pennies = ?", (pennies,))


def person(conn, name, place, pennies=30):
    row = dict(conn.execute("SELECT * FROM npc LIMIT 1").fetchone())
    row |= {"npc_id": name.split()[0].casefold(), "name": name, "description": "A plain face.", "location_id": place, "home": place, "secret": "",
            "wants": "", "fears": "", "circle": None, "role": None, "money_pennies": pennies, "follows": None}
    conn.execute(f"INSERT INTO npc ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))


# --- who only asks has not set out ---

def test_a_ship_asked_for_and_won_with_the_die_has_not_sailed(conn):
    """Measured twice of two: "I ask in the harbour for a ship that goes north to Kaldvik", a fourteen, and they had walked for thirteen days."""
    at(conn, "kesselhaven", 9)
    teller_ = teller(conn, FakeTransport(tells("An old sailor squints at the horizon and points down the quay.", roll=ASK, die=OPEN),
                                         tells("Harek nods at the gangplank. We sail with the turn of the tide, he says.", TO_KALDVIK)))
    assert teller_.play("t1", "I ask in the harbour for a ship that goes north to Kaldvik.").error is None
    teller_.roll("r1", 14)
    assert where(conn) == "kesselhaven" and now(conn)[0] == 4


@pytest.mark.parametrize("words, stays", [
    ("I ask in the harbour for a ship that goes north to Kaldvik.", True), ("I look for a ship back to Kesselhaven.", True),
    ("I ask when the next coach goes to Lindenfurt and what it costs.", True), ("I ask the skipper whether he sails to Kaldvik.", True),
    ("I look for a ship and sail to Kaldvik.", False), ("I take the coach to Lindenfurt.", False), ("I board the ship to Kaldvik.", False),
    ("I ask the driver to take me along to Gründorf.", False), ("I travel to Karlowitz.", False), ("I ask for the way and walk to Sturmhagen.", False),
    ("We sail to Kaldvik.", False), ("I sail with them to Kaldvik.", False), ("I get on the coach.", False), ("I leave for Lindenfurt.", False),
])
def test_asking_for_a_passage_and_setting_out(words, stays):
    assert said.only_asks_the_way(words) is stays


def test_who_sets_out_after_asking_still_goes(conn):
    at(conn, "kesselhaven", 9)
    rich(conn)
    teller(conn, FakeTransport(tells("Six days of grey water, then the harbour of Kaldvik rises out of the rain.", TO_KALDVIK))).play(
        "t1", "I look for a ship and sail to Kaldvik.")
    assert where(conn) == "site-kaldvik" and now(conn)[0] >= 8


# --- how they travel ---

@pytest.mark.parametrize("by, way", [("ship", "ship"), ("a small boat", "ship"), ("horse", "horse"), ("on horseback", "horse"), ("cart", "cart"), ("wagon", "cart"),
                                     ("mail coach", "coach"), ("coach", "coach"), ("broom", "broom"), ("foot", None), ("", None), (None, None), ("friendship", None)])
def test_what_the_storyteller_says_they_travel_by_counts(by, way):
    """Measured: "by": "ship" was read as on foot, and the page said "on foot it took 13 days"."""
    assert travel.by(by) == way


def test_a_passage_by_ship_is_no_walk(conn):
    at(conn, "kesselhaven", 9)
    rich(conn)
    result = teller(conn, FakeTransport(tells("Days of grey water, then the harbour of Kaldvik rises out of the rain.",
                                              {"type": "move", "to": "Kaldvik", "by": "ship"}))).play("t1", "We go to Kaldvik with Captain Harek.")
    assert where(conn) == "site-kaldvik" and "on foot" not in " ".join(result.corrections)


def test_the_seat_in_the_coach_has_its_price(conn):
    """The world's own page says a Pfennig for two kilometres; the storyteller had asked three Gulden for sixty (measured twice of two)."""
    at(conn, "kesselhaven", 9)
    transport = FakeTransport(tells("The postmistress looks up. At noon, she says, and three Groschen the seat."))
    teller(conn, transport).play("t1", "I ask when the next coach goes to Lindenfurt and what it costs.")
    assert "a seat about 3 Groschen" in asked(transport)


def test_the_ferry_is_taken_from_the_court_too(conn):
    """Measured: "I take the ferry over and walk east along the road", told and all, and they stood on the college's own shore."""
    at(conn, "sturmfels", 9)
    teller(conn, FakeTransport(tells("The ferry carries you over, and the road runs east between wet fields.",
                                     {"type": "move", "to": "Shingle Shore"}))).play("t1", "I take the ferry over and walk east along the road.")
    assert where(conn) == "kesselhaven"


def test_a_boat_on_the_lake_is_no_ferry_from_afar(conn):
    at(conn, "sturmfels", 9)
    teller(conn, FakeTransport(tells("You drag the skiff into the shallows and row out a little way."))).play("t1", "I take the boat and row about for a while.")
    assert where(conn) != "kesselhaven"


@pytest.mark.parametrize("words, hour", [("I leave the college tonight.", "evening"), ("I leave the college tonight. I take the ferry over and walk east.", "evening"), ("Tonight I set out for Kesselhaven.", "evening"),
                                         ("I want to leave tonight.", None)])
def test_who_leaves_tonight_leaves_in_the_evening(words, hour):
    """Measured: it was a quarter past eleven, and no ferry goes then."""
    assert said.by_evening(words) == hour and said.by_night(words) is None


def test_who_sneaks_out_tonight_still_waits_for_the_night():
    assert said.by_night("Tonight I sneak to the vault.") == "night"


# --- the night ---

def test_a_room_for_the_night_is_slept_in_until_the_morning(conn):
    """Measured: a room for the night taken at a quarter to five, "I sleep", and at a quarter past six in the evening they were up again."""
    at(conn, "kesselhaven_inn", 16, 30)
    teller_ = teller(conn, FakeTransport(tells("Rieke wipes the counter. [[Rieke Harms]]“Three Groschen, breakfast included.”"),
                                         tells("You lie down under the rafters, and the wind sings you to sleep.")))
    teller_.play("t1", "I ask for a room for the night.")
    teller_.play("t2", "I sleep.")
    assert now(conn)[0] == 5 and now(conn)[1] <= "07:00"


def test_a_nap_at_the_inn_stays_a_nap(conn):
    at(conn, "kesselhaven_inn", 14)
    teller_ = teller(conn, FakeTransport(tells("Rieke pushes a mug over the counter and goes on wiping."), tells("You doze on the bench by the stove.")))
    teller_.play("t1", "I drink a beer.")
    teller_.play("t2", "I take a nap.")
    assert now(conn)[0] == 4 and now(conn)[1] < "17:00"


@pytest.mark.parametrize("words, morning", [
    ("In the morning I ask the innkeeper who here has work for somebody who can read and write.", True), ("The next morning I tell Ida everything.", True),
    ("I tell Ida that we leave in the morning.", False), ("I ask her to come in the morning.", False), ("In the morning I want to be gone.", False),
])
def test_who_asks_somebody_in_the_morning_has_slept(words, morning):
    assert said.by_morning(words) is morning


def test_the_next_morning_comes_after_the_night_also_from_the_afternoon(conn):
    at(conn, "kesselhaven_inn", 17)
    teller(conn, FakeTransport(tells("Rieke sets down a bowl of porridge and names the harbour master."))).play(
        "t1", "In the morning I ask Rieke who has work for me.")
    assert now(conn)[0] == 5 and now(conn)[1] <= "07:30"


def test_looking_for_a_place_to_sleep_is_not_sleeping_yet(conn):
    """Measured: the night was gone, and "I make a fire and sleep beside it" was "a night's sleep in the middle of the day"."""
    at(conn, "blackpine_wood", 21)
    teller_ = teller(conn, FakeTransport(tells("A hollow under a grey rock lies dry enough.", {"type": "sleep"}),
                                         tells("The fire takes, and the rain hisses in it while you sleep.")))
    teller_.play("t1", "I walk on and look for a place to sleep beside the road.")
    assert now(conn)[0] == 4
    teller_.play("t2", "I make a fire and sleep beside it.")
    assert now(conn)[0] == 5


@pytest.mark.parametrize("words, hour", [
    ("I walk out of the town along the coast until I find an empty hut, and stay there for the night.", "evening"),
    ("I find a barn and sleep there tonight.", "evening"), ("I ask Ida to come and stay for the night.", None), ("I pay and leave.", None),
])
def test_who_stays_there_for_the_night_has_reached_the_evening(words, hour):
    assert said.by_evening(words) == hour


# --- work and living ---

def test_two_weeks_of_wages_do_not_come_out_of_one_pocket(conn):
    """Measured: two weeks at the merchant's desk were worth two Gulden and brought nine Pfennig, all he had on him."""
    at(conn, "kesselhaven", 9)
    person(conn, "Elias Thorne", "kesselhaven", 9)
    before = money(conn)
    teller(conn, FakeTransport(tells("Two weeks of ink and tally sheets go by.", {"type": "receive", "giver": "Elias Thorne", "what": "money", "amount": "2 Gulden",
                                                                                   "reason": "two weeks at the desk"}))).play(
        "t1", "I work for Elias Thorne for two weeks.")
    assert money(conn) - before == 200


def lives(conn, words, *before):
    """The task of a longer time spent far away, after some turns told before it."""
    replies = [tells(line) for line in before]
    transport = FakeTransport(*replies, tells("The weeks go by, one like the other."))
    teller_ = teller(conn, transport)
    for number, _ in enumerate(before):
        teller_.play(f"b{number}", "I listen.")
    result = teller_.play("w", words)
    return asked(transport, -1), result


def test_who_works_far_away_lives_as_working_people_do(conn):
    """Measured: six Pfennig a day earned at the scribe's desk, and thirty a day paid for the attic: four Gulden gone in two weeks."""
    at(conn, "kesselhaven", 9)
    task, _ = lives(conn, "I work there for two weeks and put my money aside.")
    assert "14 days of living cost altogether: 1 Gulden, 2 Groschen, 6 Pfennig for whoever lives as working people do" in task
    assert "4 Gulden, 2 Groschen with a room for the night, breakfast included, only if" in task


def test_the_wage_agreed_by_the_day_holds_for_the_weeks(conn):
    at(conn, "kesselhaven", 9)
    offer = "The scribe looks up. [[the town scribe]]“You can earn six Pfennig a day plus your noon meal.”"
    before = money(conn)
    transport = FakeTransport(tells(offer), tells("Ink and ledgers, day after day.", {"type": "receive", "giver": "the town scribe", "what": "money", "amount": "0",
                                                                                     "reason": "wages for twelve days"}))
    teller_ = teller(conn, transport)
    teller_.play("t1", "I ask the scribe for work.")
    teller_.play("t2", "I work there for two weeks.")
    assert "Agreed before, a day: 6 Pfennig; for the whole time 7 Groschen, 2 Pfennig" in asked(transport, -1)
    assert money(conn) - before == 72


@pytest.mark.parametrize("words, story", [
    ("I tell the scribe that I want two Gulden a day.", "The scribe laughs and shows the player the desk."),
    ("I go to the desk.", "[[the innkeeper]]“The room is six Pfennig a day.”"),
    ("I go to the desk.", "[[the groom]]“That costs six Pfennig a day.”")])
def test_only_a_promise_is_an_agreed_wage(conn, words, story):
    at(conn, "kesselhaven", 9)
    transport = FakeTransport(tells(story, die=SURE), tells("Ink and ledgers, day after day."))
    teller_ = teller(conn, transport)
    teller_.play("t1", words)
    teller_.play("t2", "I work there for two weeks.")
    task = asked(transport, -1)
    assert "They worked: 12 days" in task and "Agreed before" not in task


def test_help_in_somebody_elses_barn_is_paid(conn):
    at(conn, "kesselhaven", 9)
    task, _ = lives(conn, "I help out in the farmer's barn for two weeks.")
    assert "They worked: 12 days" in task and "their roof costs nothing" in task


def test_a_month_in_a_hut_of_ones_own_costs_nothing(conn):
    """Measured twice of two: a month in an empty hut, living on fish, cost twelve and fourteen Gulden."""
    at(conn, "kesselhaven", 9)
    task, _ = lives(conn, "I stay in the hut for a month, fish and mend the roof.")
    assert "Propose no pay" in task and "They worked" not in task and "for the night" not in task.split("# The time that has passed")[1]


def test_under_a_roof_of_ones_own_food_still_costs(conn):
    at(conn, "kesselhaven", 9)
    task, _ = lives(conn, "I live in my own house for a month and work as a smith.")
    assert "for food (a plain meal a day); their roof costs nothing" in task and "They worked" in task


def test_a_day_at_a_nameless_masters_desk_is_paid(conn):
    """Measured: the roll won, "a thin copper coin" across the desk, and not a Pfennig in the purse."""
    at(conn, "kesselhaven", 9)
    work = ASK | {"difficulty": "average", "skill": "Perception", "reason": "copying tax lists without a blot", "duration": "half_day", "win": "money", "source": "the town scribe", "worth": 6}
    teller_ = teller(conn, FakeTransport(tells("Start with these, he says.", roll=work, die=OPEN), tells("Clean work, he grumbles, and slides the coins over.")))
    before = money(conn)
    teller_.play("t1", "I work there until the evening.")
    assert "6 Pfennig in wages" in "".join(row[0] or "" for row in conn.execute("SELECT effects_json FROM turn"))
    teller_.roll("r1", 19)
    assert money(conn) - before == 6


# --- a loaf from the baker's stall ---

def test_what_is_stolen_is_won_and_not_bought(conn):
    """Measured: a loaf from the baker's stall, a seventeen, and "bought for 1 Pfennig"."""
    at(conn, "kesselhaven", 9)
    steal = ASK | {"difficulty": "average", "skill": "Sleight of Hand", "reason": "stealing a loaf of bread from the stall", "win": "item", "item": "loaf of bread", "source": "the baker", "worth": 2}
    teller_ = teller(conn, FakeTransport(tells("The baker turns to his trays.", roll=steal, die=OPEN),
                                         tells("The loaf is under your cloak before he looks up.", {"type": "buy", "item": "rye bread", "quantity": 1, "amount": "1 Pfennig", "seller": None})))
    before = money(conn)
    teller_.play("t1", "I steal a loaf of bread from a baker's stall.")
    teller_.roll("r1", 19)
    assert money(conn) == before
    assert [row[0] for row in conn.execute("SELECT quantity FROM inventory WHERE item_id LIKE '%bread%'")] == [1]


# --- a tavern the story has just thought of ---

@pytest.mark.parametrize("near", ["Watch-house of Kesselhaven", "Kesselhaven", None])
def test_a_place_told_of_and_entered_in_one_turn_is_there(conn, near):
    """Measured: a tavern described, the ale paid, and "Did not happen: go to The Salted Hook (there is no such place)"."""
    at(conn, "kesselhaven", 14)
    result = teller(conn, FakeTransport(tells(
        "You push into The Salted Hook, where the air is thick with pipe smoke.",
        {"type": "new_place", "name": "The Salted Hook", "text": "A cramped tavern that smells of brine and ale.", "near": near, "away": "5 minutes", "direction": "north"},
        {"type": "move", "to": "The Salted Hook"}))).play("t1", "I go to a tavern and drink with the sailors.")
    assert result.corrections == () and where(conn) == "grown-the-salted-hook"
    assert conn.execute("SELECT COUNT(*) FROM grown_place WHERE name = 'The Salted Hook'").fetchone()[0] == 1


def test_a_place_only_told_of_is_not_entered(conn):
    at(conn, "kesselhaven", 14)
    teller(conn, FakeTransport(tells(
        "[[the ferryman]]“The Salted Hook, up by the wall. Good ale.”",
        {"type": "new_place", "name": "The Salted Hook", "text": "A cramped tavern that smells of brine and ale.", "near": "Kesselhaven", "away": "5 minutes", "direction": "north"}))).play(
        "t1", "I ask where one can drink here.")
    assert where(conn) == "kesselhaven"


BAKER = {"type": "new_person", "template": "villager", "name": "Elias Mohn", "description": "A burly baker with a flour-stained apron.", "origin": "Kesselhaven",
         "circle": None, "gender": "man", "temperament": "irritable"}


def stands(conn, npc="elias-mohn"):
    return conn.execute("SELECT location_id FROM npc WHERE npc_id = ?", (npc,)).fetchone()[0]


def test_who_is_new_where_they_go_stands_there(conn):
    """Measured: out of the tavern to a baker's stall, and the baker stood in the tavern; the loaf won from him was not had."""
    at(conn, "kesselhaven_inn", 14)
    steal = ASK | {"difficulty": "average", "skill": "Sleight of Hand", "against": "Elias Mohn", "reason": "snatching a loaf of bread", "win": "item", "item": "loaf of bread",
                   "source": "Elias Mohn", "worth": 2}
    teller_ = teller(conn, FakeTransport(tells("A dozen loaves sit on a plank.", {"type": "move", "to": "Kesselhaven"}, BAKER, roll=steal, die=OPEN),
                                         tells("The loaf is under your cloak.")))
    teller_.play("t1", "I steal a loaf of bread from a baker's stall.")
    assert stands(conn) == "kesselhaven"
    teller_.roll("r1", 20)
    assert conn.execute("SELECT SUM(quantity) FROM inventory WHERE item_id LIKE '%loaf%'").fetchone()[0] == 1


def test_who_is_new_and_nobody_goes_anywhere_stands_here(conn):
    at(conn, "kesselhaven_inn", 14)
    teller(conn, FakeTransport(tells("A baker sits down beside you.", BAKER))).play("t1", "I look around.")
    assert stands(conn) == "kesselhaven_inn"


def test_who_is_new_and_comes_along_sets_out_with_them(conn):
    at(conn, "kesselhaven_inn", 14)
    result = teller(conn, FakeTransport(tells("The baker gets up and walks out with you.", {"type": "move", "to": "Kesselhaven"}, BAKER, {"type": "joins", "who": "Elias Mohn"}))).play(
        "t1", "I ask the baker to come outside with me.")
    assert result.error is None and stands(conn) == "kesselhaven"
    assert conn.execute("SELECT follows FROM npc WHERE npc_id = 'elias-mohn'").fetchone()[0] is not None


def test_a_move_that_fails_leaves_whom_they_met_here(conn):
    at(conn, "kesselhaven_inn", 14)
    teller(conn, FakeTransport(tells("A baker sits down beside you.", {"type": "move", "to": "Nowhere-under-the-Hill"}, BAKER))).play("t1", "I look around.")
    assert stands(conn) == "kesselhaven_inn"


def test_the_landlady_is_paid_for_the_weeks_though_they_stand_at_the_quay(conn):
    """Measured: two weeks at the harbour with a room at the inn, and "Rieke Harms is not here; the money stays in your purse"."""
    at(conn, "kesselhaven", 7)
    rich(conn)
    before = money(conn)
    result = teller(conn, FakeTransport(tells("Two weeks of crates and rope.", {"type": "pay", "amount": "4 Gulden, 2 Groschen", "to": "Rieke Harms", "reason": "room and board"}))).play(
        "t1", "I work at the harbour for two weeks.")
    assert result.corrections == () and money(conn) == before - 420


def rents(teller_, words="I ask the innkeeper for a room for a week and pay for it."):
    return teller_.play("rent", words)


RENT = {"type": "pay", "amount": "2 Gulden, 1 Groschen", "to": "Rieke Harms", "reason": "room for a week"}


def test_my_own_room_in_the_late_afternoon_is_the_night(conn):
    """Measured: a room rented, a walk outside, "I sleep in my room" at half past four: a nap of ninety minutes, at the baker's stall."""
    at(conn, "kesselhaven_inn", 16)
    rich(conn)
    teller_ = teller(conn, FakeTransport(tells("Rieke pushes a key over the counter.", RENT), tells("You go out into the lane.", {"type": "move", "to": "Kesselhaven"}),
                                         tells("You bolt the door and lie down.")))
    rents(teller_)
    teller_.play("t1", "I go out.")
    assert where(conn) == "kesselhaven"
    teller_.play("t2", "I sleep in my room.")
    assert where(conn) == "kesselhaven_inn" and now(conn) == (5, "06:30")


def a_day_later(conn):
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 780 WHERE campaign_id = (SELECT campaign_id FROM player LIMIT 1)")
    conn.execute("UPDATE turn SET effects_json = json_insert(effects_json, '$[#]', json('{\"type\":\"advance_time\",\"minutes\":780}'))"
                 " WHERE turn_id = (SELECT MAX(turn_id) FROM turn WHERE status = 'accepted')")


@pytest.mark.parametrize("amount, reason, nights", [("2 Gulden, 1 Groschen", "room for a week", 7), ("3 Groschen", "room and breakfast", 1)])
def test_a_week_paid_is_not_asked_for_again_every_evening(conn, amount, reason, nights):
    """A week's rent, and on the second evening the landlady named her price again: only the last night had counted."""
    at(conn, "kesselhaven_inn", 20)
    rich(conn)
    replies = [tells("Rieke pushes a key over the counter.", RENT | {"amount": amount, "reason": reason})]
    for _ in range(nights + 1):
        replies += [tells("You lie down, and the lake laps against the piles."), tells("Rieke wipes the counter and says nothing at all.")]
    teller_ = teller(conn, FakeTransport(*replies))
    rents(teller_, f"I ask for a {reason} and pay for it.")
    for night in range(nights):
        teller_.play(f"n{night}", "I sleep.")
        assert now(conn) == (5 + night, "06:30")
        a_day_later(conn)
        teller_.play(f"d{night}", "I drink an ale at the counter.")
    teller_.play("last", "I sleep.")  # this night is not paid for: first the price, then the bed
    assert now(conn)[0] == 4 + nights


def test_an_ale_and_a_day_do_not_rent_a_room(conn):
    at(conn, "kesselhaven_inn", 20)
    rich(conn)
    teller_ = teller(conn, FakeTransport(tells("Every room is full, it has rained all week, says Rieke, and wipes the counter.", RENT | {"amount": "2", "reason": "ale"})))
    teller_.play("t1", "I drink an ale and pay for it.")
    assert money(conn) == 2998 and teller_._lodging() is None


@pytest.mark.parametrize("item, paid_only", [
    ("week of lodging", True), ("a room for the night", True), ("bed", True), ("passage to Kaldvik", True), ("seat in the coach", True), ("a week at the guesthouse", True),
    ("room key", False), ("coach ticket", False), ("bedroll", False), ("week of rations", False), ("rye bread", False), ("bridle", False)])
def test_a_room_is_paid_and_not_put_into_the_bag(conn, item, paid_only):
    """Measured: "week of lodging" lay in the bag, worth two Gulden."""
    at(conn, "kesselhaven", 14)
    rich(conn)
    before, had = money(conn), conn.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
    result = teller(conn, FakeTransport(tells("She nods and holds out her hand.", {"type": "buy", "item": item, "quantity": 1, "amount": "1 Groschen", "seller": "the landlady"}))).play(
        "t1", f"I pay for the {item}.")
    assert result.corrections == () and money(conn) == before - 10
    assert conn.execute("SELECT COUNT(*) FROM inventory").fetchone()[0] - had == (0 if paid_only else 1)


# --- days on the road ---

@pytest.mark.parametrize("clock_, minutes, ends", [(15 * 60, 5 * 1440 + 485, 18), (9 * 60, 2 * 1440 + 300, 14), (9 * 60, 2 * 1440 + 1000, 8), (20 * 60, 1440 + 30, 20)])
def test_a_journey_of_days_ends_by_daylight(clock_, minutes, ends):
    """Measured: the roofs of Karlowitz "against the morning sky", and it was five past eleven at night."""
    there = travel.by_day(minutes, clock_)
    assert (clock_ + there) % 1440 // 60 == ends and abs(there - minutes) <= 11 * 60


def test_the_storyteller_knows_where_the_first_ship_lies(conn):
    """Measured: a ferryman with a rowing boat took somebody from a lake inland to a harbour in the far north."""
    at(conn, "kesselhaven", 9)
    transport = FakeTransport(tells("No ship goes there from the lake, he says."))
    teller(conn, transport).play("t1", "I ask in the harbour for a ship that goes north to Kaldvik.")
    assert "no ship goes there from here, the first harbour for it is Grauwerder" in asked(transport)


def test_the_codes_own_roll_begins_with_no_lonely_dash(conn):
    """Measured: "–" and then the roll, where the storyteller had told a spell to its end without the die."""
    at(conn, "kesselhaven", 9)
    result = teller(conn, FakeTransport(tells("White fire leaps up, and it is done.", die=OPEN), tells("White fire leaps up, and it is done.", die=OPEN))).play(
        "t1", "I cast Ember in the middle of the square.")
    assert result.narration.startswith("The roll:")


# --- who takes them along ---

def test_the_carter_who_took_them_along_stays_behind(conn):
    """Measured: the carter of the first day sat beside them in a cell three hundred kilometres on, two weeks later."""
    at(conn, "kesselhaven", 8)
    rich(conn)
    person(conn, "Berthold Kranz", "kesselhaven")
    teller_ = teller(conn, FakeTransport(
        tells("Berthold Kranz jerks his thumb at the turnips. Climb up, he says.", {"type": "joins", "who": "Berthold Kranz"}, die=SURE),
        tells("The cart rattles into Sturmhagen by the afternoon.", {"type": "move", "to": "Sturmhagen", "by": "cart"})))
    teller_.play("t1", "I ask Berthold Kranz to take me along to Sturmhagen.")
    teller_.play("t2", "We ride to Sturmhagen.")
    assert where(conn) == "sturmhagen"
    assert tuple(conn.execute("SELECT location_id, follows FROM npc WHERE npc_id = 'berthold'").fetchone()) == ("sturmhagen", None)


def test_a_carter_who_comes_and_goes_in_one_turn_stays_behind_too(conn):
    at(conn, "kesselhaven", 8)
    rich(conn)
    person(conn, "Berthold Kranz", "kesselhaven")
    teller(conn, FakeTransport(tells("Climb up, he says, and by the afternoon the cart rattles into Sturmhagen.", {"type": "joins", "who": "Berthold Kranz"},
                                     {"type": "move", "to": "Sturmhagen", "by": "cart"}))).play("t1", "I ask Berthold Kranz to take me along to Sturmhagen.")
    assert where(conn) == "sturmhagen"
    assert tuple(conn.execute("SELECT location_id, follows FROM npc WHERE npc_id = 'berthold'").fetchone()) == ("sturmhagen", None)


def test_a_friend_who_was_asked_along_stays_with_them(conn):
    at(conn, "kesselhaven", 8, kessler="kesselhaven")
    rich(conn)
    teller_ = teller(conn, FakeTransport(tells("Ida shoulders her bag.", {"type": "joins", "who": "Ida Kessler"}, die=SURE),
                                         tells("The road is long and wet, and Sturmhagen smells of tar.", {"type": "move", "to": "Sturmhagen"})))
    teller_.play("t1", "I ask Ida to come with me to Sturmhagen.")
    teller_.play("t2", "We walk to Sturmhagen.")
    assert conn.execute("SELECT follows FROM npc WHERE npc_id = 'kessler'").fetchone()[0] is not None


# --- the land round a town ---

def test_the_forest_outside_a_strange_town_can_be_walked_into(conn):
    """Measured: "I walk out into the forest" before Karlowitz: "there is no such place"."""
    at(conn, "sturmhagen", 9)
    result = teller(conn, FakeTransport(tells("The first spruces close behind you, and the noise of the town is gone.",
                                              {"type": "move", "to": "the spruce forest"}))).play("t1", "I walk out into the spruce forest.")
    assert not result.corrections and where(conn) not in ("sturmhagen", "blackpine_wood")
    assert clock(conn).time < "10:30"


def test_the_market_of_a_town_lies_in_the_town(conn):
    """Measured: "Gründorf Market", 18 hours south of Gründorf, and a ride of two days took five."""
    at(conn, "kesselhaven", 8)
    rich(conn)
    teller(conn, FakeTransport(tells("Stalls under grey canvas crowd the square of Sturmhagen.", {
        "type": "move", "to": "Sturmhagen Market", "new_place": "A gravel square between timbered houses.", "near": "Sturmhagen", "away": "18 hours",
        "direction": "south"}))).play("t1", "In Sturmhagen I go to the market and ask what people say about the war.")
    assert now(conn)[0] == 4 and now(conn)[1] < "14:00"
