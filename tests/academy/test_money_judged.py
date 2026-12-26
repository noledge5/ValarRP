"""What work and things are worth the game master judges; the code keeps the purse and catches nonsense (decision 360)."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_taking import put
from tests.helpers import FakeTransport
from valar.content import CONTENT
from valar.models import EarnWage
from valar.resolve import Accepted, resolve
from valar.rules import GIFT_CAP

BEER, BROOM = (next(p.pennies for p in CONTENT.prices if p.bound == bound) for bound in ("day_least", "hour_most"))


def money(conn, table="player"):
    return conn.execute(f"SELECT money_pennies FROM {table}" + (" WHERE npc_id = 'harms'" if table == "npc" else "")).fetchone()[0]


def paid(conn, words, amount, passes="hour", giver="the assessor", more=()):
    """What the character has more after a turn in which someone pays."""
    conn.execute("UPDATE campaign SET game_minutes = ?", (15 * 60,))
    before = money(conn)
    fake = FakeTransport(story("In the end a few coins are pressed into your hand.", [
        *more, {"type": "receive", "giver": giver, "what": "money", "item": None, "amount": amount, "reason": "wages"},
        {"type": "time", "passes": passes}]))
    teller(conn, fake).play("t1", words)
    return money(conn) - before, str(fake.requests[0]["body"])


@pytest.mark.parametrize("words, passes, amount, earned", [
    ("I work for the assessor until the evening.", "until_next", "5 Groschen", 50),  # the sum the story tells
    ("I work for him for an hour.", "hour", "2 Pfennig", 2),
    ("I repair the ward on his strongroom.", "hour", "8 Gulden", 800),  # a rare skill may be worth much
    ("I work for him for an hour.", "hour", "5000 Gulden", BROOM),  # no hour is worth more than the newest broom
    ("I work for the assessor until the evening.", "until_next", "1 Pfennig", BEER),  # a day buys at least a drink
    ("I talk with him.", "hour", "5 Groschen", 0),  # nobody without a name pays for nothing
])
def test_the_game_master_judges_what_work_is_worth(conn, words, passes, amount, earned):
    put(conn, "kesselhaven")
    assert paid(conn, words, amount, passes)[0] == earned


def test_the_examples_stand_beside_the_words_when_work_is_at_issue(conn):
    put(conn, "kesselhaven")
    asked = paid(conn, "I work for the assessor for an hour.", "2 Pfennig")[1]
    assert "work usually brings, as examples" in asked and "a hired hand in field or harbour" in asked
    assert "the newest flying broom" in asked


def test_no_examples_where_money_is_not_at_issue(conn):
    put(conn, "kesselhaven")
    assert "usually" not in paid(conn, "I look at the ships.", "0")[1].split("Player input")[0][-1500:]


def test_somebody_with_a_name_pays_wages_from_the_purse(conn):
    put(conn, "kesselhaven_inn", harms="kesselhaven_inn")
    conn.execute("UPDATE npc SET money_pennies = 45 WHERE npc_id = 'harms'")
    assert paid(conn, "I work for Rieke until the evening.", "2 Gulden", "until_next", "Rieke Harms")[0] == 45
    assert money(conn, "npc") == 0


def test_who_is_elsewhere_pays_nothing(conn):
    put(conn, "kesselhaven", harms="kesselhaven_inn")
    assert paid(conn, "I work for an hour.", "1 Groschen", giver="Rieke Harms")[0] == 0


def test_a_thing_is_sold_for_the_price_agreed(conn):
    put(conn, "kesselhaven_inn", harms="kesselhaven_inn")
    conn.execute("INSERT OR REPLACE INTO inventory (campaign_id, player_id, item_id, quantity) VALUES (?, ?, 'focus_crystal', 1)",
                 (CAMPAIGN, PLAYER))
    conn.execute("UPDATE npc SET money_pennies = 300 WHERE npc_id = 'harms'")
    got, asked = paid(conn, "I sell Rieke the focus crystal.", "2 Gulden", giver="Rieke Harms",
                      more=[{"type": "hand_over", "item": "focus crystal", "quantity": 1, "to": "Rieke Harms"}])
    assert got == 200 and money(conn, "npc") == 100 and "A sale is hand_over" in asked
    assert not conn.execute("SELECT 1 FROM inventory WHERE item_id = 'focus_crystal' AND quantity > 0").fetchone()


def test_a_buyer_without_a_name_pays_twice_the_worth_at_most(conn):
    put(conn, "kesselhaven")
    result = resolve(conn, campaign_id=CAMPAIGN, player_id=PLAYER, action=EarnWage(pennies=100_000, sold="letter_from_home"),
                     content=CONTENT, wiki=None)
    assert isinstance(result, Accepted) and result.effects[0].pennies <= max(GIFT_CAP, 60)


def test_the_two_touchstones_are_in_the_price_list():
    assert BEER < 10 < BROOM
    assert all(BEER <= wage.pennies <= BROOM for wage in CONTENT.wages)
