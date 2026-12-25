"""The game's pages, buttons and command outputs in the game's language (decision 307).

The code writes every player-facing string in English and wraps it in `u`: in a German game (decision 305) the
German version from valar/i18n stands in, else the English one. A string without a German version shows in English.
Only what a reader sees goes through `u`: never a string the code parses, compares or sends to the model.
"""

from __future__ import annotations

import re

from valar.i18n import DE
from valar.setting import DEFAULT_SETTING, SETTING


def german() -> bool:
    """German pages only in the game itself (the academy); the old setting valar1 narrates in German but kept English
    pages, and its tests read them."""
    return SETTING.rules.language == "German" and SETTING.name == DEFAULT_SETTING


def u(text: str, **values) -> str:
    """The text in the game's language; with values, filled in like str.format."""
    if german():
        text = DE.get(text, text)
    return text.format(**values) if values else text


_STATUS_DE = (  # lines the model reads in English and the player in German (decision 327)
    (re.compile(r"^Today: "), "Heute: "), (re.compile(r"^Now: "), "Jetzt: "), (re.compile(r"^Next: "), "Danach: "),
    (re.compile(r"^Curfew \(([^)]*)\): .*$"), r"Sperrstunde (\1): Studierende gehören in ihren Gemeinschaftsraum"),
    (re.compile(r"^Wealth: "), "Wohlstand: "), (re.compile(r"^Ruled by: "), "Regiert von: "),
    (re.compile(r"(\d\d:\d\d–\d\d:\d\d [^()]*?) with (?=[^()]*\()"), r"\1 bei "), (re.compile(r", teaches (?=[^()]*\)$)"), ", lehrt "),
    (re.compile(r", day (\d+)"), r", Tag \1"), (re.compile(r", week (\d+)"), r", Woche \1"),
    (re.compile(r"\bends on day (\d+)"), r"endet an Tag \1"),
    (re.compile(r"\. Exams from day (\d+)$"), r". Prüfungen ab Tag \1"),
    (re.compile(r"\. Exam days: each class is its exam$"), ". Prüfungstage: Jede Stunde ist ihre Prüfung"),
    (re.compile(r"^Holidays: no classes; most students have gone home\. Term begins again on day (\d+)$"),
     r"Ferien: kein Unterricht, die meisten sind nach Hause gefahren. Das Trimester beginnt wieder an Tag \1"),
)


def status_line(line: str) -> str:
    """A line of the timetable or of what a place is like, as the player reads it."""
    if german():
        for english, shown in _STATUS_DE:
            line = english.sub(shown, line)
    return line
