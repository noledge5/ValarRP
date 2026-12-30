"""Two days beside the school, played with real models: a night under a boat, work in the town, a lesson left early (decision 412).

Runs with VALAR_SETTING=academy."""

import pytest

from tests.academy.test_academy import CONTENT, SURE, clock, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_taking import put
from tests.helpers import FakeTransport
from valar import said, schedule

DAY_4 = 2 * 24 * 60 + 6 * 60  # midnight before day 4, reckoned from day 1 at 18:00


def at(conn, place, hour, minute=0, day=4, **people):
    put(conn, place, **people)
    minutes = DAY_4 + (day - 4) * 24 * 60 + hour * 60 + minute
    conn.execute("UPDATE campaign SET game_minutes = ?", (minutes,))
    conn.execute("UPDATE player SET awake_since = ?", (minutes - 60,))


def now(conn):
    seen = clock(conn)
    return seen.day, seen.time


def money(conn):
    return conn.execute("SELECT money_pennies FROM player").fetchone()[0]


def where(conn):
    return conn.execute("SELECT location_id FROM player").fetchone()[0]


def asked(transport, n=0):
    return transport.requests[n]["body"]["messages"][-1]["content"]


OPEN = {"open": True, "costs": True, "why": "it can go wrong"}
WORK = {"skill": "Perception", "difficulty": "average", "against": None, "reason": "sorting the mail", "duration": "half_day", "win": "money",
        "item": None, "source": "Rieke Harms", "worth": 8, "loss": False}


# --- the hour the words have reached ---

@pytest.mark.parametrize("words, hour", [
    ("It gets dark.", "dark"), ("It gets dark.  I say.", "dark"), ("Night falls and I keep walking.", "dark"), ("The sun goes down over the lake.", "dark"),
    ("When it gets dark, I sneak to the vault.", "dark"), ("As night falls I light the lantern.", "dark"), ("It is evening.", "dark"),
    ("Slowly it is getting dark outside.", "dark"), ("I sit on the wall. It's getting dark.", "dark"),
    ("In the evening I sit in the tavern and listen to what people talk about.", "evening"), ("I go to the tavern in the evening.", "evening"),
    ("After dark I climb over the wall.", "evening"), ("At dusk we walk back.", "evening"), ("That evening I write a letter.", "evening"),
    ("I sleep on the bench in the Gate Court tonight, just because I like it.", "evening"), ("I spend the night under the boat.", "evening"),
    ("I'll sleep here tonight.", "evening"), ("We sleep under the boat tonight.", "evening"),
    # spoken of, planned, or stopped before
    ("I want to see her this evening.", None), ("I ask her whether she is free in the evening.", None), ("I agree to meet Ida in the evening.", None),
    ("Before it gets dark I want to be home.", None), ("Before it gets dark, I walk home.", None), ("If it gets dark, I turn back.", None),
    ("I wait until the evening.", None), ("I work until the evening and take my wages.", None), ("I don't want to sleep here tonight.", None),
    ("I ask where I can sleep tonight.", None), ("I tell her that night falls early here.", None), ("I invite Ida for the evening.", None),
    ("I hope it gets dark soon.", None), ("I like the lake in the evening.", None), ("I crawl under the boat and sleep there.", None),
    ("I say good evening to Weil.", None), ("When it gets dark, will the gate be shut?", None), ("Every evening I read.", None),
    ("I'd like to come back in the evening.", None), ("I remember that evening on the pier.", None),
    # dark, and no evening
    ("It gets dark in the tunnel.", None), ("It is dark in the cellar.", None), ("I blow out the candle and it gets dark.", None),
])
def test_which_words_are_at_evening(words, hour):
    assert said.by_evening(words) == hour


@pytest.mark.parametrize("words, hour", [
    ("I work until the evening and take my wages.", "evening"), ("I go back to the harbour and work another day.", "evening"),
    ("I train until it gets dark.", "dark"), ("I read all day.", "evening"), ("I help Moorbeck the whole day.", "evening"), ("I stay until nightfall.", "dark"),
    ("I don't want to work until the evening.", None), ("I wait an hour.", None), ("One day I will be Rector.", None), ("What does a day pay?", None),
    ("I ask whether I can stay until the evening.", None), ("Another day begins.", None),
    ("Rosamund Eck has been needling me all day. I tell her she fights like a farm girl.", None), ("I have been walking all day.", None),
    ("After working all day I sit down.", None), ("I take the road to the town and ride all day.", "evening"), ("We work all day.", "evening"),
])
def test_what_goes_on_until_the_evening(words, hour):
    assert said.until_evening(words) == hour


