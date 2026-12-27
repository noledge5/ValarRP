"""The one map (decisions 375 and 384): what it draws, what it answers for a point, the author's own places. Runs with
VALAR_SETTING=academy."""

import io
import json
import math
import random
import shutil
import subprocess

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_continent import act, grown, stand
from tests.helpers import FakeTransport
from tests.test_web import Browser
from valar import atlas, cli, continent, places, plan, travel, web, webview
from valar.content import CONTENT
from valar.models import WakePlaces
from valar.wiki import default_wiki

EARTH = continent.first()
DRAWN = plan.of_setting()
STATIC = web.STATIC_DIR
RAVEN = "site-own-raven-s-rest"


@pytest.fixture
def data(tmp_path):
    """A data folder for places of the author's own; the world is as made again afterwards."""
    yield tmp_path
    continent.settle([], {})
    places.forget()


def session(conn):
    return cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT)


def lines(answer):
    return dict(answer["lines"])


# --- the ground ---


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to run the page's script")
def test_the_page_draws_the_ground_the_game_reckons_with(tmp_path):
    (tmp_path / "sheet.json").write_bytes(atlas.sheet(CONTENT)[0])
    chance = random.Random(384)
    points = [[chance.randint(-500_000, 950_000), chance.randint(-900_000, 700_000)] for _ in range(500)]
    points += [[chance.randint(-3500, 4500), chance.randint(-6500, 6500)] for _ in range(500)]
    points += [[site.x, site.y] for site in EARTH.sites.values()][::9]
    script = ('const G=require(process.argv[1]),fs=require("fs"),g=new G.Ground(JSON.parse(fs.readFileSync(process.argv[2])));'
              'console.log(JSON.stringify(JSON.parse(fs.readFileSync(0)).map(([x,y])=>g.at(x,y))))')
    done = subprocess.run(["node", "-e", script, str(STATIC / "gelaende.js"), str(tmp_path / "sheet.json")], input=json.dumps(points),
                          capture_output=True, text=True, check=True, timeout=60)
    drawn = json.loads(done.stdout)
    assert [(point, page) for point, page in zip(points, drawn, strict=True) if page != EARTH.lie.at(*point)] == []


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to run the page's script")
def test_the_painted_landscape_lies_on_the_same_ground(tmp_path):  # decision 390
    (tmp_path / "sheet.json").write_bytes(atlas.sheet(CONTENT)[0])
    spots: dict[str, tuple] = {}
    for site in EARTH.sites.values():
        spots.setdefault(EARTH.lie.at(site.x, site.y)["land"], (site.x, site.y))
    script = """
      const G = require(process.argv[1]), fs = require("fs"), g = new G.Ground(JSON.parse(fs.readFileSync(process.argv[2])));
      const N = 24, HALF = 12, told = {};
      const paint = (x, y, more) => Buffer.from(G.paint(g, { x, y, mpp: 40, size: N, dark: false, realms: false, hues: {}, ...more }));
      const light = (b) => b.reduce((sum, n, i) => sum + (i % 4 < 3 ? n : 0), 0);
      for (const [land, [x, y]] of Object.entries(JSON.parse(fs.readFileSync(0)))) {
        const plain = paint(x, y), painted = paint(x, y, { land: true }), beside = paint(x + HALF * 40, y - HALF * 40, { land: true });
        let seam = 0;
        for (let row = HALF; row < N; row++) for (let col = HALF; col < N; col++) for (let c = 0; c < 3; c++)
          seam = Math.max(seam, Math.abs(painted[(row * N + col) * 4 + c] - beside[((row - HALF) * N + col - HALF) * 4 + c]));
        told[land] = { off: plain.equals(paint(x, y, { land: false })), differs: !plain.equals(painted), seam, day: light(painted), night: light(paint(x, y, { land: true, dark: true })) };
      }
      console.log(JSON.stringify(told));"""
    done = subprocess.run(["node", "-e", script, str(STATIC / "gelaende.js"), str(tmp_path / "sheet.json")], input=json.dumps(spots),
                          capture_output=True, text=True, check=True, timeout=60)
    told = json.loads(done.stdout)
    assert len(told) >= 10
    for land, seen in told.items():
        assert seen["off"] and seen["differs"], land
        assert seen["seam"] <= 1, (land, seen["seam"])  # one square goes on where the other ends
        assert seen["night"] < 0.75 * seen["day"], land


