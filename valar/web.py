"""Web page (step 3, decisions 2, 3, 167 to 169, 171 to 177, 184 to 191 and 205 to 209).

A small WSGI server from the standard library. Pages come finished from the server and work as forms
without JavaScript too. The game's own script `static/app.js` makes a chat of them: it sends the same
forms to `/spiel/ID/zug` and puts in the parts the server builds for it (decision 186). Only
the server checks rules. Runs in a Docker container on the Synology, in the home network and over Tailscale (decision 183).

    python -m valar.web --daten daten --hosts synology,synology.tail1234.ts.net

The page only translates input and shows results; turns run through the same session as the command line
(`cli.Session`), with a game master if `modelle.toml` lies in the data folder. Every form has a
request_id of its own: sent twice, it acts only once (decision 3).

Protection (decision 174): only known host names (against DNS rebinding), POST only from the same origin (against
foreign pages in the same browser), strict security headers, scripts only from this server, every text escaped,
forms of 64 KB at most.

Log (decision 200): model calls, reports on a turn (`/spiel/ID/melden`) and errors from the browser
(`/fehler`) lie in `protokoll.db`, not in the save. The export under “Settings” gives everything since the last one.
"""

import argparse
import html
import io
import json
import math
import os
import queue
import random
import re
import sqlite3
import sys
import threading
import time
import traceback
import urllib.request
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from socketserver import ThreadingMixIn
from types import SimpleNamespace
from urllib.parse import parse_qs, quote, urlsplit
from wsgiref.simple_server import WSGIServer, make_server

from pydantic import ValidationError

from valar import apply, atlas, backup, character, cli, db, drift, drift_web, engine, engine_web, gm, insight, insight_web, journal, keys, llm, own_picture, pictures, places, queries, rewind, rules, scene, sheet, sky, speech, templates, ties, ties_web, turn_pipeline, vault, webview
from valar.content import CONTENT, Content
from valar.icons import icon
from valar.setting import SETTING
from valar.turns import RequestIdConflict
from valar.ui import u
from valar.wiki import Wiki, default_wiki

DB_FILE = "spiel.db"
SETTINGS_FILE = "modelle.toml"
MAX_BODY = 64 * 1024
MAX_FIELDS = 100
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
REQUEST_ID = re.compile(r"^web-[0-9a-f]{32}$")
PICTURE_KEY = re.compile(r"[a-z0-9_\-]{1,60}")  # a file name in DATEN/bilder
NOTICES = {
    "schluessel": "Key saved.",
    "geloescht": "Key deleted.",
    "budget": "Budget saved.",
    "geprueft": "Provider checked.",
    "kette": "Rotation saved.",
    "lokal_weg": "Model at home removed.",
    "figur_geloescht": "The character is deleted. Its sheet stays under Saved characters; a copy of the save is in backups.",
    "vorlage": "Saved: the sheet is under Saved characters on the creation page.",
    "vergessen": "The saved character is forgotten.",
    "modelle": "Model lists loaded.",
}
REPO_URL = "https://github.com/noledge5/ValarRP"
PLAY_NOTICES = {
    "gemeldet": "Thanks, reported.",
    "zurueck": "Taken back. Your input is in the field again: change it and send, or write something else.",
    "nichts": "There is nothing left to take back.",
    "szene": "Your ComfyUI is painting the scene. It shows on the next load.",
    "geaendert": "The story is changed. The game master goes by your version from now on.",
}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; media-src 'self'; connect-src 'self';"
    " manifest-src 'self'; worker-src 'self';"
    " form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)
