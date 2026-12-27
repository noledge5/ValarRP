"""What the story tells and what the game keeps stay the same thing (decision 341)."""

import pytest

from tests.academy.test_academy import CAMPAIGN, SURE, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_night import night_reply
from tests.academy.test_places_said import status
from tests.academy.test_ways import DAY, at
from tests.helpers import FakeTransport
from valar import speech


def purse(conn):
    return conn.execute("SELECT money_pennies FROM player WHERE campaign_id = ?", (CAMPAIGN,)).fetchone()[0]


def asked(transport):
    return transport.requests[0]["body"]["messages"][-1]["content"]


ROLL = {"skill": "Athletics", "difficulty": "average", "against": "Casimir von Dornhagen", "duration": "moment",
        "reason": "stabbing Casimir with the knife", "win": "nothing", "item": None, "source": None, "worth": 0, "loss": True}


@pytest.mark.parametrize("words, reason, costs", [
    ("I draw my knife and stab Casimir.", "stabbing Casimir with the knife", False),
    ("I overtake Casimir on the stairs.", "being faster than he is", False),
    ("I bet Casimir three Groschen that I am faster.", "winning the bet", True)])
def test_a_failure_costs_coins_only_where_coins_are_in_play(conn, words, reason, costs):
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    game = teller(conn, FakeTransport(story("You make your move, he sees you.", roll=ROLL | {"reason": reason}), story("You fail, and he laughs quietly.")))
    before = purse(conn)
    game.play("t1", words)
    game.roll("t2", 2)
    assert (purse(conn) < before) is costs


@pytest.mark.parametrize("words", ["I take the ferry to Kesselhaven.", "I travel to Sturmhagen."])
def test_without_the_fare_the_story_knows_it(conn, words):
    at(conn, "library", DAY)
    conn.execute("UPDATE player SET money_pennies = 0 WHERE campaign_id = ?", (CAMPAIGN,))
    transport = FakeTransport(story("The ferryman holds out his hand, and you have nothing."))
    result = teller(conn, transport).play("t1", words)
    assert "do not arrive" in asked(transport) and "set out for" not in asked(transport)
    assert not result.corrections and status(conn).location_id == "library"


def test_with_the_fare_nothing_changes(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("The ferry docks, and you step off."))
    teller(conn, transport).play("t1", "I take the ferry to Kesselhaven.")
    assert "do not arrive" not in asked(transport) and status(conn).location_id == "kesselhaven"


@pytest.mark.parametrize("moves", [[], [{"type": "move", "to": "Kesselhaven Watch House", "new_place": "a bed", "near": "watch house"}]])
def test_away_from_the_college_they_sleep_where_they_are(conn, moves):
    at(conn, "kesselhaven", 28 * 60)
    before = purse(conn)
    transport = FakeTransport(story("You lie down and fall asleep.", [*moves, {"type": "sleep"}]), night_reply())
    teller(conn, transport).play("t1", "I go to sleep.")
    assert status(conn).location_id.startswith("kesselhaven") and purse(conn) == before and status(conn).clock.day == 3
    assert "away from the college" in asked(transport)


def test_waiting_until_midnight(conn):
    at(conn, "library", 21 * 60)
    teller(conn, FakeTransport(story("The hours pass slowly and quietly."))).play("t1", "I wait until midnight.")
    assert status(conn).clock.time in ("23:59", "00:04")  # the turn itself takes minutes


def test_waiting_until_midnight_somewhere_else_goes_there_first(conn):
    at(conn, "blackpine_wood", 21 * 60)
    result = teller(conn, FakeTransport(story("You wait on the stones by the water.", [
        {"type": "move", "to": "Shingle Shore"}, {"type": "time", "passes": "until", "at": "00:00"}]))).play(
        "t1", "I wait until midnight at the Shingle Shore.")
    assert status(conn).location_id == "lake_shore" and status(conn).clock.time == "23:59" and not result.corrections


def test_the_place_under_near_is_the_new_one(conn):
    at(conn, "kesselhaven", DAY)
    teller(conn, FakeTransport(story("Laughter comes through the door of the Bell, and you step inside.", [
        {"type": "move", "to": "Kesselhaven Watch House", "near": "The Bell Inn", "new_place": "A long counter."}]))).play(
        "t1", "I order a beer.")
    place = conn.execute("SELECT name, parent_id FROM grown_place WHERE campaign_id = ?", (CAMPAIGN,)).fetchone()
    assert place["name"] == "The Bell Inn" and status(conn).location_id not in ("kesselhaven", "kesselhaven_watch")


