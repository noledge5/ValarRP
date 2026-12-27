"""World wiki in OKF format (decisions 87 to 93).

A folder of Markdown pages (Open Knowledge Format): YAML fields on top, below them free text for the model.
The OKF fields (`type`, `title`, `description`, `tags`, `status`, `generated`, `verified` …) are open.
What the code needs stands in the block `valar` and is checked strictly. Errors prevent loading, hints do
not: OKF asks for leniency with unknown fields, unknown types and links into nothing.

Aufruf:
    python -m valar.wiki check [FOLDER]          # check, list errors and hints
    python -m valar.wiki index [FOLDER]          # write index.md of every folder anew
    python -m valar.wiki import FILE [FOLDER]    # create pages from a handover (=== path.md === per page)
    python -m valar.wiki export DB [CAMPAIGN]    # give campaign pages out as a handover (for the canon by PR)

FOLDER is the world wiki `welt/` in the repo if nothing is given.
"""

import os
import re
import sys
from collections.abc import Mapping
from functools import cache
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal, NamedTuple
from urllib.parse import unquote

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from valar import rules
from valar.content import Content, Season
from valar.models import DifficultyId, Frequency
from valar.setting import SETTING, WeatherDef

OKF_VERSION = "0.2"
# The world wiki beside the package `valar`, whatever the working directory.
DEFAULT_ROOT = SETTING.wiki_dir or Path(__file__).resolve().parents[1] / "welt"  # decision 254
RESERVED = ("index.md", "log.md")
MAX_PAGE_BYTES = 100_000
# The file name without .md is the page ID: lower case, digits, hyphens; umlauts as ae, oe, ue, ss.
PAGE_ID = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
PageId = Annotated[str, Field(pattern=PAGE_ID)]
SkillId = Annotated[str, Field(pattern=r"^SKILL-\d{3}$")]

# Types the code knows, and which fields they may have in the block `valar`. All may have `knowledge`.
TYPES: dict[str, frozenset[str]] = {
    "Region": frozenset({"parent", "climate"}),
    "Ort": frozenset({"region", "landscapes", "wealth", "ruled_by"}),
    "Landschaft": frozenset(),
    "Pflanze": frozenset({"occurs", "item", "seasons"}),
    "Tier": frozenset({"occurs", "item", "seasons"}),
    "Rohstoff": frozenset({"occurs", "item"}),
    "Gegenstand": frozenset({"item"}),
    "NPC-Typ": frozenset({"occurs", "template"}),
    "Ereignis": frozenset({"occurs"}),
    "Brauch": frozenset({"occurs"}),
    "Person": frozenset(),
    "Macht": frozenset({"region", "realm"}),
    "Wissen": frozenset(),
}
PLACE_TYPES = ("Region", "Landschaft", "Ort")
# The headings a page's text should have (decision 203); a missing one gives a hint. German pages keep theirs.
HEADINGS: dict[str, tuple[str, ...]] = {"Ort": ("Mood", "People", "Conflicts"), "NPC-Typ": ("Voice", "Wants", "Fears")}
_OTHER_HEADINGS = {"Ort": ("Stimmung", "Leute", "Konflikte"), "NPC-Typ": ("Stimme", "Will", "Fürchtet")}
STATUSES = ("draft", "stable", "deprecated")
FREQUENCIES: tuple[Frequency, ...] = ("common", "uncommon", "rare", "very_rare")

_STRICT = ConfigDict(extra="forbid", frozen=True)


class Occurrence(BaseModel):
    """Occurs in a region, a landscape or at a place, this often."""

    model_config = _STRICT

    where: PageId
    frequency: Frequency


class ItemDef(BaseModel):
    """Makes the page an item that can go into the pack (decision 90)."""

    model_config = _STRICT

    value_pennies: int = Field(ge=0)
    gather_skill: SkillId | None = None


class KnowledgeStage(BaseModel):
    """Level of knowledge by decision 64: text known only to who makes the roll."""

    model_config = _STRICT

    skill: SkillId
    difficulty: DifficultyId
    text: str = Field(min_length=1, max_length=1000)


Span = tuple[int, int]  # [from, to], both included


