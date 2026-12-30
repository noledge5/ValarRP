"""Interface 2.0 (decision 408): what the server tells the page, so that it can move. Runs with VALAR_SETTING=academy."""

import io
import json
import re
from types import SimpleNamespace

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from tests.test_streaming import StreamingTransport, events
from tests.test_web import SETTINGS, Browser
from valar import cli, sheet, sky, web, webview
from valar.content import CONTENT

IDA = [SimpleNamespace(npc_id="kessler", name="Ida Kessler", circle="farsight", role="first-year"),
       SimpleNamespace(npc_id="pfaff", name="Wendel Pfaff", circle="wells", role="first-year")]


# --- the sky ---

@pytest.mark.parametrize("weather, kind", [
    ("Clear, cold autumn sky", "clear"), ("Steady rain lashing the towers", "rain"), ("Heavy storm, lightning over the lake", "storm"),
    ("Dry lightning, no rain", "lightning"), ("Snowstorm from the north", "snow"), ("Sandstorm", "dust"), ("Sleet", "sleet"),
    ("Thick fog over the lake", "fog"), ("Windless and clear", "clear"), ("Dry cold, without wind", "clear"), ("", "clear")])
def test_the_weather_of_the_game_becomes_a_sky(weather, kind):
    assert sky.kind(weather) == kind


def test_the_light_follows_the_sun_of_the_season():
    assert [sky.light(60 * hour, "winter") for hour in (3, 8, 12, 15, 17)] == ["night", "dawn", "day", "dusk", "night"]
    assert sky.light(17 * 60, "summer") == "day" and sky.light(17 * 60, "autumn") == "dusk"


def test_only_a_roof_keeps_the_weather_out():
    assert " data-dach" in sky.attrs(CONTENT, "library", "rain", 1, "12:00")
    assert sky.attrs(CONTENT, "ferry_landing", "rain", 1, "12:00") == ' data-himmel="rain" data-licht-steht="day"'


# --- the story while it is written ---

def test_a_story_half_written_is_set_like_the_finished_one():
    assert webview.render_live("The rain stops.\n\n[[Ida Kes", IDA) == "<p>The rain stops.</p>"  # half a mark is not shown
    half, whole = (webview.render_live(text, IDA) for text in ("[[Ida Kessler]]“You are la", "[[Ida Kessler]]“You are late.”"))
    assert "“You are la”" in half and "<b" in half  # the bubble stands from its first word, its quotation closed
    assert half.replace("You are la”", "You are late.”") == whole == webview.render_narration("[[Ida Kessler]]“You are late.”", IDA)


def test_what_the_model_writes_stays_text_while_it_streams():
    shown = webview.render_live('<img src=x onerror="x">\n\n[[Ida Kessler]]“<script>alert(1)', IDA)
    assert "<img src=x" not in shown and "<script" not in shown and "&lt;script&gt;" in shown


def test_a_story_that_cannot_be_set_is_shown_as_words(monkeypatch):
    monkeypatch.setattr(webview, "render_live", lambda *_: 1 / 0)
    assert web.story_so_far("The rain", []) == {"text": "The rain", "html": ""}


def test_whoever_goes_on_speaking_is_not_introduced_again():
    said = webview.render_narration("[[Ida Kessler]]“You are late.” She does not look up. “I saved you half.”\n\n[[Wendel Pfaff]]“Me too.”", IDA)
    speeches = re.findall(r'<div class="(rede[^"]*)"', said)
    assert speeches == ["rede", "rede weiter", "rede"]
    assert said.count("aria-label=\"Ida Kessler") == 1 and 'class="wer nur-ton">Ida Kessler' in said  # a screen reader still hears who


# --- the roll ---

def test_a_roll_is_a_die_with_its_number():
    line = webview.render_die_line("d20 14 -2 = 12 against DC 20: failure")
    assert 'class="wurf-folge schlecht-gewuerfelt"' in line and ">14</text>" in line and "<b>Failure</b>" in line
    assert "<small>d20 14 − 2 = 12 against DC 20</small>" in line
    best = webview.render_die_line("d20 20 +3 = 23 against DC 15: critical success, +1 skill point")
    assert 'class="wurf-folge gut besonders"' in best and "<b>Critical success</b>, +1 skill point" in best
    assert webview.render_die_line("Money received: 3 Groschen") == ""


OPEN = {"open": True, "costs": True, "why": "he may say no"}
ROLL = {"skill": "Persuasion", "difficulty": "average", "against": None, "reason": "talking the ferryman round"}


@pytest.fixture
def play(conn, tmp_path):  # noqa: F811
    """Plays through the page: what the character does and what the model answers, streamed as the page asks for it."""
    (tmp_path / web.SETTINGS_FILE).write_text(SETTINGS.replace('"two_calls"', '"one_call"'))
    transport = StreamingTransport()
    app = web.App(tmp_path, campaign_id=CAMPAIGN, transport=transport, environ={"FREI_KEY": "k"})
    app.aside = False
    browser = Browser(app)

    def turn(answer, **said):
        transport.replies.append(answer)
        form = browser.get(f"/spiel/{PLAYER}")
        sent = {"request_id": form.request_id(), **said}
        return events(browser.call("POST", f"/spiel/{PLAYER}/zug", sent, headers={"HTTP_ACCEPT": "text/event-stream"}).text)

    turn.browser = browser
    yield turn
    webview.OWN_PICTURES = None


