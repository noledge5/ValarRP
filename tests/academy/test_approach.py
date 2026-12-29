"""How the character goes about a weighty roll (decision 389). Runs with VALAR_SETTING=academy."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_backdrop import AGAINST, ALONE, app, rolled  # noqa: F401 (fixture)
from tests.academy.test_hearing import HEARING, at as stand_at, bring, charged, summoned
from tests.academy.test_magic import PUSH, cast_push, magic, put
from tests.academy.test_school import NIGHT, setup
from tests.academy.test_threads import at
from tests.helpers import FakeTransport
from tests.test_web import Browser
from valar import approach, changes, queries, rules, webview
from valar.models import AttemptAction, Duel, LearnFormula, Move, Stake, SubmitRoll

TIMES = {"5 minutes": "minutes", "20 minutes": "quarter_hour", "half an hour": "hour", "2 hours": "hour", "a quarter of an hour": "quarter_hour",
         "until the next lesson": "until_next", "quarter_hour": "quarter_hour", "a moment": "minutes"}


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def awake(conn):
    return conn.execute("SELECT awake_since FROM player WHERE player_id = ?", (PLAYER,)).fetchone()[0]


# --- the rule ---


@pytest.mark.parametrize("die, way, found", [  # against 14 with no bonus of one's own
    (14, "plain", "success"), (12, "plain", "near_miss"), (11, "plain", "failure"), (20, "plain", "critical_success"), (1, "plain", "fumble"),
    (15, "careful", "near_miss"), (16, "careful", "success"), (10, "careful", "near_miss"), (9, "careful", "failure"),
    (20, "careful", "success"), (1, "careful", "failure"),
    (12, "all_in", "success"), (11, "all_in", "fumble"), (20, "all_in", "critical_success"), (1, "all_in", "fumble"),
])
def test_what_each_way_makes_of_a_number(die, way, found):
    assert approach.outcome(die, die + approach.bonus(way, 0), 14, way) == found


@pytest.mark.parametrize("line", ["wurf 14", "wurf 3 careful", "wurf 20 all_in +2", "wurf 7 +3"])
def test_a_roll_is_one_line_of_the_history(line):
    assert approach.line(approach.read(line)) == line


@pytest.mark.parametrize("line", ["wurf 21", "wurf 0", "wurf 14 boldly", "wurf 14 +0", "I roll 14", "wurf 14 careful careful"])
def test_anything_else_is_no_roll(line):
    assert approach.read(line) is None


# --- in play ---


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_carefully_past_the_patrol_one_turns_back_in_time(conn):
    setup(conn, "farsight_room", NIGHT)
    turn(conn, "m1", Move(destination_id="library"))
    roll, before = status(conn).open_roll, conn.execute("SELECT game_minutes FROM campaign").fetchone()[0]
    near = roll.dc - roll.bonus + approach.CAREFUL_MALUS - 1  # missed by one
    result = turn(conn, "r1", SubmitRoll(value=near, way="careful"))
    assert result.check.outcome == "near_miss" and result.check.way == "careful"
    assert status(conn).location_id == "farsight_room" and dict(status(conn).cup)["Farsight"] == 0  # not there, and not caught
    assert conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] - before == 2 * roll.minutes


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_the_same_number_as_said_is_caught(conn):
    setup(conn, "farsight_room", NIGHT)
    turn(conn, "m1", Move(destination_id="library"))
    roll = status(conn).open_roll
    turn(conn, "r1", SubmitRoll(value=roll.dc - roll.bonus - 1))
    assert dict(status(conn).cup)["Farsight"] == -10


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_all_in_wears_the_character_out(conn):
    setup(conn, "farsight_room", NIGHT)
    turn(conn, "m1", Move(destination_id="library"))
    roll, before = status(conn).open_roll, awake(conn)
    result = turn(conn, "r1", SubmitRoll(value=roll.dc - roll.bonus - approach.ALL_IN_BONUS, way="all_in"))
    assert result.check.outcome == "success" and status(conn).location_id == "library"
    assert awake(conn) == max(0, before - 60 * approach.ALL_IN_HOURS)


def test_more_charge_helps_and_is_drawn(conn):
    put(conn, "formulae_room")
    cast_push(conn)  # not learned: raw
    roll = status(conn).open_roll
    result = turn(conn, "r1", SubmitRoll(value=10, charge=2))
    assert result.check.bonus == roll.bonus + 2 * approach.CHARGE_BONUS and result.check.charge == 2
    assert magic(conn).charge == magic(conn).cap - rules.MAGIC.raw_cost - 2


def test_a_known_formula_is_cast_as_it_always_was(conn):
    put(conn, "formulae_room")
    turn(conn, "l1", LearnFormula(formula_id=PUSH))
    cast_push(conn)
    assert status(conn).open_roll.ways == ()
    assert turn(conn, "r1", SubmitRoll(value=10, charge=2)).check.charge == 0 and magic(conn).charge == magic(conn).cap - 1


def test_more_charge_than_one_holds_risks_the_burn(conn):
    put(conn, "formulae_room")
    conn.execute("UPDATE player SET charge = 4, charge_at = (SELECT game_minutes FROM campaign)")
    cast_push(conn)
    result = turn(conn, "r1", SubmitRoll(value=10, charge=3))
    assert any(effect.type == "set_burn" for effect in result.effects) and magic(conn).charge == 0


def test_there_is_no_charge_where_no_magic_is(conn):
    setup(conn, "practice_hall", at(3, 16))
    turn(conn, "a", AttemptAction(skill_id="SKILL-403", difficulty="DIFF-03", duration="moment", reason="Hide"))
    roll = status(conn).open_roll
    result = turn(conn, "r", SubmitRoll(value=10, charge=3))
    assert result.check.bonus == roll.bonus and result.check.charge == 0


def test_nobody_breaks_off_in_a_duel(conn):
    setup(conn, "practice_hall", at(3, 16))
    conn.execute("UPDATE npc SET location_id = 'practice_hall' WHERE npc_id = 'pfaff'")
    turn(conn, "d", Duel(npc_id="pfaff"))
    turn(conn, "a1", AttemptAction(skill_id="SKILL-101", difficulty="DIFF-03", duration="moment", reason="Push"))
    assert status(conn).open_roll.ways in ((), ("plain", "all_in"))
    result = turn(conn, "r1", SubmitRoll(value=2, way="careful"))
    assert result.check.way == "plain" and status(conn).duel == "Wendel Pfaff, 0 to 1"


def test_a_duel_offers_all_in_but_no_careful_way():
    loss = Stake(outcomes=("failure", "fumble"), label="x", effects=())
    assert approach.offered(True, (loss,), duel=True) == ("plain", "all_in")
    assert approach.offered(True, (loss,), duel=False) == ("careful", "plain", "all_in")


def test_an_everyday_roll_counts_as_said_whatever_is_sent(conn):
    setup(conn, "practice_hall", at(3, 16))
    turn(conn, "a", AttemptAction(skill_id="SKILL-403", difficulty="DIFF-03", duration="moment", reason="Hide"))
    before = awake(conn)
    assert status(conn).open_roll.ways == ()
    assert turn(conn, "r", SubmitRoll(value=10, way="all_in")).check.way == "plain" and awake(conn) == before


def test_nobody_breaks_off_a_hearing(conn):
    stand_at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen", "hartig")
    charged(conn)
    summoned(conn)
    game = teller(conn, FakeTransport(story("You speak, and nobody interrupts you."), story("The Rector speaks the verdict."),
                                      *[story("Night falls.")] * 3))
    game.play("t1", "“They have threatened me for weeks.”")
    roll = status(conn).open_roll
    assert roll.weighty and roll.ways == ()
    result = game.roll("t2", SubmitRoll(value=max(2, roll.dc - roll.bonus - 1), way="careful"))
    assert result.turn.check.way == "plain" and any(effect.type == "close_charges" for effect in result.turn.effects)


# --- what the storyteller and the player read ---


def asked(conn, way, die, **more):
    rolled(conn, AGAINST, "I try to convince Ida to lend me the locked book.")
    transport = FakeTransport(story("Ida thinks it over and closes the drawer again."))
    result = teller(conn, transport).roll("r1", SubmitRoll(value=die, way=way, **more))
    return result, transport.requests[0]["body"]["messages"][-1]["content"]


def test_the_storyteller_hears_how_it_was_gone_about(conn):
    _, words = asked(conn, "careful", 1)
    assert "went about it carefully" in words and "broke off in time" not in words


def test_a_roll_as_said_reads_as_it_always_did(conn):
    _, words = asked(conn, "plain", 2)
    assert "went about it" not in words and "everything they had" not in words and "charge than" not in words


def test_the_page_offers_the_ways_with_what_they_cost(conn, app):  # noqa: F811
    rolled(conn, AGAINST, "I try to convince Ida to lend me the locked book.")
    page = Browser(app).get(f"/spiel/{PLAYER}").text
    sheet = page.split('<section class="wurf-dialog')[1].split("</section>")[0]
    assert sheet.count('name="weg"') == 3 and 'value="plain" id="weg-plain" checked' in sheet and 'name="ladung"' not in sheet
    assert "It tires you" in sheet and "style=" not in sheet


def test_an_everyday_roll_offers_none(conn, app):  # noqa: F811
    rolled(conn, ALONE, "I try to lift the great shelf off the floor.")
    assert 'name="weg"' not in Browser(app).get(f"/spiel/{PLAYER}").text


def test_the_author_can_switch_it_off(conn, app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(approach, "ON", False)
    rolled(conn, AGAINST, "I try to convince Ida to lend me the locked book.")
    assert 'name="weg"' not in Browser(app).get(f"/spiel/{PLAYER}").text


def test_the_charge_is_offered_with_magic(conn):
    row = {"player_id": PLAYER, "skill_id": "SKILL-101", "difficulty": "DIFF-03", "dc": 12, "bonus": 1, "ticks_on_success": 1, "reason": "x",
           "minutes": 5, "npc_roll_json": None, "on_success_json": "[]", "cast_json": json.dumps({"cost": 3, "burn_die": 5})}
    html = webview.render_ways(queries._open_roll_view(row, magic(conn)))
    assert html.count('name="ladung"') == 1 + approach.CHARGE_MOST and "You hold 6." in html and 'value="0" id="ladung-0" checked><label for="ladung-0">3</label>' in html


def test_what_the_page_sends_reaches_the_roll(conn, app):  # noqa: F811
    rolled(conn, AGAINST, "I try to convince Ida to lend me the locked book.")
    conn.commit()
    browser = Browser(app)
    page = browser.get(f"/spiel/{PLAYER}")
    told = browser.post(f"/spiel/{PLAYER}", {"request_id": page.request_id(), "wurf": "20", "weg": "careful", "ladung": "9"})
    assert told.status.startswith("200")
    check = json.loads(conn.execute("SELECT check_json FROM turn ORDER BY rowid DESC LIMIT 1").fetchone()[0])
    assert (check["way"], check["charge"], check["outcome"]) == ("careful", 0, "success")


def test_the_history_shows_the_choice():
    assert webview.rolled("wurf 14") == "Rolled: 14" and webview.rolled("wurf 14 careful +2") == "Rolled: 14, carefully, +2 charge"
    assert webview.rolled("I walk on.") == ""


# --- a time in the model's own words ---


@pytest.mark.parametrize("said, meant", TIMES.items())
def test_a_time_in_own_words_costs_no_second_call(said, meant):
    assert changes.TimePasses(passes=said).passes == meant


def test_no_time_at_all_stays_invalid():
    with pytest.raises(ValueError):
        changes.TimePasses(passes="soon")
