"""At table (decision 397): places that stay, food that reaches the bag, company that lets go, and the player's own choice at
the Trial. Runs with VALAR_SETTING=academy."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_taking import put
from tests.academy.test_threads import at, setup
from tests.helpers import FakeTransport
from valar import context, queries, said, table

PEOPLE = {"pfaff": "Wendel Pfaff", "brandt": "Matthis Brandt", "kessler": "Ida Kessler", "lorch": "Fenna Lorch"}
CIRCLES = {"w": "Wardstone", "s": "Wellspring"}


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def task(transport, number=-1):
    return transport.requests[number]["body"]["messages"][-1]["content"]


def follows(conn):
    return [row[0] for row in conn.execute("SELECT npc_id FROM npc WHERE follows IS NOT NULL")]


def hall(conn, circle=None, day=1, hour=20, minute=5, **people):
    setup(conn, "storm_hall", at(day, hour, minute))
    conn.execute("UPDATE player SET circle = ?", (circle,))
    conn.commit()


# --- the places ---


def test_the_places_stay_and_the_players_words_choose_them():
    first = table.seat(None, where="hall", day=1, table=PEOPLE, company=["pfaff"], words="")
    assert first.right == "pfaff" and {first.left, first.across} <= set(PEOPLE)
    again = table.seat(first, where="hall", day=1, table=dict(reversed(PEOPLE.items())), company=[], words="I eat.")
    assert again == first
    beside = table.seat(first, where="hall", day=1, table=PEOPLE, company=[], words="I sit across from Matthis.")
    assert beside.across == "brandt" and beside.right == "pfaff"
    gone = table.seat(first, where="hall", day=1, table=PEOPLE, company=[], words="", off=["pfaff"])
    assert "pfaff" not in (gone.left, gone.right, gone.across) and gone.apart == ("pfaff",)
    back = table.seat(gone, where="hall", day=1, table=PEOPLE, company=[], words="I sit down next to Wendel.")
    assert "pfaff" in (back.left, back.right) and back.apart == ()
    assert table.read(back.stored()) == back
    assert table.seat(first, where="hall", day=2, table={}, company=[], words="") == table.Seats("hall", 2)


@pytest.mark.parametrize("words, off", [
    ("I say: “Wendel, can you give me some space?”", ["pfaff"]), ("Leave me alone!", ["pfaff"]), ("I say: “Go away, Ida.”", ["kessler"]),
    ("I go away from the table.", []), ("I give Wendel some bread.", []), ("I want to eat alone.", ["pfaff"]),
])
def test_who_is_asked_to_keep_away(words, off):
    assert table.told_off(words, PEOPLE, ["pfaff"]) == off


def test_before_the_trial_the_first_years_share_a_table_and_afterwards_the_circles_do(conn):
    hall(conn)
    transport = FakeTransport(story("You eat, and the bread goes round once more."), story("You eat on while the talk goes round."), story("The bench is warm, and there is bread left."), story("There is gravy on it, and half a potato."))
    master = teller(conn, transport)
    master.play("t1", "I eat some bread.")
    first = next(line for line in task(transport).splitlines() if "sits at table" in line)
    assert "share a table until the Trial" in first and "Henrike Vossberg on" not in first
    master.play("t2", "I eat on.")
    assert next(line for line in task(transport).splitlines() if "sits at table" in line) == first  # nobody has changed places
    conn.execute("UPDATE player SET circle = 'wardstone'")
    conn.commit()
    master.play("t3", "I go back to my seat.")
    line = next(line for line in task(transport).splitlines() if "sits at table" in line)
    places = line.split("They keep")[0]
    assert "Wendel Pfaff" in places and "Matthis Brandt" in places and "Rosamund Eck (Ironwind)" in line and "Rosamund" not in places
    assert "The Trial has put" in line and "into Wardstone as well" in line
    master.play("t4", "I look at my plate.")
    assert "into Wardstone as well" not in task(transport)


def test_the_places_end_when_the_character_walks_away(conn):
    hall(conn, "wardstone", day=3, hour=12)
    transport = FakeTransport(story("You eat, and the bread goes round once more."), story("You go up the stair to the library."), story("The shelves are quiet at this hour."))
    master = teller(conn, transport)
    master.play("t1", "I sit down and eat.")
    assert conn.execute("SELECT count(*) FROM table_seats").fetchone()[0] == 1
    master.play("t2", "I go to the library.")
    master.play("t3", "I read a while.")
    assert conn.execute("SELECT count(*) FROM table_seats").fetchone()[0] == 0 and "sits at table" not in task(transport)


def test_the_player_sits_down_wherever_they_like(conn):
    hall(conn, "wardstone", day=3, hour=12)
    transport = FakeTransport(*[story("The bench creaks, and somebody passes the bread along.")] * 5)
    master = teller(conn, transport)

    def places(number, words):
        master.play(f"t{number}", words)
        return next((line for line in task(transport).splitlines() if "sits at table" in line), "").split("They keep")[0]

    assert "Ida Kessler" in (first := places(1, "I sit down next to Ida Kessler.")) and "Wendel" not in first and "Matthis" not in first
    assert places(2, "I eat my bread.") == first
    assert places(3, "I sit down next to Rector Raabe.") == "" == places(4, "I eat my bread.")
    assert "Wendel Pfaff" in places(5, "I go back to my seat.")


# --- who comes along ---


def test_whoever_is_asked_for_space_comes_along_no_longer(conn):
    hall(conn, "wardstone", hour=21)
    conn.execute("UPDATE npc SET follows = ? WHERE npc_id = 'pfaff'", (PLAYER,))
    conn.commit()
    transport = FakeTransport(story("Wendel moves down the bench.", [{"type": "joins", "who": "Wendel Pfaff"}]))
    teller(conn, transport).play("t1", "I say: “Wendel, can you give me some space?”")
    assert follows(conn) == [] and "Wendel Pfaff was asked for space and sits further off" in task(transport)


@pytest.mark.parametrize("between, along", [("I look at the gate.", []), ("I say: “Wendel, I am sorry. Come with me.”", ["pfaff"])])
def test_whoever_is_sent_off_is_still_there_until_the_character_walks_on(conn, between, along):
    setup(conn, "sturmfels", at(1, 19, 10))
    conn.execute("UPDATE npc SET location_id = 'sturmfels', follows = ? WHERE npc_id = 'pfaff'", (PLAYER,))
    conn.commit()
    transport = FakeTransport(story("Wendel stops where he is and looks at his boots."), story("The gate is shut, and a lamp burns over it."),
                              story("You walk into the hall under the banners."))
    master = teller(conn, transport)
    master.play("t1", "I say: “Wendel, stop following me.”")
    assert conn.execute("SELECT location_id FROM npc WHERE npc_id = 'pfaff'").fetchone()[0] == "sturmfels"
    master.play("t2", between)
    master.play("t3", "I go to the Storm Hall.")
    assert status(conn).location_id == "storm_hall" and follows(conn) == along


def test_who_came_along_to_where_their_own_day_has_them_is_there_for_that(conn):
    setup(conn, "storm_hall", at(1, 19, 58))
    conn.execute("UPDATE npc SET follows = ? WHERE npc_id = 'pfaff'", (PLAYER,))
    conn.commit()
    teller(conn, FakeTransport(story("The hall fills until the benches creak."))).play("t1", "I eat a piece of bread.")
    assert status(conn).clock.time >= "20:00" and follows(conn) == []


def test_who_skips_supper_with_the_character_stays_along(conn):
    setup(conn, "lake_shore", at(3, 18, 28))
    conn.execute("UPDATE npc SET location_id = 'lake_shore', follows = ? WHERE npc_id = 'pfaff'", (PLAYER,))
    conn.commit()
    teller(conn, FakeTransport(story("The water is grey, and Wendel shivers."))).play("t1", "I sit and look at the water.")
    assert status(conn).clock.time >= "18:30" and follows(conn) == ["pfaff"]


# --- food for later ---


@pytest.mark.parametrize("told, got", [
    ("You slip a heel of bread and a twist of honey drops into the bag under the bench, and the salt-pot stays.", ["heel of bread", "twist of honey drops"]),
    ("You wrap two sausages in a napkin and slip them into your pocket.", ["sausages"]), ("You pocket an apple and a silver spoon.", ["apple"]),
    ("Lene slips a roll into her bag.", []), ("[[Ida]]“You put bread in your pocket?” she asks.", []),
])
def test_the_food_the_story_puts_into_the_bag(told, got):
    assert table.pocketed(told) == got


def test_food_from_the_table_reaches_the_pack_without_a_roll(conn):
    hall(conn)
    transport = FakeTransport(story("You slip a heel of bread and some cheese into your bag."))
    result = teller(conn, transport).play("t1", "I take some food in my bag for later.")
    pack = status(conn).inventory
    assert pack["heel-of-bread"] == 1 and pack["cheese"] == 1 and not result.corrections and status(conn).open_roll is None
    assert "needs no roll" in task(transport) and "from the table" in task(transport)


def test_the_silver_does_not_come_free_with_the_bread(conn):
    hall(conn)
    found = [{"type": "receive", "giver": giver, "what": "item", "item": item, "amount": "0", "reason": "from the table"}
             for giver, item in (("the table", "bread roll"), ("found", "silver salt-pot"))]
    result = teller(conn, FakeTransport(story("A roll goes into the bag, the salt-pot after it.", found))).play("t1", "I put some bread in my bag.")
    pack = status(conn).inventory
    assert pack["bread-roll"] == 1 and not any("salt" in key for key in pack) and result.corrections


def test_looking_what_could_be_pocketed_takes_nothing(conn):
    put(conn, "storm_hall")
    assert not teller(conn, FakeTransport())._takes("I check what I can put in my pocket or bag")
    assert teller(conn, FakeTransport())._takes("I take the spoon in my bag") and not teller(conn, FakeTransport())._takes("I take a walk in my cloak")


# --- the Trial ---


@pytest.mark.parametrize("words, chosen", [
    ("I say: “So I am in Wardstone?”", None), ("I decide for wardstone", "w"), ("I say: “Wardstone.”", "w"), ("I say: “Am I in Wellspring now?”", None),
    ("I try to remember what Circles the school has before I decide", None),
])
def test_a_question_chooses_no_circle(words, chosen):
    assert said.circle_chosen(CIRCLES, words, "“Wardstone,” the Rector says.") == chosen


def test_the_rector_writes_nothing_before_the_player_has_chosen(conn):
    hall(conn, hour=20, minute=20)
    transport = FakeTransport(story(
        "The light settles into a pale haze around your fingers. [[Rector Mechthild Raabe]]“Wardstone,” the Rector says, and writes it in her book. Lene sits up.",
        [{"type": "note", "kind": "fact", "text": "The Rector wrote Wardstone.", "subject": "Trial", "source": None}]),
        story("[[Rector Mechthild Raabe]]“That is yours to say.”", [{"type": "circle", "name": "Wardstone"}]), story("She writes it down and nods to you."))
    master = teller(conn, transport)
    first = master.play("t1", "I wait for what the glass shows me.")
    assert "Wardstone" not in first.narration and "Lene sits up" in first.narration and "The Rector writes nothing yet" in task(transport)
    assert "no Circle yet, the Trial will say" in "".join(m["content"] for m in transport.requests[-1]["body"]["messages"])
    assert not queries.facts(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    master.play("t2", "I say: “So I am in Wardstone?”")
    assert status(conn).circle is None
    master.play("t3", "I decide for Wardstone.")
    assert status(conn).circle == "Wardstone"


# --- the keepsake and the character's own words ---


def test_the_keepsake_is_on_them_and_can_be_given_away(conn):
    hall(conn, "wardstone", day=3, hour=12)
    conn.execute("UPDATE player SET keepsake = 'Little dagger of glass'")
    conn.commit()
    transport = FakeTransport(story("You lay it in Wendel's hand.", [{"type": "hand_over", "item": "little dagger", "quantity": 1, "to": "Wendel Pfaff"}]))
    result = teller(conn, transport).play("t1", "I give Wendel my little dagger of glass.")
    assert "on them their keepsake, Little dagger of glass" in task(transport)
    assert status(conn).keepsake == "" and not result.corrections


def test_no_speech_is_put_into_the_players_mouth(conn):
    setup(conn, "library", at(3, 16))
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'pfaff'")
    conn.commit()
    roll = {"skill": "Persuasion", "difficulty": "average", "against": "Wendel Pfaff", "reason": "win him over", "duration": "moment", "win": "nothing",
            "item": None, "source": None, "loss": False}
    transport = FakeTransport(story("You turn to him and move a little closer.", [], roll=roll, die={"open": True, "costs": True, "why": "he may turn away"}), story("He nods and makes room for you."))
    master = teller(conn, transport)
    master.play("t1", "I try to win Wendel Pfaff over.")
    master.roll("t2", 18)
    assert "never as a speech in quotation marks" in task(transport)


def test_before_the_trial_nobody_has_a_circle(conn):
    hall(conn)
    seen = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="I look at Ida Kessler.").render()
    assert "no Circle yet, the Trial will say Farsight" in seen
    conn.execute("UPDATE player SET circle = 'wardstone'")
    seen = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="I look at Ida Kessler.").render()
    assert "no Circle yet" not in seen and "Farsight" in seen
