"""A character who rules a realm moves it by decree (decision 391): they say what they decide, the code reckons what it brings and costs."""

import io
import json
import random

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_drift import WAR, YEAR, seen, stand
from tests.academy.test_realm_deeds import OPENED, reply, value
from tests.academy.test_taking import put
from tests.helpers import FakeTransport, AS_BEFORE
from valar import apply, cli, db, drift, drift_web, queries, sheet, webview
from valar.models import Abdicate, Decree, HappeningNow, RepealDecree, RulerNow, WorldDrift
from valar.turns import stored_result

TOLLS = "The tolls on the bridge of Sturmhagen are doubled"


def name(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).name


def crowned(conn, values=(), at="sturmhagen"):
    """A quiet world in which the character rules Dornhagen."""
    stand(conn, values)
    apply.set_world(conn, CAMPAIGN, WorldDrift(rulers={"dornhagen": RulerNow(name=name(conn), age=0, since=1)}))
    put(conn, at)


def decree(conn, key="d1", **what):
    return turn(conn, key, Decree(**({"realm": "dornhagen", "helps": "treasury", "costs": "hold", "text": TOLLS} | what)))


def standing(conn):
    return [(done.helps, done.costs, done.text) for done in drift.load(conn, CAMPAIGN).decrees]


# --- what a decree does ---


def test_a_decree_helps_one_thing_and_another_pays(conn):
    crowned(conn)
    assert decree(conn).status == "accepted"
    assert (value(conn, "dornhagen.treasury"), value(conn, "dornhagen.hold")) == (68, 54) and standing(conn) == []
    assert [(done.what, done.shift) for done in drift.load(conn, CAMPAIGN).deeds] == [("treasury", 8), ("hold", -6)]


@pytest.mark.parametrize("helps, named, pays", [("harvest", None, "treasury"), ("harvest", "harvest", "treasury"), ("treasury", None, "hold")])
def test_nothing_is_free_even_if_the_storyteller_forgets_who_pays(conn, helps, named, pays):
    crowned(conn)
    decree(conn, helps=helps, costs=named)
    assert value(conn, f"dornhagen.{pays}") == 54


def test_only_who_rules_there_may_decree(conn):
    stand(conn)
    put(conn, "sturmhagen")
    assert decree(conn).reject_code == "not_the_ruler"
    crowned(conn)
    assert decree(conn, "d2", realm="skarn").reject_code == "not_the_ruler"
    assert turn(conn, "d3", Abdicate(realm="skarn")).reject_code == "not_the_ruler"


def test_a_letter_does_less_and_so_does_a_rule_nobody_obeys(conn):
    crowned(conn, at="library")  # the college lies in another realm
    decree(conn)
    assert value(conn, "dornhagen.treasury") == 64
    crowned(conn, {"dornhagen.hold": 20})
    decree(conn, "d2", helps="order", costs="treasury")
    assert value(conn, "dornhagen.order") == 64


def test_an_empty_treasury_pays_for_nothing(conn):
    crowned(conn, {"dornhagen.treasury": 9})
    result = decree(conn, helps="harvest", costs="treasury")
    assert result.reject_code == "no_such_decree" and "an empty treasury" in result.message and value(conn) == 60
    assert decree(conn, "d2", helps="harvest", costs="order").status == "accepted"  # somebody else pays


def test_no_condition_is_decreed_up_without_end_in_one_week(conn):
    crowned(conn)
    for number in range(6):
        decree(conn, f"d{number}", helps="harvest", costs="order", text=f"Grain is given out, the {number}. time")
    assert value(conn) == 60 + drift.DEED_WEEK


def test_war_is_declared_in_a_word_and_peace_is_not(conn):
    crowned(conn)
    result = decree(conn, helps="war", costs="treasury", other="hohenbrueck-margraviate", text="Dornhagen is at war with Hohenbrück")
    assert "Dornhagen and Hohenbrück are at war, and the border between them is closed." in result.effects[0].said
    assert decree(conn, "d2", helps="war", other="hohenbrueck-margraviate").reject_code == "no_such_decree"
    assert decree(conn, "d3", helps="war", other="sarrane").reject_code == "no_such_decree"  # nobody there to fight
    assert decree(conn, "d4", helps="peace", other="hohenbrueck-margraviate").reject_code == "no_such_decree"  # not in the same week


def test_peace_has_its_price_and_takes_its_time(conn):
    crowned(conn, WAR)
    decree(conn, helps="peace", costs="treasury", other="hohenbrueck-margraviate", text="Dornhagen offers gold for peace")
    world = drift.load(conn, CAMPAIGN)
    assert value(conn, "dornhagen.treasury") == 54 and world.values["dornhagen/hohenbrueck-margraviate"] == 5 + 8 and ("war", "dornhagen", "hohenbrueck-margraviate") in world.going


