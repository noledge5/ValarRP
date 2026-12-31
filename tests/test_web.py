"""Step 3: web page, without the net and without a browser (decisions 167 to 169 and 171 to 177).

The numbers follow the README. The application is called directly as WSGI; the model is a fake.
Test data as in step 2b: Sturmhagen points to the test village of the test wiki.
"""

import io
import json
import re
import stat
import time
from types import SimpleNamespace
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

import pytest

from tests.helpers import (
    CAMPAIGN,
    PLAYER,
    SKILL,
    TEST_WIKI,
    FakeTransport,
    add_campaign,
    add_player,
    chat,
    content_pointing_to,
    dump_state,
    location,
    turn_count,
    write_wiki,
)
from valar import apply, db, keys, llm, rules, web, webview, wiki
from valar.content import BOOMTOWN, GUILD_HALL

CONTENT = content_pointing_to(boomtown="testdorf", crystal_field="anderswo")
NOW = datetime(2026, 10, 22, tzinfo=UTC)
SETTINGS = """
pipeline = "two_calls"  # these tests drive the old game master's replies; the one-call turn: test_turn_pipeline.py

[budget]
warn_eur = 10
stop_eur = 20

[[provider]]
name = "frei"
base_url = "https://frei.example/v1"
model = "m"
key_env = "FREI_KEY"
"""
TO_TOWN = {"type": "move", "destination_id": BOOMTOWN}
ATTEMPT = {"type": "attempt", "skill_id": SKILL, "difficulty": "DIFF-03", "duration": "moment", "reason": "Tür aufbrechen"}
SECRET_KEY = "sk-geheim-ABCDEFGH-9876"
SHEET = {
    "name": "Grete Müller",
    "attr_STR": "14", "attr_GES": "14", "attr_KON": "12", "attr_INT": "8", "attr_WEI": "10", "attr_CHA": "8",
    "haupt": ["SKILL-101", "SKILL-102"],
    "neben": ["SKILL-201", "SKILL-202", "SKILL-203", "SKILL-204"],
    "ausruestung": "wanderer",
    "gegenstand": "Ein Knopf aus Horn",
    "hintergrund": "",
}


def game_state(state: dict) -> dict:
    """The save without the cost log: a failed call is counted too."""
    return {t: rows for t, rows in state.items() if t not in ("model_call", "sqlite_sequence")}


def decide(action: dict):
    return chat(json.dumps({"action": action}))


def tell(text: str = "Der Schlamm schmatzt unter deinen Stiefeln.", notes: list[dict] = ()):
    return chat(json.dumps({"text": text, "notes": list(notes)}))


@dataclass
class Page:
    status: str
    headers: dict[str, str]
    text: str

    @property
    def code(self) -> int:
        return int(self.status.split()[0])

    def request_id(self) -> str:
        return re.search(r'name="request_id" value="(web-[0-9a-f]{32})"', self.text).group(1)


class Browser:
    def __init__(self, app: web.App, host: str = "localhost:8000") -> None:
        self.app = app
        self.host = host

    def call(self, method: str, path: str, data: dict | None = None, *, query: str = "", headers: dict | None = None,
             raw: bytes | None = None) -> Page:
        environ: dict = {}
        setup_testing_defaults(environ)
        body = urlencode(data or {}, doseq=True).encode() if raw is None else raw
        environ.update(
            REQUEST_METHOD=method,
            PATH_INFO=path,
            QUERY_STRING=query,
            HTTP_HOST=self.host,
            CONTENT_LENGTH=str(len(body)),
            CONTENT_TYPE="application/x-www-form-urlencoded",
        )
        if method == "POST":
            environ["HTTP_ORIGIN"] = f"http://{self.host}"
        for name, value in (headers or {}).items():
            if value is None:
                environ.pop(name, None)
            else:
                environ[name] = value
        environ["wsgi.input"] = io.BytesIO(body)
        environ["wsgi.errors"] = io.StringIO()
        seen = {}

        def start_response(status, response_headers):
            seen["status"], seen["headers"] = status, dict(response_headers)

        text = b"".join(self.app(environ, start_response)).decode(errors="replace")  # fonts are binary
        return Page(seen["status"], seen["headers"], text)

    def get(self, path: str, query: str = "", **kwargs) -> Page:
        return self.call("GET", path, query=query, **kwargs)

    def post(self, path: str, data: dict, **kwargs) -> Page:
        return self.call("POST", path, data, **kwargs)

    def say(self, text: str, page: Page | None = None) -> Page:
        """An input on the game page, with the request_id of the form shown last."""
        page = page or self.get(f"/spiel/{PLAYER}")
        return self.post(f"/spiel/{PLAYER}", {"request_id": page.request_id(), "eingabe": text})


@pytest.fixture
def test_wiki(tmp_path: Path) -> wiki.Wiki:
    write_wiki(tmp_path / "w", TEST_WIKI)
    return wiki.load(tmp_path / "w")


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "daten"


@pytest.fixture
def game_db(data_dir: Path):
    """The save in the data folder, with the test character in the guild hall (bonus +5 on bladed weapons)."""
    data_dir.mkdir()
    conn = db.connect(data_dir / web.DB_FILE)
    db.init_schema(conn)
    add_campaign(conn, CAMPAIGN)
    add_player(conn, PLAYER, location_id=GUILD_HALL, attributes={"STR": 14, "GES": 8}, skills={SKILL: 30})
    yield conn
    conn.close()


def make_app(data_dir: Path, test_wiki: wiki.Wiki, transport: FakeTransport | None = None, *, settings: bool = True, environ=None, hosts=()) -> web.App:
    if settings:
        data_dir.mkdir(exist_ok=True)
        (data_dir / web.SETTINGS_FILE).write_text(SETTINGS, encoding="utf-8")
    return web.App(
        data_dir,
        hosts=hosts,
        campaign_id=CAMPAIGN,
        content=CONTENT,
        wiki=test_wiki,
        transport=transport or FakeTransport(),
        environ={"FREI_KEY": "k-aus-der-umgebung"} if environ is None else environ,
        now=lambda: NOW,
    )


# --- 1: Figur erschaffen ---


def test_1_without_a_character_the_start_page_leads_to_creation(data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki))

    page = browser.get("/")

    assert (page.code, page.headers["Location"]) == (303, "/erschaffen")
    form = browser.get("/erschaffen")
    assert form.code == 200 and 'name="attr_STR"' in form.text and 'value="SKILL-101"' in form.text


def test_1_a_random_character_fills_the_form_and_creates_nothing(data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki))

    form = browser.get("/erschaffen", "zufall=1")

    assert form.code == 200 and form.text.count(" checked") == rules.MAIN_SKILLS + rules.SIDE_SKILLS + 1  # and the kit
    assert re.search(r'name="gegenstand"[^>]* value="[^"]+"', form.text)
    assert browser.get("/").headers["Location"] == "/erschaffen"  # no character yet


