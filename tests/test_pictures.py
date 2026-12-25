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
    assert "Wendel, student at Sturmfels" in painter.about("leute", "wendel")["prompt"]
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
    assert '<a class="gross" href="/bild/wendel' in html and '<img class="bild"' in html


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
