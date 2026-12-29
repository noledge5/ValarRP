"""The continent sleeps in the data; a town wakes when it is named (decisions 369 and 382). Runs with VALAR_SETTING=academy."""

import io
import math
import time

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_travel import NIGHT, fair, stand, state
from tests.helpers import FakeTransport
from valar import cli, climate, context, continent, places, queries, travel, webview
from valar.content import CONTENT
from valar.models import OpenPlace, WakePlaces
from valar.turns import submit_turn
from valar.wiki import default_wiki

EARTH = continent.of(CONTENT)
VELM, ORU = "site-velm", "site-oru"
HARBOUR = CONTENT.locations["kesselhaven"].point


def grown(conn):
    return places.grown(conn, CAMPAIGN, CONTENT)


def act(conn, request_id, action):
    revision = conn.execute("SELECT revision FROM campaign").fetchone()[0]
    return submit_turn(conn, campaign_id=CAMPAIGN, player_id=PLAYER, request_id=request_id, expected_revision=revision, action=action, content=grown(conn))


def asleep(conn):
    return not [key for key in grown(conn).locations if key.startswith(continent.PREFIX)]


def told(transport, n=-1):
    return transport.requests[n]["body"]["messages"][-1]["content"]


# --- The data ---

def test_the_continent_is_whole():
    pages = default_wiki().pages
    regions = {key for key, page in pages.items() if page.type == "Region"}
    realms = {key: page.game.realm for key, page in pages.items() if page.game.realm is not None}
    lands = {key for key, page in pages.items() if page.type == "Landschaft"}
    assert len(EARTH.sites) > 900 and len({site.name for site in EARTH.sites.values() if site.kind != "inn"}) == sum(
        site.kind != "inn" for site in EARTH.sites.values())
    for site in EARTH.sites.values():
        assert site.region in regions and site.land in lands and (not site.realm or site.realm in realms), site
        ground = EARTH.at(site.x, site.y)
        assert ground is not None and ground.land, site
    for key, realm in realms.items():
        assert realm.seat in CONTENT.locations or EARTH.seat(key) is not None, key
        assert realm.age >= 18


def test_every_region_has_a_climate_and_every_town_a_way_to_the_school():
    pages = default_wiki().pages
    assert all(pages[site.region].game.climate for site in EARTH.sites.values())
    tree = EARTH._tree(CONTENT, "kesselhaven", "foot")
    assert not [key for key in EARTH.sites if key not in tree]


def test_no_town_has_the_name_of_a_written_place_or_person():
    taken = {place.name.casefold() for place in CONTENT.locations.values()} | {part.casefold() for member in CONTENT.cast for part in member.name.split()}
    assert not taken & {site.name.casefold() for site in EARTH.sites.values()}


def test_a_point_gives_its_land_and_its_ruler():
    velm = EARTH.sites[VELM]
    ground = EARTH.at(velm.x, velm.y)
    assert (ground.region, ground.realm) == (velm.region, velm.realm)
    assert EARTH.at(10**9, 0) is None


# --- Names ---

@pytest.mark.parametrize("text, found", [
    ("I travel to Velm.", [VELM]), ("i want to see velm and then oru", [VELM, ORU]), ("The velvet curtain", []), ("Velmer glass", []),
    ("I walk to the market.", []), ("Is there an inn?", [])])
def test_a_town_is_heard_by_its_name(text, found):
    assert EARTH.named(text, near=HARBOUR) == found


def test_in_a_story_a_name_counts_as_it_is_written():
    assert EARTH.named("the velm of old", exact=True) == [] and EARTH.named("the road to Velm", exact=True) == [VELM]


def test_an_inn_with_a_common_sign_is_the_near_one():
    inn = next(site for site in EARTH.sites.values() if site.kind == "inn" and site.name.startswith("The ") and " at " not in site.name)
    assert inn.site_id in EARTH.named(f"We stop at {inn.name}.", near=(inn.x, inn.y))
    assert inn.site_id not in EARTH.named(f"We stop at {inn.name}.", near=(inn.x + 400_000, inn.y))


# --- Waking ---

def test_the_continent_sleeps_until_somebody_names_a_town(conn):
    stand(conn, "kesselhaven")
    teller(conn, FakeTransport(story("Gulls stand on the wind over the grey water."))).play("t1", "I look at the lake.")
    assert asleep(conn)
    teller(conn, FakeTransport(story("Nobody here has been there."))).play("t2", "I ask the ferryman about Velm.")
    content = grown(conn)
    place = content.locations[VELM]
    assert (place.x, place.y) == (EARTH.sites[VELM].x, EARTH.sites[VELM].y) and place.region == "inner-sea" and place.kind == "city"
    assert content.path_minutes("kesselhaven", VELM) and state(conn).location_id == "kesselhaven"


def test_a_town_the_story_names_wakes_too(conn):
    stand(conn, "kesselhaven")
    teller(conn, FakeTransport(story("The glass comes from Velm, the old man says."))).play("t1", "I ask where the lamp is from.")
    assert VELM in grown(conn).locations