def test_every_place_stands_on_dry_land_and_the_same_point_gives_the_same_answer():
    spots = {key: place.point for key, place in CONTENT.locations.items()} | {key: (site.x, site.y) for key, site in EARTH.sites.items()}
    assert [key for key, point in spots.items() if EARTH.lie.at(*point)["water"]] == []
    assert EARTH.lie.at(2000, -1500) == EARTH.lie.at(2000, -1500)
    assert EARTH.lie.at(1500, 0)["water"] == "home" and EARTH.lie.at(-2_000_000, 0) is None


def test_the_ways_round_the_college_keep_to_the_land():
    for route in CONTENT.routes:
        points = CONTENT.route_points(route)
        if route.minutes or max(abs(n) for point in points for n in point) > 7000:
            continue
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            wet = [n for n in range(21) if EARTH.lie.at(ax + (bx - ax) * n / 20, ay + (by - ay) * n / 20)["water"]]
            assert not wet, (route.a, route.b, (ax, ay), (bx, by))


# --- the college ---


def test_every_room_of_the_plan_is_where_its_place_is():
    storeys = {number for number, _, _ in DRAWN.storeys}
    for room in DRAWN.rooms:
        assert set(room.at) <= storeys
        if room.id is not None:
            assert room.holds(*CONTENT.locations[room.id].point), room.id
    inside = {key for key, place in CONTENT.locations.items() if CONTENT.top(key) == "sturmfels" and key in CONTENT.grounds}
    assert inside - {room.id for room in DRAWN.rooms} == set()


def test_rooms_on_one_storey_do_not_overlap():
    for number, *_ in DRAWN.storeys:
        rooms = [room for room in DRAWN.rooms if number in room.at and not room.hall]
        for n, one in enumerate(rooms):
            for other in rooms[n + 1:]:
                for room, rest in ((one, other), (other, one)):
                    x, y = room.round[:2] if room.round else ((room.box[0] + room.box[2]) / 2, (room.box[1] + room.box[3]) / 2)
                    assert not rest.holds(x, y), (number, one.id, other.id)


def test_the_times_come_from_the_distance_and_only_the_ferries_are_set_by_hand():  # decision 375
    assert {frozenset((route.a, route.b)) for route in CONTENT.routes if route.minutes} == {
        frozenset(("ferry_landing", "kesselhaven")), frozenset(("meerwacht", "grauwerder"))}
    foot = CONTENT.path_minutes("ferry_landing", "sturmfels")
    assert foot == 11 and CONTENT.path_minutes("sturmfels", "library") == 1
    assert CONTENT.path_minutes("sturmfels", "storm_tower") > CONTENT.path_minutes("sturmfels", "library")  # the stairs


# --- what the page gets ---


def test_the_sheet_holds_the_whole_continent_and_stays_the_same_file(data):
    raw, mark = atlas.sheet(CONTENT)
    sheet = json.loads(raw)
    assert len(sheet["sites"]) == len(EARTH.sites) and len(raw) < 400_000
    assert sheet["plan"]["name"] == "Sturmfels" and sheet["home"]["water"] == "The Storm Lake"
    assert {row[0] for row in sheet["labels"]["realm"]} == set(EARTH.data["realms"].values())
    atlas.set_place(data, CONTENT, "Raven's Rest", "inn", -2600, 1500)
    assert atlas.sheet(CONTENT) == (raw, mark)  # the browser keeps it; one's own places come with the game


def test_a_secret_place_is_on_the_map_once_the_way_to_it_was_seen(conn):  # decision 345
    def names():
        return {place["name"] for place in webview.map_stand(session(conn))["places"]}

    stand(conn, "ferry_landing")
    assert "Library" in names() and not names() & {"Sealed Stacks", "Old Wing"}
    answer = webview.map_point(session(conn), 0, 0, "sealed_stacks", None, True)
    assert answer["id"] is None and "Sealed" not in json.dumps(answer)
    stand(conn, "library")
    assert "Sealed Stacks" in names()


def test_the_page_carries_the_map_and_works_without_the_script(conn):
    stand(conn, "library")
    page = webview.render_map(session(conn), True, "/spiel/x")
    assert 'data-atlas data-welt="/karte/welt.json?v=' in page and 'data-punkt="/spiel/x/punkt"' in page
    assert "<noscript><svg" in page and "I go to the Gate Court." in page
    here = webview.map_stand(session(conn))["here"]
    assert here == {"id": "library", "x": -47, "y": 407, "storey": 0}


