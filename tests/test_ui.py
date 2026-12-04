"""The game's pages in German (decision 307)."""

import string

from valar import ui, webview
from valar.i18n import DE


def fields(text: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


def test_english_stays_as_written_and_german_stands_in_when_the_game_is_german(monkeypatch):
    assert ui.u("Characters") == "Characters" and ui.u("Day {day}", day=3) == "Day 3"
    monkeypatch.setattr(ui, "german", lambda: True)
    assert ui.u("Characters") == "Figuren" and ui.u("Day {day}", day=3) == "Tag 3"
    assert ui.u("A sentence nobody translated") == "A sentence nobody translated"


def test_every_german_version_keeps_the_placeholders_of_its_english_one():
    wrong = {key: value for key, value in DE.items() if fields(key) != fields(value)}
    assert not wrong


def test_result_lines_show_in_german_but_stay_english_for_the_code(monkeypatch):
    line = "Arrived: Storm Hall. New scene."
    assert webview.shown_line(line) == line
    monkeypatch.setattr(webview, "german", lambda: True)
    assert webview.shown_line(line) == "Angekommen: Storm Hall. Neue Szene."
    assert webview.shown_line("Noted (rumor): The lake is cold.") == "Notiert (Gerücht): The lake is cold."
