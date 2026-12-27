"""Pictures from the author's ComfyUI (decision 302), against a ComfyUI that only pretends."""

import io
import json
import time

import pytest

from tests.test_web import SHEET, Browser, make_app, test_wiki  # noqa: F401 (fixture)
from valar import engine, pictures, webview

WEBP = b"RIFF\x1a\x00\x00\x00WEBPVP8 fake"


class FakeComfy:
    def __init__(self, *, down=False, refuse=False):
        self.down, self.refuse, self.sent = down, refuse, []

    def __call__(self, request, timeout=None):
        if self.down:
            raise OSError("connection refused")
        url = request.full_url
        if url.endswith("/prompt"):
            self.sent.append(json.loads(request.data))
            body = {"error": "bad node"} if self.refuse else {"prompt_id": "p1"}
        elif "/history/" in url:
            body = {"p1": {"status": {"completed": True, "status_str": "success"},
                           "outputs": {"11": {"images": [{"filename": "picture_00001_.webp", "subfolder": "valarrp", "type": "output"}]}}}}
        elif "/view?" in url:
            return io.BytesIO(WEBP)
        else:
            body = {}
        return io.BytesIO(json.dumps(body).encode())


@pytest.fixture(autouse=True)
def short_idle(monkeypatch):
    monkeypatch.setattr(pictures, "IDLE_S", 0.2)  # waiting for the thread's end is waiting for this


@pytest.fixture
def comfy(monkeypatch):
    monkeypatch.setattr(pictures, "COMFY_URL", "http://comfy.test:8188")
    return FakeComfy()


def wait(painter):
    if painter.thread is not None:
        painter.thread.join(timeout=5)


def test_the_workflow_gets_the_prompt_and_numbers_and_a_broken_one_is_refused():
    graph = pictures.fill(pictures.WORKFLOW, {"prompt": 'Wendel "the red"', "seed": 7, "width": 1024, "height": 1024,
                                              "out_width": 384, "out_height": 384})
    assert graph["5"]["inputs"]["text"] == 'Wendel "the red"' and graph["8"]["inputs"]["seed"] == 7
    assert graph["10"]["inputs"]["width"] == 384 and graph["7"]["inputs"]["height"] == 1024
    assert pictures.check_workflow(pictures.WORKFLOW) is None
    assert "JSON" in pictures.check_workflow("{nope")
    assert "{prompt}" in pictures.check_workflow('{"1": {"class_type": "X", "inputs": {}}}')
    assert "Unknown placeholder" in pictures.check_prompt("leute")("{name} {within}")


def test_a_person_is_painted_once_in_the_background_and_kept(tmp_path, comfy):
    painter = pictures.Painter(tmp_path, opener=comfy)
    npc = type("Npc", (), {"npc_id": "wendel", "name": "Wendel", "template_title": "student", "description": "Red hair."})
    assert painter.person(npc)
    wait(painter)
    assert painter.picture("leute", "wendel").read_bytes() == WEBP
    assert "Wendel, student, in the world of Sturmfels" in painter.about("leute", "wendel")["prompt"]
    assert comfy.sent[0]["prompt"]["10"]["inputs"]["width"] == pictures.PORTRAIT_PX
    assert not painter.person(npc)  # painted: not again
    assert painter.again("leute", "wendel")  # unless asked
    wait(painter)
    assert len(comfy.sent) == 2


def test_paint_again_uses_the_prompt_as_it_is_now(tmp_path, comfy, monkeypatch):  # decision 303
    painter = pictures.Painter(tmp_path, opener=comfy)
    npc = type("Npc", (), {"npc_id": "wendel", "name": "Wendel", "template_title": "student", "description": "Red hair"})
    assert painter.person(npc)
    wait(painter)
    assert "Red hair. " in painter.about("leute", "wendel")["prompt"]  # a description without a full stop gets one
    monkeypatch.setattr(pictures, "PORTRAIT_PROMPT", "A charcoal sketch of {name}, {role}. {description}")
    assert painter.again("leute", "wendel")
    wait(painter)
    assert painter.about("leute", "wendel")["prompt"] == "A charcoal sketch of Wendel, student. Red hair."