def test_1_the_form_creates_the_character(data_dir, test_wiki):
    app = make_app(data_dir, test_wiki)
    browser = Browser(app)

    page = browser.post("/erschaffen", SHEET)

    assert (page.code, page.headers["Location"]) == (303, "/spiel/grete-mueller")
    play = browser.get("/spiel/grete-mueller")
    assert play.code == 200 and "Grete Müller" in play.text
    assert "Tell the opening" in play.text  # the fake does not answer: the opening is offered again
    with db.connect(data_dir / web.DB_FILE) as conn:
        row = conn.execute("SELECT name, money_pennies FROM player WHERE player_id = 'grete-mueller'").fetchone()
    assert (row["name"], row["money_pennies"]) == ("Grete Müller", 250)
    assert "Grete Müller" in browser.get("/").text


def test_1_a_new_character_starts_with_an_opening(data_dir, test_wiki):
    """Playtest: “nothing has happened yet” was a weak beginning (decision 218)."""
    opening = chat(json.dumps({"text": "Ein *Schürfer* packt dich am Ärmel: „Hilf mir!“", "notes": [], "npcs": []}))
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport(opening)))

    browser.post("/erschaffen", SHEET)
    play = browser.get("/spiel/grete-mueller")

    assert "Ein <em>Schürfer</em> packt dich am Ärmel" in play.text
    assert "(Einstieg)" not in play.text and "Tell the opening" not in play.text
    again = browser.post("/spiel/grete-mueller", {"request_id": "web-" + "0" * 32, "einstieg": "1"})
    assert again.text.count("Ein <em>Schürfer</em> packt dich am Ärmel") == 1  # only once per character (the edit box aside)


def test_1_test_items_show_their_name_not_their_id(data_dir, test_wiki):
    form = Browser(make_app(data_dir, test_wiki)).get("/erschaffen")
    assert "Kristallsplitter" in form.text and "crystal_shard</b>" not in form.text


def test_1_kit_items_take_title_and_description_from_their_page(data_dir):
    form = Browser(make_app(data_dir, wiki.default_wiki())).get("/erschaffen")
    shard = wiki.default_wiki().pages["kristallsplitter"]
    assert f"<li><b>1 Kristallsplitter</b> – {shard.description}</li>" in form.text


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"attr_STR": "15"}, "Spend exactly 18 points"),
        ({"attr_STR": "viel"}, "whole number"),
        ({"haupt": ["SKILL-101"]}, "main skills"),
        ({"neben": ["SKILL-101", "SKILL-202", "SKILL-203", "SKILL-204"]}, ""),
        ({"ausruestung": "schatztruhe"}, ""),
        ({"name": "Grete\x1b[31m"}, ""),
        ({"gegenstand": ""}, ""),
    ],
)
def test_1_a_wrong_sheet_shows_why_and_creates_nothing(data_dir, test_wiki, changes, message):
    browser = Browser(make_app(data_dir, test_wiki))
    with db.connect(data_dir / web.DB_FILE) as conn:
        before = dump_state(conn)

    page = browser.post("/erschaffen", SHEET | changes)

    assert page.code == 400 and 'class="fehler"' in page.text and message in page.text
    assert 'value="Ein Knopf aus Horn"' in page.text or "gegenstand" in changes  # Eingaben bleiben stehen
    with db.connect(data_dir / web.DB_FILE) as conn:
        assert dump_state(conn) == before


def test_1_the_same_name_twice_is_rejected(data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki))
    browser.post("/erschaffen", SHEET)

    page = browser.post("/erschaffen", SHEET)

    assert page.code == 400 and "There is already a character named" in page.text


# --- 2: playing with a game master ---


def test_2_free_text_goes_to_the_game_master(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Du trittst hinaus in den Schlamm."))
    browser = Browser(make_app(data_dir, test_wiki, transport))

    page = browser.say("Ich gehe hinaus nach Sturmhagen.")

    assert page.code == 200
    assert "Du trittst hinaus in den Schlamm." in page.text
    assert "Arrived: Sturmhagen. New scene." in page.text  # hard consequences as the code decided them
    assert location(game_db) == BOOMTOWN
    later = browser.get(f"/spiel/{PLAYER}")
    assert "Ich gehe hinaus nach Sturmhagen." in later.text and "Du trittst hinaus in den Schlamm." in later.text
    assert "Sturmhagen" in later.text.split("</header>")[0]  # the head shows the new place


def test_2_several_steps_show_all_their_consequences_also_later(game_db, data_dir, test_wiki):
    """Decision 225: both arrivals stand in the history, the chapter names the last place."""
    steps = chat(json.dumps({"action": TO_TOWN, "then": [{"type": "move", "destination_id": "crystal_field"}]}))
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport(steps, tell("Du ziehst weiter zum Feld."))))

    now = browser.say("Ich gehe über Sturmhagen zum Glasgrund.")
    later = browser.get(f"/spiel/{PLAYER}")

    for page in (now, later):
        assert "Arrived: Sturmhagen" in page.text and "Arrived: Glasgrund" in page.text
    assert '<h2 class="kapitel"><span>Glasgrund</span></h2>' in later.text


def test_2_an_open_roll_shows_a_die_field_and_the_roll_is_narrated(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(ATTEMPT), tell("Die Tür gibt nach."))  # no call B before the roll (decision 233)
    browser = Browser(make_app(data_dir, test_wiki, transport))

    page = browser.say("Ich breche die Tür auf.")

    assert 'name="wurf"' in page.text and "Roll: <strong>" in page.text and "You need <b>7 or more</b>" in page.text  # decision 400
    assert "Now the die decides." in page.text
    rolled = browser.post(f"/spiel/{PLAYER}", {"request_id": page.request_id(), "wurf": "15"})
    assert "Die Tür gibt nach." in rolled.text and "<b>Success</b>" in rolled.text and "<small>d20 15 + 5 = 20 against DC 12</small>" in rolled.text  # 408
    assert 'name="wurf"' not in rolled.text


def test_2_a_model_error_changes_nothing_and_is_shown(game_db, data_dir, test_wiki):
    transport = FakeTransport(llm.HttpResponse(500, b"kaputt"))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    before = dump_state(game_db)

    page = browser.say("Ich gehe nach Sturmhagen.")

    assert page.code == 200 and "Game master unreachable, nothing happened" in page.text
    assert game_state(dump_state(game_db)) == game_state(before)


# --- 3: request_id per form ---


