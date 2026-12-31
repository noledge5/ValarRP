"""Pictures from the author's ComfyUI (decision 302), against a ComfyUI that only pretends."""

import html
import io
import json
import re
import time
import urllib.error

import pytest

from tests.helpers import FakeTransport, chat
from tests.test_web import SHEET, Browser, make_app, test_wiki  # noqa: F401 (fixture)
from valar import engine, pictures, webview

WEBP = b"RIFF\x1a\x00\x00\x00WEBPVP8 fake"


class FakeComfy:
    def __init__(self, *, down=False, refuse=False, lacks=""):
        self.down, self.refuse, self.lacks, self.sent, self.uploaded = down, refuse, lacks, [], []

    def __call__(self, request, timeout=None):
        if self.down:
            raise OSError("connection refused")
        url = request.full_url
        if url.endswith("/upload/image"):
            name = re.search(rb'filename="([^"]+)"', request.data).group(1).decode()
            self.uploaded.append((name, request.data))
            body = {"name": name, "subfolder": "valarrp", "type": "input"}
        elif url.endswith("/prompt") and self.lacks and self.lacks.encode() in request.data:
            told = {"error": {"type": "prompt_outputs_failed_validation"}, "node_errors": {"1": {"class_type": "UNETLoader", "errors": [
                {"type": "value_not_in_list", "message": "Value not in list", "extra_info": {"received_value": self.lacks}}]}}}
            raise urllib.error.HTTPError(url, 400, "Bad Request", {}, io.BytesIO(json.dumps(told).encode()))
        elif url.endswith("/prompt"):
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
    monkeypatch.setattr(pictures, "PERIOD", "Long ago.")
    assert painter.next_prompt("leute", "wendel") == "Long ago.\n\nA charcoal sketch of Wendel, student. Red hair."
    assert painter.again("leute", "wendel")
    wait(painter)
    about = painter.about("leute", "wendel")
    assert about["prompt"] == "Long ago.\n\nA charcoal sketch of Wendel, student. Red hair." and "altered" not in about
    assert painter.again("leute", "wendel", "Wendel asleep.")  # decision 403: the author's own words are kept for the next time
    wait(painter)
    assert painter.about("leute", "wendel")["altered"] and painter.next_prompt("leute", "wendel") == "Wendel asleep."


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
    said = webview.render_speech("“Morning.”", ("wendel", "Wendel"))
    assert '<a class="gross gesicht" href="/bild/wendel' in said and '<img class="bild"' in said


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
    transport = FakeTransport()
    app = make_app(tmp_path / "daten", test_wiki, transport)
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
        transport.replies.append(chat(json.dumps({"sight": "Rain runs down an old wall and gathers between the stones."})))
        asked = browser.post("/spiel/grete-mueller/szene", {"zug": turn}, headers={"HTTP_ACCEPT": "application/json"})
        look = json.loads(asked.text)  # decision 403: first the prompt, nothing is sent yet
        assert asked.code == 200 and not look["wartet"] and not app.painter.busy() and not comfy.sent and "style=" not in look["szene"]
        prompt = html.unescape(re.search(r"<textarea[^>]*>(.*?)</textarea>", look["szene"], re.S).group(1))
        assert prompt.startswith("A world of magic without machines") and "through their own eyes" in prompt and "runs down an old wall" in prompt
        plain = browser.post("/spiel/grete-mueller/szene", {"zug": turn})  # without the script a page of its own
        assert plain.code == 200 and "Before it is painted" in plain.text and 'name="text"' in plain.text and not comfy.sent
        assert not transport.replies and prompt in html.unescape(plain.text)  # the model was asked once, its words stay with the turn (415)
        left = browser.post("/spiel/grete-mueller/szene", {"zug": turn, "text": prompt, "lassen": "1"}, headers={"HTTP_ACCEPT": "application/json"})
        assert "Paint this scene" in json.loads(left.text)["szene"] and not comfy.sent and not app.painter.busy()
        assert browser.post("/spiel/grete-mueller/szene", {"zug": turn, "text": "x" * (pictures.MAX_PROMPT + 1)}).code == 400
        sent = browser.post("/spiel/grete-mueller/szene", {"zug": turn, "text": prompt + "\r\nA <red> \"door\"."}, headers={"HTTP_ACCEPT": "application/json"})
        assert sent.code == 200 and "<red>" not in json.loads(sent.text)["szene"]
        wait(app.painter)
        assert app.painter.about("szenen", turn)["altered"] and app.painter.about("szenen", turn)["prompt"].endswith('\nA <red> "door".')
        prompt = app.painter.about("szenen", turn)["prompt"]
        assert comfy.sent[0]["prompt"]["14"]["inputs"]["text"] == prompt and not comfy.uploaded  # the workflow for scenes, nothing to follow (407)
        assert "gathers between the stones." in prompt and "Go home" not in prompt and "night, only candles" in prompt
        state = json.loads(browser.get("/spiel/grete-mueller/szene", f"zug={turn}").text)
        assert not state["wartet"] and f"/bild/szene/{turn}?v=" in state["szene"] and "Painted by Ideogram 4.6" in state["szene"]
        assert "Painted by Ideogram 4.6" in browser.get("/werkstatt/bilder").text
        assert browser.get(f"/bild/szene/{turn}").code == 200 and "Scenes (1)" in browser.get("/werkstatt/bilder").text
        again = browser.post("/spiel/grete-mueller/szene", {"zug": turn, "worte": "A grey  heron on\nthe wall"}, headers={"HTTP_ACCEPT": "application/json"})
        assert again.code == 200  # decision 387: the player's own words, as a second picture beside the first
        shown = json.loads(again.text)["szene"]
        assert 'name="worte" value="A grey heron on the wall"' in shown and shown.count("<img") == 1  # the first picture stays in sight
        own = html.unescape(re.search(r"<textarea[^>]*>(.*?)</textarea>", shown, re.S).group(1))
        browser.post("/spiel/grete-mueller/szene", {"zug": turn, "worte": "A grey heron on the wall", "text": own})
        wait(app.painter)
        own = app.painter.about("szenen", f"{turn}-2")["prompt"]
        assert "A grey heron on the wall." in own and "gathers between the stones" not in own and app.painter.scenes(turn) == [turn, f"{turn}-2"]
        state = json.loads(browser.get("/spiel/grete-mueller/szene", f"zug={turn}").text)["szene"]
        assert state.count("<img") == 2 and 'alt="A grey heron on the wall."' in state and "This scene once more" in state
        assert browser.post("/spiel/grete-mueller/szene", {"zug": turn, "was": "leute/nobody"}).code == 404
        for _ in range(4):
            browser.post("/spiel/grete-mueller/szene", {"zug": turn, "text": "Rain."})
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


