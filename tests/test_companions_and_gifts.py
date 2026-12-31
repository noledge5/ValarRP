"""R2, decision 252: companions, gifts without a roll, handing over things, schema 14.

Test data: the charcoal burner template of the test wiki; Sturmhagen points to the test village.
"""

import sqlite3
from pathlib import Path

import pytest

from tests.helpers import add_campaign, add_player, CAMPAIGN, money, AS_BEFORE, PLAYER, submit, TEST_WIKI, write_wiki
from valar import db, queries, rules, wiki
from valar.content import BOOMTOWN, GUILD_HALL
from valar.models import GiveItem, JoinNpc, LeaveNpc, MeetNpc, Move, ReceiveGift
from tests.helpers import content_pointing_to

CONTENT = content_pointing_to(boomtown="testdorf", crystal_field="anderswo")


@pytest.fixture
def test_wiki(tmp_path: Path) -> wiki.Wiki:
    write_wiki(tmp_path / "w", TEST_WIKI)
    return wiki.load(tmp_path / "w")


@pytest.fixture
def play(conn, test_wiki):
    add_campaign(conn, CAMPAIGN, seed=7)
    add_player(conn, PLAYER, location_id=GUILD_HALL)
    state = {"n": 0}

    def run(action):
        state["n"] += 1
        revision = conn.execute("SELECT revision FROM campaign").fetchone()[0]
        return submit(conn, f"r{state['n']}", revision, action=action, content=CONTENT, wiki=test_wiki)

    run(MeetNpc(template_id="koehler", name="Hanne Ruß", description="Rußige Hände."))
    return run


def npc(conn, column: str):
    return conn.execute(f"SELECT {column} FROM npc WHERE npc_id = 'hanne-russ'").fetchone()[0]


def test_a_companion_comes_along_until_it_leaves(conn, play, test_wiki):
    assert play(JoinNpc(npc_id="hanne-russ")).status == "accepted"
    seen = queries.look(conn, campaign_id=CAMPAIGN, player_id=PLAYER, content=CONTENT, wiki=test_wiki)
    assert [n.follows for n in seen.npcs] == [True]

    moved = play(Move(destination_id=BOOMTOWN))

    assert [e.type for e in moved.effects][:3] == ["advance_time", "enter_location", "move_npc"]
    assert npc(conn, "location_id") == BOOMTOWN

    assert play(LeaveNpc(npc_id="hanne-russ")).status == "accepted"
    play(Move(destination_id=GUILD_HALL))
    assert npc(conn, "location_id") == BOOMTOWN and npc(conn, "follows") is None


def test_joining_twice_leaving_a_stranger_and_joining_from_afar_are_refused(conn, play):
    play(JoinNpc(npc_id="hanne-russ"))
    assert play(JoinNpc(npc_id="hanne-russ")).reject_code == "already_following"
    play(LeaveNpc(npc_id="hanne-russ"))
    assert play(LeaveNpc(npc_id="hanne-russ")).reject_code == "not_following"
    play(Move(destination_id=BOOMTOWN))
    assert play(JoinNpc(npc_id="hanne-russ")).reject_code == "not_here"
    assert play(JoinNpc(npc_id="nobody")).reject_code == "unknown_npc"


def test_a_gift_is_trimmed_to_the_purse_and_the_cap(conn, play):
    conn.execute("UPDATE npc SET money_pennies = 1000")
    before = money(conn)

    big = play(ReceiveGift(npc_id="hanne-russ", pennies=5000, reason="Dank"))

    assert big.status == "accepted" and money(conn) == before + rules.GIFT_CAP
    assert npc(conn, "money_pennies") == 1000 - rules.GIFT_CAP
    conn.execute("UPDATE npc SET money_pennies = 3")
    play(ReceiveGift(npc_id="hanne-russ", reason="Rest"))
    assert money(conn) == before + rules.GIFT_CAP + 3 and npc(conn, "money_pennies") == 0
    assert play(ReceiveGift(npc_id="hanne-russ", reason="Nichts mehr")).reject_code == "nothing_to_give"