def test_3_a_form_sent_twice_acts_once(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Du trittst hinaus."))  # only two answers: no third call
    browser = Browser(make_app(data_dir, test_wiki, transport))
    form = browser.get(f"/spiel/{PLAYER}")

    first = browser.say("Ich gehe nach Sturmhagen.", form)
    second = browser.say("Ich gehe nach Sturmhagen.", form)

    assert len(transport.requests) == 2 and turn_count(game_db) == 1
    assert "Du trittst hinaus." in second.text and "Arrived: Sturmhagen" in second.text
    assert first.request_id() != second.request_id() != form.request_id()  # every page brings a new form


def test_3_the_same_form_with_other_text_is_refused(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell())
    browser = Browser(make_app(data_dir, test_wiki, transport))
    form = browser.get(f"/spiel/{PLAYER}")
    browser.say("Ich gehe nach Sturmhagen.", form)

    page = browser.say("Ich bleibe hier.", form)

    assert page.code == 200 and "already sent with a different input" in page.text
    assert len(transport.requests) == 2 and turn_count(game_db) == 1


@pytest.mark.parametrize("request_id", ["", "abc", "cli-" + "0" * 32, "web-" + "Z" * 32])
def test_3_without_a_valid_request_id_nothing_happens(game_db, data_dir, test_wiki, request_id):
    transport = FakeTransport()
    browser = Browser(make_app(data_dir, test_wiki, transport))

    page = browser.post(f"/spiel/{PLAYER}", {"request_id": request_id, "eingabe": "Ich gehe."})

    assert page.code == 400 and transport.requests == [] and turn_count(game_db) == 0


def test_3_a_missing_narration_is_fetched_with_the_same_request_id(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), llm.HttpResponse(500, b""), tell("Endlich draußen."))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    page = browser.say("Ich gehe nach Sturmhagen.")
    assert "Narration missing" in page.text and "Fetch the narration" in page.text

    retry = re.search(r'class="nachholen">.*?name="request_id" value="([^"]+)".*?name="eingabe" value="([^"]+)"', page.text, re.S)
    again = browser.post(f"/spiel/{PLAYER}", {"request_id": retry.group(1), "eingabe": retry.group(2)})

    assert "Endlich draußen." in again.text and "Fetch the narration" not in again.text
    assert turn_count(game_db) == 1 and len(transport.requests) == 3


# --- 4: queries and playing without a model ---


@pytest.mark.parametrize(("show", "expected"), [("schau", "<h3>Ways</h3>"), ("status", "Money:"), ("notizen", "Nothing noted"), ("hilfe", ">Commands<")])
def test_4_queries_are_no_turns(game_db, data_dir, test_wiki, show, expected):
    browser = Browser(make_app(data_dir, test_wiki))
    before = dump_state(game_db)

    page = browser.get(f"/spiel/{PLAYER}", f"zeige={show}")

    assert page.code == 200 and expected in page.text
    assert dump_state(game_db) == before


def test_4_without_model_settings_the_commands_of_the_command_line_apply(game_db, data_dir, test_wiki):
    transport = FakeTransport()
    browser = Browser(make_app(data_dir, test_wiki, transport, settings=False))
    form = browser.get(f"/spiel/{PLAYER}")
    assert "Without a game master" in form.text

    page = browser.say("gehe Sturmhagen", form)

    assert "Arrived: Sturmhagen" in page.text and location(game_db) == BOOMTOWN and transport.requests == []
    assert "Commands:" in browser.say("tanze wild").text  # wrong input: help text, no turn
    assert turn_count(game_db) == 1


def test_4_unknown_player_or_page(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki))

    assert browser.get("/spiel/niemand").code == 404
    assert browser.get("/gibtsnicht").code == 404
    assert browser.call("PUT", "/").code == 405


# --- 5: keys ---


def test_5_a_key_is_stored_and_shown_only_by_its_end(game_db, data_dir, test_wiki):
    models = llm.HttpResponse(200, json.dumps({"data": [{"id": "m"}]}).encode())
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport(models), environ={}))
    assert "FREI_KEY: no key yet" in browser.get("/einstellungen").text

    page = browser.post("/einstellungen/schluessel", {"key_env": "FREI_KEY", "schluessel": SECRET_KEY})

    assert (page.code, page.headers["Location"]) == (303, "/einstellungen?ok=schluessel")
    shown = browser.get("/einstellungen", "ok=schluessel")
    assert "set, ends in …9876" in shown.text and "Key saved." in shown.text
    assert SECRET_KEY not in shown.text and "ABCDEFGH" not in shown.text
    path = data_dir / keys.KEY_FILE
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text()) == {"FREI_KEY": SECRET_KEY}
    assert SECRET_KEY not in json.dumps(dump_state(game_db), default=str)


def test_5_the_client_uses_the_stored_key_and_the_environment_comes_first(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell(), decide(TO_TOWN), tell())
    keys.KeyStore(data_dir).set("FREI_KEY", SECRET_KEY)

    Browser(make_app(data_dir, test_wiki, transport, environ={})).say("Los.")
    Browser(make_app(data_dir, test_wiki, transport, environ={"FREI_KEY": "aus-der-umgebung"})).say("Weiter.")

    assert [r["headers"]["Authorization"] for r in transport.requests] == [f"Bearer {SECRET_KEY}"] * 2 + ["Bearer aus-der-umgebung"] * 2
    page = Browser(make_app(data_dir, test_wiki, environ={"FREI_KEY": "aus-der-umgebung"})).get("/einstellungen")
    assert "FREI_KEY: from the environment" in page.text and "aus-der-umgebung" not in page.text


def test_5_the_rotation_takes_a_model_from_the_list_of_the_provider(game_db, data_dir, test_wiki):
    """Decision 236: slots 1 to 3, each a provider and a model from its list; it is played with that, at its price."""
    listing = llm.HttpResponse(200, json.dumps({"data": [
        {"id": "gross", "supported_parameters": ["response_format"], "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
        {"id": "ohne-json", "supported_parameters": ["tools"], "pricing": {"prompt": "0", "completion": "0"}},
    ]}).encode())
    transport = FakeTransport(listing, decide(TO_TOWN), tell())
    browser = Browser(make_app(data_dir, test_wiki, transport, environ={"FREI_KEY": "k-12345678"}))

    assert "No lists loaded yet" in browser.get("/einstellungen").text  # the page itself never goes to the net
    browser.post("/einstellungen/modelle", {})
    page = browser.get("/einstellungen").text
    assert '<option value="frei|gross">gross · 0.97/1.94 €</option>' in page and "ohne-json" not in page

    assert browser.post("/einstellungen/kette", {"platz1": "frei|erfunden"}).code == 400
    browser.post("/einstellungen/kette", {"platz1": "frei|gross"})
    browser.say("Los.")

    assert [r["body"]["model"] for r in transport.requests[1:]] == ["gross", "gross"]
    assert "<li>1. frei: gross · 0.97/1.94 €" in browser.get("/einstellungen").text



def test_5_a_resting_provider_says_so_in_the_settings(game_db, data_dir, test_wiki):
    llm.RESTING["frei"] = time.monotonic() + 90  # decision 223
    assert "Resting for 2 more min after a failure" in Browser(make_app(data_dir, test_wiki)).get("/einstellungen").text


def test_5_change_and_delete_a_key(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki, environ={}))
    browser.post("/einstellungen/schluessel", {"key_env": "FREI_KEY", "schluessel": SECRET_KEY})
    browser.post("/einstellungen/schluessel", {"key_env": "FREI_KEY", "schluessel": "neuer-schluessel-1234"})
    assert "ends in …1234" in browser.get("/einstellungen").text

    page = browser.post("/einstellungen/schluessel", {"key_env": "FREI_KEY", "aktion": "loeschen"})

    assert page.headers["Location"] == "/einstellungen?ok=geloescht"
    assert "FREI_KEY: no key yet" in browser.get("/einstellungen").text
    assert keys.KeyStore(data_dir).read() == {}