def test_a_move_nobody_tells_of_does_not_happen(conn):
    at(conn, "storm_hall", DAY)
    move = {"type": "move", "to": "Gate Court", "near": "Sturmhalle", "new_place": "a stain on the stone floor"}
    teller(conn, FakeTransport(story("All talk falls silent.", [move]))).play("t1", "I hit the table.")
    assert status(conn).location_id == "storm_hall"
    teller(conn, FakeTransport(story("You step out into the Gate Court.", [move]))).play("t2", "I have had enough of this.")
    assert status(conn).location_id == "sturmfels"


def test_waiting_elsewhere_when_the_reply_forgets_it(conn):
    at(conn, "blackpine_wood", 21 * 60)
    teller(conn, FakeTransport(story("You wait on the stones by the water."))).play("t1", "I wait until midnight at the Shingle Shore.")
    assert status(conn).location_id == "lake_shore" and status(conn).clock.time == "23:59"


def test_what_the_player_pays_is_paid_once(conn):
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    transport = FakeTransport(
        story("The innkeeper wipes his hands. [[the innkeeper]]“A room is two Groschen. In advance.”"),
        story("He pockets the coins and hands you the key."),
        story("He shakes his head, that is long settled."))
    game = teller(conn, transport)
    game.play("t1", "I rent a room for the night.")
    assert purse(conn) == before and "Money: the character has" in asked(transport)
    game.play("t2", "I pay for the room.")
    assert purse(conn) == before - 20
    game.play("t3", "I pay for the room.")
    assert purse(conn) == before - 20


def test_what_is_too_dear_is_not_paid(conn):
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    result = teller(conn, FakeTransport(story("[[the innkeeper]]“That makes three Gulden, my friend.” He waits."))).play(
        "t1", "I pay the bill.")
    assert purse(conn) == before and not result.corrections


def test_a_room_at_the_inn_is_at_the_inn(conn):
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    teller(conn, FakeTransport(story("The stairs creak; upstairs is the chamber with a narrow bed.", [
        {"type": "move", "to": "Bedchamber at the Bell", "near": "Bell", "new_place": "A bed and a window to the harbour."},
        {"type": "pay", "amount": "2 Groschen", "to": "the landlady", "reason": "for one night"}]))).play("t1", "I rent a room.")
    assert status(conn).location_id.startswith("grown-") and purse(conn) == before - 20


def test_the_fare_is_paid_once_whatever_the_story_names(conn):
    at(conn, "library", DAY)
    before = purse(conn)
    teller(conn, FakeTransport(story("The ferryman takes the coins and pushes off.", [
        {"type": "move", "to": "Kesselhaven"},
        {"type": "pay", "amount": "2 Groschen", "to": "the ferryman", "reason": "passage to Kesselhaven"}]))).play(
        "t1", "I take the ferry to Kesselhaven.")
    assert status(conn).location_id == "kesselhaven" and purse(conn) == before - 2


def test_the_seller_asks_back_and_a_no_buys_nothing(conn):  # decision 342
    at(conn, "kesselhaven_inn", DAY)
    before = purse(conn)
    transport = FakeTransport(story("She reaches for a mug. [[Rieke Harms]]“Three Pfennig. Light or dark?”"),
                              story("She shrugs and puts the mug away."),
                              story("She reaches for the mug again. [[Rieke Harms]]“Three Pfennig, same as before.”"),
                              story("The mug stands before you, foam runs over the rim."))
    game = teller(conn, transport)
    game.play("t1", "I order a beer.")
    said = asked(transport)
    assert "names the price or asks back" in said and "a mug of beer 3 Pfennig" in said and purse(conn) == before
    game.play("t2", "“No, that is too expensive for me.”")
    assert purse(conn) == before
    game.play("t3", "I order a beer after all.")
    game.play("t4", "“Dark. Yes, bring it here.”")
    assert "agree to the price" in transport.requests[-1]["body"]["messages"][-1]["content"] and purse(conn) == before - 3