def three(tmp_path):
    found = []
    for kind, key, name in (("orte", "hall", "the Great Hall"), ("leute", "wendel", "Wendel"), ("leute", "ida", "Ida")):
        path = tmp_path / f"{key}.webp"
        path.write_bytes(WEBP + key.encode())
        found.append(pictures.Reference(kind, key, name, path))
    return found


def test_a_scene_follows_the_pictures_of_the_place_and_the_people(tmp_path, comfy):  # decision 403
    painter, follow = pictures.Painter(tmp_path, opener=comfy), three(tmp_path)
    assert painter.scene("t1", {"words": "They talk.", "place": "hall", "light": "daylight", "people": ""}, "They talk.", follow)
    wait(painter)
    assert [name.rsplit("-", 1)[0] for name, _ in comfy.uploaded] == ["orte-hall", "leute-wendel", "leute-ida"]
    assert all(b'name="subfolder"\r\n\r\nvalarrp\r\n' in data and WEBP in data for _, data in comfy.uploaded)
    graph, about = comfy.sent[0]["prompt"], painter.about("szenen", "t1")
    loaded = {key: node["inputs"]["image"] for key, node in graph.items() if node["class_type"] == "LoadImage"}
    assert list(loaded.values()) == [f"valarrp/{name}" for name, _ in comfy.uploaded]  # the fourth place for one is left out
    text, latent = (next(n["inputs"] for n in graph.values() if n["class_type"] == kind) for kind in ("CLIPTextEncode", "ReferenceMultiLatent"))
    order = lambda inputs: [graph[v[0]]["inputs"]["image"][0] for k, v in inputs.items() if k.startswith("images.")]  # noqa: E731
    assert order(latent) == list(loaded)  # in the order of their numbers, or a face goes to another
    assert "They talk.\nImage 1 shows the place, the Great Hall" in text["text"] and "Image 3 shows Ida" in text["text"]
    assert "MagicPrompt" not in str(graph) and "Lora" not in str(graph)  # nobody rewrites what the player has read (406)
    assert not any(isinstance(v, list) and v[0] not in graph for node in graph.values() for v in node["inputs"].values())
    assert about["prompt"] == "They talk." and [one[1] for one in about["follows"]] == ["hall", "wendel", "ida"] and "plain_because" not in about


