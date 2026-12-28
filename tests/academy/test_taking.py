"""What the first look at the engine room's page of turns turned up (decision 348)."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import queries


def put(conn, place, **people):
    conn.execute("UPDATE player SET location_id = ? WHERE campaign_id = ? AND player_id = ?", (place, CAMPAIGN, PLAYER))
    for npc_id, where in people.items():
        conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = ?", (where, npc_id))


@pytest.mark.parametrize("said, takes", [
    ("I take the oldest book from the shelf and slip it into my coat.", True), ("I pick up the coin.", True),
    ("I pocket the candle.", True), ("I take the crystal with me.", True), ("I take the glass from the table.", True),
    ("I take Fenna along.", False), ("I take the ferry to Kesselhaven.", False), ("I take a seat.", False),
    ("I put the letter from home back into my pocket.", False), ("I stand up.", False), ("I take the cake, here are the coins.", False),
    ("I buy the book and put it in my bag.", False), ("I raise my hand and stand up.", False), ("I do not give up.", False),
    ("I haul crates until evening and take my wages from the foreman.", False), ("I take the pay from the foreman.", False),
    ("I take his wages from the table.", True), ("I take my wages and grab a knife from the bar.", True),
])
def test_taking_a_thing_that_lies_there(conn, said, takes):
    put(conn, "storm_hall", lorch="storm_hall")
    assert teller(conn, FakeTransport())._takes(said) is takes


def test_in_a_house_the_die_decides_about_taking(conn):
    put(conn, "library")
    transport = FakeTransport(story("You take the book and push it under your coat.", [
        {"type": "receive", "giver": "found", "what": "item", "item": "Book of Storms", "amount": "0", "reason": "taken"}],
        roll={"skill": "Stealth", "difficulty": "easy", "against": None, "reason": "pocketing it unseen", "win": "item",
              "item": "Book of Storms", "source": "found", "duration": "moment", "loss": False}))
    result = teller(conn, transport).play("t1", "I take the book from the shelf and put it under my coat.")
    assert "take something in a house" in json.dumps(transport.requests[-1]["body"]["messages"])
    status = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert status.open_roll is not None and "book-of-storms" not in status.inventory and result.narration


def test_a_trifle_outdoors_is_simply_picked_up(conn):
    put(conn, "lake_shore")
    stone = {"type": "receive", "giver": "found", "what": "item", "item": "Smooth Pebble", "amount": "0", "reason": "picked up"}
    result = teller(conn, FakeTransport(story("You pick up the pebble and slip it into your coat.", [stone]))).play(
        "t1", "I pick up a smooth pebble from the shore and pocket it.")
    pack = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).inventory
    assert pack["smooth-pebble"] == 1 and not result.corrections


def test_nobody_agrees_to_meet_who_is_not_there(conn):
    put(conn, "kesselhaven", lorch="library", harms="kesselhaven")
    meeting = {"type": "appointment", "who": "Fenna Lorch", "place": "Shingle Shore", "day": "tomorrow", "at": "18:00", "what": "meeting"}
    result = teller(conn, FakeTransport(story("Fenna is nowhere to be seen.", [meeting]))).play(
        "t1", "I arrange to meet Fenna tomorrow at 18:00 at the Shingle Shore.")
    assert conn.execute("SELECT count(*) FROM appointment WHERE npc_id = 'lorch'").fetchone()[0] == 0
    assert any("Fenna Lorch" in line for line in result.corrections)
    put(conn, "library", lorch="library")
    teller(conn, FakeTransport(story("Fenna nods without looking up and smiles.", [meeting]))).play(
        "t2", "I arrange to meet Fenna tomorrow at 18:00 at the Shingle Shore.")
    assert conn.execute("SELECT count(*) FROM appointment WHERE npc_id = 'lorch'").fetchone()[0] == 1


@pytest.mark.parametrize("said, who", [
    ("Magister Weil, what do you know about the Wardens?", "weil"), ("Good evening, Lene!", "achterberg"), ("Fenna Lorch? Is that you?", "lorch"),
    ("I saw Weil yesterday.", None), ("Yes, gladly.", None), ("Casimir, come here.", None),
])
def test_who_is_called_by_name_as_the_words_begin(conn, said, who):
    put(conn, "sealed_stacks", weil="library", achterberg="library", lorch="storm_hall", dornhagen="sealed_stacks")
    called = teller(conn, FakeTransport())._called(f"I say: “{said}”")
    name = conn.execute("SELECT name FROM npc WHERE npc_id = ?", (who,)).fetchone()[0] if who else None
    assert (called[0] if called else None) == name


def test_who_is_only_called_to_does_not_answer_from_next_door(conn):
    put(conn, "sealed_stacks", weil="library")
    transport = FakeTransport(story("Your voice dies away between the shelves, nobody answers."))
    teller(conn, transport).play("t1", "I say: “Magister Weil, what do you know about the Wardens?”")
    assert "Konstantin Weil is not here now" in json.dumps(transport.requests[-1]["body"]["messages"])
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).location_id == "sealed_stacks"


def test_a_forgotten_trifle_is_in_the_pack_all_the_same(conn):
    put(conn, "lake_shore")
    teller(conn, FakeTransport(story("You pick up the smooth pebble and slip it into your coat."))).play(
        "t1", "I pick up a smooth pebble from the shore and pocket it.")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).inventory["smooth-pebble"] == 1