def test_a_price_named_the_turn_before_keeps_its_coin(conn):  # decision 342
    at(conn, "kesselhaven_inn", DAY)
    before = purse(conn)
    game = teller(conn, FakeTransport(
        story("She looks you over. [[Rieke Harms]]“Three Groschen a night.”"),
        story("She pockets the coins and nods at the stairs.", [{"type": "pay", "amount": 3, "to": "Rieke Harms", "reason": "room"}])))
    game.play("t1", "I rent a room.")
    game.play("t2", "I pay for the room.")
    assert purse(conn) == before - 30


def test_the_inn_and_its_keeper(conn):  # decision 342
    at(conn, "library", DAY)
    transport = FakeTransport(story("Inside it smells of smoke and wet nets."))
    teller(conn, transport).play("t1", "I take the ferry to Kesselhaven and go into the Drowned Bell.")
    assert status(conn).location_id == "kesselhaven_inn" and "Rieke Harms" in asked(transport)


def test_who_was_written_later_joins_an_older_save(conn):  # decision 342
    from valar import apply
    from valar.content import CONTENT
    conn.execute("PRAGMA foreign_keys = OFF")
    for table in [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]:
        if any(column[1] == "npc_id" for column in conn.execute(f"PRAGMA table_info({table})")):
            conn.execute(f"DELETE FROM {table} WHERE npc_id = 'harms'")
    conn.commit()
    apply.add_cast(conn, CONTENT)
    apply.add_cast(conn, CONTENT)
    assert conn.execute("SELECT location_id FROM npc WHERE npc_id = 'harms'").fetchall()[0][0] == "kesselhaven_inn"


def test_a_drink_costs_what_was_said_the_turn_before(conn):  # decision 342
    at(conn, "kesselhaven_inn", DAY)
    before = purse(conn)
    game = teller(conn, FakeTransport(
        story("She wipes the wood. [[Rieke Harms]]“Three Pfennig.”"),
        story("She pushes the cup over to you.", [{"type": "buy", "item": "beer", "quantity": 1, "amount": 3, "seller": "Rieke Harms"}])))
    game.play("t1", "I order a beer.")
    game.play("t2", "“Yes, I'll take it.”")
    assert purse(conn) == before - 3


def test_the_innkeeper_is_paid_from_the_room_upstairs(conn):  # decision 342
    at(conn, "kesselhaven_inn", DAY)
    before = purse(conn)
    game = teller(conn, FakeTransport(
        story("[[Rieke Harms]]“Three Groschen, with breakfast.” Upstairs stands a narrow bed.", [
            {"type": "move", "to": "Inn Room", "near": "Drowned Bell", "new_place": "A narrow bed."}]),
        story("She pockets the coins and leaves.", [{"type": "pay", "amount": "3 Groschen", "to": "Rieke Harms", "reason": "room"}])))
    game.play("t1", "I rent a room.")
    assert status(conn).location_id.startswith("grown-")
    assert not game.play("t2", "I pay for the room.").corrections and purse(conn) == before - 30


def test_the_price_is_known_when_a_seller_forgot_to_name_it(conn):  # measured: four Pfennig for a beer (342)
    at(conn, "kesselhaven_inn", DAY)
    transport = FakeTransport(story("[[Rieke Harms]]“Sit down. One is coming.”"), story("She puts the mug down."))
    game = teller(conn, transport)
    game.play("t1", "I order a beer.")
    game.play("t2", "“Dark, please. Yes, I'll take it.”")
    assert "a mug of beer 3 Pfennig" in transport.requests[-1]["body"]["messages"][-1]["content"]


def test_a_condition_copied_from_the_state_is_kept_once(conn):  # measured: one broken leg was kept twice (343)
    at(conn, "library", DAY)
    hurt = {"type": "condition", "who": "the character", "kind": "injury", "text": "broken leg", "serious": True,
            "hours": 48, "by_character": True}
    game = teller(conn, FakeTransport(story("You hit the stone floor hard.", [hurt], die=SURE),
                                      story("You can hardly get up again.", [hurt | {"text": "broken leg (serious)"}])))
    game.play("t1", "I jump off the shelf.")
    game.play("t2", "I stand up.")
    assert conn.execute("SELECT count(*) FROM body_condition").fetchone()[0] == 1
