"""What the player might say or do next (decision 414): written by the storyteller together with the story, out of its last lines and
the words of whoever spoke last. The code only sorts out what does not fit, keeps the rest with the turn, and shows it as buttons
that fill the field. Nothing here comes from the timetable, the character's skills or who else stands about."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

from valar import speech
from valar.gm import Idea, _ideas

ON = True  # the storyteller is asked for them, and the page shows them
TASK = ('"ideas" is written last, after the story: two or three things the player might do next, each {"kind": "speech", "text": "…"}'
        ' or {"kind": "action", "text": "I …"}. They answer the last lines of "text" and nothing else. If somebody spoke to the'
        " character there, at least two are speech: what the character could say back to exactly those words, as it would be said"
        " aloud, each in a direction of its own (one goes along with it, one does not, one asks back about it). If nobody did, each"
        " takes up what was told last. An action does something with what is there; it does not walk off elsewhere unless the"
        " text speaks of going. At most twelve words each, concrete, never about something that is not in \"text\"."
        " [] when you propose a roll.")
_QUOTED = re.compile(r"\s*[“„\"]([^“”„\"]{2,})[”“\"]")


def last_voice(narration: str) -> str:
    """Who spoke last in a story, as it marks them, or ""."""
    names = [name.strip() for name in speech.ANY_MARK.findall(narration)]
    return names[-1] if names else ""


def usable(ideas: Iterable, told: str, people: Iterable[str]) -> tuple[Idea, ...]:
    """The storyteller's ideas without what does not fit the story just `told`: somebody of `people` it does not name, words it has
    just told, or a sentence about "you"."""
    plain = speech.unmarked(told)
    parts = {part for name in people for part in name.split() if len(part) > 2 and part[0].isupper()}
    absent = {part for part in parts if not re.search(rf"\b{re.escape(part)}\b", plain)}
    found = []
    for idea in ideas:
        text, speaks = speech.unmarked(idea.text), idea.kind in ("speech", "rede")
        if speaks and (quoted := _QUOTED.match(text)):  # "“I will,” I say."
            text = quoted[1].rstrip(",")
        if any(re.search(rf"\b{re.escape(part)}\b", text) for part in absent) or not speaks and re.match(r"you\b", text, re.IGNORECASE):
            continue
        if text.strip(" .!?…“”\"") and text.strip(" .!?…“”\"") not in plain:
            found.append(Idea(kind="rede" if speaks else "handlung", text=text[:120]))
    return _ideas(tuple(found))


def packed(ideas: Iterable[Idea]) -> str:
    kept = [[idea.kind, idea.text] for idea in ideas]
    return json.dumps(kept, ensure_ascii=False) if kept else ""


def unpacked(kept: str) -> list[tuple[str, str]]:
    """The ideas a turn holds, as kind and text; nothing where they cannot be read."""
    try:
        return [(kind, text) for kind, text in json.loads(kept or "[]") if kind in ("rede", "handlung") and isinstance(text, str)]
    except (ValueError, TypeError):
        return []
