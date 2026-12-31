"""The page after the author's picture (decision 381). Runs with VALAR_SETTING=academy."""

import io
import re

from tests.academy.test_academy import CAMPAIGN, CONTENT, PLAYER, conn  # noqa: F401 (fixture)
from valar import cli, webview


def session(conn):
    return cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT)


def told(conn, narration, n=1):
    conn.execute("INSERT INTO exchange (campaign_id, player_id, request_id, player_input, narration) VALUES (?, ?, ?, 'I look up.', ?)",
                 (CAMPAIGN, PLAYER, f"r{n}", narration))


def ideas(conn, with_master=True):
    s = session(conn)
    return webview.render_ideas(s, s.status(), with_master)


def standing(conn, *people):
    conn.execute("UPDATE player SET location_id = 'storm_hall'")
    conn.execute("UPDATE npc SET location_id = 'library'")
    for npc_id in people:
        conn.execute("UPDATE npc SET location_id = 'storm_hall' WHERE npc_id = ?", (npc_id,))
    s = session(conn)
    return {npc.npc_id: npc.name for npc in s.look().npcs}


def test_the_head_shows_values_as_lines_without_inline_styles(conn):
    status = session(conn).status()
    half = status.model_copy(update={"magic": status.magic.model_copy(update={"charge": 3, "cap": 6}), "level_ups": 4, "money_pennies": 0,
                                     "condition": status.condition.model_copy(update={"awake_hours": 12, "exhaustion": 0})})
    head = webview.render_situation(half, "/spiel/x", circle="farsight")

    bars = dict(re.findall(r'<li class="w-(\w+)".*?<rect class="stand" width="(\d+)"', head))
    assert bars == {"ladung": "50", "ruhe": "75", "stufe": "40"} and "3/6" in head and "0 Pf" in head
    assert "style=" not in head and 'data-circle="farsight"' in head
    spent = half.model_copy(update={"condition": half.condition.model_copy(update={"awake_hours": 400, "exhaustion": 4})})
    assert 'class="w-ruhe" data-k="erschoepfung"' in (tired := webview.render_situation(spent, "/")) and 'class="stand" width="0"' in tired


def test_a_name_from_the_player_stays_text_in_the_head(conn):
    status = session(conn).status().model_copy(update={"name": '<script>alert("x")</script>'})
    head = webview.render_situation(status, "/spiel/x")
    assert "<script" not in head and "&lt;script&gt;" in head


def test_without_ideas_whoever_spoke_last_can_be_answered(conn):  # decision 414
    here = standing(conn, "pfaff", "kessler")
    assert ideas(conn) == ""  # nothing told yet
    told(conn, f'{here["pfaff"]} laughs. [[{here["kessler"]}]]"Sit down."\n\n{here["pfaff"]} sits.')

    row = ideas(conn)

    assert "Answer Ida" in row and 'data-eingabe="Ida, "' in row and 'data-art="rede"' in row  # who spoke last, not who was named last
    assert row.count("<li>") == row.count("data-eingabe=") == row.count("<button") == row.count('type="button"') == 1
    assert ideas(conn) == row  # the same after a reload
    assert ideas(conn, with_master=False) == ""


def test_nothing_is_suggested_out_of_the_situation_alone(conn):  # decision 414: no skills, no timetable, nobody who only stands about
    standing(conn, "pfaff", "kessler")
    told(conn, "Wendel Pfaff and Ida Kessler look up. Rain runs down the glass.")
    assert ideas(conn) == ""
    standing(conn)
    told(conn, '[[Wendel Pfaff]]"I am off." He goes.', 2)
    assert ideas(conn) == ""  # he has left


def test_a_story_begins_with_its_place_and_turns_get_a_card_where_it_changes(conn):
    standing(conn)
    told(conn, "The hall is empty.")
    s = session(conn)
    story = webview.render_story(s, "/spiel/x", undo="<i>undo</i>")
    assert story.count('class="ort-karte"') == 1 and "<h2 class=\"kapitel\"><span>Storm Hall</span></h2>" in story
    assert story.index("ort-karte") < story.index("The hall is empty.") and story.count("<i>undo</i>") == 1


def test_a_speaker_wears_circle_and_role(conn):
    people = webview.speaking_people(session(conn))
    page = webview.render_narration('[[Wendel Pfaff]]"Bread?"', people)
    assert re.search(r'<b class="wer">Wendel Pfaff <small class="rolle">Wardstone, first-year</small></b>|'
                     r'<b class="wer">Wendel Pfaff</b> <small class="rolle">Wardstone, first-year</small>', page), page


def test_the_help_lists_every_command():
    page = webview.render_help(True)
    assert page.count("<dt>") == page.count("<dd>") >= 20 and "<dd></dd>" not in page and "<dt>roll NUMBER</dt><dd>enter your own d20 roll, 1 to 20</dd>" in page