def test_a_gifted_thing_becomes_a_ware_worth_at_most_the_cap(conn, play):
    conn.execute("UPDATE npc SET money_pennies = 1000")

    result = play(ReceiveGift(npc_id="hanne-russ", kind="item", item="Messingring", pennies=9999, reason="Pfand"))

    assert result.status == "accepted"
    page = next(e for e in result.effects if e.type == "create_campaign_page")
    assert page.value_pennies == rules.GIFT_CAP
    assert conn.execute("SELECT quantity FROM inventory WHERE item_id = ?", (page.page_id,)).fetchone()[0] == 1
    assert npc(conn, "money_pennies") == 1000 - rules.GIFT_CAP


def test_handing_over_a_thing_needs_it_in_the_pack(conn, play):
    conn.execute("INSERT INTO inventory (campaign_id, player_id, item_id, quantity) VALUES (?, ?, 'brot', 2)",
                 (CAMPAIGN, PLAYER))

    assert play(GiveItem(item_id="brot", quantity=3, npc_id="hanne-russ", reason="teilen")).reject_code == "not_enough_items"
    assert play(GiveItem(item_id="brot", npc_id="hanne-russ", reason="teilen")).status == "accepted"
    assert conn.execute("SELECT quantity FROM inventory WHERE item_id = 'brot'").fetchone()[0] == 1


def test_a_schema_13_save_gets_companions_and_corrections(tmp_path):
    path = tmp_path / "spiel.db"
    conn = db.connect(path)
    db.init_schema(conn)
    add_campaign(conn, CAMPAIGN)
    conn.executescript(AS_BEFORE + "ALTER TABLE npc DROP COLUMN follows; ALTER TABLE exchange DROP COLUMN corrections;"
                       " ALTER TABLE campaign DROP COLUMN setting; ALTER TABLE player DROP COLUMN circle;"
                       " ALTER TABLE player DROP COLUMN charge; ALTER TABLE player DROP COLUMN charge_at;"
                       " ALTER TABLE player DROP COLUMN burn; ALTER TABLE player DROP COLUMN storm_marks;"
                       " ALTER TABLE open_roll DROP COLUMN cast_json; DROP TABLE player_formula;"
                       " ALTER TABLE player DROP COLUMN demerits; DROP TABLE appointment; DROP TABLE day_summary;"
                       " DROP TABLE mark; DROP TABLE cup_winner; DROP TABLE thread_outcome; DROP TABLE talk;"
                       " DROP TABLE duel; ALTER TABLE player DROP COLUMN family;"
                       " ALTER TABLE npc DROP COLUMN gone; ALTER TABLE npc DROP COLUMN gone_why;"
                       " ALTER TABLE npc DROP COLUMN role; ALTER TABLE npc DROP COLUMN home; ALTER TABLE npc DROP COLUMN circle;"
                       " ALTER TABLE npc DROP COLUMN edges; ALTER TABLE player DROP COLUMN gender;"
                       " ALTER TABLE player DROP COLUMN away_pressed;"
                       " DROP TABLE body_condition; DROP TABLE deed; ALTER TABLE npc DROP COLUMN state; ALTER TABLE npc DROP COLUMN state_at;"
                       " ALTER TABLE npc DROP COLUMN origin; PRAGMA user_version = 13;")

    db.init_schema(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT setting FROM campaign").fetchone()[0] == "valar1"  # decision 254
    assert "follows" in {row[1] for row in conn.execute("PRAGMA table_info(npc)")}
    assert "corrections" in {row[1] for row in conn.execute("PRAGMA table_info(exchange)")}
    assert {"charge", "burn", "storm_marks"} <= {row[1] for row in conn.execute("PRAGMA table_info(player)")}  # 255
    assert conn.execute("SELECT COUNT(*) FROM player_formula").fetchone()[0] == 0
    assert conn.execute("SELECT campaign_id FROM campaign").fetchone()[0] == CAMPAIGN
    conn.close()
