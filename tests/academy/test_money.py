"""Money and debt (decision 297): money from home by family, loans owed to people, the lender collects."""

import json

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_edges import alone_with, seen
from tests.academy.test_night import night_reply, run_night
from tests.helpers import FakeTransport
from valar import night, queries, rules, schedule
from valar.content import CONTENT
from valar.models import PassTime


def money(conn):
    return conn.execute("SELECT money_pennies FROM player").fetchone()[0]


def play(conn, text, changes, request="t1"):
    teller(conn, FakeTransport(story(text, changes))).play(request, "I do it.")


def today(conn):
    return rules.clock(conn.execute("SELECT game_minutes FROM campaign").fetchone()[0], CONTENT.start_minute_of_day)[0]


def lend(conn, amount=50, owed=60, due="in a week"):
    alone_with(conn, "dornhagen")
    conn.execute("UPDATE npc SET money_pennies = 600 WHERE npc_id = 'dornhagen'")
    play(conn, "Casimir counts the coins into your palm, smiling.", [
        {"type": "borrow", "lender": "Casimir", "amount": amount, "owed": owed, "due": due,
         "terms": "or he takes the signet ring"}])


def test_money_is_read_as_it_is_said():
    assert rules.parse_money("3 Groschen") == 30 and rules.parse_money("1 Gulden 5 Groschen") == 150
    assert rules.parse_money("2 groschen and 4 pfennige") == 24 and rules.parse_money("30") == 30 == rules.parse_money(30)


def test_a_loan_said_in_groschen_is_counted_in_groschen(conn):
    before = money(conn)
    lend(conn, amount="3 Groschen", owed="4 Groschen")
    assert money(conn) == before + 30 and conn.execute("SELECT owed FROM debt").fetchone()[0] == 40


def test_money_from_home_arrives_at_the_start_of_the_week(conn):
    conn.execute("UPDATE player SET family = 'old_house'")
    monday = next(d for d in range(2, 12) if schedule.weekday(CONTENT, d) == 1)
    conn.execute("UPDATE campaign SET game_minutes = ?", ((monday - 2) * rules.MINUTES_PER_DAY + 22 * 60 - CONTENT.start_minute_of_day,))
    before = money(conn)
    play(conn, "You sleep until the bell.", [{"type": "sleep"}])
    assert today(conn) == monday
    assert money(conn) == before + CONTENT.families["old_house"].allowance_pennies > before


def test_a_loan_comes_out_of_the_lenders_purse_and_is_owed_to_them(conn):
    before = money(conn)
    lend(conn)
    assert money(conn) == before + 50
    assert conn.execute("SELECT money_pennies FROM npc WHERE npc_id = 'dornhagen'").fetchone()[0] == 550
    row = conn.execute("SELECT npc_id, lent, owed, due_day, terms FROM debt").fetchone()
    assert tuple(row) == ("dornhagen", 50, 60, today(conn) + 7, "or he takes the signet ring")
    text = seen(conn)
    assert "The character owes them 6 Groschen by day" in text and "The character owes: Casimir" in text


def test_a_loan_is_paid_out_once_even_beside_a_receive(conn):
    alone_with(conn, "dornhagen")
    conn.execute("UPDATE npc SET money_pennies = 600 WHERE npc_id = 'dornhagen'")
    before = money(conn)
    play(conn, "Casimir counts the coins into your palm, smiling.", [
        {"type": "receive", "giver": "Casimir", "what": "money", "amount": "3 Groschen", "reason": "the loan"},
        {"type": "borrow", "lender": "Casimir", "amount": "3 Groschen", "owed": "4 Groschen", "due": "in a week"}])
    assert money(conn) == before + 30 and tuple(conn.execute("SELECT lent, owed FROM debt").fetchone()) == (30, 40)


def test_the_same_loan_proposed_again_is_the_loan_already_made(conn):
    before = money(conn)
    lend(conn, amount="3 Groschen", owed="4 Groschen")
    play(conn, "You promise him again that you will pay it back.", [
        {"type": "borrow", "lender": "Casimir", "amount": "3 Groschen", "owed": "4 Groschen", "due": "in a week"}],
         request="t2")
    assert money(conn) == before + 30 and conn.execute("SELECT COUNT(*) FROM debt").fetchone()[0] == 1


