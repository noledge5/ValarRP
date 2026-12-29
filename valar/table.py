"""At table (decision 397): who sits next to whom, what may be pocketed there, and who was asked to keep away.

Measured in the author's round: the food the story slipped into the bag never reached the pack; one classmate sat across the table in
one turn and on the character's left in the next, on the side somebody else had; and one who came along stayed at their
side although they had asked for space. The code keeps the places; the player's words choose them. Pure functions."""

import re
import zlib
from collections.abc import Iterable
from dataclasses import asdict, dataclass

SIDES = ("left", "right", "across")
ELSEWHERE = "elsewhere"  # beside somebody who sits at no Circle's table: the story alone knows who else is there
FOOD = re.compile(
    r"\b(?:food|something\s+to\s+eat|bites?|snacks?|leftovers?|provisions|bread|loa(?:f|ves)|rolls?|crusts?|buns?|cheese|butter|apples?|pears?|plums?|grapes"
    r"|berries|fruits?|nuts?|cakes?|pies?|past(?:y|ies|ry|ries)|tarts?|biscuits?|cookies?|sandwich(?:es)?|sausages?|ham|bacon|meat|roast|chicken|drumsticks?"
    r"|fish|eggs?|potato(?:es)?|carrots?|honey|sweets?|dumplings?|pretzels?|gingerbread)\b", re.IGNORECASE)
_BAG = r"(?:pack|bag|pockets?|satchel|sleeve|coat|cloak|robes?|jacket)"
_PUTS = r"(?:slip|put|tuck|stuff|pack|drop|slide|stow|stash|push|shove|sweep|hide)"
_POCKETS = re.compile(rf"\b{_PUTS}\s+(?P<things>[^.!?;“”]+?)\s+(?:away\s+)?(?:in|into|inside|down)\s+(?:your|the)\s+(?:\w+\s+)?{_BAG}\b"
                      r"|\bpocket\s+(?P<more>[^.!?;“”]+?)(?=[.!?;,]|\s+(?:and\s+you|while|before|as)\b)", re.IGNORECASE)
_BEFORE = re.compile(r"\b(?:take|wrap(?:\s+up)?|pick(?:\s+up)?|fold|cut|tear\s+off|break\s+off|grab|lift)\s+(?P<things>[^.!?;“”]+?)"
                     r"(?=\s+(?:in|into|from|off|with)\b|\s+and\s+\w+\s+(?:it|them|both)\b|,\s+\w+\s+(?:it|them|both)\b)", re.IGNORECASE)
_THEM = re.compile(r"^(?:it|them|both|the\s+(?:lot|bundle|parcel|napkin))$", re.IGNORECASE)
_FIRST = re.compile(r"^(?:an?|the|some|one|two|three|a\s+few|a\s+couple\s+of|your|more|another)\s+", re.IGNORECASE)
MAX_WORDS = 6

_SITS = (r"\b(?:sit|sits|seat\s+myself|settle|squeeze|slide|plump|drop|squat|move|shift|(?:take|find|grab|get)\s+(?:a|the|my)\s+(?:\w+\s+)?(?:seat|place|spot|chair))\b"
         r"[^.!?;,]*?")
_NEXT = re.compile(_SITS + r"\b(?:next\s+to|beside|by|with|near|in\s+beside)\s+$", re.IGNORECASE)
_ACROSS = re.compile(_SITS + r"\b(?:across\s+from|opposite(?:\s+to)?|facing|in\s+front\s+of)\s+$", re.IGNORECASE)
_LEFT = re.compile(_SITS + r"\b(?:(?:on|to)\s+the\s+right\s+of)\s+$", re.IGNORECASE)  # they are on the right of someone: who is on their left
_NOT = re.compile(r"\b(?:not|never|\w+n['’]t|without|instead\s+of|away\s+from)\b", re.IGNORECASE)
AT_TABLE = re.compile(r"\b(?:sit|seat|seated|sitting|bench|table|eat|eating|drink|supper|dinner|breakfast|lunch|plate|bowl)\b", re.IGNORECASE)
_SPACE = re.compile(
    r"\b(?:give|leave|need|want|have|like)\s+(?:me\s+)?(?:some|more|a\s+(?:bit|little)(?:\s+(?:of|more))?|a\s+moment(?:'s)?|my)?\s*(?:space|room|peace|distance|privacy)\b"
    r"|\bleave\s+me\s+(?:alone|be|in\s+peace)\b|(?<!\bI )\b(?:go\s+away(?!\s+from)|get\s+lost|(?:fuck|piss|bugger|shove|clear|back)\s+off|buzz\s+off|get\s+away\s+from\s+me|scram)\b"
    r"|\b(?:stop|quit)\s+(?:following|tagging\s+along|clinging)\b|\b(?:don['’]t|do\s+not)\s+(?:follow|come\s+with)\s+me\b"
    r"|\b(?:want|like|prefer|rather)\s+(?:to\s+)?(?:be|go|walk|sit|eat)\s+(?:alone|by\s+myself|on\s+my\s+own)\b", re.IGNORECASE)

