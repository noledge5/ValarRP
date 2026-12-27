"""The web of the world (decision 387): every entry of Valar and what has come up in a game, with the ties between them, as data
for the page that draws it. Only reads.

Nothing here gives away what the author does not want to know beforehand: secret places are left out until the character
has seen the way there, hidden threads and the secrets of people altogether; what an entry keeps for those who look closer
(its stages of knowledge) is left out too.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from valar import continent, drift, queries
from valar.content import Content
from valar.places import _fold
from valar.speech import unmarked
from valar.wiki import Page, Wiki, linked_pages, plain_text, proper_names

# kind -> (group, what one is called, what many are called)
KINDS = {
    "realm": ("world", "Realm", "Realms"), "order": ("world", "Power", "Powers and orders"), "land": ("world", "Land", "Lands"),
    "place": ("world", "Place", "Places"), "person": ("life", "Person", "People"), "beast": ("life", "Creature", "Creatures"),
    "plant": ("life", "Plant", "Plants"), "thing": ("lore", "Thing", "Things"), "lore": ("lore", "Knowledge", "Knowledge"),
    "story": ("lore", "Story", "Stories"),
}
OF_PAGE = {"Region": "land", "Landschaft": "land", "Ort": "place", "Tier": "beast", "Pflanze": "plant", "Gegenstand": "thing", "Wissen": "lore"}
MAX_TEXT = 420
NAME_SKIP = {"the", "von", "van", "der", "de", "of"}


@dataclass
class Entry:
    key: str
    name: str
    kind: str
    text: str = ""
    new: bool = False  # it came up in play: the story made it, not the author
    names: tuple[str, ...] = ()  # folded: what else it is called
    place: str = ""  # the location of the game it stands for, whose picture it wears
    notes: list[str] = field(default_factory=list)  # what the story added to it
    asleep: int = 0  # places of the continent that lie in it and that nobody has named yet


@dataclass
class Web:
    entries: dict[str, Entry] = field(default_factory=dict)
    ties: dict[tuple[str, str], str] = field(default_factory=dict)

    def add(self, entry: Entry) -> Entry:
        return self.entries.setdefault(entry.key, entry)

    def tie(self, a: str, b: str | None, what: str) -> None:
        """One tie between two entries; the first word for it stays."""
        if b and a != b and a in self.entries and b in self.entries and (b, a) not in self.ties:
            self.ties.setdefault((a, b), what)


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT].rsplit(" ", 1)[0] + " …"


def about(page: Page) -> str:
    """The description and the first paragraph of a page."""
    first = next((block for block in page.body.split("\n\n") if block.strip() and not block.lstrip().startswith("#")), "")
    return _short(f"{page.description} {plain_text(first)}")


def _of_pages(web: Web, wiki: Wiki, hidden: set[str]) -> None:
    for key, page in wiki.pages.items():
        kind = ("realm" if page.game.realm else "order") if page.type == "Macht" else OF_PAGE.get(page.type)
        if kind and _fold(page.title) not in hidden:
            web.add(Entry(key, page.title, kind, about(page), names=tuple(filter(None, map(_fold, (page.title, *proper_names(page), *page.game.aliases))))))
    for key, page in wiki.pages.items():
        if key not in web.entries:
            continue
        game = page.game
        web.tie(key, game.region, "lies in")
        web.tie(key, game.parent, "belongs to")
        web.tie(key, game.ruled_by, "ruled by")
        for land in game.landscapes:
            web.tie(key, land, "its land")
        for found in game.occurs:
            web.tie(key, found.where, "found in")
    for key, page in wiki.pages.items():
        for other in linked_pages(page, wiki) if key in web.entries else ():
            web.tie(key, other, "speaks of")
    for pair in drift.written().values:
        if "/" in pair:
            web.tie(*pair.split("/"), "borders on")


def _of_places(web: Web, content: Content, wiki: Wiki, known: set[str]) -> dict[str, str]:
    """The places of the game; where one is the subject of a page they are one entry. Returns location -> entry."""
    shown = {key: place for key, place in content.locations.items() if not place.secret or key in known}
    entry_of = {}
    for key, place in shown.items():
        page = wiki.pages.get(place.wiki or key)
        if page is not None and page.type == "Ort" and (key == page.page_id or _fold(page.title) == _fold(place.name)) and page.page_id not in entry_of.values():
            entry_of[key] = page.page_id
        else:
            entry_of[key] = web.add(Entry(f"place:{key}", place.name, "place", _short(place.description), new=place.grown or place.founded)).key
        web.entries[entry_of[key]].place = key
    earth = continent.of(content)
    for key, place in shown.items():
        mine = entry_of[key]
        if place.parent_id in entry_of:
            web.tie(mine, entry_of[place.parent_id], "part of")
            continue
        ground = earth.at(*place.point) if earth is not None else None
        web.tie(mine, place.realm or (ground.realm if ground else None), "in the realm")
        web.tie(mine, place.region or (ground.region if ground else None), "lies in")
    if earth is not None:
        for key, site in earth.sites.items():
            if key not in content.locations and site.realm in web.entries:
                web.entries[site.realm].asleep += 1
    return entry_of


def _of_people(web: Web, conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, wiki: Wiki, entry_of: dict[str, str]) -> None:
    cast = {member.npc_id: member for member in content.cast}
    homes = {row[0]: tuple(row[1:]) for row in conn.execute("SELECT npc_id, home, circle, origin FROM npc WHERE campaign_id = ?", (campaign_id,))}
    for npc in queries.npcs(conn, campaign_id=campaign_id, wiki=wiki, player_id=player_id):
        member = cast.get(npc.npc_id)
        key = f"person:{npc.npc_id}"
        web.add(Entry(key, npc.name, "person", _short(npc.description), new=member is None, notes=[unmarked(text) for text in npc.memories]))
        home, circle, from_ = homes.get(npc.npc_id, (None, None, ""))
        web.tie(key, entry_of.get(npc.location_id), "is here now" if not npc.gone else "was last here")
        web.tie(key, entry_of.get(home or (member.home if member else "")), "at home in")
        web.tie(key, circle or (member.circle if member else None), "Circle")
        origin = _fold(from_ or (member.origin if member else ""))
        if origin:
            web.tie(key, next((other for other, entry in web.entries.items() if entry.kind in ("realm", "place", "land") and _spoken_of(entry, origin)), None), "comes from")


def _spoken_of(entry: Entry, told: str) -> bool:
    """Does `told` (folded) name the entry? A person also by one part of the name."""
    names = entry.names or (_fold(entry.name),)
    if entry.kind == "person":
        names += tuple(part for part in _fold(entry.name).split() if len(part) > 2 and part not in NAME_SKIP)
    return any(f" {name} " in f" {told} " for name in names if len(name) > 2)


def _of_play(web: Web, conn: sqlite3.Connection, campaign_id: str, entry_of: dict[str, str]) -> None:
    """What the story set down: storylines, and small truths of the world, kept with the entry they are about."""
    for row in conn.execute("SELECT story_id, title, now, location_id, over FROM storyline WHERE campaign_id = ? ORDER BY begun", (campaign_id,)):
        key, told = f"story:{row[0]}", _fold(f"{row[1]} {row[2]}")
        web.add(Entry(key, row[1], "story", _short(row[2]) + (" (over)" if row[4] else ""), new=True))
        web.tie(key, entry_of.get(row[3] or ""), "happens in")
        for other, entry in list(web.entries.items()):
            if entry.kind == "person" and _spoken_of(entry, told):
                web.tie(key, other, "is about")
    for lore_id, about, text in conn.execute("SELECT lore_id, about, text FROM lore WHERE campaign_id = ? ORDER BY lore_id", (campaign_id,)):
        subject = _fold(about)
        found = next((entry for entry in web.entries.values() if subject in (entry.names or (_fold(entry.name),))), None) or next(
            (entry for entry in web.entries.values() if entry.kind == "person" and subject in _fold(entry.name).split()), None)
        if found is not None:
            found.notes.append(text)
            continue
        entry = web.add(Entry(f"told:{lore_id}", about, "lore", _short(text), new=True))
        for other, one in list(web.entries.items()):
            if other != entry.key and _spoken_of(one, _fold(text)):
                web.tie(entry.key, other, "speaks of")


def web_of(conn: sqlite3.Connection, content: Content, wiki: Wiki, campaign_id: str, player_id: str, known: set[str]) -> Web:
    """Everything set down about Valar and everything this game added, with the ties between them."""
    web = Web()
    _of_pages(web, wiki, {_fold(place.name) for key, place in content.locations.items() if place.secret and key not in known})
    entry_of = _of_places(web, content, wiki, known)
    _of_people(web, conn, campaign_id, player_id, content, wiki, entry_of)
    _of_play(web, conn, campaign_id, entry_of)
    world = drift.load(conn, campaign_id)
    for happening in drift.lasting(world, world.rulers):  # decision 386
        for realm in filter(None, (happening.realm, happening.other)):
            if realm in web.entries:
                web.entries[realm].notes.append(drift.told(world, happening))
    for done in world.deeds:  # decision 388
        if done.realm in web.entries:
            web.entries[done.realm].notes.append(done.text)
    return web

