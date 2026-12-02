"""The engine room (decision 301): the author's own prompts, messages, rules and data files, and notes for Claude."""

import pytest

from tests.test_web import Browser, make_app, test_wiki  # noqa: F401 (fixture)
from valar import engine, night, setting, texts, turn_pipeline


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


def test_the_language_is_picked_in_the_engine_room_and_read_at_the_start(room, tmp_path, monkeypatch):  # decision 305
    other = next(name for name in setting.LANGUAGES if name != setting.BUILTIN_LANGUAGE)
    assert "English or German" in room.set_value("rule.language", "Klingon")
    assert room.set_value("rule.language", other.lower()) is None
    assert setting.CHOSEN_LANGUAGE == other
    monkeypatch.setenv(setting.DATA_ENV, str(tmp_path / "daten"))
    assert setting.chosen_language() == other
    setting.load.cache_clear()
    try:
        assert setting.load(setting.DEFAULT_SETTING).rules.language == other
    finally:
        monkeypatch.delenv(setting.DATA_ENV)
        setting.load.cache_clear()
    assert setting.load().rules.language == setting.BUILTIN_LANGUAGE