@pytest.mark.parametrize(
    ("key_env", "key"),
    [("FREI_KEY", "kurz"), ("FREI_KEY", "mit leer zeichen drin"), ("FREI_KEY", "zeile\r\nX-Evil: 1"), ("FREI_KEY", "schlüssel-mit-umlaut"), ("PATH", SECRET_KEY)],
)
def test_5_a_wrong_key_or_name_is_refused_without_echo(game_db, data_dir, test_wiki, key_env, key):
    browser = Browser(make_app(data_dir, test_wiki, environ={}))

    page = browser.post("/einstellungen/schluessel", {"key_env": key_env, "schluessel": key})

    assert page.code == 400 and 'class="fehler"' in page.text and key not in page.text
    assert not (data_dir / keys.KEY_FILE).exists()


def test_5_a_broken_key_file_counts_as_empty(data_dir):
    data_dir.mkdir()
    (data_dir / keys.KEY_FILE).write_text("{kaputt", encoding="utf-8")
    store = keys.KeyStore(data_dir)

    assert store.read() == {}
    store.set("FREI_KEY", SECRET_KEY)
    assert store.read() == {"FREI_KEY": SECRET_KEY}
    assert [p.name for p in data_dir.iterdir()] == [keys.KEY_FILE]  # nothing left of the temporary file


# --- 6: Budget ---


def test_6_budget_shows_the_month_and_can_be_changed(game_db, data_dir, test_wiki):
    apply.record_model_call(
        game_db, month="2026-10", provider="frei", model="m", input_tokens=1, output_tokens=1, cost_micro_eur=1_250_000, outcome="ok"
    )
    browser = Browser(make_app(data_dir, test_wiki))
    assert "This month (UTC): 1.25 €. Warning from 10 €, stop at 20 €." in browser.get("/einstellungen").text

    page = browser.post("/einstellungen/budget", {"warn_eur": "0,5", "stop_eur": "1"})

    assert page.headers["Location"] == "/einstellungen?ok=budget"
    assert "Warning from 0.5 €, stop at 1 €" in browser.get("/einstellungen").text


def test_6_the_new_limit_stops_the_game_master(game_db, data_dir, test_wiki):
    apply.record_model_call(
        game_db, month="2026-10", provider="frei", model="m", input_tokens=1, output_tokens=1, cost_micro_eur=1_250_000, outcome="ok"
    )
    transport = FakeTransport()
    browser = Browser(make_app(data_dir, test_wiki, transport))
    browser.post("/einstellungen/budget", {"warn_eur": "0.5", "stop_eur": "1"})

    page = browser.say("Ich gehe nach Sturmhagen.")

    assert "Monthly budget of 1 € reached" in page.text and transport.requests == [] and turn_count(game_db) == 0


@pytest.mark.parametrize(("warn", "stop"), [("5", "0"), ("30", "20"), ("viel", "20"), ("inf", "inf"), ("nan", "20"), ("-1", "20")])
def test_6_nonsense_limits_are_refused(game_db, data_dir, test_wiki, warn, stop):
    browser = Browser(make_app(data_dir, test_wiki))

    page = browser.post("/einstellungen/budget", {"warn_eur": warn, "stop_eur": stop})

    assert page.code == 400 and 'class="fehler"' in page.text
    assert not (data_dir / keys.BUDGET_FILE).exists()


# --- 7: Schutz ---


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "", "[::1"])
def test_7_unknown_hostnames_are_refused(game_db, data_dir, test_wiki, host):
    browser = Browser(make_app(data_dir, test_wiki), host=host)

    assert browser.get("/").code == 400


def test_7_configured_hostnames_are_allowed(game_db, data_dir, test_wiki):
    app = make_app(data_dir, test_wiki, hosts=["Synology.tail1234.ts.net", "100.64.0.7"])

    assert Browser(app, "synology.tail1234.ts.net").get(f"/spiel/{PLAYER}").code == 200
    assert Browser(app, "100.64.0.7:8000").get(f"/spiel/{PLAYER}").code == 200
    assert Browser(app, "127.0.0.1:8000").get(f"/spiel/{PLAYER}").code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"HTTP_ORIGIN": "https://evil.example"},
        {"HTTP_ORIGIN": "null"},
        {"HTTP_ORIGIN": "http://localhost:9999"},
        {"HTTP_ORIGIN": None},
        {"HTTP_ORIGIN": None, "HTTP_SEC_FETCH_SITE": "cross-site"},
    ],
)
def test_7_posts_from_other_origins_are_refused(game_db, data_dir, test_wiki, headers):
    transport = FakeTransport()
    browser = Browser(make_app(data_dir, test_wiki, transport, environ={}))
    form = browser.get(f"/spiel/{PLAYER}")

    for path, data in [
        (f"/spiel/{PLAYER}", {"request_id": form.request_id(), "eingabe": "Los."}),
        ("/einstellungen/schluessel", {"key_env": "FREI_KEY", "schluessel": SECRET_KEY}),
        ("/einstellungen/budget", {"warn_eur": "1", "stop_eur": "1000"}),
        ("/erschaffen", SHEET),
    ]:
        assert browser.post(path, data, headers=headers).code == 403
    assert transport.requests == [] and keys.KeyStore(data_dir).read() == {} and turn_count(game_db) == 0


def test_7_same_origin_without_origin_header_is_allowed(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki, settings=False))

    page = browser.post(
        f"/spiel/{PLAYER}",
        {"request_id": browser.get(f"/spiel/{PLAYER}").request_id(), "eingabe": "status"},
        headers={"HTTP_ORIGIN": None, "HTTP_SEC_FETCH_SITE": "same-origin"},
    )

    assert page.code == 200 and "Money:" in page.text