def person(name, *called, kind="leute"):
    return pictures.Reference(kind, name.lower(), name, None, called)


@pytest.mark.parametrize("told, sent", [  # decision 405: which face belongs to which name stands beside the name
    ("Ida Kessler: Small and quick. Ida hands Weil the book.", "Ida Kessler (image 2): Small and quick. Ida (image 2) hands Weil (image 3) the book."),
    ("Ida looks at Ida's hands, and Ida laughs. Then Ida goes.", "Ida (image 2) looks at Ida's hands, and Ida laughs. Then Ida (image 2) goes."),
    ("Ida’s hair is wet.", "Ida’s (image 2) hair is wet."),
    ("Magister Konstantin Weil nods; Magister Weil waits.", "Magister Konstantin Weil (image 3) nods; Magister Weil waits."),
    ("Ida (the girl in image 4) and Weil.", "Ida (the girl in image 4) and Weil (image 3)."),  # the player's own number stays
    ("Idaho and Grete in the Library.", "Idaho and Grete in the Library."),
])
def test_each_name_carries_the_number_of_its_picture(told, sent):
    follow = [person("Library", kind="orte"), person("Ida Kessler", "Ida", "Kessler"), person("Magister Konstantin Weil", "Konstantin", "Weil")]
    text = pictures.with_references(told, follow).split("\n")
    assert text[0] == sent and [line[:13] for line in text[1:]] == ["Image 1 shows", "Image 2 shows", "Image 3 shows"]


def test_without_the_place_the_numbers_move_up():
    assert pictures.with_references("Ida and Weil.", [person("Ida Kessler", "Ida"), person("Konstantin Weil", "Weil")]).startswith("Ida (image 1) and Weil (image 2).\nImage 1 shows Ida")


def test_two_of_one_family_are_told_apart(tmp_path, monkeypatch):
    from valar import scene
    monkeypatch.setattr(webview, "portrait", lambda key: tmp_path / key)
    monkeypatch.setattr(webview, "own_face", lambda key: None)
    follow = scene.followed([("leute", "a", "Ida Kessler"), ("leute", "b", "Jost Kessler")])
    assert pictures.with_references("Kessler nods at Jost.", follow).startswith("Kessler nods at Jost (image 2).")


def test_a_workflow_of_the_authors_own_may_take_fewer_pictures(tmp_path, comfy, monkeypatch):
    """An own workflow with three: the fourth was described in the prompt and never sent."""
    graph = json.loads(pictures.REFERENCE_WORKFLOW)
    mine = json.dumps({key: node for key, node in graph.items() if "{image4}" not in node["inputs"].values() and key != "12"})
    mine = json.dumps({key: {**node, "inputs": {k: v for k, v in node["inputs"].items() if not (isinstance(v, list) and v[0] == "12")}} for key, node in json.loads(mine).items()})
    assert pictures.slots() == 4 and pictures.slots(mine) == 3 and pictures.check_references(mine) is None
    monkeypatch.setattr(pictures, "REFERENCE_WORKFLOW", mine)
    path = tmp_path / "jost.webp"
    path.write_bytes(WEBP)
    follow = [*three(tmp_path), pictures.Reference("leute", "jost", "Jost", path, ("Jost",))]
    box = webview.render_prompt("/spiel/x", "t1", "They talk.", follow)
    assert box.count(" checked>") == 3 and 'value="leute/jost">' in box and "Your workflow takes 3 of them." in box
    painter = pictures.Painter(tmp_path, opener=comfy)
    painter.scene("t1", {"words": "They talk.", "place": "hall", "light": "daylight", "people": ""}, "Ida and Jost talk.", follow)
    wait(painter)
    assert len(comfy.uploaded) == 3 and "Jost" not in str(painter.about("szenen", "t1")["follows"])


