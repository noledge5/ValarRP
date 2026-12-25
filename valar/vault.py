"""The vault (decision 291): the world as Obsidian notes, tended by the author between sessions.

    vault/
      README.md                       how it works (written by the game)
      _Problems.md                    edits the game could not take, while there are any
      World/World.md                  the world text of the storyteller's prompt
      World/Places/<Name>.md          the written places        (editable)
      World/People/<Name>.md          the written cast          (editable)
      World/Circles/<Name>.md         the Circles               (editable)
      World/Wiki/...                  the wiki pages, as they are (editable)
      Games/<Character>/People/       people met in play        (editable; a new note is a new person)
      Games/<Character>/Places/       places grown in play      (editable; a new note with "near" is a new place)
      Games/<Character>/Lore.md       lore, one line each       (editable; delete a line to forget it)
      Games/<Character>/Bonds.md      who thinks what of the character (written by the game)
      Games/<Character>/Journal.md    the day summaries          (written by the game)
      Secrets/...                     thread truths, people's secrets, the character's own story; tagged spoiler

The written world lives in the vault from the first start: the repo's content seeds it, and a note the author has not
touched follows the repo when the repo changes it. The game reads the vault (World and Secrets) whenever it changes
and lays it over the written content (`Vault.content`): names, descriptions, wishes and fears, titles, Circles and
homes, thread truths and traces, the world text and the wiki. Ids, the map, routes and the timetable stay in the repo.

Play feeds the vault after every turn (`Vault.sync`), and the author's edits come back at the start of the next one:
an edit to a note the game wrote is noticed by its checksum (`vault-index.json` beside the save). Every edit goes
through the code like a proposal of the model: a new place must hang off a written place, a new person needs a known
template; what cannot be taken stays in the note, unchanged, and is listed in `_Problems.md`. Secrets never link to
other notes, so no backlink or graph shows them; the author can exclude the folder in Obsidian.
"""

import hashlib
import json
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from valar import apply, places, turns
from valar.content import Content, ThreadDef
from valar.models import IntroduceNpc, OpenPlace
from valar.setting import other_name, written_names
from valar.wiki import Wiki, WikiError, load as load_wiki

FOLDER = "vault"
LOOK_EVERY = 1.0  # seconds between two looks at the notes of the written world
INDEX = "vault-index.json"
MARK = "%% The game writes below this line; edits below it are replaced. %%"
SPOILER = {"spoiler": True, "tags": ["spoiler"], "cssclasses": ["spoiler"]}
UNSAFE = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]')
LINK = re.compile(r"^\s*\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]\s*$")
LORE_LINE = re.compile(r"^\s*[-*]\s+(?:\*\*(?P<about>[^*]+)\*\*\s*:\s*)?(?P<text>.*?)\s*(?:%%\s*(?P<id>\d+)\s*%%)?\s*$")
ATTITUDES = {-2: "hostile", -1: "cool", 0: "neutral", 1: "friendly", 2: "close"}

README = """# Sturmfels: the vault

The world of the game as notes. The game writes them and reads your edits back at the start of your next turn.

- **World/**: the written world. Edit a place, a person or a Circle: the name is the file name, the description is
  the text, the rest are properties. Ids stay as they are. The wiki pages are under World/Wiki.
- **Games/<character>/**: what grows in play. Edit people and places the same way. A new note under People is a new
  person (property `template`: student, older-student, teacher, castle-staff or villager); a new note under Places is
  a new place (property `near`: a link to the written place it lies off). Lore.md holds one line per truth: change a
  line, delete it, or add one as `- **Subject**: one sentence`. Bonds.md and Journal.md are written by the game.
- Text below the line "The game writes below this line" is the game's; your edits there are replaced.
- **Secrets/**: thread truths, people's secrets and your character's own story. They are tagged `spoiler` and link to
  nothing. To keep them out of sight: Settings, Files and links, Excluded files, add `Secrets`.
- **_Problems.md** appears when an edit could not be taken, and says why. Your note stays as you wrote it.

Reach the vault from any device in your Tailscale network over WebDAV: `http://<synology>:8000/vault/`, no user name
and no password. In Obsidian: the community plugin Remotely Save, service WebDAV, that address.
"""