def test_7_large_or_foreign_bodies_are_refused(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki))
    form = browser.get(f"/spiel/{PLAYER}")

    big = browser.post(f"/spiel/{PLAYER}", {"request_id": form.request_id(), "eingabe": "x" * web.MAX_BODY})
    json_body = browser.post(f"/spiel/{PLAYER}", {"request_id": form.request_id()}, headers={"CONTENT_TYPE": "application/json"})

    assert (big.code, json_body.code) == (413, 415) and turn_count(game_db) == 0


def test_7_model_text_is_escaped_and_headers_are_strict(game_db, data_dir, test_wiki):
    evil = '<script>alert(1)</script><img src=x onerror="x">'
    transport = FakeTransport(decide(TO_TOWN), tell(evil))
    browser = Browser(make_app(data_dir, test_wiki, transport))

    page = browser.say('Ich sage "<b>Hallo</b>".')

    assert "<script>" not in page.text and "<b>Hallo</b>" not in page.text and "<img" not in page.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page.text
    for response in (page, browser.get("/einstellungen"), browser.get("/stil.css"), browser.get("/gibtsnicht")):
        assert "default-src 'none'" in response.headers["Content-Security-Policy"]
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["Referrer-Policy"] == "same-origin"  # fremde Seiten erfahren nichts
    # only the game's own script from its own server, no inline script (decision 184)
    for response in (page, browser.get("/erschaffen"), browser.get("/einstellungen")):
        assert re.findall(r"<script[^>]*>", response.text) == [
            '<script src="/lesen.js">',
            *(f'<script src="/{name}.js" defer>' for name in ("leben", "himmel", "wuerfel", "gelaende", "karte", "app"))]
        assert not re.search(r"<[^>]*\son[a-z]+\s*=", response.text)  # no event attributes
        assert "script-src 'self';" in response.headers["Content-Security-Policy"]
        assert "unsafe" not in response.headers["Content-Security-Policy"]


# --- 8: Neustart ---


def test_8_the_game_survives_a_restart_of_the_server(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Du trittst hinaus."), decide(ATTEMPT))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    browser.say("Ich gehe nach Sturmhagen.")
    browser.say("Ich breche die Tür auf.")

    restarted = Browser(make_app(data_dir, test_wiki))
    page = restarted.get(f"/spiel/{PLAYER}")

    assert "Du trittst hinaus." in page.text and "Now the die decides." in page.text
    assert 'name="wurf"' in page.text  # the open roll is there again


# --- 9: chat without loading again, creation with counters, own files (decisions 184 and 185) ---


def zug(browser: Browser, data: dict, **kwargs) -> tuple[Page, dict]:
    """A turn as the script sends it: the same form to /zug, the answer as JSON."""
    page = browser.post(f"/spiel/{PLAYER}/zug", data, **kwargs)
    return page, json.loads(page.text)


def test_9_a_turn_as_json_brings_the_parts_of_the_page(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Du trittst hinaus in den Schlamm."))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    form = browser.get(f"/spiel/{PLAYER}")

    page, answer = zug(browser, {"request_id": form.request_id(), "eingabe": "Ich gehe hinaus."})

    assert page.code == 200 and page.headers["Content-Type"].startswith("application/json")
    assert "default-src 'none'" in page.headers["Content-Security-Policy"] and page.headers["Cache-Control"] == "no-store"
    assert set(answer["teile"]) == {"lage", "kulisse", "verlauf", "unten", "seite"} and answer["titel"]
    story = answer["teile"]["verlauf"]
    narration, consequences = story.split('<ul class="folgen"')
    assert "Du trittst hinaus in den Schlamm." in narration and "Arrived" not in narration
    assert "Arrived: Sturmhagen. New scene." in consequences  # hard consequences apart from the narration
    assert "Sturmhagen" in answer["teile"]["lage"] and location(game_db) == BOOMTOWN
    assert Page("", {}, answer["teile"]["unten"]).request_id() not in (form.request_id(),)  # neues Formular


def test_9_json_turns_act_once_and_refuse_other_text(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Du trittst hinaus."))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    request_id = browser.get(f"/spiel/{PLAYER}").request_id()

    zug(browser, {"request_id": request_id, "eingabe": "Ich gehe."})
    _, again = zug(browser, {"request_id": request_id, "eingabe": "Ich gehe."})
    _, other = zug(browser, {"request_id": request_id, "eingabe": "Ich bleibe."})

    assert "Du trittst hinaus." in again["teile"]["verlauf"] and "Arrived: Sturmhagen" in again["teile"]["verlauf"]
    assert "already sent with a different input" in other["teile"]["unten"]
    assert len(transport.requests) == 2 and turn_count(game_db) == 1


def test_9_an_open_roll_and_the_roll_as_json(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(ATTEMPT), tell("Du stemmst dich gegen die Tür."), tell("Die Tür gibt nach."))
    browser = Browser(make_app(data_dir, test_wiki, transport))

    _, opened = zug(browser, {"request_id": browser.get(f"/spiel/{PLAYER}").request_id(), "eingabe": "Tür auf."})
    card = opened["teile"]["unten"]
    assert 'name="wurf"' in card and "Klingenwaffen" in card and "target 12" in card and "Tür aufbrechen" in card
    assert "Roll pending" in opened["teile"]["lage"]
    _, rolled = zug(browser, {"request_id": Page("", {}, card).request_id(), "wurf": "15"})

    assert "d20 15 + 5 = 20" in rolled["teile"]["verlauf"] and "Rolled: 15" in rolled["teile"]["verlauf"]
    assert 'name="wurf"' not in rolled["teile"]["unten"]


@pytest.mark.parametrize(
    ("data", "headers", "code"),
    [
        ({"request_id": "abc", "eingabe": "Los."}, {}, 400),
        (None, {"HTTP_ORIGIN": "https://evil.example"}, 403),
        (None, {"HTTP_ORIGIN": "null", "HTTP_SEC_FETCH_SITE": "cross-site"}, 403),
        (None, {"CONTENT_TYPE": "application/json"}, 415),
        ({"request_id": "x" * web.MAX_BODY}, {}, 413),
    ],
)
def test_9_the_json_path_has_the_same_protection(game_db, data_dir, test_wiki, data, headers, code):
    transport = FakeTransport()
    browser = Browser(make_app(data_dir, test_wiki, transport))
    data = data or {"request_id": browser.get(f"/spiel/{PLAYER}").request_id(), "eingabe": "Los."}

    page, answer = zug(browser, data, headers=headers)

    assert page.code == code and answer["fehler"] and page.headers["Content-Type"].startswith("application/json")
    assert transport.requests == [] and turn_count(game_db) == 0
    assert browser.get(f"/spiel/{PLAYER}/zug").code == 405
    assert json.loads(Browser(browser.app, "evil.example").post(f"/spiel/{PLAYER}/zug", data).text)["fehler"]


def test_9_model_text_stays_escaped_in_json(game_db, data_dir, test_wiki):
    evil = '<script>alert(1)</script><img src=x onerror="x">'
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport(decide(TO_TOWN), tell(evil))))

    page, answer = zug(browser, {"request_id": browser.get(f"/spiel/{PLAYER}").request_id(), "eingabe": "<b>Hi</b>"})

    assert "<script" not in page.text and "<img" not in page.text and "<b>Hi" not in page.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in answer["teile"]["verlauf"]


def test_9_forms_of_the_page_itself_pass_with_origin_null(game_db, data_dir, test_wiki):
    """Mit `Referrer-Policy: no-referrer` schicken Browser bei Formularen `Origin: null`."""
    browser = Browser(make_app(data_dir, test_wiki, settings=False))
    headers = {"HTTP_ORIGIN": "null", "HTTP_SEC_FETCH_SITE": "same-origin"}

    page = browser.post(f"/spiel/{PLAYER}", {"request_id": browser.get(f"/spiel/{PLAYER}").request_id(), "eingabe": "gehe Sturmhagen"}, headers=headers)

    assert page.code == 200 and location(game_db) == BOOMTOWN
    assert browser.post("/erschaffen", SHEET, headers=headers).code == 303


def test_9_the_side_bar_shows_state_look_notes_and_help(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki))

    page = browser.get(f"/spiel/{PLAYER}", "zeige=schau")

    tabs = dict(re.findall(r'<section class="tafel" data-tafel="(\w+)"( hidden)?>', page.text))
    assert tabs == {key: "" if key == "schau" else " hidden" for key in webview.TABS}
    links = re.findall(r'<a [^>]*data-reiter="(\w+)"([^>]*)>', page.text)  # decision 381: two navs lead to all of them
    assert {key for key, _ in links} == {*webview.TABS, "story"} and [key for key, rest in links if "aktiv" in rest] == ["schau"]
    assert 'data-eingabe="I go to Sturmhagen."' in page.text  # a way as a button, only fills the input field
    assert "Money:" in page.text and "STR" in page.text and "Nothing noted yet." in page.text and ">Commands<" in page.text


