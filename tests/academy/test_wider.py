"""The wider Valar: the big map, travel, the law, nights away (decision 298)."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_edges import seen
import io

from tests.helpers import FakeTransport
from valar import cli, night, webview
from valar.content import CONTENT
from valar.models import CloseNight, Move, Sentence
from valar.apply import apply_effects
from valar.resolve import MAX_FINE, Accepted, AwaitingRoll, Rejected, resolve


def at(conn, location_id, money=None):
    conn.execute("UPDATE player SET location_id = ?", (location_id,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall'")
    if money is not None:
        conn.execute("UPDATE player SET money_pennies = ?", (money,))


def money(conn):
    return conn.execute("SELECT money_pennies FROM player").fetchone()[0]


def judge(conn, action):
    return resolve(conn, campaign_id=CAMPAIGN, player_id=PLAYER, action=action, content=CONTENT)


def code(result):
    return result.code if isinstance(result, Rejected) else None


def test_the_big_map_reaches_the_crystal_country_by_the_ferry_and_the_road():
    assert CONTENT.fare("sturmfels", "sturmhagen") == 2
    assert 4 * 60 < CONTENT.path_minutes("sturmfels", "sturmhagen") < 6 * 60
    assert CONTENT.fare("rabenforst", "sturmfels") == 0  # the way round the ferry, through the forest
    assert CONTENT.law_at("sturmhagen_alehouse").cell == "sturmhagen_tower" and CONTENT.law_at("lindenheim") is None
    assert not CONTENT.away("library") and CONTENT.away("lake_shore") and CONTENT.away("kesselhaven_watch")


def test_the_ferry_costs_its_fare_and_without_it_the_way_is_shut(conn):
    at(conn, "ferry_landing", money=5)
    result = judge(conn, Move(destination_id="kesselhaven"))
    assert isinstance(result, Accepted) and any(e.type == "pay_money" and e.pennies == 2 for e in result.effects)
    at(conn, "ferry_landing", money=1)
    assert code(judge(conn, Move(destination_id="kesselhaven"))) == "no_fare"


def test_the_storyteller_sees_the_ways_the_law_and_what_lies_further_afield(conn):
    at(conn, "kesselhaven")
    text = seen(conn)
    assert "Ferry Landing (25 min, 2 Pfennig; the lake in a storm)" in text
    assert "Law here: the Kesselhaven watch" in text and "Away from the college" in text
    assert "Further afield (on foot, by the roads): " in text and "Hohenbrück (" in text


def test_a_fine_is_paid_and_what_cannot_be_paid_is_sat_out_in_the_cell(conn):
    at(conn, "kesselhaven", money=30)
    result = judge(conn, Sentence(penalty="fine", pennies=50, reason="a honey cake stolen"))
    assert isinstance(result, Accepted) and [e.type for e in result.effects[:4]] == [
        "pay_money", "add_deed", "advance_time", "enter_location"]
    assert result.effects[0].pennies == 30 and result.effects[2].minutes == 2 * 24 * 60
    assert result.effects[3].location_id == "kesselhaven_watch" and "could not be paid" in result.effects[1].text
    apply_effects(conn, CAMPAIGN, PLAYER, result.effects[:2])
    assert code(judge(conn, Sentence(penalty="fine", pennies=10**5, reason="x"))) == "sentenced_already"


def test_the_law_has_bounds_and_holds_only_where_a_watch_keeps_it(conn):
    at(conn, "sturmhagen", money=10**6)
    result = judge(conn, Sentence(penalty="fine", pennies=10**5, reason="brawling"))
    assert result.effects[0].pennies == MAX_FINE
    at(conn, "lindenheim")
    assert code(judge(conn, Sentence(penalty="stocks", hours=4, reason="theft"))) == "no_law"


def test_the_stocks_pass_the_hours_in_public(conn):
    at(conn, "hohenbrueck")
    conn.execute("UPDATE npc SET location_id = 'hohenbrueck' WHERE npc_id = 'pfaff'")
    result = judge(conn, Sentence(penalty="stocks", hours=40, reason="cutting a purse"))
    deed = next(e for e in result.effects if e.type == "add_deed")
    assert "stocks for 12 hours" in deed.text and deed.witnesses == ("pfaff",)
    assert not any(e.type == "enter_location" for e in result.effects)


def test_the_storyteller_sentences_through_a_change(conn):
    at(conn, "kesselhaven", money=50)
    teller(conn, FakeTransport(story("The sergeant takes your coins and writes in his book.", [
        {"type": "sentence", "penalty": "fine", "amount": "2 Groschen", "reason": "stealing a cake"}]))).play("t1", "I pay.")
    assert money(conn) == 30


def test_the_patrol_walks_the_college_not_the_towns(conn):
    at(conn, "kesselhaven", money=50)
    conn.execute("UPDATE player SET circle = 'ironwind'")
    conn.execute("UPDATE campaign SET game_minutes = 5 * 60")  # 23:00 on day 1
    result = judge(conn, Move(destination_id="kesselhaven_watch"))
    assert isinstance(result, Accepted) and not isinstance(result, AwaitingRoll)
    conn.execute("UPDATE player SET location_id = 'library'")
    assert isinstance(judge(conn, Move(destination_id="storm_hall")), AwaitingRoll)  # in the college it does


def test_a_night_away_is_noticed_once_and_counts_again_after_coming_back(conn):
    conn.execute("UPDATE player SET circle = 'ironwind'")
    at(conn, "sturmhagen")
    persons = night.people(conn, CAMPAIGN, PLAYER, CONTENT)
    away, keep = night.absence(conn, CAMPAIGN, PLAYER, CONTENT, persons)
    assert away.place == "Sturmhagen" and persons[away.noticer].name == "Konrad Asmus" and keep is True
    text = night.messages([], persons, CONTENT, away=away)[1]["content"]
    assert "bed is empty" in text and "Konrad Asmus" in text
    apply_effects(conn, CAMPAIGN, PLAYER, judge(conn, CloseNight(upto_deed=0, away=True)).effects)
    assert night.absence(conn, CAMPAIGN, PLAYER, CONTENT, persons) == (None, None)
    at(conn, "library")
    assert night.absence(conn, CAMPAIGN, PLAYER, CONTENT, persons) == (None, False)


def _maps(conn):
    """Each painted map with its places, and which one is open."""
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT)
    sheets = webview.render_map(session, True).split('<details class="karten-blatt" name="karte"')[1:]
    return [sheet.split("</details>")[0] for sheet in sheets], [n for n, sheet in enumerate(sheets) if sheet.startswith(" open")]


def test_the_painted_maps_open_where_the_character_is(conn):  # decision 345
    at(conn, "library")
    (castle, lake, land), open_ = _maps(conn)
    assert open_ == [0] and '<g class="karte-hier"><title>Library' in castle and "/karten/burg.webp?v=" in castle
    assert "Sturmfels (Library)" in lake and "Sturmfels (Library)" in land  # further out: the college, with the room
    assert 'data-eingabe="I go to the Storm Hall."' in castle and "Ferry Landing" not in castle
    at(conn, "kesselhaven_inn")
    (castle, lake, land), open_ = _maps(conn)
    assert open_ == [1] and "karte-hier" not in castle and "Kesselhaven (Drowned Bell)" in lake
    assert "Lindenheim, about " in land  # the way there, over several roads
    at(conn, "sturmhagen")
    assert _maps(conn)[1] == [2]


def test_a_secret_place_is_on_the_map_once_the_way_to_it_was_seen(conn):  # decision 345
    at(conn, "ferry_landing")
    castle = _maps(conn)[0][0]
    assert "Sealed Stacks" not in castle and "Old Wing" not in castle and "Library" in castle
    at(conn, "library")
    assert "Sealed Stacks" in _maps(conn)[0][0]


def test_every_written_place_has_a_photograph_and_every_map_its_picture():  # decision 345
    assert [key for key in CONTENT.locations if not (webview.PHOTO_DIR / f"{key}.webp").is_file()] == []
    assert [m.npc_id for m in CONTENT.cast if webview.portrait(m.npc_id) is None] == []
    assert [m.picture for m in CONTENT.maps if not (webview.MAP_DIR / f"{m.picture}.webp").is_file()] == []
    for film in webview.FILM_DIR.glob("*.mp4"):
        assert film.stem in CONTENT.locations and film.stat().st_size < 200_000
    assert 'data-film="/film/ferry_landing.mp4?v=' in webview.place_image("ferry_landing", "x", "kapitel-bild", moving=True)
    assert "data-film" not in webview.place_image("ferry_landing", "x", "ort-bild")

def test_hours_as_they_are_said_and_too_many_changes_keep_the_ones_that_count():
    from valar.changes import MAX_CHANGES, SentenceChange, _first_changes
    hours = [SentenceChange.model_validate({"type": "sentence", "penalty": "cell", "hours": said, "reason": "x"}).hours
             for said in ("two days", "4 hours", None, "a night", 6)]
    assert hours == [48, 4, 0, 12, 6]
    many = [{"type": "note", "text": str(i)} for i in range(MAX_CHANGES + 1)] + [{"type": "sentence"}]
    kept = _first_changes(many)
    assert len(kept) == MAX_CHANGES and kept[-1] == {"type": "sentence"} and kept[0] == many[0]


def test_a_long_secret_or_story_is_cut_not_failed():
    from valar.gm import SECRET
    from valar.own_story import ADAPTER
    assert len(SECRET.validate_python({"secret": "x" * 300}).secret) == 200
    written = ADAPTER.validate_python({"title": "t", "title_note": "n", "truth": "y" * 900, "traces": ["a", "b"],
                                       "stakes": "s" * 20})
    assert len(written.truth) == 700


def test_a_crowded_night_is_cut_not_failed():
    talk = [{"teller": "a", "to": "b", "says": "c"}] * 16
    assert len(night.ADAPTER.validate_python({"talk": talk, "states": [{"who": "a", "now": "b"}] * 11}).talk) == 8


def test_an_own_content_file_from_before_gets_the_painted_maps():  # decision 345
    import yaml

    from valar import setting
    shipped = yaml.safe_load(setting.builtin_data("content.yaml", "academy"))
    own = {key: value for key, value in shipped.items() if key != "maps"}
    own["locations"] = {key: place for key, place in own["locations"].items() if key != "hohenbrueck"}
    maps = setting.with_maps(own, shipped)["maps"]
    assert len(maps) == 3 and "hohenbrueck" not in maps[2]["spots"] and "lindenheim" in maps[2]["spots"]
    assert setting.with_maps({**own, "maps": []}, shipped)["maps"] == []  # whoever wants none has none
