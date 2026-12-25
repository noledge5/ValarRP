"""What the code writes is German where the player reads it, and the helpers write German (decision 327)."""

from types import SimpleNamespace

import pytest

from valar import days, speech, webview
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


def test_two_marked_quotes_without_a_space_are_both_speech():  # found playing: the second one stood as prose (339)
    cast = [SimpleNamespace(npc_id="lorch", name="Fenna Lorch", pronouns="she")]
    text = "[[Fenna Lorch]]„Sie sind verflucht.“[[Fenna Lorch]]„Aber frag nicht mich.“ Mit diesen Worten geht sie."
    assert [(kind, part) for kind, part, _ in webview.dialogue_parts(text, cast)][0] == (
        "speech", "„Sie sind verflucht.“ „Aber frag nicht mich.“")


def test_the_names_on_the_map_stay_on_the_page_and_apart():  # decision 339
    spots = {"wood": (50.0, 100.0), "gate": (500.0, 300.0), "shoals": (560.0, 330.0), "landing": (500.0, 380.0), "edge": (980.0, 500.0)}
    labels = {"wood": "Schwarzkiefernwald", "gate": "Torhof", "shoals": "Kristallbänke", "landing": "Fähranleger", "edge": "Wachhaus"}
    at = webview.map_labels(spots, labels, 10, 1000, 800)
    boxes = [(x - len(labels[k]) * 10, y - 34, x + len(labels[k]) * 10, y + 10) for k, (x, y) in at.items()]
    assert all(b[0] >= 0 and b[2] <= 1000 for b in boxes)
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for i, a in enumerate(boxes) for b in boxes[:i])
