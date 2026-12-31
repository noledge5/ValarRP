"""The drifting world (decisions 374 and 386): the realms move by themselves, and what comes of it reaches the game."""

import random
from collections import Counter

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_climate import day
from tests.academy.test_taking import put
from tests.helpers import FakeTransport, AS_BEFORE
from tests.test_web import Browser
from valar import apply, context, db, drift, engine, queries, setting, web
from valar.content import CONTENT
from valar.models import Sleep
from valar.wiki import default_wiki

YEAR = CONTENT.year.days
WAR = {"dornhagen/hohenbrueck-margraviate": 5}


def seen(conn, text="I sit down."):
    return context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input=text).render()


def stand(conn, values=(), on=1):
    """The author's sliders: what is named goes to its value, everything else to a quiet 60."""
    before = drift.load(conn, CAMPAIGN)
    after = drift.World(dict.fromkeys(before.values, 60) | dict(values), dict(before.rulers))
    assert set(after.values) == set(before.values)
    drift.settle(after, on, YEAR, random.Random(1))
    conn.execute("DELETE FROM world_happening")
    conn.commit()
    apply.set_world(conn, CAMPAIGN, drift.effect(before, after))
    return after


def years(seed, count):
    world = drift.first(seed)
    for day in range(2, YEAR * count + 1):
        if drift.moves(day):
            world = drift.step(world, CONTENT, seed, day)
    return world


def test_what_is_written_fits_the_world():
    data, pages = setting.drift(), default_wiki().pages
    realms = {key for key, page in pages.items() if page.game.realm is not None}
    moving = realms - set(data["still"])
    assert set(data["start"]) == moving and set(data["called"]) <= moving and set(data["disputed"]) <= moving
    assert set(data["heirs"]) | set(data["councils"]) == moving and not set(data["heirs"]) & set(data["councils"])
    assert all(18 <= age < 75 and len(name) <= 80 for heirs in data["heirs"].values() for name, age in heirs)
    assert all(pair == "/".join(sorted(pair.split("/"))) and set(pair.split("/")) <= moving for pair in data["between"])
    assert set(data["told"]) == set(drift.WORST) | set(drift.MOMENTS)
    assert len(drift.written().values) == 4 * len(moving) + len([k for k in drift.written().values if "/" in k])


def test_no_two_games_begin_alike_and_one_game_always_goes_the_same_way():
    assert drift.first(1).values != drift.first(2).values
    one, same, other = years(3, 1), years(3, 1), years(4, 1)
    assert one.values == same.values and one.past == same.past and one.values != other.values
    for key, value in drift.first(1).values.items():
        assert abs(value - drift.written().values[key]) <= drift.APART


def test_it_happens_often_enough_and_not_too_often():
    begun = Counter()
    for seed in range(12):
        world = years(seed, 3)
        begun.update(happening.kind for happening in (*world.past, *world.going.values()))
        assert all(0 <= value <= 100 for value in world.values.values())
    a_year = {kind: count / 36 for kind, count in begun.items()}
    assert 0.3 < a_year["war"] < 1.5 and 1.5 < a_year["dear"] < 5 and 0.5 < a_year["death"] < 2 and a_year.get("famine", 0) < 1
    assert a_year["robbers"] > 0.7 and a_year.get("fallen", 0) < 0.5


def test_a_step_is_small_and_leans_with_season_and_need():
    world = drift.first(1)
    after = drift.step(world, CONTENT, 1, 8)
    assert max(abs(after.values[key] - value) for key, value in world.values.items()) <= drift.STEP + 12

    def mean(season, what, **values):
        start = drift.written().copy()
        start.values |= {key.replace("__", "."): value for key, value in values.items()}
        return sum(drift.week(start, 8, season, YEAR, random.Random(n)).values[what] for n in range(400)) / 400
    assert mean("autumn", "skarn.harvest") > mean("spring", "skarn.harvest") + 0.5
    assert mean("summer", "skarn.order", skarn__harvest=5) < mean("summer", "skarn.order", skarn__harvest=95) - 0.3