class NpcTemplate(BaseModel):
    """Values of an NPC template (decisions 11, 102 and 115). The code rolls within the ranges."""

    model_config = _STRICT

    attributes: dict[str, Span] = {}
    skills: dict[SkillId, Span] = {}
    money_pennies: Span = (0, 0)

    @model_validator(mode="after")
    def _check_spans(self) -> "NpcTemplate":
        for name, (low, high) in self.attributes.items():
            if not 1 <= low <= high <= 20:
                raise ValueError(f"Attribute {name}: range 1 to 20, from ≤ to")
        for name, (low, high) in self.skills.items():
            if not 0 <= low <= high <= 100:
                raise ValueError(f"Skill {name}: range 0 to 100, from ≤ to")
        low, high = self.money_pennies
        if not 0 <= low <= high:
            raise ValueError("Money: from ≤ to, not negative")
        return self


SEASONS = ("autumn", "winter", "spring", "summer")


class SeasonDef(BaseModel):
    """A season in a region (decision 362): what the land is like, and its weather table by the day's d20."""

    model_config = _STRICT

    about: str = Field(min_length=1, max_length=300)
    weather: tuple[WeatherDef, ...] = ()

    @model_validator(mode="after")
    def _check_table(self) -> "SeasonDef":
        limits = [w.up_to for w in self.weather]
        if limits and (limits != sorted(set(limits)) or limits[-1] != 20):
            raise ValueError("weather: up_to rising, the last one 20")
        return self


class RealmDef(BaseModel):
    """A power with land of its own (decision 369): where it is ruled from, by whom, and what it lives on. The borders are
    drawn from it once (tools/make_continent.py)."""

    model_config = _STRICT

    seat: str = Field(min_length=1, max_length=60)  # a page of type Ort, or the name of a town on the map
    at: tuple[int, int] | None = None  # the seat in km east and north of the ferry landing, where it has no page
    ruler: str = Field(min_length=1, max_length=80)
    age: int = Field(ge=18, le=110)
    lives_on: tuple[Annotated[str, Field(min_length=2, max_length=40)], ...] = ()
    people: Annotated[str, Field(pattern=r"^[a-z]+$")]  # how names sound there (continent.json, peoples)
    reach: float = Field(gt=0, le=3)  # how far its word carries, against the others


class GameFields(BaseModel):
    """The block `valar` of a page: everything the code relies on."""

    model_config = _STRICT

    parent: PageId | None = None
    region: PageId | None = None
    landscapes: tuple[PageId, ...] = ()
    wealth: int | None = Field(default=None, ge=1, le=5)  # wealth of a place (decision 203)
    ruled_by: PageId | None = None  # rule: the power that has the say here
    occurs: tuple[Occurrence, ...] = ()
    seasons: tuple[Season, ...] = ()  # a plant or an animal found only then; empty: all year (362)
    climate: dict[Season, SeasonDef] = {}  # of a region (362)
    item: ItemDef | None = None
    realm: RealmDef | None = None  # of a power (369)
    knowledge: tuple[KnowledgeStage, ...] = ()
    template: NpcTemplate | None = None
    # Other names under which the page turns up in text (decision 137), e.g. “Guldenbretter”.
    aliases: tuple[Annotated[str, Field(min_length=2, max_length=60)], ...] = ()


@dataclass(frozen=True)
class Page:
    page_id: str
    path: str  # relative to the wiki, with /
    type: str
    title: str
    description: str | None
    status: str
    game: GameFields
    body: str
    meta: Mapping[str, Any] = field(default_factory=dict)  # all fields, the unknown ones too


class Problem(NamedTuple):
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


@dataclass
class Report:
    pages: dict[str, Page] = field(default_factory=dict)
    errors: list[Problem] = field(default_factory=list)
    warnings: list[Problem] = field(default_factory=list)


class WikiError(ValueError):
    def __init__(self, problems: list[Problem]):
        self.problems = problems
        super().__init__("\n".join(str(p) for p in problems))


@dataclass(frozen=True)
class Surroundings:
    """What belongs to a place: its page, regions (nearest first), landscapes, what occurs there."""

    location: Page | None
    regions: tuple[Page, ...]
    landscapes: tuple[Page, ...]
    occurring: tuple[tuple[Page, Frequency], ...]