def test_a_name_is_not_said_twice_and_wears_its_circle():
    """Decision 380: "Name says:" goes when the name stands over the words; anything more in the lead-in stays."""
    ida = SimpleNamespace(npc_id="ida", name="Ida Kessler", circle="farsight")

    short = webview.render_narration('Ida Kessler says: "Come in."', [ida])
    longer = webview.render_narration('Ida Kessler puts the cup down and says: "Come in."', [ida])

    assert "says" not in short and short.count("Ida Kessler</b>") == 1 and 'data-circle="farsight"' in short
    assert "<p>Ida Kessler puts the cup down and says:</p>" in longer


def test_9_static_files_come_from_a_fixed_list(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki))

    script = browser.get("/app.js")
    font = browser.get("/schrift/source-sans-3-latin-wght-normal.woff2")

    assert script.code == 200 and script.headers["Content-Type"].startswith("text/javascript")
    assert font.code == 200 and font.headers["Content-Type"] == "font/woff2" and "max-age" in font.headers["Cache-Control"]
    for path in ("/schrift/gibtsnicht.woff2", "/schrift/../web.py", "/schrift/OFL-source-sans-3.txt", "/static/app.js"):
        assert browser.get(path).code == 404
    assert "url(/schrift/" in browser.get("/stil.css").text and "http" not in browser.get("/stil.css").text


def test_9_creation_is_grouped_and_counts_on_the_server_too(data_dir):
    browser = Browser(make_app(data_dir, None))  # the real wiki: items with a description

    form = browser.get("/erschaffen").text
    wrong = browser.post("/erschaffen", SHEET | {"attr_STR": "12", "neben": ["SKILL-201"]})

    for group in ("Kampf (Nah)", "Diebeskunst", "Soziales", "Wissen", "Körper", "Handwerk"):
        assert f"<legend>{group}</legend>" in form
    assert 'data-punkte="18"' in form and 'data-max="15"' in form and 'data-haupt="2"' in form and 'data-neben="4"' in form
    assert "Vorrat für fast eine Woche" in form and "Verpflegung für einen Tag" in form  # kit with a description
    assert 'data-start-schritt="attribute"' in wrong.text  # the deviation opens its step
    assert '<b data-zaehler="punkte">2</b>' in wrong.text and '<b data-zaehler="neben">1 / 4</b>' in wrong.text
    assert 'value="SKILL-201" checked' in wrong.text  # Auswahl bleibt stehen


# --- 10: playing more simply and more intensely (decisions 190 and 191) ---


def test_10_earlier_turns_keep_their_consequences_and_chapters(game_db, data_dir, test_wiki):
    note = {"kind": "rumor", "text": "Im Moor tanzt ein Irrlicht.", "subject": "Moor"}
    transport = FakeTransport(decide(TO_TOWN), tell("Du trittst hinaus.", [note]), decide(ATTEMPT), tell("Du stemmst dich dagegen."))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    browser.say("Ich gehe nach Sturmhagen.")
    browser.say("Ich breche die Tür auf.")

    story = browser.get(f"/spiel/{PLAYER}").text.split('data-teil="verlauf">')[1].split('data-teil="unten"')[0]

    first, second = story.split("Ich breche die Tür auf.")
    assert "Arrived: Sturmhagen. New scene." in first and "Noted (rumor): Im Moor tanzt ein Irrlicht." in first
    assert '<h2 class="kapitel"><span>Sturmhagen</span></h2>' in first  # a new place: chapter after the turn
    assert "<b>Check</b> Klingenwaffen. Reason: Tür aufbrechen" in second
    assert "Now:" not in first  # today's time does not belong to an old turn
    assert "kapitel-bild" not in story
    (data_dir / "bilder" / "orte").mkdir(parents=True, exist_ok=True)  # decision 304: the place's photo in the story
    (data_dir / "bilder" / "orte" / f"{BOOMTOWN}.webp").write_bytes(b"RIFF....WEBP")
    again = browser.get(f"/spiel/{PLAYER}").text
    assert f'<img class="kapitel-bild" src="/bild/ort/{BOOMTOWN}?v=' in again