def test_a_week_moves_the_world_in_the_game_and_a_day_does_not(conn):
    def written():
        return {row[0]: row[1] for row in conn.execute("SELECT what, value FROM world_condition")}

    def sleep_until(number):
        while (now := queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock).day < number:
            assert turn(conn, f"s{now.game_minutes}", Sleep()).status == "accepted"
    before = drift.load(conn, CAMPAIGN)
    seed = conn.execute("SELECT seed FROM campaign").fetchone()[0]
    sleep_until(7)
    assert not written()
    sleep_until(8)
    assert written().keys() == before.values.keys() and written() != before.values
    assert drift.load(conn, CAMPAIGN).values == drift.step(before, CONTENT, seed, 8).values
    sleep_until(15)
    after = drift.load(conn, CAMPAIGN)
    expected = drift.step(drift.step(before, CONTENT, seed, 8), CONTENT, seed, 15)
    assert after.values == expected.values and after.going == expected.going and set(after.past) == set(expected.past)


def test_a_quiet_world_says_nothing_and_a_war_next_door_is_heard_of(conn):
    stand(conn)
    assert "Of the realms" not in seen(conn)
    stand(conn, WAR)
    text = seen(conn)
    assert "Dornhagen and Hohenbrück are at war, and the border between them is closed." in text
    assert "nobody brings it up without a reason" in text


def test_word_takes_its_time_and_grows_old(conn):
    stand(conn, {"qashar/velm": 5}, on=100)  # far in the south-east
    put(conn, "sturmfels")
    day(conn, 101)
    assert "Qashar" not in seen(conn)
    day(conn, 125)
    assert "Qashar and Velm are at war" in seen(conn)
    day(conn, 180)
    assert "Qashar" not in seen(conn)
    assert "Qashar and Velm are at war" in seen(conn, "I ask what Qashar is like.")  # whoever asks learns how it stands today


def test_bread_grows_dear_where_the_harvest_failed(conn):
    realms = stand(conn, {"dornhagen.harvest": 20, "hohenbrueck-margraviate.harvest": 8})
    assert drift.food_percent(realms, "dornhagen") == drift.DEAR and drift.food_percent(realms, "velm") == 100
    assert drift.food_percent(realms, "board-of-sturmfels") == drift.FAMINE  # the college eats Hohenbrück's bread
    put(conn, "sturmhagen")
    assert "Bread has grown dear in Dornhagen" in seen(conn)
    assert "famine" in seen(conn) and "Bread has grown dear in Hohenbrück" not in seen(conn)  # the worse, not both


def test_an_heir_follows_and_the_old_name_leads_to_nobody_new(conn):
    world = stand(conn, {"skarn.hold": 80, "vesmark.hold": 40, "velm.hold": 5})
    assert world.rulers["velm"].name != drift.written().rulers["velm"].name and [h.kind for h in world.past] == ["fallen"]  # so little hold: driven out
    dice = random.Random(3)
    drift._succeeds(world, "skarn", "death", 50, YEAR, dice)
    drift._succeeds(world, "vesmark", "death", 50, YEAR, dice)
    assert world.rulers["skarn"].name == "King Eirik Holt" and ("quarrel", "skarn", "") not in world.going
    assert ("quarrel", "vesmark", "") in world.going and world.values["vesmark.hold"] == 25  # nobody had agreed on an heir
    drift._succeeds(world, "skarn", "death", 60, YEAR, dice)
    assert world.rulers["skarn"].name == "King Sten Holt"
    before = drift.load(conn, CAMPAIGN)
    apply.set_world(conn, CAMPAIGN, drift.effect(before, world))
    day(conn, 80)
    assert "King Eirik Holt is dead; King Sten Holt now rules Skarn." in seen(conn, "I ask who rules Skarn.")
    asked = seen(conn, "I ask about King Sten Holt.")
    assert "The Kingdom of Skarn" in asked and "Nothing is written about" not in asked