def note(meta: dict, body: str, generated: str = "") -> str:
    head = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=1000).strip() if meta else ""
    text = (f"---\n{head}\n---\n" if head else "") + body.strip() + "\n"
    return text + (f"\n{MARK}\n{generated.strip()}\n" if generated.strip() else "")


def parse(text: str) -> tuple[dict, str]:
    """Properties and the author's text of a note (the game's part below MARK cut off)."""
    meta: dict = {}
    text = text.replace("\r\n", "\n")
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            loaded = yaml.safe_load(text[4:end]) or {}
            if not isinstance(loaded, dict):
                raise ValueError("the properties are not a list of names and values")
            meta = loaded
            text = text[end + 4:].lstrip("-").lstrip("\n")
    return meta, text.split(MARK, 1)[0].strip()


def file_name(name: str) -> str:
    return (UNSAFE.sub("", name).strip(" .") or "unnamed")[:80]


def link(name: str | None) -> str | None:
    return f"[[{name}]]" if name else None


def unlink(value) -> str | None:
    """"[[Ironwind Common Room]]" or "Ironwind Common Room" -> the name; None for nothing."""
    if value is None or value == "":
        return None
    if isinstance(value, list):
        value = value[0] if value else None
        if value is None:
            return None
    value = str(value)
    found = LINK.match(value)
    return (found.group(1) if found else value).strip()


def _both_names(names: dict[str, str]) -> dict[str, str]:
    """Name (lower case) -> id with the names in the other language too: older notes link to them (339)."""
    written, ids = written_names(), set(names.values())
    other = {name.casefold(): key for key in written if key in ids for name in written[key]}
    return other | names


def digest(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode()).hexdigest()[:16]


def _one_line(value) -> str:
    return " ".join(str(value or "").split())


def _sections(body: str) -> dict[str, str]:
    """"## Truth ..." sections of a thread note, by lower-case heading."""
    out: dict[str, str] = {}
    current = None
    for line in body.splitlines():
        heading = re.match(r"^#{1,6}\s+(.*)$", line)
        if heading:
            current = heading.group(1).strip().lower()
            out[current] = ""
        elif current is not None:
            out[current] += line + "\n"
    return {key: value.strip() for key, value in out.items()}


def _items(text: str) -> tuple[str, ...]:
    return tuple(_one_line(re.sub(r"^\s*[-*]\s+", "", line)) for line in text.splitlines() if line.strip())


@dataclass
class Problems:
    lines: dict[str, str] = field(default_factory=dict)

    def add(self, path: str, why: str) -> None:
        self.lines[path] = why