def test_waking_twice_and_waking_nonsense_changes_nothing(conn):
    assert act(conn, "a", WakePlaces(places=(VELM,))).status == "accepted"
    assert act(conn, "b", WakePlaces(places=(VELM,))).status == "rejected"
    assert act(conn, "c", WakePlaces(places=("site-nowhere", "kesselhaven"))).status == "rejected"
    assert sum(key == VELM for key in grown(conn).locations) == 1


def test_a_hundred_waking_towns_stay_quick():
    awake = {key: EARTH.place(key) for key in list(EARTH.sites)[:100]}
    content = CONTENT.model_copy(update={"locations": CONTENT.locations | awake})
    EARTH.woken(content)
    started = time.perf_counter()
    EARTH.woken(content)
    assert time.perf_counter() - started < 1.0


# --- Roads ---

def test_the_way_to_a_far_town_leads_over_real_roads(conn):
    act(conn, "a", WakePlaces(places=(VELM,)))
    content = grown(conn)
    foot, coach = travel.plan(content, "kesselhaven", VELM, "foot"), travel.plan(content, "kesselhaven", VELM, "coach")
    crow = math.dist(HARBOUR, content.locations[VELM].point)
    assert crow < foot.metres < 1.8 * crow and coach.days < foot.days
    names, regions = EARTH.along(content, "kesselhaven", travel.road(content, "kesselhaven", VELM)[1])
    assert "eastwall" in regions and regions[-1] == "inner-sea" and 1 <= len(names) <= continent.ON_THE_WAY
    assert [far for _, far in names] == sorted(far for _, far in names)


def test_a_ship_sails_where_there_is_water_and_an_island_needs_one(conn):
    act(conn, "a", WakePlaces(places=(VELM, ORU)))
    content = grown(conn)
    assert travel.plan(content, "kesselhaven", ORU, "ship").way == "ship"
    assert "ship" in travel.compare(content, "kesselhaven", ORU)
    assert travel.plan(content, "kesselhaven", ORU, "ship").days < travel.plan(content, "kesselhaven", ORU, "foot").days


def test_a_way_through_a_waking_town_is_no_way_of_its_own(conn):
    act(conn, "a", WakePlaces(places=(VELM,)))
    far = travel.plan(grown(conn), "kesselhaven", VELM).metres
    between = [key for key, _ in ((site.site_id, 0) for site in EARTH.sites.values() if site.name == "Hochbruck")]
    act(conn, "b", WakePlaces(places=tuple(between)))
    content = grown(conn)
    assert abs(travel.plan(content, "kesselhaven", VELM).metres - far) < 0.02 * far
    assert content.route_between("kesselhaven", VELM) is None or between[0] not in [key for key, _ in content.route_between("kesselhaven", VELM).through]
    assert len({key for key, _ in content.exits(VELM)}) == len(content.exits(VELM))


# --- Travelling ---

def test_the_storyteller_hears_the_way_what_lies_along_it_and_whose_town_it_is(conn):
    stand(conn, "kesselhaven")
    transport = FakeTransport(story("You ask an old carter for the way to it."))
    teller(conn, transport).play("t1", "I travel to Velm.")
    task = told(transport)
    assert "The way to Velm, from the map" in task and "Velm is the seat of the Republic of Velm" in task
    assert "with the distance from here:" in task and "the Eastwall" in task and "The Republic of Velm:" in task


@pytest.mark.parametrize("text, region", [("I set out for the Southlands.", "southlands"), ("I travel to the Red Waste.", "red-waste")])
def test_setting_out_for_a_land_leads_to_its_first_town(conn, text, region):
    stand(conn, "kesselhaven")
    transport = FakeTransport(story("You pack your bag and ask for the road south."))
    teller(conn, transport).play("t1", text)
    woken = [key for key in grown(conn).locations if key in EARTH.sites]
    assert len(woken) == 1 and EARTH.sites[woken[0]].region == region
    assert f"{EARTH.sites[woken[0]].name} is the first town in" in told(transport)


def test_only_talk_of_a_land_wakes_no_town_but_tells_of_the_land(conn):
    stand(conn, "kesselhaven")
    transport = FakeTransport(story("He shrugs and spits over the rail into the lake."))
    teller(conn, transport).play("t1", "What do people say about the Red Waste?")
    assert asleep(conn) and "The Red Waste: " in told(transport) and "The way to" not in told(transport)


def test_the_character_arrives_and_the_state_is_that_of_the_far_town(conn, monkeypatch):
    stand(conn, "kesselhaven", 200_000)
    fair(conn, monkeypatch)
    arrival = story("Eighteen days later you stand in Velm. The bells ring.", changes=[{"type": "move", "to": "Velm", "by": "horse", "takes": "17 days"}])
    result = teller(conn, FakeTransport(arrival, NIGHT)).play("t1", "I travel to Velm on horseback.")
    assert result.error is None and state(conn).location_id == VELM and state(conn).clock.day in (19, 20, 21)
    transport = FakeTransport(story("You look around the square."), NIGHT)
    teller(conn, transport).play("t2", "I look around.")
    task = told(transport, 0).split("# Player input")[0]
    assert "Ruled by: The Republic of Velm" in task and "Law here: the Velm watch" in task and "The Inner Sea:" in task
    assert "Round about, as the crow flies:" in task and "How names sound here:" in task
    assert "Supper" not in task and "Dornwacht" not in task  # the bells and the neighbours of the college are far


