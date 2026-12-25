"""Faces for people without a name (decision 349): the baker, the ferryman, the watch. The same trade has the same face."""

from __future__ import annotations

import re

# the picture static/bilder/amt-<key>.webp and the words that mean it, German and English, as the storyteller marks speakers.
# Innkeepers are left out where the written cast has one: "die Wirtin" may well be Johanna Harms.
TRADES = {
    "baeckerin": "bäckerin bäckersfrau baker",
    "faehrmann": "fährmann ferryman bootsmann boatman",
    "fischer": "fischer fisherman",
    "wache": "wache wächter wachmann torwache torwächter stadtwache nachtwächter büttel soldat gardist guard watchman",
    "wirt": "wirt schankwirt gastwirt",
    "haendlerin": "händlerin krämerin marktfrau verkäuferin fischhändlerin",
    "haendler": "händler krämer kaufmann verkäufer tuchhändler merchant trader shopkeeper",
    "schmied": "schmied hufschmied blacksmith smith",
    "bauer": "bauer farmer",
    "magd": "magd küchenmagd dienstmagd maid",
    "kutscher": "kutscher fuhrmann coachman",
    "schankfrau": "schankmagd kellnerin schankfrau barmaid",
    "stallknecht": "stallknecht stallbursche knecht",
    "jaeger": "jäger förster waldhüter hunter forester",
    "priester": "priester mönch prediger priest monk",
    "naeherin": "näherin schneiderin weberin seamstress",
    "alte": "alte greisin",
    "alter": "alter greis",
    "koch": "koch küchenmeister cook",
}
WORDS = {word: key for key, words in TRADES.items() for word in words.split()}
# "die alte Bäckerin" is the baker; one who is young, another or a second is not this face
OTHER = re.compile(r"\b(?:jung\w*|ander\w*|zweit\w*|dritt\w*|young|other|second|third)\b", re.IGNORECASE)


def trade(name: str) -> str | None:
    """The picture's key for a speaker known only by what they are ("die Bäckerin", "der alte Fischer")."""
    words = re.findall(r"[^\W\d_]+", name.casefold())
    if not words or len(words) > 4 or OTHER.search(name):
        return None
    if words[-1] == "alter" and words[0] != "ein":  # "ein Alter" is an old man, "Alter" alone may be anything
        return None
    return WORDS.get(words[-1].removesuffix("s") if words[-1] not in WORDS else words[-1])
