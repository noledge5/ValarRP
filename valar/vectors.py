"""Vectors for recall (decision 288): a second ranking by meaning beside the full-text search of decision 283.

Every record of the recall index, a long one in pieces (decision 331), gets an embedding (OpenRouter, text-embedding-3-large at 512 dimensions by default),
stored in `recall_vec` of the save, normalized, so a dot product is the cosine. New records are embedded at the start
of a turn, a batch at a time; edited or deleted ones are noticed by a checksum and a sweep. Each turn the player's input
is embedded once and compared with the vectors of the character's records, in plain Python (no numpy: a save holds
thousands of records, not millions). recall.recall fuses this ranking with BM25 by Reciprocal Rank Fusion.

Everything here is optional: no key, no network, an error, and recall works on words alone.
"""

import json
import math
import re
import sqlite3
import zlib
from array import array
from dataclasses import dataclass

from valar import llm

BATCH = 64  # records per embedding request
SMALL_BATCH = 8  # for models that ignore `dimensions`: 4096 floats each would overrun the 1 MB reply limit (measured)
PER_TURN = 256  # at most this many new records embedded before one turn; the rest on the next ones
QUERY_TIMEOUT = 4  # seconds the player waits for the vector of their words; then words alone do (decision 311)
MAX_CHARS = 6000  # of one record sent for its embedding
MIN_SIMILARITY = 0.3  # below this a vector hit is noise (decision 288)
POOL = 24
PIECE = 350  # characters of a piece of a long record (decision 331)
_SENTENCES = re.compile(r"(?<=[.!?…”“\"»])\s+")


class EmbedError(Exception):
    """No vectors this time; recall goes on with words alone."""


