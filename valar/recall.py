"""Recall (decision 283): older moments the character lived through, found again when the player's words touch them.

The game master always sees the last exchanges word for word, the chronicle since the last day summary, the newest
day summaries and the notes of the scene. Everything older can only come back through here: a full-text search
(SQLite FTS5, BM25, English stems) over exchanges, notes, memories with people, places, the talk of the castle and
day summaries, kept current by triggers (db.RECALL), fused with a ranking by meaning when vectors are there
(vectors.py, decision 288). The hits are ranked by relevance first; the kind of record (importance, from the code) and
its age only break near ties: measured on a real save, a stronger importance pushed the very scene asked about out.

Secrets never come in through here: the index holds only what the character saw, noted or heard. Questline truths
reach the prompt only through their exact gates (context._threads).
"""

import math
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from valar import rules, vectors
from valar.said import GERMAN, older_names

RECALL_BUDGET = 600  # tokens of recalled lines in a prompt (decision 331; 350 before)
RECALL_MAX = 4
POOL = 24  # best BM25 hits considered before the ranking
RRF_K = 60  # Reciprocal Rank Fusion of words and vectors (decision 288)
# the ranking by meaning counts half in English (measured, decision 288), one and a half times in German, where the
# words hide in compounds and forms (measured, decision 314)
VECTOR_WEIGHT = 1.5 if GERMAN else 0.5
UNKNOWN_RECENCY = 1.0  # a record without a game time (indexed from an older save) is not pushed back
SNIPPET_TOKENS = 40  # a long record comes back as a window around the words that matched
WIDE = 750  # characters: a hit by meaning comes with what stands around the piece that was meant (decision 331)
LONG = 300  # characters: longer records come back as a snippet
MAX_TERMS = 12
MIN_TERM = 3
# what kind of record it is says how much it matters (decision 283): the character's own notes and what passed
# between them and a person matter most, the talk of the castle least
IMPORTANCE = {"note": 0.8, "bond": 0.7, "place": 0.6, "lore": 0.6, "day": 0.6, "talk": 0.4, "exchange": 0.3}
LABELS = {"note": "noted", "bond": "with", "place": "at a place", "lore": "known", "day": "that day", "talk": "talk",
          "exchange": "scene"}
W_IMPORTANCE, W_RECENCY = 0.03, 0.1  # measured (decision 288): relevance first; 0.4 pushed the asked scene out
DECAY = 0.99  # per day
STOPWORDS = frozenset(
    "about above after again against all also and any are because been before being below between both but can"
    " could did does doing down during each few for from further had has have having her here hers herself him"
    " himself his how into its itself just let more most myself nor not now off once only other our ours out over own"
    " same she should some such than that the their theirs them then there these they this those through too under"
    " until very was were what when where which while who whom why will with would you your yours yourself"
    " ask asks tell tells say says said want wants try tries going goes went look looks see sees get gets got"
    " take takes make makes come comes give gives know think back still yes okay".split()
)