def test_the_night_under_the_boat_is_a_night(conn):
    """Measured: dark in the story and half past two on the clock, and the sleep after it a nap of ninety minutes."""
    at(conn, "lake_shore", 14, 38)
    transport = FakeTransport(story("The last light goes from the water."), story("You crawl under the planks and the lake goes quiet."))
    master = teller(conn, transport)
    master.play("t1", 'It gets dark. "I\'m staying out here tonight," I say.')
    assert now(conn)[0] == 4 and "18:00" <= now(conn)[1] <= "18:20"
    assert "it is 18:00 now" in asked(transport) and "has waited" not in asked(transport)
    master.play("t2", "I crawl under the boat and sleep there.")
    assert now(conn)[0] == 5 and now(conn)[1] < "09:00" and where(conn) == "lake_shore"
    assert "broad day" not in asked(transport, 1)


def test_who_sits_at_the_fire_is_still_there_when_it_gets_dark(conn):
    """Measured: Ida answered in the dark, and the game had her in the library since the afternoon."""
    at(conn, "lake_shore", 14, 30, kessler="lake_shore", eck="lake_shore")
    master = teller(conn, FakeTransport(story("Ida lays another stick on the fire. [[Ida Kessler]]“It smokes.”"), story("Ida pulls her cloak closer around her.")))
    master.play("t1", "We make a small fire on the stones.")
    master.play("t2", 'It gets dark. "I\'m staying out here tonight," I say.')
    there = dict(conn.execute("SELECT npc_id, location_id FROM npc WHERE npc_id IN ('kessler', 'eck')").fetchall())
    assert now(conn)[1] >= "18:00" and there["kessler"] == "lake_shore" and there["eck"] != "lake_shore"


def test_the_evening_is_never_waited_for_twice_nor_backwards(conn):
    at(conn, "kesselhaven", 21, 5)
    transport = FakeTransport(story("The quay is still full of people.", die=SURE))
    teller(conn, transport).play("t1", "In the evening I sit by the harbour and listen to the people.")
    assert now(conn) == (4, "21:10") and "is at a later hour" not in asked(transport)


def test_an_appointment_for_the_evening_is_the_timetables(conn):
    at(conn, "library", 15, 0)
    transport = FakeTransport(story("You set out for the hall with the others.", die=SURE))
    teller(conn, transport).play("t1", "In the evening I go to supper.")
    assert now(conn)[1] < "19:00" and "are at a later hour" not in asked(transport)


def test_waiting_for_the_dark_comes_before_the_deed(conn):
    at(conn, "lake_shore", 15, 0)
    transport = FakeTransport(story("You sit on a stone until the light is gone."))
    teller(conn, transport).play("t1", "I wait until it gets dark and then look at the stars.")
    assert "it is 18:00 now" in asked(transport) and now(conn)[1] >= "18:00"


# --- work until the evening ---

def test_work_until_the_evening_ends_in_the_evening_with_a_roll_in_it(conn):
    """Measured: six hours for the roll, then "I sleep" at half past three, a morning told and a day lost."""
    at(conn, "kesselhaven_inn", 9, 25, harms="kesselhaven_inn")
    transport = FakeTransport(story("You sort the first sacks.", roll=WORK), story("The sacks are done, and the light is going."))
    master = teller(conn, transport)
    master.play("t1", "I work until the evening and take my wages.")
    before = money(conn)
    master.roll("t2", 19)
    assert now(conn) == (4, "19:00") and money(conn) > before
    assert "the clock stands at 19:00" in asked(transport, 1)


def test_a_fumble_ends_the_days_work(conn):
    at(conn, "kesselhaven_inn", 9, 25, harms="kesselhaven_inn")
    master = teller(conn, FakeTransport(story("You sort the first sacks.", roll=WORK), story("The shelf comes down, and she throws you out.")))
    master.play("t1", "I work until the evening and take my wages.")
    master.roll("t2", 1)
    assert now(conn)[1] < "17:00"


def test_who_sleeps_after_the_day_is_not_taken_on_to_the_next_evening(conn):
    at(conn, "kesselhaven", 18, 30)
    teller(conn, FakeTransport(story("The last crate stands, and you sleep where you sit.", [{"type": "sleep"}]))).play(
        "t1", "I carry crates until the evening, then I lie down between them and sleep.")
    assert now(conn)[0] == 5 and now(conn)[1] < "10:00"


