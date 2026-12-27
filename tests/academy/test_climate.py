"""Season, climate and weather by region, and what grows and lives there (decision 362)."""

import io
from types import SimpleNamespace

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, turn  # noqa: F401 (fixture)
from tests.academy.test_taking import put
from tests.academy.test_threads import seen
from valar import cli, climate, places, queries, rules, web, webview
from valar.content import CONTENT
from valar.models import Move, OpenPlace
from valar.wiki import SEASONS, default_wiki

WIKI = default_wiki()
REGIONS = [page for page in WIKI.pages.values() if page.type == "Region"]


def day(conn, number):
    conn.execute("UPDATE campaign SET game_minutes = ?", ((number - 1) * rules.MINUTES_PER_DAY + 6 * 60,))


def things(conn):
    return {t.title for t in queries.look(conn, campaign_id=CAMPAIGN, player_id=PLAYER).things}


@pytest.mark.parametrize("number, name", [
    (1, "early autumn"), (42, "autumn"), (84, "late autumn"), (85, "early winter"), (210, "spring"), (336, "late summer"),
    (337, "early autumn"),
])
def test_the_year_has_four_seasons(number, name):
    assert climate.season_name(CONTENT, number) == name


@pytest.mark.parametrize("region", REGIONS, ids=lambda page: page.page_id)
def test_every_region_has_a_climate_for_every_season(region):
    assert set(region.game.climate) == set(SEASONS)
    assert all(season.weather for season in region.game.climate.values())


def test_the_weather_is_that_of_the_region_and_the_season():
    at = lambda place, number: climate.weather(CONTENT, WIKI, place, 7, number).name  # noqa: E731
    winter = {row.name for row in WIKI.pages["rauhenau"].game.climate["winter"].weather}
    assert {at("sturmhagen", n) for n in range(90, 160)} <= winter
    assert not winter & {at("library", n) for n in range(90, 160)}
    assert at("sturmhagen", 100) == at("sturmhagen", 100)
    assert at("sturmfels", 1) == "Clear, cold autumn sky"  # the first day is calm


def test_the_state_names_season_and_land(conn):
    put(conn, "sturmhagen")
    day(conn, 120)
    text = seen(conn)
    assert "Season: winter. Hard frost and thin stores" in text and "Rauhenau: " in text
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).condition.weather in {
        row.name for row in WIKI.pages["rauhenau"].game.climate["winter"].weather}


def test_what_grows_and_lives_here_goes_by_land_and_season(conn):
    put(conn, "schwarzbruch")
    day(conn, 260)  # summer
    assert {"Bogberry", "Bog adder", "Mist light"} <= things(conn) and "Lake pike" not in things(conn)
    day(conn, 120)  # winter
    assert "Bog adder" not in things(conn) and "Mist light" in things(conn)


def test_no_pike_in_the_library(conn):
    put(conn, "library")
    assert not things(conn)
    put(conn, "lake_shore")
    assert "Lake pike" in things(conn)


def test_a_founded_place_has_climate_and_beasts_of_its_land(conn):
    put(conn, "sturmhagen")
    assert turn(conn, "g1", OpenPlace(name="Eibenau", description="A hamlet in the old woods.", minutes=120)).status == "accepted"
    conn.execute("UPDATE player SET location_id = (SELECT location_id FROM grown_place)")
    assert "Red deer" in things(conn) and "Glass boar" not in {
        t.title for t in queries.look(conn, campaign_id=CAMPAIGN, player_id=PLAYER).things if t.frequency == "uncommon"}
    assert "Season: " in seen(conn) and "Rauhenau: " in seen(conn)


@pytest.mark.parametrize("text, land", [
    ("Birkenau A hamlet of charcoal burners.", {"old-forest", "settlement"}), ("Dunnow A village.", {"farmland", "settlement"}),
    ("Harrow Pass A gap in the ridge.", {"high-moor", "mountains"}), ("The burnt mill A mill by a stream.", {"farmland"}),
])
def test_the_land_of_a_founded_place_is_in_its_words(text, land):
    assert set(places.land_of(text)) == land and all(page in WIKI.pages for page in land)