def test_10_older_exchanges_come_in_pages(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki))
    for number in range(1, 26):
        apply.record_exchange(
            game_db, campaign_id=CAMPAIGN, request_id=f"alt-{number}", player_id=PLAYER,
            player_input=f"Eingabe {number:02d}", turn_request_id=None, narration=f"Erzählung {number:02d}.", chronicle=None,
        )
    game_db.commit()

    page = browser.get(f"/spiel/{PLAYER}").text
    oldest = re.search(r'data-aelter="(\d+)"', page).group(1)
    older = browser.get(f"/spiel/{PLAYER}/verlauf", f"vor={oldest}")
    everything = browser.get(f"/spiel/{PLAYER}", "verlauf=40").text

    assert "Eingabe 06" in page and "Eingabe 05" not in page and "Older turns" in page
    assert older.headers["Content-Type"].startswith("application/json")
    shown = json.loads(older.text)["verlauf"]
    assert "Eingabe 01" in shown and "Eingabe 05" in shown and "Eingabe 06" not in shown and "data-aelter" not in shown
    assert "Eingabe 01" in everything and "data-aelter" not in everything
    assert browser.get(f"/spiel/{PLAYER}/verlauf", "vor=abc").code == 400
    assert browser.post(f"/spiel/{PLAYER}/verlauf", {"request_id": "web-" + "0" * 32}).code == 405


def test_10_the_ways_fill_the_field_from_the_map_and_nothing_stands_above_the_input(game_db, data_dir, test_wiki):
    """Decision 300: no suggestion row; the map's ways still fill the field."""
    transport = FakeTransport(decide(ATTEMPT), tell("Du stemmst dich dagegen."))
    browser = Browser(make_app(data_dir, test_wiki, transport))

    page = browser.get(f"/spiel/{PLAYER}").text
    (data_dir / web.SETTINGS_FILE).unlink()
    without_master = Browser(make_app(data_dir, test_wiki, settings=False)).get(f"/spiel/{PLAYER}").text
    (data_dir / web.SETTINGS_FILE).write_text(SETTINGS, encoding="utf-8")
    rolling = browser.say("Ich breche die Tür auf.").text

    assert 'class="vorschlaege' not in page and 'data-eingabe="I look around."' not in page
    assert 'data-eingabe="I go to Sturmhagen."' in page and 'data-eingabe="go Sturmhagen"' in without_master
    assert 'name="wurf"' in rolling  # while a roll is open only the die counts
    assert turn_count(game_db) == 1


def test_9_the_stake_stands_in_the_die_field_before_the_roll(game_db, data_dir, test_wiki):
    """Decision 231: the player sees what is at stake on success and failure, like the DC."""
    search = {"type": "attempt", "skill_id": "SKILL-403", "difficulty": "DIFF-01", "duration": "moment", "reason": "Münzen suchen",
              "gain": {"kind": "geld", "source": "fund", "item": None, "pennies": 0}, "loss": True}
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport(decide(search), tell("Du bückst dich."))))

    page = browser.say("Ich suche nach Münzen.").text

    card = page.split('class="wurf"')[1].split("</form>")[0]
    assert '<p class="einsatz">On success: 5 Pfennig as a find</p>' in card
    assert "On failure: you lose 2 Pfennig" in card



def test_10_the_two_call_form_shows_no_suggestions_and_has_no_display_setting(game_db, data_dir, test_wiki):
    """Decision 300 (replaces 201). The one-call form writes them with the story since 414: tests/academy/test_next_words.py."""
    ideas = [{"kind": "handlung", "text": "Ich frage nach Arbeit."}]
    transport = FakeTransport(decide(TO_TOWN), chat(json.dumps({"text": "Du trittst hinaus.", "ideas": ideas})))
    browser = Browser(make_app(data_dir, test_wiki, transport))

    after = browser.say("Ich gehe hinaus.").text
    assert 'class="vorschlaege' not in after and "Ich frage nach Arbeit." not in after and "Look around" not in after
    assert "Suggestions" not in browser.get("/einstellungen").text


def test_10_map_people_and_change_keys(game_db, data_dir, test_wiki):
    meet = {"type": "meet_npc", "template_id": "koehler", "name": "Hanne Ruß", "description": "Rußige Hände"}
    note = {"kind": "fact", "text": "Hanne verkauft Holzkohle.", "subject": "Hanne Ruß"}
    transport = FakeTransport(decide(meet), tell("Eine Köhlerin.", [note]))
    browser = Browser(make_app(data_dir, test_wiki, transport))

    page = browser.say("Ich spreche die Köhlerin an.").text

    tafel = lambda name: page.split(f'data-tafel="{name}"')[1].split("</section>")[0]  # noqa: E731
    assert '<svg class="karte"' in tafel("karte") and 'class="karte-hier"' in tafel("karte")
    assert "Sturmhagen (Zunfthaus)" in tafel("karte")  # a place within another: the place above it by name
    assert 'class="karte-ziel" data-eingabe="I go to Sturmhagen."' not in tafel("karte")  # only places within can be reached
    assert "Hanne Ruß" in tafel("personen") and "Rußige Hände" in tafel("personen") and "Holzkohle" in tafel("personen")
    assert 'data-k="geld"' in page and 'data-k="npc-hanne-russ"' in page and 'data-k="note-0"' in page


def test_10_the_page_can_be_installed_as_an_app(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki))

    manifest = browser.get("/manifest.webmanifest")
    icon = browser.get("/symbol-512.png")
    page = browser.get(f"/spiel/{PLAYER}")

    assert manifest.headers["Content-Type"].startswith("application/manifest+json")
    assert json.loads(manifest.text)["display"] == "standalone"
    assert icon.code == 200 and icon.headers["Content-Type"] == "image/png"
    assert '<link rel="manifest" href="/manifest.webmanifest">' in page.text and "apple-touch-icon" in page.text
    assert "manifest-src 'self'" in page.headers["Content-Security-Policy"]
    assert browser.get("/symbol-1.png").code == 404


# --- 11: action or speech (decision 192) ---


def test_11_speech_reaches_the_model_as_spoken_words(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide({"type": "narrate", "text": "Niemand antwortet.", "notes": []}))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    form = browser.get(f"/spiel/{PLAYER}")
    assert 'name="art" value="rede"' in form.text and 'name="art" value="handlung" checked' in form.text

    _, answer = zug(browser, {"request_id": form.request_id(), "eingabe": "Ist hier jemand?", "art": "rede"})

    assert "I say: “Ist hier jemand?”" in transport.prompts()[0]
    assert '<p class="du rede">“Ist hier jemand?”</p>' in answer["teile"]["verlauf"]
    row = game_db.execute("SELECT player_input FROM exchange").fetchone()
    assert row["player_input"] == "I say: “Ist hier jemand?”"