# German fillers, and the frame of a question about the past ("Weißt du noch, wie …"); decision 314
GERMAN_STOPWORDS = frozenset(
    "aber alle allem allen aller alles als also am an ander andere anderem anderen anderer anderes auch auf aus bei beim bin"
    " bis bist da dabei dadurch dafür daher damals damit danach dann daran darauf daraus darin darum darüber das dass davon"
    " davor dazu dein deine deinem deinen deiner deines dem den denn der deren des dessen dich die dies diese diesem diesen"
    " dieser dieses dir doch dort drei du durch ein eine einem einen einer eines einfach einmal er es etwas euch euer eure für"
    " gar ganz gegen genau gerade gern gerne gewesen hab habe haben hast hat hatte hatten hattest hier hin hinter ich ihm ihn"
    " ihnen ihr ihre ihrem ihren ihrer ihres im immer in ins irgendwie ist ja jede jedem jeden jeder jedes jemand jene jenem"
    " jenen jener jenes jetzt kann kannst kein keine keinem keinen keiner können könnte könntest konnte leise man manche mehr"
    " mein meine meinem meinen meiner meines mich mir mit muss musste nach neben nicht nichts noch nun nur ob oben oder ohne"
    " schon sehr sein seine seinem seinen seiner seines seit selbst sich sie sind so sogar soll sollte sondern sonst über um"
    " und uns unser unsere unserem unseren unserer unter viel vom von vor wann war waren warst warum was weil weiter welche"
    " welchem welchen welcher welches wenn wer werde werden wem wen wessen wie wieder wieso will willst wir wird wirst wo"
    " wohin woher wollen wollte worden wurde wurden würde zu zum zur zwei zwischen"
    " bitte dachte denke denken denkst echt eigentlich erinnere erinnern erinnerst erinnert erzähl erzähle frag frage fragen"
    " geh gehe gehen gesagt gib halt kommt komme kommen mach mache machen mal mag nimm nehme sag sage sagen sagt sagte schau"
    " schaue sehe sehen siehst tun weiß weißt wissen wohl ziemlich zurück ding dinge mann sache moment".split()
)


@dataclass(frozen=True)
class Recalled:
    source: str  # exchange, note, bond, place, lore (decision 289), talk, day
    ref: int  # the rowid of the record in its own table
    day: int | None
    text: str
    score: float

    def line(self) -> str:
        when = f"Day {self.day}, " if self.day else ""
        return f"{when}{LABELS[self.source]}: {self.text}"


def terms(text: str) -> list[str]:
    """The words of a player input worth searching for: no filler, no numbers, each once."""
    found: list[str] = []
    fillers = STOPWORDS | GERMAN_STOPWORDS if GERMAN else STOPWORDS
    for word in re.findall(r"\w+", text.lower()):
        if len(word) >= MIN_TERM and not word.isdigit() and word not in fillers:
            word = _german_stem(word) if GERMAN else word
            if word not in found:
                found.append(word)
    return found[:MAX_TERMS]


_ENDINGS = re.compile(r"(?:ern|est|end|en|em|er|es|et|te|st|e|n|s|t)$")


def _german_stem(word: str) -> str:
    """The beginning of a German word that its forms and compounds share: "Kristallen" -> "kristall", searched as a
    prefix, so it also finds "Kristallkammer" (decision 314). Short words stay whole."""
    if word.startswith("ge") and len(word) > 7 and word.endswith(("t", "en")):  # "geschlagen", "gesprochen"
        word = word[2:] if word[2:3] not in "aeiou" else word
    stem = _ENDINGS.sub("", word) if len(word) > 5 else word
    return stem if len(stem) >= 4 else word