class Vault:
    def __init__(self, data_dir: str | Path, base: Content, wiki_root: Path | None, world: str) -> None:
        self.data_dir = Path(data_dir)
        self.root = self.data_dir / FOLDER
        self.base = base
        self.wiki_root = wiki_root
        self.world_seed = world
        self.lock = threading.RLock()
        self.index: dict[str, dict] = self._load_index()
        self.world_problems = Problems()
        self.game_problems: dict[str, Problems] = {}
        self._world_key: tuple | None = None
        self._world: tuple[Content, str, Wiki | None] | None = None
        self._looked = 0.0
        self.seed()

    # --- the index: what the game last wrote ---

    def _load_index(self) -> dict:
        try:
            return json.loads((self.data_dir / INDEX).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_index(self) -> None:
        path = self.data_dir / INDEX
        part = path.with_suffix(".part")
        part.write_text(json.dumps(self.index, ensure_ascii=False, indent=0), encoding="utf-8")
        part.replace(path)

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def _write(self, path: Path, text: str, seed: str | None = None) -> None:
        """Writes a note the game owns now; skips it when the text is the same."""
        rel = self._rel(path)
        if not (path.exists() and path.read_text(encoding="utf-8").replace("\r\n", "\n") == text):
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(path.name + ".part")
            part.write_text(text, encoding="utf-8", newline="\n")
            part.replace(path)
        entry = {"hash": digest(text)}
        if seed is not None:
            entry["seed"] = seed
        self.index[rel] = entry

    def _edited(self, path: Path) -> bool:
        """The author changed the note since the game last wrote it (or it is new to the game)."""
        entry = self.index.get(self._rel(path))
        return entry is None or digest(path.read_text(encoding="utf-8")) != entry.get("hash")

    def _notes(self, folder: Path) -> dict[str, tuple[Path, dict, str]]:
        """Notes of a folder by their id property; notes without an id under the key "new:<file>"."""
        found: dict[str, tuple[Path, dict, str]] = {}
        if not folder.is_dir():
            return found
        for path in sorted(folder.glob("*.md")):
            try:
                meta, body = parse(path.read_text(encoding="utf-8"))
            except (ValueError, yaml.YAMLError) as error:
                found[f"bad:{path.name}"] = (path, {"_error": str(error)}, "")
                continue
            key = str(meta.get("id") or "").strip() or f"new:{path.name}"
            found.setdefault(key, (path, meta, body))
        return found

    # --- the written world ---

    def _world_notes(self, content: Content) -> list[tuple[Path, str, str, str]]:
        """Every note of the written world as the repo has it: (folder, id, file name, text)."""
        out = []
        names = {key: place.name for key, place in content.locations.items()}
        circles = {key: circle.name for key, circle in content.circles.items()}
        for key, place in content.locations.items():
            if place.grown:
                continue
            meta = {"type": "place", "id": key}
            if place.parent_id:
                meta["inside"] = link(names.get(place.parent_id))
            out.append((self.root / "World" / "Places", key, file_name(place.name), note(meta, place.description)))
        for member in content.cast:
            meta = {"type": "person", "id": member.npc_id, "role": member.role, "title": member.title,
                    "pronouns": member.pronouns, "circle": link(circles.get(member.circle)),
                    "home": link(names.get(member.home)), "wants": member.wants, "fears": member.fears}
            out.append((self.root / "World" / "People", member.npc_id, file_name(member.name),
                        note({k: v for k, v in meta.items() if v not in (None, "")}, member.description)))
            if member.secret:
                out.append((self.root / "Secrets" / "People", member.npc_id, file_name(member.name),
                            note({"type": "secret", "id": member.npc_id, **SPOILER}, member.secret)))
        for key, circle in content.circles.items():
            meta = {"type": "circle", "id": key, "effect": circle.effect, "common_room": link(names.get(circle.common_room)),
                    "colours": circle.colours}
            out.append((self.root / "World" / "Circles", key, file_name(circle.name),
                        note({k: v for k, v in meta.items() if v}, circle.reputation or circle.name)))
        cast = {member.npc_id: member.name for member in content.cast}
        for key, thread in content.threads.items():
            out.append((self.root / "Secrets" / "Threads", key, file_name(key), thread_note(key, thread, names, cast)))
        return out

    def seed(self) -> None:
        """Writes the written world into the vault: missing notes, and notes the author has not touched whose repo
        version changed. A note the author edited stays as it is."""
        with self.lock:
            self.root.mkdir(parents=True, exist_ok=True)
            readme = self.root / "README.md"
            if not readme.exists() or not self._edited(readme):
                self._write(readme, README)
            world = self.root / "World" / "World.md"
            self._seed_one(world, note({"type": "world"}, self.world_seed))
            present: dict[Path, dict[str, Path]] = {}
            for folder, key, stem, text in self._world_notes(self.base):
                if folder not in present:
                    present[folder] = {k: v[0] for k, v in self._notes(folder).items()}
                self._seed_one(self._renamed(key, present[folder].get(key), stem) or folder / f"{stem}.md", text)
            if self.wiki_root is not None and self.wiki_root.is_dir():
                for source in sorted(self.wiki_root.rglob("*.md")):
                    rel = source.relative_to(self.wiki_root)
                    self._seed_one(self.root / "World" / "Wiki" / rel, source.read_text(encoding="utf-8"))
            self._save_index()

    def _renamed(self, key: str, path: Path | None, stem: str) -> Path | None:
        """A place's or person's note under the name of the game's language, when it still has the other language's written name
        (decision 339). A name the author gave stays."""
        if path is None or path.stem == stem or path.parent.name not in ("Places", "People") or key not in written_names():
            return path
        new = path.with_name(f"{stem}.md")
        if path.stem not in map(file_name, written_names()[key]) or new.exists():
            return path
        path.replace(new)
        entry = self.index.pop(self._rel(path), None)
        if entry is not None:
            self.index[self._rel(new)] = entry
        return new

    def _seed_one(self, path: Path, text: str) -> None:
        seed = digest(text)
        rel = self._rel(path)
        if not path.exists():
            self._write(path, text, seed)
        elif self.index.get(rel, {}).get("seed") != seed and not self._edited(path):
            self._write(path, text, seed)  # untouched by the author: follows the repo

    def _signature(self) -> tuple:
        out = []
        for folder in (self.root / "World", self.root / "Secrets" / "Threads", self.root / "Secrets" / "People"):
            if folder.is_dir():
                out += [(str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in folder.rglob("*.md")]
        return tuple(sorted(out))

    def world(self) -> tuple[Content, str, Wiki | None]:
        """The written content with the author's edits, the world text and the wiki; rebuilt when a note changed.
        The notes are looked at once a second at most: a page reads the content many times."""
        with self.lock:
            now = time.monotonic()
            if self._world is not None and now - self._looked < LOOK_EVERY:
                return self._world
            self._looked = now
            key = self._signature()
            if self._world is not None and key == self._world_key:
                return self._world
            problems = Problems()
            content = self._overlay(problems)
            world_text = self.world_seed
            world_note = self.root / "World" / "World.md"
            if world_note.exists():
                try:
                    world_text = parse(world_note.read_text(encoding="utf-8"))[1] or self.world_seed
                except (ValueError, yaml.YAMLError) as error:
                    problems.add("World/World.md", f"cannot be read ({error})")
            wiki = None
            wiki_dir = self.root / "World" / "Wiki"
            if wiki_dir.is_dir():
                try:
                    wiki = load_wiki(wiki_dir)
                except WikiError as error:
                    problems.add("World/Wiki", f"the wiki pages have errors, the written ones count: {error}"[:600])
            self.world_problems = problems
            self._write_problems()
            self._save_index()
            self._world, self._world_key = (content, world_text, wiki), self._signature()
            return self._world

    def _overlay(self, problems: Problems) -> Content:
        base = self.base
        places_ = self._notes(self.root / "World" / "Places")
        locations = dict(base.locations)
        for key, (path, meta, body) in places_.items():
            if key not in locations or locations[key].grown:
                if not key.startswith("new:"):
                    problems.add(self._rel(path), f"no written place has the id {key!r}; new places grow in a game")
                continue
            name = base.locations[key].name if other_name(key, path.stem) == base.locations[key].name else path.stem
            update = {"name": name, "description": _one_line(body) or locations[key].description}
            locations[key] = locations[key].model_copy(update=update)
        names = _both_names({place.name.casefold(): key for key, place in locations.items()} | {k: k for k in locations})

        def place_id(value) -> str | None:
            name = unlink(value)
            return None if name is None else names.get(name.casefold(), names.get(name))

        circles = dict(base.circles)
        for key, (path, meta, body) in self._notes(self.root / "World" / "Circles").items():
            if key not in circles:
                continue
            room = place_id(meta.get("common_room")) or circles[key].common_room
            circles[key] = circles[key].model_copy(update={
                "name": path.stem, "effect": _one_line(meta.get("effect")) or circles[key].effect, "common_room": room,
                "colours": _one_line(meta.get("colours")), "reputation": body.strip()})
        circle_names = {circle.name.casefold(): key for key, circle in circles.items()} | {k: k for k in circles}
        people = self._notes(self.root / "World" / "People")
        secrets = self._notes(self.root / "Secrets" / "People")
        cast = []
        for member in base.cast:
            update: dict = {}
            found = people.get(member.npc_id)
            if found:
                path, meta, body = found
                circle_name = unlink(meta.get("circle"))
                update = {
                    "name": member.name if other_name(member.npc_id, path.stem) == member.name else path.stem,
                    "description": _one_line(body)[:300] or member.description,
                    "title": _one_line(meta.get("title")), "wants": _one_line(meta.get("wants")),
                    "fears": _one_line(meta.get("fears")),
                    "pronouns": meta.get("pronouns") if meta.get("pronouns") in ("she", "he", "they") else member.pronouns,
                    "circle": circle_names.get(circle_name.casefold()) if circle_name else None,
                    "home": place_id(meta.get("home")) or member.home,
                }
                if len(_one_line(body)) > 300:
                    problems.add(self._rel(path), "the description is cut at 300 characters")
                if meta.get("role") in ("teacher", "student", "staff", "townsfolk"):
                    update["role"] = meta["role"]
            secret = secrets.get(member.npc_id)
            if secret:
                update["secret"] = _one_line(secret[2])[:200]
            cast.append(member.model_copy(update=update) if update else member)
        for key, (path, meta, body) in people.items():
            if key.startswith("new:"):
                problems.add(self._rel(path), "a new person is met in a game: write the note under Games/<character>/People")
        cast_names = _both_names({member.name.casefold(): member.npc_id for member in cast} | {m.npc_id: m.npc_id for m in cast})
        threads = dict(base.threads)
        for key, (path, meta, body) in self._notes(self.root / "Secrets" / "Threads").items():
            if key not in threads:
                continue
            try:
                threads[key] = read_thread(meta, body, threads[key], place_id, cast_names)
            except ValueError as error:
                problems.add(self._rel(path), str(error))
        content = base.model_copy(update={"locations": locations, "circles": circles, "cast": tuple(cast),
                                          "threads": threads})
        try:  # the whole content must still hold together (homes, common rooms, thread places)
            Content.model_validate(content.model_dump())
        except ValueError as error:
            problems.add("World", f"the edits do not fit together, the written world counts: {error}"[:600])
            return base
        return content

    # --- a game ---

    def sync(self, conn: sqlite3.Connection, campaign_id: str, content: Content) -> None:
        """Takes the author's edits of this game's notes, then writes the notes from the save. Never raises: what
        fails is listed in _Problems.md."""
        with self.lock:
            problems = Problems()
            try:
                self._sync_cast(conn, campaign_id, content)
                folder = self._game_folder(conn, campaign_id)
                if folder is None:
                    return
                self._read_back(conn, campaign_id, content, folder, problems)
                self._export(conn, campaign_id, places.grown(conn, campaign_id, content), folder, problems)
            except Exception as error:  # the vault never stops a turn
                problems.add(f"Games/{campaign_id}", f"{type(error).__name__}: {error}"[:400])
            finally:
                self.game_problems[campaign_id] = problems
                self._write_problems()
                self._save_index()

    def _game_folder(self, conn: sqlite3.Connection, campaign_id: str) -> Path | None:
        row = conn.execute("SELECT name FROM player WHERE campaign_id = ? ORDER BY rowid LIMIT 1", (campaign_id,)).fetchone()
        return None if row is None else self.root / "Games" / file_name(row[0])

    def _sync_cast(self, conn: sqlite3.Connection, campaign_id: str, content: Content) -> None:
        """The author's edits of the written cast reach the people of this game."""
        rows = {row["npc_id"]: row for row in conn.execute(
            "SELECT npc_id, name, description, wants, fears, secret FROM npc WHERE campaign_id = ?", (campaign_id,))}
        changes = []
        for member in content.cast:
            row = rows.get(member.npc_id)
            if row is None:
                continue
            wanted = (member.name, member.description, member.wants, member.fears, member.secret or row["secret"])
            if wanted != (row["name"], row["description"], row["wants"], row["fears"], row["secret"]):
                changes.append((member.npc_id, *wanted))
        if changes:
            apply.vault_cast(conn, campaign_id, changes)

    def _read_back(self, conn, campaign_id, content, folder: Path, problems: Problems) -> None:
        grown = places.grown(conn, campaign_id, content)
        written = {place.name.casefold(): key for key, place in grown.locations.items() if not place.grown}
        written |= {key: key for key, place in grown.locations.items() if not place.grown}
        written = _both_names(written)
        player = conn.execute("SELECT player_id FROM player WHERE campaign_id = ? ORDER BY rowid LIMIT 1",
                              (campaign_id,)).fetchone()[0]
        # people met
        rows = {row["npc_id"]: row for row in conn.execute("SELECT * FROM npc WHERE campaign_id = ?", (campaign_id,))}
        cast = {member.npc_id for member in content.cast}
        circles = {c.name.casefold(): key for key, c in content.circles.items()} | {k: k for k in content.circles}
        for key, (path, meta, body) in self._notes(folder / "People").items():
            rel = self._rel(path)
            if key.startswith("bad:"):
                problems.add(rel, f"cannot be read: {meta.get('_error')}")
                continue
            if not self._edited(path):
                continue
            if key.startswith("new:"):
                template = _one_line(meta.get("template")) or "student"
                circle_name = unlink(meta.get("circle"))
                action = IntroduceNpc(template_id=template, name=path.stem[:60], description=_one_line(body)[:300] or path.stem,
                                      wants=_one_line(meta.get("wants"))[:200], fears=_one_line(meta.get("fears"))[:200],
                                      circle=circle_name)
                result = self._turn(conn, campaign_id, player, f"vault-{digest(rel)}", action, content)
                if result.status != "accepted":
                    problems.add(rel, f"not a new person: {result.message}")
                    continue
                npc_id = next(e.npc_id for e in result.effects if e.type == "create_npc")
                home = written.get((unlink(meta.get("home")) or "").casefold())
                if home:
                    apply.vault_npc(conn, campaign_id, npc_id, home=home, location_id=home)
                path.unlink()  # written again below under its id
                continue
            row = rows.get(key)
            if row is None or key in cast:
                problems.add(rel, f"no person met in this game has the id {key!r}")
                continue
            circle_name = unlink(meta.get("circle"))
            home = unlink(meta.get("home"))
            fields = {"name": path.stem[:60], "description": _one_line(body)[:300] or row["description"],
                      "wants": _one_line(meta.get("wants"))[:200], "fears": _one_line(meta.get("fears"))[:200]}
            if meta.get("role") in ("teacher", "student", "staff", "townsfolk", None):
                fields["role"] = meta.get("role")
            if circle_name is not None and circle_name.casefold() in circles:
                fields["circle"] = circles[circle_name.casefold()]
            elif circle_name is None:
                fields["circle"] = None
            if home is not None:
                if home.casefold() in written:
                    fields["home"] = written[home.casefold()]
                else:
                    problems.add(rel, f"home {home!r} is no written place")
            apply.vault_npc(conn, campaign_id, key, **fields)
        # places grown
        grown_rows = {row["location_id"]: row for row in conn.execute(
            "SELECT * FROM grown_place WHERE campaign_id = ?", (campaign_id,))}
        for key, (path, meta, body) in self._notes(folder / "Places").items():
            rel = self._rel(path)
            if key.startswith("bad:"):
                problems.add(rel, f"cannot be read: {meta.get('_error')}")
                continue
            if not self._edited(path):
                continue
            if key.startswith("new:"):
                near = (unlink(meta.get("near")) or "").casefold()
                if near not in written:
                    problems.add(rel, "a new place needs \"near\": a link to the written place it lies off")
                    continue
                action = OpenPlace(name=path.stem[:60], description=(_one_line(body) or path.stem)[:200], near=written[near])
                result = self._turn(conn, campaign_id, player, f"vault-{digest(rel)}", action, content)
                if result.status != "accepted":
                    problems.add(rel, f"not a new place: {result.message}")
                    continue
                path.unlink()
                continue
            if key not in grown_rows:
                problems.add(rel, f"no place grown in this game has the id {key!r}")
                continue
            taken = {place.name.casefold() for k, place in grown.locations.items() if k != key}
            name = path.stem[:60]
            if name.casefold() in taken:
                problems.add(rel, f"another place is called {name!r} already")
                continue
            apply.vault_place(conn, campaign_id, key, name, (_one_line(body) or grown_rows[key]["description"])[:200])
        # lore
        lore_path = folder / "Lore.md"
        if lore_path.exists() and self._edited(lore_path):
            body = parse(lore_path.read_text(encoding="utf-8"))[1]
            keep: dict[int, tuple[str, str]] = {}
            new: list[tuple[str, str]] = []
            for line in body.splitlines():
                found = LORE_LINE.match(line)
                if not found or not found.group("text"):
                    continue
                about = _one_line(found.group("about") or "the world")[:80]
                text = _one_line(found.group("text"))[:200]
                if found.group("id"):
                    keep[int(found.group("id"))] = (about, text)
                else:
                    new.append((about, text))
            apply.vault_lore(conn, campaign_id, keep, new)
        # secrets of people met, and the character's own story
        secret_folder = self.root / "Secrets" / "Games" / folder.name
        for key, (path, meta, body) in self._notes(secret_folder / "People").items():
            if key in rows and key not in cast and self._edited(path):
                apply.vault_npc(conn, campaign_id, key, secret=_one_line(body)[:200])
        own = secret_folder / "Own story.md"
        if own.exists() and self._edited(own):
            row = conn.execute("SELECT data FROM own_thread WHERE campaign_id = ? AND player_id = ?",
                               (campaign_id, player)).fetchone()
            if row is not None and row["data"]:
                try:
                    meta, body = parse(own.read_text(encoding="utf-8"))
                    cast_names = _both_names(
                        {m.name.casefold(): m.npc_id for m in content.cast} | {m.npc_id: m.npc_id for m in content.cast})
                    thread = read_thread(meta, body, ThreadDef.model_validate_json(row["data"]),
                                         lambda v: written.get((unlink(v) or "").casefold()), cast_names)
                    apply.vault_own_thread(conn, campaign_id, player, thread.model_dump_json())
                except ValueError as error:
                    problems.add(self._rel(own), str(error))

    def _turn(self, conn, campaign_id, player_id, request_id, action, content):
        revision = conn.execute("SELECT revision FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()[0]
        return turns.submit_turn(conn, campaign_id=campaign_id, player_id=player_id, request_id=request_id,
                                 expected_revision=revision, action=action, content=content)

    def _export(self, conn, campaign_id, content: Content, folder: Path, problems: Problems) -> None:
        names = {key: place.name for key, place in content.locations.items()}
        circles = {key: circle.name for key, circle in content.circles.items()}
        cast = {member.npc_id for member in content.cast}
        player = conn.execute("SELECT player_id, name FROM player WHERE campaign_id = ? ORDER BY rowid LIMIT 1",
                              (campaign_id,)).fetchone()
        rows = conn.execute("SELECT * FROM npc WHERE campaign_id = ? ORDER BY name", (campaign_id,)).fetchall()
        memories: dict[str, list[str]] = {}
        for row in conn.execute("SELECT npc_id, text FROM npc_memory WHERE campaign_id = ? AND player_id = ?"
                                " ORDER BY memory_id", (campaign_id, player["player_id"])):
            memories.setdefault(row[0], []).append(row[1])
        attitudes = {row[0]: row[1] for row in conn.execute(
            "SELECT npc_id, attitude FROM npc_bond WHERE campaign_id = ? AND player_id = ?",
            (campaign_id, player["player_id"]))}
        secret_folder = self.root / "Secrets" / "Games" / folder.name
        existing = {k: v[0] for k, v in self._notes(folder / "People").items()}
        for row in rows:
            if row["npc_id"] in cast:
                continue
            meta = {"type": "person", "id": row["npc_id"], "template": row["template_id"], "role": row["role"],
                    "circle": link(circles.get(row["circle"])), "home": link(names.get(row["home"])),
                    "wants": row["wants"], "fears": row["fears"]}
            generated = [f"- Now: {link(names.get(row['location_id'])) or 'gone'}",
                         f"- Toward {player['name']}: {ATTITUDES.get(attitudes.get(row['npc_id'], 0), 'neutral')}"]
            if row["gone"]:
                generated.append(f"- {row['gone'].capitalize()}: {row['gone_why']}")
            generated += [f"- {line}" for line in memories.get(row["npc_id"], [])]
            path = existing.get(row["npc_id"]) or folder / "People" / f"{file_name(row['name'])}.md"
            self._export_one(path, note({k: v for k, v in meta.items() if v not in (None, "")}, row["description"],
                                        "\n".join(generated)), problems)
            if row["secret"]:
                self._export_one(secret_folder / "People" / f"{file_name(row['name'])}.md",
                                 note({"type": "secret", "id": row["npc_id"], **SPOILER}, row["secret"]), problems)
        existing = {k: v[0] for k, v in self._notes(folder / "Places").items()}
        for row in conn.execute("SELECT * FROM grown_place WHERE campaign_id = ? ORDER BY rowid", (campaign_id,)):
            meta = {"type": "place", "id": row["location_id"], "near": link(names.get(row["parent_id"]))}
            path = existing.get(row["location_id"]) or folder / "Places" / f"{file_name(row['name'])}.md"
            self._export_one(path, note(meta, row["description"]), problems)
        lore = [f"- **{row['about']}**: {row['text']} %%{row['lore_id']}%%" for row in conn.execute(
            "SELECT lore_id, about, text FROM lore WHERE campaign_id = ? ORDER BY about COLLATE NOCASE, lore_id",
            (campaign_id,))]
        self._export_one(folder / "Lore.md", note({"type": "lore"}, "\n".join(lore)), problems)
        bonds = []
        for row in rows:
            if row["npc_id"] in memories or row["npc_id"] in attitudes:
                bonds.append(f"## {link(row['name'])}\n" + f"{ATTITUDES.get(attitudes.get(row['npc_id'], 0))}\n"
                             + "".join(f"- {line}\n" for line in memories.get(row["npc_id"], [])))
        self._write(folder / "Bonds.md", note({"type": "bonds"}, "", "\n".join(bonds) or "Nobody yet."))
        days = [f"## Day {row['day']}\n{row['text']}" + (f"\n\n{row['lasting']}" if row["lasting"] else "")
                for row in conn.execute("SELECT day, text, lasting FROM day_summary WHERE campaign_id = ? AND player_id = ?"
                                        " ORDER BY upto", (campaign_id, player["player_id"]))]
        self._write(folder / "Journal.md", note({"type": "journal"}, "", "\n\n".join(days) or "No day has ended yet."))
        own = conn.execute("SELECT data FROM own_thread WHERE campaign_id = ? AND player_id = ?",
                           (campaign_id, player["player_id"])).fetchone()
        if own is not None and own["data"]:
            thread = ThreadDef.model_validate_json(own["data"])
            cast_names = {member.npc_id: member.name for member in content.cast}
            self._export_one(secret_folder / "Own story.md", thread_note("own", thread, names, cast_names), problems)

    def _export_one(self, path: Path, text: str, problems: Problems) -> None:
        """Writes a note of the game from the save, unless the author's edit of it could not be taken: then it stays
        as the author wrote it, and _Problems.md says why."""
        if self._rel(path) in problems.lines and path.exists():
            return
        self._write(path, text)

    def _write_problems(self) -> None:
        lines = dict(self.world_problems.lines)
        for problems in self.game_problems.values():
            lines |= problems.lines
        path = self.root / "_Problems.md"
        if not lines:
            if path.exists():
                path.unlink()
                self.index.pop("_Problems.md", None)
            return
        body = "Edits the game could not take. The notes stay as you wrote them.\n\n" + "\n".join(
            f"- [[{rel.removesuffix('.md')}]]: {why}" for rel, why in sorted(lines.items()))
        self._write(path, note({"type": "problems"}, body))


def thread_note(key: str, thread: ThreadDef, names: dict[str, str], cast: dict[str, str]) -> str:
    """A thread as a note: properties without links (a secret shows in no backlink), its parts as sections."""
    meta = {"type": "thread", "id": key, "title": thread.title, "year": thread.year,
            "places": [names.get(p, p) for p in thread.places], "people": [cast.get(p, p) for p in thread.people],
            **SPOILER}
    body = (f"## Truth\n{thread.truth}\n\n## Traces\n" + "".join(f"- {t}\n" for t in thread.traces)
            + "\n## Words\n" + "".join(f"- {w}\n" for w in thread.words) + f"\n## Stakes\n{thread.stakes}\n")
    return note(meta, body)


def read_thread(meta: dict, body: str, before: ThreadDef, place_id, cast_names: dict[str, str]) -> ThreadDef:
    parts = _sections(body)
    found_places, found_people = [], []
    for name in meta.get("places") or []:
        key = place_id(name)
        if key is None:
            raise ValueError(f"no written place is called {name!r}")
        found_places.append(key)
    for name in meta.get("people") or []:
        key = cast_names.get(str(unlink(name) or "").casefold(), cast_names.get(str(name)))
        if key is None:
            raise ValueError(f"nobody of the written cast is called {name!r}")
        found_people.append(key)
    try:
        return ThreadDef(
            title=_one_line(meta.get("title")) or before.title,
            truth=_one_line(parts.get("truth", "")) or before.truth,
            places=tuple(found_places), people=tuple(found_people),
            traces=_items(parts.get("traces", "")) or before.traces,
            words=_items(parts.get("words", "")),
            stakes=_one_line(parts.get("stakes", "")),
            year=int(meta.get("year") or before.year),
        )
    except Exception as error:  # pydantic: too long, too short
        raise ValueError(f"the thread does not hold: {error}"[:400]) from None
