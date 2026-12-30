"""The engine room (decision 301): the author's own prompts, messages, rules and data files, and notes for Claude."""

import pytest

from tests.helpers import FakeTransport
from tests.test_web import CONTENT, Browser, make_app, test_wiki  # noqa: F401 (fixture)
from valar import engine, night, setting, texts, turn_pipeline, web


@pytest.fixture
def room(tmp_path):
    room = engine.Room(tmp_path / "daten")
    room.apply()
    yield room
    engine.Room(tmp_path / "leer").apply()  # everything back to built-in for the other tests


def test_a_prompt_of_the_author_is_used_from_the_next_call_and_back_to_built_in_restores_it(room):
    assert room.save_text("prompt.storyteller", "You tell a quiet story. World: {world}") is None
    assert turn_pipeline.load_story_prompt().startswith("You tell a quiet story. World: ")
    assert "[[Lene Achterberg]]" in turn_pipeline.load_story_prompt()  # decision 306: the speaker marks are added
    assert room.save_text("prompt.night", "Night prompt of my own.") is None and night.PROMPT == "Night prompt of my own."
    room.reset_text("prompt.night")
    assert night.PROMPT == engine.TEXTS["prompt.night"].builtin()
    assert room.versions("prompt.night")  # the replaced version is kept


def test_a_message_keeps_its_placeholders(room):
    assert "Unknown placeholder" in room.save_text("message.not_here", "{whom} is gone")
    assert room.save_text("message.not_here", "Nobody named {who} around") is None
    assert texts.t("not_here", who="Wendel") == "Nobody named Wendel around"


def test_rules_are_checked_set_live_and_reset(room):
    assert room.set_value("rule.hands_points", "500") == "Between 0 and 100."
    assert room.set_value("rule.hands_points", "35") is None and turn_pipeline.HANDS_POINTS == 35
    assert room.set_value("rule.hands_answer", "aus") is None and turn_pipeline.HANDS_ANSWER is False
    assert room.set_value("rule.harm_words", "slap, poke") is None
    assert turn_pipeline.body_act("I poke Wendel") and not turn_pipeline.unwanted_act("I punch Wendel")
    room.reset_value("rule.harm_words")
    assert turn_pipeline.unwanted_act("I punch Wendel") and not turn_pipeline.body_act("I poke Wendel")
    assert "rule.hands_points" in room.changed() and room.rule_history()


def test_a_data_file_that_does_not_fit_is_refused(room):
    assert "Not valid YAML" in room.save_text("data.rules", "a: [b")
    assert "Does not fit" in room.save_text("data.rules", "language: English")
    assert room.own_text("data.rules") is None
    good = setting.builtin_data("rules.yaml") + "\n# the author's own\n"
    assert room.save_text("data.rules", good) is None and room.data_state("data.rules") == "saved"


def test_notes_for_claude_are_kept_marked_and_exported(room):
    assert room.add_note("rule.hands_points", "Scale it with how bad the act was.") is None
    assert room.add_note("general", "The night feels empty.") is None
    assert room.add_note("nonsense", "x") == "Unknown aspect."
    room.mark(2, "erledigt")
    text = room.notes_markdown()
    assert "Scale it with how bad the act was." in text and "## Done (1)" in text and "rule.hands_points" in text


def test_the_pages_edit_save_and_keep_a_failed_edit(tmp_path, test_wiki):
    browser = Browser(make_app(tmp_path / "daten", test_wiki))
    try:
        overview = browser.get("/werkstatt").text
        assert "Engine room" in overview and "The storyteller" in overview and 'href="/werkstatt"' in overview
        saved = browser.post("/werkstatt/text/message.not_here", {"aktion": "speichern", "text": "Away: {who}"})
        assert saved.code in (200, 303)
        assert "Away: {who}" in browser.get("/werkstatt/text/message.not_here").text
        failed = browser.post("/werkstatt/text/message.not_here", {"aktion": "speichern", "text": "Away: {whom} now"})
        assert failed.code == 400 and "Away: {whom} now" in failed.text  # the edit is not lost
        browser.post("/werkstatt/regel/rule.max_fine", {"aktion": "speichern", "wert": "300"})
        assert 'value="300"' in browser.get("/werkstatt/regeln").text
        browser.post("/werkstatt/notiz", {"key": "general", "text": "Make the night busier.", "zurueck": "/werkstatt#notes"})
        assert "Make the night busier." in browser.get("/werkstatt/notizen.md").text
    finally:
        engine.Room(tmp_path / "leer").apply()


