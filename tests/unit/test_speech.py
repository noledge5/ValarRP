"""The storyteller's marks for who speaks, and marks used as headings (decision 312)."""

import pytest

from valar.speech import live, tidy, unmarked


@pytest.mark.parametrize("told, kept", [
    ("[[Ida Kessler]]Ein alter Katalog. Nichts für dich. Sie schließt das Buch.",
     "[[Ida Kessler]]„Ein alter Katalog. Nichts für dich.“ Sie schließt das Buch."),
    ("[[Matthis Brandt]]Ernst? Er zögert.", "[[Matthis Brandt]]„Ernst?“ Er zögert."),
    ("[[Matthis]]Er sieht auf. „Nein“, sagt er.", "Er sieht auf. [[Matthis]]„Nein“, sagt er."),
    ("[[Ida]]Idas Finger bleiben liegen. [[Ida]]„Und wenn schon.“", "Idas Finger bleiben liegen. [[Ida]]„Und wenn schon.“"),
    ("[[Ida]]Das Buch zuckt in ihren Händen.", "Das Buch zuckt in ihren Händen."),
    ("[[Rector Raabe]] steht am Pult.", "Rector Raabe steht am Pult."),
    ("[[Ida]]„Ja.“ Sie nickt. [[Ida]]„Gut.“", "[[Ida]]„Ja.“ Sie nickt. [[Ida]]„Gut.“"),
    ("Nichts regt sich.", "Nichts regt sich."),
])
def test_a_mark_stands_right_before_words_or_not_at_all(told, kept):
    assert tidy(told, "„", "“") == kept
    assert tidy(kept, "„", "“") == kept  # tidied once, it stays


def test_the_reader_never_sees_a_mark():
    assert "[[" not in unmarked("[[Ida]]Nein. Sie geht. [[Ida]]„Doch.“ Und [[Lene]] lacht.")
    assert live("Du. [[Ida]]„Ja.“ [[Ma") == "Du. „Ja.“ " and live("Du [") == "Du " and live("[[Ida]]") == ""