def test_how_the_roll_came_out_arrives_before_the_story(play):
    asked = play(story("You lean closer and lower your voice.", roll=ROLL, die=OPEN), eingabe="I try to talk the ferryman round.")
    assert [kind for kind, _ in asked if kind == "check"] == []  # nothing has been rolled yet
    told = play(story("He shrugs and unties the boat."), wurf="19")
    kinds = [kind for kind, _ in told]
    assert kinds.count("check") == 1 and kinds.index("check") < kinds.index("text") and kinds[-1] == "done"
    check = json.loads(told[kinds.index("check")][1])
    assert check["die"] == 19 and check["total"] == 19 + check["bonus"] and check["won"] == (check["total"] >= check["dc"])
    words = [json.loads(data) for kind, data in told if kind == "text"]
    assert words[-1]["html"] == "<p>He shrugs and unties the boat.</p>"


def test_a_routine_needs_no_die():
    from valar.models import CheckResult
    routine = CheckResult(die=None, bonus=9, total=19, dc=10, outcome="success", ticks=0, skill_points=0)
    assert web.shown_check(routine) == {}


# --- arriving ---

def test_wherever_the_story_leads_its_place_is_shown_and_stays(play):
    """A move the storyteller proposed is a step of its own; before 408 it had no card, and was gone from the page's list of
    consequences when the page was loaded again."""
    told = play(story("The tables are being laid.", [{"type": "move", "to": "Great Hall"}]), eingabe="I go to the Great Hall.")
    now = json.loads(told[-1][1])["teile"]
    later = play.browser.get(f"/spiel/{PLAYER}").text
    for page in (now["verlauf"], later):
        assert 'class="ort-karte" data-ort="storm_hall"' in page and "Arrived: Storm Hall. New scene." in page
    assert 'data-ort="storm_hall"' in now["kulisse"] and "data-dach" in now["kulisse"]


def test_the_steps_of_a_turn_are_not_mixed_up_with_another_turn(conn):  # noqa: F811
    for request in ("t1", "t10"):
        teller(conn, FakeTransport(story("You walk on, and the door falls shut behind you.", [{"type": "move", "to": "Great Hall" if request == "t1" else "Library"}]))).play(
            request, "I walk on.")
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN)
    places = [[e.location_id for _, step in webview.steps_of(session, request) for e in step.effects if e.type == "enter_location"]
              for request in ("t1", "t10")]
    assert places == [["storm_hall"], ["library"]]


# --- the pages ---

def test_the_head_says_what_the_page_counts(play):
    head = play.browser.get(f"/spiel/{PLAYER}").text
    assert re.search(r'<span class="uhr" data-uhr>\d\d:\d\d</span>', head) and re.search(r'data-wert="\d+" data-muenzen="G:\d+,Gr:\d+,Pf:1"', head)


def test_the_day_shows_where_now_is(play, conn):  # noqa: F811
    page = play.browser.get(f"/spiel/{PLAYER}").text
    now = page.index('<li class="nun"')
    assert page[:now].count('class="zeit"') + page[now:].count('class="zeit"') > 3 and page.count('<li class="nun"') == 1


def test_the_crystal_has_a_corner_for_each_attribute():
    shape = sheet.crystal({"STR": 18, "DEX": 6, "CON": 12, "INT": 12, "WIS": 12, "CHA": 12})
    corners = re.search(r'class="schliff" points="([^"]+)"', shape)[1].split()
    assert len(corners) == 6 and corners[0] == "100.0,30.0"  # the strongest reaches the rim, straight up
    assert "NaN" not in sheet.crystal({"STR": 30, "DEX": 0, "CON": 12, "INT": 12, "WIS": 12, "CHA": 12})


def test_the_first_page_begins_where_the_story_stopped(play):
    play(story("The rain stops. Somebody laughs."), eingabe="I listen.")
    page = play.browser.get("/").text
    assert 'class="himmel-bild"' in page and "data-himmel=" in page and "Play on" in page
    assert '<span class="zuletzt">The rain stops. Somebody laughs.</span>' in page


def test_last_words_are_whole_sentences():
    assert web.last_words("One. " + "Long " * 60 + "end. [[Ida Kessler]]“Come.” She goes.") == "“Come.” She goes."
    assert web.last_words("no end") == "no end"


@pytest.mark.parametrize("name", ["leben.css", "leben.js", "himmel.js", "wuerfel.js"])
def test_what_moves_comes_from_the_own_server_and_asks_nobody_else(play, name):
    page = play.browser.get(f"/{name}")
    assert page.code == 200 and not re.search(r"https?://|@import|eval\(|new Function", page.text)
