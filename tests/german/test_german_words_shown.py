"""What the code writes is German where the player reads it, and the helpers write German (decision 327)."""

import pytest

from valar import days, speech
from valar.setting import in_language
from valar.ui import status_line
from valar.webview import shown_line


@pytest.mark.parametrize("line, shown", [
    ("08:30–10:00 Schutzkunst with Brother Anselm Hartig (Practice Hall, teaches Schildhand)",
     "08:30–10:00 Schutzkunst bei Brother Anselm Hartig (Practice Hall, lehrt Schildhand)"),
    ("Next: Montag 08:30–10:00 Tierkunde with Jost Moorbeck (Beast Yard)",
     "Danach: Montag 08:30–10:00 Tierkunde bei Jost Moorbeck (Beast Yard)"),
    ("Curfew (22:00–06:30): students belong in their common rooms",
     "Sperrstunde (22:00–06:30): Studierende gehören in ihren Gemeinschaftsraum"),
    ("Herbsttrimester, week 11, ends on day 84. Exams from day 80", "Herbsttrimester, Woche 11, endet an Tag 84. Prüfungen ab Tag 80"),
    ("Wealth: wohlhabend", "Wohlstand: wohlhabend"), ("Ruled by: The Board of Sturmfels", "Regiert von: The Board of Sturmfels"),
])
def test_lines_of_the_state(line, shown):
    assert status_line(line) == shown


def test_words_after_says_are_speech():
    assert speech.tidy("Er sagt: [[Casimir]]Du suchst mich? Dann frag.") == "Er sagt: [[Casimir]]„Du suchst mich? Dann frag.“"
    assert speech.tidy("Er sagt: [[Casimir]]„Ja.“ Er geht.") == "Er sagt: [[Casimir]]„Ja.“ Er geht."


def test_the_clock_after_a_turn():
    assert shown_line("Now: Day 7, 06:53") == "Jetzt: Tag 7, 06:53"
    assert shown_line("Took 20 min. Now: Day 7, 06:53") == "Dauer: 20 Min. Jetzt: Tag 7, 06:53"


def test_the_helpers_are_told_the_language_and_the_name():
    system, user = days.messages([], 3, [], "Xara Vell")
    assert system["content"].endswith("Write every text in German; names stay as they are.") and "Xara Vell" in user["content"]
    assert in_language("x").startswith("x\n")
