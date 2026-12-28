"""What the long test play with a real model turned up (decision 394). The sentences and replies are the measured ones."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401
from tests.helpers import FakeTransport
from valar import dice, llm, queries, said, speech
from valar.changes import Pay, Receive, reply_adapter
from valar.turn_pipeline import uses_magic

NEXT = {"type": "time", "passes": "until_next", "at": None}
TRIAL = 2 * 60 + 20  # day 1, 20:20: the game begins at 18:00


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def put(conn, minutes, place, circle=None):
    conn.execute("UPDATE campaign SET game_minutes = ?", (minutes,))
    conn.execute("UPDATE player SET location_id = ?, circle = ?", (place, circle))


@pytest.mark.parametrize("minutes, place, circle, words, passes", [
    (21, "sturmfels", None, "Whatever, I'm just here for the free dinner anyway.", 15),  # stood in the yard until eight
    (TRIAL, "storm_hall", None, "Kesselhaven or not, my stomach is eating itself, so I'm not complaining.", 5),
    (24 * 60 - 18 * 60 - 60, "wellspring_room", "wellspring", "Lead the way then, Tilo; my bed is calling my name louder than the magic is.", 5),
    (12 * 60 + 30, "wellspring_room", "wellspring", "\"Hope the stairs aren't as long as they look.\"", 15),
])
def test_a_remark_skips_no_time_and_nobody_is_told(conn, minutes, place, circle, words, passes):
    put(conn, minutes, place, circle)
    result = teller(conn, FakeTransport(story("Somebody at the next table laughs and shakes his head at you.", [NEXT]))).play("t", words)
    assert conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] == minutes + passes and result.corrections == ()


def test_what_comes_next_begins_where_the_character_is(conn):
    put(conn, 47, "storm_hall")  # the tables were laid at a quarter to seven, for a feast at eight
    teller(conn, FakeTransport(story("The Rector stands, and the long tables fill with steaming plates.", [NEXT]))).play("t", "Finally, some actual heat.")
    assert status(conn).clock.time == "20:00"


def test_words_that_let_time_pass_still_do(conn):
    put(conn, 14 * 60 + 40 + 90, "library", "wellspring")  # day 2, 10:10
    teller(conn, FakeTransport(story("You turn page after page.", [NEXT]))).play("t", "I read in the library.")
    assert status(conn).clock.time > "10:20"


@pytest.mark.parametrize("words, told, circle", [
    ("I'll go first then, let's see if this thing can actually read a ferryman's son.", "", None),
    ("Wellspring, huh? Sounds like I'm supposed to be a fountain or something, but I'll take it.", "", "wellspring"),
    ("Let the glass decide.", "", "wellspring"),
    ("Not Wellspring.", "", None), ("My hand's still tingling, but I'm leaning toward the Circle of Healers if they'll have me.", "", "wellspring"),
    ("Which Circle would you pick?", "", None),
])
def test_only_the_players_words_choose_the_circle(conn, words, told, circle):
    put(conn, TRIAL, "storm_hall")
    transport = FakeTransport(story("The mist in the glass turns green.", [{"type": "circle", "name": "Wellspring"}]))
    result = teller(conn, transport).play("t", words)
    assert conn.execute("SELECT circle FROM player").fetchone()[0] == circle and result.corrections == ()
    asked = transport.requests[0]["body"]["messages"][-1]["content"]
    assert "choosing one is the player's alone" in asked and '"type": "points"' not in asked  # no Circle, no points


def test_a_choice_the_reply_forgot_counts(conn):
    put(conn, TRIAL, "storm_hall")
    teller(conn, FakeTransport(story("The hall claps, and the glass shines once more in the light of the candles."))).play("t", "I choose Farsight.")
    assert conn.execute("SELECT circle FROM player").fetchone()[0] == "farsight"


@pytest.mark.parametrize("words, told, chosen", [
    ("I'll take it.", "\u201cWellspring,\u201d the Rector says.", "w"), ("I'm going with Wardstone.", "", "s"), ("Ironwind!", "", None),
    ("What is Wardstone like?", "", None), ("Wellspring or Wardstone, hard to say.", "", None), ("I sit down with the Wardstone people.", "", None),
])
def test_what_counts_as_a_choice(words, told, chosen):
    assert said.circle_chosen({"w": "Wellspring", "s": "Wardstone"}, words, told) == chosen


def test_money_is_asked_for_in_words(conn):
    """A schema that wanted a number got 14 for fourteen Groschen: paid as 14 Pfennig."""
    schema = json.dumps(llm.provider_schema(reply_adapter(templates=("x",), skills=("y",), roll=False, kinds=(Pay, Receive)).json_schema()))
    assert '"amount": {"type": "string"}' in schema
    assert Pay(amount="1 Gulden, 2 Groschen", reason="a room").amount == 120


@pytest.mark.parametrize("words", ["I'm just going to place my hand on the glass and hope it doesn't bite back.",
                                   "Time to see if the magic in my blood is worth a damn."])
def test_the_glass_asks_for_no_die(conn, words):
    put(conn, TRIAL, "storm_hall")
    transport = FakeTransport(story("The mist gathers under your palm and glows green for a moment."))
    teller(conn, transport).play("t", words)
    assert '"roll": null}' in transport.requests[0]["body"]["messages"][-1]["content"] and status(conn).open_roll is None


@pytest.mark.parametrize("told, right", [
    ("[[Marten Voss]]“Watch your step,” Casmir says over his shoulder.", "[[Casimir von Dornhagen]]“Watch your step,” Casmir says over his shoulder."),
    ("[[Casmir von Dornhagen]]“Just wait,” Casmir says.", "[[Casimir von Dornhagen]]“Just wait,” Casimir says."),
    ("[[Marten Voss]]“Here is the coin,” you say, and Casimir nods.", "[[Marten Voss]]“Here is the coin,” you say, and Casimir nods."),
    ("[[Ida Kessler]]“Casper von Dornhagen,” she calls.", "[[Ida Kessler]]“Casimir von Dornhagen,” she calls."),
    ("[[Ida Kessler]]“Countess von Dornhagen,” she says.", "[[Ida Kessler]]“Countess von Dornhagen,” she says."),
    ("[[the ferryman]]“Up with you,” the old man says.", "[[the ferryman]]“Up with you,” the old man says."),
    ("[[Ida Kessler]]“Hm,” Lene says nothing.", "[[Ida Kessler]]“Hm,” Lene says nothing."),
])
def test_words_belong_to_whoever_says_them(told, right):
    assert speech.voices(told, ["Casimir von Dornhagen", "Ida Kessler", "Lene Achterberg"], "Marten Voss") == right


@pytest.mark.parametrize("words, answer", [
    ("Tell that to my stomach, Magister, it hasn't heard the memo yet.", "no"), ("Easy for him to say, my boots are already soaked through.", "no"),
    ("Thanks, but could you keep the heavy hand on the table instead? I'm already sore enough.", "no"),
    ("Good luck with the stairs, let's see who's first to the top.", "open"),  # a race
    ("Give me your lunch, you coward.", "open"), ("Please let me in, it's cold.", "open"), ("Come with me to the Old Wing, you won't regret it.", "open"),
    ("Sneak past the guard.", "open"), ("Towards the cliff, slowly.", "open"), ("I swear it wasn't me.", "open"),
])
def test_a_remark_is_no_gamble(words, answer):
    assert dice.ruling(words).answer == answer


@pytest.mark.parametrize("words, magic", [
    ("I'll bet my last copper the violet circle is the one that magically conjures a snack.", False), ("\"Which spells do we learn first?\" I ask.", False),
    ("Watch this noble prick try to conjure a storm out of thin air just to impress the front row.", False),  # it cost Constitution, for good
    ("If the magic won't feed me, I'm certainly not going to starve just because I failed a light show.", False),
    ("I read about casting in the old book.", False), ("I tell Lene about the spell I saw.", False), ("Is that a spell?", False),
    ("I cast something at him.", True), ("\"Flare!\" I shout.", True), ("I draw raw storm energy.", True), ("I try to conjure a light.", True),
    ("Cast a spell on the door.", True), ("With a little magic the lock should open.", True), ("I use Push on what blocks the door.", True),
])
def test_talking_of_magic_is_none(conn, words, magic):
    assert uses_magic(words) is magic


@pytest.mark.parametrize("words, goes", [
    ("If my heart's still beating, it means I've got enough left to finish my breakfast.", False), ("I'm just here for the free breakfast.", False),
    ("I hope breakfast is better than this.", False), ("Breakfast is overrated, but knowledge is free.", False), ("Breakfast!", True), ("I go to breakfast.", True), ("At breakfast I sit with Lene.", True), ("Then off to breakfast.", True),
])
def test_a_meal_only_spoken_of_is_not_gone_to(words, goes):
    assert said.attends({"breakfast"}, words) is goes


@pytest.mark.parametrize("words, stays", [
    ("If I end up in the stocks, make sure to bring me some decent bread.", True), ("I sneak out and look for Lene.", False), ("Lead the way, Ida.", False),
])
def test_a_remark_does_not_end_the_lesson(conn, words, stays):
    put(conn, 14 * 60 + 40, "formulae_room", "farsight")  # day 2, 08:40
    transport = FakeTransport(story("Ida shakes her head and turns a page of her primer.", [{"type": "move", "to": "Storm Hall"}, NEXT]))
    teller(conn, transport).play("t", words)
    assert (status(conn).location_id == "formulae_room") is stays
    if stays:
        assert status(conn).clock.time == "08:55" and "The lesson goes on (Formulae" in transport.requests[0]["body"]["messages"][-1]["content"]


def test_a_mug_ordered_in_passing_brings_the_prices(conn):
    """Two Groschen for a beer that costs three Pfennig: the storyteller had not seen the list."""
    put(conn, 24 * 60, "kesselhaven_inn", "farsight")
    transport = FakeTransport(story("Rieke fills a heavy mug and pushes it over the counter."))
    teller(conn, transport).play("t", "Well, maybe someone's got a story worth more than the beer, I'll take a mug of whatever isn't sour.")
    assert "a mug of beer 3 Pfennig" in transport.requests[0]["body"]["messages"][-1]["content"]