def test_old_age_and_no_hold_bring_rulers_down():
    assert drift.mortality(40) < 0.02 < drift.mortality(60) < 0.06 < drift.mortality(75) < 0.2
    names = set()
    for seed in range(6):
        world = years(seed, 12)
        assert all(ruler.name for ruler in world.rulers.values())
        names |= {ruler.name for ruler in world.rulers.values() if ruler.since > 1}
        assert world.rulers["league"].since == 1 or any(h.kind == "fallen" and h.realm == "league" for h in world.past)
    assert len(names) > 20


def test_wars_end_and_who_is_broke_gives_way():
    world = drift.World(dict.fromkeys(drift.written().values, 60) | WAR | {"dornhagen.treasury": 10}, dict(drift.written().rulers))
    dice = random.Random(5)
    drift.settle(world, 8, YEAR, dice)
    assert world.going["war", "dornhagen", "hohenbrueck-margraviate"].day == 8
    world.values["dornhagen/hohenbrueck-margraviate"] = drift.TRUCE
    drift.settle(world, 50, YEAR, dice)
    war, end = [h for h in world.past if h.kind == "war"][0], [h for h in world.past if h.kind == "won"][0]
    assert (war.day, war.ended) == (8, 50) and (end.realm, end.other) == ("hohenbrueck-margraviate", "dornhagen")
    assert world.values["dornhagen.hold"] == 48 and world.values["hohenbrueck-margraviate.hold"] == 68
    assert drift.told(world, end) == "The war between Hohenbrück and Dornhagen is over; Dornhagen could no longer pay for it and gave way."


def test_a_setting_without_realms_stands_still(monkeypatch):
    monkeypatch.setattr(drift, "written", lambda: drift.World())
    assert not drift.week(drift.World(), 8, "autumn", YEAR, random.Random(1)).values
    assert drift.news(drift.World(), CONTENT, "sturmfels", 8) == []
    assert setting.drift()["still"] == ["board-of-sturmfels"]


def task(conn, words, *changes):
    transport = FakeTransport(story("Nothing much happens.", list(changes)))
    turns = conn.execute("SELECT COUNT(*) FROM exchange").fetchone()[0]
    teller(conn, transport).play(f"t{turns}", words)
    return transport.requests[0]["body"]["messages"][-1]["content"]


def test_the_price_list_follows_the_harvest(conn):
    put(conn, "sturmhagen")
    stand(conn)
    assert "a loaf of bread 2 Pfennig" in task(conn, "I buy a loaf of bread.")
    stand(conn, {"dornhagen.harvest": 5})
    text = task(conn, "I buy a loaf of bread.")
    assert "a loaf of bread 8 Pfennig" in text and "food is dear here now" in text and "a steel knife 1 Groschen, 2 Pfennig" in text


def test_a_war_stops_the_coach_and_the_way_there_says_so(conn):
    put(conn, "kesselhaven")
    stand(conn)
    text = task(conn, "I take the mail coach to Reichenfurt.")
    assert "by mail coach" in text and "How things stand there now" not in text
    stand(conn, {"hohenbrueck-margraviate/reichenfurt-principality": 3})
    text = task(conn, "I take the mail coach to Reichenfurt.")
    assert "How things stand there now: Hohenbrück and Reichenfurt are at war, and the border between them is closed." in text
    assert "The mail coach does not go that way" in text
    master = teller(conn, FakeTransport())
    assert master._travels("I take the mail coach to Reichenfurt.", "reichenfurt") == "cart"
    assert master._travels("I ride to Reichenfurt.", "reichenfurt") == "horse"  # nobody is forbidden to try
    stand(conn, {"qashar/velm": 3})
    assert master._travels("I take the mail coach to Reichenfurt.", "reichenfurt") == "coach"