@dataclass(frozen=True)
class Wiki:
    pages: Mapping[str, Page]

    def region_chain(self, region_id: str | None) -> list[Page]:
        """The region and all regions above it. Loading rules out circles."""
        chain = []
        while region_id is not None:
            page = self.pages[region_id]
            chain.append(page)
            region_id = page.game.parent
        return chain

    def check_content(self, content: Content) -> list[Problem]:
        """The content's references to the wiki: places to a page of type Ort, `pages` to an existing page."""
        problems = [
            Problem(f"Content, page for {item_id}", f"Wiki page {page_id!r} is missing")
            for item_id, page_id in content.pages.items()
            if page_id not in self.pages
        ]
        for location in content.locations.values():
            if location.wiki is None:
                continue
            page = self.pages.get(location.wiki)
            where = f"Content, place {location.location_id}"
            if page is None:
                problems.append(Problem(where, f"Wiki page {location.wiki!r} is missing"))
            elif page.type != "Ort":
                problems.append(Problem(where, f"Wiki page {location.wiki!r} is no Ort but {page.type}"))
        return problems

    def surroundings(self, content: Content, location_id: str) -> Surroundings:
        """Pages for a place of the content. A place within another without a page of its own takes its parent's.

        If several occurrences of a page fit, the most exact counts: place, then landscape, then the nearest region.
        """
        page = None
        founded = content.locations[content.top(location_id)]
        if founded.founded:  # it has no page of its own, but it lies in a region (decision 361)
            if founded.region in self.pages:  # decision 382: by its point on the continent
                regions = tuple(self.region_chain(founded.region))
                land = tuple(self.pages[page_id] for page_id in founded.land if page_id in self.pages)
                return Surroundings(None, regions, land, self._occurring(None, land, regions))
            if founded.like not in content.locations:
                return Surroundings(None, (), (), ())
            around = self.surroundings(content, founded.like)
            land = tuple(self.pages[page_id] for page_id in founded.land if page_id in self.pages) or around.landscapes
            return Surroundings(None, around.regions, land, self._occurring(None, land, around.regions))
        current: str | None = location_id
        while current is not None and page is None:
            location = content.locations[current]
            if location.wiki is not None:
                page = self.pages[location.wiki]
            current = location.parent_id
        if page is None:
            return Surroundings(None, (), (), ())

        regions = tuple(self.region_chain(page.game.region))
        landscapes = tuple(self.pages[i] for i in page.game.landscapes)
        return Surroundings(page, regions, landscapes, self._occurring(page, landscapes, regions))

    def _occurring(self, page: Page | None, landscapes: tuple[Page, ...],
                   regions: tuple[Page, ...]) -> tuple[tuple[Page, Frequency], ...]:
        rank = ({page.page_id: 0} if page is not None else {}) | {p.page_id: 1 for p in landscapes}
        rank |= {p.page_id: 2 + depth for depth, p in enumerate(regions)}

        occurring = []
        for other in self.pages.values():
            if other.status == "deprecated":
                continue
            matches = [(rank[o.where], o.frequency) for o in other.game.occurs if o.where in rank]
            if matches:
                occurring.append((other, min(matches)[1]))
        occurring.sort(key=lambda pair: (FREQUENCIES.index(pair[1]), pair[0].title))
        return tuple(occurring)


def plain_text(text: str) -> str:
    """Markdown links as plain text: [Glasgrund](/orte/glasgrund.md) → Glasgrund."""
    return re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)


def proper_names(page: Page) -> tuple[str, ...]:
    """The names a page has to itself, without an article: "Southlands", not "the far south" (decision 382)."""
    names = (re.sub(r"^[Tt]he ", "", name) for name in (page.title, *page.game.aliases))
    return tuple(dict.fromkeys(name for name in names if name != name.lower()))


def flat_text(text: str) -> str:
    """Running text for the model: no links, the lines of a paragraph joined, paragraphs stay."""
    paragraphs = re.split(r"\n\s*\n", plain_text(text).strip())
    return "\n".join(" ".join(p.split()) for p in paragraphs if p.strip())


def linked_pages(page: Page, wiki: Wiki) -> list[str]:
    """Pages a page links to, in the order of the text; only existing ones, without itself."""
    found = []
    for target in _LINK.findall(page.body):
        page_id = PurePosixPath(target.split("#", 1)[0]).stem
        if page_id in wiki.pages and page_id != page.page_id and page_id not in found:
            found.append(page_id)
    return found