def test_without_a_roll_and_without_a_word_of_time_the_day_ends_too(conn):
    at(conn, "kesselhaven", 9, 0)
    transport = FakeTransport(story("You carry crates, and the day goes by."))
    teller(conn, transport).play("t1", "I carry crates at the harbour until the evening.")
    assert now(conn) == (4, "19:00") and "the clock stands at 19:00" in asked(transport)


@pytest.mark.parametrize("amount, comes", [("1 Pfennig", 1), ("4 Pfennig", 4), ("8 Pfennig", 0)])
def test_bad_work_may_still_bring_a_little(conn, amount, comes):
    """Measured: "One Pfennig for the effort", and the game took it back. What work is worth the storyteller judges (360)."""
    at(conn, "kesselhaven_inn", 9, 25, harms="kesselhaven_inn")
    pay = {"type": "receive", "giver": "Rieke Harms", "what": "money", "item": None, "amount": amount, "reason": "for the effort"}
    master = teller(conn, FakeTransport(story("You sort the first sacks.", roll=WORK), story("Half of it lies in the wrong sack.", [pay])))
    master.play("t1", "I work until the evening and take my wages.")
    before = money(conn)
    result = master.roll("t2", 3)
    assert money(conn) - before == comes and any("the attempt failed" in line for line in result.corrections) is (comes == 0)


def test_a_failed_theft_brings_nothing_all_the_same(conn):
    at(conn, "kesselhaven_inn", 9, 25, harms="kesselhaven_inn")
    grab = WORK | {"skill": "Sleight of Hand", "duration": "moment", "reason": "taking the purse"}
    pay = {"type": "receive", "giver": "Rieke Harms", "what": "money", "item": None, "amount": "1 Pfennig", "reason": "from the purse"}
    master = teller(conn, FakeTransport(story("Your hand goes to her purse.", roll=grab, die=OPEN), story("She has your wrist before you have the purse.", [pay])))
    master.play("t1", "I steal the purse from Rieke's belt.")
    before = money(conn)
    master.roll("t2", 3)
    assert money(conn) <= before


# --- a bed in the town ---

def test_who_is_told_of_the_inn_and_sleeps_lies_in_it(conn):
    """Measured: "two doors down, three Pfennig", "I sleep": told in the straw of the inn, and the game left them in the lane."""
    at(conn, "kesselhaven", 19, 30, harms="kesselhaven_inn")
    transport = FakeTransport(story("Jonas points down the lane. [[Jonas Vane]]“The Drowned Bell is two doors down. Three Pfennig for the straw.”"),
                              story("You find a corner in the straw."))
    master = teller(conn, transport)
    master.play("t1", "I ask for a cheap bed near the harbour.")
    before = money(conn)
    result = master.play("t2", "I sleep.")
    assert where(conn) == "kesselhaven_inn" and money(conn) == before - 3 and now(conn)[0] == 5 and not result.corrections


def test_asking_for_a_bed_is_not_yet_sleeping_in_it(conn):
    """Measured: "three Pfennig for the night", and it was paid and morning before the player had said a word."""
    at(conn, "kesselhaven", 19, 0, harms="kesselhaven_inn")
    pay = {"type": "pay", "amount": "3 Pfennig", "to": "Rieke Harms", "reason": "the loft"}
    master = teller(conn, FakeTransport(story("You step into the Drowned Bell. [[Rieke Harms]]“A pallet in the loft is three Pfennig for the night.”", [pay, {"type": "sleep"}]),
                                        story("The straw is dry, and you are gone at once.")))
    before = money(conn)
    master.play("t1", "I ask for a cheap bed near the harbour.")
    assert now(conn)[0] == 4 and money(conn) == before
    master.play("t2", "I sleep.")
    assert now(conn)[0] == 5 and money(conn) == before - 3 and where(conn) == "kesselhaven_inn"


def test_who_sleeps_in_the_open_stays_there(conn):
    at(conn, "kesselhaven", 20, 0, harms="kesselhaven_inn")
    master = teller(conn, FakeTransport(story("Jonas points down the lane. [[Jonas Vane]]“The Drowned Bell is two doors down. Three Pfennig for the straw.”"),
                                        story("The planks under the crates are hard and cold.")))
    master.play("t1", "I ask for a cheap bed near the harbour.")
    before = money(conn)
    master.play("t2", "I sleep right here under the crates.")
    assert where(conn) == "kesselhaven" and money(conn) == before


