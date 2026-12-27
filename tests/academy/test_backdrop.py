"""The scene behind the story and the page for a roll that weighs something (decision 387). Runs with VALAR_SETTING=academy."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from tests.academy.test_dice import play, told
from tests.test_web import Browser
from valar import pictures, queries, scene, web, webview

AGAINST = {"skill": "Persuasion", "difficulty": "average", "against": "Ida Kessler", "reason": "talking her round"}
ALONE = {"skill": "Athletics", "difficulty": "hard", "against": None, "reason": "lifting the great shelf"}


@pytest.fixture
def app(conn, tmp_path):
    yield web.App(tmp_path, campaign_id=CAMPAIGN)
    webview.OWN_PICTURES = None


def rolled(conn, roll, text):
    return play(conn, text, *[told("Ida looks up from her book.", roll=roll)] * 3)[4]


def paint(app, key, words=None):
    path = app.painter.path("szenen", key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFF")
    path.with_suffix(".json").write_text('{"fields": {"words": "A cat."}}' if words else '{"fields": {"place": "Library"}}')


def behind(app, conn):
    page = Browser(app).get(f"/spiel/{PLAYER}").text
    return page.split('data-teil="kulisse" aria-hidden="true">')[1].split("</div>")[0]


def test_the_place_stands_behind_the_story_until_a_scene_is_painted_there(conn, app):
    conn.execute("UPDATE player SET location_id = 'library'")
    conn.execute("INSERT INTO exchange (campaign_id, request_id, player_id, player_input, narration, chronicle) VALUES (?, 'web-1', ?, 'I read.', 'Rain.', 'Day 1, 10:00: x')", (CAMPAIGN, PLAYER))
    assert "/bild/ort/library?v=" in behind(app, conn)
    paint(app, "web-1", words=True)  # the player's own words may show anything: not where the character stands
    assert "/bild/ort/library?v=" in behind(app, conn)
    paint(app, "web-1-2")
    assert "/bild/szene/web-1-2?v=" in behind(app, conn)


def test_a_scene_painted_elsewhere_is_left_behind(conn, app, monkeypatch):
    conn.execute("UPDATE player SET location_id = 'library'")
    conn.execute("INSERT INTO exchange (campaign_id, request_id, player_id, player_input, narration, chronicle) VALUES (?, 'web-1', ?, 'I eat.', 'Soup.', 'Day 1, 10:00: x')", (CAMPAIGN, PLAYER))
    paint(app, "web-1")
    monkeypatch.setattr(scene, "place_at", lambda *_: "storm_hall")
    assert "/bild/ort/library?v=" in behind(app, conn)


def test_a_roll_against_somebody_fills_the_page_with_who_is_there(conn, app):
    roll = rolled(conn, AGAINST, "I try to convince Ida to lend me the locked book.")
    assert roll.npc_roll and roll.weighty
    page = Browser(app).get(f"/spiel/{PLAYER}").text
    sheet = page.split("<section class=\"wurf-dialog")[1].split("</section>")[0]
    assert sheet.startswith(" gross") and 'class="wurf-bild" src="/bild/ort/library?v=' in sheet
    assert "Ida Kessler rolls against you." in sheet and sheet.count("rolls against you") == 1 and "/bild/kessler?v=" in sheet
    assert sheet.count('name="wurf"') == 20 and "data-wurf-jetzt" in sheet
    assert "DC" not in sheet and "bonus" not in sheet and "attitude" not in sheet  # hidden numbers stay hidden (296)
    assert "style=" not in sheet


def test_an_everyday_roll_stays_a_small_sheet(conn, app):
    assert not rolled(conn, ALONE, "I try to lift the great shelf off the floor.").weighty
    page = Browser(app).get(f"/spiel/{PLAYER}").text
    assert '<section class="wurf-dialog" data-wurf' in page and "wurf-bild" not in page and "wurf-leute" not in page


def test_the_author_can_keep_the_small_sheet(conn, app, monkeypatch):
    rolled(conn, AGAINST, "I try to convince Ida to lend me the locked book.")
    monkeypatch.setattr(webview, "BIG_ROLLS", False)
    page = Browser(app).get(f"/spiel/{PLAYER}").text
    assert '<section class="wurf-dialog" data-wurf' in page and "Ida Kessler rolls against you." in page


def test_raw_magic_and_a_loss_weigh_a_known_formula_does_not():
    held = type("Magic", (), {"charge": 6})()
    assert queries._open_roll_view(row(cast={"cost": 2, "burn_die": 5}), held).weighty
    assert not queries._open_roll_view(row(cast={"cost": 2, "burn_die": 5, "formula_id": "spark"}), held).weighty
    assert queries._open_roll_view(row(cast={"cost": 9, "burn_die": 5, "formula_id": "spark"}), held).weighty
    loss = {"type": "stake", "outcomes": ["near_miss", "failure", "fumble"], "effects": [{"type": "pay_money", "pennies": 5}], "label": "5 pennies"}
    gain = loss | {"outcomes": ["success", "critical_success"], "effects": [{"type": "add_money", "pennies": 5}]}
    assert queries._open_roll_view(row(stakes=[loss]), held).weighty and not queries._open_roll_view(row(stakes=[gain]), held).weighty


def row(cast=None, stakes=()):
    return {"player_id": PLAYER, "skill_id": "SKILL-301", "difficulty": "DIFF-03", "dc": 12, "bonus": 0, "ticks_on_success": 1, "reason": "x", "minutes": 5,
            "npc_roll_json": None, "on_success_json": json.dumps(list(stakes)), "cast_json": json.dumps(cast) if cast else None}


def test_the_new_settings_stand_in_the_engine_room():
    from valar import engine
    assert "rule.big_rolls" in engine.KNOBS and {"pictures.words", "pictures.world"} <= set(engine.TEXTS)
    assert pictures.check_prompt("worte")(pictures.WORDS_PROMPT) is None and pictures.check_prompt("welt")(pictures.WORLD_PROMPT) is None