def recall(conn: sqlite3.Connection, campaign_id: str, player_id: str, query: str, *, start_minute: int,
           before_exchange: int | None = None, seen: str = "", budget: int = RECALL_BUDGET,
           limit: int = RECALL_MAX, vector: Mapping[int, int] | None = None) -> list[Recalled]:
    """The older records that best match `query`. `before_exchange`: exchanges from this id on are in the prompt
    word for word already. `seen`: the prompt so far; a record already standing in it is not repeated. `vector`:
    recall rowids ranked by meaning, each with the piece that came closest (vectors.rank, decisions 288, 331), fused with the BM25 ranking by Reciprocal Rank
    Fusion; without it, words alone."""
    words = [*terms(query), *older_names(query)]
    if limit <= 0 or (not words and not vector):
        return []
    rows: dict[int, sqlite3.Row] = {}
    lexical: list[int] = []
    if words:
        # quoted: FTS5 syntax in the input never acts. A prefix only where the word is long enough to mean something
        # ("ida" is not "idar")
        match = " OR ".join('"' + word + ('"*' if GERMAN and len(word) >= 4 else '"') for word in words)
        for row in conn.execute(
            "SELECT rowid, source, minutes, day, text, snippet(recall, 0, '', '', '…', ?) AS cut FROM recall"
            " WHERE recall MATCH ? AND campaign_id = ? AND player_id IN (?, '') ORDER BY bm25(recall), rowid DESC"
            " LIMIT ?", (SNIPPET_TOKENS, match, campaign_id, player_id, POOL)):
            rows[row["rowid"]] = row
            lexical.append(row["rowid"])
    semantic = [rowid for rowid in (vector or ())]
    missing = [rowid for rowid in semantic if rowid not in rows]
    if missing:
        marks = ",".join("?" * len(missing))
        for row in conn.execute(
            f"SELECT rowid, source, minutes, day, text, '' AS cut FROM recall WHERE rowid IN ({marks})"
            " AND campaign_id = ? AND player_id IN (?, '')", (*missing, campaign_id, player_id)):
            rows[row["rowid"]] = row
        semantic = [rowid for rowid in semantic if rowid in rows]
    fused: dict[int, float] = {}
    for ranking, weight in ((lexical, 1.0), (semantic, VECTOR_WEIGHT)):
        for position, rowid in enumerate(ranking, start=1):
            fused[rowid] = fused.get(rowid, 0.0) + weight / (RRF_K + position)
    order = sorted(fused, key=lambda rowid: (-fused[rowid], -rowid))
    now = conn.execute("SELECT game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()
    today = rules.clock(now[0], start_minute)[0] if now else 1
    folded = _fold(seen)
    ranked: list[Recalled] = []
    for position, rowid in enumerate(order):
        row = rows[rowid]
        source, ref = row["source"], rowid // 8
        if source == "exchange" and before_exchange is not None and ref >= before_exchange:
            continue
        whole = row["text"].split("\n", 1)[-1] if source == "exchange" else row["text"]  # an exchange: its story
        if len(row["text"]) <= LONG:
            text = row["text"]
        elif vector and rowid in vector:  # the piece that means what was asked (decision 331)
            text = _piece(source, row["text"], vector[rowid], WIDE)
        else:  # a window around the matched words
            text = row["cut"]
        text = " ".join(text.split())
        if _fold(text)[:60] in folded or _fold(whole)[:60] in folded:
            continue
        day = row["day"] if row["day"] is not None else (
            rules.clock(row["minutes"], start_minute)[0] if row["minutes"] is not None else None)
        recency = DECAY ** max(0, today - day) if day is not None else UNKNOWN_RECENCY
        relevance = 1 - position / len(order)
        score = relevance + W_IMPORTANCE * IMPORTANCE[source] + W_RECENCY * recency
        ranked.append(Recalled(source, ref, day, text, round(score, 4)))
    ranked.sort(key=lambda r: -r.score)
    out, remaining = [], budget
    for item in ranked:
        cost = _tokens(item.line())
        if cost > remaining:
            continue
        out.append(item)
        remaining -= cost
        if len(out) >= limit:
            break
    return out


def _piece(source: str, text: str, number: int, size: int) -> str:
    """The piece that came closest, with what stands around it up to `size` characters."""
    parts = vectors.split(source, text)[1]
    first = last = min(number, len(parts) - 1)
    room = size - len(parts[first])
    while room > 0:
        after = len(parts[last + 1]) if last + 1 < len(parts) else size
        before = len(parts[first - 1]) if first else size
        if min(after, before) > room:
            break
        if after <= before or before > room:
            last, room = last + 1, room - after
        else:
            first, room = first - 1, room - before
    return ("…" if first else "") + " ".join(parts[first:last + 1]) + ("…" if last < len(parts) - 1 else "")


def _fold(text: str) -> str:
    return " ".join(text.casefold().split())


def _tokens(text: str) -> int:
    return math.ceil(len(text) / 4)  # as context.estimate_tokens