# --- in a room where a lesson happens to be ---

def rolled(conn, skill, reason):
    day, lesson = next((d, e) for d in range(2, 12) for e in schedule.on_day(CONTENT, d) if e.what == "Crystal Lore")
    at(conn, lesson.location_id, 0, schedule.minute_of(lesson.start) + 10, day=day, dornhagen=lesson.location_id)
    roll = {"skill": skill, "difficulty": "average", "against": None, "reason": reason, "duration": "moment", "win": "nothing", "item": None,
            "source": None, "loss": False, "worth": 0}
    master = teller(conn, FakeTransport(story("You look up from the bench and take your time.", roll=roll, die=OPEN), story("The light in the vault does not move.")))
    master.play("t1", "I look at Casimir and try to read what is in his face." if skill == "Insight" else "I study the crystal on the bench.")
    master.roll("t2", 12)
    return [tuple(row) for row in conn.execute("SELECT subject, kind FROM mark WHERE kind = 'class'")]


def test_a_look_into_a_face_is_no_mark_in_crystal_lore(conn):
    """Measured: they had come to have it out with somebody, and the roll for it stood as a poor mark in the subject."""
    assert rolled(conn, "Insight", "reading his face") == []


def test_the_subject_itself_is_marked(conn):
    assert rolled(conn, "Crystal Lore", "naming the crystal") == [("Crystal Lore", "class")]


# --- at table ---

@pytest.mark.parametrize("words, goes", [
    ('"What did I miss?" I ask Linus at supper.', True), ("I tell Ida at supper what I saw in the town.", True), ("I sit with Ida at supper.", True),
    ("I meet Ida at supper.", True), ("I ask Linus whether he will be at supper.", False), ("I tell Ida that I saw Weil at supper.", False),
    ("I ask Linus what they had at supper.", False), ("I tell Ida not to wait for me at supper.", False),
])
def test_what_is_said_at_table_is_said_at_table(conn, words, goes):
    """Measured: asked at eight in the morning, and only the wind was there to answer."""
    at(conn, "sturmfels", 8, 5)
    found = teller(conn, FakeTransport())._appointment(words)
    assert (found is not None and found[0].kind == "meal") is goes


def test_breakfast_said_in_the_evening_comes_after_the_night(conn):
    at(conn, "library", 20, 0)
    transport = FakeTransport(story("Ida looks up from her bread and takes in your face."))
    teller(conn, transport).play("t1", "I tell Ida at breakfast that I slept badly.")
    assert now(conn)[0] == 5 and "07:00" <= now(conn)[1] <= "08:30" and where(conn) == "storm_hall"


def test_the_last_line_says_where_the_scene_is(conn):
    """Measured: "You are currently in the Gate Court, not at supper", with the clock and the character at supper."""
    at(conn, "sturmfels", 8, 5)
    transport = FakeTransport(story("The benches scrape, and Linus pushes the bread across."))
    teller(conn, transport).play("t1", '"What did I miss?" I ask Linus at supper.')
    assert "The scene is at Storm Hall, 18:30" in asked(transport) and "the character is here: Gate Court" not in asked(transport)
    assert where(conn) == "storm_hall" and now(conn)[1] >= "18:30"


# --- to speak to somebody in the next room ---

def test_the_way_to_whom_they_speak_to_is_told(conn):
    """Measured: "I tell Weil" in the library with Weil at breakfast: the game went to the hall, a small model's story stayed."""
    at(conn, "library", 7, 40, weil="storm_hall")
    transport = FakeTransport(story("You cross the court to the hall, where Weil sits over the porridge."))
    teller(conn, transport).play("t1", '"I was in town for two days," I tell Weil. "Working."')
    assert where(conn) == "storm_hall"
    assert "whom the words speak to, is not here but over at Storm Hall" in asked(transport) and "whom they look for" not in asked(transport)


def test_whom_they_look_for_is_found_there(conn):
    at(conn, "library", 7, 40, weil="storm_hall")
    transport = FakeTransport(story("You find Weil in the hall."))
    teller(conn, transport).play("t1", "I look for Weil.")
    assert "whom they look for" in asked(transport) and "whom the words speak to" not in asked(transport)