def test_a_language_stored_by_an_older_version_is_passed_over(tmp_path):  # decision 359
    folder = tmp_path / "werkstatt"
    folder.mkdir()
    (folder / "rules.json").write_text('{"rule.language": "German", "rule.day_sleep_unknown": 3}', encoding="utf-8")
    room = engine.Room(tmp_path)
    room.apply()
    assert "rule.language" not in engine.KNOBS and setting.LANGUAGE == "English"


# --- back to the built-in version once, as the author asked (decision 399) ---


def open_app(tmp_path, test_wiki):
    return web.App(tmp_path / "daten", content=CONTENT, wiki=test_wiki, transport=FakeTransport(), environ={}, with_vault=True)


def test_the_authors_storyteller_goes_back_to_the_built_in_one_once_and_is_kept(tmp_path, test_wiki):
    room = engine.Room(tmp_path / "daten")
    assert room.save_text("prompt.storyteller", "You tell a quiet story. World: {world}") is None
    assert room.save_text("prompt.world", "A small island.") is None
    assert room.save_text("prompt.night", "Night prompt of my own.") is None
    app = open_app(tmp_path, test_wiki)
    assert app.room.own_text("prompt.storyteller") is None and app.room.own_text("prompt.world") is None
    assert not turn_pipeline.load_story_prompt().startswith("You tell a quiet story")
    assert app.room.own_text("prompt.night") == "Night prompt of my own."  # nobody asked for this one
    kept = [app.room.version("prompt.storyteller", stamp) for stamp in app.room.versions("prompt.storyteller")]
    assert "You tell a quiet story. World: {world}" in kept
    assert app.room.save_text("prompt.storyteller", "A later one of my own. {world}") is None  # what they write from now on stays
    again = open_app(tmp_path, test_wiki)
    assert again.room.own_text("prompt.storyteller") == "A later one of my own. {world}"
    engine.Room(tmp_path / "leer").apply()


def test_an_edited_world_note_goes_back_once_and_is_kept(tmp_path, test_wiki):
    first = open_app(tmp_path, test_wiki)
    note = first.vault.root / "World" / "World.md"
    note.write_text("---\ntype: world\n---\nA small island of my own.\n", encoding="utf-8")
    (first.room.dir / engine.RETURNED).unlink()  # as in a data folder from before
    again = open_app(tmp_path, test_wiki)
    assert again.vault.world()[1].strip() == again.vault.world_seed.strip()
    assert any("A small island of my own." in again.room.version("prompt.world", stamp) for stamp in again.room.versions("prompt.world"))
    note.write_text("---\ntype: world\n---\nA second island.\n", encoding="utf-8")
    assert open_app(tmp_path, test_wiki).vault.world()[1].strip() == "A second island."
    engine.Room(tmp_path / "leer").apply()


# --- decision 410: the built-in version changes while the author's own stands in its place ---


def updated(monkeypatch, key, old, new):
    """An update of the game: the built-in text of `key` with `old` turned into `new`."""
    text = engine.TEXTS[key].builtin()
    assert text.count(old) == 1
    monkeypatch.setattr(engine.TEXTS[key], "builtin", lambda: text.replace(old, new))


def test_a_newer_built_in_version_is_told_and_its_changes_go_into_the_authors(room, monkeypatch):
    key = "prompt.forms"
    mine = engine.TEXTS[key].builtin().replace("a level of its own, seldom", "a level of its own, never")
    assert room.save_text(key, mine) is None and room.with_newer() == []
    updated(monkeypatch, key, "once for a deed", "once for each deed")
    room = engine.Room(room.dir.parent)  # the start after the update
    room.apply()
    assert room.with_newer() == [key] and "the built-in one has changed since" in room.notes_markdown()
    found = room.newer(key)
    assert len(found.changes) == 1 and not found.left
    assert "once for each deed" in found.carried and "a level of its own, never" in found.carried
    # saving something else does not hide it; saving with the changes does
    assert room.save_text(key, mine + "\n- one form more") is None and room.with_newer() == [key]
    assert room.save_text(key, room.newer(key).carried, engine.mark_of(engine.TEXTS[key].builtin())) is None
    assert room.with_newer() == [] and "once for each deed" in room.own_text(key) and "one form more" in room.own_text(key)


