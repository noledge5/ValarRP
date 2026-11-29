"""Backups, invariants and the fixes the long-run harness found (decision 263)."""

from datetime import datetime

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, turn, where  # noqa: F401 (fixture)
from valar import backup, db, invariants
from valar.models import JoinCircle, Move, PassTime, Sleep


def test_a_backup_is_made_once_a_day_and_old_ones_go(tmp_path):
    save = tmp_path / "spiel.db"
    with db.connect(save) as c:
        db.init_schema(c)
    assert backup.daily(tmp_path / "none.db", datetime(2026, 1, 1)) is None
    first = backup.daily(save, datetime(2026, 1, 1, 9))
    assert first is not None and first.exists()
    assert backup.daily(save, datetime(2026, 1, 1, 23)) is None
    for day in range(2, 2 + backup.KEEP + 3):
        backup.daily(save, datetime(2026, 1, day))
    kept = backup.copies(save)
    assert len(kept) == backup.KEEP and kept[0].name == f"spiel-2026-01-{1 + backup.KEEP + 3:02d}.db"


def test_a_restore_keeps_the_save_it_replaces(tmp_path):
    save = tmp_path / "spiel.db"
    with db.connect(save) as c:
        db.init_schema(c)
        c.execute("CREATE TABLE marker (x INTEGER)")
    copy = backup.daily(save, datetime(2026, 1, 1))
    with db.connect(save) as c:
        c.execute("DROP TABLE marker")
    kept = backup.restore(copy, save, datetime(2026, 1, 2, 8))
    with db.connect(save) as c:
        assert c.execute("SELECT name FROM sqlite_master WHERE name = 'marker'").fetchone() is not None
    assert kept.exists()


def test_a_fresh_campaign_breaks_no_invariant(conn):
    assert invariants.check(conn, CAMPAIGN) == []
    conn.execute("UPDATE npc SET location_id = 'nowhere' WHERE npc_id = 'pfaff'")
    assert any("unknown place" in p for p in invariants.check(conn, CAMPAIGN))


def test_companions_go_where_the_character_is_sent_and_part_at_night(conn):
    turn(conn, "c0", JoinCircle(circle_id="farsight"))
    conn.execute("UPDATE npc SET follows = ?, location_id = 'ferry_landing' WHERE npc_id = 'pfaff'", (PLAYER,))
    conn.commit()
    turn(conn, "c1", Move(destination_id="sturmfels"))
    assert where(conn, "pfaff") == "sturmfels"
    assert turn(conn, "c2", Sleep()).status == "accepted"
    assert conn.execute("SELECT follows FROM npc WHERE npc_id = 'pfaff'").fetchone()[0] is None
    assert invariants.check(conn, CAMPAIGN) == []


def test_waiting_almost_a_day_is_allowed():
    assert PassTime(minutes=23 * 60).minutes == 23 * 60
    with pytest.raises(ValueError):
        PassTime(minutes=24 * 60)
