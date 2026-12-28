"""Gathering what grows wild, things of one's own making, and what the die did not bring (decision 395). Runs with
VALAR_SETTING=academy."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, teller  # noqa: F401 (fixture)
from tests.academy.test_taking import put, story
from tests.helpers import FakeTransport
from valar import dice, gathering, queries, said
from valar.content import CONTENT
from valar.wiki import default_wiki

WORLD = default_wiki()
AUTUMN, WINTER = 5, 120


def pack(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).inventory


def task(transport, number=0):
    return transport.requests[number]["body"]["messages"][-1]["content"]


def found(item):
    return {"type": "receive", "giver": "found", "what": "item", "item": item, "amount": "0", "reason": "gathered"}


@pytest.mark.parametrize("text, indoors, meant", [
    ("I go out and gather the plants the recipe names, wherever they grow.", True, True), ("I gather sleep nettles at the shore.", True, True),
    ("I pick some linden blossom.", False, True), ("I look for mushrooms.", False, True), ("I cut a few reeds.", False, True),
    ("I walk down to the shore, look around and pick bloodroot.", True, True),
    ("I walk down to the shore and gather what the recipe needs.", True, True), ("I collect what I need from my room.", True, False),
    ("I pick a flower from the vase.", True, False), ("I look for a recipe for a sleeping draught in the library.", True, False),
    ("I ask Weil where the nettles grow.", True, False), ("I look for the ingredients on the shelves of the cellar.", True, False),
    ("I find Ida and give her flowers.", False, False), ("I look for Ida among the reeds.", False, False), ("I pick up a pebble.", False, False),
])
def test_what_words_go_for_wild_plants(text, indoors, meant):
    assert gathering.meant(text, WORLD, indoors) is meant


def test_the_world_says_what_grows_around_here_and_when():
    there = gathering.around(WORLD, CONTENT, "library", AUTUMN)
    assert there["sleepnettle"].location_id == "lake_shore" and there["sleepnettle"].minutes <= gathering.REACH and "bogberry" not in there
    assert "sleepnettle" not in gathering.around(WORLD, CONTENT, "library", WINTER)
    assert "bogberry" in gathering.around(WORLD, CONTENT, "moorstetten", AUTUMN)
    line = gathering.home(WORLD, CONTENT, WORLD.pages["bogberry"], "library", AUTUMN)
    assert line.startswith(" Nearest: Dornwacht") and "not in this season" not in line
    assert "not in this season" in gathering.home(WORLD, CONTENT, WORLD.pages["bogberry"], "library", WINTER)


def test_what_grows_here_is_gathered_without_a_roll(conn):
    put(conn, "lake_shore")
    transport = FakeTransport(story("Between the alders you cut sleep nettles and wrap them.", [found("sleep nettles"), found("king bolete")]))
    result = teller(conn, transport).play("t1", "I gather sleep nettles and look for mushrooms.")
    assert pack(conn)["sleepnettle"] == 1 and pack(conn)["kingbolete"] == 1 and not result.corrections
    assert "Sleep nettle (here)" in task(transport) and "Rare here, won only by a roll" in task(transport)
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll is None


def test_what_does_not_grow_here_is_not_found_here(conn):
    put(conn, "lake_shore")
    transport = FakeTransport(story("You pick a handful of bogberries.", [found("bogberries"), found("stormcap")]))
    result = teller(conn, transport).play("t1", "I gather bogberries and a stormcap.")
    assert "Bogberry does not grow around here now. Nearest: Dornwacht" in task(transport)
    assert not {"bogberry", "bogberries", "stormcap"} & set(pack(conn))
    assert any("Bogberry (it does not grow around here now)" in line for line in result.corrections)


def test_the_recipe_noted_before_says_what_is_looked_for(conn):
    put(conn, "library")
    note = {"type": "note", "kind": "fact", "text": "Sleep nettle, steeped twice, makes a sleeping draught.", "subject": "recipe", "source": None}
    transport = FakeTransport(story("You copy the lines out.", [note]), story("Down at the shore you cut sleep nettles."))
    master = teller(conn, transport)
    master.play("t1", "I copy the recipe out.")
    master.play("t2", "I go out and gather what grows of the ingredients.")
    assert task(transport, 1).index("Sleep nettle (Shingle Shore") < task(transport, 1).index("Bloodroot (Shingle Shore")
    assert pack(conn)["sleepnettle"] == 1  # the reply forgot it, the story told it


def test_a_story_that_finds_none_brings_none(conn):
    put(conn, "lake_shore")
    teller(conn, FakeTransport(story("You search the bank, but there are no sleep nettles left."))).play("t1", "I gather sleep nettles.")
    assert "sleepnettle" not in pack(conn)


def brewed(conn, stirs="You stir the pot and watch the bubbles."):
    put(conn, "brewing_cellar")
    roll = {"skill": "Brewing", "difficulty": "average", "against": None, "reason": "brewing it", "win": "item", "item": "sleeping draught",
            "source": "found", "duration": "hour", "loss": False}
    bottles = story("You look into the cauldron and reach for the bottles.", [found("sleeping draught")])
    stirs = story(stirs, roll=roll, die={"open": True, "costs": True, "why": "it may boil over"})
    transport = FakeTransport(stirs, story("The hour is over and the fire burns low."), bottles, bottles)
    master = teller(conn, transport)
    master.play("t1", "I brew a sleeping draught from the nettles.")
    return master, transport


def test_what_boiled_over_is_not_filled_into_bottles_after_all(conn):
    master, transport = brewed(conn)
    master.roll("r1", 1)
    result = master.play("t2", "I fill the draught into two small bottles and put them in my pack.")
    assert "The try at the sleeping draught failed" in task(transport, 2) and "take something in a house" not in task(transport, 2)
    assert "sleeping-draught" not in pack(conn) and not result.corrections
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll is None


@pytest.mark.parametrize("words", ["I fill the draught into two small bottles and put them in my pack.", "I fill it into a small bottle and put it in my pack."])
def test_what_was_won_is_ones_own_to_put_away(conn, words):
    master, transport = brewed(conn)
    master.roll("r1", 20)
    assert not master.play("t2", words).corrections
    assert "failed" not in task(transport, 2).split("# Now")[0][-1500:] and "take something in a house" not in task(transport, 2)
    assert pack(conn)["sleeping-draught"] == 1


def test_a_note_of_ones_own_is_no_theft(conn):
    put(conn, "library")
    transport = FakeTransport(story("You write it down and fold the sheet.", [found("folded note")]))
    teller(conn, transport).play("t1", "I write a note to myself and slip it into my pack.")
    assert "take something in a house" not in task(transport) and pack(conn)["folded-note"] == 1


@pytest.mark.parametrize("text, answer", [
    ("I walk up to him and threaten him.", "yes"), ("I go to the lake and swim across.", "yes"), ("I stand up and slap him.", "open"),
    ("I go down to the cellar and brew the draught.", "open"), ("I eat bread and the cheese from the pantry.", "no"),
    ("I look at him and shake my head.", "no"), ("I sit down and the bench creaks.", "no"), ("I grin and slip the focus back into my pocket.", "no"), ("I open the book and copy the recipe.", "no"),
    ("I chew slowly, watching the blue light.", "no"), ("I sit down by the fire and read.", "no"), ("I start a fire in the library.", "open"),
    ("I carry it all to the Brewing Cellar and get a fire going under a small cauldron.", "no"), ("I walk through the fire.", "open"),
])
def test_every_act_of_the_sentence_counts_for_the_die(text, answer):
    assert dice.ruling(text).answer == answer


@pytest.mark.parametrize("text, goes", [
    ("I go back to the shore and pick mushrooms for supper.", False), ("I buy bread for supper.", False), ("I go to supper.", True),
    ("I head down for supper.", True), ("I get dressed for supper.", True), ("I look for Ida and stay for supper.", True),
])
def test_food_for_supper_is_no_way_to_supper(text, goes):
    assert said.attends({"supper"}, text) is goes


def test_an_hour_goes_by_picking_mushrooms_and_not_the_day(conn):
    put(conn, "lake_shore")
    conn.execute("UPDATE campaign SET game_minutes = ?", (4 * 24 * 60 + 12 * 60 - 18 * 60,))
    reply = story("Among the alders you find king boletes.", [found("king bolete"), {"type": "time", "passes": "until", "at": "18:30"}])
    teller(conn, FakeTransport(reply)).play("t1", "I pick mushrooms for supper.")
    status = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert status.location_id == "lake_shore" and status.clock.time <= "13:15" and pack(conn)["kingbolete"] == 1


def give(conn, item, quantity=1):
    conn.execute("INSERT INTO inventory (campaign_id, player_id, item_id, quantity) VALUES (?, ?, ?, ?)", (CAMPAIGN, PLAYER, item, quantity))


@pytest.mark.parametrize("die", [1, 20])
def test_what_goes_into_the_pot_is_used_up_whatever_comes_of_it(conn, die):
    give(conn, "sleepnettle", 2)
    master, transport = brewed(conn, "You drop a handful of sleep nettle into the pot and watch the bubbles.")
    before = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).money_pennies
    master.roll("r1", die)
    assert pack(conn)["sleepnettle"] == 1 and "is used up" in task(transport, 1)
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).money_pennies == before  # nobody is paid for a spoiled brew


def test_who_brews_from_nothing_in_the_pack_uses_nothing_up(conn):
    master, transport = brewed(conn)
    master.roll("r1", 1)
    assert "is used up" not in task(transport, 1) and pack(conn) == {"letter_from_home": 1}


@pytest.mark.parametrize("words, left", [
    ("I pour the sleeping draught into the lake.", 1), ("I tip half of the draught into his beer.", 1), ("I drink the draught.", 1),
    ("I look at the draught.", 2), ("I wait for him to drink the draught.", 2), ("I pour myself some tea.", 2), ("I tip my hat.", 2),
])
def test_what_is_poured_out_is_out_of_the_pack(conn, words, left):
    put(conn, "lake_shore")
    give(conn, "sleeping-draught", 2)
    calm = {"open": False, "costs": False, "why": "nobody minds"}
    teller(conn, FakeTransport(story("The dark liquid runs out of the bottle at last.", die=calm))).play("t1", words)
    assert pack(conn)["sleeping-draught"] == left


def test_a_book_once_missed_is_still_there_to_be_taken(conn):
    put(conn, "library")
    grab = story("You reach for the book on the shelf.", roll={"skill": "Stealth", "difficulty": "easy", "against": None, "reason": "pocketing it unseen",
                                                               "win": "item", "item": "Book of Storms", "source": "found", "duration": "moment", "loss": False})
    transport = FakeTransport(grab, story("Your sleeve catches on the shelf and you let go."), grab)
    master = teller(conn, transport)
    master.play("t1", "I take the book from the shelf and put it under my coat.")
    master.roll("r1", 1)
    master.play("t2", "I take the book from the shelf and put it under my coat after all.")
    assert "take something in a house" in task(transport, 2) and queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll is not None


def test_what_was_won_comes_no_second_time_from_who_stands_by(conn):
    master, transport = brewed(conn)
    master.roll("r1", 20)
    put(conn, "brewing_cellar", weil="brewing_cellar")
    transport.replies[:] = [story("You fill the bottle and cork it well.", [
        {"type": "receive", "giver": "Konstantin Weil", "what": "item", "item": "sleeping draught", "amount": "0", "reason": "brewed"}])]
    result = master.play("t2", "I fill it into a small bottle and put it in my pack.")
    assert pack(conn)["sleeping-draught"] == 1 and not result.corrections