_AGAIN = re.compile(r"\b(?:come|coming|join|with\s+(?:me|us)|stay|sorry|together|let['’]s)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Seats:
    """The places next to the character, by npc_id, from the moment they sit until they walk away."""

    where: str
    day: int
    left: str = ""
    right: str = ""
    across: str = ""
    apart: tuple[str, ...] = ()  # asked to keep away: not beside the character any more
    host: str = ""  # whose table it is: "" their own, a Circle whose guest they are, or ELSEWHERE

    def stored(self) -> dict:
        return asdict(self)


def read(stored: dict | None) -> Seats | None:
    return Seats(**{**stored, "apart": tuple(stored.get("apart", ()))}) if stored else None


_TITLE = re.compile(r"\b(?:Magister|Magistra|Mother|Brother|Rector|the\s+prefect)\s+(?=[A-Z])", re.IGNORECASE)


def name_parts(name: str) -> list[str]:
    return [part for part in name.split() if len(part) > 2 and part[0].isupper() and part not in {"Magister", "Magistra", "Mother", "Brother", "Rector"}]


def side_of(name: str, words: str) -> str:
    """The side on which the player's words sit down by this person, seen from the character."""
    words = _TITLE.sub("", words)
    for part in name_parts(name):
        for found in re.finditer(rf"\b{re.escape(part)}\b", words):
            before = re.split(r"[.!?;]", words[:found.start()])[-1]
            if _NOT.search(before):
                continue
            for side, pattern in (("across", _ACROSS), ("left", _LEFT), ("right", _NEXT)):
                if pattern.search(before):
                    return side
    return ""


_BACK = re.compile(r"\b(?:my|our)\s+(?:\w+\s+)?(?:seat|place|table|bench|spot|circle)\b", re.IGNORECASE)


def host_of(old: str, words: str, people: Iterable[tuple[str, str]], circles: dict[str, str], own: str) -> str:
    """Whose table the character sits at after these words. `people`: (name, their Circle or "") of everyone here."""
    for name, circle in people:
        if side_of(name, words):
            return "" if circle == own else circle or ELSEWHERE
    for key, name in circles.items():
        if re.search(rf"\b(?:at|to|from|join)\s+(?:the\s+)?{re.escape(name)}(?:['’]s?)?\s+(?:table|bench)\b", words, re.IGNORECASE):
            return "" if key == own else key
    return "" if _BACK.search(words) else old


def wants_space(words: str) -> bool:
    """The player's words, spoken or not, ask somebody to keep away."""
    return bool(_SPACE.search(words))


def told_off(words: str, names: dict[str, str], company: Iterable[str]) -> list[str]:
    """Who is asked to keep away: who is named, else the only one who came along."""
    if not wants_space(words):
        return []
    named = [key for key, name in names.items() if any(re.search(rf"\b{re.escape(part)}\b", words, re.IGNORECASE) for part in name_parts(name))]
    near = [key for key in company if key in names]
    return named or (near if len(near) == 1 else [])


def still_off(key: str, name: str, said: Iterable[str], names: dict[str, str], company: Iterable[str]) -> bool:
    """Whether the latest of these words about them (newest first) sent them off, and none since asked them along again."""
    for words in said:
        if key in told_off(words, names, company):
            return True
        if _AGAIN.search(words) and any(re.search(rf"\b{re.escape(part)}\b", words, re.IGNORECASE) for part in name_parts(name)):
            return False
    return False


def seat(old: Seats | None, *, where: str, day: int, table: dict[str, str], company: Iterable[str], words: str,
         off: Iterable[str] = (), host: str = "") -> Seats:
    """The places at table: who had one keeps it while they are there; whom the words choose gets one; whoever came along with the
    character comes next, then the others in an order that is the same all day."""
    kept = old if old is not None and (old.where, old.day) == (where, day) else Seats(where, day)
    if kept.host != host:
        kept = Seats(where, day, apart=kept.apart)
    company = set(company)
    held = {side: getattr(kept, side) for side in SIDES}
    chosen = {key: side for key, name in table.items() if (side := side_of(name, words))}
    apart = tuple(key for key in dict.fromkeys((*kept.apart, *off)) if key not in chosen)
    held = {side: key if key in table and key not in apart else "" for side, key in held.items()}
    for key, side in chosen.items():
        if key in (held["left"], held["right"]) and side == "right":
            continue  # beside them already
        held = {s: "" if k == key else k for s, k in held.items()}
        side = "left" if side == "right" and held["right"] and not held["left"] else side
        held[side] = key
    rest = sorted((key for key in table if key not in held.values() and key not in apart),
                  key=lambda key: (key not in company, zlib.crc32(f"{day}:{key}".encode())))
    for side in ("right", "left", "across"):
        if not held[side] and rest:
            held[side] = rest.pop(0)
    return Seats(where, day, apart=apart, host=host, **held)


def told(seats: Seats, names: dict[str, str]) -> str:
    """"Lene Achterberg on their left, Ida Kessler on their right, Fenna Lorch opposite"."""
    places = {"left": "{} on their left", "right": "{} on their right", "across": "{} opposite"}
    return ", ".join(places[side].format(names[key]) for side in SIDES if (key := getattr(seats, side)) in names)


def _parts(things: str) -> list[str]:
    return [part for raw in re.split(r",\s*(?:and\s+)?|\s+and\s+", things) if (part := _FIRST.sub("", raw.strip()).strip())]


def pocketed(story: str) -> list[str]:
    """The food the story has the character put into the bag: "a heel of bread and a twist of honey drops"."""
    got: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", re.sub(r"“[^”]*”", " ", story)):
        if not re.search(r"\byou\b", sentence, re.IGNORECASE):
            continue
        for found in _POCKETS.finditer(sentence):
            things = (found["things"] or found["more"]).strip()
            if _THEM.match(things):
                before = _BEFORE.search(sentence[:found.end()])
                things = before["things"] if before else ""
            got += [part for part in _parts(things) if FOOD.search(part) and len(part.split()) <= MAX_WORDS]
    return list(dict.fromkeys(got))
