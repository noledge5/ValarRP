"""Daily backups of the save (decision 263): one copy per calendar day beside the save, the newest KEEP kept.

SQLite's own backup copies a consistent state even while the game writes. A restore puts a copy back in place of the
save; the current save is first kept as a copy of its own.
"""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

BACKUP_DIR = "backups"
KEEP = 14


def folder(db_path: Path) -> Path:
    return db_path.parent / BACKUP_DIR


def daily(db_path: Path, now: datetime) -> Path | None:
    """Copies the save once per day; returns the new copy, or None when today's exists or there is no save."""
    db_path = Path(db_path)
    if not db_path.exists():
        return None
    target = folder(db_path) / f"{db_path.stem}-{now:%Y-%m-%d}.db"
    if target.exists():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(partial)) as copy:
        source.backup(copy)
    partial.replace(target)
    for old in copies(db_path)[KEEP:]:
        old.unlink()
    return target


def copies(db_path: Path) -> list[Path]:
    """The backups of a save, newest first."""
    return sorted(folder(Path(db_path)).glob(f"{Path(db_path).stem}-*.db"), reverse=True)


def aside(db_path: Path, label: str, now: datetime) -> Path:
    """A copy of the save outside the daily rotation, before something that cannot be taken back (decision 278)."""
    db_path = Path(db_path)
    target = folder(db_path) / f"{label}-{db_path.stem}-{now:%Y-%m-%d-%H%M%S}.db"
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(target)) as out:
        source.backup(out)
    return target


def restore(copy: Path, db_path: Path, now: datetime) -> Path:
    """Puts a backup back as the save. The save it replaces is kept as `replaced-<stem>-<time>.db`."""
    db_path = Path(db_path)
    kept = folder(db_path) / f"replaced-{db_path.stem}-{now:%Y-%m-%d-%H%M%S}.db"  # outside the daily rotation
    kept.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(kept)) as out:
            source.backup(out)
    with closing(sqlite3.connect(copy)) as source, closing(sqlite3.connect(db_path)) as target:
        source.backup(target)
    return kept


def main(argv: list[str] | None = None) -> None:
    """`python -m valar.backup <data dir>` lists the backups; with `--restore <file>` puts one back (server stopped)."""
    import argparse

    parser = argparse.ArgumentParser(prog="python -m valar.backup")
    parser.add_argument("daten", type=Path, help="the data directory with spiel.db")
    parser.add_argument("--restore", type=Path, help="a backup file to put back")
    args = parser.parse_args(argv)
    save = args.daten / "spiel.db"
    if args.restore:
        kept = restore(args.restore, save, datetime.now())
        print(f"Restored {args.restore.name}; the replaced save is kept as {kept.name}.")
        return
    for copy in copies(save):
        print(copy.name)


if __name__ == "__main__":
    main()
