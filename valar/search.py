"""Looking things up in the wiki (decisions 140 and 144): full-text search in SQLite (FTS5).

Every page is split at its headings into sections; long sections at paragraphs too, so that
a hit never gives a long page whole. Levels of knowledge do not stand in the index: only what
everyone knows is searched.

The search hangs on the interface `Retriever`. A vector search can join later as a second retriever
and be combined with `fuse` (Reciprocal Rank Fusion) without a change to the context builder.
"""

import re
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from valar.wiki import Page, Wiki, flat_text, plain_text

CHUNK_CHARS = 800  # greatest length of a hit in characters
SEARCH_LIMIT = 3
MIN_TERM = 3  # Trigramme brauchen mindestens drei Zeichen
# Common words that distinguish nothing.
STOPWORDS = frozenset(
    "aber alle als auch auf aus bei bin bis das dass dem den der des die ein eine einem einen einer eines"
    " für gibt hat ich ihr ist mit nach nicht noch nur oder sich sie sind und uns von was welche wer wie"
    " wir wird woher wohin zum zur über etwas gegen hier dort kann".split()
)
# Endings cut off for the search (German, for the old wiki). Simple on purpose.
SUFFIXES = ("ungen", "ung", "en", "er", "es", "e", "n", "s")


@dataclass(frozen=True)
class Hit:
    page_id: str
    title: str
    heading: str | None  # heading of the section, None for the start of the page
    text: str
    rank: int  # 1 = bester Treffer


class Retriever(Protocol):
    def search(self, query: str, limit: int = SEARCH_LIMIT) -> list[Hit]: ...


@dataclass(frozen=True)
class Chunk:
    page_id: str
    title: str
    aliases: str
    heading: str | None
    text: str


def chunks(page: Page) -> list[Chunk]:
    """Sections of a page: text before the first heading, then per heading; long parts at paragraphs."""
    aliases = " ".join(page.game.aliases)
    parts: list[tuple[str | None, str]] = []
    heading, lines = None, []
    for line in page.body.splitlines():
        match = re.match(r"^#{1,6}\s+(.*)", line)
        if match:
            parts.append((heading, "\n".join(lines)))
            heading, lines = plain_text(match.group(1)).strip(), []
        else:
            lines.append(line)
    parts.append((heading, "\n".join(lines)))

    result = []
    for heading, text in parts:
        text = flat_text(text)
        if heading is None and page.description:
            text = f"{page.description}\n{text}".strip()
        for piece in _split(text):
            result.append(Chunk(page.page_id, page.title, aliases, heading, piece))
    return [c for c in result if c.text or c.heading]


def _split(text: str) -> list[str]:
    """Splits at paragraphs, if need be at lines and sentences, until every piece has CHUNK_CHARS at most."""
    if len(text) <= CHUNK_CHARS:
        return [text]
    pieces, current = [], ""
    for unit in re.split(r"\n\s*\n|\n|(?<=[.!?])\s+", text):
        unit = unit.strip()
        if not unit:
            continue
        while len(unit) > CHUNK_CHARS:  # one giant sentence
            pieces.append(unit[:CHUNK_CHARS])
            unit = unit[CHUNK_CHARS:]
        if current and len(current) + 1 + len(unit) > CHUNK_CHARS:
            pieces.append(current)
            current = unit
        else:
            current = f"{current}\n{unit}" if current else unit
    if current:
        pieces.append(current)
    return pieces


def terms(query: str) -> list[str]:
    """Search terms of a free question: words without fillers, and their stem without common endings."""
    found: list[str] = []
    for word in re.findall(r"\w+", query.casefold()):
        if len(word) < MIN_TERM or word in STOPWORDS or word.isdigit():
            continue
        for candidate in (word, _stem(word)):
            if len(candidate) >= MIN_TERM and candidate not in found:
                found.append(candidate)
    return found


def _stem(word: str) -> str:
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


class FullTextRetriever:
    """Full-text search over all sections of a wiki, in an SQLite database in memory.

    Trigrams find parts of words too (“weed” in “bogweed”). Title and aliases weigh more than the text.
    The query is built from single words in quotation marks; FTS5 syntax from the input
    never acts as a command.
    """

    def __init__(self, wiki: Wiki) -> None:
        self._chunks = [chunk for page in _visible(wiki.pages.values()) for chunk in chunks(page)]
        self._db = sqlite3.connect(":memory:")
        self._db.execute(
            "CREATE VIRTUAL TABLE chunk USING fts5(title, aliases, heading, text, tokenize = 'trigram')"
        )
        self._db.executemany(
            "INSERT INTO chunk (rowid, title, aliases, heading, text) VALUES (?, ?, ?, ?, ?)",
            [(i, c.title, c.aliases, c.heading or "", c.text) for i, c in enumerate(self._chunks)],
        )

    def search(self, query: str, limit: int = SEARCH_LIMIT) -> list[Hit]:
        words = terms(query)
        if not words or limit <= 0:
            return []
        match = " OR ".join('"' + w.replace('"', "") + '"' for w in words)
        rows = self._db.execute(
            "SELECT rowid FROM chunk WHERE chunk MATCH ? ORDER BY bm25(chunk, 8.0, 8.0, 3.0, 1.0), rowid LIMIT ?",
            (match, limit),
        ).fetchall()
        return [_hit(self._chunks[rowid], rank) for rank, (rowid,) in enumerate(rows, start=1)]


def _visible(pages: Iterable[Page]) -> list[Page]:
    return sorted((p for p in pages if p.status != "deprecated"), key=lambda p: p.page_id)


def _hit(chunk: Chunk, rank: int) -> Hit:
    return Hit(chunk.page_id, chunk.title, chunk.heading, chunk.text, rank)


def fuse(rankings: Sequence[Sequence[Hit]], *, limit: int = SEARCH_LIMIT, k: int = 60) -> list[Hit]:
    """Reciprocal Rank Fusion: combines the hits of several retrievers by their ranks (1 / (k + rank)).
    For the day a vector search joins; today there is only one retriever."""
    scores: dict[tuple[str, str | None, str], float] = {}
    first: dict[tuple[str, str | None, str], Hit] = {}
    for ranking in rankings:
        for hit in ranking:
            key = (hit.page_id, hit.heading, hit.text)
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + hit.rank)
            first.setdefault(key, hit)
    ordered = sorted(scores, key=lambda key: (-scores[key], key[0], key[1] or "", key[2]))
    return [
        Hit(first[key].page_id, first[key].title, first[key].heading, first[key].text, rank)
        for rank, key in enumerate(ordered[:limit], start=1)
    ]
