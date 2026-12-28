"""Journeys are told; the code gives the distances and checks the told time against the map (decisions 376 and 378). Runs with VALAR_SETTING=academy."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport, chat
from valar import context, queries, rules, travel
from valar.changes import MoveTo
from valar.content import CONTENT


NIGHT = chat(json.dumps({"talk": [], "states": [], "summons": []}))  # days went by: the world went on (295)


def state(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def stand(conn, place, money=2000):
    conn.execute("UPDATE campaign SET game_minutes = ?", (2 * 24 * 60 - 8 * 60,))  # day 3, 10:00
    conn.execute("UPDATE player SET location_id = ?, circle = 'farsight', money_pennies = ?", (place, money))


def fair(conn, monkeypatch, name="Clear"):
    from valar import resolve
    day = rules.Weather(name, travel=1.0 if name == "Clear" else 1.5, checks=0 if name == "Clear" else -2)
    monkeypatch.setattr(resolve, "_weather_today", lambda *a: day)


def test_the_days_of_a_long_way_fit_its_length():
    km = 234
    foot, horse, coach = (travel.plan(CONTENT, "kesselhaven", "reichenfurt", way) for way in ("foot", "horse", "coach"))
    assert abs(foot.metres / 1000 - km) < 5
    assert (foot.days, horse.days, coach.days) == (8, 5, 3)
    assert foot.minutes // (24 * 60) in (7, 8)


def test_a_short_way_is_walked_at_walking_pace_without_a_night():
    way = travel.plan(CONTENT, "kesselhaven", "sturmhagen")
    assert way.camps == 0 and 4 < way.metres / 1000 / (way.minutes / 60) < 5.5


def test_wheels_need_a_road_and_walkers_do_not():
    assert travel.plan(CONTENT, "erststein", "silberjoch", "coach") is None
    assert travel.plan(CONTENT, "erststein", "silberjoch") is not None


@pytest.mark.parametrize("told, minutes", [
    ("three days", 2 * 1440 + 480), ("two hours", 120), ("half a day", 180), ("a week", 6 * 1440 + 480), ("40 minutes", 40),
    (None, None), ("a day", 480)])
def test_a_told_time_is_read_as_people_say_it(told, minutes):
    assert MoveTo(to="x", takes=told).takes == minutes


def test_a_told_time_stands_unless_the_distance_forbids_it():
    way = travel.plan(CONTENT, "kesselhaven", "reichenfurt")  # eight days on foot
    assert travel.settled(way, None) == way.minutes and travel.settled(way, 9 * 1440) == 9 * 1440
    assert travel.settled(way, 120) == round(way.minutes * travel.QUICKEST)
    assert travel.settled(way, 300 * 1440) == round(way.minutes * travel.SLOWEST)


@pytest.mark.parametrize("words, way", [
    ("I ride to Hohenbrück.", "horse"), ("I take the mail coach to Reichenfurt.", "coach"), ("I fly to Kesselhaven.", "broom"),
    ("I ride in a farmer's cart, on the wagon to Sturmhagen.", "cart"), ("I walk to Kesselhaven.", "foot"),
    ("I board the ship to Grauwerder.", "ship"), ("I ride on my broom.", "broom"), ("I go into the inn.", "foot")])
def test_how_the_words_travel(words, way):
    assert travel.said(words) == way


def test_the_story_says_how_long_the_journey_took(conn, monkeypatch):
    fair(conn, monkeypatch)
    stand(conn, "kesselhaven")
    day = state(conn).clock.day
    ride = {"type": "move", "to": "Reichenfurt", "by": "mail coach", "takes": "five days"}
    result = teller(conn, FakeTransport(story("Snow holds the coach at the second post for two days.", [ride]), NIGHT, NIGHT)).play(
        "t1", "I take the mail coach to Reichenfurt.")
    assert state(conn).location_id == "reichenfurt" and state(conn).clock.day - day in (4, 5) and not result.corrections


def test_a_time_the_map_forbids_is_corrected_and_said(conn, monkeypatch):
    fair(conn, monkeypatch)
    stand(conn, "kesselhaven")
    day = state(conn).clock.day
    walk = {"type": "move", "to": "Reichenfurt", "takes": "two hours"}
    result = teller(conn, FakeTransport(story("Soon the walls of the city rise before you.", [walk]), NIGHT, NIGHT)).play("t1", "I walk to Reichenfurt.")
    assert state(conn).location_id == "reichenfurt" and state(conn).clock.day - day >= 3
    assert any("Reichenfurt is 2" in line and "km away" in line for line in result.corrections)


def test_nothing_forbids_a_way_of_travelling(conn, monkeypatch):  # the storyteller tells whose horse it is
    fair(conn, monkeypatch)
    stand(conn, "kesselhaven")
    ride = {"type": "move", "to": "Sturmhagen", "by": "horse"}
    teller(conn, FakeTransport(story("The innkeeper lends you his mare.", [ride]))).play("t1", "I ride to Sturmhagen.")
    assert state(conn).location_id == "sturmhagen"


def test_what_the_world_knows_of_travelling_wakes_with_the_word(conn):
    stand(conn, "kesselhaven")
    def told(words):
        return context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input=words).render()
    assert "changes horses at its posts" in told("When does the mail coach leave?")
    assert "changes horses at its posts" not in told("I order a beer.")


def test_flying_in_a_storm_is_a_matter_for_the_die(conn, monkeypatch):
    fair(conn, monkeypatch, "Storm")
    stand(conn, "kesselhaven")
    roll = {"skill": "Broom Flying", "difficulty": "hard", "reason": "keeping the broom in the wind"}
    transport = FakeTransport(story("The wind takes hold of the broom.", roll=roll))
    teller(conn, transport).play("t1", "I fly to Sturmfels.")
    assert "flying in this weather" in transport.requests[0]["body"]["messages"][-1]["content"]
    assert state(conn).open_roll is not None and state(conn).location_id == "kesselhaven"  # not landed before the die fell


def test_the_storyteller_is_told_distances_and_the_position(conn):
    stand(conn, "kesselhaven")
    text = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER).render()
    assert "Position on the map" in text and "2000, -1500" in text
    assert "A day's travel: on foot or by cart 30 km" in text and "km" in text.split("Further afield")[1]


def test_a_far_way_is_worked_out_by_the_code(conn):
    stand(conn, "kesselhaven")
    transport = FakeTransport(story("You ask around for the way."))
    teller(conn, transport).play("t1", "I travel to Reichenfurt.")
    task = transport.requests[0]["body"]["messages"][-1]["content"]
    assert "The way to Reichenfurt" in task and "8 days" in task and "by mail coach 3 days" in task and "Dangers of the way:" in task


def test_a_map_of_thousands_of_places_stays_quick():
    import time
    from valar.content import LocationDef, Route
    n = 70
    places = {f"p{x}_{y}": LocationDef(location_id=f"p{x}_{y}", name=f"P {x} {y}", description="A farm.", x=x * 9000, y=y * 9000) for x in range(n) for y in range(n)}
    routes = tuple(Route(a=f"p{x}_{y}", b=f"p{x + dx}_{y + dy}") for x in range(n) for y in range(n) for dx, dy in ((1, 0), (0, 1))
                   if x + dx < n and y + dy < n)
    big = CONTENT.model_copy(update={"locations": CONTENT.locations | places, "routes": CONTENT.routes + routes})
    started = time.perf_counter()
    assert big.path_minutes("p0_0", "p69_69") and all(big.path_minutes("p0_0", key) is not None for key in places)
    assert time.perf_counter() - started < 1.5
    assert CONTENT.path_minutes("sturmfels", "p0_0") is None  # the copy keeps its ways to itself


def test_a_long_day_on_horseback_needs_no_night():
    way = travel.plan(CONTENT, "kesselhaven", "hohenbrueck", "horse")  # 51 km
    assert way.days == 1 and travel.settled(way, 7 * 60) == 7 * 60 and travel.settled(way, 1920) == 1920


@pytest.mark.parametrize("words, told, to, ends", [  # decision 396
    ("I try a loop around the Storm Tower.", "You kick off and steer out over the lake.", "Shingle Shore", "library"),
    ("I mount the broom and rise above the court.", "You step out of the library into the court and swing a leg over the broom.", "Gate Court", "sturmfels"),
    ("I mount the broom and rise above the court.", "The broom trembles between your knees and rises a hand's breadth.", "Gate Court", "library"),
])
def test_on_a_broom_the_die_falls_before_anybody_is_elsewhere(conn, monkeypatch, words, told, to, ends):
    fair(conn, monkeypatch)
    stand(conn, "library")
    roll = {"skill": "Broom Flying", "difficulty": "average", "reason": "keeping the broom steady"}
    transport = FakeTransport(story(told, [{"type": "move", "to": to}], roll=roll))
    teller(conn, transport).play("t1", words)
    assert state(conn).open_roll is not None and state(conn).location_id == ends