def test_a_corner_that_grew_in_play_lies_beside_its_place():
    library = CONTENT.locations["library"]
    corner = library.model_copy(update={"location_id": "grown-nook", "name": "Nook", "parent_id": "library"})
    world = CONTENT.model_copy(update={"locations": {**CONTENT.locations, "grown-nook": corner}})
    spot = atlas.point_of(world, "grown-nook")
    assert spot == atlas.point_of(world, "grown-nook") and 1 < math.dist(spot, library.point) < 12
    assert atlas.storey_of(world, "grown-nook") == 0


# --- a point ---


def test_a_point_says_what_lies_there():
    book = default_wiki()
    lake = atlas.about(CONTENT, "sturmfels", 1500, 0, wiki=book)
    assert lake["title"] == "The Storm Lake" and lake["water"] and "Height" not in lines(lake) and "words" not in lake
    wood = atlas.about(CONTENT, "sturmfels", -1600, 950, wiki=book)
    assert lines(wood)["Coordinates"] == "1600 m W, 950 m N" and lines(wood)["Land"] == "Old forest" == wood["title"]
    assert lines(wood)["Realm"] == "The Board of Sturmfels" and wood["near"][0]["name"] == "Blackpine Wood"
    assert wood["ways"][0][0] == "on foot" and wood["words"].startswith("I set out for the old forest ")
    far = atlas.about(CONTENT, "sturmfels", 300_000, 440_000, wiki=book)
    assert "days" in far["ways"][0][1] and len(far["near"]) == 3 and far["near"][0]["id"].startswith("site-")
    assert atlas.about(CONTENT, "sturmfels", 5_000_000, 0, wiki=book) is None


def test_a_place_gives_the_time_the_game_will_take(conn):
    velm = atlas.about(CONTENT, "sturmfels", 0, 0, "site-velm")
    world = atlas.with_place(CONTENT, "site-velm")
    assert velm["title"] == "Velm" and velm["ways"][0] == ["on foot", travel.span(travel.plan(world, "sturmfels", "site-velm"))]
    assert "site-velm" not in CONTENT.locations  # asking wakes nobody
    hall = atlas.about(CONTENT, "sturmfels", 0, 0, "storm_hall")
    assert lines(hall)["Storey"] == "Ground floor" and hall["ways"] == [["on foot", "1 min"]] and "near" not in hall
    room = atlas.about(CONTENT, "sturmfels", 0, 470, storey=5)
    assert room["title"] == "Sturmfels" and room["about"] == "Nothing on this storey."
    stand(conn, "sturmfels")
    assert webview.map_point(session(conn), 0, 0, "site-velm", None, True)["go"] == "I go to Velm."
    assert webview.map_point(session(conn), 0, 0, "sturmfels", None, True)["here"]


def test_coordinates_read_alike_near_and_far():
    assert atlas.coordinates(-40, 0) == "40 m W, 0 m N" and atlas.coordinates(6000, -21000) == "6.0 km E, 21.0 km S"


# --- places of the author's own ---


def test_a_place_of_ones_own_lies_there_in_every_game_until_it_is_taken_off(conn, data):
    key = atlas.set_place(data, CONTENT, " Raven's  Rest ", "inn", -2600, 1500, "A lonely inn with a blue door.")
    assert key == RAVEN and atlas.own_places(data)[0]["name"] == "Raven's Rest"
    continent.settle([], {})
    atlas.settle(data, CONTENT)  # as after a restart
    assert key not in grown(conn).locations  # it sleeps like the towns of the continent
    place = [row for row in webview.map_stand(session(conn))["places"] if row["id"] == key][0]
    assert place["own"] and place["kind"] == "inn"
    answer = atlas.about(CONTENT, "sturmfels", 0, 0, key)
    assert answer["own"] and answer["about"] == "A lonely inn with a blue door." and answer["ways"]
    stand(conn, "sturmfels")
    fake = FakeTransport(story("You come to the inn with the blue door.", changes=[{"type": "move", "to": "Raven's Rest"}]))
    teller(conn, fake).play("t1", "I walk to Raven's Rest.")
    assert conn.execute("SELECT location_id FROM player WHERE player_id = ?", (PLAYER,)).fetchone()[0] == key
    assert "blue door" in str(fake.requests[0]["body"])
    assert atlas.remove_place(data, CONTENT, key) and not atlas.remove_place(data, CONTENT, key)
    assert grown(conn).locations[key].name == "Raven's Rest" and session(conn).look().location_id == key  # this game knows it
    assert webview.render_map(session(conn), True, "/x")