def test_an_animal_named_brings_its_page(conn):
    from valar.context import build_context
    put(conn, "library")
    text = build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="I read about the glass boar.").render()
    assert "shards grown into its hide" in text or "Larger than a pony" in text


def test_every_landscape_has_a_photograph_and_a_founded_place_shows_that_of_its_land():  # decision 363
    lands = {page.page_id for page in WIKI.pages.values() if page.type == "Landschaft"}
    shipped = {path.stem for path in webview.WORLD_DIR.glob("*.webp")}
    unseen = {"sand-desert", "thorn-scrub", "rainforest", "river-delta", "grass-steppe"}  # none that would not mislead (382)
    assert {webview.LAND_STANDS_IN.get(land, land) for land in lands - unseen} <= shipped <= set(WIKI.pages) - unseen
    shown = webview.place_image("g_birkenau", "Birkenau", "ort-bild", land=("old-forest", "settlement"))
    assert "/welt/old-forest.webp" in shown and "/welt/old-forest.webp" in web.STATIC
    assert "/welt/settlement.webp" in webview.place_image("g_x", "Dunnow", "ort-bild", land=("farmland", "settlement"))
    assert webview.place_image("g_x", "Cellar", "ort-bild") == ""


def test_a_beast_the_story_names_is_shown_once():
    session, shown = SimpleNamespace(wiki=None), set()
    assert "/welt/glass-boar.webp" in webview.named_images(session, "Out of the pines breaks a glass boar.", shown)
    assert webview.named_images(session, "The glass boar turns.", shown) == ""
    assert webview.named_images(session, "A brown hare sits up.", shown) == ""  # no photograph
    assert webview.named_images(session, None, shown) == ""


# --- The great places of the realm (decision 364) ---

GREAT = {"erststein": 3, "silberjoch": 4, "meerwacht": 5, "reichenfurt": 4, "altenglas": 5}


def test_the_great_places_can_be_reached_in_days():
    for place, days in GREAT.items():
        start = "hohenbrueck" if place == "reichenfurt" else "moorstetten" if place == "altenglas" else "kesselhaven"
        assert days - 1 < CONTENT.path_minutes(start, place) / 600 <= days + .5, place
        assert WIKI.surroundings(CONTENT, place).regions and WIKI.pages[place].game.landscapes


def test_the_realm_moves_with_the_seasons_of_the_first_year(conn):
    assert set(CONTENT.realm) == set(SEASONS)
    assert "The realm this autumn" in seen(conn)
    day(conn, 120)
    assert "Hunger in Rauhenau" in seen(conn) and "Diet meets" not in seen(conn)
    day(conn, 336 + 120)
    assert "Hunger in Rauhenau" not in seen(conn)


def test_a_journey_to_the_coast_and_its_weather(conn):
    put(conn, "sturmhagen")
    day(conn, 120)
    result = turn(conn, "m1", Move(destination_id="meerwacht"))
    assert result.status == "accepted" and result.effects
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.day >= 124
    text = seen(conn)
    assert "The Salt Coast: " in text and "Law here: the League's harbour watch" in text and "Grey seal" in things(conn)
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).condition.weather in {
        row.name for row in WIKI.pages["salt-coast"].game.climate["winter"].weather}


def test_far_places_are_named_in_days(conn):
    put(conn, "sturmhagen")
    assert "Reichenfurt (7 days" in seen(conn)


def test_off_the_painted_maps_the_region_is_drawn(conn):
    def page(place):
        put(conn, place)
        return webview.render_map(cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN), True)

    far = page("meerwacht")
    assert "Around Meerwacht" in far and "Grauwerder" in far and " days" in far
    assert far.count('class="karte-hier') == 1  # only on the drawn one, not on the paintings
    assert "Around" not in page("sturmhagen") and "Around" not in page("library")
