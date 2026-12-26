"""Faces for people without a name (decision 349): the baker, the ferryman, the watch. The same trade has the same face."""

from __future__ import annotations

import re

# the picture static/bilder/amt-<key>.webp and the words that mean it, as the storyteller marks speakers. The German words
# are for stories told before decision 359. Innkeepers are left out where the written cast has one: "the landlady" may well
# be Johanna Harms.
TRADES = {
    "baeckerin": "baker bäckerin bäckersfrau",
    "faehrmann": "ferryman ferrywoman boatman rower fährmann bootsmann",
    "fischer": "fisherman fisher fischer",
    "wache": "guard watchman watchwoman gatekeeper sentry constable soldier bailiff wache wächter wachmann torwache torwächter stadtwache"
             " nachtwächter büttel soldat gardist",
    "wirt": "innkeeper publican wirt schankwirt gastwirt",
    "haendlerin": "saleswoman fishwife händlerin krämerin marktfrau verkäuferin fischhändlerin",
    "haendler": "trader merchant shopkeeper grocer pedlar peddler dealer salesman händler krämer kaufmann verkäufer tuchhändler",
    "schmied": "smith blacksmith farrier schmied hufschmied",
    "bauer": "farmer peasant bauer",
    "magd": "maid maidservant magd küchenmagd dienstmagd",
    "kutscher": "coachman carter carrier driver kutscher fuhrmann",
    "schankfrau": "barmaid waitress schankmagd kellnerin schankfrau",
    "stallknecht": "groom ostler stableboy stablehand farmhand stallknecht stallbursche knecht",
    "jaeger": "hunter huntsman forester gamekeeper jäger förster waldhüter",
    "priester": "priest monk preacher priester mönch prediger",
    "naeherin": "seamstress weaver tailoress näherin schneiderin weberin",
    "alte": "crone alte greisin",
    "alter": "alter greis",
    "koch": "cook koch küchenmeister",
}
WORDS = {word: key for key, words in TRADES.items() for word in words.split()}
# "the old baker" is the baker; one who is young, another or a second is not this face
OTHER = re.compile(r"\b(?:jung\w*|ander\w*|zweit\w*|dritt\w*|young|other|second|third)\b", re.IGNORECASE)


def trade(name: str) -> str | None:
    """The picture's key for a speaker known only by what they are ("the baker", "the old fisherman")."""
    words = re.findall(r"[^\W\d_]+", name.casefold())
    if not words or len(words) > 4 or OTHER.search(name):
        return None
    if words[-2:] in (["old", "woman"], ["old", "man"]):
        return "alte" if words[-1] == "woman" else "alter"
    if words[-1] == "alter" and words[0] != "ein":  # "ein Alter" is an old man, "Alter" alone may be anything
        return None
    return WORDS.get(words[-1].removesuffix("s") if words[-1] not in WORDS else words[-1])
