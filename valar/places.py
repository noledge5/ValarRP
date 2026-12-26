"""The world grows in play (decision 289).

The written world is fixed: its places, where they lie, who rules them, what is locked, the people of the cast and the
hidden threads. Small things a place like that plainly has may be imagined by the story when the player goes there or
asks: the latrine off a common room, a stair, an alcove, a store room. Such a place hangs off one written place, a
short way from it, and nowhere else; so the map, the locks and the curfew stay as written (resolve._guarded_move looks
at the written place a grown one hangs off). Lore is the same for facts: a custom, a feature of a place, a rule of the
house that the story set down is kept, so it stays true later.

The content of a game is the written content plus the places grown in it; `grown` builds it and keeps the last one per
game until a place is added.
"""

import re
import sqlite3
import unicodedata

from valar.content import Content, LocationDef, Route
from valar.setting import current_names

GROWN_MINUTES = 2  # from the written place to a place off it
MAX_PER_PLACE = 12  # places grown off one written place
MAX_GROWN = 240  # per game
MAX_LORE = 2000  # per game
MAX_LORE_SHOWN = 5  # lines of lore about the place and the people here, in a prompt
PREFIX = "grown-"

_cache: dict[tuple[int, str], tuple[tuple, Content, Content]] = {}
_bases: dict[int, tuple[Content, Content]] = {}  # id of a built content -> (it, the written content it grew from)


def grown(conn: sqlite3.Connection, campaign_id: str, content: Content) -> Content:
    """`content` with the places grown in this game. Unchanged when none grew; built again when one is added."""
    if any(location.grown for location in content.locations.values()):
        base = _bases.get(id(content))
        if base is None or base[0] is not content:
            return content  # grown elsewhere (a test): taken as it is
        content = base[1]  # built earlier: from the written content again, so a place added since is in it
    try:
        signature = tuple(conn.execute(  # what the places are, not only how many: another save has other ones
            "SELECT count(*), group_concat(location_id || char(31) || parent_id || char(31) || name || char(31)"
            " || description, char(30)) FROM grown_place WHERE campaign_id = ?", (campaign_id,)).fetchone())
    except sqlite3.OperationalError:  # a save from before decision 289 that is not migrated yet
        return content
    if not signature[0]:
        return content
    key = (id(content), campaign_id)
    kept = _cache.get(key)
    if kept is not None and kept[0] == signature and kept[1] is content:
        return kept[2]
    locations = dict(content.locations)
    routes = list(content.routes)
    for row in conn.execute("SELECT location_id, parent_id, name, description FROM grown_place WHERE campaign_id = ?"
                            " ORDER BY rowid", (campaign_id,)):
        parent = content.locations.get(row[1])
        if parent is None or row[0] in locations:  # the setting lost the place it hung off: it rests
            continue
        locations[row[0]] = LocationDef(location_id=row[0], name=row[2], description=row[3], x=parent.x, y=parent.y,
                                        parent_id=parent.location_id, indoors=parent.indoors, grown=True)
        routes.append(Route(a=parent.location_id, b=row[0], kind="path", minutes=GROWN_MINUTES))
    built = content.model_copy(update={"locations": locations, "routes": tuple(routes)})
    if kept is not None:
        _bases.pop(id(kept[2]), None)
    _cache[key] = (signature, content, built)
    _bases[id(built)] = (built, content)
    return built


def new_id(name: str, taken) -> str:
    """`grown-<name>`, unique among `taken`."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = PREFIX + (re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40] or "place")
    candidate, number = base, 2
    while candidate in taken:
        candidate, number = f"{base}-{number}", number + 1
    return candidate


def lore_about(conn: sqlite3.Connection, campaign_id: str, subjects, limit: int = MAX_LORE_SHOWN) -> list[str]:
    """The newest lore whose subject is one of `subjects` (names of the place and the people here), oldest first."""
    wanted = [f" {_fold(current_names(subject))} " for subject in subjects if subject and _fold(subject)]
    if not wanted:
        return []
    found = []
    for row in conn.execute("SELECT about, text FROM lore WHERE campaign_id = ? ORDER BY lore_id DESC",
                            (campaign_id,)):
        about = f" {_fold(current_names(row[0]))} "  # an older save has the German name (339)
        if about.strip() and any(about in subject or subject in about for subject in wanted):  # "Ironwind", "Eck"
            found.append(f"{row[0]}: {row[1]}")
            if len(found) >= limit:
                break
    return found[::-1]


def _fold(text: str) -> str:
    return " ".join(re.sub(r"^(?:the|a|an)\s+", "", re.sub(r"[^\w\s]", " ", text.casefold()).strip()).split())
