"""Every string a reader sees goes through one place (decisions 307 and 359)."""

from valar import ui


def test_the_text_and_its_values():
    assert ui.u("Characters") == "Characters" and ui.u("Day {day}", day=3) == "Day 3"
    assert ui.u("50 % of {this") == "50 % of {this"  # without values nothing is filled in