def test_without_ideogram_the_scene_is_painted_from_words_and_says_why(tmp_path, monkeypatch):  # decision 403
    monkeypatch.setattr(pictures, "COMFY_URL", "http://comfy.test:8188")
    comfy = FakeComfy(lacks="ideogram_4.6_int8_convrot.safetensors")
    painter = pictures.Painter(tmp_path, opener=comfy)
    fields = {"words": "They talk.", "place": "hall", "light": "daylight", "people": ""}
    assert painter.scene("t1", fields, "They talk.", three(tmp_path))
    wait(painter)
    about = painter.about("szenen", "t1")
    assert "does not have ideogram_4.6_int8" in about["plain_because"] and painter.down_until == 0 and painter.last_problem == ""
    assert comfy.sent[0]["prompt"]["5"]["inputs"]["text"] == "They talk."  # nothing about pictures it does not get
    box = webview.render_scene("/spiel/x", "t1", [("t1", painter.path("szenen", "t1"), "", pictures.painted_by(about))], waiting=False, plain=about["plain_because"])
    assert "Painted by Krea 2" in box and "The workflow for scenes did not run, so the other one painted this." in box and "/werkstatt/text/pictures.scene_workflow" in box
    monkeypatch.setattr(pictures, "REFERENCES", False)  # switched off: not even asked
    comfy.uploaded.clear()
    assert painter.scene("t2", fields, "They talk.", three(tmp_path))
    wait(painter)
    assert not comfy.uploaded and "plain_because" not in painter.about("szenen", "t2")


def test_a_scene_without_any_picture_to_follow_is_painted_by_the_same_model(tmp_path, comfy):  # decision 407
    painter, fields = pictures.Painter(tmp_path, opener=comfy), {"words": "They talk.", "place": "a ford", "light": "daylight", "people": ""}
    assert painter.scene("t1", fields, "They talk.") and painter.ask("leute", "ida", "Ida.")
    wait(painter)
    scene, face = (one["prompt"] for one in comfy.sent)
    assert not comfy.uploaded and not any(node["class_type"] == "LoadImage" or "images.image0" in node["inputs"] for node in scene.values())
    assert not any(isinstance(v, list) and v[0] not in scene for node in scene.values() for v in node["inputs"].values())
    assert next(node for node in scene.values() if node["class_type"] == "CLIPTextEncode")["inputs"]["text"] == "They talk."
    assert pictures.painted_by(painter.about("szenen", "t1")) == "Ideogram 4.6" and pictures.painted_by(painter.about("leute", "ida")) == "Krea 2"
    assert "plain_because" not in painter.about("szenen", "t1") and face["1"]["inputs"]["unet_name"].startswith("Krea2")


def test_the_model_of_a_workflow_of_the_authors_own_goes_by_its_file():  # decision 407
    mine = {"1": {"class_type": "KSampler", "inputs": {"model": ["2", 0]}}, "2": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "own\\Heron <v2>.safetensors"}}}
    assert pictures.painted_by({"model": pictures._model(mine)}) == "Heron <v2>" and pictures._model({"1": {"class_type": "X"}}) == ""
    assert "Painted by Heron &lt;v2&gt;" in webview.painter("Heron <v2>")
    assert pictures.painted_by({}) == "" and webview.painter("") == ""  # one from before: nothing is said rather than guessed


def test_a_prompt_the_player_wrote_is_there_again_after_a_failure(tmp_path, comfy):  # decision 403
    painter, fields = pictures.Painter(tmp_path, opener=comfy), {"words": "They talk.", "place": "hall", "light": "daylight", "people": ""}
    comfy.refuse = True
    painter.scene("t1", fields, "They talk by the fire.")
    wait(painter)
    assert painter.drafted("szenen", "t1", fields) == "They talk by the fire."
    assert "A heron." in painter.drafted("szenen", "t1", fields | {"words": "A heron."})  # another wish starts afresh
    comfy.refuse = False
    painter.scene("t1", fields, "They talk by the fire.")
    wait(painter)
    assert "by the fire" not in painter.drafted("szenen", "t1", fields)