def test_a_ruler_can_spend_their_hold_down_to_the_fall(conn):
    crowned(conn, {"dornhagen.hold": 10})
    result = decree(conn)
    world = drift.load(conn, CAMPAIGN)
    assert world.rulers["dornhagen"].name != name(conn) and f"{name(conn)} has been driven out" in result.effects[0].said[0]


# --- what stands ---


def test_a_standing_decree_weighs_on_every_week_until_it_is_taken_back(conn):
    crowned(conn)
    decree(conn, lasts=True)
    world = drift.load(conn, CAMPAIGN)
    assert standing(conn) == [("treasury", "hold", TOLLS)]

    def after(start, what):
        return sum(drift.week(start, 8, "summer", YEAR, random.Random(n)).values[f"dornhagen.{what}"] for n in range(400)) / 400
    free = world.copy()
    free.decrees = []
    assert after(world, "treasury") > after(free, "treasury") + 0.6 and after(world, "hold") < after(free, "hold") - 0.3
    broke = world.copy()  # what nobody can pay for any more stands on paper only
    broke.decrees = [drift.Standing("dornhagen", "order", "treasury", "Guards ride the roads", 1)]
    broke.values["dornhagen.treasury"] = 5
    unpaid = broke.copy()
    unpaid.decrees = []
    assert after(broke, "order") == after(unpaid, "order")
    assert decree(conn, "d2", lasts=True).reject_code == "no_such_decree"  # already decreed
    assert turn(conn, "r2", RepealDecree(realm="dornhagen", number=2)).reject_code == "no_such_decree"
    assert turn(conn, "r1", RepealDecree(realm="dornhagen", number=1)).status == "accepted" and standing(conn) == []


def test_decrees_end_with_the_rule_and_are_not_without_number(conn, monkeypatch):
    monkeypatch.setattr(drift, "DECREES", 2)
    crowned(conn)
    results = [decree(conn, f"d{n}", lasts=True, helps=what, costs=pays, text=f"Decree {n}").status
               for n, (what, pays) in enumerate([("order", "treasury"), ("harvest", "treasury"), ("hold", "treasury")])]
    assert results == ["accepted", "accepted", "rejected"]
    turn(conn, "a1", Abdicate(realm="dornhagen"))
    assert standing(conn) == [] and conn.execute("SELECT count(*) FROM realm_decree WHERE over").fetchone()[0] == 2


def test_the_rule_can_be_handed_over(conn):
    crowned(conn)
    result = turn(conn, "a1", Abdicate(realm="dornhagen", to="Ida Winterborn"))
    world = drift.load(conn, CAMPAIGN)
    assert world.rulers["dornhagen"].name == "Ida Winterborn" and world.values["dornhagen.hold"] == 60
    assert result.effects[0].said == (f"{name(conn)} has given up the rule over Dornhagen; Ida Winterborn rules there now.",)
    crowned(conn)
    turn(conn, "a2", Abdicate(realm="dornhagen"))
    assert drift.load(conn, CAMPAIGN).rulers["dornhagen"].name == "Countess Mathilde von Dornhagen"


def test_who_lives_elsewhere_loses_their_hold(conn):
    crowned(conn)
    world = drift.load(conn, CAMPAIGN)

    def hold(absent):
        return sum(drift.week(world, 8, "summer", YEAR, random.Random(n), absent).values["dornhagen.hold"] for n in range(400)) / 400
    assert hold(frozenset({"dornhagen"})) < hold(frozenset()) - 0.5


def test_a_week_brings_word_to_who_rules(conn):
    crowned(conn)

    def heard(*happenings):
        moved = WorldDrift(happenings=tuple(HappeningNow(**({"day": 8} | happening)) for happening in happenings))
        return drift.word_to_the_ruler(conn, CAMPAIGN, name(conn), moved)
    assert heard({"kind": "dear", "realm": "dornhagen"}, {"kind": "dear", "realm": "skarn"}, {"kind": "robbers", "realm": "dornhagen", "ended": 8}) == [
        "Bread has grown dear in Dornhagen after a poor harvest."]
    apply.set_world(conn, CAMPAIGN, WorldDrift(rulers={"dornhagen": RulerNow(name="the guilds of Sturmhagen", age=0, since=8)}))
    assert heard({"kind": "fallen", "realm": "dornhagen", "ended": 8, "who": name(conn)}) == [
        f"{name(conn)} has been driven out; the guilds of Sturmhagen now rules Dornhagen."]
    assert drift.word_to_the_ruler(conn, CAMPAIGN, name(conn), None) == []


# --- money ---