def test_11_actions_commands_and_rolls_stay_as_they_are(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell())
    browser = Browser(make_app(data_dir, test_wiki, transport))

    browser.post(f"/spiel/{PLAYER}", {"request_id": browser.get(f"/spiel/{PLAYER}").request_id(), "eingabe": "Ich gehe.", "art": "handlung"})
    command = browser.post(f"/spiel/{PLAYER}", {"request_id": browser.get(f"/spiel/{PLAYER}").request_id(), "eingabe": "!schau", "art": "rede"})
    (data_dir / web.SETTINGS_FILE).unlink()
    plain = Browser(make_app(data_dir, test_wiki, settings=False))
    without_master = plain.post(f"/spiel/{PLAYER}", {"request_id": plain.get(f"/spiel/{PLAYER}").request_id(), "eingabe": "status", "art": "rede"})

    assert "Ich gehe." in transport.prompts()[0] and "I say" not in transport.prompts()[0]
    assert "Ways:" in command.text and len(transport.requests) == 2  # a command with ! stays a command
    assert "Money:" in without_master.text and 'name="art"' not in without_master.text  # no choice without a game master


# --- R3.2: Circle, timetable and meals in the side panel (decision 254) ---


def test_the_status_panel_shows_circle_and_timetable_and_hides_hunger_when_meals_are_provided(game_db, test_wiki, monkeypatch):
    from valar import cli, queries, webview

    base = queries.status(game_db, campaign_id=CAMPAIGN, player_id=PLAYER)
    condition = base.condition.model_copy(update={"hunger": 1, "hunger_name": "Peckish", "exhaustion": 1, "exhaustion_name": "Weary"})
    status = base.model_copy(update={"circle": "Ember", "agenda": ["Now: Lecture", "Next: Supper", "Curfew at 22:00"], "condition": condition})
    session = cli.Session(game_db, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, wiki=test_wiki)

    monkeypatch.setattr(rules, "MEALS_PROVIDED", False)
    panel, chips = webview.render_status(session, status), webview.render_situation(status, "/spiel/x")
    assert '<dt>Circle:</dt><dd data-k="circle">Ember</dd>' in panel
    assert '<h2>Day 1</h2><ul class="punkte agenda"><li data-k="agenda-0">Now: Lecture</li>' in panel
    assert '<li data-k="agenda-1">Next: Supper</li><li data-k="agenda-2">Curfew at 22:00</li></ul>' in panel
    assert '<dt>Hunger:</dt><dd data-k="hunger">Peckish</dd>' in panel and '<span class="warn" data-k="hunger">Peckish</span>' in chips

    monkeypatch.setattr(rules, "MEALS_PROVIDED", True)
    panel, chips = webview.render_status(session, status), webview.render_situation(status, "/spiel/x")
    assert "Hunger" not in panel and "Peckish" not in panel and "Peckish" not in chips
    assert '<dd data-k="erschoepfung">Weary (' in panel and "Weary</span>" in chips

    plain = webview.render_status(session, base)
    assert "Circle" not in plain and "Timetable" not in plain


def test_the_engine_room_shows_how_the_turns_went(game_db, data_dir, test_wiki):  # decision 347
    browser = Browser(make_app(data_dir, test_wiki))
    assert "/werkstatt/zuege" in browser.get("/werkstatt").text
    page = browser.get("/werkstatt/zuege", f"figur={PLAYER}")
    assert page.code == 200 and "How the turns went" in page.text
    assert browser.get("/werkstatt/zuege", "figur=nobody").code == 404
    assert browser.get("/werkstatt/zuege", f"figur={PLAYER}&vor=1;drop").code == 400


def test_many_things_asked_for_at_once_do_not_wait_at_the_door():  # decision 390
    assert web.ThreadingWSGIServer.request_queue_size >= 64


# --- The pages checked against known design rules (decision 411) ---


def _headings(html: str) -> list[tuple[int, str]]:
    return [(int(level), re.sub(r"<[^>]+>", "", said).strip()) for level, said in re.findall(r"<h([1-6])[^>]*>(.*?)</h\1>", html, re.S)]


@pytest.mark.parametrize(("path", "here"), [("/", "Characters"), ("/erschaffen", "Characters"), ("/werkstatt", "Engine"), ("/werkstatt/regeln", "Engine"),
                                            ("/werkstatt/text/prompt.night", "Engine"), ("/einstellungen", "Settings"), (f"/spiel/{PLAYER}", None),
                                            ("/gibtsnicht", None)])
def test_every_page_has_one_main_part_a_way_to_it_and_says_where_one_is(game_db, data_dir, test_wiki, path, here):
    html = Browser(make_app(data_dir, test_wiki)).get(path).text
    assert html.count("<main") == html.count("</main>") == 1 and html.count('id="inhalt"') == 1
    assert '<a class="sprungmarke" href="#inhalt">' in html
    assert [level for level, _ in _headings(html)].count(1) == 1
    marked = re.findall(r'<a href="[^"]*" aria-current="page">([^<]+)</a>', html)
    assert marked == ([here] if here else [])


def test_no_page_of_the_panel_says_a_heading_twice(game_db, data_dir, test_wiki):
    parts = re.split(r'<section class="tafel', Browser(make_app(data_dir, test_wiki)).get(f"/spiel/{PLAYER}").text)[1:]
    assert len(parts) == 9
    for part in parts:
        said = [text for _, text in _headings(part)]
        assert said and len(set(said)) == len(said), said


def test_a_page_that_is_not_there_says_so_and_leads_back(data_dir, test_wiki):
    page = Browser(make_app(data_dir, test_wiki)).get("/gibtsnicht")
    assert page.code == 404 and "<h1>Not found</h1>" in page.text and '<a class="knopf" href="/">Back to your characters</a>' in page.text


def test_the_engine_room_can_be_searched_and_keeps_the_long_words_for_the_item(game_db, data_dir, test_wiki):
    from valar import engine

    browser = Browser(make_app(data_dir, test_wiki))
    room = browser.get("/werkstatt").text
    assert "data-suche" in room and room.count("<li data-treffer>") == len(engine.TEXTS) + len(engine.KNOBS)
    assert browser.get("/werkstatt/regeln").text.count("data-treffer") == len(engine.KNOBS)
    about = engine.TEXTS["prompt.forms"].about
    assert "one form per line.</p>" in room and web.e(about) not in room
    assert web.e(about) in browser.get("/werkstatt/text/prompt.forms").text


def test_nothing_looks_touched_after_a_finger_has_left(data_dir):
    """A phone keeps :hover on whatever was tapped last, so every such rule stands under a pointer that can hover."""
    for path in sorted(web.STATIC_DIR.glob("*.css")):
        open_blocks, start, css = [], 0, re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        for at, sign in enumerate(css):
            if sign == "{":
                head = css[start:at].strip()
                assert ":hover" not in head.replace("(hover:hover)", "") or any("(hover:hover)" in block for block in open_blocks), f"{path.name}: {head}"
                open_blocks.append(head)
            elif sign == "}":
                open_blocks.pop()
            if sign in "{};":
                start = at + 1
        assert not open_blocks