def test_no_address_no_pictures_and_a_silent_comfyui_is_left_alone(tmp_path, monkeypatch):
    painter = pictures.Painter(tmp_path, opener=FakeComfy())
    assert not painter.ask("orte", "hall", "A hall.")
    monkeypatch.setattr(pictures, "COMFY_URL", "http://comfy.test:8188")
    down = pictures.Painter(tmp_path, opener=FakeComfy(down=True))
    assert down.ask("orte", "hall", "A hall.")
    wait(down)
    assert down.picture("orte", "hall") is None and "refused" in down.last_problem
    assert not down.ask("orte", "kitchen", "A kitchen.")  # resting
    refused = pictures.Painter(tmp_path, opener=FakeComfy(refuse=True))
    refused.ask("orte", "hall", "A hall.")
    wait(refused)
    assert "refused the workflow" in refused.last_problem and refused.down_until == 0


def test_a_comfyui_away_for_a_while_costs_no_tries(tmp_path, monkeypatch):  # decision 309
    monkeypatch.setattr(pictures, "COMFY_URL", "http://comfy.test:8188")
    clock = [0.0]
    comfy = FakeComfy(down=True)
    painter = pictures.Painter(tmp_path, opener=comfy, now=lambda: clock[0])
    for _ in range(pictures.MAX_TRIES + 2):  # the PC asleep through several turns
        clock[0] += pictures.DOWN_SECONDS + 1
        assert painter.ask("leute", "wendel", "Wendel.")
        wait(painter)
    comfy.down = False
    clock[0] += pictures.DOWN_SECONDS + 1
    assert painter.ask("leute", "wendel", "Wendel.")
    wait(painter)
    assert painter.picture("leute", "wendel") is not None


def test_a_portrait_is_a_link_to_the_picture_large(tmp_path, monkeypatch):  # decision 309
    (tmp_path / "leute").mkdir()
    (tmp_path / "leute" / "wendel.webp").write_bytes(WEBP)
    monkeypatch.setattr(webview, "OWN_PICTURES", tmp_path)
    html = webview.render_speech("“Morning.”", ("wendel", "Wendel"))
    assert '<a class="gross gesicht" href="/bild/wendel' in html and '<img class="bild"' in html


def test_play_asks_for_the_place_and_the_pages_show_it(tmp_path, test_wiki, monkeypatch):
    comfy = FakeComfy()
    app = make_app(tmp_path / "daten", test_wiki)
    monkeypatch.setattr(pictures, "COMFY_URL", "http://comfy.test:8188")  # after the room set the built-in one
    app.painter.open = comfy
    try:
        browser = Browser(app)
        browser.post("/erschaffen", SHEET)
        played = browser.post("/spiel/grete-mueller", {"request_id": "web-" + "a" * 32, "eingabe": "look"})
        wait(app.painter)
        painted = app.painter.all()
        assert played.code in (200, 303) and any(kind == "orte" for kind, _, _ in painted), app.painter.last_problem
        kind, key, _ = next(p for p in painted if p[0] == "orte")
        assert browser.get(f"/bild/ort/{key}").code == 200
        assert 'class="ort-bild"' in browser.get("/spiel/grete-mueller", "zeige=ort").text
        listing = browser.get("/werkstatt/bilder").text
        assert key in listing and "Paint again" in listing
        browser.post(f"/werkstatt/bild/orte/{key}", {"aktion": "loeschen"})
        assert app.painter.picture("orte", key) is None
    finally:
        webview.OWN_PICTURES = None
        engine.Room(tmp_path / "leer").apply()


def test_the_address_is_a_rule_of_the_engine_room(tmp_path):
    room = engine.Room(tmp_path)
    room.apply()
    try:
        assert room.set_value("rule.comfy_url", "not an address") is not None
        assert room.set_value("rule.comfy_url", "http://192.168.1.179:8188/") is None
        assert pictures.COMFY_URL == "http://192.168.1.179:8188"
    finally:
        engine.Room(tmp_path / "leer").apply()
    assert pictures.COMFY_URL == ""


