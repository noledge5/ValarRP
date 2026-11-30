"""Taking an input back, rewriting the story, notes to the game master (decision 275)."""

import json
import sqlite3

from tests.helpers import CAMPAIGN, add_player, chat, location, set_game_minutes
from tests.test_web import (  # noqa: F401 (fixtures)
    PLAYER, SHEET, TO_TOWN, Browser, data_dir, decide, game_db, make_app, tell, test_wiki,
)
from tests.helpers import FakeTransport
from valar import rewind, web
from valar.content import BOOMTOWN, GUILD_HALL


def play(browser, text, **extra):
    page = browser.get(f"/spiel/{PLAYER}")
    return browser.post(f"/spiel/{PLAYER}", {"request_id": page.request_id(), "eingabe": text, **extra})


def fresh(data_dir):
    conn = sqlite3.connect(data_dir / web.DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def test_taking_back_undoes_the_input_and_puts_the_text_back(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Du gehst in die Stadt."))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    play(browser, "Ich gehe in die Stadt.")
    assert location(fresh(data_dir)) == BOOMTOWN
    page = browser.get(f"/spiel/{PLAYER}")
    assert "Take back (1)" in page.text

    form = page.text[page.text.index('action="/spiel/' + PLAYER + '/zurueck"'):]
    token = form[form.index('value="') + 7:form.index('value="') + 7 + 36]
    back = browser.post(f"/spiel/{PLAYER}/zurueck", {"request_id": token})
    assert back.code in (302, 303)
    after = fresh(data_dir)
    assert location(after) == GUILD_HALL
    assert after.execute("SELECT COUNT(*) FROM exchange").fetchone()[0] == 0
    page = browser.get(f"/spiel/{PLAYER}", query="ok=zurueck")
    assert ">Ich gehe in die Stadt.</textarea>" in page.text and "Taken back." in page.text
    assert "Take back (" not in page.text  # nothing left to take back

    again = browser.post(f"/spiel/{PLAYER}/zurueck", {"request_id": token})  # a double tap takes back once
    assert again.code in (302, 303) and rewind.count(data_dir / web.DB_FILE, PLAYER) == 0


def test_a_repeated_request_leaves_no_second_copy(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Du gehst in die Stadt."))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    page = browser.get(f"/spiel/{PLAYER}")
    form = {"request_id": page.request_id(), "eingabe": "Ich gehe."}
    browser.post(f"/spiel/{PLAYER}", form)
    browser.post(f"/spiel/{PLAYER}", form)  # the phone sent it again (decision 274)
    assert rewind.count(data_dir / web.DB_FILE, PLAYER) == 1


def test_an_input_that_leaves_no_turn_leaves_no_copy(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport()))
    play(browser, "!look")  # a command, no turn of the game master
    assert rewind.count(data_dir / web.DB_FILE, PLAYER) == 0


def test_the_story_can_be_rewritten_and_the_model_reads_the_new_version(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Ein Wolf springt dich an."), decide(TO_TOWN), tell("Weiter."))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    play(browser, "Ich gehe in die Stadt.")
    turn = fresh(data_dir).execute("SELECT request_id FROM exchange").fetchone()["request_id"]
    page = browser.get(f"/spiel/{PLAYER}")
    assert 'action="/spiel/' + PLAYER + '/erzaehlung"' in page.text
    done = browser.post(f"/spiel/{PLAYER}/erzaehlung",
                        {"request_id": page.request_id(), "zug": turn, "text": "Ein Hase hoppelt vorbei.\r\n\r\nSonst nichts."})
    assert done.code in (302, 303)
    assert fresh(data_dir).execute("SELECT narration FROM exchange").fetchone()["narration"] == "Ein Hase hoppelt vorbei.\n\nSonst nichts."
    play(browser, "Ich schaue mich um.")
    sent = json.dumps(transport.requests[-2]["body"]["messages"], ensure_ascii=False)
    assert "Ein Hase hoppelt vorbei." in sent and "Ein Wolf springt" not in sent
    bad = browser.post(f"/spiel/{PLAYER}/erzaehlung", {"request_id": page.request_id(), "zug": turn, "text": "  "})
    assert bad.code == 400


def test_a_note_to_the_game_master_goes_as_the_author_not_the_character(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Die Nacht bleibt still."))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    play(browser, "Es ist noch Nacht, ich bin noch nicht im Bett.", art="regie")
    stored = fresh(data_dir).execute("SELECT player_input FROM exchange").fetchone()["player_input"]
    assert stored == "Author's note: Es ist noch Nacht, ich bin noch nicht im Bett."
    assert "Author's note: Es ist noch Nacht" in json.dumps(transport.requests[0]["body"]["messages"], ensure_ascii=False)
    page = browser.get(f"/spiel/{PLAYER}")
    assert "Note to the game master" in page.text and "Author&#x27;s note:" not in page.text


def test_a_new_character_starts_a_game_of_its_own(game_db, data_dir, test_wiki):  # decision 276
    set_game_minutes(game_db, 5 * 24 * 60)  # the first character is on day 6
    game_db.commit()
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport(), settings=False))
    created = browser.post("/erschaffen", SHEET)
    assert created.code in (302, 303)
    conn = fresh(data_dir)
    games = dict(conn.execute("SELECT player_id, campaign_id FROM player").fetchall())
    assert games[PLAYER] == CAMPAIGN and games["grete-mueller"] == "game-grete-mueller"
    minutes = dict(conn.execute("SELECT campaign_id, game_minutes FROM campaign").fetchall())
    assert minutes[CAMPAIGN] == 5 * 24 * 60 and minutes["game-grete-mueller"] < 24 * 60  # day 1 for the new one
    people = conn.execute("SELECT COUNT(*) FROM npc WHERE campaign_id = 'game-grete-mueller'").fetchone()[0]
    assert people == conn.execute("SELECT COUNT(*) FROM npc WHERE campaign_id = ?", (CAMPAIGN,)).fetchone()[0]
    index = browser.get("/").text
    assert "day 6" in index and "day 1" in index
    assert browser.get("/spiel/grete-mueller").code == 200 and browser.get(f"/spiel/{PLAYER}").code == 200
    again = browser.post("/erschaffen", SHEET)  # the same name twice is still refused
    assert again.code == 400 and "already a character" in again.text


def test_a_character_can_be_deleted_and_its_sheet_used_again(game_db, data_dir, test_wiki):  # decision 278
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport(), settings=False))
    assert browser.post("/erschaffen", SHEET).code in (302, 303)
    page = browser.get("/").text
    assert "Options" in page and "Start over with the same sheet" in page
    assert browser.post("/figur/grete-mueller/loeschen", {"dann": "weg"}).code == 400  # not ticked
    gone = browser.post("/figur/grete-mueller/loeschen", {"sicher": "1", "dann": "weg"})
    assert gone.code in (302, 303)
    conn = fresh(data_dir)
    assert conn.execute("SELECT COUNT(*) FROM player WHERE player_id = 'grete-mueller'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM campaign WHERE campaign_id = 'game-grete-mueller'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM npc WHERE campaign_id = 'game-grete-mueller'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM player WHERE player_id = ?", (PLAYER,)).fetchone()[0] == 1
    assert list((data_dir / "backups").glob("deleted-grete-mueller-*.db"))
    assert browser.get("/spiel/grete-mueller").code == 404
    form = browser.get("/erschaffen").text
    assert "Saved characters (1)" in form
    # decision 286: a form inside the sheet closed it early, and the browser sent nothing after the saved list
    sheet = form[form.index('<form method="post" action="/erschaffen"'):]
    sheet = sheet[:sheet.index("</form>")]
    assert "<form" not in sheet[1:] and 'class="abschicken"' in sheet and 'form="vergessen-0"' in sheet
    assert 'id="vergessen-0"' in form
    again = browser.get("/erschaffen", "vorlage=grete-mueller").text
    assert 'value="Grete Müller"' in again
    assert browser.post("/erschaffen", SHEET).code in (302, 303)  # the same name is free again


def test_deleting_one_of_two_in_a_shared_game_keeps_the_world(game_db, data_dir, test_wiki):  # decision 278
    add_player(game_db, "zweite")
    game_db.commit()
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport(), settings=False))
    assert browser.post("/figur/does-not-exist/loeschen", {"sicher": "1"}).code == 404
    saved = browser.post(f"/figur/{PLAYER}/vorlage", {})
    assert saved.code in (302, 303) and "Sheet saved" in browser.get("/").text
    restart = browser.post(f"/figur/{PLAYER}/loeschen", {"sicher": "1", "dann": "neu"})
    assert restart.code in (302, 303) and "vorlage=" in restart.headers.get("Location", "")
    conn = fresh(data_dir)
    assert [row[0] for row in conn.execute("SELECT player_id FROM player")] == ["zweite"]
    assert conn.execute("SELECT COUNT(*) FROM campaign WHERE campaign_id = ?", (CAMPAIGN,)).fetchone()[0] == 1