def test_money_already_handed_over_becomes_the_loan_and_is_not_paid_again(conn):
    alone_with(conn, "dornhagen")
    conn.execute("UPDATE npc SET money_pennies = 600 WHERE npc_id = 'dornhagen'")
    before = money(conn)
    play(conn, "He counts five Pfennig into your palm.", [
        {"type": "receive", "giver": "Casimir", "what": "money", "amount": "5", "reason": "for now"}])
    got = money(conn) - before
    play(conn, "Six back on Thursday, he says, and shakes on it.", [
        {"type": "borrow", "lender": "Casimir", "amount": "5", "owed": "6", "due": "in a week"}], request="t2")
    assert money(conn) - before == got and tuple(conn.execute("SELECT lent FROM debt").fetchone()) == (got,)


def test_nobody_lends_what_they_do_not_have(conn):
    before = money(conn)
    has = conn.execute("SELECT money_pennies FROM npc WHERE npc_id = 'dornhagen'").fetchone()[0]
    lend(conn, amount=5000, owed=5000)  # they lend what they have (decision 320)
    assert money(conn) == before + has and conn.execute("SELECT lent, owed FROM debt").fetchall()[0][:] == (has, has)


def test_the_cast_has_its_own_money_again_at_the_start_of_the_week(conn):
    conn.execute("UPDATE npc SET money_pennies = 0 WHERE npc_id IN ('pfaff', 'dornhagen')")
    conn.execute("UPDATE npc SET money_pennies = 9000 WHERE npc_id = 'kessler'")
    day = next(d for d in range(3, 12) if schedule.weekday(CONTENT, d) == 1)
    conn.execute("UPDATE campaign SET game_minutes = ?", ((day - 2) * rules.MINUTES_PER_DAY + 5 * 60,))  # the evening before
    turn(conn, "monday", PassTime(minutes=120))
    has = dict(conn.execute("SELECT npc_id, money_pennies FROM npc").fetchall())
    assert has["pfaff"] == 60 and has["dornhagen"] == 600 and has["kessler"] == 9000


def test_paying_the_lender_pays_the_debt_down(conn):
    lend(conn)
    play(conn, "You hand back the coins.", [{"type": "pay", "amount": 40, "to": "Casimir", "reason": "part of the loan"}],
         request="t2")
    assert conn.execute("SELECT owed FROM debt").fetchone()[0] == 20
    play(conn, "You count out the rest of it.", [{"type": "pay", "amount": 20, "to": "Casimir", "reason": "the rest"}], request="t3")
    assert conn.execute("SELECT owed FROM debt").fetchone()[0] == 0
    assert "owes" not in seen(conn)


def test_an_overdue_debt_is_a_reason_for_the_night_and_the_lender_acts_once(conn):
    lend(conn, due="tomorrow")
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 3 * ?", (rules.MINUTES_PER_DAY,))
    assert [d.npc_id for d in night.overdue(conn, CAMPAIGN, PLAYER, today(conn))] == ["dornhagen"]
    run_night(conn, night_reply(
        talk=[{"teller": "Casimir", "to": "Ironwind", "says": "The storm-born borrows and does not pay."}],
        states=[{"who": "Casimir", "now": "Means to have the signet ring, one way or another."}]))
    assert [tuple(r) for r in conn.execute("SELECT holder, teller_id FROM word")] == [("circle:ironwind", "dornhagen")]
    assert conn.execute("SELECT pressed FROM debt").fetchone()[0] == 1
    transport = run_night(conn, night_reply())
    assert transport.requests == []  # pressed once; his state carries it on


def test_a_lender_beside_the_character_is_paid_back_when_the_reply_forgets_it(conn):  # decision 334
    here = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).location_id
    conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = 'pfaff'", (here,))
    conn.execute("INSERT INTO debt (campaign_id, player_id, npc_id, lent, owed, due_day, terms, game_minutes)"
                 " VALUES (?, ?, 'pfaff', 30, 30, 9, '', 0)", (CAMPAIGN, PLAYER))
    transport = FakeTransport(story("Wendel nods and pockets the coins."), story("Wendel nods and pockets the coins."))
    game = teller(conn, transport)
    game.play("t1", "I promise to pay Wendel back tomorrow.")
    assert conn.execute("SELECT owed FROM debt").fetchone()[0] == 30
    game.play("t2", "I pay Wendel back the three Groschen.")
    assert conn.execute("SELECT owed FROM debt").fetchone()[0] == 0
