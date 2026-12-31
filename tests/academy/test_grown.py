"""The world grows in play (decision 289): places the story imagines, lore it sets down, waiting the player asks for.

Runs with VALAR_SETTING=academy."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, clock, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_threads import at, seen, setup
from tests.helpers import FakeTransport, AS_BEFORE
from valar import db, places, recall
from valar.content import CONTENT
from valar.models import IntroduceNpc, KeepLore, Move, OpenPlace

LATRINE = {"type": "move", "to": "Farsight latrines", "near": None,
           "new_place": "A cold stone washroom at the end of the tower passage, with a row of wooden stalls."}


def here(conn):
    return conn.execute("SELECT location_id FROM player").fetchone()[0]


def grown(conn):
    return conn.execute("SELECT location_id, parent_id, name FROM grown_place").fetchall()


def test_the_toilet_off_the_common_room_grows_and_stays(conn):
    setup(conn, "farsight_room", at(3, 20))
    transport = FakeTransport(story("You slip out into the passage and push open the latrine door at its end.",
                                    [LATRINE]))
    result = teller(conn, transport).play("r1", "I go to the toilet")
    assert not result.corrections
    [(key, parent, name)] = [tuple(row) for row in grown(conn)]
    assert (here(conn), parent, name) == (key, "farsight_room", "Farsight latrines")
    assert clock(conn).time == "20:02"  # a short way off the common room
    text = seen(conn)
    assert "Farsight latrines (off Farsight Common Room): A cold stone washroom" in text
    assert "Farsight Common Room (2 min)" in text  # the way back
    back = turn(conn, "b", Move(destination_id="farsight_room"))
    assert back.status == "accepted"
    transport = FakeTransport(story("You go back down the passage to the latrines, the lantern still burning there.",
                                    [{"type": "move", "to": "Farsight latrines", "new_place": "A washroom.",
                                      "near": None}]))
    teller(conn, transport).play("r2", "I go to the toilet again")
    assert here(conn) == key and len(grown(conn)) == 1  # the same place, not a second one


def test_without_a_new_place_an_unknown_name_is_still_no_place(conn):
    setup(conn, "farsight_room", at(3, 20))
    transport = FakeTransport(story("You go down the passage toward the far end of the tower and its doors.",
                                    [{"type": "move", "to": "Farsight latrines"}]))
    result = teller(conn, transport).play("r1", "I go to the toilet")
    assert here(conn) == "farsight_room" and not grown(conn)
    assert any("there is no such place" in c for c in result.corrections)


def test_a_grown_place_hangs_off_a_written_place_only(conn):
    setup(conn, "farsight_room", at(3, 20))
    assert turn(conn, "g1", OpenPlace(name="Window seat", description="A deep stone sill.")).status == "accepted"
    nook = grown(conn)[0][0]
    turn(conn, "m1", Move(destination_id=nook))
    # from there, a second one hangs off the common room too, not off the first
    assert turn(conn, "g2", OpenPlace(name="Linen cupboard", description="Shelves of blankets.")).status == "accepted"
    assert {row[1] for row in grown(conn)} == {"farsight_room"}
    assert turn(conn, "g3", OpenPlace(name="Library", description="x")).reject_code == "place_known"
    assert turn(conn, "g4", OpenPlace(name="Window seat", description="x")).reject_code == "place_known"


def test_no_way_past_a_lock(conn):
    setup(conn, "library", at(3, 11))
    assert turn(conn, "g1", OpenPlace(name="Dusty niche", description="x", near="old_wing")).reject_code == "locked"
    # one made inside a locked place stays behind its lock for whoever comes from outside
    conn.execute("UPDATE player SET location_id = 'sealed_stacks'")
    assert turn(conn, "g2", OpenPlace(name="Reading carrel", description="A desk.")).status == "accepted"
    conn.execute("UPDATE player SET location_id = 'library'")
    conn.execute("DELETE FROM unlocked")
    result = turn(conn, "m1", Move(destination_id=grown(conn)[0][0]))
    assert result.status == "awaiting_roll" and "the brass padlock" in str(result.effects)


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_within_a_place_at_night_there_is_no_patrol(conn):
    setup(conn, "farsight_room", at(3, 23, 30))  # after curfew
    turn(conn, "g1", OpenPlace(name="Farsight latrines", description="A washroom."))
    nook = grown(conn)[0][0]
    assert turn(conn, "m1", Move(destination_id=nook)).status == "accepted"
    assert turn(conn, "m2", Move(destination_id="farsight_room")).status == "accepted"
    conn.execute("UPDATE player SET location_id = 'library'")  # coming home after curfew counts as coming home
    assert turn(conn, "m3", Move(destination_id=nook)).status == "accepted"
    # a place grown off the library is out in the corridors
    conn.execute("UPDATE player SET location_id = 'farsight_room'")
    turn(conn, "g2", OpenPlace(name="Map alcove", description="Old charts.", near="library"))
    alcove = next(row[0] for row in grown(conn) if row[1] == "library")
    assert turn(conn, "m4", Move(destination_id=alcove)).status == "awaiting_roll"


def test_room_runs_out(conn):
    setup(conn, "farsight_room", at(3, 20))
    for number in range(places.MAX_PER_PLACE):
        assert turn(conn, f"g{number}", OpenPlace(name=f"Nook {chr(65 + number)}", description="x")).status == "accepted"
    assert turn(conn, "gx", OpenPlace(name="One nook too many", description="x")).reject_code == "no_room"


def test_lore_is_kept_and_comes_back(conn):
    setup(conn, "farsight_room", at(3, 20))
    transport = FakeTransport(story("The hearth in the Farsight room has a crack across the mantel, old and black.",
                                    [{"type": "lore", "about": "Farsight Common Room",
                                      "text": "The mantel stone is cracked; Farsights touch it for luck before a test."}]))
    teller(conn, transport).play("r1", "I look at the hearth")
    assert conn.execute("SELECT about FROM lore").fetchone()[0] == "Farsight Common Room"
    assert "Set down earlier (true): Farsight Common Room: The mantel stone is cracked" in seen(conn)
    conn.execute("UPDATE player SET location_id = 'library'")
    assert "mantel stone" not in seen(conn)  # elsewhere only when the player's words touch it
    found = recall.recall(conn, CAMPAIGN, PLAYER, "touch the cracked mantel for luck",
                          start_minute=CONTENT.start_minute_of_day)
    assert any(hit.source == "lore" and "mantel" in hit.text for hit in found)
    assert turn(conn, "k2", KeepLore(about="x", text="The mantel stone is cracked; Farsights touch it for luck"
                                     " before a test.")).reject_code == "lore_known"


def test_lore_about_a_person_comes_with_them(conn):
    setup(conn, "library", at(3, 11))
    turn(conn, "p1", IntroduceNpc(template_id="student", name="Rosa Eck", description="A girl with a split lip."))
    turn(conn, "k1", KeepLore(about="Rosa", text="She sharpens a practice blade every night."))
    assert "Rosa: She sharpens a practice blade every night." in seen(conn)


def test_the_player_may_wait_out_an_event(conn):
    setup(conn, "storm_hall", at(1, 21))  # the Opening Feast; the character has a Circle
    transport = FakeTransport(story("The names go on and on, and the plates are cleared one by one.",
                                    [{"type": "time", "passes": "until_next", "at": None}]))
    result = teller(conn, transport).play("r1", "I wait for the feast to end")
    assert not result.corrections and clock(conn).time == "22:30"


def test_the_model_does_not_skip_an_event_on_its_own(conn):
    setup(conn, "storm_hall", at(1, 21))
    transport = FakeTransport(story("Rosamund grins across the table and passes you the bread basket.",
                                    [{"type": "time", "passes": "until_next", "at": None}]))
    result = teller(conn, transport).play("r1", "I eat my bread")
    assert clock(conn).time == "21:05" and result.corrections == ()  # nobody asked for it, so nobody is told (394)


def test_someone_known_who_is_elsewhere_is_no_correction(conn):
    setup(conn, "library", at(3, 11))
    turn(conn, "p1", IntroduceNpc(template_id="student", name="Bertram Quell", description="A boatman's boy."))
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE name = 'Bertram Quell'")
    transport = FakeTransport(story("You leave the library and its long tables behind and walk on alone.",
                                    [{"type": "joins", "who": "Bertram Quell"}]))
    result = teller(conn, transport).play("r1", "I walk on")
    assert not result.corrections


def test_an_older_save_gets_the_tables(tmp_path):
    connection = db.connect(tmp_path / "old.db")
    db.init_schema(connection)
    connection.executescript(AS_BEFORE + "DROP TABLE grown_place; DROP TABLE lore; ALTER TABLE npc DROP COLUMN edges;"
                             " DROP TABLE body_condition; DROP TABLE deed; ALTER TABLE npc DROP COLUMN state; ALTER TABLE npc DROP COLUMN state_at;"
                             " ALTER TABLE player DROP COLUMN gender; ALTER TABLE player DROP COLUMN away_pressed; ALTER TABLE npc DROP COLUMN origin; PRAGMA user_version = 28;")  # 31: decision 293
    db.init_schema(connection)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert connection.execute("SELECT count(*) FROM grown_place").fetchone()[0] == 0
    connection.close()