@dataclass(frozen=True)
class Embedder:
    settings: llm.EmbeddingSettings
    key: str
    transport: object

    @property
    def batch(self) -> int:
        return BATCH if self.settings.model.startswith("openai/") else SMALL_BATCH

    @property
    def model(self) -> str:
        return f"{self.settings.model}@{self.settings.dimensions}"

    def embed(self, texts: list[str], timeout: float | None = None) -> list[array]:
        body = {"model": self.settings.model, "input": [t[:MAX_CHARS] or " " for t in texts]}
        if self.settings.model.startswith("openai/"):
            body["dimensions"] = self.settings.dimensions
        try:
            response = self.transport.post(
                self.settings.base_url.rstrip("/") + "/embeddings",
                {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
                json.dumps(body).encode(), min(self.settings.timeout_s, timeout or self.settings.timeout_s))
        except llm.TransportError as error:
            raise EmbedError(str(error)) from None
        if response.status != 200:
            raise EmbedError(f"HTTP {response.status}")
        try:
            data = sorted(json.loads(response.body)["data"], key=lambda item: item["index"])
            vectors = [_unit(item["embedding"][: self.settings.dimensions]) for item in data]
        except (ValueError, KeyError, TypeError):
            raise EmbedError("unreadable reply") from None
        if len(vectors) != len(texts):
            raise EmbedError("wrong number of vectors")
        return vectors


def embedder_for(client: llm.ModelClient) -> Embedder | None:
    """The embedder of these settings: their [embedding] section, else an OpenRouter provider's key; or None."""
    settings = client.settings.embedding or llm.EmbeddingSettings()
    if not settings.model:
        return None
    key_env = settings.key_env or next(
        (p.key_env for p in client.settings.provider if "openrouter.ai" in p.base_url), "")
    key = client.environ.get(key_env, "") if key_env else ""
    return Embedder(settings, key, client.transport) if key else None


def _unit(values) -> array:
    vector = array("f", values)
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return array("f", (v / norm for v in vector))


def _crc(text: str) -> int:
    return zlib.crc32(text.encode())


def pieces(text: str) -> list[str]:
    """A long record in pieces of a few sentences, each found and shown on its own (decision 331): in a whole scene the
    one moment asked about drowns among the others."""
    if len(text) <= PIECE * 3 // 2:
        return [text]
    out, piece = [], ""
    for sentence in _SENTENCES.split(text):
        if piece and len(piece) + len(sentence) > PIECE:
            out.append(piece)
            piece = ""
        piece = f"{piece} {sentence}".strip()
    if piece:
        if out and len(piece) < PIECE // 3:  # a short rest belongs to what came before
            out[-1] += f" {piece}"
        else:
            out.append(piece)
    return out


def split(source: str, text: str) -> tuple[str, list[str]]:
    """What the player did, for an exchange, and the pieces of the record."""
    if source != "exchange" or "\n" not in text:
        return "", pieces(text)
    lead, story = text.split("\n", 1)
    return lead, pieces(story)


def sync(conn: sqlite3.Connection, embedder: Embedder, campaign_id: str, limit: int = PER_TURN) -> int:
    """Embeds records of this game that have no vector of this model yet (newest first); drops vectors whose record is
    gone. Returns how many were embedded."""
    conn.execute("DELETE FROM recall_vec WHERE campaign_id = ? AND (model != ? OR record NOT IN (SELECT rowid FROM recall))",
                 (campaign_id, embedder.model))  # another model's vectors are never compared with this one's
    rows = conn.execute(
        "SELECT rowid, source, text FROM recall WHERE campaign_id = ? AND rowid NOT IN"
        " (SELECT record FROM recall_vec WHERE model = ?) ORDER BY rowid DESC LIMIT ?",
        (campaign_id, embedder.model, limit)).fetchall()
    batch: list[tuple[int, int, str, str]] = []  # record, piece, its whole text, what is embedded

    def flush() -> None:
        vectors = embedder.embed([item[3] for item in batch])
        conn.executemany(
            "INSERT OR REPLACE INTO recall_vec (record, piece, campaign_id, model, crc, vec) VALUES (?, ?, ?, ?, ?, ?)",
            [(record, piece, campaign_id, embedder.model, _crc(text), vector.tobytes())
             for (record, piece, text, _), vector in zip(batch, vectors)])
        batch.clear()

    for rowid, source, text in rows:  # a record goes whole into one request: never half of it stored
        lead, parts = split(source, text)
        if batch and len(batch) + len(parts) > embedder.batch:
            flush()
        batch += [(rowid, n, text, f"{lead}\n{part}" if lead else part) for n, part in enumerate(parts)]
    if batch:
        flush()
    return len(rows)


def rank(conn: sqlite3.Connection, embedder: Embedder, campaign_id: str, player_id: str, query: str,
         limit: int = POOL) -> dict[int, int]:
    """The character's records closest in meaning to `query`, best first, above MIN_SIMILARITY: the recall rowid and
    which of its pieces came closest."""
    if not query.strip():
        return {}
    wanted = list(embedder.embed([query], QUERY_TIMEOUT)[0])  # a list: a third faster in sumprod (measured)
    nearest: dict[int, tuple[float, int]] = {}
    for rowid, piece, blob in conn.execute(
            "SELECT v.record, v.piece, v.vec FROM recall_vec v JOIN recall r ON r.rowid = v.record"
            " WHERE v.campaign_id = ? AND v.model = ? AND r.player_id IN (?, '')",
            (campaign_id, embedder.model, player_id)):
        vector = array("f")
        vector.frombytes(blob)
        similarity = math.sumprod(wanted, vector)
        if similarity >= MIN_SIMILARITY and similarity > nearest.get(rowid, (0.0, 0))[0]:
            nearest[rowid] = (similarity, piece)
    best = sorted(nearest, key=lambda rowid: (-nearest[rowid][0], -rowid))[: limit * 2]
    if not best:
        return {}
    marks = ",".join("?" * len(best))
    stale = {rowid for rowid, text, crc in conn.execute(
        f"SELECT r.rowid, r.text, v.crc FROM recall r JOIN recall_vec v ON v.record = r.rowid AND v.model = ?"
        f" WHERE r.rowid IN ({marks})", (embedder.model, *best)) if _crc(text) != crc}
    if stale:  # an edited story: its old vector no longer says what it says; embedded again next turn
        conn.executemany("DELETE FROM recall_vec WHERE record = ? AND model = ?", [(r, embedder.model) for r in stale])
    return {rowid: nearest[rowid][1] for rowid in [r for r in best if r not in stale][:limit]}
