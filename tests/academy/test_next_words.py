"""What the player might say or do next comes out of the story's last lines (decision 414). Runs with VALAR_SETTING=academy."""

import io
import json
import re
import sqlite3
from html import unescape

import pytest

from tests.academy.test_academy import CAMPAIGN, CONTENT, PLAYER, conn, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport, chat
from valar import apply, cli, db, nexts, webview
from valar.gm import Idea

LAST = '[[Ida Kessler]]“Meet me in the common room at noon.”'


def say(text, *ideas, roll=None):
    return chat(json.dumps({"text": text, "changes": [], "roll": roll, "ideas": [{"kind": kind, "text": words} for kind, words in ideas]}))


def shown(conn):
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT)
    row = webview.render_ideas(session, session.status(), True)
    return [(unescape(fill), art, " ".join(unescape(re.sub(r"<[^>]+>", " ", rest)).split()))
            for fill, art, rest in re.findall(r'data-eingabe="([^"]*)" data-art="(\w+)">(.*?)</button>', row)]


def beside_ida(conn):
    conn.execute("UPDATE player SET location_id = 'library'")
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")
    conn.commit()


def test_the_storyteller_writes_them_and_the_page_shows_them_as_answers(conn):
    beside_ida(conn)
    transport = FakeTransport(say(f"Ida lays down her quill. {LAST}", ("speech", "“At noon, then.”"), ("speech", "Why not now?"), ("action", "I pick up her quill.")))
    result = teller(conn, transport).play("t1", "I ask Ida about the trick.")

    assert result.ideas == (Idea(kind="rede", text="At noon, then."), Idea(kind="rede", text="Why not now?"), Idea(kind="handlung", text="I pick up her quill."))
    assert shown(conn) == [("At noon, then.", "rede", "To Ida “At noon, then.”"), ("Why not now?", "rede", "To Ida “Why not now?”"),
                           ("I pick up her quill.", "handlung", "I pick up her quill.")]
    assert shown(conn) == shown(conn)  # they stand in the save: the same after a reload


def test_they_are_asked_for_after_the_story(conn):
    transport = FakeTransport(say("Rain runs down the glass."))
    teller(conn, transport).play("t1", "I look out of the window.")
    body = transport.requests[0]["body"]
    assert nexts.TASK in body["messages"][-1]["content"]
    asked = list(body["response_format"]["json_schema"]["schema"]["properties"])
    assert asked.index("ideas") > asked.index("text") and asked[-1] == "ideas"  # measured: written first, the player waits for them (321)


def test_switched_off_none_are_asked_for_and_none_shown(conn, monkeypatch):
    beside_ida(conn)
    monkeypatch.setattr(nexts, "ON", False)
    transport = FakeTransport(say(LAST, ("speech", "At noon, then.")))
    assert teller(conn, transport).play("t1", "I ask Ida about the trick.").ideas == ()
    body = transport.requests[0]["body"]
    assert "ideas" not in body["messages"][-1]["content"] and "ideas" not in body["response_format"]["json_schema"]["schema"]["properties"]
    assert shown(conn) == []


@pytest.mark.parametrize("kind, text, kept", [
    ("speech", "Ida, is that true?", "Ida, is that true?"),
    ("speech", "What does Wendel say to that?", None),  # nobody spoke of Wendel
    ("speech", "“I will,” I say.", "I will"),
    ("speech", "[[Ida Kessler]]Noon it is.", "Noon it is."),
    ("speech", "Who said “noon”?", "Who said “noon”?"),
    ("speech", "Meet me in the common room at noon.", None),  # Ida's own words
    ("speech", "…", None),
    ("action", "You take the quill.", None),
    ("action", "I ask Wendel Pfaff to come along.", None),
    ("action", "I take the quill.", "I take the quill."),
])
def test_what_does_not_fit_the_text_is_left_out(kind, text, kept):
    idea = type("Given", (), {"kind": kind, "text": text})()
    found = nexts.usable([idea], f"Ida lays down her quill. {LAST}", ["Ida Kessler", "Wendel Pfaff"])
    assert [one.text for one in found] == ([kept] if kept else [])


def test_before_a_roll_there_are_none_and_its_outcome_brings_its_own(conn):
    beside_ida(conn)
    roll = {"skill": "Persuasion", "difficulty": "average", "against": None, "reason": "talking her round"}
    transport = FakeTransport(say("Ida frowns at your outstretched hand.", ("speech", "Please, Ida."), roll=roll),
                              say("[[Ida Kessler]]“Take it, then.” She pushes the book across.", ("speech", "I owe you one.")))
    master = teller(conn, transport)
    assert master.play("t1", "I try to talk Ida into lending me her book.").ideas == () and shown(conn) == []
    assert conn.execute("SELECT ideas FROM exchange").fetchone()[0] == ""
    master.roll("t2", 19)
    assert shown(conn) == [("I owe you one.", "rede", "To Ida “I owe you one.”")]


def test_someone_without_a_name_is_answered_as_they_are_called(conn):
    transport = FakeTransport(say('A man coils a rope. [[the fisherman]]“Keep clear of that ring.”', ("speech", "I can haul rope.")))
    teller(conn, transport).play("t1", "I watch the boats.")
    assert shown(conn) == [("I can haul rope.", "rede", "To the fisherman “I can haul rope.”")]


def test_whoever_has_left_gets_no_answer(conn):
    beside_ida(conn)
    teller(conn, FakeTransport(say(f"{LAST} She goes.", ("speech", "Wait!"), ("action", "I follow her.")))).play("t1", "I nod to Ida.")
    conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = 'kessler'")
    assert shown(conn) == [("I follow her.", "handlung", "I follow her.")]


def test_a_story_rewritten_by_hand_has_no_old_suggestions(conn):
    beside_ida(conn)
    teller(conn, FakeTransport(say(LAST, ("speech", "At noon, then.")))).play("t1", "I ask Ida about the trick.")
    conn.commit()
    assert apply.edit_narration(conn, CAMPAIGN, PLAYER, "t1", "The library is empty.") and shown(conn) == []


@pytest.mark.parametrize("kept", ["", "[", "{}", "[1]", '[["rede"]]', '[["befehl", "x"]]', '[["rede", 5]]', "null"])
def test_what_cannot_be_read_shows_nothing(kept):
    assert nexts.unpacked(kept) == []


def test_their_words_stay_text_on_the_page(conn):
    beside_ida(conn)
    teller(conn, FakeTransport(say(LAST, ("speech", '<img src=x onerror="alert(1)">')))).play("t1", "I ask Ida about the trick.")
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT)
    row = webview.render_ideas(session, session.status(), True)
    assert "<img" not in row and "&lt;img" in row


def test_a_save_from_before_gets_the_columns(tmp_path):
    save = sqlite3.connect(tmp_path / "old.db", isolation_level=None)
    db.init_schema(save)
    save.executescript("ALTER TABLE exchange DROP COLUMN ideas; ALTER TABLE exchange DROP COLUMN sight; PRAGMA user_version = 49;")
    db.init_schema(save)
    assert {"ideas", "sight"} <= {row[1] for row in save.execute("PRAGMA table_info(exchange)")}
    assert save.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