def test_the_author_moves_the_realms_in_the_engine_room(conn, tmp_path):
    stand(conn)
    browser = Browser(web.App(tmp_path, campaign_id=CAMPAIGN))
    assert "/werkstatt/reiche" in browser.get("/werkstatt").text
    page = browser.get("/werkstatt/reiche")
    assert page.code == 200 and page.text.count('type="range"') == 4 * 26 + 2 * len([k for k in drift.written().values if "/" in k])
    assert "All is quiet." in page.text and "style=" not in page.text
    move = {"figur": PLAYER, "reich": "dornhagen", "aktion": "setzen"}
    done = browser.post("/werkstatt/reiche", move | {"dornhagen.harvest": "7", "dornhagen/hohenbrueck-margraviate": "4", "velm.harvest": "1"})
    assert done.code == 303 and done.headers["Location"].endswith("ok=gesetzt#dornhagen")
    realms = drift.load(conn, CAMPAIGN)
    assert realms.values["dornhagen.harvest"] == 7 and realms.values["velm.harvest"] == 60  # only the realm that was open
    assert {("famine", "dornhagen", ""), ("war", "dornhagen", "hohenbrueck-margraviate")} <= set(realms.going)
    page = browser.get("/werkstatt/reiche", f"figur={PLAYER}&reich=dornhagen&ok=gesetzt")
    assert "There is famine in Dornhagen" in page.text and "Saved." in page.text and 'id="dornhagen" open' in page.text
    assert browser.post("/werkstatt/reiche", {"figur": PLAYER, "aktion": "woche"}).code == 303
    assert drift.load(conn, CAMPAIGN).values != realms.values and queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).clock.day == 1


def test_nonsense_moves_nothing(conn, tmp_path):
    browser = Browser(web.App(tmp_path, campaign_id=CAMPAIGN))
    move = {"figur": PLAYER, "reich": "dornhagen", "aktion": "setzen"}
    for wrong in ({"dornhagen.harvest": "101"}, {"dornhagen.harvest": "-1"}, {"dornhagen.harvest": "x"}, {"reich": "nowhere"}, {"aktion": "?"}):
        assert browser.post("/werkstatt/reiche", move | wrong).code == 400
    assert browser.post("/werkstatt/reiche", move | {"figur": "nobody"}).code == 404
    assert browser.post("/werkstatt/reiche", move | {"dornhagen.harvest": "5"}, headers={"HTTP_ORIGIN": "http://elsewhere.example"}).code == 403
    assert not conn.execute("SELECT COUNT(*) FROM world_condition").fetchone()[0]


def test_the_numbers_stand_in_the_engine_room():
    assert {"rule.drift_days", "rule.drift_step", "rule.drift_bad", "rule.news_shown"} <= set(engine.KNOBS)
    top, low = {key: engine.KNOBS[key].high for key in engine.KNOBS}, {key: engine.KNOBS[key].low for key in engine.KNOBS}
    assert top["rule.drift_worse"] < low["rule.drift_bad"] and top["rule.drift_war"] < drift.TRUCE  # nothing begins and ends at once
    tidings = engine.TEXTS["prompt.tidings"]
    assert tidings.check(context.TIDINGS) is None and tidings.check("Of the realms")


def test_a_game_from_before_the_drift_goes_on(conn):
    conn.executescript(AS_BEFORE + "DROP TABLE world_condition; DROP TABLE world_ruler; DROP TABLE world_happening; PRAGMA user_version = 42;")
    db.init_schema(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    day(conn, 100)
    assert drift.load(conn, CAMPAIGN).values == drift.first(7).values and "# State" in seen(conn)


def test_deleting_the_character_deletes_its_world(conn):
    stand(conn, {"dornhagen.harvest": 5})
    assert conn.execute("SELECT COUNT(*) FROM world_happening").fetchone()[0]
    assert apply.delete_character(conn, CAMPAIGN, PLAYER)
    assert not any(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ("world_condition", "world_ruler", "world_happening"))