def test_without_a_model_the_end_of_the_story_is_painted_not_its_beginning():  # decision 415
    from valar import scene
    told = "The coach rolls into the square. " + "Its iron wheels grind over the stones. " * 14 + "Bailiffs in grey march past. A cat washes itself on a step."
    seen = scene.moment(told)
    assert seen.endswith("Bailiffs in grey march past. A cat washes itself on a step.") and seen.startswith("Its iron wheels") and len(seen) <= scene.MAX_MOMENT
    endless = "stone " * 200
    assert scene.moment(endless).startswith("…stone") and len(scene.moment(endless)) <= scene.MAX_MOMENT + 1


def test_no_she_says_is_left_where_the_words_were(monkeypatch):  # decision 403
    from valar import scene
    told = "Ida holds the book against her chest. “Not there,” she says. The rain beats on the windows. “Go,” he mutters, “now.”"
    assert scene.moment(told) == "Ida holds the book against her chest. The rain beats on the windows."
    assert scene.moment("“No.” Weil turns the page, says “no” again and lets the candle gutter.") == "Weil turns the page, says again and lets the candle gutter."


def test_what_stopped_a_workflow_is_said_in_its_own_words(tmp_path):  # decision 403
    messages = [["execution_start", {}], ["execution_error", {"node_type": "SamplerCustomAdvanced", "exception_message": "Allocation on device \n", "traceback": ["x" * 999]}]]
    assert pictures._stopped(messages) == "SamplerCustomAdvanced: Allocation on device"
    unknown = {"error": {"type": "missing_node_type", "message": "Node not found", "extra_info": {"class_type": "Ideogram46MagicPrompt"}}, "node_errors": {}}
    assert "does not know the node Ideogram46MagicPrompt" in pictures._refusal(unknown)
    assert pictures.check_references(pictures.REFERENCE_WORKFLOW) is None and "{image1}" in pictures.check_references(pictures.WORKFLOW)
    gone = pictures.Reference("leute", "ida", "Ida", tmp_path / "gone.webp")
    with pytest.raises(pictures.PictureError, match="not there any more"):
        pictures.Painter(tmp_path)._upload(gone)


def test_the_period_stands_before_people_and_places_not_before_a_beast(monkeypatch):  # decision 403
    person, place = {"name": "Ida", "role": "student", "description": ""}, {"name": "Hall", "within": "", "description": ""}
    assert all(pictures.prompt_for(kind, fields).startswith("A world of magic without machines") for kind, fields in (("leute", person), ("orte", place)))
    assert pictures.prompt_for("welt", {"name": "Snow owl", "what": "a creature", "description": ""}).startswith("A photograph of Snow owl")


def test_scenes_and_places_look_like_a_school_of_magic(monkeypatch):  # decision 415
    there = pictures.prompt_for("orte", pictures.place_fields("Storm Hall", "Five tables", college=True))
    away = pictures.prompt_for("orte", pictures.place_fields("Drowned Bell", "Low beams"))
    assert pictures.MAGIC in there and pictures.LOOK in there and pictures.MAGIC_AWAY in away and pictures.MAGIC not in away
    monkeypatch.setattr(pictures, "LOOK", "Drawn in ink.")
    old = {"place": "Library", "description": "", "light": "daylight", "people": "", "character": "an adult student", "moment": "Ida reads."}  # painted before 415
    assert "Drawn in ink." in (again := pictures.prompt_for("szenen", old)) and "eye level: Ida reads." in again
    for kind, words in (("szenen", pictures.SCENE_PROMPT), ("orte", pictures.PLACE_PROMPT), ("welt", pictures.WORLD_PROMPT), ("worte", pictures.WORDS_PROMPT)):
        assert "{look}" in words and pictures.check_prompt(kind)(words) is None
    theirs = "{place}. {description} {light} {people} {character} {moment}"  # a version of the author's own from before still works
    monkeypatch.setattr(pictures, "SCENE_PROMPT", theirs)
    assert pictures.check_prompt("szenen")(theirs) is None and "Ida reads." in pictures.prompt_for("szenen", old)
