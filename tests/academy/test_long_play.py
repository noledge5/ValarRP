"""What the long test play with a real model turned up (decision 394). The sentences and replies are the measured ones."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401
from tests.academy.test_travel import NIGHT
from tests.helpers import FakeTransport
from valar import dice, graduation, llm, queries, said, speech, weeks
from valar.content import CONTENT
from valar.changes import Pay, Receive, reply_adapter
from valar.turn_pipeline import TAKE_WORDS, uses_magic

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
    assert '"roll": null, "ideas"' in transport.requests[0]["body"]["messages"][-1]["content"] and status(conn).open_roll is None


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
        assert status(conn).clock.time == "08:55" and "A lesson goes on here (Formulae" in transport.requests[0]["body"]["messages"][-1]["content"]


def test_a_mug_ordered_in_passing_brings_the_prices(conn):
    """Two Groschen for a beer that costs three Pfennig: the storyteller had not seen the list."""
    put(conn, 24 * 60, "kesselhaven_inn", "farsight")
    transport = FakeTransport(story("Rieke fills a heavy mug and pushes it over the counter."))
    teller(conn, transport).play("t", "Well, maybe someone's got a story worth more than the beer, I'll take a mug of whatever isn't sour.")
    assert "a mug of beer 3 Pfennig" in transport.requests[0]["body"]["messages"][-1]["content"]


@pytest.mark.parametrize("words, paid", [
    ("I let the rest of the winter go by, going to lessons and working in the kitchen.", True), ("I let two weeks go by, helping out in the kitchen.", True),
    ("I let two weeks pass, working hard in the lessons.", False), ("I let the weeks go by, working through the primers.", False),
])
def test_evenings_of_work_beside_the_lessons_earn_something(words, paid):
    """Five months at the kitchen sinks and not a Pfennig: "working" was not read as work."""
    assert bool(said.WORKS.search(weeks.STUDIES.sub(" ", words))) is paid


@pytest.mark.parametrize("words, answer", [
    ("Need a hand with that bailer before she goes under?", "no"), ("Do you want help?", "no"), ("Want some help breaking in?", "open"),
    ("Need a hand with the cargo for a few coins?", "open"),
])
def test_a_hand_offered_for_nothing_needs_no_die(words, answer):
    assert dice.ruling(words).answer == answer


@pytest.mark.parametrize("words, told, goes", [
    ("Good thing I don't plan on being here by noon.", "Jost turns his back and poles the skiff away from the wooden pilings.", False),
    ("Good thing I don't plan on being here by noon.", "You follow the shore road until the roofs of the town come out of the mist.", True),
    ("I follow the shore road.", "Jost turns his back and poles the skiff away.", True),
])
def test_nobody_is_somewhere_else_without_a_word_of_it(conn, words, told, goes):
    put(conn, 24 * 60, "ferry_landing", "farsight")
    teller(conn, FakeTransport(story(told, [{"type": "move", "to": "Kesselhaven"}]))).play("t", words)
    assert (status(conn).location_id != "ferry_landing") is goes


@pytest.mark.parametrize("words, takes", [
    ("I grin and slip the focus back into my pocket.", False), ("I feel for the coins in my pocket.", False), ("I slip the book into my pocket.", True),
    ("I pocket the ring.", True), ("I tuck the primer away in my coat.", True),
])
def test_what_goes_back_into_the_pocket_was_theirs(words, takes):
    assert bool(TAKE_WORDS.search(words)) is takes


def exam_set(conn, day=9):
    conn.execute("INSERT INTO appointment (campaign_id, player_id, npc_id, location_id, day, start, what, kind) VALUES (?, ?, 'raabe', 'storm_hall', ?, 600,"
                 " 'the final examination', 'final')", (CAMPAIGN, PLAYER, day))


@pytest.mark.parametrize("words, day", [
    ("Please jump ahead to the morning of my final examination.", 9), ("Skip ahead to my examination.", 9), ("I study until my final exam.", 9),
    ("Skip to the day of the final examination.", 9), ("I ask Lene about the final examination.", None),
])
def test_time_passes_to_the_day_of_the_examination(words, day):
    """"Jump ahead to the morning of my final examination": the clock stood, and the storyteller held an examination nobody had set."""
    wish = weeks.meant(words, CONTENT, 2, {"final": 9})
    assert (wish.until if wish else None) == day


def test_nobody_examines_before_the_day(conn):
    put(conn, 24 * 60, "storm_hall", "farsight")
    exam_set(conn)
    transport = FakeTransport(story("The hall is empty but for a servant with a broom."))
    teller(conn, transport).play("t", "I stand before the examiners and show them how a storm is read.")
    assert "final examination is on" in (asked := transport.requests[0]["body"]["messages"][-1]["content"]) and "nothing they show now counts" in asked


def test_a_night_the_story_tells_is_over_on_the_clock_too(conn):
    """It was dawn on the road and twenty to nine in the evening on the clock, for the whole next chapter."""
    put(conn, 24 * 60 + 2 * 60 + 38, "kesselhaven_inn", "farsight")
    before = status(conn).clock
    game = teller(conn, FakeTransport(story("Hours pass in the cold yard until the first gray light breaks over the roofs at dawn.", [{"type": "time", "passes": "until", "at": "06:00"}]),
                                      NIGHT, NIGHT))
    assert game.play("t", "Gold or paper, as long as this coach is moving by dawn, I don't care.").corrections == () and status(conn).clock.day == before.day + 1


def test_a_gate_shut_until_morning_is_no_night_gone(conn):
    put(conn, 24 * 60 + 2 * 60 + 38, "kesselhaven_inn", "farsight")
    before = status(conn).clock
    result = teller(conn, FakeTransport(story("The gate stays shut until morning, and nobody opens it.", [{"type": "time", "passes": "until", "at": "06:00"}]))).play(
        "t", "At least the mail is better company than the drover.")
    assert status(conn).clock.day == before.day and result.corrections == ()


@pytest.mark.parametrize("words, waits", [
    ("I put on my best shirt and go to the Storm Hall for my examination.", True), ("I go to my final exam.", True), ("I practise for the examination.", False),
])
def test_going_to_the_examination_waits_for_its_hour(conn, words, waits):
    put(conn, 24 * 60 - 11 * 60, "farsight_room", "farsight")  # day 2, 07:00
    exam_set(conn, day=2)
    teller(conn, FakeTransport(story("You cross the wet court with the shirt still damp at the collar."))).play("t", words)
    assert (status(conn).clock.time == "10:00" and status(conn).location_id == "storm_hall") is waits
    assert graduation.in_session(conn, CAMPAIGN, PLAYER, CONTENT) is waits


@pytest.mark.parametrize("reason, sealed", [
    ("Attempting to bypass the padlock on the restricted stacks.", True), ("Picking the lock of Magister Weil's desk drawer.", False),
])
def test_a_lock_under_another_name_is_rolled_once(conn, reason, sealed):
    put(conn, 24 * 60, "library", "farsight")
    roll = {"skill": "Locks and Latches", "difficulty": "average", "against": None, "reason": reason, "duration": "moment", "win": "nothing",
            "item": None, "source": None, "worth": 0, "loss": False}
    result = teller(conn, FakeTransport(story("You kneel down and set the wire.", roll=roll))).play("t", "I get to work with my bent wire.")
    assert ("brass padlock" in result.narration) is sealed


def test_whoever_pours_the_drink_is_paid(conn):
    put(conn, 24 * 60, "kesselhaven_watch", "farsight")
    before = status(conn).money_pennies
    pay = {"type": "pay", "amount": "3 Pfennig", "to": "Rieke Harms", "reason": "a drink"}
    result = teller(conn, FakeTransport(story("Glasses clink. [[Rieke Harms]]“That calls for something strong,” she says and pours.", [pay]))).play(
        "t", "Rieke, give me the strongest rotgut you have, I pay for it.")
    assert result.corrections == () and status(conn).money_pennies == before - 3


def test_a_remark_after_the_examination_does_not_bring_supper(conn):
    put(conn, 24 * 60 - 60, "storm_hall", "farsight")  # day 2, 17:00, supper at 18:30 in the same hall
    teller(conn, FakeTransport(story("Casimir turns round and narrows his eyes.", [NEXT]))).play("t", "Drinks are on Casimir, seeing as he brought such a lovely mood.")
    assert status(conn).clock.time == "17:15"


def test_an_advance_from_a_man_without_a_name_is_paid(conn):
    put(conn, 24 * 60, "kesselhaven_inn", "farsight")
    before = status(conn).money_pennies
    pay = {"type": "receive", "giver": "The man", "what": "money", "item": None, "amount": "4 Groschen", "reason": "advance"}
    told = "The man counts out the coins. [[The man]]“Fair enough. Meet us when the moon is up.”"
    result = teller(conn, FakeTransport(story(told, [pay]))).play("t", "I'll take half now, and you can keep the rest until the job's done.")
    assert result.corrections == () and status(conn).money_pennies == before + 40


def test_tonight_after_midnight_is_tomorrow(conn):
    put(conn, 24 * 60 + 5 * 60 + 10, "kesselhaven_inn", "farsight")  # day 2, 23:10
    meet = {"type": "appointment", "who": "The man", "place": "Crystal Shoals", "day": "today", "at": "00:30", "what": "the shipment"}
    game = teller(conn, FakeTransport(story("He nods. [[The man]]“Half past twelve, on the Shoals.”", [meet]),
                                      story("The rain runs down your collar.", [{"type": "time", "passes": "until", "at": "00:15"}]), NIGHT, NIGHT))
    assert game.play("t", "I'll be there.").corrections == ()
    assert tuple(conn.execute("SELECT day, start FROM appointment").fetchone()) == (3, 30)
    assert game.play("u", "I wait behind the crates until a quarter past midnight.").corrections == ()
    assert (status(conn).clock.day, status(conn).clock.time) == (3, "00:15")


def test_every_town_has_a_market_square(conn):
    put(conn, 24 * 60 - 9 * 60, "sturmhagen", "farsight")
    result = teller(conn, FakeTransport(story("You walk across the cobbles of the market square.", [{"type": "move", "to": "Market Square"}]))).play(
        "t", "I go to the market square and ask around for work.")
    assert result.corrections == () and CONTENT.locations.get(status(conn).location_id) is None and status(conn).location_name == "Market Square"


@pytest.mark.parametrize("item, comes", [("a day-old roll", True), ("riding horse", False)])
def test_the_baker_without_a_name_hands_over_a_roll(conn, item, comes):
    put(conn, 24 * 60 - 9 * 60, "sturmhagen", "farsight")
    before = dict(status(conn).inventory)
    give = {"type": "receive", "giver": "the baker", "what": "item", "item": item, "amount": "0", "reason": "handed over"}
    teller(conn, FakeTransport(story("[[the baker]]“One copper, and leave your boots outside,” the baker says and slides it over.", [give]))).play(
        "t", "My stomach is louder than the market, do you take copper for that?")
    assert (dict(status(conn).inventory) != before) is comes


@pytest.mark.parametrize("words, crosses", [
    ("“Worse rivers than this, Jost, just get us across before the wind rips my ears off.”", True),
    ("I step onto the ferry and sit down in the bow.", True),
    ("I take the ferry.", True),
    ("Tomorrow I take the ferry.", False),
    ("What does it cost to take the ferry?", False),
    ("If the wind drops, get us across.", False),
    ("I look at the ferry and shiver.", False),
])
def test_whoever_boards_the_ferry_crosses_the_lake(conn, words, crosses):
    put(conn, 24 * 60 - 9 * 60, "ferry_landing", "farsight")
    before = status(conn).money_pennies
    teller(conn, FakeTransport(story("The skiff groans against the chop of the lake.", []))).play("t", words)
    assert (status(conn).location_id, before - status(conn).money_pennies) == (("kesselhaven", 2) if crosses else ("ferry_landing", 0))


def serves(conn, where="meerwacht"):
    from tests.academy.test_graduation import passes, write
    passes(conn, day=1, bed=8), write(conn, state="taken")
    put(conn, 24 * 60 - 12 * 60, where, "farsight")


@pytest.mark.parametrize("where, works", [("meerwacht_watch", True), ("sturmhagen", False)])
def test_weeks_at_ones_post_are_paid_and_do_not_stop_for_the_college_bed(conn, where, works):
    serves(conn, where)
    before = status(conn).money_pennies
    wage = {"type": "receive", "giver": "the League", "what": "money", "item": None, "amount": "9 Groschen", "reason": "two weeks of service"}
    transport = FakeTransport(story("Two weeks of columns and rain.", [wage]), NIGHT, NIGHT, NIGHT)
    teller(conn, transport).play("t", "//Please jump ahead two weeks.")
    told = transport.requests[0]["body"]["messages"][-1]["content"]
    assert ("in the service of the League, which pays them" in told) is works and "bed and board at the college" not in told
    assert status(conn).clock.day == 16 and (status(conn).money_pennies == before + 90) is works


def test_a_span_cut_short_is_told_as_short(conn):
    serves(conn, "sturmhagen")
    conn.execute("UPDATE offer SET status = 'open', until_day = 6")
    transport = FakeTransport(story("Rain on the roofs.", []), NIGHT, NIGHT, NIGHT)
    teller(conn, transport).play("t", "//Please jump ahead one month.")
    told = transport.requests[0]["body"]["messages"][-1]["content"]
    assert status(conn).clock.day == 6 and "Only four days went by" in told


@pytest.mark.parametrize("words, told, place", [
    ("Right, I'm going, no need to wake the whole tavern.",
     "You turn and push through the smoke-filled room, but you reach the door and step out into the cold, damp air of Sturmhagen.", "sturmhagen"),
    ("Note to self: next time, wait for the stuffed shirt.", "You pull your coat tight as you step back into the street.", "sturmhagen"),
    ("Great weather.", "You look out into the rain and shrug.", "sturmhagen_alehouse"),
    ("Great weather.", "A prospector steps out into the street and swears.", "sturmhagen_alehouse"),
    ("Great weather.", "[[The barkeep]]“If you step out into the street now, you drown,” the barkeep says.", "sturmhagen_alehouse"),
])
def test_whoever_steps_into_the_street_is_there(conn, words, told, place):
    put(conn, 24 * 60 - 4 * 60, "sturmhagen_alehouse", "farsight")
    teller(conn, FakeTransport(story(told, []))).play("t", words)
    assert status(conn).location_id == place


def test_the_road_to_a_village_is_not_the_village(conn):
    put(conn, 24 * 60 - 9 * 60, "sturmhagen", "farsight")
    road = {"type": "move", "to": "Kesselhaven road", "new_place": "The muddy wagon track leading south.", "near": "Sturmhagen", "away": "10 minutes", "direction": "south"}
    teller(conn, FakeTransport(story("You cross the bridge out of Sturmhagen and take the muddy road.", [road]))).play("t", "I walk out of town, down the Kesselhaven road.")
    now = status(conn)
    assert now.location_name == "Kesselhaven road" and now.clock.time < "16:00"


@pytest.mark.parametrize("die, place", [(19, "ferry_landing"), (2, "kesselhaven")])
def test_a_ferryman_talked_round_rows_for_nothing(conn, die, place):
    from valar.models import SubmitRoll
    put(conn, 24 * 60 - 9 * 60, "kesselhaven", "farsight")
    conn.execute("UPDATE player SET money_pennies = 1")
    roll = {"skill": "Persuasion", "difficulty": "easy", "against": None, "duration": "moment", "win": "nothing", "item": None, "source": None, "worth": 0,
            "loss": False, "reason": "Convince the ferryman to take you across without the proper fare"}
    told = "He nods once. You step aboard as he casts off the mooring line." if die > 10 else "He spits into the water and turns away."
    game = teller(conn, FakeTransport(story("The ferryman crosses his arms.", [], roll), story(told, [])))
    game.play("t", "Hey, how about you take me across to the other side for free?")
    assert game.roll("r", SubmitRoll(value=die)).corrections == ()
    assert (status(conn).location_id, status(conn).money_pennies) == (place, 1)


@pytest.mark.parametrize("words, win, source, die, gets", [
    ("I check that nobody is around, then open Casimir von Dornhagen's trunk and look for money.", "nothing", None, 19, True),
    ("I check that nobody is around, then open Casimir von Dornhagen's trunk and look for money.", "money", "Casimir von Dornhagen", 19, True),
    ("I check that nobody is around, then open Casimir von Dornhagen's trunk and look for money.", "money", "Casimir von Dornhagen", 2, False),
    ("I check that nobody is around, then open Casimir von Dornhagen's trunk and look for his diary.", "nothing", None, 19, False),
])
def test_what_is_stolen_from_a_trunk_is_in_the_purse(conn, words, win, source, die, gets):
    from valar.models import SubmitRoll
    put(conn, 24 * 60 - 4 * 60, "ironwind_room", "ironwind")
    before = status(conn).money_pennies
    roll = {"skill": "Locks and Latches", "difficulty": "average", "against": None, "duration": "moment", "win": win, "item": None, "source": source,
            "worth": 0, "loss": False, "reason": "Attempting to open a fellow student's trunk without a key"}
    game = teller(conn, FakeTransport(story("The room is empty. You bend over the latch.", [], roll), story("The latch moves under your hand.", [])))
    game.play("t", words)
    game.roll("r", SubmitRoll(value=die))
    assert (status(conn).money_pennies > before) is gets
