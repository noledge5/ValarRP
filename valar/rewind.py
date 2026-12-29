"""Taking an input back (decision 275).

Before every new input the save is copied beside it; taking back puts the newest copy of that character back, so the
input and everything it changed (time, place, money, people, the story) are undone, and the text the player typed comes
back into the input field. Up to KEEP copies; taking back again goes further back. SQLite's own backup copies a
consistent state. A copy holds the whole save, so this is not a game rule but putting an earlier state back.
"""

import json
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

from valar import backup

FOLDER = "rewind"
KEEP = 20


@dataclass(frozen=True)
class Draft:
    """What the player sent, to put back into the input field: the text and the kind (action, speech, note)."""

    text: str
    kind: str


def folder(db_path: Path) -> Path:
    return backup.folder(Path(db_path)) / FOLDER


def keep(db_path: Path, player_id: str, draft: Draft) -> Path | None:
    """Copies the save before an input; returns the copy, or None without a save."""
    db_path = Path(db_path)
    if not db_path.exists():
        return None
    target = folder(db_path) / f"{time.time_ns():020d}.db"  # sorts in the order the inputs came
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(partial)) as copy:
        source.backup(copy)
    partial.replace(target)
    target.with_suffix(".json").write_text(json.dumps({"player_id": player_id, **asdict(draft)}), encoding="utf-8")
    for old in _copies(db_path)[KEEP:]:
        drop(old)
    return target


def drop(copy: Path) -> None:
    """Removes a copy that is not needed (the input changed nothing, or it was put back)."""
    copy.unlink(missing_ok=True)
    copy.with_suffix(".json").unlink(missing_ok=True)


def count(db_path: Path, player_id: str) -> int:
    """How many inputs of this character can be taken back."""
    return sum(1 for copy in _copies(db_path) if _about(copy).get("player_id") == player_id)


def last(db_path: Path, player_id: str) -> Draft | None:
    """This character's last input, as taking back would return it."""
    about = next((about for copy in _copies(db_path) if (about := _about(copy)).get("player_id") == player_id), None)
    return Draft(text=str(about.get("text", "")), kind=str(about.get("kind", "handlung"))) if about is not None else None


def take_back(db_path: Path, player_id: str) -> Draft | None:
    """Puts the save back as it was before this character's last input; returns that input, or None when there is
    nothing to take back. Call it with no other write open on the save."""
    db_path = Path(db_path)
    newer = []
    for copy in _copies(db_path):
        about = _about(copy)
        if about.get("player_id") != player_id:
            newer.append(copy)
            continue
        with closing(sqlite3.connect(copy)) as source, closing(sqlite3.connect(db_path)) as target:
            source.backup(target)
        for gone in [*newer, copy]:  # copies after this one belong to inputs that no longer happened
            drop(gone)
        return Draft(text=str(about.get("text", "")), kind=str(about.get("kind", "handlung")))
    return None


def forget(db_path: Path, player_id: str) -> None:
    """Drops the copies of a deleted character's inputs (decision 278)."""
    for copy in _copies(db_path):
        if _about(copy).get("player_id") == player_id:
            drop(copy)


def forget_all(db_path: Path) -> None:
    """Drops every copy: they belong to a save that was set aside (decision 365)."""
    for copy in _copies(db_path):
        drop(copy)


def _copies(db_path: Path) -> list[Path]:
    """The copies of this save, newest first."""
    return sorted(folder(Path(db_path)).glob("*.db"), reverse=True)


def _about(copy: Path) -> dict:
    try:
        data = json.loads(copy.with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