def slug(text: str) -> str:
    """Page or NPC ID from a name: “Grete Müller” → grete-mueller (decision 95)."""
    text = text.casefold()
    for umlaut, plain in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(umlaut, plain)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def with_pages(base: Wiki, pages: list[Page]) -> Wiki:
    """The wiki with further pages, e.g. the campaign pages; existing IDs stay untouched."""
    return Wiki({**{p.page_id: p for p in pages if p.page_id not in base.pages}, **base.pages})


# --- reading and checking ---


def split_frontmatter(text: str) -> tuple[str, str] | None:
    """Splits into YAML and text. None if the page does not begin with a block between `---`."""
    text = text.lstrip("﻿").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 3)
    if end == -1:
        if text.rstrip("\n").endswith("\n---"):
            return text[4 : text.rstrip("\n").rfind("\n---")], ""
        return None
    return text[4:end], text[end + 5 :]


def _parse_page(path: Path, rel: str, report: Report) -> Page | None:
    def error(message: str) -> None:
        report.errors.append(Problem(rel, message))

    if path.stat().st_size > MAX_PAGE_BYTES:
        return error(f"larger than {MAX_PAGE_BYTES // 1000} kB")
    try:
        parts = split_frontmatter(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        return error("not UTF-8")
    if parts is None:
        return error("no fields: the page must begin with --- and close the block with ---")
    try:
        meta = yaml.safe_load(parts[0])
    except yaml.YAMLError as exc:
        return error(f"Fields cannot be read: {str(exc).splitlines()[0]}")
    if not isinstance(meta, dict):
        return error("Fields must be keys and values")

    page_id = path.stem
    if not re.match(PAGE_ID, page_id):
        return error("File name only of a-z, 0-9 and hyphens (umlauts as ae, oe, ue, ss)")
    type_ = meta.get("type")
    if not isinstance(type_, str) or not type_.strip():
        return error("Field type is missing")
    for key in ("title", "description"):
        if key in meta and not isinstance(meta[key], str):
            return error(f"Field {key} must be text")
    status = meta.get("status", "stable")
    if status not in STATUSES:
        report.warnings.append(Problem(rel, f"status {status!r} unknown, counts as stable"))
        status = "stable"

    raw = meta.get("valar")
    if type_ not in TYPES:
        if raw is not None:
            return error(f"Type {type_!r} is unknown to the code, block valar not allowed")
        report.warnings.append(Problem(rel, f"Type {type_!r} unknown, counts as a general page"))
    if raw is None:
        game = GameFields()
    elif not isinstance(raw, dict):
        return error("Block valar must have keys and values")
    else:
        try:
            game = GameFields.model_validate(raw)
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(x) for x in first["loc"])
            return error(f"valar.{where}: {first['msg']} ({len(exc.errors())} errors)")
        allowed = TYPES[type_] | {"knowledge", "aliases"}
        extra = sorted(game.model_fields_set - allowed)
        if extra:
            return error(f"Type {type_} does not allow in the block valar: {', '.join(extra)}")

    return Page(
        page_id=page_id,
        path=rel,
        type=type_,
        title=meta.get("title") or page_id,
        description=meta.get("description"),
        status=status,
        game=game,
        body=parts[1].strip(),
        meta=meta,
    )


def _check_references(report: Report) -> None:
    pages = report.pages

    def need(page: Page, target: str, types: tuple[str, ...], what: str) -> None:
        other = pages.get(target)
        if other is None:
            report.errors.append(Problem(page.path, f"{what}: page {target!r} is missing"))
        elif other.type not in types:
            report.errors.append(Problem(page.path, f"{what}: {target!r} is {other.type}, expected {'/'.join(types)}"))

    for page in pages.values():
        g = page.game
        if g.parent is not None:
            need(page, g.parent, ("Region",), "valar.parent")
        if g.region is not None:
            need(page, g.region, ("Region",), "valar.region")
        for landscape in g.landscapes:
            need(page, landscape, ("Landschaft",), "valar.landscapes")
        if g.ruled_by is not None:
            need(page, g.ruled_by, ("Macht",), "valar.ruled_by")
        seen = set()
        for occurrence in g.occurs:
            need(page, occurrence.where, PLACE_TYPES, "valar.occurs")
            if occurrence.where in seen:
                report.errors.append(Problem(page.path, f"valar.occurs: {occurrence.where!r} twice"))
            seen.add(occurrence.where)
        skills = [s.skill for s in g.knowledge] + ([g.item.gather_skill] if g.item and g.item.gather_skill else [])
        if g.template is not None:
            skills += list(g.template.skills)
            for attribute in g.template.attributes:
                if attribute not in rules.ATTRIBUTES:
                    report.errors.append(Problem(page.path, f"Attribute {attribute!r} unknown"))
        for skill in skills:
            if skill not in rules.SKILLS:
                report.errors.append(Problem(page.path, f"Skill {skill!r} unknown"))

    for page in pages.values():
        seen = {page.page_id}
        parent = page.game.parent
        while parent in pages and pages[parent].type == "Region":
            if parent in seen:
                report.errors.append(Problem(page.path, "Circle in the regions above"))
                break
            seen.add(parent)
            parent = pages[parent].game.parent


_LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")


def _check_sections(report: Report) -> None:
    """Places and NPC types: fixed headings, for places wealth and rule too (decision 203). Only hints,
    so that older pages and handovers still load."""
    for page in report.pages.values():
        found = set(re.findall(r"^##\s+(.+?)\s*$", page.body, flags=re.MULTILINE))
        missing = [h for h in HEADINGS.get(page.type, ()) if h not in found]
        other = [h for h in _OTHER_HEADINGS.get(page.type, ()) if h not in found]
        if missing and _OTHER_HEADINGS.get(page.type) and not other:  # decision 305: a German game reads English pages
            missing = []
        if missing:
            report.warnings.append(Problem(page.path, "Headings missing: " + ", ".join(f"## {h}" for h in missing)))
        if page.type == "Ort":
            fields = [name for name in ("wealth", "ruled_by") if getattr(page.game, name) is None]
            if fields:
                report.warnings.append(Problem(page.path, "Fields missing: " + ", ".join(f"valar.{f}" for f in fields)))


def _check_links(root: Path, report: Report) -> None:
    """Links into nothing are allowed by OKF (knowledge not yet written); they are only reported.

    A link like `orte/sturmhagen.md` (without / and ./) counts first from the page's folder, then from the
    start of the wiki; Obsidian writes links like that with “absolute path in vault” (decision 105).
    """
    base = root.resolve()
    for page in report.pages.values():
        for target in _WIKILINK.findall(page.body):
            report.warnings.append(Problem(page.path, f"Wikilink [[{target}]]: please write it as a Markdown link"))
        for target in _LINK.findall(page.body):
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("#"):
                continue
            target = unquote(target.split("#", 1)[0])
            here = (base / page.path).parent
            if target.startswith("/"):
                candidates = [base / target.lstrip("/")]
            elif target.startswith(("./", "../")):
                candidates = [here / target]
            else:
                candidates = [here / target, base / target]
            resolved = [c.resolve() for c in candidates]
            if not all(r.is_relative_to(base) for r in resolved):
                report.warnings.append(Problem(page.path, f"Link {target} points out of the wiki"))
            elif not any(r.exists() for r in resolved):
                report.warnings.append(Problem(page.path, f"Link {target} leads nowhere"))


def _walk(root: Path, report: Report) -> tuple[list[tuple[Path, str]], dict[str, list[str]]]:
    """All Markdown files without links and hidden folders; and the subfolders of every folder."""
    files = []
    subdirs: dict[str, list[str]] = {}
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        rel_dir = Path(current).relative_to(root).as_posix()
        subdirs[rel_dir] = list(dirnames)
        for name in sorted(filenames):
            path = Path(current) / name
            rel = path.relative_to(root).as_posix()
            if not name.endswith(".md"):
                continue
            if path.is_symlink():
                report.warnings.append(Problem(rel, "link skipped"))
                continue
            files.append((path, rel))
    return files, subdirs