@pytest.mark.parametrize("name, kind, x, y, why", [
    ("Velm", "inn", -2600, 1500, "already a place"), ("The velm", "inn", -2600, 1500, "already a place"), ("Library", "inn", -2600, 1500, "already a place"),
    ("Sunk", "inn", 1500, 0, "water"), ("Far Out", "inn", 9_000_000, 0, "off the map"), ("Pantry", "inn", 0, 456, "inside the college"),
    ("<b>x</b>", "inn", -2600, 1500, "A name has"), ("", "inn", -2600, 1500, "A name has"), ("x" * 41, "inn", -2600, 1500, "A name has"),
    ("Hut", "palace", -2600, 1500, "what kind"),
])
def test_what_cannot_stand_there_is_refused_in_words(data, name, kind, x, y, why):
    with pytest.raises(atlas.Refused, match=why):
        atlas.set_place(data, CONTENT, name, kind, x, y)
    assert atlas.own_places(data) == []


def test_a_broken_file_of_own_places_does_no_harm(data):
    atlas.set_place(data, CONTENT, "Hut", "camp", -2600, 1500)
    good = atlas.own_places(data)
    path = data / atlas.FILE
    path.write_text(json.dumps([*good, {"key": "../x", **{k: v for k, v in good[0].items() if k != "key"}}, {"name": 3}, 7]))
    assert atlas.own_places(data) == good
    path.write_text("{ broken")
    assert atlas.own_places(data) == []
    atlas.settle(data, CONTENT)
    assert atlas.about(CONTENT, "sturmfels", -2600, 1500)["id"] is None


# --- the page's requests ---


def test_the_page_asks_and_sets_over_the_web(conn, data):  # the fixture's save is the app's
    app, player = web.App(data, campaign_id=CAMPAIGN), PLAYER
    browser = Browser(app)
    raw, mark = atlas.sheet(CONTENT)
    sheet = browser.get("/karte/welt.json", query=f"v={mark}")
    assert sheet.code == 200 and "max-age" in sheet.headers["Cache-Control"] and browser.get("/karte/welt.json").headers["Cache-Control"] == "no-store"
    point = browser.get(f"/spiel/{player}/punkt", query="x=-2600&y=1500")
    assert point.code == 200 and json.loads(point.text)["title"] == "Old forest"
    assert [browser.get(f"/spiel/{player}/punkt", query=q).code for q in ("", "x=a&y=1", "x=1", "x=99999999&y=0", "x=1&y=1&ort=../../x")] == [400, 400, 400, 404, 200]
    off = browser.get(f"/spiel/{player}/punkt", query="x=99999999&y=0", headers={"HTTP_ACCEPT": "application/json"})
    assert off.code == 404 and json.loads(off.text)["fehler"] == "That is off the map."  # the card shows these words
    form = {"name": "Raven's Rest", "art": "inn", "x": "-2600", "y": "1500", "text": "<script>1</script>"}
    assert browser.post(f"/spiel/{player}/ort", form, headers={"HTTP_ORIGIN": "http://evil.example"}).code == 403
    assert browser.get(f"/spiel/{player}/ort").code == 405
    done = json.loads(browser.post(f"/spiel/{player}/ort", form).text)
    assert done["id"] == RAVEN and RAVEN in {row["id"] for row in done["stand"]["places"]}
    assert "<script>1" not in browser.get(f"/spiel/{player}").text
    again = browser.post(f"/spiel/{player}/ort", form, headers={"HTTP_ACCEPT": "application/json"})
    assert again.code == 400 and "already a place" in json.loads(again.text)["fehler"]
    gone = browser.post(f"/spiel/{player}/ort/weg", {"ort": RAVEN})
    assert gone.code == 200 and browser.post(f"/spiel/{player}/ort/weg", {"ort": "library"}).code == 404
    assert "worker-src 'self'" in point.headers["Content-Security-Policy"]
