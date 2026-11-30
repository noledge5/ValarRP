"""Saved characters for reuse (decision 278): a character's sheet as the creation form would hold it.

A template is saved when a character is created, kept when it is deleted, and can be saved from a character on the
Characters page. Using one fills the creation form; nothing is created until the form is sent. Settings, not game
state: `figuren.json` in the data folder.
"""

import json
import os
import sqlite3
import tempfile
from pathlib import Path

from valar import rules

FILE = "figuren.json"
MAX_TEMPLATES = 50


def _path(data_dir: Path) -> Path:
    return Path(data_dir) / FILE


def load(data_dir: Path) -> dict[str, dict[str, list[str]]]:
    """All templates, by key (the character's id), each as form fields."""
    try:
        data = json.loads(_path(data_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        key: {name: [str(v) for v in values] for name, values in fields.items() if isinstance(values, list)}
        for key, fields in data.items()
        if isinstance(key, str) and isinstance(fields, dict)
    }


def save(data_dir: Path, key: str, fields: dict[str, list[str]]) -> None:
    """Saves or replaces a template; the oldest goes beyond MAX_TEMPLATES."""
    found = load(data_dir)
    found.pop(key, None)
    found[key] = fields
    _write(data_dir, dict(list(found.items())[-MAX_TEMPLATES:]))


def forget(data_dir: Path, key: str) -> None:
    found = load(data_dir)
    if found.pop(key, None) is not None:
        _write(data_dir, found)


def _write(data_dir: Path, data: dict) -> None:
    path = _path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".figuren-")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=1)
    os.replace(temporary, path)


def from_character(conn: sqlite3.Connection, campaign_id: str, player_id: str, kit_id: str) -> dict[str, list[str]]:
    """A template from a character in the save, for characters made before templates were kept. Attributes and skills
    are as they are now (they may have grown past what a new sheet allows: the form says so); the strongest skills
    become the main ones. The starting kit is not stored, so the first one is proposed."""
    player = conn.execute(
        "SELECT name, keepsake, background, family FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
    ).fetchone()
    attributes = dict(conn.execute(
        "SELECT attribute_id, value FROM player_attribute WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
    ).fetchall())
    skills = [row[0] for row in conn.execute(
        "SELECT skill_id FROM player_skill WHERE campaign_id = ? AND player_id = ? ORDER BY value DESC, skill_id",
        (campaign_id, player_id),
    ) if row[0] in rules.SKILLS]
    formulas = [row[0] for row in conn.execute(
        "SELECT formula_id FROM player_formula WHERE campaign_id = ? AND player_id = ? ORDER BY learned_at LIMIT 1",
        (campaign_id, player_id),
    )]
    fields = {f"attr_{a}": [str(v)] for a, v in attributes.items() if a in rules.ATTRIBUTES}
    return fields | {
        "name": [player["name"]],
        "haupt": skills[:rules.MAIN_SKILLS],
        "neben": skills[rules.MAIN_SKILLS:rules.MAIN_SKILLS + rules.SIDE_SKILLS],
        "ausruestung": [kit_id],
        "gegenstand": [player["keepsake"] or ""],
        "hintergrund": [player["background"] or ""],
        "formel": formulas,
        "familie": [player["family"] or ""],
    }