def scan(root: Path) -> Report:
    """Reads and checks the whole wiki. Gives pages, errors and hints."""
    report = Report()
    if not root.is_dir():
        report.errors.append(Problem(str(root), "Folder is missing"))
        return report
    files, _ = _walk(root, report)
    for path, rel in files:
        if path.name in RESERVED:
            if path.name == "log.md":
                _check_log(path, rel, report)
            continue
        page = _parse_page(path, rel, report)
        if page is None:
            continue
        if page.page_id in report.pages:
            report.errors.append(Problem(rel, f"ID {page.page_id!r} exists already in {report.pages[page.page_id].path}"))
            continue
        report.pages[page.page_id] = page
    _check_references(report)
    _check_sections(report)
    _check_links(root, report)
    for rel_dir, expected in index_texts(root, report).items():
        index = root / rel_dir / "index.md"
        rel = (PurePosixPath(rel_dir) / "index.md").as_posix()
        if not index.exists():
            report.warnings.append(Problem(rel, "fehlt (python -m valar.wiki index)"))
        elif index.read_text(encoding="utf-8") != expected:
            report.warnings.append(Problem(rel, "veraltet (python -m valar.wiki index)"))
    return report


def _check_log(path: Path, rel: str, report: Report) -> None:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## ") and not re.fullmatch(r"## \d{4}-\d{2}-\d{2}", line.strip()):
            report.warnings.append(Problem(rel, f"Heading {line.strip()!r} is no date YYYY-MM-DD"))


def load(root: Path = DEFAULT_ROOT) -> Wiki:
    """Loads the wiki. Errors raise `WikiError`; hints do not matter."""
    report = scan(root)
    if report.errors:
        raise WikiError(report.errors)
    return Wiki(report.pages)


@cache
def default_wiki() -> Wiki:
    """The world wiki, loaded once per process."""
    return load(DEFAULT_ROOT)


# --- index.md ---


def index_texts(root: Path, report: Report) -> dict[str, str]:
    """Expected content of every index.md, per folder with pages or subfolders with pages (OKF §8)."""
    by_dir: dict[str, list[Page]] = {}
    for page in report.pages.values():
        by_dir.setdefault(PurePosixPath(page.path).parent.as_posix(), []).append(page)
    dirs = set()
    for rel_dir in by_dir:
        path = PurePosixPath(rel_dir)
        dirs.add(path.as_posix())
        dirs.update(p.as_posix() for p in path.parents)
    texts = {}
    for rel_dir in sorted(dirs):
        lines = [f'---\nokf_version: "{OKF_VERSION}"\n---\n'] if rel_dir == "." else []
        lines.append(f"# {'Welt-Wiki' if rel_dir == '.' else PurePosixPath(rel_dir).name.capitalize()}\n")
        children = sorted(d for d in dirs if d != rel_dir and PurePosixPath(d).parent.as_posix() == rel_dir)
        if children:
            lines.append("## Ordner\n")
            lines += [f"* [{PurePosixPath(d).name.capitalize()}]({PurePosixPath(d).name}/)" for d in children]
            lines.append("")
        pages = sorted(by_dir.get(rel_dir, []), key=lambda p: (p.type, p.title.casefold()))
        for type_ in dict.fromkeys(p.type for p in pages):
            lines.append(f"## {type_}\n")
            for page in (p for p in pages if p.type == type_):
                entry = f"* [{page.title}]({PurePosixPath(page.path).name})"
                lines.append(entry + (f" - {page.description}" if page.description else ""))
            lines.append("")
        texts[rel_dir] = "\n".join(lines).rstrip("\n") + "\n"
    return texts


def write_indexes(root: Path) -> list[str]:
    """Writes every index.md anew that is missing or stale. Returns the changed paths."""
    report = scan(root)
    changed = []
    for rel_dir, text in index_texts(root, report).items():
        index = root / rel_dir / "index.md"
        if not index.exists() or index.read_text(encoding="utf-8") != text:
            index.write_text(text, encoding="utf-8")
            changed.append((PurePosixPath(rel_dir) / "index.md").as_posix())
    return changed


# --- Übergaben einlesen ---

_MARKER = re.compile(r"^===\s*(\S+?)\s*===\s*$", re.MULTILINE)
_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*$")