HEADERS = [
    ("Content-Security-Policy", CSP),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "same-origin"),  # foreign pages learn nothing; our own forms carry their origin (decision 189)
]
STATIC_DIR = Path(__file__).parent / "static"
# What the server delivers, named one by one: no path from the request reaches the disk.
STATIC = {
    "/stil.css": ("stil.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/lesen.js": ("lesen.js", "text/javascript; charset=utf-8"),  # decision 380
    "/panel.css": ("panel.css", "text/css; charset=utf-8"),  # decision 296
    "/bogen.css": ("bogen.css", "text/css; charset=utf-8"),  # decision 379
    "/karte.css": ("karte.css", "text/css; charset=utf-8"),  # decision 384: the map
    "/karte.js": ("karte.js", "text/javascript; charset=utf-8"),
    "/gelaende.js": ("gelaende.js", "text/javascript; charset=utf-8"),
    "/netz.js": ("netz.js", "text/javascript; charset=utf-8"),  # decision 387: the web of the world
    "/kulisse.css": ("kulisse.css", "text/css; charset=utf-8"),
    "/leben.css": ("leben.css", "text/css; charset=utf-8"),  # decision 408: what moves
    "/leben.js": ("leben.js", "text/javascript; charset=utf-8"),
    "/himmel.js": ("himmel.js", "text/javascript; charset=utf-8"),
    "/wuerfel.js": ("wuerfel.js", "text/javascript; charset=utf-8"),
    "/netz.css": ("netz.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
} | {f"/{p.name}": (p.name, "image/png") for p in sorted(STATIC_DIR.glob("symbol-*.png"))} | {f"/schrift/{p.name}": (f"schrift/{p.name}", "font/woff2") for p in sorted((STATIC_DIR / "schrift").glob("*.woff2"))} | {
    f"/welt/{p.name}": (f"welt/{p.name}", "image/webp") for p in sorted((STATIC_DIR / "welt").glob("*.webp"))} | {  # decision 363
    f"/film/{p.name}": (f"filme/{p.name}", "video/mp4") for p in sorted((STATIC_DIR / "filme").glob("*.mp4"))}  # decision 345
FONT_CACHE = "public, max-age=604800"
JSON_TYPE = "application/json; charset=utf-8"
CREATION_STEPS = {"name": "Name", "attribute": "Attributes", "skills": "Skills", "ausruestung": "Starting kit", "herkunft": "Origin"}
# Help texts with values
ATTRIBUTES_HELP = (
    "All start at {start}. Spend exactly {points} points, none above\n{most}. On the right is the modifier that counts on"
    " every check."
)
SKILLS_HELP = "{main} main skills at {main_value}, {side} side skills at\n{side_value}; each skill counts only once."
TAKE_BACK_HELP = (
    "Undo your last input and everything it changed: time, place, money, people and the story. Your text comes back"
    " into the field. Again takes back the one before."
)
NEEDED_A_ROLL_HELP = "Sends this turn back: the storyteller tells it again and lets the die decide. It remembers what you sent back."
CHAIN_HELP = (
    "You can choose from the model list of every provider with a key; at OpenRouter only models that\ncan do strict JSON,"
    " prices in euros per million tokens (input/output) including the fee. After the chosen slots come the\nother"
    " providers from {file}. A model that was not in the stress test may choose worse."
)
LOCAL_HELP = (
    "NVIDIA's small model on your own computer: free and private. tools/dory.sh fetches the full weights (8.2 GB) and starts"
    " it there; docs/DORY.md explains the steps. Enter the computer's address here, then choose dory in the rotation below."
    " An empty address removes it."
)
LOG_HELP = (
    "For each model call the prompt, answer, duration and errors, never a key; also your reports and errors from the\n"
    "browser. Everything stays {days} days. A session is play between breaks of more than\n{minutes} minutes. The file"
    " belongs in your <b>private</b> repo, never the public one."
)
RESTART_TEXT = (
    'The game server starts again with the saved data files. <a href="/werkstatt">Back to the engine room</a> in a few'
    " seconds."
)
ERROR_STEP = {
    "invalid_name": "name",
    "player_exists": "name",
    "unknown_attribute": "attribute",
    "attribute_range": "attribute",
    "points_not_spent": "attribute",
    "skill_count": "skills",
    "skill_twice": "skills",
    "unknown_skill": "skills",
    "skill_locked": "skills",
    "unknown_kit": "ausruestung",
    "unknown_formula": "herkunft",
    "unknown_family": "herkunft",
}

e = html.escape


@dataclass
class Response:
    status: str
    body: str | bytes = ""
    content_type: str = "text/html; charset=utf-8"
    location: str | None = None
    cache: str = "no-store"
    download: str | None = None  # file name: the answer is a file to save, no page
    stream: Iterator[bytes] | None = None  # decision 270: server-sent events instead of a body
    extra: tuple[tuple[str, str], ...] = ()  # more headers


def part_of(data: bytes, content_type: str, wanted: str, cache: str) -> Response:
    """A file, or the one part of it the browser asks for: Safari plays a video only from a server that can (345)."""
    accepts = ("Accept-Ranges", "bytes")
    asked = re.fullmatch(r"bytes=(\d{0,12})-(\d{0,12})", wanted.strip())
    if asked is None or asked.groups() == ("", ""):
        return Response("200 OK", data, content_type, cache=cache, extra=(accepts,))
    first, last = asked.groups()
    size = len(data)
    start = int(first) if first else max(0, size - int(last))
    end = min(int(last), size - 1) if first and last else size - 1
    if start >= size or start > end:
        return Response("416 Range Not Satisfiable", b"", content_type, cache=cache,
                        extra=(accepts, ("Content-Range", f"bytes */{size}")))
    return Response("206 Partial Content", data[start:end + 1], content_type, cache=cache,
                    extra=(accepts, ("Content-Range", f"bytes {start}-{end}/{size}")))


class HttpError(Exception):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class Form:
    fields: dict[str, list[str]] = field(default_factory=dict)

    def get(self, name: str, default: str = "") -> str:
        values = self.fields.get(name)
        return values[0] if values else default

    def all(self, name: str) -> tuple[str, ...]:
        return tuple(self.fields.get(name, ()))


class App:
    """The application. One database connection per request; turns run one after the other (one lock)."""

    def __init__(
        self,
        data_dir: str | Path,
        *,
        hosts: Iterable[str] = (),
        settings_path: str | Path | None = None,
        campaign_id: str = cli.CAMPAIGN,
        content: Content = CONTENT,
        wiki: Wiki | None = None,
        transport: llm.Transport | None = None,  # Tests: Attrappe statt Netz
        environ: Mapping[str, str] = os.environ,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        with_vault: bool = False,  # decision 291: the world as notes in daten/vault, served over WebDAV
        aside: bool = False,  # decision 311: summaries, secrets and the night run after the reply, beside the reading
    ) -> None:
        self.aside = aside
        self.vault: vault.Vault | None = None
        self.dav = None
        self.data_dir = Path(data_dir)
        self.db_path = self.data_dir / DB_FILE
        self.settings_path = Path(settings_path) if settings_path else self.data_dir / SETTINGS_FILE
        self.hosts = frozenset(h.strip().lower() for h in (*LOCAL_HOSTS, *hosts) if h.strip())
        self.campaign_id = campaign_id
        self.content = content
        self.wiki = wiki
        self.transport = transport
        self.environ = environ
        self.now = now
        self.keys = keys.KeyStore(self.data_dir)
        self.lock = threading.Lock()
        self.pings: dict[str, tuple[datetime, llm.PingResult]] = {}  # last check per key, only in memory
        self.drafts: dict[str, rewind.Draft] = {}  # decision 275: a taken-back input, back into the field once
        self.taken_back: set[str] = set()  # request_ids of take-backs already done: a double tap takes back once
        self.model_lists: dict[str, list[llm.ModelOption]] = {}  # per provider, until the restart (decision 236)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.journal = journal.Journal(self.data_dir / journal.JOURNAL_FILE, now=now)  # a file of its own, no game state
        # decision 301: the author's own prompts, messages and rules, from DATEN/werkstatt into the modules
        self.room = engine.Room(self.data_dir)
        self.room_problems = self.room.apply()
        for problem in self.room_problems:
            print(f"Engine room: {problem}", file=sys.stderr)
        # decision 302: pictures of people and places from the author's ComfyUI, painted beside play
        self.painter = pictures.Painter(self.data_dir / "bilder")
        webview.OWN_PICTURES = self.data_dir / "bilder"
        old = db.set_aside_outdated(self.db_path)  # decision 227: an old save stays as a file
        if old is not None:
            print(f"The old save is now {old.name}; a new game starts with schema {db.SCHEMA_VERSION}.", file=sys.stderr)
            rewind.forget_all(self.db_path)  # decision 365: an input taken back would bring the old save back
        other = db.set_aside_other_setting(self.db_path, SETTING.name)  # decision 254: a save of another setting
        if other is not None:
            print(f"The save of another setting is now {other.name}; a new game of {SETTING.name} starts.", file=sys.stderr)
        with closing(db.connect(self.db_path)) as conn:
            db.init_schema(conn)
            if not conn.execute("SELECT 1 FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone():
                apply.create_campaign(conn, campaign_id)
        backup.daily(self.db_path, self.now())  # decision 263
        self.vault = vault.Vault(self.data_dir, content, SETTING.wiki_dir, SETTING.world) if with_vault else None
        self._go_back()
        atlas.settle(self.data_dir, self.content)  # decision 384: the author's own places on the map
        with closing(db.connect(self.db_path)) as conn:
            apply.cast_names(conn, self.content)
            apply.add_cast(conn, self.content)
        self.dav = vault_dav(self.vault.root) if self.vault is not None else None

    def _go_back(self) -> None:
        """Once: the texts the author asked to have back as built in; their own versions stay in the engine room's history (399)."""
        asked = {key for keys_ in self.room.asked_back().values() for key in keys_}
        if not asked:
            return
        for key in sorted(asked):
            self.room.reset_text(key)
        if "prompt.world" in asked and self.vault is not None and (own := self.vault.world_to_built_in()) is not None:
            self.room.keep("prompt.world", own)
        self.room.went_back()

    @property
    def content(self) -> Content:
        """The written content, with the author's edits from the vault when there is one (decision 291)."""
        return self.vault.world()[0] if self.vault is not None else self._content

    @content.setter
    def content(self, value: Content) -> None:
        self._content = value

    @property
    def wiki(self) -> Wiki | None:
        if self.vault is not None:
            return self.vault.world()[2] or self._wiki
        return self._wiki

    @wiki.setter
    def wiki(self, value: Wiki | None) -> None:
        self._wiki = value

    def sync_vault(self, conn: sqlite3.Connection, campaign_id: str) -> None:
        if self.vault is not None:
            self.vault.sync(conn, campaign_id, self.content)

    # --- WSGI ---

    def __call__(self, environ: dict, start_response: Callable) -> list[bytes]:
        path = environ.get("PATH_INFO") or ""
        if self.dav is not None and (path == "/vault" or path.startswith("/vault/")):  # decision 291
            if self._host(environ) not in self.hosts:
                start_response("400 Bad Request", [("Content-Type", "text/plain")])
                return [b"Unknown host name."]
            environ.setdefault("SCRIPT_NAME", "")
            environ["wsgi.input"] = _Body(environ.get("wsgi.input"), environ.get("CONTENT_LENGTH"))
            return self.dav(environ, start_response)
        wants_json = (environ.get("PATH_INFO") or "").endswith(("/zug", "/fehler")) or asks_json(environ)
        try:
            response = self.handle(environ)
        except HttpError as error:
            response = error_response(error.status, str(error), wants_json)
        except Exception as error:
            traceback.print_exc(file=environ.get("wsgi.errors", sys.stderr))
            message = internal_error(error)
            response = error_response("500 Internal Server Error", message, wants_json)
        headers = [("Content-Type", response.content_type), *HEADERS, ("Cache-Control", response.cache), *response.extra]
        if response.location:
            headers.append(("Location", response.location))
        if response.download:
            headers.append(("Content-Disposition", f'attachment; filename="{response.download}"'))
        if response.stream is not None:  # decision 270: no length, sent as it comes
            start_response(response.status, [*headers, ("X-Accel-Buffering", "no")])
            return response.stream
        body = response.body if isinstance(response.body, bytes) else response.body.encode("utf-8")
        headers.append(("Content-Length", str(len(body))))
        start_response(response.status, headers)
        return [body]

    def handle(self, environ: dict) -> Response:
        if self._host(environ) not in self.hosts:
            raise HttpError("400 Bad Request", u("Unknown host name. It must be listed under --hosts at start."))
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO") or "/"
        query = Form(parse_qs(environ.get("QUERY_STRING", ""), max_num_fields=MAX_FIELDS))
        form = Form()
        if method == "POST":
            if not same_origin(environ):
                raise HttpError("403 Forbidden", u("Request from another site refused."))
            own = re.fullmatch(r"/spiel/([^/]+)/bild", path)
            if own:  # decision 401: the one request that is a picture and no form
                return self.set_face(own.group(1), read_picture(environ))
            form = read_form(environ)
        elif method != "GET":
            raise HttpError("405 Method Not Allowed", u("Only GET and POST."))

        if path in STATIC and method == "GET":
            name, content_type = STATIC[path]
            cache = FONT_CACHE if content_type in ("font/woff2", "image/png", "image/webp", "video/mp4") else "no-store"
            data = (STATIC_DIR / name).read_bytes()
            if content_type == "video/mp4":
                return part_of(data, content_type, environ.get("HTTP_RANGE", ""), cache)
            return Response("200 OK", data, content_type, cache=cache)
        if path == "/karte/welt.json" and method == "GET":  # decision 384: the same for every game, kept by the browser
            found = atlas.sheet(self.content)
            if found is None:
                raise HttpError("404 Not Found", u("There is no such page."))
            return Response("200 OK", found[0], JSON_TYPE, cache=FONT_CACHE if query.get("v") == found[1] else "no-store")
        painted = re.fullmatch(r"/bild/(szene|welt)/([a-z0-9_\-]{1,60})", path)
        if painted and method == "GET":  # decisions 346 and 387
            picture = self.painter.picture("szenen" if painted.group(1) == "szene" else "welt", painted.group(2))
            if picture is None:
                raise HttpError("404 Not Found", "No such picture.")
            return Response("200 OK", picture.read_bytes(), "image/webp", cache="private, max-age=604800")
        place = re.fullmatch(r"/bild/ort/([a-z0-9_\-]{1,60})", path)
        if place and method == "GET":  # decision 302: a place, painted by ComfyUI
            picture = webview.place_picture(place.group(1))
            if picture is None:
                raise HttpError("404 Not Found", "No such picture.")
            return Response("200 OK", picture.read_bytes(), "image/webp", cache="public, max-age=86400")
        if path.startswith("/bild/") and method == "GET":  # decision 271: a portrait, by person id only
            npc_id = path.removeprefix("/bild/")
            picture = webview.portrait(npc_id) if re.fullmatch(r"[a-z0-9_\-]{1,60}", npc_id) else None
            if picture is None:
                raise HttpError("404 Not Found", "No such picture.")
            private = picture.parent.name == own_picture.FOLDER
            return Response("200 OK", picture.read_bytes(), webview.PORTRAIT_TYPES[picture.suffix], cache=f"{'private' if private else 'public'}, max-age=86400")
        if path == "/" and method == "GET":
            return self.index(notice=shown_notice(NOTICES, query.get("ok")))
        if path == "/erschaffen" and method == "GET" and query.get("vorlage"):  # decision 278
            saved = templates.load(self.data_dir).get(query.get("vorlage"))
            if saved is None:
                raise HttpError("404 Not Found", u("There is no such saved character."))
            return self.create(None, proposal=Form({k: list(v) for k, v in saved.items()}))
        figure = re.fullmatch(r"/figur/([^/]+)/(loeschen|vorlage)", path)
        if figure and method == "POST":  # decision 278
            if figure.group(2) == "vorlage":
                return self.save_template(figure.group(1))
            return self.delete_character(figure.group(1), form)
        forgotten = re.fullmatch(r"/vorlage/([^/]+)/vergessen", path)
        if forgotten and method == "POST":
            templates.forget(self.data_dir, forgotten.group(1))
            return redirect("/erschaffen?ok=vergessen")
        if path == "/erschaffen" and method == "GET" and query.get("zufall"):
            with closing(self._connect()) as conn:
                taken = self.players(conn)
            return self.create(None, proposal=form_from(character.random_sheet(self.content, random.Random(), taken)))
        if path == "/erschaffen":
            return self.create(form if method == "POST" else None, notice=shown_notice(NOTICES, query.get("ok")))
        if path == "/einstellungen" and method == "GET":
            return self.settings_page(notice=shown_notice(NOTICES, query.get("ok")))
        if path == "/einstellungen/schluessel" and method == "POST":
            return self.set_key(form)
        if path == "/einstellungen/pruefen" and method == "POST":
            return self.check_provider(form)
        if path == "/einstellungen/budget" and method == "POST":
            return self.set_budget(form)
        if path == "/einstellungen/kette" and method == "POST":
            return self.set_chain(form)
        if path == "/einstellungen/lokal" and method == "POST":
            return self.set_local(form)
        if path == "/einstellungen/modelle" and method == "POST":
            return self.load_model_lists()
        if path == "/einstellungen/export" and method == "POST":
            return self.export(form)
        again = re.fullmatch(r"/einstellungen/export/(\d{1,9})", path)
        if again and method == "GET":
            return self.export_again(int(again.group(1)))
        if path == "/werkstatt" or path.startswith("/werkstatt/"):  # decision 301
            return self.engine_room(path, method, query, form)
        if path == "/fehler" and method == "POST":
            return self.client_error(form, environ)
        match = re.fullmatch(r"/spiel/([^/]+)(/zug|/verlauf|/melden|/zurueck|/erzaehlung|/szene|/punkt|/ort|/ort/weg|/bild/weg)?", path)
        if match:
            player_id, sub = match.group(1), match.group(2)
            if sub == "/verlauf" and method == "GET":
                return self.older_story(player_id, query.get("vor"))
            if sub == "/melden" and method == "POST":
                return self.report(player_id, form, as_json=asks_json(environ))
            if sub == "/szene":  # decision 346
                return (self.paint_scene(player_id, form, as_json=asks_json(environ)) if method == "POST"
                        else self.scene_state(player_id, query.get("zug"), query.get("was")))
            if sub == "/punkt" and method == "GET":  # decision 384
                return self.map_point(player_id, query)
            if sub in ("/ort", "/ort/weg") and method == "POST":
                return self.map_place(player_id, form, away=sub == "/ort/weg")
            if sub == "/bild/weg" and method == "POST":
                return self.set_face(player_id, None)
            if sub == "/zurueck" and method == "POST":  # decision 275
                return self.take_back(player_id, form)
            if sub == "/erzaehlung" and method == "POST":  # decision 275
                return self.edit_story(player_id, form)
            if method == "POST" and sub in (None, "/zug"):
                if sub == "/zug" and wants_stream(environ):  # decision 270
                    return self.play_streamed(player_id, form, environ.get("wsgi.errors", sys.stderr))
                return self.play(player_id, form, as_json=sub == "/zug")
            if sub:
                raise HttpError("405 Method Not Allowed", u("Turns only with POST."))
            notice = shown_notice(PLAY_NOTICES, query.get("ok"))
            return self.play_page(
                player_id, show=query.get("zeige"), story_limit=story_limit(query.get("verlauf")), notice=notice
            )
        raise HttpError("404 Not Found", u("There is no such page."))

    def _host(self, environ: dict) -> str | None:
        try:
            return urlsplit("//" + environ.get("HTTP_HOST", "")).hostname
        except ValueError:
            return None

    def _connect(self) -> sqlite3.Connection:
        return db.connect(self.db_path)

    # --- Figuren ---

    def players(self, conn: sqlite3.Connection) -> dict[str, str]:
        """Every character, each in its own game (decision 276); the first campaign's come first on a clash."""
        rows = conn.execute(
            "SELECT player_id, name FROM player ORDER BY campaign_id != ?, name", (self.campaign_id,)
        )
        found: dict[str, str] = {}
        for row in rows:
            found.setdefault(row["player_id"], row["name"])
        return dict(sorted(found.items(), key=lambda item: item[1]))

    def _campaign(self, conn: sqlite3.Connection, player_id: str) -> str:
        """The game this character plays in (decision 276)."""
        row = conn.execute(
            "SELECT campaign_id FROM player WHERE player_id = ? ORDER BY campaign_id != ? LIMIT 1",
            (player_id, self.campaign_id),
        ).fetchone()
        if row is None:
            raise HttpError("404 Not Found", u("There is no such character."))
        return row["campaign_id"]

    def _new_campaign(self, conn: sqlite3.Connection, player_id: str) -> str:
        """A fresh game for a new character (decision 276): its own clock from the start, the cast in their places."""
        campaign_id, number = f"game-{player_id}", 1
        while conn.execute("SELECT 1 FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone():
            number += 1
            campaign_id = f"game-{player_id}-{number}"
        apply.create_campaign(conn, campaign_id, content=self.content)
        return campaign_id

    def index(self, notice: str | None = None) -> Response:
        saved = templates.load(self.data_dir)
        with closing(self._connect()) as conn:
            players = self.players(conn)
            if not players:
                return redirect("/erschaffen" + ("?ok=figur_geloescht" if notice else ""))
            cards = []
            last = dict(conn.execute("SELECT player_id, MAX(exchange_id) FROM exchange GROUP BY player_id").fetchall())
            for player_id, name in sorted(players.items(), key=lambda one: -last.get(one[0], 0)):  # whoever was played last stands first (408)
                tools = self.character_tools(player_id, name, player_id in saved)
                try:
                    status = queries.status(
                        conn, campaign_id=self._campaign(conn, player_id), player_id=player_id, content=self.content)
                except Exception:  # decision 365: one broken character does not close the selection; it can be deleted
                    traceback.print_exc()
                    cards.append(f'<li><div class="figur-karte"><span class="figur-name">{e(name)}</span>'
                                 f'<span>{u("This game cannot be read.")}</span></div>{tools}</li>')
                    continue
                world = places.grown(conn, self._campaign(conn, player_id), self.content)
                where = webview.scene_picture(world, status.location_id)
                # decision 380: they stand where they stand; decision 408: in the weather and the light of their hour
                picture = f'<span class="himmel-bild"><img src="{e(where)}" alt=""><i{sky.of_status(world, status)}></i></span>' if where else ""
                told = conn.execute("SELECT narration FROM exchange WHERE exchange_id = ?", (last.get(player_id),)).fetchone()
                cards.append(
                    f'<li><a class="figur-karte" href="{e(play_url(player_id))}">{picture}<span class="figur-name">{e(name)}</span>'
                    "<span>" + e(u("{place}, day {day}, {time}", place=status.location_name, day=status.clock.day, time=status.clock.time))
                    + (f'</span><span class="offen">{e(u("Roll pending"))}' if status.open_roll else "") + "</span>"
                    + (f'<span class="zuletzt">{e(last_words(told["narration"]))}</span>' if told and told["narration"] else "")
                    + f'<span class="weiterspielen">{u("Play on")}</span></a>'
                    + f"{tools}</li>"
                )
        shown = f'<p class="hinweis" role="status">{e(notice)}</p>' if notice else ""
        body = f"""<div class="blatt auswahl"><h1>{u("Characters")}</h1>{shown}<ul class="figuren">{"".join(cards)}</ul>
<p><a class="knopf leise" href="/erschaffen">{u("Create a new character")}</a></p></div>"""
        return Response("200 OK", page(u("Characters"), body, here="/"))

    def character_tools(self, player_id: str, name: str, saved: bool) -> str:
        """Decision 278: keep the sheet for later, start over, or delete."""
        base = f"/figur/{quote(player_id, safe='')}"
        keep = (
            f'<span class="klein">{u("Sheet saved")}</span>' if saved
            else f'<form method="post" action="{e(base)}/vorlage"><button class="leise">{u("Save the sheet for later")}</button></form>'
        )
        return (
            f'<details class="figur-mehr"><summary>{u("Options")}</summary><div class="figur-werkzeug">{keep}'
            f'<form method="post" action="{e(base)}/loeschen" class="loeschen">'
            f'<label><input type="checkbox" name="sicher" value="1" required> {u("Yes, end {name}\'s game", name=e(name))}</label>'
            f'<span class="knoepfe"><button name="dann" value="neu" class="leise">{u("Start over with the same sheet")}</button>'
            f'<button name="dann" value="weg" class="gefahr">{u("Delete")}</button></span>'
            f'<small>{u("The sheet is kept under Saved characters, and a copy of the save goes to backups.")}</small></form>'
            "</div></details>"
        )

    def save_template(self, player_id: str) -> Response:
        with closing(self._connect()) as conn:
            fields = templates.from_character(
                conn, self._campaign(conn, player_id), player_id, next(iter(self.content.start_kits), "")
            )
        if player_id not in templates.load(self.data_dir):
            templates.save(self.data_dir, player_id, fields)
        return redirect("/?ok=vorlage")

    def delete_character(self, player_id: str, form: Form) -> Response:
        """Decision 278: the sheet is kept as a template, the save copied aside, then the character (and a game of its
        own) goes. "Start over" opens the creation form with the same sheet."""
        if form.get("sicher") != "1":
            raise HttpError("400 Bad Request", u("Tick the box to confirm."))
        with self.lock, closing(self._connect()) as conn:
            campaign_id = self._campaign(conn, player_id)
            if player_id not in templates.load(self.data_dir):
                kit = next(iter(self.content.start_kits), "")
                templates.save(self.data_dir, player_id, templates.from_character(conn, campaign_id, player_id, kit))
            backup.aside(self.db_path, f"deleted-{player_id}", self.now())
            apply.delete_character(conn, campaign_id, player_id)
        rewind.forget(self.db_path, player_id)
        self.drafts.pop(player_id, None)
        if form.get("dann") == "neu":  # the same sheet, and the same picture
            return redirect(f"/erschaffen?vorlage={quote(player_id, safe='')}")
        own_picture.drop(self.painter.folder, player_id)
        return redirect("/?ok=figur_geloescht")

    def set_face(self, player_id: str, picture: bytes | None) -> Response:
        """The author's own picture for a character, or none any more (decision 401). Answers with the face for the page."""
        with closing(self._connect()) as conn:
            campaign_id = self._player(conn, player_id)
            status = queries.status(conn, campaign_id=campaign_id, player_id=player_id, content=self.content)
        try:
            if picture is None:
                own_picture.drop(self.painter.folder, player_id)
            else:
                own_picture.keep(self.painter.folder, player_id, picture)
        except own_picture.NoPicture:
            raise HttpError("400 Bad Request", u("This is no picture the game can keep.")) from None
        circle = next((key for key, c in self.content.circles.items() if c.name == status.circle), "")
        answer = {"klein": webview.face(player_id, status.name, circle), "gross": webview.face(player_id, status.name, circle, large=True),
                  "eigen": webview.own_face(player_id) is not None}
        return Response("200 OK", json.dumps(answer, ensure_ascii=False), JSON_TYPE)

    def saved_characters(self, players: Iterable[str]) -> tuple[str, str]:
        """The saved characters (decision 278) as a list for the sheet, and their Forget forms. The forms stand outside
        the sheet: a form inside a form closes the sheet early, and the browser sent nothing after it (decision 286)."""
        saved = templates.load(self.data_dir)
        if not saved:
            return "", ""
        playing = set(players)
        keys = list(reversed(saved))
        rows = "".join(
            f'<li><a href="/erschaffen?vorlage={e(quote(key, safe=""))}"><b>{e(saved[key].get("name", [key])[0])}</b></a>'
            + (f' <small>{u("(playing now: change the name to start another game)")}</small>' if key in playing else "")
            + f'<button class="leise" form="vergessen-{number}">{u("Forget")}</button></li>'
            for number, key in enumerate(keys)
        )
        forms = "".join(f'<form method="post" action="/vorlage/{e(quote(key, safe=""))}/vergessen" id="vergessen-{number}"'
                        ' hidden></form>' for number, key in enumerate(keys))
        return f'<details class="vorlagen"><summary>{u("Saved characters ({count})", count=len(saved))}</summary><ul>{rows}</ul></details>', forms

    def create(self, form: Form | None, *, proposal: Form | None = None, notice: str | None = None) -> Response:
        """Character creation (step 1i) as one form. Every deviation: a message, nothing created.
        `proposal` fills the sheet in (random character); it is created only when sent."""
        error, step = None, None
        if form is not None:
            try:
                sheet = sheet_from(form)
                with self.lock, closing(self._connect()) as conn:
                    character.check_sheet(sheet, self.content)  # before a game is made for it
                    if sheet.player_id in self.players(conn):
                        raise character.CharacterError("player_exists", u("There is already a character named {name}.", name=repr(sheet.name)))
                    player_id = apply.create_character(conn, self._new_campaign(conn, sheet.player_id), sheet, self.content)
                templates.save(self.data_dir, player_id, form_from(sheet).fields)  # decision 278
                if self.model_settings()[0] is not None:  # with an opening at once (decision 218)
                    try:
                        self.play(player_id, Form({"request_id": [new_request_id()], "einstieg": ["1"]}))
                    except Exception:  # the character stands; the game page offers the opening again
                        traceback.print_exc()
                return redirect(play_url(player_id))
            except character.CharacterError as problem:
                error, step = str(problem), ERROR_STEP.get(problem.code) or text_step(form)
            except cli.InputError as problem:
                error, step = str(problem), "attribute"
            except ValidationError:
                error, step = u("The sheet is incomplete or has wrong values."), None
        with closing(self._connect()) as conn:
            players = self.players(conn)
        shown = f'<p class="hinweis" role="status">{e(notice)}</p>' if notice else ""
        saved, forget_forms = self.saved_characters(players)
        body = shown + self.create_form(form or proposal or Form(), error, step, saved) + forget_forms
        return Response("400 Bad Request" if error else "200 OK", page(u("Create a character"), body, "seite-erschaffen", "/"))

    def family_choice(self, form: Form) -> str:
        """Decision 280: where the student comes from; or not said."""
        if not self.content.families:
            return ""
        chosen = form.get("familie")
        options = "".join(
            f'<label class="familie"><input type="radio" name="familie" value="{e(key)}"{" checked" if key == chosen else ""}>'
            f"<span><b>{e(family.name)}</b> {e(family.description)}</span></label>"
            for key, family in self.content.families.items()
        )
        none = f'<label class="familie"><input type="radio" name="familie" value=""{"" if chosen else " checked"}><span><b>{u("Not said")}</b></span></label>'
        return f'<fieldset class="familien"><legend>{u("Family")}</legend>{options}{none}</fieldset>'

    def formula_choice(self, form: Form) -> str:
        """Decision 277: one formula the lessons teach, known from home; or none."""
        offered = character.starting_formulas(self.content)
        if not offered:
            return ""
        chosen = form.get("formel")
        options = "".join(
            f'<option value="{e(f)}"{" selected" if f == chosen else ""}>'
            + e(u("{formula}: {skill}, {cost} charge", formula=rules.FORMULAS[f].name, skill=rules.SKILLS[rules.FORMULAS[f].effect].name,
                cost=rules.FORMULAS[f].cost)) + "</option>"
            for f in offered
        )
        return (
            f'<label class="feld">{u("A formula you already know from home (optional)")}'
            f'<select name="formel"><option value="">{u("None: I learn everything here")}</option>{options}</select></label>'
            f'<p class="klein">{u("Starts at mastery {mastery}, like a formula learned in class.", mastery=rules.MAGIC.learned_mastery)}</p>'
        )

    def create_form(self, form: Form, error: str | None, step: str | None, saved: str = "") -> str:
        """Without JavaScript a long form in sections; the script makes steps of it and keeps count."""
        wiki = self.wiki or default_wiki()
        values = form_attributes(form)

        attributes = []
        for a, name in rules.ATTRIBUTE_NAMES.items():
            value = form.get("attr_" + a, str(rules.START_ATTRIBUTE))
            mod = webview.signed(rules.attribute_modifier(values[a])) if a in values else ""
            attributes.append(
                f'<div class="attr" data-attr="{a}"><label for="attr_{a}"><b>{e(name)}</b> <small>{a}</small></label>'
                f'<span class="stepper"><button type="button" class="nur-js" data-delta="-1" aria-label="{e(u("Lower {name}", name=name))}">−</button>'
                f'<input id="attr_{a}" type="number" name="attr_{a}" min="{rules.START_ATTRIBUTE}"'
                f' max="{rules.MAX_START_ATTRIBUTE}" value="{e(value)}" inputmode="numeric" required>'
                f'<button type="button" class="nur-js" data-delta="1" aria-label="{e(u("Raise {name}", name=name))}">+</button></span>'
                f'<output class="mod" title="{u("Modifier")}">{mod}</output></div>'
            )

        main, side = set(form.all("haupt")), set(form.all("neben"))
        groups: dict[str, list[str]] = {}
        for key, skill in rules.SKILLS.items():
            lead = " / ".join(skill.attributes)
            chosen = " gewaehlt" if key in main | side else ""
            groups.setdefault(skill.group, []).append(
                f'<div class="skill{chosen}" data-attrs="{" ".join(skill.attributes)}">'
                f'<span class="name">{e(skill.name)} <small>{e(lead)}</small></span><output class="bonus"></output>'
                f'<span class="wahl"><label><input type="checkbox" name="haupt" value="{e(key)}"{" checked" if key in main else ""}'
                f' aria-label="{e(u("{skill} as a main skill", skill=skill.name))}"><span>{u("Main")}</span></label>'
                f'<label><input type="checkbox" name="neben" value="{e(key)}"{" checked" if key in side else ""}'
                f' aria-label="{e(u("{skill} as a side skill", skill=skill.name))}"><span>{u("Side")}</span></label></span></div>'
            )
        skills = "".join(
            f'<fieldset class="gruppe"><legend>{e(group)}</legend><div class="skills">{"".join(rows)}</div></fieldset>'
            for group, rows in groups.items()
        )

        kits = []
        for kit in self.content.start_kits.values():
            pages = {i: wiki.pages.get(self.content.page_id(i)) for i in kit.items}
            items = "".join(
                f"<li><b>{q} {e(pages[i].title if pages[i] else self.content.titles.get(i, i))}</b>"
                + (f" – {e(pages[i].description)}" if pages[i] and pages[i].description else "")
                + "</li>"
                for i, q in kit.items.items()
            )
            kits.append(
                f'<label class="kit"><input type="radio" name="ausruestung" value="{e(kit.kit_id)}"'
                f'{" checked" if form.get("ausruestung") == kit.kit_id else ""} required>'
                f'<span class="kit-karte"><span class="kit-kopf"><b>{e(kit.name)}</b>'
                f'<span class="geld">{e(rules.format_money(kit.money_pennies))}</span></span>'
                + (f"<span>{e(kit.description)}</span>" if kit.description else "")
                + f"<ul>{items}</ul></span></label>"
            )

        steps = "".join(f'<li><a href="#schritt-{key}" data-zu="{key}"><span>{e(u(title))}</span></a></li>' for key, title in CREATION_STEPS.items())
        problem = f'<p class="fehler" role="alert">{e(error)}</p>' if error else ""
        spent = sum(values.get(a, rules.START_ATTRIBUTE) - rules.START_ATTRIBUTE for a in rules.ATTRIBUTES)
        arrival = webview.scene_picture(self.content, self.content.start_location_id)
        banner = f'<div class="ankommen" aria-hidden="true"><img src="{e(arrival)}" alt=""><i{sky.attrs(self.content, self.content.start_location_id, "", 1, "08:00")}></i></div>' if arrival else ""
        return f"""{banner}<div class="erschaffen">
<form method="post" action="/erschaffen" class="bogen blatt" id="bogen" data-start="{rules.START_ATTRIBUTE}"
 data-punkte="{rules.START_ATTRIBUTE_POINTS}" data-max="{rules.MAX_START_ATTRIBUTE}" data-haupt="{rules.MAIN_SKILLS}"
 data-neben="{rules.SIDE_SKILLS}" data-haupt-wert="{rules.MAIN_SKILL_VALUE}" data-neben-wert="{rules.SIDE_SKILL_VALUE}"
 data-start-schritt="{e(step or "name")}">
<h1>{u("Create a character")}</h1>
<p class="klein">{u('<a href="/erschaffen?zufall=1">Roll a random character</a>: fills the sheet, you can change everything.')}</p>
{saved}
<ol class="schritte">{steps}</ol>
{problem}
<section class="schritt" id="schritt-name" data-schritt-name="name"><h2 id="frage-name">{u("What is your character's name?")}</h2>
<p class="feld"><input name="name" aria-labelledby="frage-name" maxlength="{character.MAX_NAME}" value="{e(form.get("name"))}" autocomplete="off" autocapitalize="words" spellcheck="false" required></p>
<p class="klein">{u("Valar names sound old German: Lene Achterberg, Matthis Brandt, Ida Kessler.")}</p></section>
<section class="schritt" id="schritt-attribute" data-schritt-name="attribute"><h2>{u("Attributes")}</h2>
<p class="klein">{u(ATTRIBUTES_HELP, start=rules.START_ATTRIBUTE, points=rules.START_ATTRIBUTE_POINTS, most=rules.MAX_START_ATTRIBUTE)}</p>
<div class="wesen">{sheet.crystal({a: values.get(a, rules.START_ATTRIBUTE) for a in rules.ATTRIBUTES})}<div class="attribute">{"".join(attributes)}</div></div></section>
<section class="schritt" id="schritt-skills" data-schritt-name="skills"><h2>{u("Skills")}</h2>
<p class="klein">{u(SKILLS_HELP, main=rules.MAIN_SKILLS, main_value=rules.MAIN_SKILL_VALUE, side=rules.SIDE_SKILLS,
                    side_value=rules.SIDE_SKILL_VALUE)}{e(cli.locked_skills_note())}</p>{skills}</section>
<section class="schritt" id="schritt-ausruestung" data-schritt-name="ausruestung"><h2>{u("Starting kit")}</h2>
<div class="kits">{"".join(kits)}</div></section>
<section class="schritt" id="schritt-herkunft" data-schritt-name="herkunft"><h2>{u("Origin")}</h2>
{self.family_choice(form)}
{self.formula_choice(form)}
<label class="feld">{u("Gender")}
<input name="geschlecht" maxlength="{character.MAX_GENDER}" list="geschlechter" value="{e(form.get("geschlecht"))}" required>
<datalist id="geschlechter"><option value="woman"><option value="man"></datalist></label>
<label class="feld">{u("Keepsake of little value")}
<input name="gegenstand" maxlength="{character.MAX_KEEPSAKE}" value="{e(form.get("gegenstand"))}" required></label>
<label class="feld">{u("Background: origin, contacts, enemies (may stay empty)")}
<textarea name="hintergrund" maxlength="{character.MAX_BACKGROUND}" rows="5">{e(form.get("hintergrund"))}</textarea></label>
</section>
<div class="schritt-nav"><button type="button" class="leise nur-js" data-zurueck>{u("Back")}</button>
<button type="button" class="nur-js" data-weiter>{u("Next")}</button><button class="abschicken">{u("Create character")}</button></div>
</form>
<aside class="zusammen blatt" aria-live="polite"><h2 class="zusammen-name">{e(form.get("name") or u("New character"))}</h2>
<p class="zaehler gross"><span>{u("Points left")}</span><b data-zaehler="punkte">{rules.START_ATTRIBUTE_POINTS - spent}</b></p>
<p class="zaehler"><span>{u("Main skills")}</span><b data-zaehler="haupt">{len(main)} / {rules.MAIN_SKILLS}</b></p>
<p class="zaehler"><span>{u("Side skills")}</span><b data-zaehler="neben">{len(side)} / {rules.SIDE_SKILLS}</b></p>
<p class="zaehler"><span>{u("Starting kit")}</span><b data-zaehler="ausruestung">{e(self.content.start_kits[form.get("ausruestung")].name if form.get("ausruestung") in self.content.start_kits else "–")}</b></p>
<p class="klein" data-zaehler="offen">{u("Everything is verified when you create the character.")}</p></aside>
</div>"""

    # --- Spielen ---

    def _player(self, conn: sqlite3.Connection, player_id: str) -> str:
        """Raises 404 for an unknown character; returns the game it plays in."""
        return self._campaign(conn, player_id)

    def _game_master(
        self, conn: sqlite3.Connection, player_id: str, request_id: str | None = None
    ) -> tuple[gm.GameMaster | None, str | None]:
        """The game master, if there are settings; else None and, for a broken file, why.

        Every model call goes to the log with character and turn."""
        settings, problem = self.model_settings()
        if settings is None:
            return None, problem
        client = llm.ModelClient(
            settings,
            llm.Ledger(conn),
            transport=self.transport,
            environ=self.keys.environ(self.environ),
            now=self.now,
            call_log=self.journal.calls(player_id=player_id, request_id=request_id),
        )
        extra = {}
        if self.vault is not None and settings.pipeline == "one_call":  # the world text as the author keeps it (291)
            extra["prompt"] = turn_pipeline.load_story_prompt(world=self.vault.world()[1])
        master = turn_pipeline.make_game_master(
            settings.pipeline, conn, client, campaign_id=self._campaign(conn, player_id), player_id=player_id, content=self.content,
            wiki=self.wiki, **extra,
        )
        return master, None

    def _session(
        self, conn: sqlite3.Connection, player_id: str, out: io.StringIO, request_id: str, *, master: bool = True
    ) -> tuple[cli.Session, str | None]:
        game_master, problem = self._game_master(conn, player_id, request_id) if master else (None, None)
        session = cli.Session(
            conn,
            out,
            player_id=player_id,
            campaign_id=self._campaign(conn, player_id),
            content=self.content,
            wiki=self.wiki,
            new_request_id=request_ids(request_id),
            game_master=game_master,
        )
        return session, problem

    def play_streamed(self, player_id: str, form: Form, errors) -> Response:
        """The turn as server-sent events (decision 270): "text" with the story so far while the model writes, then
        "done" with the same parts as `/zug`, or "error". After a roll "check" comes first: how it came out (408). The turn
        itself runs as always, in its own thread."""
        events: queue.Queue = queue.Queue()

        def work() -> None:
            try:
                response = self.play(player_id, form, as_json=True, live=lambda kind, data: events.put((kind, data)))
                events.put(("done", response.body))
            except HttpError as error:
                events.put(("error", str(error)))
            except Exception as error:
                traceback.print_exc(file=errors)
                events.put(("error", internal_error(error)))

        threading.Thread(target=work, daemon=True).start()

        def stream() -> Iterator[bytes]:
            while True:
                kind, data = events.get()
                if kind in ("text", "check"):
                    yield sse(kind, json.dumps(data, ensure_ascii=False))
                    continue
                yield sse(kind, data if kind == "done" else json.dumps({"fehler": data}, ensure_ascii=False))
                return

        return Response("200 OK", content_type="text/event-stream; charset=utf-8", stream=stream())

    def play(self, player_id: str, form: Form, *, as_json: bool = False,
             live: Callable[[str, dict], None] | None = None) -> Response:
        """One input: free text, command or roll. The same request_id acts only once. `live` gets what can be shown before
        the turn is done: "text" and "check".

        As a form the whole page comes back, under `/zug` the same parts as JSON for the script."""
        request_id = form.get("request_id")
        if not REQUEST_ID.match(request_id):
            raise HttpError("400 Bad Request", u("Form without a valid request_id. Please reload the page."))
        roll = form.get("wurf").strip()
        text = form.get("eingabe").strip()
        opening = bool(form.get("einstieg"))
        if roll:  # decision 389: how it is gone about, and the charge
            way, charge = form.get("weg"), form.get("ladung")
            roll += (f" {way}" if way in ("careful", "all_in") else "") + (f" +{charge}" if charge in ("1", "2", "3") else "")
        line = gm.OPENING_INPUT if opening else (f"wurf {roll}" if roll else text)
        if text and not roll and form.get("art") == "rede" and not text.startswith("!") and self.model_settings()[0]:
            line = webview.speech(text)  # speech instead of action (decision 192)
        if text and not roll and form.get("art") == "regie" and not text.startswith("!") and self.model_settings()[0]:
            line = webview.author_note(text)  # decision 275: the player as author, out of character
        if not line:
            with closing(self._connect()) as conn:
                self._player(conn, player_id)
                return self.play_response(conn, player_id, as_json, notice=u("Empty input."))
        out = io.StringIO()
        self.journal.touch()  # someone plays now: counts for the session (decision 207)
        with self.lock:
            backup.daily(self.db_path, self.now())  # decision 263: the first turn of a day keeps yesterday's world
        demand = form.get("nochmal") == "wurf" and bool(text) and not roll and not opening  # "That needed a roll" (decision 400)
        self.lock.acquire()
        jobs = None
        try:
            if demand and (refused := self._sent_back(player_id, request_id, text)):
                with closing(self._connect()) as conn:
                    self._player(conn, player_id)
                    response = self.play_response(conn, player_id, as_json, notice=refused)
                self.lock.release()
                return response
            with closing(self._connect()) as conn:
                campaign_id = self._player(conn, player_id)
                self.sync_vault(conn, campaign_id)  # decision 291: the author's edits first
                point = None
                if not opening and not known_request(conn, campaign_id, request_id):  # decision 275
                    kind = "" if roll else (form.get("art") if form.get("art") in ("rede", "regie") else "handlung")
                    point = rewind.keep(self.db_path, player_id, rewind.Draft(text=text if not roll else "", kind=kind))
                session, problem = self._session(conn, player_id, out, request_id)
                session.demand = demand
                master = session.game_master
                if live is not None and master is not None:  # decision 270
                    people = webview.speaking_people(session)
                    master.client.on_text = lambda text: live("text", story_so_far(text, people))
                    master.on_check = lambda check: live("check", shown_check(check))
                if self.aside and master is not None:  # decision 311
                    master.later = []
                try:
                    if not opening:
                        session.handle(line)
                    elif session.game_master is not None and not has_exchanges(conn, campaign_id, player_id):
                        session.show_game_master(session.game_master.opening)
                except RequestIdConflict:
                    problem = u("This form was already sent with a different input. Please reload the page.")
                finally:
                    left = left_a_turn(conn, campaign_id, request_id)
                    if point is not None and not left:
                        rewind.drop(point)  # the input left no turn behind: nothing to take back
                    if demand and left:  # the storyteller learns from it (400)
                        self.room.add_line("rule.die_examples", text)
                    elif demand:  # the words are not lost
                        self.drafts[player_id] = rewind.Draft(text=text, kind=form.get("art") or "handlung")
                self.sync_vault(conn, campaign_id)  # decision 291: what the turn changed, into the notes
                self.paint_here(session)  # decision 302: whoever and wherever is not painted yet, beside play
                response = self.play_response(
                    conn, player_id, as_json, output=out.getvalue(), current=request_id, said=line, notice=problem
                )
                jobs = master.later if self.aside and master is not None else None
        except BaseException:  # whatever failed, even closing the save: the next turn must be able to begin
            self.lock.release()
            raise
        if jobs:  # the lock goes on to the thread: no other turn slips in between
            self.start_catch_up(player_id, request_id, jobs)
        else:
            self.lock.release()
        return response

    def _sent_back(self, player_id: str, request_id: str, text: str) -> str:
        """Puts the game back to before the last input, so that the same words are told again, with a roll (decision 400). Returns
        why not, or "". Sent twice it goes back once. Call it with the lock and no open connection."""
        with closing(self._connect()) as conn:
            if known_request(conn, self._player(conn, player_id), request_id):
                return ""
        before = rewind.last(self.db_path, player_id)
        if request_id in self.taken_back or before is None or before.text != text:
            return u("There is no such input any more. Please reload the page.")
        rewind.take_back(self.db_path, player_id)
        self.taken_back.add(request_id)
        return ""

    def _needed_a_roll(self, conn: sqlite3.Connection, session: cli.Session, player_id: str, url: str) -> str:
        """The button under a turn that was told without a roll (decision 400), or ""."""
        said = rewind.last(self.db_path, player_id)
        row = conn.execute("SELECT request_id, player_input, narration FROM exchange WHERE campaign_id = ? AND player_id = ? ORDER BY exchange_id DESC LIMIT 1",
                           (session.campaign_id, player_id)).fetchone()
        if said is None or not said.text or said.kind == "regie" or row is None or row["narration"] is None or said.text not in row["player_input"] \
                or session.status().open_roll is not None or conn.execute(
                    "SELECT 1 FROM turn WHERE campaign_id = ? AND request_id GLOB ? || '/*' AND (check_json IS NOT NULL OR status = 'awaiting_roll')",
                    (session.campaign_id, row["request_id"])).fetchone():
            return ""
        return (f'<form method="post" action="{e(url)}" data-zug class="nochmal"><input type="hidden" name="request_id" value="{new_request_id()}">'
                f'<input type="hidden" name="nochmal" value="wurf"><input type="hidden" name="art" value="{e(said.kind)}">'
                f'<input type="hidden" name="eingabe" value="{e(said.text)}">'
                f'<button title="{e(u(NEEDED_A_ROLL_HELP))}">{u("That needed a roll")}</button></form>')

    def start_catch_up(self, player_id: str, request_id: str, jobs: list[tuple[str, tuple]]) -> None:
        """What the player need not wait for (decision 311), in a thread of its own. It is handed the lock of the
        turns: the next turn begins only when this is done, so the day before it is summed up and no two write."""

        def work() -> None:
            try:
                with closing(self._connect()) as conn:
                    master, _ = self._game_master(conn, player_id, request_id)
                    if master is not None:
                        master.later = jobs
                        master.catch_up()
                        self.sync_vault(conn, self._campaign(conn, player_id))
            except Exception:
                traceback.print_exc()
            finally:
                self.lock.release()

        try:
            threading.Thread(target=work, daemon=True).start()
        except BaseException:
            self.lock.release()
            raise

    def play_page(
        self,
        player_id: str,
        *,
        show: str | None = None,
        story_limit: int = webview.STORY_EXCHANGES,
        notice: str | None = None,
    ) -> Response:
        with closing(self._connect()) as conn:
            self._player(conn, player_id)
            return self.play_response(
                conn, player_id, False, show=show, notice=self.model_settings()[1] or notice, story_limit=story_limit
            )

    def play_response(self, conn: sqlite3.Connection, player_id: str, as_json: bool, **kwargs) -> Response:
        with db.read_only(conn):  # showing changes nothing, not by mistake either
            parts, title = self.play_parts(conn, player_id, **kwargs)
        if as_json:
            return Response("200 OK", json.dumps({"titel": title, "teile": parts}, ensure_ascii=False), JSON_TYPE)
        show = kwargs.get("show") if kwargs.get("show") in webview.TABS else "status"
        url = play_url(player_id)
        body = f"""<main class="buehne" id="inhalt"><div class="oben"><header class="lage" id="lage" data-teil="lage">{parts["lage"]}</header>
{webview.render_nav(url, show, top=True)}</div>
<div class="kulisse" data-teil="kulisse" aria-hidden="true">{parts["kulisse"]}</div>
<div class="verlauf" id="verlauf"><div class="verlauf-innen" data-teil="verlauf">{parts["verlauf"]}</div></div>
<div class="sohle"><div class="unten" id="unten" data-teil="unten">{parts["unten"]}</div>
{webview.render_nav(url, show, top=False)}</div>
<aside class="seite" id="seite" tabindex="-1" aria-label="{u("Character and surroundings")}" data-teil="seite">{parts["seite"]}</aside></main>"""
        return Response("200 OK", page(title, body, "seite-spiel"))

    def play_parts(
        self,
        conn: sqlite3.Connection,
        player_id: str,
        *,
        output: str | None = None,
        current: str | None = None,
        said: str | None = None,
        notice: str | None = None,
        show: str | None = None,
        story_limit: int = webview.STORY_EXCHANGES,
    ) -> tuple[dict[str, str], str]:
        """The parts of the game page: situation, history, input at the bottom, side bar. Every text is escaped."""
        session, _ = self._session(conn, player_id, io.StringIO(), "web-unused", master=False)
        status = session.status()
        with_master = self.model_settings()[0] is not None
        url = play_url(player_id)
        new_id = new_request_id()

        steps_back = rewind.count(self.db_path, player_id)
        take_back = (
            f'<details class="melden zurueck"><summary>{u("Take back ({count})", count=steps_back)}</summary>'
            f'<form method="post" action="{e(url)}/zurueck"><input type="hidden" name="request_id" value="{new_request_id()}">'
            f'<p class="klein">{u(TAKE_BACK_HELP)}</p>'
            f"<button>{u('Take back the last input')}</button></form></details>"
            if steps_back else ""
        )
        if steps_back and with_master and self.model_settings()[0].pipeline == "one_call":
            take_back = self._needed_a_roll(conn, session, player_id, url) + take_back
        story = webview.render_story(
            session, url, undo=take_back, output=output, current=current, said=said, limit=story_limit, reports=self._reports(player_id),
            scenes=lambda turn, told: self._scene(session, turn, told),
        )
        if not story:
            hint = u("Write what your character does or says.") if with_master else u("Without a game master the commands apply, e.g. look.")
            story = f'<p class="leer">{u("Nothing has happened yet.")} {e(hint)}</p>'
            if with_master:  # the opening after creation did not come about: offer it again
                story += (
                    f'<form method="post" action="{e(url)}" data-zug class="nachholen">'
                    f'<input type="hidden" name="request_id" value="{new_id}"><input type="hidden" name="einstieg" value="1">'
                    f"<button>{u('Tell the opening')}</button></form>"
                )

        last = conn.execute(
            "SELECT request_id, player_input, narration FROM exchange WHERE campaign_id = ? AND player_id = ?"
            " ORDER BY exchange_id DESC LIMIT 1",
            (self._campaign(conn, player_id), player_id),
        ).fetchone()
        retry = ""
        if with_master and last and last["narration"] is None and REQUEST_ID.match(last["request_id"]):
            # the same request_id only adds the narration (decision 163)
            retry = (
                f'<form method="post" action="{e(url)}" data-zug class="nachholen"><p>{u("The narration of the last turn is missing.")}</p>'
                f'<input type="hidden" name="request_id" value="{e(last["request_id"])}">'
                f'<input type="hidden" name="eingabe" value="{e(last["player_input"])}">'
                f"<button>{u('Fetch the narration')}</button></form>"
            )
        # decision 300: the roll is all that stands above the input; what one might do stands in the story (381)
        behind = scene.backdrop(session, self.painter)  # decision 387
        roll = webview.render_roll(session, status.open_roll, url, new_id, behind) if status.open_roll else ""
        story += webview.render_ideas(session, status, with_master)
        draft = self.drafts.pop(player_id, None)  # decision 275: a taken-back input
        chosen = draft.kind if draft and draft.kind in ("rede", "regie") else "handlung"
        placeholders = {
            "handlung": u("What do you do?"),
            "rede": u("What does your character say?"),
            "regie": u("A note to the game master, out of character"),
        }
        placeholder = placeholders[chosen] if with_master else u("A command, e.g. look (no game master)")
        limit = f' maxlength="{gm.MAX_INPUT_CHARS - len(webview.author_note(""))}"' if with_master else ""
        kind = (
            '<div class="art" role="radiogroup" aria-label="' + u("Kind of input") + '">' + "".join(
                f'<label><input type="radio" name="art" value="{key}"{" checked" if key == chosen else ""}'
                f' data-platzhalter="{e(placeholders[key])}"><span>{u(label)}</span></label>'
                for key, label in (("handlung", "Do"), ("rede", "Say"), ("regie", "Note"))
            ) + "</div>"
            if with_master else ""
        )
        switch = (  # on a phone one button in place of the three words (decision 381)
            f'<button type="button" class="art-wechsel nur-js" data-art-wechsel aria-label="{u("Kind of input")}">{"".join(map(icon, placeholders))}</button>' if with_master else "")
        # decision 300: what is expected is a bell in the head, opened on a tap (296 put it above the input)
        bell = "" if status.open_roll else webview.render_expected(status, url, new_id, with_master)
        unten = f"""{f'<p class="hinweis" role="status">{e(notice)}</p>' if notice else ""}{retry}{roll}
<form method="post" action="{e(url)}" data-zug class="eingabe">
<input type="hidden" name="request_id" value="{new_id}">{kind}{switch}
<textarea name="eingabe" rows="1"{limit} placeholder="{e(placeholder)}" aria-label="{u("Input")}" enterkeyhint="send">{e(draft.text) if draft else ""}</textarea>
<button class="senden" aria-label="{u("Send")}">{icon("senden")}<span>{u("Send")}</span></button>
</form>"""
        circle = webview.circle_of(session, status)
        parts = {
            "lage": webview.render_situation(status, url, bell, circle),
            "kulisse": webview.render_backdrop(behind, sky.of_status(session.content, status) + f' data-ort="{e(status.location_id)}"'),
            "verlauf": story,
            "unten": unten,
            "seite": webview.render_side(session, status, url, show if show in webview.TABS else "status", with_master,
                                         newer=len(self.room.with_newer())),
        }
        return parts, status.name

    def take_back(self, player_id: str, form: Form) -> Response:
        """Puts the game back to before this character's last input (decision 275); the input returns to the field."""
        request_id = form.get("request_id")
        if not REQUEST_ID.match(request_id):
            raise HttpError("400 Bad Request", u("Form without a valid request_id. Please reload the page."))
        with self.lock:
            with closing(self._connect()) as conn:
                self._player(conn, player_id)
            if request_id in self.taken_back:  # sent twice: taken back once
                return redirect(play_url(player_id) + "?ok=zurueck")
            draft = rewind.take_back(self.db_path, player_id)
            self.taken_back.add(request_id)
            if draft is None:
                return redirect(play_url(player_id) + "?ok=nichts")
            self.drafts[player_id] = draft
        return redirect(play_url(player_id) + "?ok=zurueck")

    def edit_story(self, player_id: str, form: Form) -> Response:
        """The player rewrites a narration by hand (decision 275)."""
        if not REQUEST_ID.match(form.get("request_id")):
            raise HttpError("400 Bad Request", u("Form without a valid request_id. Please reload the page."))
        with self.lock, closing(self._connect()) as conn:
            campaign_id = self._player(conn, player_id)
            try:
                changed = apply.edit_narration(conn, campaign_id, player_id, form.get("zug"), form.get("text"))
            except ValueError as error:
                raise HttpError("400 Bad Request", str(error)) from None
        if not changed:
            raise HttpError("404 Not Found", u("There is no such turn."))
        return redirect(play_url(player_id) + "?ok=geaendert")

    def paint_scene(self, player_id: str, form: Form, *, as_json: bool) -> Response:
        """ComfyUI paints the moment of one turn (decision 346), what the player's own words say, or someone or something the
        turn names (387), beside play; the save stays as it is. First the player sees the prompt and the pictures it is to
        follow, and may change both (403); only what they send back as `text` goes to ComfyUI."""
        turn, subject = form.get("zug"), form.get("was")
        words = "" if subject else " ".join(form.get("worte").split())[:webview.MAX_PICTURE_WORDS]
        prompt = form.get("text").replace("\r\n", "\n").strip()
        if len(prompt) > pictures.MAX_PROMPT:
            raise HttpError("400 Bad Request", u("Too long: at most {n} characters.", n=pictures.MAX_PROMPT))
        look = ""
        with closing(self._connect()) as conn:
            campaign_id = self._player(conn, player_id)
            if pictures.COMFY_URL and PICTURE_KEY.fullmatch(turn) and not (subject or words or prompt or form.get("lassen")):
                self._look(conn, campaign_id, player_id, turn)
            fields = scene.fields(conn, self.content, campaign_id, player_id, turn, words) if PICTURE_KEY.fullmatch(turn) else None
            if fields is None:
                raise HttpError("404 Not Found", u("There is no such turn."))
            if not pictures.COMFY_URL:
                raise HttpError("409 Conflict", u("No ComfyUI address is set."))
            kind, key, follow = "szenen", turn, []
            if subject:
                (kind, key), fields = subject.split("/"), self._subject_fields(conn, player_id, turn, subject)
            else:
                follow = scene.references(conn, self.content, campaign_id, player_id, turn, words)
            if form.get("lassen"):
                subject = ""
            elif not prompt:
                look = webview.render_prompt(play_url(player_id), turn, self.painter.drafted(kind, key, fields), follow, subject=subject, words=words)
            elif subject:
                self.painter.ask(kind, key, prompt, again=True, fields=fields)
            else:
                ticked = form.all("vorlage")  # only what the turn offers is sent, whatever the form says
                self.painter.scene(turn, fields, prompt, [one for one in follow if f"{one.kind}/{one.key}" in ticked])
        if as_json:
            return self.scene_state(player_id, turn, subject, look)
        if look:
            return Response("200 OK", page(u("Paint this scene"), f'<div class="blatt"><h1>{u("Before it is painted")}</h1><div class="szene">{look}</div></div>'))
        return redirect(play_url(player_id) + ("" if form.get("lassen") else "?ok=szene"))

    def _look(self, conn: sqlite3.Connection, campaign_id: str, player_id: str, turn: str) -> None:
        """Has the language model say once what the character sees at the end of a turn (decision 415), and keeps it with the turn."""
        known = conn.execute("SELECT 1 FROM exchange WHERE campaign_id = ? AND player_id = ? AND request_id = ? AND narration IS NOT NULL AND sight = ''",
                             (campaign_id, player_id, turn)).fetchone()
        master, _ = self._game_master(conn, player_id, turn) if known and scene.LOOKS else (None, None)
        seen = scene.look(master.client, conn, self.content, campaign_id, player_id, turn) if master is not None else ""
        if seen:
            apply.keep_sight(conn, campaign_id=campaign_id, request_id=turn, sight=seen)

    def _subject_fields(self, conn: sqlite3.Connection, player_id: str, turn: str, subject: str) -> dict:
        """Only whom or what the turn offers is painted: the name in the form is not trusted."""
        session, _ = self._session(conn, player_id, io.StringIO(), "web-unused", master=False)
        told = conn.execute("SELECT narration FROM exchange WHERE campaign_id = ? AND player_id = ? AND request_id = ?",
                            (session.campaign_id, player_id, turn)).fetchone()["narration"]
        if subject not in dict(scene.subjects(session, told)):
            raise HttpError("404 Not Found", u("That is not in this turn."))
        fields = self._entry_fields(session, *subject.split("/"))
        if fields is None:
            raise HttpError("404 Not Found", u("That is not in this turn."))
        return fields

    def _paint_entry(self, session: cli.Session, kind: str, key: str) -> bool:
        """Asks ComfyUI for a picture of a person, a place or a page of the wiki, as the game describes it."""
        fields = self._entry_fields(session, kind, key)
        return fields is not None and self.painter.ask(kind, key, again=True, fields=fields)

    def _entry_fields(self, session: cli.Session, kind: str, key: str) -> dict | None:
        if kind == "leute":
            npc = next((npc for npc in queries.npcs(session.conn, campaign_id=session.campaign_id, wiki=session.wiki) if npc.npc_id == key), None)
            return pictures.person_fields(npc) if npc is not None else None
        if kind == "orte":
            place = session.content.locations.get(key)
            parent = session.content.locations.get(place.parent_id) if place and place.parent_id else None
            return pictures.place_fields(place.name, place.description, parent.name if parent else "", scene.at_college(self.content, key)) if place is not None else None
        found = (session.wiki or default_wiki()).pages.get(key)
        what = {"Tier": "a creature", "Pflanze": "a plant", "Landschaft": "a landscape"}
        return pictures.thing_fields(found.title, what.get(found.type, "a thing"), ties.about(found)) if found is not None else None

    def scene_state(self, player_id: str, turn: str, subject: str = "", look: str = "") -> Response:
        """The pictures under a turn as they are now: the choice, the prompt to look over (`look`, decision 403), "being
        painted" or the picture (346 and 387)."""
        with closing(self._connect()) as conn:
            campaign_id = self._player(conn, player_id)
            known = conn.execute("SELECT narration FROM exchange WHERE campaign_id = ? AND player_id = ? AND request_id = ?",
                                 (campaign_id, player_id, turn)).fetchone()
            if known is None or not PICTURE_KEY.fullmatch(turn):
                raise HttpError("404 Not Found", u("There is no such turn."))
            session, _ = self._session(conn, player_id, io.StringIO(), "web-unused", master=False)
            box = self._scene(session, turn, known["narration"], subject, look)
        return Response("200 OK", json.dumps({"szene": box, "wartet": " data-wartet>" in box}, ensure_ascii=False), JSON_TYPE)

    def _scene(self, session: cli.Session, turn: str, narration: str | None, subject: str = "", look: str = "") -> str:
        if not PICTURE_KEY.fullmatch(turn):
            return ""
        abouts = {key: self.painter.about("szenen", key) for key in self.painter.scenes(turn)}
        painted = [(key, self.painter.path("szenen", key), (about.get("fields") or {}).get("words", ""), pictures.painted_by(about)) for key, about in abouts.items()]
        plain = next(reversed(abouts.values())).get("plain_because", "") if abouts else ""
        busy = self.painter.busy()
        kind, _, key = subject.partition("/")
        done = ""
        if subject and kind in ("leute", "welt") and PICTURE_KEY.fullmatch(key) and (kind, key) not in busy:
            page_ = (session.wiki or default_wiki()).pages.get(key)
            row = session.conn.execute("SELECT name FROM npc WHERE campaign_id = ? AND npc_id = ?", (session.campaign_id, key)).fetchone()
            name = (row["name"] if row else "") if kind == "leute" else page_.title if page_ else ""
            done = webview.painted_now(kind, key, name, pictures.painted_by(self.painter.about(kind, key))) if name else ""
        problem = self.painter.last_problem.partition(":")[0]
        return webview.render_scene(
            play_url(session.player_id), turn, painted, asked=subject, done=done,
            waiting=any(kind_ == "szenen" and (key_ == turn or key_.startswith(f"{turn}-")) for kind_, key_ in busy) or bool(subject) and (kind, key) in busy,
            failed=problem.startswith(f"szenen/{turn}") or bool(subject) and problem == subject, look=look, plain=plain,
            subjects=scene.subjects(session, narration) if pictures.COMFY_URL else ())

    def older_story(self, player_id: str, before: str) -> Response:
        """Older exchanges for the script, as finished HTML; only read."""
        if not before.isdigit():
            raise HttpError("400 Bad Request", u("Invalid value."))
        with closing(self._connect()) as conn:
            self._player(conn, player_id)
            with db.read_only(conn):
                session, _ = self._session(conn, player_id, io.StringIO(), "web-unused", master=False)
                story = webview.render_story(
                    session, play_url(player_id), before=int(before), reports=self._reports(player_id), scenes=lambda turn, told: self._scene(session, turn, told)
                )
        return Response("200 OK", json.dumps({"verlauf": story}, ensure_ascii=False), JSON_TYPE)

    # --- the map (decision 384) ---

    def map_point(self, player_id: str, query: Form) -> Response:
        """What lies at a point of the map, or what the place tapped is: the card. Changes nothing."""
        x, y = _whole(query.get("x")), _whole(query.get("y"))
        if x is None or y is None:
            raise HttpError("400 Bad Request", u("A point needs whole metres east and north."))
        with closing(self._connect()) as conn:
            self._player(conn, player_id)
            session, _ = self._session(conn, player_id, io.StringIO(), "web-unused", master=False)
            answer = webview.map_point(session, x, y, query.get("ort") or None, _whole(query.get("ebene")), self.model_settings()[0] is not None)
        if answer is None:
            raise HttpError("404 Not Found", u("That is off the map."))
        return Response("200 OK", json.dumps(answer, ensure_ascii=False), JSON_TYPE)

    def map_place(self, player_id: str, form: Form, *, away: bool) -> Response:
        """Sets a place of the author's own on the map, or takes one off."""
        with self.lock, closing(self._connect()) as conn:
            self._player(conn, player_id)
            if away:
                if not atlas.remove_place(self.data_dir, self.content, form.get("ort")):
                    raise HttpError("404 Not Found", u("There is no such place of your own."))
                location_id = None
            else:
                x, y = _whole(form.get("x")), _whole(form.get("y"))
                if x is None or y is None:
                    raise HttpError("400 Bad Request", u("A point needs whole metres east and north."))
                grown = {row[0] for row in conn.execute("SELECT name FROM grown_place")}
                try:
                    location_id = atlas.set_place(self.data_dir, self.content, form.get("name"), form.get("art"), x, y, form.get("text"), taken=grown)
                except atlas.Refused as error:
                    raise HttpError("400 Bad Request", str(error)) from None
            stand = webview.map_stand(self._session(conn, player_id, io.StringIO(), "web-unused", master=False)[0])
        return Response("200 OK", json.dumps({"id": location_id, "stand": stand}, ensure_ascii=False), JSON_TYPE)

    def _reports(self, player_id: str) -> webview.Reports:
        """For the report button at every turn: fresh request_ids and what has been reported."""
        return webview.Reports(new_request_id, lambda turns: self.journal.reports_for(player_id, turns))

    # --- log: reports, errors from the browser, export ---

    def report(self, player_id: str, form: Form, *, as_json: bool) -> Response:
        """A report on a turn (error, illogical, too hard, too easy, great), and a sentence. Changes no
        save; the turn's input and narration go to the log as a copy."""
        request_id, turn, kind = form.get("request_id"), form.get("zug"), form.get("was")
        if not REQUEST_ID.match(request_id):
            raise HttpError("400 Bad Request", u("Form without a valid request_id. Please reload the page."))
        if kind not in journal.REPORT_KINDS:
            raise HttpError("400 Bad Request", u("Please choose what was wrong or right with the turn."))
        if len(form.get("satz")) > journal.MAX_NOTE:
            raise HttpError("400 Bad Request", u("At most {count} characters.", count=journal.MAX_NOTE))
        if not self.journal.usable:
            raise HttpError("503 Service Unavailable", self.journal.problem)
        note = journal.clean(form.get("satz"), journal.MAX_NOTE)
        with closing(self._connect()) as conn:
            self._player(conn, player_id)
            row = conn.execute(
                "SELECT player_input, narration FROM exchange WHERE campaign_id = ? AND player_id = ? AND request_id = ?",
                (self._campaign(conn, player_id), player_id, turn),
            ).fetchone()
        if row is None:
            raise HttpError("404 Not Found", u("There is no such turn."))
        try:
            self.journal.report(
                request_id=request_id,
                player_id=player_id,
                turn=turn,
                kind=kind,
                note=note,
                player_input=row["player_input"],
                narration=row["narration"],
            )
        except journal.DuplicateRequest:
            raise HttpError("409 Conflict", u("This form was already sent with a different report. Please reload.")) from None
        if not as_json:
            return redirect(play_url(player_id) + "?ok=gemeldet")
        reported = self.journal.reports_for(player_id, [turn]).get(turn, kind)
        button = webview.render_report(play_url(player_id), turn, reported, new_request_id())
        return Response("200 OK", json.dumps({"melden": button, "hinweis": u(PLAY_NOTICES["gemeldet"])}, ensure_ascii=False), JSON_TYPE)

    def client_error(self, form: Form, environ: Mapping[str, str]) -> Response:
        """An error the page itself sends (script error, lost connection). Only for the log."""
        request_id, kind = form.get("request_id"), form.get("art")
        if not REQUEST_ID.match(request_id) or kind not in journal.CLIENT_ERROR_KINDS:
            raise HttpError("400 Bad Request", u("Invalid error report."))
        if not self.journal.usable:
            raise HttpError("503 Service Unavailable", self.journal.problem)
        stored = self.journal.client_error(
            request_id=request_id,
            kind=kind,
            message=journal.clean(form.get("meldung"), journal.MAX_MESSAGE) or "–",
            page=address(form.get("seite")),
            source=address(form.get("quelle")),
            line=small_number(form.get("zeile")),
            col=small_number(form.get("spalte")),
            stack=journal.clean(form.get("stapel"), journal.MAX_STACK),
            agent=journal.clean(environ.get("HTTP_USER_AGENT", ""), journal.MAX_AGENT),
        )
        return Response("200 OK", json.dumps({"ok": True, "neu": stored}), JSON_TYPE)

    def export(self, form: Form) -> Response:
        """Everything since the last export as a file (decision 209). The same request_id gives the same file."""
        if not REQUEST_ID.match(form.get("request_id")):
            return self.settings_page(error=u("Form without a valid request_id. Please reload the page."), status="400 Bad Request")
        if not self.journal.usable:
            return self.settings_page(error=self.journal.problem, status="503 Service Unavailable")
        return download(self.journal.export(form.get("request_id")))

    def export_again(self, export_no: int) -> Response:
        if not self.journal.usable:
            return self.settings_page(error=self.journal.problem, status="503 Service Unavailable")
        try:
            return download(self.journal.export_again(export_no))
        except KeyError:
            raise HttpError("404 Not Found", u("There is no such export.")) from None

    # --- settings: keys and budget ---

    def model_settings(self) -> tuple[llm.ModelSettings | None, str | None]:
        if not self.settings_path.exists():
            return None, None
        try:
            settings = llm.load_settings(self.settings_path)
        except (OSError, ValueError) as error:  # missing rights, wrong TOML or field
            return None, u("{file} is not readable ({error}); playing without a game master.", file=self.settings_path.name,
                           error=type(error).__name__)
        return keys.effective_settings(settings, self.data_dir), None

    def file_settings(self) -> llm.ModelSettings | None:
        """The providers as they stand in `modelle.toml`, without the chosen rotation: for keys and choice."""
        try:
            return keys.with_offered(llm.load_settings(self.settings_path), self.data_dir)
        except (OSError, ValueError):
            return None

    def model_options(self, provider: llm.ProviderSettings) -> list[llm.ModelOption]:
        """The model from the file and the provider's loaded list. The page itself never goes to the net."""
        own = llm.ModelOption(provider.model, provider.input_eur_per_million, provider.output_eur_per_million)
        found = {o.model: o for o in (*keys.tried_models(provider), *self.model_lists.get(provider.name, ()))}  # the loaded price counts
        return [own, *(o for o in found.values() if o.model != provider.model)]

    def load_model_lists(self) -> Response:
        """Fetch the model lists of all providers with a key (free, up to 10 s each), without the lock: it waits for the net."""
        own = self.file_settings()
        environ = self.keys.environ(self.environ)
        for provider in own.provider if own else ():
            try:
                options = llm.list_models(provider, environ, self.transport)
            except Exception:  # only a help to choose; the page stays
                traceback.print_exc()
                options = []
            if options:
                self.model_lists[provider.name] = options
        return redirect("/einstellungen?ok=modelle")

    def paint_here(self, session: cli.Session) -> None:
        """Ask ComfyUI for the people here and the place, where there is no picture yet (decision 302)."""
        if not pictures.COMFY_URL:
            return
        seen = session.look()

        def wanted(kind: str, key: str, shown: Path | None) -> bool:  # decision 345: what ships is painted only on request
            return self.painter.picture(kind, key) is None and (shown is None or webview.OWN_FIRST)

        for npc in seen.npcs:
            if wanted("leute", npc.npc_id, webview.portrait(npc.npc_id)):
                self.painter.person(npc)
        me = session.status()  # decision 381: the player's own face beside their name
        if wanted("leute", me.player_id, webview.portrait(me.player_id)):
            self.painter.person(SimpleNamespace(npc_id=me.player_id, name=me.name, template_title=f"adult {me.gender or 'student'}, student of magic",
                                                description=me.background))
        if wanted("orte", seen.location_id, webview.place_picture(seen.location_id)):
            parent = session.content.locations.get(seen.parent_id) if seen.parent_id else None
            self.painter.place(seen.location_id, seen.name, seen.description, parent.name if parent else "", scene.at_college(self.content, seen.location_id))

    # --- the engine room (decision 301) ---

    def turns_page(self, query: Form) -> Response:
        """How the turns of a character went between storyteller and engine (decision 347); only read."""
        before = query.get("vor")
        if before and not re.fullmatch(r"\d{1,12}", before):
            raise HttpError("400 Bad Request", u("Invalid value."))
        settings = self.model_settings()[0]
        prices = {provider.model: provider for provider in settings.provider} if settings else {}

        def cost(model: str, read: int, written: int) -> int | None:
            return llm.cost_micro_eur(prices[model], read, written) if model in prices else None

        with closing(self._connect()) as conn, self.journal.reading() as log:
            players = self.players(conn)
            player_id = query.get("figur") or insight.last_played(conn) or next(iter(players), "")
            if player_id not in players:
                raise HttpError("404 Not Found", u("There is no such character."))
            with db.read_only(conn):
                session, _ = self._session(conn, player_id, io.StringIO(), "web-unused", master=False)
                turns, more = insight.turns(conn, log, session.campaign_id, player_id, before=int(before) if before else None)
                body = insight_web.page(session, turns, more, players=players, cost=cost)
        return Response("200 OK", page(u("Turns · Engine room"), body, here="/werkstatt"))

    def _game(self, conn: sqlite3.Connection, asked: str) -> tuple[dict[str, str], str, cli.Session]:
        """The game a page of the engine room is about: that of the character named, else of the last one played."""
        players = self.players(conn)
        player_id = asked or insight.last_played(conn) or next(iter(players), "")
        if player_id not in players:
            raise HttpError("404 Not Found", u("There is no such character."))
        session, _ = self._session(conn, player_id, io.StringIO(), "web-unused", master=False)
        return players, player_id, session

    def world_web(self, query: Form, *, as_data: bool) -> Response:
        """Everything written about Valar and everything the game added, with the ties between them (decision 387)."""
        with closing(self._connect()) as conn:
            players, player_id, session = self._game(conn, query.get("figur"))
            web = ties.web_of(conn, session.content, session.wiki or default_wiki(), session.campaign_id, player_id, webview.places_seen(session))
        if as_data:
            return Response("200 OK", ties_web.data(web, self.painter), JSON_TYPE)
        return Response("200 OK", page(u("The web of the world"), ties_web.page(web, player_id, players), here="/werkstatt"))

    def world_picture(self, form: Form, *, paint: bool) -> Response:
        """The picture of one entry, painted on request by the author's ComfyUI: its address and whether it is being painted."""
        with closing(self._connect()) as conn:
            _, player_id, session = self._game(conn, form.get("figur"))
            known = webview.places_seen(session)
            web = ties.web_of(conn, session.content, session.wiki or default_wiki(), session.campaign_id, player_id, known)
            entry = web.entries.get(form.get("was"))
            aim = ties_web.picture_of(form.get("was"), entry) if entry is not None else None
            if aim is None:
                raise HttpError("404 Not Found", u("There is no such entry."))
            if paint:
                if not pictures.COMFY_URL:
                    raise HttpError("409 Conflict", u("No ComfyUI address is set."))
                self._paint_entry(session, *aim)
        failed = self.painter.last_problem.startswith("/".join(aim) + ":")
        return Response("200 OK", json.dumps({"picture": ties_web.address(form.get("was"), entry), "wartet": aim in self.painter.busy(),
                                              "fehler": u("That did not work. Is ComfyUI running?") if failed else ""}, ensure_ascii=False), JSON_TYPE)

    def _realms(self, conn: sqlite3.Connection, asked: str) -> tuple[dict[str, str], str, cli.Session, drift.World]:
        players, player_id, session = self._game(conn, asked)
        world = drift.load(conn, session.campaign_id)
        if not world.rulers:
            raise HttpError("404 Not Found", u("This world has no realms."))
        return players, player_id, session, world

    def realms_page(self, query: Form) -> Response:
        """How the realms stand in a game, with the author's sliders (decisions 374 and 386)."""
        with closing(self._connect()) as conn:
            players, player_id, session, world = self._realms(conn, query.get("figur"))
            day = queries.status(conn, campaign_id=session.campaign_id, player_id=player_id).clock.day
        body = drift_web.page(world, day, player_id, players, opened=query.get("reich"),
                              notice=u({"gesetzt": "Saved.", "woche": "A week has passed for the realms."}.get(query.get("ok"), "")))
        return Response("200 OK", page(u("Realms · Engine room"), body, here="/werkstatt"))

    def move_realms(self, form: Form) -> Response:
        with self.lock, closing(self._connect()) as conn:
            _, player_id, session, world = self._realms(conn, form.get("figur"))
            realm, back = form.get("reich"), f"/werkstatt/reiche?figur={quote(player_id)}"
            day = queries.status(conn, campaign_id=session.campaign_id, player_id=player_id).clock.day
            year_days = drift.season_of(session.content, day)[1]
            if form.get("aktion") == "woche":
                moved = drift.step(world, session.content, random.getrandbits(32), day)
                apply.set_world(conn, session.campaign_id, drift.effect(world, moved))
                return redirect(f"{back}&ok=woche")
            values = drift_web.wanted(world, realm, form) if realm in world.rulers else None
            if values is None or form.get("aktion") != "setzen":
                raise HttpError("400 Bad Request", u("Invalid value."))
            moved = world.copy()
            moved.values |= values
            drift.settle(moved, day, year_days, random.Random())
            apply.set_world(conn, session.campaign_id, drift.effect(world, moved))
        return redirect(f"{back}&reich={quote(realm)}&ok=gesetzt#{quote(realm)}")

    def engine_room(self, path: str, method: str, query: Form, form: Form) -> Response:
        room = self.room
        notice = engine_web.NOTICES.get(query.get("ok"))
        if path == "/werkstatt" and method == "GET":
            body = engine_web.overview(room, notice=notice, problems=self.room_problems,
                                       can_restart=Path("/.dockerenv").exists())
            return Response("200 OK", page(u("Engine room"), body, here="/werkstatt"))
        if path == "/werkstatt/regeln" and method == "GET":
            return Response("200 OK", page(u("Rules · Engine room"), engine_web.rules_page(room, notice=notice), here="/werkstatt"))
        if path == "/werkstatt/zuege" and method == "GET":  # decision 347
            return self.turns_page(query)
        if path in ("/werkstatt/welt", "/werkstatt/welt.json") and method == "GET":  # decision 387
            return self.world_web(query, as_data=path.endswith(".json"))
        if path == "/werkstatt/welt/bild":
            return self.world_picture(query if method == "GET" else form, paint=method == "POST")
        if path == "/werkstatt/reiche":  # decision 386
            return self.realms_page(query) if method == "GET" else self.move_realms(form)
        if path == "/werkstatt/bilder" and method == "GET":  # decision 302
            body = engine_web.pictures_page(self.painter, notice=notice, reach=_comfy_answers())
            return Response("200 OK", page(u("Pictures · Engine room"), body, here="/werkstatt"))
        picture = re.fullmatch(r"/werkstatt/bild/(leute|orte|szenen|welt)/([a-z0-9_\-]{1,60})", path)
        if picture and method == "GET":  # the painted one itself, also where a fixed one is shown in play (345)
            painted = self.painter.picture(*picture.groups())
            if painted is None:
                raise HttpError("404 Not Found", u("There is no page here."))
            return Response("200 OK", painted.read_bytes(), "image/webp", cache="private, max-age=604800")
        if picture and method == "POST" and form.get("aktion") in ("nochmal", "loeschen"):
            kind, key = picture.groups()
            if form.get("aktion") == "loeschen":
                self.painter.forget(kind, key)
                return redirect("/werkstatt/bilder?ok=bild-weg")
            prompt = form.get("text").replace("\r\n", "\n").strip()[:pictures.MAX_PROMPT]  # as the author changed it (403)
            follow = scene.followed(self.painter.about(kind, key).get("follows") or ())
            done = "bild-nochmal" if self.painter.again(kind, key, prompt, follow) else "bild-nicht"
            return redirect(f"/werkstatt/bilder?ok={done}")
        if path == "/werkstatt/notizen.md" and method == "GET":
            return Response("200 OK", room.notes_markdown(), "text/markdown; charset=utf-8")
        text = re.fullmatch(r"/werkstatt/text/([a-z_.]+)", path)
        if text and text.group(1) in engine.TEXTS:
            key = text.group(1)
            if method == "GET":
                body = engine_web.text_page(room, key, notice=notice, version=query.get("version") or None, newer=query.get("neu") == "1")
                return Response("200 OK", page(u("{title} · Engine room", title=engine.TEXTS[key].title), body, here="/werkstatt"))
            if form.get("aktion") == "zuruecksetzen":
                room.reset_text(key)
                return redirect(f"/werkstatt/text/{key}?ok=zurueck")
            if form.get("aktion") == "behalten":  # decision 410
                room.keep_mine(key)
                return redirect(f"/werkstatt/text/{key}?ok=behalten")
            problem = room.save_text(key, form.get("text"), form.get("stand"))
            if problem:
                body = engine_web.text_page(room, key, error=problem, draft=form.get("text"), seen=form.get("stand"))
                return Response("400 Bad Request", page(u("{title} · Engine room", title=engine.TEXTS[key].title), body, here="/werkstatt"))
            done = "gespeichert-neustart" if engine.TEXTS[key].restart else "gespeichert"
            return redirect(f"/werkstatt/text/{key}?ok={done}")
        rule = re.fullmatch(r"/werkstatt/regel/([a-z_.]+)", path)
        if rule and rule.group(1) in engine.KNOBS and method == "POST":
            key = rule.group(1)
            if form.get("aktion") == "zuruecksetzen":
                room.reset_value(key)
                return redirect(f"/werkstatt/regeln?ok=zurueck#{key}")
            if form.get("aktion") == "behalten":  # decision 410
                room.keep_mine(key)
                return redirect(f"/werkstatt/regeln?ok=behalten#{key}")
            taken = form.get("aktion") == "uebernehmen"
            problem = room.take_newer(key) if taken else room.set_value(key, form.get("wert"))
            if problem:
                body = engine_web.rules_page(room, error=problem, failed=(key, form.get("wert")))
                return Response("400 Bad Request", page(u("Rules · Engine room"), body, here="/werkstatt"))
            done = "gespeichert-neustart" if engine.KNOBS[key].kind == "language" else "uebernommen" if taken else "gespeichert"  # decision 305
            return redirect(f"/werkstatt/regeln?ok={done}#{key}")
        back = form.get("zurueck")
        back = back if re.fullmatch(r"/werkstatt[a-z_./]*(#[a-z_.]+)?", back) else "/werkstatt"
        if path == "/werkstatt/notiz" and method == "POST":
            problem = room.add_note(form.get("key") or engine.GENERAL, form.get("text"))
            if problem:
                raise HttpError("400 Bad Request", problem)
            return redirect(_with_ok(back, "notiz"))
        note = re.fullmatch(r"/werkstatt/notiz/(\d{1,6})", path)
        if note and method == "POST" and form.get("aktion") in ("erledigt", "offen", "loeschen"):
            room.mark(int(note.group(1)), form.get("aktion"))
            return redirect(_with_ok(back, {"erledigt": "notiz-erledigt", "offen": "notiz-offen",
                                            "loeschen": "notiz-geloescht"}[form.get("aktion")]))
        if path == "/werkstatt/neustart" and method == "POST" and Path("/.dockerenv").exists():
            # Docker starts the server again (restart: unless-stopped); a moment for this answer to go out first
            threading.Timer(1.0, os._exit, (0,)).start()
            body = (f'<div class="blatt schmal"><h1>{u("Restarting")}</h1><p>{u(RESTART_TEXT)}</p></div>')
            return Response("200 OK", page(u("Restarting"), body, here="/werkstatt"))
        raise HttpError("404 Not Found", u("No such page in the engine room."))

    def settings_page(self, *, notice: str | None = None, error: str | None = None, status: str = "200 OK") -> Response:
        settings, problem = self.model_settings()
        if settings is None:
            budget = keys.load_budget(self.data_dir) or llm.BudgetSettings()
        else:
            budget = settings.budget
        with closing(self._connect()) as conn:
            spent = llm.Ledger(conn).spent_micro_eur(self.now().strftime("%Y-%m")) / 1_000_000

        own = self.file_settings() if settings is not None else None
        if settings is None or own is None:
            providers = f"<p>{e(problem or u('No settings: create {file} in the data folder (template: modelle.example.toml). Until then there is no game master.', file=self.settings_path.name))}</p>"
        else:
            rows = []
            for provider in own.provider:
                state, tail = keys.key_state(provider.key_env, self.environ, self.keys)
                shown = {"env": u("from the environment"), "file": u("set, ends in …{tail}", tail=tail), "missing": u("no key yet"),
                         "unneeded": u("not needed at home")}[state]
                check = (
                    f'<form method="post" action="/einstellungen/pruefen" class="zeile">'
                    f'<input type="hidden" name="key_env" value="{e(provider.key_env)}">'
                    f'<button class="leise">{u("Check the key")}</button></form>'
                    if state != "missing" else ""
                )
                delete = (
                    f'<form method="post" action="/einstellungen/schluessel" class="zeile">'
                    f'<input type="hidden" name="key_env" value="{e(provider.key_env)}">'
                    f'<input type="hidden" name="aktion" value="loeschen"><button class="leise" data-sicher="{u("Really delete the key?")}">{u("Delete the key")}</button></form>'
                    if state == "file" else ""
                )
                rows.append(
                    f'<div class="anbieter"><h3>{e(provider.name)}</h3><p class="klein">{e(provider.model)}</p>'
                    f'<p><span class="schluessel-{state}">{e(provider.key_env)}: {e(shown)}</span></p>'
                    f'<form method="post" action="/einstellungen/schluessel" class="zeile">'
                    f'<input type="hidden" name="key_env" value="{e(provider.key_env)}">'
                    f'<input type="password" name="schluessel" autocomplete="off" maxlength="400" aria-label="{e(u("Key for {name}", name=provider.name))}"'
                    f' placeholder="{u("new key")}" required><button>{u("Save")}</button></form>'
                    f'<div class="zeile">{check}{delete}</div>{self.ping_line(provider.name)}</div>'
                )
            providers = "".join(rows) + f'<p class="klein">{u("A key from the environment comes before the stored one.")}</p>'

        body = f"""<div class="blatt schmal"><h1>{u("Settings")}</h1>
{f'<p class="hinweis" role="status">{e(notice)}</p>' if notice else ""}
{f'<p class="fehler" role="alert">{e(error)}</p>' if error else ""}
<section><h2>{u("Keys")}</h2>{providers}</section>
{self.local_section() if own is not None else ""}
{self.chain_section(settings, own) if settings is not None and own is not None else ""}
<section><h2>{u("Budget")}</h2>
<p>{u("This month (UTC): {spent}. Warning from {warn}, stop at {stop}.", spent=euro(spent, 2), warn=euro(budget.warn_eur), stop=euro(budget.stop_eur))}</p>
<form method="post" action="/einstellungen/budget" class="zeile">
<label>{u("Warning from €")} <input name="warn_eur" inputmode="decimal" value="{budget.warn_eur:g}" required></label>
<label>{u("Stop at €")} <input name="stop_eur" inputmode="decimal" value="{budget.stop_eur:g}" required></label>
<button>{u("Save")}</button></form></section>
{self.journal_section()}
{version_section(self.environ)}</div>"""
        return Response(status, page(u("Settings"), body, here="/einstellungen"))

    def ping_line(self, name: str) -> str:
        """Result of this provider's last check since the server started, and whether it rests now."""
        left = llm.RESTING.get(name, 0) - time.monotonic()
        rest = (
            '<p class="pruefung schlecht" role="status">'
            + u("Resting for {minutes} more min after a failure; until then the others go first.", minutes=math.ceil(left / 60))
            + "</p>"
            if left > 0 else ""
        )
        if name not in self.pings:
            return rest
        at, result = self.pings[name]
        took = f", {result.duration_ms / 1000:.1f} s" if result.duration_ms else ""
        return (
            f'<p class="pruefung {"gut" if result.ok else "schlecht"}" role="status">{u("Checked {time} UTC:", time=f"{at:%H:%M}")} '
            f"{e(result.text)}{took}</p>{rest}"
        )

    def ping(self, settings: llm.ModelSettings, key_env: str) -> None:
        """A short ping to every provider with this key (decisions 212, 213); without the lock, it waits for the net."""
        environ = self.keys.environ(self.environ)
        for provider in settings.provider:
            if provider.key_env == key_env:
                try:
                    with closing(self._connect()) as conn:  # the trial call counts against the budget like every call
                        result = llm.ping(
                            provider, environ, transport=self.transport, call_log=self.journal.calls(),
                            ledger=llm.Ledger(conn), budget=settings.budget, now=self.now,
                        )
                except Exception:  # the check is only a hint; the key is stored all the same
                    traceback.print_exc()
                    result = llm.PingResult(False, u("Check failed (internal error)"), None, 0)
                self.pings[provider.name] = (self.now(), result)

    def check_provider(self, form: Form) -> Response:
        settings, _ = self.model_settings()
        key_env = form.get("key_env")
        if settings is not None and (own := self.file_settings()) is not None:  # offered, but in no slot yet: checked all the same
            named = {p.key_env for p in settings.provider}
            settings = settings.model_copy(update={"provider": (*settings.provider, *(p for p in own.provider if p.key_env not in named))})
        if settings is None or key_env not in {p.key_env for p in settings.provider}:
            return self.settings_page(error=u("Unknown provider."), status="400 Bad Request")
        self.ping(settings, key_env)
        return redirect("/einstellungen?ok=geprueft")

    def chain_section(self, settings: llm.ModelSettings, own: llm.ModelSettings) -> str:
        """Slots 1 to 3 of the rotation, each a provider and a model from its list (decision 236)."""
        chain = keys.load_chain(self.data_dir)
        usable = [p for p in own.provider if keys.key_state(p.key_env, self.environ, self.keys)[0] != "missing"]
        groups = [(p.name, self.model_options(p)) for p in usable]
        selects = []
        for number in range(1, keys.CHAIN_SLOTS + 1):
            slot = chain[number - 1] if number <= len(chain) else None
            chosen = f"{slot.provider}|{slot.model}" if slot else ""
            options = "".join(
                f'<optgroup label="{e(name)}">' + "".join(
                    f'<option value="{e(name)}|{e(o.model)}"{" selected" if f"{name}|{o.model}" == chosen else ""}>'
                    f"{e(o.model)}{e(price(o))}</option>" for o in models
                ) + "</optgroup>"
                for name, models in groups
            )
            selects.append(
                f'<label>{u("Slot {number}", number=number)} <select name="platz{number}"><option value="">'
                f'{e(u("as in {file}", file=self.settings_path.name))}'
                f"</option>{options}</select></label>"
            )
        counts = [f"{name} {len(self.model_lists[name])}" for name, _ in groups if name in self.model_lists]
        loaded = u("Loaded: {lists}", lists=", ".join(counts)) if counts else u("No lists loaded yet; only the model from the file can be chosen.")
        now = "".join(
            f"<li>{e(p.name)}: {e(p.model)}{e(price(llm.ModelOption(p.model, p.input_eur_per_million, p.output_eur_per_million)))}"
            f"{self.ping_line(p.name)}</li>" for p in settings.provider
        )
        return f"""<section><h2>{u("Rotation")}</h2>
<form method="post" action="/einstellungen/kette" class="kette">{"".join(selects)}<button>{u("Save")}</button></form>
<form method="post" action="/einstellungen/modelle" class="zeile"><button class="leise">{u("Load models")}</button>
<span class="klein">{loaded}</span></form>
<p>{u("The chain as it applies now, in order:")}</p><ol class="klein">{now}</ol>
<p class="klein">{u(CHAIN_HELP, file=e(self.settings_path.name))}</p>
</section>"""

    def local_section(self) -> str:
        """The model at home (decision 356): its address; the slots above decide when it plays."""
        local = keys.load_local(self.data_dir)
        return f"""<section><h2>{u("Model at home: Dory 2.0")}</h2>
<form method="post" action="/einstellungen/lokal" class="zeile">
<label class="breit">{u("Address")} <input name="adresse" type="url" inputmode="url" autocomplete="off" spellcheck="false" value="{e(local.base_url if local else "")}" maxlength="200" placeholder="http://192.168.1.20:8080/v1"></label>
<button>{u("Save")}</button></form>
<p class="klein">{u(LOCAL_HELP)}</p></section>"""

    def set_local(self, form: Form) -> Response:
        address = form.get("adresse").strip()
        if self.file_settings() is None:
            return self.settings_page(error=u("Unknown provider."), status="400 Bad Request")
        try:
            local = keys.local_provider(address) if address else None
        except ValueError:
            return self.settings_page(error=u("The address must start with http:// and lie in the home network or the tailnet."),
                                      status="400 Bad Request")
        with self.lock:
            keys.save_local(self.data_dir, local)
        if local is None:
            return redirect("/einstellungen?ok=lokal_weg")
        return self.check_provider(Form({"key_env": [keys.LOCAL_KEY]}))

    def set_chain(self, form: Form) -> Response:
        own = self.file_settings()
        providers = {p.name: p for p in own.provider} if own else {}
        chain = []
        for number in range(1, keys.CHAIN_SLOTS + 1):
            value = form.get(f"platz{number}")
            if not value:
                continue
            name, _, model = value.partition("|")
            option = next((o for o in self.model_options(providers[name]) if o.model == model), None) if name in providers else None
            if option is None:
                return self.settings_page(error=u("Slot {number}: the provider does not know this model.", number=number), status="400 Bad Request")
            chain.append(keys.ChainSlot(
                provider=name, model=model,
                input_eur_per_million=option.input_eur_per_million, output_eur_per_million=option.output_eur_per_million,
            ))
        with self.lock:
            keys.save_chain(self.data_dir, chain)
        return redirect("/einstellungen?ok=kette")

    def journal_section(self) -> str:
        """Log: what was added since the last export, export as a file."""
        if not self.journal.usable:
            return f'<section><h2>{u("Log")}</h2><p class="fehler">{e(self.journal.problem)}</p></section>'
        open_ = self.journal.pending()
        last = (
            u("Last export: no. {number}, {time}", number=open_.last_export_no, time=e(shown_time(open_.last_export_at)))
            + f'. <a href="/einstellungen/export/{open_.last_export_no}">{u("download again")}</a>'
            if open_.last_export_no else u("No export yet.")
        )
        since = u(
            "Since the last export: {calls}, {reports}, {errors}, from {sessions}.",
            calls=count(open_.calls, u("model call"), u("model calls")),
            reports=count(open_.reports, u("report"), u("reports")),
            errors=count(open_.client_errors, u("browser error"), u("browser errors")),
            sessions=count(open_.sessions, u("session"), u("sessions")),
        )
        return f"""<section><h2>{u("Log")}</h2>
<p>{since}</p>
<p class="klein">{last}</p>
<form method="post" action="/einstellungen/export" class="zeile"><input type="hidden" name="request_id" value="{new_request_id()}">
<button>{u("Export")}</button></form>
<p class="klein">{u(LOG_HELP, days=journal.KEEP.days, minutes=int(journal.SESSION_PAUSE.total_seconds() // 60))}</p>
</section>"""

    def set_key(self, form: Form) -> Response:
        settings, _ = self.model_settings()
        key_env = form.get("key_env")
        if settings is not None and (own := self.file_settings()) is not None:  # offered, but in no slot yet: checked all the same
            named = {p.key_env for p in settings.provider}
            settings = settings.model_copy(update={"provider": (*settings.provider, *(p for p in own.provider if p.key_env not in named))})
        if settings is None or key_env not in {p.key_env for p in settings.provider}:
            return self.settings_page(error=u("Unknown provider."), status="400 Bad Request")
        with self.lock:
            if form.get("aktion") == "loeschen":
                self.keys.delete(key_env)
                return redirect("/einstellungen?ok=geloescht")
            try:
                self.keys.set(key_env, form.get("schluessel"))
            except keys.KeyInputError as error:
                return self.settings_page(error=str(error), status="400 Bad Request")
        self.ping(settings, key_env)  # right after it is entered: does the key count?
        return redirect("/einstellungen?ok=schluessel")

    def set_budget(self, form: Form) -> Response:
        try:
            warn, stop = (float(form.get(name).strip().replace(",", ".")) for name in ("warn_eur", "stop_eur"))
            if not (math.isfinite(warn) and math.isfinite(stop)):
                raise ValueError
            budget = llm.BudgetSettings(warn_eur=warn, stop_eur=stop)
        except (ValueError, ValidationError):
            return self.settings_page(
                error=u("Budget: two numbers in euros, stop above 0, warning not above the stop."),
                status="400 Bad Request",
            )
        with self.lock:
            keys.save_budget(self.data_dir, budget)
        return redirect("/einstellungen?ok=budget")

# --- Hilfen ---


def sheet_from(form: Form) -> character.CharacterSheet:
    """The sheet from the form; text is checked as on the command line (control characters, length)."""
    name = character.check_text(form.get("name"), character.MAX_NAME)
    character.check_name(name)
    attributes = {}
    for attribute, title in rules.ATTRIBUTE_NAMES.items():
        try:
            attributes[attribute] = int(form.get(f"attr_{attribute}", str(rules.START_ATTRIBUTE)))
        except ValueError:
            raise cli.InputError(u("{title}: please enter a whole number.", title=title)) from None
    return character.CharacterSheet(
        name=name,
        attributes=attributes,
        main_skills=form.all("haupt"),
        side_skills=form.all("neben"),
        kit_id=form.get("ausruestung"),
        keepsake=character.check_text(form.get("gegenstand"), character.MAX_KEEPSAKE),
        background=character.check_text(form.get("hintergrund"), character.MAX_BACKGROUND, required=False),
        formula_id=form.get("formel") or None,
        family_id=form.get("familie") or None,
        gender=character.check_text(form.get("geschlecht"), character.MAX_GENDER, required=False),
    )


def known_request(conn: sqlite3.Connection, campaign_id: str, request_id: str) -> bool:
    """True when this request_id already left a turn: sending it again replays, it changes nothing."""
    return conn.execute(
        "SELECT 1 FROM exchange WHERE campaign_id = ? AND request_id = ?", (campaign_id, request_id)
    ).fetchone() is not None


def left_a_turn(conn: sqlite3.Connection, campaign_id: str, request_id: str) -> bool:
    """True when the input changed the game, also where its story failed (the hours waited before it, decision 336)."""
    return known_request(conn, campaign_id, request_id) or conn.execute(
        "SELECT 1 FROM turn WHERE campaign_id = ? AND request_id GLOB ? || '/*'", (campaign_id, request_id)
    ).fetchone() is not None


def has_exchanges(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM exchange WHERE campaign_id = ? AND player_id = ? LIMIT 1", (campaign_id, player_id)
    ).fetchone() is not None


def form_from(sheet: character.CharacterSheet) -> Form:
    """The sheet as a form, as the player would have sent it."""
    return Form(
        {f"attr_{a}": [str(v)] for a, v in sheet.attributes.items()}
        | {
            "name": [sheet.name],
            "haupt": list(sheet.main_skills),
            "neben": list(sheet.side_skills),
            "ausruestung": [sheet.kit_id],
            "gegenstand": [sheet.keepsake],
            "hintergrund": [sheet.background],
            "formel": [sheet.formula_id or ""],
            "familie": [sheet.family_id or ""],
            "geschlecht": [sheet.gender],
        }
    )


def form_attributes(form: Form) -> dict[str, int]:
    """The attributes that can be read as a number; only to show them, `character` checks."""
    values = {}
    for attribute in rules.ATTRIBUTES:
        try:
            values[attribute] = int(form.get(f"attr_{attribute}", str(rules.START_ATTRIBUTE)))
        except ValueError:
            pass
    return values


def text_step(form: Form) -> str:
    """Which step has a text error: the name, else thing or background."""
    try:
        character.check_text(form.get("name"), character.MAX_NAME)
    except character.CharacterError:
        return "name"
    return "herkunft"


def story_limit(text: str) -> int:
    """How many exchanges the page shows without the script (`?verlauf=`), limited."""
    count = int(text) if text.isdigit() else webview.STORY_EXCHANGES
    return max(webview.STORY_EXCHANGES, min(count, webview.MAX_STORY_EXCHANGES))


def same_origin(environ: Mapping[str, str]) -> bool:
    """POST only from this page itself: Origin fits the host, else the browser must report same-origin.

    If `Origin: null` comes after all (as it did with `Referrer-Policy: no-referrer`, decisions 187 and 189),
    `Sec-Fetch-Site` counts, which no page can set itself."""
    origin = environ.get("HTTP_ORIGIN")
    if origin is not None and origin != "null":
        parts = urlsplit(origin)
        return parts.scheme in ("http", "https") and parts.netloc.lower() == environ.get("HTTP_HOST", "").lower()
    return environ.get("HTTP_SEC_FETCH_SITE") == "same-origin"


def read_form(environ: Mapping) -> Form:
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        raise HttpError("400 Bad Request", u("Invalid length.")) from None
    if length < 0 or length > MAX_BODY:
        raise HttpError("413 Content Too Large", u("Input too large."))
    if environ.get("CONTENT_TYPE", "").split(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        raise HttpError("415 Unsupported Media Type", u("Forms only."))
    try:
        text = environ["wsgi.input"].read(length).decode("utf-8")
        return Form(parse_qs(text, keep_blank_values=True, max_num_fields=MAX_FIELDS))
    except (UnicodeDecodeError, ValueError):
        raise HttpError("400 Bad Request", u("Form not readable.")) from None


def read_picture(environ: Mapping) -> bytes:
    """A picture as the page's script sends it: a JPEG as the whole body, nothing else and no larger than one needs to be."""
    if environ.get("CONTENT_TYPE", "").strip().lower() != "image/jpeg":
        raise HttpError("415 Unsupported Media Type", u("A JPEG only."))
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        raise HttpError("400 Bad Request", u("Invalid length.")) from None
    if length <= 0 or length > own_picture.MAX_BYTES:
        raise HttpError("413 Content Too Large", u("Input too large."))
    return environ["wsgi.input"].read(length)


def wants_stream(environ: Mapping[str, str]) -> bool:
    """The own script asks for the turn as server-sent events (decision 270)."""
    return environ.get("HTTP_ACCEPT", "").split(",")[0].strip().lower() == "text/event-stream"


def sse(event: str, data: str) -> bytes:
    return ("event: " + event + "\n" + "".join(f"data: {line}\n" for line in data.split("\n")) + "\n").encode()


def _whole(text: str) -> int | None:
    """A whole number of a map point; None for anything else."""
    return int(text) if re.fullmatch(r"-?\d{1,8}", text) else None


def asks_json(environ: Mapping[str, str]) -> bool:
    """The game's own script asks for JSON; a form without the script does not."""
    return environ.get("HTTP_ACCEPT", "").split(",")[0].strip().lower() == "application/json"


def address(text: str) -> str:
    """Address from the browser for the log: without the ? part and #, cut."""
    try:
        parts = urlsplit(text.strip())
    except ValueError:
        return ""
    return journal.clean(parts._replace(query="", fragment="").geturl(), journal.MAX_SOURCE)


def small_number(text: str) -> int | None:
    text = text.strip()
    return int(text) if text.isdigit() and len(text) <= 9 else None


def count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def shown_time(text: str | None) -> str:
    """Time from the log for the page: 24.10.2026, 14:05 UTC."""
    if not text:
        return "–"
    moment = journal.parse(text)
    return moment.strftime("%Y-%m-%d, %H:%M UTC")


def version_section(environ: Mapping[str, str]) -> str:
    """Which version runs (decision 211): commit and time of the build, written into the image by CI."""
    commit = environ.get("VALAR_VERSION", "").strip()
    built = environ.get("VALAR_BUILT", "").strip()
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        return f'<section><h2>Version</h2><p class="klein">{u("Development: started without a CI build.")}</p></section>'
    when = ""
    try:
        when = u(" of {time}", time=datetime.strptime(built, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%d, %H:%M UTC"))
    except ValueError:
        pass
    return (
        f'<section><h2>Version</h2><p>Build <a href="{REPO_URL}/commit/{commit}"><code>{commit[:7]}</code></a>{e(when)}</p>'
        "</section>"
    )


def download(file: journal.ExportFile) -> Response:
    return Response("200 OK", file.body, JSON_TYPE, download=file.name)


def request_ids(first: str) -> Callable[[], str]:
    """The request_id from the form; a second try of the same input (stale revision) adds -2."""
    count = 0

    def next_id() -> str:
        nonlocal count
        count += 1
        return first if count == 1 else f"{first}-{count}"

    return next_id


def new_request_id() -> str:
    return f"web-{uuid.uuid4().hex}"


def price(option: llm.ModelOption) -> str:
    """“ · 0.53/1.58 €” per million tokens, empty without a price; 0 means free."""
    if option.input_eur_per_million is None or option.output_eur_per_million is None:
        return ""
    if not option.input_eur_per_million and not option.output_eur_per_million:
        return " · " + u("free")
    return f" · {option.input_eur_per_million:.2f}/{option.output_eur_per_million:.2f} €"


def euro(amount: float, places: int | None = None) -> str:
    text = f"{amount:.{places}f}" if places is not None else f"{amount:g}"
    return text + " €"


def play_url(player_id: str) -> str:
    return "/spiel/" + quote(player_id, safe="")


def redirect(location: str) -> Response:
    return Response("303 See Other", "", location=location)


def internal_error(error: Exception) -> str:
    """What the page says when the code failed: with the kind and the line, so that a picture of the page is enough to
    find it (decision 365). Never the error's own text, which may hold a part of the story or a key."""
    where = traceback.extract_tb(error.__traceback__)[-1]
    return u("Internal error. Please reload the page; the game stays in the database.") + (
        f" ({type(error).__name__}, {Path(where.filename).name}:{where.lineno})")


def error_response(status: str, message: str, as_json: bool) -> Response:
    if as_json:
        return Response(status, json.dumps({"fehler": message}, ensure_ascii=False), JSON_TYPE)
    title = u("Not found") if status.startswith("404") else u("That did not work")
    return Response(status, page(title, f'<div class="blatt schmal"><h1>{title}</h1><p>{e(message)}</p>'
                                        f'<p><a class="knopf" href="/">{u("Back to your characters")}</a></p></div>'))


def shown_notice(notices: Mapping[str, str], key: str) -> str | None:
    """The notice for `?ok=`, in the game's language; None for an unknown key."""
    text = notices.get(key)
    return u(text) if text else None


def _comfy_answers() -> str | None:
    """Whether ComfyUI answers at its address: None when it does, else why not (decision 302)."""
    if not pictures.COMFY_URL:
        return "No address set."
    try:
        with urllib.request.urlopen(pictures.COMFY_URL.rstrip("/") + "/system_stats", timeout=3) as answer:
            answer.read(200)
        return None
    except (OSError, ValueError) as error:
        return f"No answer at {pictures.COMFY_URL}: {error}"


def last_words(narration: str, most: int = 220) -> str:
    """Where a story stopped, for the first page: its last whole sentences."""
    sentences = re.findall(r"[^.!?…]+[.!?…]+[”\"]?\s*", speech.unmarked(narration).replace("\n", " ")) or [narration[-most:]]
    kept = ""
    for sentence in reversed(sentences):
        if kept and len(kept) + len(sentence) > most:
            break
        kept = sentence + kept
    return kept.strip()


def story_so_far(text: str, people: list) -> dict:
    """The story while it is written (decision 408): its words, and the same set like the finished turn. A half sentence that
    cannot be set is shown as plain words; it must never cost the turn."""
    try:
        shown = webview.render_live(text, people)
    except Exception:
        traceback.print_exc()
        shown = ""
    return {"text": speech.live(text), "html": shown}


def shown_check(check) -> dict:
    """What the page shows of a roll before the story is told (decision 408): the numbers a turn shows anyway (400)."""
    if check.die is None:
        return {}
    how = u(cli.OUTCOME_TEXT[check.outcome])
    return {"die": check.die, "bonus": check.bonus, "total": check.total, "dc": check.dc, "how": how[:1].upper() + how[1:],
            "won": check.outcome in ("success", "critical_success")}


def _with_ok(url: str, ok: str) -> str:
    """A page address with its notice, before any #anchor."""
    base, _, anchor = url.partition("#")
    return f"{base}?ok={ok}" + (f"#{anchor}" if anchor else "")


PLACES = {"/": "Characters", "/werkstatt": "Engine", "/einstellungen": "Settings"}  # the ways at the head of every page but the game


def page(title: str, body: str, kind: str = "seite-blatt", here: str = "") -> str:
    """`here`: the way at the head that this page belongs to. The game brings its own <main>."""
    ways = "".join(f'<a href="{url}"{' aria-current="page"' if url == here else ""}>{u(name)}</a>' for url, name in PLACES.items())
    main = body if kind == "seite-spiel" else f'<main id="inhalt">{body}</main>'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark"><meta name="theme-color" content="#fcfcf9">
<link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/symbol-192.png" sizes="192x192">
<link rel="apple-touch-icon" href="/symbol-180.png"><meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="ValarRP">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<title>{e(title)} · ValarRP</title><link rel="preload" href="/schrift/source-sans-3-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/stil.css"><link rel="stylesheet" href="/panel.css"><link rel="stylesheet" href="/bogen.css"><link rel="stylesheet" href="/karte.css"><link rel="stylesheet" href="/kulisse.css"><link rel="stylesheet" href="/leben.css"><script src="/lesen.js"></script><script src="/leben.js" defer></script><script src="/himmel.js" defer></script><script src="/wuerfel.js" defer></script><script src="/gelaende.js" defer></script><script src="/karte.js" defer></script><script src="/app.js" defer></script></head>
<body class="{kind}"><a class="sprungmarke" href="#inhalt">{u("Skip to the content")}</a><nav class="kopf" aria-label="{u("ValarRP")}"><a href="/" class="marke" translate="no">ValarRP</a>{ways}</nav>
{main}</body></html>"""


class _Body:
    """The request body, ending where Content-Length says (decision 291). wsgidav reads an upload until the stream
    ends; the plain server's stream is the open connection, so a PUT waited forever for more."""

    def __init__(self, stream, length) -> None:
        self.stream = stream
        try:
            self.left = max(0, int(length or 0))
        except ValueError:
            self.left = 0

    def read(self, size: int = -1) -> bytes:
        if self.stream is None or self.left <= 0:
            return b""
        size = self.left if size is None or size < 0 else min(size, self.left)
        data = self.stream.read(size)
        self.left -= len(data)
        if not data:
            self.left = 0
        return data

    def readline(self, size: int = -1) -> bytes:
        if self.stream is None or self.left <= 0:
            return b""
        size = self.left if size is None or size < 0 else min(size, self.left)
        data = self.stream.readline(size)
        self.left -= len(data)
        return data


def vault_dav(root: Path):
    """The vault over WebDAV at /vault/ (decision 291), for Obsidian on every device in the Tailscale network; no
    login, like the game itself (decision 183: never open it to the internet)."""
    from wsgidav.wsgidav_app import WsgiDAVApp  # only the server needs it

    return WsgiDAVApp({
        "provider_mapping": {"/vault": str(root)},
        "simple_dc": {"user_mapping": {"*": True}},
        "http_authenticator": {"domain_controller": None, "accept_basic": True, "accept_digest": False,
                               "default_to_digest": False},
        "cors": {"allow_origin": "*"},
        "dir_browser": {"enable": True},
        "lock_storage": True,
        "property_manager": True,
        "verbose": 1,
        "logging": {"enable": False},
    })


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    request_queue_size = 128  # a page asks for some fifteen things at once; with the usual 5 every eighth hung for a second or longer (390)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m valar.web", description="ValarRP in the browser.")
    parser.add_argument("--daten", default="daten", help="data folder: spiel.db, modelle.toml, keys (default: daten)")
    parser.add_argument("--adresse", default="127.0.0.1", help="address the server listens on (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--hosts",
        default=os.environ.get("VALAR_HOSTS", ""),
        help="allowed host names, separated by commas, e.g. synology,synology.tail1234.ts.net (also VALAR_HOSTS)",
    )
    parser.add_argument("--modell", metavar="TOML", help="model settings (default: DATEN/modelle.toml)")
    args = parser.parse_args(argv)
    app = App(args.daten, hosts=args.hosts.split(","), settings_path=args.modell, with_vault=True, aside=True)
    with make_server(args.adresse, args.port, app, server_class=ThreadingWSGIServer) as server:
        print(f"ValarRP runs on http://{args.adresse}:{args.port}/ · allowed hosts: {', '.join(sorted(app.hosts))}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
