"""The world grows with the character's journeys (decision 361): places out in the world, ways, storylines, nights on
the road. The written places and how they connect, locks and the college stay as written."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, clock, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_taking import put
from tests.academy.test_threads import seen
from tests.helpers import FakeTransport
from valar import changes, places, queries
from valar.content import CONTENT
from valar.models import KeepStory, Move, OpenPlace

HAMLET = {"type": "new_place", "name": "Birkenau", "text": "A hamlet of charcoal burners in the birches.",
          "near": "Sturmhagen", "away": "three hours", "direction": "west"}


def world(conn):
    return places.grown(conn, CAMPAIGN, CONTENT)


def here(conn):
    return conn.execute("SELECT location_id FROM player").fetchone()[0]


@pytest.mark.parametrize("said, minutes", [
    ("two hours", 120), ("half a day", 180), ("3 days' walk", 1080), ("40 km", 480), ("20 minutes", 20), (3, 180), ("half an hour", 30),
    ("an hour and a half", 90), ("a week", 2520), (None, None), ("none", None), ("0", None),
])
def test_how_far_as_people_say_it(said, minutes):
    assert changes.MoveTo(to="x", away=said).away == minutes


def test_a_village_somebody_names_lies_there_from_now_on(conn):
    put(conn, "sturmhagen_alehouse")
    teller(conn, FakeTransport(story("The burner says he is from Birkenau, three hours west.", [HAMLET]))).play(
        "t1", "I ask the man where he comes from.")
    content = world(conn)
    [key] = [k for k, l in content.locations.items() if l.founded]
    village, town = content.locations[key], content.locations["sturmhagen"]
    assert village.name == "Birkenau" and village.x < town.x and village.y == town.y
    assert content.path_minutes("sturmhagen_alehouse", key) == 182 and content.away(key)  # off the town, not off its inn
    start = clock(conn)
    fake = FakeTransport(story("In the evening light you come to the first huts between the birches.",
                               [{"type": "move", "to": "Birkenau"}]))
    result = teller(conn, fake).play("t2", "I walk to Birkenau.")
    assert "Birkenau" in str(fake.requests[0]["body"]) and not result.corrections and here(conn) == key
    assert clock(conn).game_minutes - start.game_minutes >= 182
    assert "Birkenau: A hamlet of charcoal burners in the birches." in seen(conn)


def test_a_place_found_on_the_way_and_one_beyond_it(conn):
    put(conn, "wolfsrode")
    teller(conn, FakeTransport(story("After an hour you stand before a burnt mill.", [
        {"type": "move", "to": "The burnt mill", "new_place": "A mill with a charred roof by a stream.", "near": None,
         "away": "an hour", "direction": "south"}]))).play("t1", "I follow the stream south and see what is there.")
    mill = here(conn)
    assert world(conn).locations[mill].founded
    # small places grow off it, and further ones lie beyond it
    assert turn(conn, "g1", OpenPlace(name="Mill cellar", description="Wet stone.")).status == "accepted"
    assert turn(conn, "g2", OpenPlace(name="Harrow Pass", description="A pass.", minutes=2 * 480, direction="south")).status == "accepted"
    content = world(conn)
    cellar = next(l for l in content.locations.values() if l.name == "Mill cellar")
    beyond = next(l for l in content.locations.values() if l.name == "Harrow Pass")
    assert cellar.parent_id == mill and beyond.founded and beyond.y < content.locations[mill].y
    assert content.path_minutes("wolfsrode", beyond.location_id) == 60 + 960


def test_the_written_places_stay_as_they_are(conn):
    put(conn, "sturmhagen")
    # no second Hohenbrueck, and no new short way between two written places
    assert turn(conn, "g1", OpenPlace(name="Lindenheim", description="x", minutes=10)).reject_code == "place_known"
    assert turn(conn, "g2", OpenPlace(name="Rabenforst", description="x", minutes=10)).reject_code == "place_known"
    assert not conn.execute("SELECT 1 FROM grown_way").fetchone()


def test_no_way_out_of_the_college_but_the_written_ones(conn):
    put(conn, "library")
    assert turn(conn, "g1", OpenPlace(name="Tarnwick", description="A town.", minutes=300)).status == "accepted"
    content = world(conn)
    [town] = [k for k, l in content.locations.items() if l.founded]
    assert content.route_between("kesselhaven", town) and not content.route_between("sturmfels", town)
    assert content.fare("library", town) > 0  # the ferry is still between them


def test_a_second_way_to_a_founded_place_is_never_a_short_cut(conn):
    put(conn, "sturmhagen")
    turn(conn, "g1", OpenPlace(name="Birkenau", description="A hamlet.", minutes=180, direction="west"))
    before = world(conn)
    [key] = [k for k, l in before.locations.items() if l.founded]
    assert turn(conn, "g2", OpenPlace(name="Birkenau", description="A hamlet.", near="wolfsrode", minutes=5)).status == "accepted"
    content = world(conn)
    straight = places.least_minutes(content, "wolfsrode", key)
    assert content.route_minutes("wolfsrode", key) == straight > 60
    assert turn(conn, "g3", OpenPlace(name="Birkenau", description="x", near="wolfsrode", minutes=5)).reject_code == "place_known"


def test_a_long_way_has_nights_in_it(conn):
    put(conn, "sturmhagen")
    turn(conn, "g1", OpenPlace(name="Far Salter", description="A port.", minutes=3 * 480, direction="south"))
    [key] = [k for k, l in world(conn).locations.items() if l.founded]
    start = clock(conn).game_minutes
    assert turn(conn, "m1", Move(destination_id=key)).status == "accepted"
    passed = clock(conn).game_minutes - start
    assert passed >= 1440 + 2 * 840  # three days of walking, two nights between them
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).condition.awake_hours <= 10  # they slept on the way


def test_a_storyline_goes_on_and_ends(conn):
    put(conn, "sturmhagen")
    told = {"type": "story", "title": "The missing salt cart", "now": "Jorun Falk's cart never came; he pays who finds it.",
            "place": "Sturmhagen", "over": False}
    teller(conn, FakeTransport(story("A carter rubs his neck and talks of a cart that never came.", [told]))).play("t1", "I listen.")
    assert "The missing salt cart: Jorun Falk's cart never came" in seen(conn)
    teller(conn, FakeTransport(story("The carter laughs and slaps the wheel of his cart.", [
        told | {"now": "The cart is back, the thief in the stocks.", "over": True}]))).play("t2", "I bring him his cart.")
    assert "missing salt cart" not in seen(conn)
    assert conn.execute("SELECT count(*), max(over) FROM storyline").fetchone()[:] == (1, 1)


def test_the_stories_of_this_place_come_first(conn):
    put(conn, "sturmhagen")
    turn(conn, "s0", KeepStory(title="The dry well", now="The well ran dry.", location_id="sturmhagen"))
    for number in range(8):
        turn(conn, f"s{number + 1}", KeepStory(title=f"Feud {number}", now="Two houses quarrel.", location_id="lindenheim"))
    text = seen(conn)
    assert "The dry well" in text and text.count("Two houses quarrel.") == 5


def test_a_founded_place_has_the_region_of_its_land(conn):
    put(conn, "sturmhagen")
    turn(conn, "g1", OpenPlace(name="Birkenau", description="A hamlet.", minutes=180, direction="west"))
    from valar.wiki import default_wiki
    content = world(conn)
    [key] = [k for k, l in content.locations.items() if l.founded]
    around = default_wiki().surroundings(content, key)
    assert around.location is None and around.regions == default_wiki().surroundings(content, "sturmhagen").regions