def split_handoff(text: str, root: Path) -> dict[Path, str]:
    """Takes a handover apart into files: `=== path.md ===` before every page. Checks every path strictly.

    A path may begin with `welt/`. Allowed are only folders and file names of a-z, 0-9 and
    hyphens, the ending .md and no reserved names; everything stays in the wiki folder.
    """
    text = text.replace("\r\n", "\n")
    marks = list(_MARKER.finditer(text))
    if not marks:
        raise ValueError("no page found: every page begins with a line === path.md ===")
    base = root.resolve()
    result: dict[Path, str] = {}
    for i, mark in enumerate(marks):
        name = mark.group(1).removeprefix("welt/")
        parts = name.split("/")
        if (
            not name.endswith(".md")
            or parts[-1] in RESERVED
            or not all(re.match(PAGE_ID, p) for p in [*parts[:-1], parts[-1][:-3]])
        ):
            raise ValueError(f"Path {mark.group(1)!r} not allowed")
        target = (base / name).resolve()
        if not target.is_relative_to(base) or target in result:
            raise ValueError(f"Path {mark.group(1)!r} not allowed")
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        lines = text[mark.end() : end].strip("\n").splitlines()
        while lines and (not lines[0].strip() or _FENCE.match(lines[0])):
            lines.pop(0)
        while lines and (not lines[-1].strip() or _FENCE.match(lines[-1])):
            lines.pop()
        result[target] = "\n".join(lines) + "\n"
    return result


def import_handoff(text: str, root: Path) -> list[str]:
    """Creates a handover's pages. Existing files stay untouched: nothing is written then."""
    files = split_handoff(text, root)
    existing = [p for p in files if p.exists()]
    if existing:
        names = ", ".join(p.relative_to(root.resolve()).as_posix() for p in existing)
        raise ValueError(f"exists already: {names}")
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return [p.relative_to(root.resolve()).as_posix() for p in files]


def page_text(page: Page) -> str:
    """A page as an OKF file: fields as YAML, the text below."""
    meta = {key: value for key, value in page.meta.items() if key != "valar"}
    game = page.game.model_dump(mode="json", exclude_defaults=True)
    if game:
        meta["valar"] = game
    head = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, default_flow_style=None, width=110)
    return f"---\n{head}---\n{page.body}\n"


def handoff_text(pages: list[Page], folder: str) -> str:
    """Pages as a handover (decision 98), e.g. campaign pages for the canon (decision 108).
    A line in the text that looks like the start of a page is defused, so that it does not become
    a file of its own when read."""
    def safe(text: str) -> str:
        return _MARKER.sub(lambda m: m.group(0).replace("===", "= = ="), text)

    return "\n".join(f"=== welt/{folder}/{page.page_id}.md ===\n{safe(page_text(page))}" for page in pages)


def export_campaign(db_path: Path, campaign_id: str) -> str:
    """The campaign pages of a game database as a handover; the database is only read."""
    from valar import db, resolve  # only here: both depend on the wiki themselves

    conn = db.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM campaign_page WHERE campaign_id = ? ORDER BY page_id", (campaign_id,)
        ).fetchall()
    finally:
        conn.close()
    return handoff_text([resolve.campaign_page(campaign_id, row) for row in rows], "kampagne")


# --- Kommandozeile ---


def _print_report(report: Report) -> int:
    for problem in report.errors:
        print(f"Error   {problem}")
    for problem in report.warnings:
        print(f"Hint    {problem}")
    drafts = sum(1 for p in report.pages.values() if p.status == "draft")
    print(
        f"{len(report.pages)} pages, {drafts} of them drafts; "
        f"{len(report.errors)} errors, {len(report.warnings)} hints."
    )
    return 1 if report.errors else 0


def main(argv: list[str]) -> int:
    match argv:
        case ["check"] | ["check", _]:
            return _print_report(scan(Path(argv[1]) if len(argv) > 1 else DEFAULT_ROOT))
        case ["index"] | ["index", _]:
            root = Path(argv[1]) if len(argv) > 1 else DEFAULT_ROOT
            changed = write_indexes(root)
            print("\n".join(f"written: {c}" for c in changed) or "Every index.md is current.")
            return _print_report(scan(root))
        case ["import", source] | ["import", source, _]:
            root = Path(argv[2]) if len(argv) > 2 else DEFAULT_ROOT
            try:
                written = import_handoff(Path(source).read_text(encoding="utf-8"), root)
            except ValueError as exc:
                print(f"Nothing written: {exc}")
                return 1
            print("\n".join(f"created: {w}" for w in written))
            write_indexes(root)
            return _print_report(scan(root))
        case ["export", database] | ["export", database, _]:
            campaign_id = argv[2] if len(argv) > 2 else "kampagne-1"
            text = export_campaign(Path(database), campaign_id)
            print(text or f"No campaign pages in {campaign_id}.", end="" if text else "\n")
            return 0
        case _:
            print(__doc__, file=sys.stderr)
            return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
