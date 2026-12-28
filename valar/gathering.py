"""What grows wild and can be gathered (decision 395). The world's entries say what grows where and in which season; the
storyteller tells the walk and the finding. Measured: berries of a bog two days away hung on the shore below the castle, and
the pack stayed empty."""

import re
from dataclasses import dataclass

from valar import climate, travel
from valar.content import Content
from valar.queries import _open_land
from valar.wiki import Page, Wiki

REACH = 90  # minutes on foot: so far one goes for a handful of herbs
KINDS = 3  # so many different ones a turn
COMMON = ("common", "uncommon")  # found by whoever looks; what is rarer is won by a roll
MAX_NAMED = 8

_GROWS = (r"(?:plants?|herbs?|roots?|berr(?:y|ies)|mushrooms?|flowers?|blossoms?|leaves|moss(?:es)?|lichens?|nettles?|weeds?|reeds?"
          r"|ingredients?|simples|what(?:ever)?\s+(?:(?:the|my|this|that)\s+(?:recipe|brew|draught|potion|salve)|it)\s+(?:needs?|names?|asks?|calls?|wants?|takes?|says?))")
_GATHERS = r"\b(?:gather|collect|pick(?!\s+up\b)|forage|cut|dig\s+(?:up|out|for)|search\s+(?:\w+\s+){0,3}?for|look\s+(?:\w+\s+){0,3}?for|find)\b"
_NOT = re.compile(r"\b(?:not|don['’]t|never|if|whether|ask|buy|buys|purchase|recipe\s+for|book|shelf|shelves|cupboard|jars?|market|apothecary)\b", re.IGNORECASE)
_OUTSIDE = re.compile(r"\b(?:out|outside|outdoors|wild|grows?|growing|wherever|woods?|forest|shore|meadows?|marsh|bog|banks?|hills?|fields?|lake)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Growing:
    page: Page
    frequency: str
    location_id: str  # the nearest place it grows at
    minutes: int  # on foot from here; 0: right here


def plants(world: Wiki) -> list[Page]:
    return [page for page in world.pages.values() if page.type == "Pflanze" and page.status != "deprecated"]


def _root(name: str) -> str:
    return " ".join(re.sub(r"s$", "", re.sub(r"ies$", "y", word)) for word in re.findall(r"[^\W\d_]+", re.sub(r"['’]s\b", "s", name.casefold())))


def named(text: str, world: Wiki) -> list[Page]:
    """The plants of the world a text names, in the singular or the plural."""
    said = f" {_root(text)} "
    return [page for page in plants(world) if f" {_root(page.title)} " in said]


def meant(plain: str, world: Wiki, indoors: bool) -> bool:
    """The player's words go for what grows wild: outdoors, or out from under a roof."""
    if _NOT.search(plain) or indoors and not _OUTSIDE.search(plain):
        return False
    for part in re.split(r"[.!?;,]|\b(?:and|then|among|between|behind|under|beneath|near|through)\b", plain):
        act = re.search(_GATHERS, part, re.IGNORECASE)
        if act and (re.search(rf"\b{_GROWS}\b", part[act.end():], re.IGNORECASE) or named(part[act.end():], world)):
            return True
    return False


def goes_on(plain: str) -> bool:
    """"I pick as many as I need": more of what was just found."""
    return not _NOT.search(plain) and re.search(r"\b(?:gather|collect|pick|cut|take|dig\s+up)\s+(?:up\s+)?(?:it|them|some|more|as\s+m(?:any|uch)|a\s+(?:few|handful|bunch|bundle)|enough|all|one)\b",
                                                plain, re.IGNORECASE) is not None


def found(story: str, world: Wiki) -> list[Page]:
    """The plants a story lets them find: those of its sentences that deny nothing."""
    return named(" ".join(s for s in re.split(r"(?<=[.!?;])\s+", story) if not re.search(r"\b(?:no|not|none|never|nothing|without|\w+n['’]t)\b", s, re.IGNORECASE)), world)


def around(world: Wiki, content: Content, location_id: str, day: int) -> dict[str, Growing]:
    """What grows here and as far as one walks for it, each at its nearest place."""
    here, season = content.top(location_id), climate.season(content, day)
    found: dict[str, Growing] = {}
    for key, minutes in sorted(content.distances(here).items(), key=lambda pair: pair[1]):
        if minutes > REACH or key not in content.locations or content.locations[key].indoors or not _open_land(content, key):
            continue
        for page, frequency in world.surroundings(content, key).occurring:
            if page.type != "Pflanze" or page.game.seasons and season not in page.game.seasons:
                continue
            before = found.get(page.page_id)
            if before is None or before.frequency not in COMMON and frequency in COMMON:
                found[page.page_id] = Growing(page, frequency, key, minutes)
    return found


def nearest(world: Wiki, content: Content, page: Page, location_id: str) -> tuple[str, int] | None:
    """The nearest place of the map where a plant or a beast is at home, and the minutes there on foot."""
    for key, minutes in sorted(content.distances(content.top(location_id)).items(), key=lambda pair: pair[1]):
        if key in content.locations and _open_land(content, key) and any(
                other.page_id == page.page_id for other, _ in world.surroundings(content, key).occurring):
            return key, minutes
    return None


def _where(content: Content, location_id: str, minutes: int, here: str) -> str:
    """"here" is where the character stands; for one in the library what grows about the castle is outside."""
    return "here" if location_id == here else content.locations[location_id].name + (f", {travel.time_text(minutes)}" if minutes else "")


def home(world: Wiki, content: Content, page: Page, location_id: str, day: int) -> str:
    """For an entry the storyteller reads: where the nearest is to be had, and whether it is the season for it."""
    near = nearest(world, content, page, location_id)
    if near is None:
        return ""
    out = page.game.seasons and climate.season(content, day) not in page.game.seasons
    return f" Nearest: {_where(content, *near, location_id)}{', but not in this season' if out else ''}."


def brief(world: Wiki, content: Content, location_id: str, day: int, told: str) -> str:
    """The task's line for a turn that gathers: what there is around here, and what of the things spoken of there is not."""
    there = around(world, content, location_id, day)
    asked = {page.page_id for page in named(told, world)}
    order = sorted(there.values(), key=lambda g: (g.page.page_id not in asked, g.minutes, g.page.title))
    lists = [", ".join(f"{g.page.title} ({_where(content, g.location_id, g.minutes, location_id)})" for g in order
                       if (g.frequency in COMMON) is common)[:600] for common in (True, False)]
    lines = [GATHERING.format(kinds=KINDS, plants=lists[0] or "nothing the world has an entry for")]
    if lists[1]:
        lines.append(f"Rare here, won only by a roll (win: item): {lists[1]}.")
    for page in named(told, world)[:MAX_NAMED]:
        if page.page_id not in there:
            lines.append(f"{page.title} does not grow around here now.{home(world, content, page, location_id, day)} Whoever looks for it here comes back without it.")
    return " ".join(lines)


GATHERING = ('The player\'s words gather what grows wild. What grows around here needs no roll: tell where they find it, and propose for each kind,'
             ' {kinds} at most, {{"type": "receive", "giver": "found", "what": "item", "item": "its name", "amount": "0", "reason": "gathered"}}.'
             " Growing around here now: {plants}.")