def test_a_line_the_author_changed_too_stays_theirs(room, monkeypatch):
    key = "prompt.forms"
    room.save_text(key, engine.TEXTS[key].builtin().replace("once for a deed", "as often as they like"))
    updated(monkeypatch, key, "once for a deed", "once for each deed")
    room._waiting = None
    found = room.newer(key)
    assert found.carried is None and len(found.left) == 1
    room.keep_mine(key)
    assert room.with_newer() == [] and "as often as they like" in room.own_text(key)
    updated(monkeypatch, key, "once for each deed", "once and no more")  # the next change is told again
    room._waiting = None
    assert room.with_newer() == [key]
    room.reset_text(key)
    assert room.with_newer() == [] and not room._base_path(key).exists()


def test_versions_from_before_are_compared_as_they_stand(room, monkeypatch):
    for key in ("prompt.night", "prompt.days"):
        room.save_text(key, "Mine.\n" + engine.TEXTS[key].builtin())
        room._base_path(key).unlink()  # as before decision 410
    days = engine.TEXTS["prompt.days"].builtin()
    monkeypatch.setattr(engine.TEXTS["prompt.days"], "builtin", lambda: days + "\nNew in the update.")
    room = engine.Room(room.dir.parent)
    room.apply()
    assert room.with_newer() == ["prompt.days"]  # the night's is in the history as it is today: nothing changed there
    found = room.newer("prompt.days")
    assert found.before is None and found.carried is None and (["Mine."], []) in found.changes


def test_a_word_list_and_a_number(room, monkeypatch):
    words, number = engine.KNOBS["rule.harm_words"], engine.KNOBS["rule.hands_points"]
    first = words.default[0]
    room.set_value(words.key, ", ".join([*words.default, "poke"]))
    room.set_value(number.key, "35")
    monkeypatch.setattr(words, "default", (*words.default[1:], "garrote"))
    monkeypatch.setattr(number, "default", number.default + 1)
    room._waiting = None
    assert set(room.with_newer()) == {words.key, number.key}
    assert room.newer(words.key).changes == [([first], ["garrote"])]
    assert room.take_newer(words.key) is None
    mine = room.value(words.key)
    assert "garrote" in mine and "poke" in mine and first not in mine and room.with_newer() == [number.key]
    room.keep_mine(number.key)
    assert room.with_newer() == [] and room.value(number.key) == 35


def test_the_pages_show_what_changed_and_offer_three_ways(tmp_path, test_wiki, monkeypatch):
    key, url = "prompt.forms", "/werkstatt/text/prompt.forms"
    browser = Browser(make_app(tmp_path / "daten", test_wiki))
    try:
        mine = engine.TEXTS[key].builtin().replace("a level of its own, seldom", "a level of its own, never")
        browser.post(url, {"aktion": "speichern", "text": mine})
        assert "Newer built-in versions" not in browser.get("/werkstatt").text
        updated(monkeypatch, key, "once for a deed", "once for <b>each</b> deed")
        browser.app.room._waiting = None
        assert "Newer built-in versions" in browser.get("/werkstatt").text
        shown = browser.get(url).text
        assert "<del>a</del> <ins>&lt;b&gt;each&lt;/b&gt;</ins> " in shown and "Keep mine" in shown and "Back to built-in" in shown
        ready = browser.get(url, "neu=1").text
        assert "not saved yet" in ready and "once for <b>each" not in ready and engine.mark_of(engine.TEXTS[key].builtin()) in ready
        assert "<b>each" not in browser.app.room.own_text(key)  # looking saves nothing
        browser.post(url, {"aktion": "behalten"})
        assert "The built-in version has changed" not in browser.get(url).text and browser.app.room.own_text(key).strip() == mine.strip()
    finally:
        engine.Room(tmp_path / "leer").apply()
