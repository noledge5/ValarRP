"""A fresh start for every save from before the open world, and a selection that opens whatever a save holds
(decision 365)."""

import io
import random
import sqlite3
from contextlib import closing
from wsgiref.util import setup_testing_defaults

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from valar import character, db, queries, rewind, web
from valar.content import CONTENT


def get(app, path, query=""):
    environ = {"PATH_INFO": path, "QUERY_STRING": query, "wsgi.errors": io.StringIO()}
    setup_testing_defaults(environ)
    environ["HTTP_HOST"] = "localhost"
    status = []
    body = b"".join(app(environ, lambda s, h, *a: status.append(s)))
    return status[0], body.decode()


def app_with_save(tmp_path, conn, where=None):  # the fixture's save is the app's
    if where:
        conn.execute("UPDATE player SET location_id = ?", (where,))
    return web.App(tmp_path, campaign_id=CAMPAIGN)


def test_a_save_from_before_starts_afresh_and_stays_as_a_file(tmp_path, conn):
    path = tmp_path / web.DB_FILE
    conn.execute(f"PRAGMA user_version = {db.FRESH_START - 1}")
    conn.close()
    rewind.keep(path, PLAYER, rewind.Draft(text="look", kind="handlung"))
    app = web.App(tmp_path)
    with closing(db.connect(path)) as now:
        assert now.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert not now.execute("SELECT 1 FROM player").fetchone()
    old = list(tmp_path.glob(f"spiel-v{db.FRESH_START - 1}-*.db"))
    assert len(old) == 1
    with closing(sqlite3.connect(old[0])) as kept:
        assert kept.execute("SELECT player_id FROM player").fetchone()[0] == PLAYER
    assert rewind.count(path, PLAYER) == 0  # an old input taken back would bring the old save back
    assert get(app, "/")[0].startswith("303")
    web.App(tmp_path)  # the next start leaves the new save alone
    assert len(list(tmp_path.glob("spiel-v*.db"))) == 1


def test_a_character_at_a_place_the_world_lost_still_opens(tmp_path, conn):
    app = app_with_save(tmp_path, conn, "a_place_of_an_older_world")
    assert get(app, "/")[0].startswith("200")
    for tab in ("status", "karte", "umsehen", "leute", "notizen"):
        status, page = get(app, f"/spiel/{PLAYER}", f"zeige={tab}")
        assert status.startswith("200"), (tab, page[-300:])


def test_one_broken_character_does_not_close_the_selection(tmp_path, conn, monkeypatch):
    app = app_with_save(tmp_path, conn)

    def broken(*args, **kwargs):
        raise KeyError("lost")

    monkeypatch.setattr(queries, "status", broken)
    status, page = get(app, "/")
    assert status.startswith("200") and f"/figur/{PLAYER}/loeschen" in page and "cannot be read" in page
    status, page = get(app, f"/spiel/{PLAYER}")
    assert status.startswith("500") and "KeyError" in page and "test_fresh_start.py" in page and "lost" not in page


def test_a_rolled_character_has_a_name_of_its_own():
    first = character.random_sheet(CONTENT, random.Random(1))
    assert character.random_sheet(CONTENT, random.Random(1), taken={first.player_id}).name != first.name