def test_a_scene_is_painted_from_the_turn_when_asked(tmp_path, test_wiki, monkeypatch):  # decision 346
    from contextlib import closing
    comfy = FakeComfy()
    app = make_app(tmp_path / "daten", test_wiki)
    app.painter.open = comfy
    turn = "web-" + "b" * 32
    try:
        browser = Browser(app)
        browser.post("/erschaffen", SHEET)
        with closing(app._connect()) as conn:
            campaign_id = conn.execute("SELECT campaign_id FROM player WHERE player_id = 'grete-mueller'").fetchone()[0]
            conn.execute("INSERT INTO exchange (campaign_id, request_id, player_id, player_input, narration, chronicle)"
                         " VALUES (?, ?, 'grete-mueller', 'Ich warte.', ?, 'Day 1, 22:10: waited')",
                         (campaign_id, turn, "Rain runs down the old wall and gathers between the stones. “Go home,” somebody says."))
            conn.commit()
        assert "Paint this scene" not in browser.get("/spiel/grete-mueller").text  # no address: no button
        assert browser.post("/spiel/grete-mueller/szene", {"zug": turn}).code == 409
        monkeypatch.setattr(pictures, "COMFY_URL", "http://comfy.test:8188")
        assert "Paint this scene" in browser.get("/spiel/grete-mueller").text
        asked = browser.post("/spiel/grete-mueller/szene", {"zug": turn}, headers={"HTTP_ACCEPT": "application/json"})
        assert asked.code == 200 and json.loads(asked.text)["szene"]
        wait(app.painter)
        prompt = app.painter.about("szenen", turn)["prompt"]
        assert "gathers between the stones." in prompt and "Go home" not in prompt and "night, only candles" in prompt
        state = json.loads(browser.get("/spiel/grete-mueller/szene", f"zug={turn}").text)
        assert not state["wartet"] and f"/bild/szene/{turn}?v=" in state["szene"]
        assert browser.get(f"/bild/szene/{turn}").code == 200 and "Scenes (1)" in browser.get("/werkstatt/bilder").text
        again = browser.post("/spiel/grete-mueller/szene", {"zug": turn, "worte": "A grey  heron on\nthe wall"}, headers={"HTTP_ACCEPT": "application/json"})
        assert again.code == 200  # decision 387: the player's own words, as a second picture beside the first
        wait(app.painter)
        own = app.painter.about("szenen", f"{turn}-2")["prompt"]
        assert "A grey heron on the wall." in own and "gathers between the stones" not in own and app.painter.scenes(turn) == [turn, f"{turn}-2"]
        state = json.loads(browser.get("/spiel/grete-mueller/szene", f"zug={turn}").text)["szene"]
        assert state.count("<img") == 2 and 'alt="A grey heron on the wall."' in state and "This scene once more" in state
        assert browser.post("/spiel/grete-mueller/szene", {"zug": turn, "was": "leute/nobody"}).code == 404
        for _ in range(4):
            browser.post("/spiel/grete-mueller/szene", {"zug": turn})
            wait(app.painter)
        assert len(app.painter.scenes(turn)) == pictures.MAX_SCENES
        assert "<form" not in json.loads(browser.get("/spiel/grete-mueller/szene", f"zug={turn}").text)["szene"]
        for wrong in ("web-" + "c" * 32, "../x", ""):
            assert browser.post("/spiel/grete-mueller/szene", {"zug": wrong}).code == 404
        comfy.down = True
        assert app.painter.again("szenen", turn)
        wait(app.painter)
        assert f"szenen/{turn}" in app.painter.last_problem and app.painter.picture("szenen", turn) is not None
    finally:
        webview.OWN_PICTURES = None
        engine.Room(tmp_path / "leer").apply()


def test_the_fixed_picture_wins_unless_the_author_wants_their_own(tmp_path, monkeypatch):  # decision 345
    shipped = tmp_path / "shipped"
    shipped.mkdir()
    for folder, key in (("leute", "wendel"), ("orte", "hall")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / f"{key}.webp").write_bytes(WEBP)
        (shipped / f"{key}.webp").write_bytes(b"shipped")
    monkeypatch.setattr(webview, "OWN_PICTURES", tmp_path)
    monkeypatch.setattr(webview, "PORTRAIT_DIR", shipped)
    monkeypatch.setattr(webview, "PHOTO_DIR", shipped)
    assert webview.portrait("wendel").parent == shipped and webview.place_picture("hall").parent == shipped
    monkeypatch.setattr(webview, "OWN_FIRST", True)
    assert webview.portrait("wendel").parent.name == "leute" and webview.place_picture("hall").parent.name == "orte"
