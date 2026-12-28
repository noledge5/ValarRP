"""The librarian (decisions 370, 371 and 385): looks up the sleeping world before the storyteller speaks, and hands over
the few entries the player's words touch, each with who of the people here knows it.

An entry is found by its name (context.mentioned), by its words, and by what somebody calls it who does not know its name:
`wakes.yaml` of the setting holds for each entry the words by which it can be meant ("sand-coloured snake", "ladder track"),
written once, ahead of play. So a question by meaning costs no model, no key and no time. Measured on fixed sentences
(tests/academy/triggers.yaml, held by test_librarian.py); an ordinary sentence ("I sit down and eat") finds nothing.

The librarian only chooses among entries that exist, reads only what everybody may know of them (no level of knowledge
stands in the index), and never writes.
"""

import math
import re
import sqlite3
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache

from valar import setting
from valar.recall import STOPWORDS
from valar.wiki import Page, Wiki, flat_text, proper_names

LIMIT = 4  # entries found by words in a turn
FLOOR = 8.0  # a weaker hit is chance (measured)
ALONE = 11.0  # the same for one word by itself ...
ASKED = 5.0  # ... and where that word is in a question: "Is there a war?"
HALF = 0.5  # what a word of ordinary doings counts (ordinary.yaml): "honey", "the road"; alone they wake nothing
SHARE = 0.5  # of the best hit's score; what lies further below is not meant
WEIGHTS = (6, 6, 3, 3, 1)  # title, other names, words written ahead, description, text
K1, B = 1.2, 0.75  # BM25
# Words of every turn, which say nothing about the world however rare they are in its book: what people do with hands and
# faces, rooms and furniture, meals, lessons, manners.
EVERYDAY = frozenset("""
    answer answers apologise apologize arm arms arrive arrives asleep awake bed beds bench beside bit book books boy break breath
    breathe bring brings call calls carry carefully careful catch chair change check clean climb close closed closer clothes coat coin coins
    cold corner count cross cup cut dark day days decide deep desk dinner door doors drink drop drops eat eating empty enter evening every
    everybody everyone exercise eye eyes face fall fell feel feet fell fetch find fine finger finish first five floor follow food foot forget four
    friend friends front full fun girl glad glance glass good grab grin guess hair half hall hand hands hang happen hard head hear heard hear heart
    heavy hello help hide hold home homework hope hot hour hours house hungry hurry idiot joke jump keep keeps kick kiss kitchen knock know last laugh lay lead
    lean learn leave leaves left leg legs lesson letter lets lie life lift light line listen little live long looking lose lost lot loud love lunch
    maybe meal meet mind minute minutes miss moment money morning mouth move much name names near need nice night nobody nod nose note noted nothing notice
    noticed number offer office old open orders outside page pages pass past pay people person pick piece place places plate play please pocket point polite
    pour promise pull push put question quick quickly quiet quietly raise reach read ready really reply rest return right room rooms run
    seat second secret seem send set shake share shirt shoes short shoulder shout show shrug side sigh silent sit slow slowly small smile
    soft somebody someone something somewhere soon sorry soup speak stairs stand stare start stay step still stop story straight strange street strong study
    supper sure table talk teach teacher tear thank thanks thing things thought three throw tie time timetable tired today together tomorrow
    tonight top touch towards trunk trust truth try turn twice two understand use used visit voice wait waiting wake walk wall want warm wash watch water way
    wear week whisper whole window wink wish woman women man men wonder word words work world worry write writes written wrong yard yawn year
    years yes yesterday young
    argue argument assignment bell bored bother breakfast brush bump chat chew class classes classroom conversation corridor crowd
    damp dust end essay excuse fault floorboards folk gossip grumble hallway hum instructor join kick lately late lecture
    mate mess mumble mutter nap paper pen pillow presentable quill ring rush scold scribble shake shaking shove skip sleep sleepy sleeve sleeves
    boy boys brother brothers common exam exams family father girl girls mother pale price prices sister sisters son daughter
    whose academy castle college school mine magister single search fisherman fishermen
    beer come coming drama fist fists gate like louder rain smell sound usual wet
    slam snap snore spill spoon stomach stumble swear tardy taste tastes toward trip ugh voice voices whatever
""".split())

ASKS = re.compile(r"\?|\b(?:ask|asks|asking|inquire|enquire|wonder|look up|look for|looking for|search for|buy|something (?:against|for)|read about|find out|tell me|tells? me|talk about|"
                  r"heard of|hear of)\b", re.IGNORECASE)

# Whoever brews or wants a remedy asks what the world has for it (decision 392): what a draught is for counts there, however everyday
# the word ("a sleeping draught", "something that stops bleeding").
BREWS = re.compile(r"\b(?:brew|brews|draughts?|potions?|poisons?|antidotes?|salves?|ointments?|remedy|remedies|tinctures?|cauldron|concoctions?|"
                   r"recipes?|something (?:for|against|that|to) (?:(?:[a-z]+ ){0,3}to |(?:the|my|her|his|their) )?(?:stops?|heals?|helps?|numbs?|sleep|pain|fever|cough|wounds?|bleeding|burns?))\b", re.IGNORECASE)
