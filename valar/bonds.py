"""What two people are to each other (decision 401): beside the attitude of a person (-2 to 2) a tie, a word for what the two have
become. The storyteller proposes it, the code checks that the attitude bears it and keeps it; the player reads it in one word.

Nothing here reads or writes the game."""

import re

GOOD = ("lover", "affair", "friend", "ally")
BAD = ("rival", "enemy")
TIES = (*GOOD, *BAD)
OVER = "none"  # what the storyteller says when a tie has ended
LOVE = ("lover", "affair")
# the attitudes at which a tie can begin, and those it survives: lovers quarrel, friends do not stay friends in anger
BEGINS = {"lover": (1, 2), "affair": (0, 2), "friend": (1, 2), "ally": (0, 2), "rival": (-2, 1), "enemy": (-2, -1)}
HOLDS = {"lover": (-1, 2), "affair": (-1, 2), "friend": (0, 2), "ally": (0, 2), "rival": (-2, 1), "enemy": (-2, 0)}
# for the storyteller
TOLD = {"lover": "they are lovers", "affair": "they have an affair", "friend": "they are friends", "ally": "they are allies",
        "rival": "they are rivals", "enemy": "they are enemies"}
# for the player: a word for the tie, else for the attitude
WORDS = {"lover": "Lover", "affair": "Affair", "friend": "Friend", "ally": "Ally", "rival": "Rival", "enemy": "Enemy"}
FEELS = {2: "Friend", 1: "Likes you", 0: "Neutral", -1: "Wary of you", -2: "Enemy"}
STRANGER = "Stranger"
COUNTED = {"Lover": ("lover", "lovers"), "Affair": ("affair", "affairs"), "Friend": ("friend", "friends"), "Ally": ("ally", "allies"),
           "Likes you": ("who likes you", "who like you"), "Neutral": ("neutral", "neutral"), "Wary of you": ("wary of you", "wary of you"),
           "Rival": ("rival", "rivals"), "Enemy": ("enemy", "enemies"), "Stranger": ("stranger", "strangers")}
ORDER = tuple(COUNTED)  # closest first
KIND = {"Lover": "liebe", "Affair": "liebe", "Friend": "gut", "Ally": "gut", "Likes you": "gut", "Wary of you": "wach", "Rival": "wach",
        "Enemy": "feind"}  # its colour on the page
# no love with anybody the world describes as a child; when in doubt, none
_YOUNG = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|\d|1[0-7])")
_CHILD = re.compile(rf"\b(?:child|children|kids?|toddler|baby|infant|boys?|girls?|lad|lass|urchin|teenage\w*|minor|underage"
                    rf"|{_YOUNG}[- ]years?[- ]old|(?:aged?|barely|turned|not\s+yet)\s+{_YOUNG})\b", re.IGNORECASE)


def _within(tie: str, attitude: int, at: dict[str, tuple[int, int]]) -> bool:
    low, high = at.get(tie, (3, 3))
    return low <= attitude <= high


def child(described: str) -> bool:
    return _CHILD.search(described) is not None


def begins(tie: str, attitude: int, described: str = "") -> bool:
    """Whether these two can become that now."""
    return _within(tie, attitude, BEGINS) and not (tie in LOVE and child(described))


def holds(tie: str, attitude: int) -> bool:
    return _within(tie, attitude, HOLDS)


def change(was: str, said: str | None, attitude: int, described: str = "") -> str | None:
    """What becomes of a tie: the new one, OVER when it ends, None when all stays as it was."""
    if said in TIES and said != was and begins(said, attitude, described):
        return said
    return OVER if was and (said == OVER or not holds(was, attitude)) else None


def news(tie: str, who: str) -> str:
    """For the player, under the story."""
    return f"You and {who}: what you were to each other is over." if tie == OVER else f"You and {who}: {TOLD[tie].removeprefix('they ')} now."


def told(tie: str, day: int | None = None) -> str:
    """For the storyteller: "; they are friends (since day 12)", or nothing."""
    return f"; {TOLD[tie]}" + (f" (since day {day})" if day else "") if tie in TOLD else ""


def word(attitude: int, tie: str = "", *, met: bool = True) -> str:
    """How somebody stands to the character, in one word for the player."""
    if tie in WORDS:
        return WORDS[tie]
    return FEELS[attitude] if attitude or met else STRANGER


_LIST = r"(?:always|never|also|once|still|just|often|then|now|only|\w+ly)"
_VERBS = {"was": "were", "is": "are", "has": "have", "does": "do", "wasn't": "weren't", "isn't": "aren't", "hasn't": "haven't", "doesn't": "don't"}
_SUBJECT = re.compile(rf"(^|[.!?;:,]\s+|\b(?:that|and|but|when|how|because|if|while|what|where|why|after|before|until|whether)\s+)(the)\s+character\s+((?:{_LIST}\s+)*)([\w']+)",
                      re.IGNORECASE)


def to_you(text: str) -> str:
    """A memory as the player reads it: "The character was late" becomes "You were late". What would come out crooked stays."""
    if re.search(r"\b(?:himself|herself|themselves|themself)\b", text, re.IGNORECASE):
        return text

    def subject(found: re.Match) -> str:
        before, the, between, verb = found.groups()
        low = verb.casefold()
        if low in _VERBS:
            verb = _VERBS[low]
        elif low.endswith("ies") and len(low) > 4:
            verb = verb[:-3] + "y"
        elif re.search(r"(?:ss|sh|ch|x|zz|o)es$", low):
            verb = verb[:-2]
        elif low.endswith("s") and not low.endswith(("ss", "us")):
            verb = verb[:-1]
        return f"{before}{'You' if the[0] == 'T' else 'you'} {between}{verb}"

    text = re.sub(r"\b(t)he\s+character['’]s\b", lambda m: "Your" if m[1] == "T" else "your", text, flags=re.IGNORECASE)
    text = _SUBJECT.sub(subject, text)
    return re.sub(r"\b(t)he\s+character\b", lambda m: "You" if m[1] == "T" else "you", text, flags=re.IGNORECASE)