def test_a_ruler_may_reach_into_the_treasury_and_it_is_felt(conn):
    crowned(conn)
    before = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).money_pennies
    assert decree(conn, helps="purse", pennies=50_000, text="The countess takes her share").status == "accepted"
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).money_pennies == before + 50_000
    assert value(conn, "dornhagen.treasury") == 57
    assert decree(conn, "d2", helps="purse", pennies=90_000_000).reject_code == "no_such_decree"
    put(conn, "library")
    assert decree(conn, "d3", helps="purse", pennies=100).reject_code == "no_such_decree"  # it does not lie at the college


# --- in the turn ---


DOUBLED = {"type": "decree", "realm": "Dornhagen", "helps": "treasury", "costs": "hold", "other": None, "lasts": True, "amount": "0", "text": TOLLS}


def said(conn, text, *changes):
    transport = FakeTransport(reply("The clerk writes it down.", changes))
    result = teller(conn, transport).play(f"t{len(text)}", text)
    return result, transport.requests[0]["body"]["messages"]


def test_a_purse_without_an_amount_is_the_treasury(conn):  # measured with gemma-4-26b: the decree was lost without a word
    crowned(conn)
    said(conn, "I double the tolls on the bridge.", DOUBLED | {"helps": "purse"})
    assert standing(conn) == [("treasury", "hold", TOLLS)]


def test_the_player_says_it_and_it_is_decreed(conn):
    crowned(conn)
    result, asked = said(conn, "I double the tolls on the bridge.", DOUBLED, OPENED)
    assert not result.corrections and standing(conn) == [("treasury", "hold", TOLLS)]
    assert value(conn) == 60  # the same thing said once more as a deed counts once
    assert '"type": "decree"' in asked[-1]["content"] and '"type": "repeal"' not in asked[-1]["content"]
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN)
    row = conn.execute("SELECT request_id, turn_request_id FROM exchange ORDER BY exchange_id DESC LIMIT 1").fetchone()
    lines = webview.history_lines(session, row[0], stored_result(conn, CAMPAIGN, row[1]))
    assert "Proclaimed in Dornhagen: better for the treasury, at the cost of your hold on power." in lines
    result, asked = said(conn, "I take back the tolls.", {"type": "repeal", "decree": 1})
    assert '"type": "repeal"' in asked[-1]["content"] and standing(conn) == [] and not result.corrections


def test_who_rules_nothing_reads_nothing_of_it(conn):
    stand(conn)
    put(conn, "sturmhagen")
    _, asked = said(conn, "I ask about the tolls of the count.")
    assert '"type": "realm"' in asked[-1]["content"] and '"type": "decree"' not in json.dumps(asked) and "The character rules" not in json.dumps(asked)


def test_the_storyteller_knows_how_the_realm_stands(conn):
    crowned(conn, {"dornhagen.harvest": 20, "dornhagen.hold": 75} | WAR)
    decree(conn, lasts=True)
    text = seen(conn)
    assert "The character rules Dornhagen since day 1: bread is dear, mostly safe roads, a sound treasury, the rule is accepted." in text
    assert "at war with Hohenbrück" in text and f"Decrees that stand: 1. {TOLLS}." in text


def test_a_decree_in_loose_words_is_understood(conn):
    crowned(conn)
    result, _ = said(conn, "I pay for guards.", {"type": "decree", "realm": None, "helps": "safe roads", "costs": "taxes", "lasts": None, "text": "Guards ride the roads"})
    assert not result.corrections and value(conn, "dornhagen.order") == 68 and value(conn, "dornhagen.treasury") == 54


# --- on the pages ---


def test_the_sheet_shows_the_rule_in_words_and_only_to_who_rules(conn):
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN)

    def page():
        return sheet.panels(session, queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER))["bogen"]
    assert "Your rule" not in page()
    crowned(conn, {"dornhagen.harvest": 20} | WAR)
    decree(conn, lasts=True, text="Tolls <b>double</b>")
    text = page()
    assert "Your rule" in text and "Bread is dear" in text and "At war with Hohenbrück" in text
    assert "Tolls &lt;b&gt;double&lt;/b&gt;" in text and "I take back my decree: Tolls" in text and "<b>double" not in text
    room = drift_web.page(drift.load(conn, CAMPAIGN), 1, PLAYER, {PLAYER: "x"})
    assert "Decrees that stand" in room and "helps treasury, costs the ruler&#x27;s hold" in room.replace("'", "&#x27;")


def test_an_older_save_gets_the_table(tmp_path):
    old = db.connect(tmp_path / "old.db")
    db.init_schema(old)
    old.executescript(AS_BEFORE + "DROP TABLE realm_decree;")
    old.execute("PRAGMA user_version = 44")
    db.init_schema(old)
    assert old.execute("SELECT count(*) FROM realm_decree").fetchone()[0] == 0