BREWED_FOR = ("sleep", "asleep", "sleepy", "awake", "stomach", "tooth", "forget", "calm")
VESSELS = ("brew", "draught", "potion", "concoction", "cauldron")  # they say that somebody brews, not with what

FOLLOWS = re.compile(r"\b(?:it|its|that|this|those|these|them|they|more|there|else)\b", re.IGNORECASE)  # "What does it cost?"
# Somebody wants to know something of the world: what stands behind is what they ask about.
SEEKS = re.compile(r"\b(?:what(?:'s| is| are| was| were)|who(?:'s| is| are| was| were)|where(?:'s| is| are)|tell (?:me|us) (?:about|of)|heard (?:about|of)|"
                   r"know (?:\w+ )?(?:about|of)|ask(?:s|ing)? (?:[\w'.-]+ ){0,4}(?:about|for news of)|read (?:up )?(?:about|on)|"
                   r"books? (?:about|on|of)|look up|look for|search for|the legend of|the story of)\b(.*)", re.IGNORECASE)
NOTHING = "Nothing is written about:"
# The engine room's to change (decision 301)
UNWRITTEN = ("If that is a matter of the wider world, nobody here knows it for certain, and it may not exist at all; say so through them."
             " What you settle about it yourself becomes true: set it down with a lore change.")
NAME = re.compile(r"[A-ZÄÖÜ]\w+(?:(?: (?:of|the|von|der|and))* [A-ZÄÖÜ]\w+)+")  # a name of several words


@dataclass(frozen=True)
class Found:
    page_id: str
    score: float
    words: tuple[str, ...]  # the player's words that led to it


class Shelf:
    """The index over the entries of a world."""

    def __init__(self, pages: Iterable[Page], wakes: Mapping[str, tuple[str, ...]]) -> None:
        self.ids = []
        rows = []
        for page in sorted(pages, key=lambda p: p.page_id):
            if page.status == "deprecated" or page.game.template is not None:
                continue
            self.ids.append(page.page_id)
            rows.append((f"{page.title} {page.page_id.replace('-', ' ')}", " ".join(page.game.aliases),
                         " ".join(wakes.get(page.page_id, ())), page.description or "", flat_text(page.body)))
        self.asked = [frozenset(wakes_alone(wakes.get(page_id, ()))) for page_id in self.ids]
        self.docs = [Counter() for _ in rows]
        for number, column, term in _stems(rows):
            self.docs[number][term] += WEIGHTS[column]
        count = Counter(term for doc in self.docs for term in doc)
        self.rarity = {term: math.log(1 + (len(rows) - n + 0.5) / (n + 0.5)) for term, n in count.items()}
        sizes = [sum(doc.values()) for doc in self.docs]
        mean = sum(sizes) / max(1, len(sizes))
        self.norms = [K1 * (1 - B + B * size / (mean or 1)) for size in sizes]

    def find(self, text: str) -> list[Found]:
        said, ordinary, asks = telling(text), _ordinary(), bool(ASKS.search(text) or BREWS.search(text))
        hits, plain = [], {}  # plain: what the one telling word gives by itself, where there is only one
        for page_id, doc, norm, asked in zip(self.ids, self.docs, self.norms, self.asked):
            met = [term for term in said if term in doc]
            telling_ones = [term for term in met if term not in ordinary or asks and term in asked]
            if telling_ones:
                worth = {t: (1 if t in telling_ones else HALF) * self.rarity[t] * doc[t] * (K1 + 1) / (doc[t] + norm) for t in met}
                hits.append(Found(page_id, round(sum(worth.values()), 2), tuple(said[t] for t in met)))
                plain[page_id] = worth[telling_ones[0]] if len(telling_ones) == 1 else 0
        hits.sort(key=lambda hit: (-hit.score, hit.page_id))
        alone = ASKED if asks and all(plain.values()) else ALONE
        hits = [hit for hit in hits if plain[hit.page_id] >= alone or len(hit.words) > 1 and hit.score >= FLOOR]
        return [hit for hit in hits[:LIMIT] if hit.score >= SHARE * hits[0].score]


@lru_cache(maxsize=512)
def wakes_alone(words: tuple[str, ...]) -> tuple[str, ...]:
    """Single words written ahead for an entry ("cough", "king"): in a question they lead there, however ordinary."""
    return tuple(term for _, _, term in _stems([(word,) for word in words if re.fullmatch(r"\w+", word)]))