def test_at_the_college_nothing_of_the_continent_stands_in_the_state(conn):
    stand(conn, "library")
    transport = FakeTransport(story("Dust lies on the upper shelves of the library."))
    teller(conn, transport).play("t1", "I look at the shelves.")
    assert "Round about, as the crow flies:" not in told(transport) and "How names sound" not in told(transport)


# --- Places grown out there ---

def test_a_place_founded_far_away_lies_in_its_region_and_never_in_the_sea(conn):
    act(conn, "a", WakePlaces(places=(ORU,)))
    conn.execute("UPDATE player SET location_id = ?", (ORU,))
    for n, direction in enumerate(("north", "east", "south", "west")):
        result = act(conn, f"f{n}", OpenPlace(name=f"Reed Hut {n}", description="A hut on stilts.", near=ORU, minutes=600, direction=direction))
        assert result.status == "accepted", result
    content = grown(conn)
    huts = [place for place in content.locations.values() if place.name.startswith("Reed Hut")]
    assert len(huts) == 4 and all(EARTH.at(hut.x, hut.y).land for hut in huts) and all(hut.region for hut in huts)


def test_a_place_told_with_the_name_of_a_town_is_that_town(conn):
    stand(conn, "kesselhaven")
    result = act(conn, "a", OpenPlace(name="Hochbruck", description="A town by a high bridge.", near="kesselhaven", minutes=600, direction="east"))
    assert result.status == "accepted" and "site-hochbruck" in grown(conn).locations


def test_the_weather_is_that_of_the_land(conn):
    act(conn, "a", WakePlaces(places=(VELM,)))
    today = climate.weather(grown(conn), default_wiki(), VELM, 1, 3)
    at_home = climate.weather(grown(conn), default_wiki(), "kesselhaven", 1, 3)
    names = {row.name for season in default_wiki().pages["inner-sea"].game.climate.values() for row in season.weather}
    assert today.name in names and at_home.name


def test_the_map_page_opens_far_away(conn):
    act(conn, "a", WakePlaces(places=(VELM,)))
    conn.execute("UPDATE player SET location_id = ?", (VELM,))
    page = webview.render_map(cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN), True)
    assert "Velm" in page and "nan" not in page


def test_a_setting_without_a_continent_has_none():
    few = CONTENT.model_copy(update={"locations": {"kesselhaven": CONTENT.locations["kesselhaven"]}})
    assert continent.of(few) is None


def test_no_region_word_too_common_wakes_a_land():
    world = default_wiki()
    assert context.mentioned(world, "I walk along the coast to the lake.", lands=True) == []
    assert [page.page_id for page in context.mentioned(world, "Pepper from the Southlands", lands=True)] == ["southlands"]
    assert "southlands" not in [page.page_id for page in context.mentioned(world, "Pepper from the Southlands")]


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_far_away_the_page_knows_the_towns_round_about_and_no_bells(conn):
    act(conn, "a", WakePlaces(places=(VELM,)))
    stand(conn, VELM)
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN)
    page = webview.render_map(session, True)
    assert "Corova" in page and "I go to Corova." in page and "weg-road" in page
    assert not session.status().expected
    stand(conn, "library")
    assert session.status().expected and "Corova" not in webview.render_map(session, True)


@pytest.mark.parametrize("told, arrived", [  # each as a free small model told it
    ("You lead a brown mare out of the stable and turn her head to the south.", False),
    ("The ferryman watches as you lead your horse onto the vessel. “Eighteen days to Velm, if the weather holds,” he says, and you leave the college behind.", False),
    ("The mail coach rumbles for fifteen days through the towns. You step down at the station near the harbour, stiff-legged.", True),
    ("The road takes eighteen days through the Weald. Beyond the last hills stands Velm, white over the water.", True),
    ("Eighteen days later you ride into Velm.", True)])
def test_a_journey_told_only_as_a_start_gets_the_arrival(conn, monkeypatch, told, arrived):
    stand(conn, "kesselhaven", 200_000)
    fair(conn, monkeypatch)
    move = {"type": "move", "to": "Velm", "by": "horse", "takes": "18 days"}
    narration = teller(conn, FakeTransport(story(told, changes=[move]), NIGHT)).play("t1", "I travel to Velm on horseback.").narration
    assert (narration == told) if arrived else narration.endswith("days you reach Velm.")


def test_a_town_is_not_woken_beside_a_place_of_the_same_name(conn):
    """An older game whose story made a Velm of its own keeps that one."""
    stand(conn, "kesselhaven")
    own = CONTENT.model_copy(update={"locations": CONTENT.locations | {"g_velm": EARTH.place(VELM).model_copy(update={"location_id": "g_velm"})}})
    assert EARTH.asleep((VELM, ORU), own) == [ORU]
