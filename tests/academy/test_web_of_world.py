"""The web of the world: every entry and what play added, with their ties (decision 387). Runs with VALAR_SETTING=academy."""

import json
import re

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from tests.academy.test_drift import stand
from tests.test_pictures import FakeComfy, wait
from tests.test_web import Browser
from valar import pictures, places, ties, web, webview
from valar.content import CONTENT
from valar.wiki import default_wiki


def grow(conn):
    """A place, a person, a story and two small truths, as play sets them down."""
    conn.execute("INSERT INTO grown_place VALUES (?, 'red_heron', 'sturmhagen', 'The Red Heron', 'A low alehouse.', 20)", (CAMPAIGN,))
    row = dict(conn.execute("SELECT * FROM npc WHERE campaign_id = ? LIMIT 1", (CAMPAIGN,)).fetchone())
    row |= {"npc_id": "odo_brack", "name": "Odo Brack", "description": "The landlord.", "location_id": "red_heron", "home": "red_heron",
            "origin": "Skarn", "secret": "He waters the beer.", "wants": "Quiet.", "fears": "The watch.", "circle": None, "role": None}
    conn.execute(f"INSERT INTO npc ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    conn.execute("INSERT INTO storyline VALUES (?, 's1', 'The missing cask', 'A cask has gone from the cellar of Odo.', 'red_heron', 0, 1, 1)", (CAMPAIGN,))
    conn.executemany("INSERT INTO lore (campaign_id, about, text, game_minutes) VALUES (?, ?, ?, 5)",
                     [(CAMPAIGN, "Ironwind", "Their banner was burnt."), (CAMPAIGN, "The Salt Song", "The boatmen of Skarn sing it before a storm.")])


def drawn(conn, known=frozenset()):
    return ties.web_of(conn, places.grown(conn, CAMPAIGN, CONTENT), default_wiki(), CAMPAIGN, PLAYER, set(known))


def test_the_written_world_hangs_together(conn):
    found = drawn(conn)
    assert len(found.entries) > 200 and {one.kind for one in found.entries.values()} == set(ties.KINDS) - {"story"}
    assert found.ties[("glass-boar", "storm-ground")] == "found in" and ("stockfish", "skarn") in found.ties
    assert any({a, b} == {"dornhagen", "hohenbrueck-margraviate"} for a, b in found.ties)
    tied = {end for pair in found.ties for end in pair}
    assert len(set(found.entries) - tied) <= 3 and not any(one.new for one in found.entries.values())
    assert found.entries["asar"].asleep > 20  # the towns nobody has named yet are counted, not drawn


def test_what_play_added_is_marked_and_tied(conn):
    grow(conn)
    found = drawn(conn)
    assert {key for key, one in found.entries.items() if one.new} >= {"place:red_heron", "person:odo_brack", "story:s1"}
    assert found.ties[("place:red_heron", "sturmhagen")] == "part of" and found.ties[("person:odo_brack", "skarn")] == "comes from"
    assert found.ties[("story:s1", "person:odo_brack")] == "is about" and found.ties[("story:s1", "place:red_heron")] == "happens in"
    assert found.entries["ironwind"].notes == ["Their banner was burnt."]  # a truth stands with the entry it is about
    song = next(key for key, one in found.entries.items() if one.name == "The Salt Song")
    assert found.ties[(song, "skarn")] == "speaks of"


def test_a_realm_carries_how_it_stands(conn):
    stand(conn, {"dornhagen.harvest": 5})
    assert any("famine" in note for note in drawn(conn).entries["dornhagen"].notes)


def test_nothing_is_given_away(conn, tmp_path):
    grow(conn)
    secret = [place for place in CONTENT.locations.values() if place.secret]
    told = json.dumps([[one.name, one.text, one.notes] for one in drawn(conn).entries.values()])
    names = {one.name for one in drawn(conn).entries.values()}
    assert secret and not names & {place.name for place in secret}
    assert secret[0].name in {one.name for one in drawn(conn, {secret[0].location_id}).entries.values()}
    hidden = [text for member in CONTENT.cast for text in (member.secret, member.wants, member.fears) if len(text) > 20] + ["He waters the beer", "The watch."]
    hidden += [text for thread in CONTENT.threads.values() for text in (thread.truth,) if text]
    page = Browser(web.App(tmp_path, campaign_id=CAMPAIGN)).get("/werkstatt/welt.json").text
    assert hidden and not any(text in told or text in page for text in hidden)


def test_the_page_draws_it_and_lists_it_without_a_script(conn, tmp_path):
    grow(conn)
    conn.execute("UPDATE npc SET description = '<script>1</script>' WHERE npc_id = 'odo_brack'")
    browser = Browser(web.App(tmp_path, campaign_id=CAMPAIGN))
    assert "/werkstatt/welt" in browser.get("/werkstatt").text
    page = browser.get("/werkstatt/welt")
    assert page.code == 200 and "The Red Heron" in page.text and 'href="#skarn"' in page.text and "style=" not in page.text
    assert "<script>1" not in page.text and "&lt;script&gt;1" in page.text
    data = json.loads(browser.get("/werkstatt/welt.json", f"figur={PLAYER}").text)
    assert all(a < len(data["entries"]) and b < len(data["entries"]) and what in data["words"] for a, b, what in data["ties"])
    assert {entry["kind"] for entry in data["entries"]} <= set(data["kinds"])
    assert next(entry for entry in data["entries"] if entry["id"] == "sturmhagen")["picture"].startswith("/bild/ort/")
    assert browser.get("/werkstatt/welt", "figur=nobody").code == 404
    for name in ("/netz.js", "/netz.css"):
        assert browser.get(name).code == 200


@pytest.fixture
def painting(conn, tmp_path, monkeypatch):
    app = web.App(tmp_path, campaign_id=CAMPAIGN)  # applies the engine room, so the address comes after it
    monkeypatch.setattr(pictures, "COMFY_URL", "http://comfy.test:8188")
    monkeypatch.setattr(pictures, "IDLE_S", 0.2)
    app.painter.open = FakeComfy()
    yield app
    webview.OWN_PICTURES = None


def test_an_entry_is_painted_from_its_card(conn, painting):
    grow(conn)
    browser = Browser(painting)
    cards = {entry["id"]: entry for entry in json.loads(browser.get("/werkstatt/welt.json").text)["entries"]}
    assert cards["person:odo_brack"]["paint"] and cards["mountains"]["paint"] and not cards["skarn"]["paint"]
    assert not cards["glass-boar"]["paint"] and cards["glass-boar"]["picture"].startswith("/welt/")  # its photograph ships
    for key, kind, own in (("person:odo_brack", "leute", "odo_brack"), ("mountains", "welt", "mountains"), ("place:red_heron", "orte", "red_heron")):
        assert browser.post("/werkstatt/welt/bild", {"figur": PLAYER, "was": key}).code == 200
        wait(painting.painter)
        shown = json.loads(browser.get("/werkstatt/welt/bild", f"figur={PLAYER}&was={key}").text)
        assert not shown["wartet"] and browser.get(shown["picture"].split("?")[0]).code == 200 and painting.painter.picture(kind, own)
    assert "High mountains, a landscape" in painting.painter.about("welt", "mountains")["prompt"]
    for wrong in ("skarn", "nothing", "../x", ""):
        assert browser.post("/werkstatt/welt/bild", {"figur": PLAYER, "was": wrong}).code == 404
    assert "landscapes (1)" in browser.get("/werkstatt/bilder").text


def test_whom_a_turn_names_can_be_painted_under_it(conn, painting):  # decision 387
    grow(conn)
    turn = "web-" + "d" * 32
    conn.execute("INSERT INTO exchange (campaign_id, request_id, player_id, player_input, narration, chronicle) VALUES (?, ?, ?, 'I look.', ?, 'Day 1, 10:00: x')",
                 (CAMPAIGN, turn, PLAYER, "Odo chases a snow owl from the rafters while a glass boar grunts outside."))
    browser = Browser(painting)
    box = json.loads(browser.get(f"/spiel/{PLAYER}/szene", f"zug={turn}").text)["szene"]
    assert ">Odo Brack</button>" in box and ">Snow owl</button>" in box and "Glass boar" not in box and "style=" not in box
    look = browser.post(f"/spiel/{PLAYER}/szene", {"zug": turn, "was": "leute/odo_brack"}, headers={"HTTP_ACCEPT": "application/json"})
    shown = json.loads(look.text)["szene"]  # decision 403: the prompt first, and a portrait follows no picture
    assert 'name="was" value="leute/odo_brack"' in shown and "Odo Brack, " in shown and "vorlage" not in shown and not painting.painter.busy()
    browser.post(f"/spiel/{PLAYER}/szene", {"zug": turn, "was": "leute/odo_brack", "text": "Odo with a black eye."})
    wait(painting.painter)
    assert painting.painter.about("leute", "odo_brack")["prompt"] == "Odo with a black eye."
    done = json.loads(browser.get(f"/spiel/{PLAYER}/szene", f"zug={turn}&was=leute/odo_brack").text)["szene"]
    assert '<figure class="gemalt">' in done and "/bild/odo_brack?v=" in done and ">Odo Brack</button>" not in done
    assert browser.post(f"/spiel/{PLAYER}/szene", {"zug": turn, "was": "welt/skarn"}).code == 404
    browser.post(f"/spiel/{PLAYER}/szene", {"zug": turn, "was": "welt/snow-owl", "text": "A snow owl."})
    wait(painting.painter)
    assert "/bild/welt/snow-owl?v=" in browser.get(f"/spiel/{PLAYER}").text  # the story shows it where it is named


def test_a_scene_offers_the_pictures_of_the_place_and_the_people_and_sends_the_ticked(conn, painting):  # decision 403
    turn = "web-" + "e" * 32
    here = conn.execute("SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?", (CAMPAIGN, PLAYER)).fetchone()[0]
    conn.execute("INSERT INTO exchange (campaign_id, request_id, player_id, player_input, narration, chronicle) VALUES (?, ?, ?, 'I look.', ?, 'Day 1, 10:00: x')",
                 (CAMPAIGN, turn, PLAYER, "Magister Weil bends over a chart while Vossberg holds the lamp for him, close to the window."))
    own = webview.own_picture.path(webview.OWN_PICTURES, PLAYER)  # the author's own picture of their character goes to no model (401)
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_bytes(b"mine")
    url, headers = f"/spiel/{PLAYER}/szene", {"HTTP_ACCEPT": "application/json"}
    box = json.loads(Browser(painting).post(url, {"zug": turn}, headers=headers).text)["szene"]
    offered = re.findall(r'name="vorlage" value="([^"]+)" checked', box)
    assert offered == [f"orte/{here}", "leute/weil", "leute/vossberg"] and PLAYER not in " ".join(offered) and "style=" not in box
    Browser(painting).post(url, [("zug", turn), ("text", "Weil alone."), ("vorlage", "leute/weil"), ("vorlage", "leute/kehr"), ("vorlage", f"leute/{PLAYER}")])
    wait(painting.painter)
    assert [name.rsplit("-", 1)[0] for name, _ in painting.painter.open.uploaded] == ["leute-weil"]  # ticked and offered, nobody else
    about = painting.painter.about("szenen", turn)
    assert [one[:2] for one in about["follows"]] == [["leute", "weil"]]
    listing = Browser(painting).get("/werkstatt/bilder").text
    assert "Follows the pictures of:" in listing and ">Weil alone.</textarea>" in listing
    Browser(painting).post(f"/werkstatt/bild/szenen/{turn}", {"aktion": "nochmal", "text": "Weil asleep."})
    wait(painting.painter)
    assert painting.painter.about("szenen", turn)["prompt"] == "Weil asleep." and len(painting.painter.open.uploaded) == 2
    Browser(painting).post(url, {"zug": turn, "text": "Nobody ticked."})
    wait(painting.painter)
    assert len(painting.painter.open.uploaded) == 2 and "follows" not in painting.painter.about("szenen", f"{turn}-2")