def telling(text: str) -> dict[str, str]:
    """The words of a sentence that may mean something of the world: stem -> the word as it was said."""
    brews = BREWS.search(text) is not None
    spared, vessels = ({term for _, _, term in _stems([(word,) for word in of])} if brews else set() for of in (BREWED_FOR, VESSELS))
    words = [word for word in re.findall(r"[^\W\d_]{3,}", text.casefold()) if word not in STOPWORDS]
    said: dict[str, str] = {}
    for number, _, term in _stems([(word,) for word in words]):
        if (term not in _everyday() or term in spared) and term not in vessels:
            said.setdefault(term, words[number])
    return said


@lru_cache(maxsize=1)
def _everyday() -> frozenset[str]:
    return frozenset(term for _, _, term in _stems([(" ".join(sorted(EVERYDAY)),)]))


@lru_cache(maxsize=1)
def _ordinary() -> frozenset[str]:
    return frozenset(term for _, _, term in _stems([(" ".join(setting.ordinary()),)]))


def _stems(rows: list[tuple[str, ...]]) -> list[tuple[int, int, str]]:
    """Every word of the rows as (row, column, stem), by SQLite's own Porter stemmer, which the memory's index uses too."""
    if not rows:
        return []
    names = [f"c{n}" for n in range(len(rows[0]))]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(f"CREATE VIRTUAL TABLE t USING fts5({', '.join(names)}, tokenize = 'porter unicode61 remove_diacritics 2')")
        db.execute("CREATE VIRTUAL TABLE v USING fts5vocab(t, 'instance')")
        db.executemany(f"INSERT INTO t (rowid, {', '.join(names)}) VALUES ({', '.join('?' * (len(names) + 1))})",
                       [(number, *row) for number, row in enumerate(rows, start=1)])
        return [(doc - 1, int(col[1:]), term) for term, doc, col in db.execute("SELECT term, doc, col FROM v")]


@lru_cache(maxsize=4)
def _shelf(key: int, books: "_Books") -> Shelf:
    return Shelf(books.pages, setting.wakes())


class _Books:
    """Lets the cache hold on to the pages without hashing them; `key` says whether they are the same."""

    def __init__(self, pages: list[Page]) -> None:
        self.pages = pages

    def __hash__(self) -> int:
        return 0

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Books)


def shelf(world: Wiki) -> Shelf:
    pages = list(world.pages.values())
    key = hash(tuple((p.page_id, p.title, p.description, p.status, p.body, p.game.aliases) for p in pages))
    return _shelf(key, _Books(pages))


def search(world: Wiki, text: str, before: str = "", known: Iterable[Page] = (), names: Collection[str] = (),
           places: Iterable[str] = ()) -> list[Found]:
    """The entries the player's words mean, without those named already (`known`), without the names of people (`names`,
    word by word) and of places of the game (`places`: who goes to the Sealed Stacks asks nothing of the wide world). Words that only
    point back ("What does it cost?") mean what the last ones (`before`) meant."""
    known = [page for page in known if page.game.template is None]  # "the fisherman" is a kind of people, no matter
    strict = any(name.casefold() in text.casefold() for page in known for name in proper_names(page))  # "the lake" names no entry
    for place in () if SEEKS.search(text) else sorted(places, key=len, reverse=True):
        if place.casefold() in text.casefold():
            text = re.sub(rf"(?i)\b{re.escape(place)}\b", " ", text)
    said = set(names) | {word for page in known for name in proper_names(page) for word in _words(name)}
    text = " ".join(word if word.casefold() not in said else "" for word in re.findall(r"\w+|\?", text))
    books = shelf(world)
    have = {page.page_id for page in known}
    hits = [hit for hit in books.find(text) if hit.page_id not in have and (not strict or len(hit.words) > 1 or hit.score >= ALONE)]
    if not hits and not known and before and FOLLOWS.search(text) and not telling(text):
        hits = books.find(before)[:1]
    return hits


def missing(world: Wiki, text: str, names: Collection[str] = ()) -> str:
    """What the player wants to know of the world and nothing is written about, said to the storyteller (370): a name nobody
    gave ("the Order of the Pale Hand"), or a word that stands in no entry. `names`: every name the game knows."""
    asked = SEEKS.search(text)
    if asked is None:
        return ""
    known = {name.casefold() for name in names}
    single = {word for name in known for word in _words(name)}
    things, rest = [], asked[1]
    for name in NAME.findall(rest):
        said = re.sub(r"^(?:the|an?) ", "", name.casefold())
        if not any(said in other or other in said for other in known if len(other) > 3):
            things.append(name)
            rest = rest.replace(name, " ")
    written = shelf(world).rarity
    things += [word for word in re.findall(r"[^\W\d_]{3,}", rest)
               if word.casefold() not in single and any(term not in written for term in telling(word))]
    if not things:
        return ""
    return f"{NOTHING} {', '.join(dict.fromkeys(things[:4]))}. {UNWRITTEN}"


def _words(name: str) -> list[str]:
    return re.findall(r"\w+", name.casefold())
