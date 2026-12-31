"""Pictures from the author's ComfyUI (decision 302): a portrait of every person met and a picture of every place,
painted in the background while play goes on and kept in DATEN/bilder. Off while no ComfyUI address is set; a
ComfyUI that does not answer (the PC is off) costs a turn nothing, the pictures come once it answers again.

The workflow is ComfyUI's API format with placeholders: "{prompt}" inside any text, and "{seed}", "{width}",
"{height}", "{out_width}", "{out_height}" as whole values. The engine room shows and edits all of it.

A scene has a workflow of its own (decision 403) that follows pictures the game already has: of the place, and of up to
three people in it. They are uploaded to the author's ComfyUI and stand in it as "{image1}" to "{image4}"."""

from __future__ import annotations

import hashlib
import json
import queue
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

COMFY_URL = ""  # e.g. http://192.168.1.179:8188 (the PC in the home network); empty: no pictures
PORTRAIT_PX = 768  # the side of a portrait as kept (decision 309: big enough to be shown large)
PLACE_PX = 1024  # the width of a place picture as kept (decision 309)
PERIOD = ("A world of magic without machines, in an age of castles, candles and sailing ships. Students and teachers of magic wear long"
          " dark robes with wide sleeves and hooded cloaks lined in the colour of their Circle; everybody else wears hand-sewn wool,"
          " linen and leather. Buildings are old: rough stone, vaults, pointed arches, winding stairs, dark"
          " oak, small leaded windows. Light is the sky, candles, torches, an open fire or a glowing crystal; books are parchment"
          " bound in leather, tools are wood, brass, glass and iron.")  # decisions 403 and 415: stands before every picture with people or places
STYLE = ("A real photograph, not a painting or illustration, like a frame from a film about a school of magic: natural light,"
         " muted colours, true-to-life skin, hair, wool, leather and stone, shot on a full-frame camera with a 50 mm lens,"
         " shallow depth of field, fine film grain. Nothing modern. No text, no frame, no border.")
# decision 415: scenes and places look like a film about a school of magic, no longer like a gathering in the Middle Ages
LOOK = ("It looks like a frame from a big, lovingly made fantasy film about a school of magic: real people, real sets and costumes,"
        " photographed, not painted or drawn. Deep blue shadows against warm gold, light that glows in dust and mist, tall dark"
        " spaces, rich colour, fine detail; wonder with a little danger in it. No text, no frame, no border.")
MAGIC = ("Magic is at home here, and one or two small signs of it are in the picture without anybody minding them: crystal lamps with"
         " storm light moving inside, candles that hang in the air, sparks drifting upwards, a book that turns its own page.")
MAGIC_AWAY = "Magic is rare here and real: at most one small sign of it, a crystal that glows or storm light at the edge of the clouds."
# decision 303: photographs, no longer oil paintings; decision 345: the look of the pictures that ship
PORTRAIT_PROMPT = ("Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking"
                   " slightly toward the camera, soft window light from the left, plain dark warm-grey backdrop. {name},"
                   " {role}, in the world of Sturmfels, a castle college for mages; an adult, in the clothes of that"
                   " world. {description} " + STYLE)
PLACE_PROMPT = ("A wide photograph of {name}{within}, in a rough old country of lakes, storms and stone around"
                " Sturmfels, a castle college for mages, taken on location. {description} {magic} No people in the foreground. {look}")
SCENE_PROMPT = ("What one person sees right before them at this moment, through their own eyes and at eye level: {sight} What is named"
                " first is nearest, large and sharp, and fills the middle of the picture; everything else falls back behind it. Nobody"
                " poses, and nobody stands about who is not named. Whoever is looking is not in the picture. {people} Behind it all:"
                " {place}. {description} The light: {light}. {magic} {look}")  # decisions 346 and 415
WORDS_PROMPT = ("This is to be seen: {words} At or near {place}, in a rough old country of lakes, storms and stone, in {light}."
                " {people} {magic} {look}")  # decision 387: what the player asked for in words of their own
WORLD_PROMPT = ("A photograph of {name}, {what}, seen whole and close in the place where it belongs, in a rough old country of"
                " lakes, storms and stone where magic is real. {description} No people. {look}")  # decision 387
WORKFLOW = json.dumps({
    "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "Krea2_Turbo_convrot_int8mixed.safetensors", "weight_dtype": "default"}},
    "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3-vl-4b-heretic_int8.safetensors", "type": "krea2", "device": "default"}},
    "3": {"class_type": "VAELoader", "inputs": {"vae_name": "Krea2-HD-vae.safetensors"}},
    "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 1.7}},
    "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": "{prompt}"}},
    "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": ""}},
    "7": {"class_type": "EmptyLatentImage", "inputs": {"width": "{width}", "height": "{height}", "batch_size": 1}},
    "8": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["7", 0],
                                               "seed": "{seed}", "steps": 8, "cfg": 1, "sampler_name": "euler",
                                               "scheduler": "sgm_uniform", "denoise": 1}},
    "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
    "10": {"class_type": "ImageScale", "inputs": {"image": ["9", 0], "upscale_method": "lanczos", "width": "{out_width}",
                                                  "height": "{out_height}", "crop": "disabled"}},
    "11": {"class_type": "SaveAnimatedWEBP", "inputs": {"images": ["10", 0], "filename_prefix": "valarrp/picture", "fps": 6,
                                                        "lossless": False, "quality": 80, "method": "default"}},
}, indent=1)
PLACEHOLDERS = {"prompt", "seed", "width", "height", "out_width", "out_height"}
FIELDS = {"leute": {"name", "role", "description"}, "orte": {"name", "within", "description", "magic", "look"},
          "szenen": {"place", "description", "light", "people", "character", "moment", "sight", "magic", "look"},
          "worte": {"words", "place", "light", "people", "magic", "look"}, "welt": {"name", "what", "description", "look"}}
KINDS = {"leute": (1024, 1024), "orte": (1344, 768), "szenen": (1344, 768), "welt": (1344, 768)}  # what is painted; kept smaller (PORTRAIT_PX, PLACE_PX)
TIMEOUT = 300  # seconds a picture may take
DOWN_SECONDS = 120  # after ComfyUI did not answer, nothing is asked of it for this long
IDLE_S = 30  # the painter's thread ends when nobody asked for a picture this long
MAX_TRIES = 3  # a picture that failed this often is not asked for again until a restart
MAX_WAITING = 20
MAX_SCENES = 4  # pictures one turn can hold (decision 387)


# decision 403: Ideogram 4.6 in ComfyUI (0.48 or newer), after ComfyUI's own template for editing with several pictures, but
# without its "magic prompt", which rewrites the prompt before it is painted: what the player reads is what is sent (406). 15 is what
# makes the painting follow the pictures.
REFERENCE_WORKFLOW = json.dumps({
    "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "ideogram_4.6_int8_convrot.safetensors", "weight_dtype": "default"}},
    "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_8b_int8_convrot.safetensors", "type": "ideogram4", "device": "default"}},
    "3": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae.safetensors"}},
    **{str(4 + n): {"class_type": "LoadImage", "inputs": {"image": f"{{image{n}}}"}} for n in range(1, 5)},
    **{str(8 + n): {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": [str(4 + n), 0], "upscale_method": "lanczos",
                                                                        "megapixels": 0.6, "resolution_steps": 32}} for n in range(1, 5)},
    "14": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": "{prompt}"}},
    "15": {"class_type": "ReferenceMultiLatent", "inputs": {"positive": ["14", 0], "vae": ["3", 0], "resolution": "keep resolution",
                                                            **{f"images.image{n - 1}": [str(8 + n), 0] for n in range(1, 5)}}},
    "16": {"class_type": "RandomNoise", "inputs": {"noise_seed": "{seed}"}},
    "17": {"class_type": "BasicGuider", "inputs": {"model": ["1", 0], "conditioning": ["15", 0]}},
    "18": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
    "19": {"class_type": "Ideogram4Scheduler", "inputs": {"steps": 12, "width": "{width}", "height": "{height}", "mu": 1.25, "std": 2.25,
                                                          "alpha": 0.25}},
    "20": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": "{width}", "height": "{height}", "batch_size": 1}},
    "21": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["16", 0], "guider": ["17", 0], "sampler": ["18", 0],
                                                             "sigmas": ["19", 0], "latent_image": ["20", 0]}},
    "22": {"class_type": "VAEDecode", "inputs": {"samples": ["21", 0], "vae": ["3", 0]}},
    "23": {"class_type": "ImageScale", "inputs": {"image": ["22", 0], "upscale_method": "lanczos", "width": "{out_width}",
                                                  "height": "{out_height}", "crop": "disabled"}},
    "24": {"class_type": "SaveAnimatedWEBP", "inputs": {"images": ["23", 0], "filename_prefix": "valarrp/scene", "fps": 6,
                                                        "lossless": False, "quality": 80, "method": "default"}},
}, indent=1)
REFERENCES = True  # scenes follow the pictures of the place and the people
PLACE_REFERENCE = ("Image {number} shows the place, {name}: keep its walls, windows, furniture and stone, seen from where the moment is"
                   " best seen and in the light named above.")
PERSON_REFERENCE = ("Image {number} shows {name}: keep the face, hair, age and build, so that they are known at once; the pose, the"
                    " look and the place are those of the moment, the clothes those of this world in the same colours. Nobody else has this face.")
FIELDS["vorlage"] = {"number", "name"}
MODELS = {"ideogram_4.6": "Ideogram 4.6", "krea2": "Krea 2"}  # how a model's file begins, and its name
MAX_REFERENCES = 4  # the place and three people: as many as the workflow has "{imageN}"
REFERENCE_TIMEOUT = 900  # seconds; the first picture also loads about 20 GB of models
MAX_PROMPT = 6000  # characters of a prompt the player looked over


class PictureError(Exception):
    pass


@dataclass(frozen=True)
class Reference:
    """A picture a scene follows: of a place or a person, and the file the game shows of it."""
    kind: str  # "orte" or "leute"
    key: str
    name: str
    path: Path
    called: tuple[str, ...] = ()  # the parts of a person's name the story may use alone: Ida, Weil


def check_workflow(text: str) -> str | None:
    """Why a workflow cannot be used, or None."""
    try:
        graph = json.loads(text)
    except ValueError as error:
        return f"Not valid JSON: {error}. Export it from ComfyUI with Export (API)."
    if not isinstance(graph, dict) or not all(isinstance(n, dict) and "class_type" in n for n in graph.values()):
        return "Not ComfyUI's API format: every node needs a class_type. Export it with Export (API)."
    if "{prompt}" not in text:
        return 'No "{prompt}" in it: put {prompt} where the text of the picture goes.'
    return None


def check_references(text: str) -> str | None:
    return check_workflow(text) or (None if '"{image1}"' in text else
                                    'No "{image1}" in it: put "{image1}" to "{image4}" as the image of the Load Image nodes.')


def check_prompt(kind: str) -> Callable[[str], str | None]:
    allowed = FIELDS[kind]

    def check(value: str) -> str | None:
        import string
        try:
            fields = {f for _, f, _, _ in string.Formatter().parse(value) if f is not None}
        except ValueError:
            return "A brace that is not a placeholder: write {{ and }} for a brace of its own."
        unknown = fields - allowed
        if unknown:
            return "Unknown placeholder: " + ", ".join(sorted(unknown)) + ". Only these: " + ", ".join(sorted(allowed))
        return None if value.strip() else "Empty."
    return check


def prompt_for(kind: str, fields: dict) -> str:
    """The prompt as it is now: the engine room may have changed it. A picture under a turn is painted from the turn, or
    from the player's own words (decision 387)."""
    wanted = {"leute": PORTRAIT_PROMPT, "orte": PLACE_PROMPT, "szenen": SCENE_PROMPT, "worte": WORDS_PROMPT, "welt": WORLD_PROMPT}
    fields = {"magic": MAGIC if fields.get("college") else MAGIC_AWAY, "sight": fields.get("moment", ""), "look": LOOK} | fields
    asked = wanted["worte" if kind == "szenen" and "words" in fields else kind].format(**fields)
    return asked if kind == "welt" or not PERIOD.strip() else f"{PERIOD.strip()}\n\n{asked}"  # a creature alone wears nothing


def with_references(prompt: str, references: Iterable[Reference]) -> str:
    """The prompt with a sentence for each picture sent along, in their order: what it shows and what to keep of it."""
    references = list(references)
    told = [(PLACE_REFERENCE if one.kind == "orte" else PERSON_REFERENCE).format(number=number, name=one.name)
            for number, one in enumerate(references, start=1)]
    return "\n".join([_numbered(prompt, references), *told])


def _numbered(prompt: str, references: list[Reference]) -> str:
    """The prompt with the number of their picture beside each person it names, once a sentence: "Ida (image 2) hands Weil (image 3)
    the book". A sentence at the end alone left it to the model which face belongs to which name (405). A number the player wrote stays."""
    theirs = re.compile(r"\s*\([^()]*\bimage\s*\d")
    for number, one in enumerate(references, start=1):
        if one.kind != "leute":
            continue
        part = "|".join(map(re.escape, one.called))
        names = "|".join(filter(None, (re.escape(one.name), rf"(?:{part})(?:\s+(?:{part}))*" if part else "")))
        last = None  # where they were named last

        def beside(found: re.Match[str], number: int = number) -> str:
            nonlocal last
            again = last is not None and not re.search(r"[.!?…:\n]", prompt[last:found.start()])
            last = found.end()
            return found[0] if again or theirs.match(prompt, found.end()) else f"{found[0]} (image {number})"
        prompt = re.sub(rf"\b(?:{names})\b(?:['’]s\b)?", beside, prompt)
    return prompt


def slots(workflow: str | None = None) -> int:
    """How many pictures the workflow for scenes takes: it may be the author's own, with fewer than the built-in one (405)."""
    return min(MAX_REFERENCES, len(set(re.findall(r'"\{(image[1-9])\}"', REFERENCE_WORKFLOW if workflow is None else workflow))))


def _model(graph: dict) -> str:
    """The file of the model a workflow paints with, as its loader names it; "" where no known loader is in it."""
    named = (node.get("inputs", {}).get(field) for node in graph.values() for field in ("unet_name", "ckpt_name"))
    return next((re.split(r"[\\/]", name)[-1] for name in named if isinstance(name, str)), "")


def painted_by(about: dict) -> str:
    """What the player reads of the model that painted a picture (decision 407): its name where the game knows it, else its file."""
    model = str(about.get("model") or "")
    return next((name for start, name in MODELS.items() if model.lower().startswith(start)), model.rsplit(".", 1)[0])


def _pruned(graph: dict, images: int) -> dict:
    """The graph without the Load Image nodes there is no picture for, and without what hangs on them: a list of pictures
    ("images.image3") loses that one, any other node goes with its picture."""
    empty = {f"{{image{number}}}" for number in range(images + 1, MAX_REFERENCES + 1)}
    gone = {key for key, node in graph.items() if empty & {v for v in node.get("inputs", {}).values() if isinstance(v, str)}}
    while True:
        linked = {key: [name for name, value in node.get("inputs", {}).items() if isinstance(value, list) and value and value[0] in gone]
                  for key, node in graph.items() if key not in gone}
        lost = {key for key, names in linked.items() if any("." not in name for name in names)}
        if not lost:
            return {key: {**node, "inputs": {name: value for name, value in node.get("inputs", {}).items() if name not in linked[key]}}
                    for key, node in graph.items() if key not in gone}
        gone |= lost


def _refusal(answer: object) -> str:
    """Why ComfyUI did not take a workflow, in words that say what to do: a file or a node it does not have."""
    if not isinstance(answer, dict):
        return str(answer)[:300]
    problems = [problem for node in (answer.get("node_errors") or {}).values() if isinstance(node, dict) for problem in node.get("errors", [])]
    missing = [str((problem.get("extra_info") or {}).get("received_value")) for problem in problems if problem.get("type") == "value_not_in_list"]
    error = answer.get("error") or {}
    if missing:
        return "it does not have " + ", ".join(dict.fromkeys(missing))
    if isinstance(error, dict) and error.get("type") == "missing_node_type":
        node = (error.get("extra_info") or {}).get("class_type") or error.get("message", "")
        return f"it does not know the node {node}. A newer ComfyUI may"
    told = "; ".join(f"{problem.get('message', '')}: {problem.get('details', '')}" for problem in problems)
    return (told or (f"{error.get('message', '')} {error.get('details', '')}" if isinstance(error, dict) and error else str(error or answer))).strip()[:300]


def _stopped(messages: object) -> str:
    """What stopped a workflow that ran: the node and its own words, without the whole trace."""
    for one in messages if isinstance(messages, list) else ():
        if isinstance(one, list) and len(one) == 2 and one[0] == "execution_error" and isinstance(one[1], dict):
            return f"{one[1].get('node_type', '?')}: {' '.join(str(one[1].get('exception_message', '')).split())}"[:300]
    return str(messages or "")[-300:]


def fill(workflow: str, values: dict) -> dict:
    """The graph with the placeholders filled: whole values keep their type, {prompt} goes into the text. Where there are
    fewer pictures than "{imageN}", the nodes for the others are left out (decision 403)."""
    def walk(node):
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, str):
            name = node[1:-1] if node.startswith("{") and node.endswith("}") else None
            if name in values and name != "prompt":
                return values[name]
            return node.replace("{prompt}", values["prompt"])
        return node
    return walk(_pruned(json.loads(workflow), sum(1 for name in values if name.startswith("image"))))


def _size(kind: str) -> dict:
    width, height = KINDS[kind]
    keep = PORTRAIT_PX if kind == "leute" else PLACE_PX
    return {"width": width, "height": height, "out_width": keep, "out_height": max(16, round(keep * height / width / 2) * 2)}


@dataclass
class Wish:
    kind: str  # one of KINDS
    key: str  # npc_id, location_id, page_id, or the turn's request_id with -2, -3 for its further pictures
    prompt: str
    seed: int
    fields: dict | None = None  # what the prompt was filled from, so "paint again" can use the current prompt (303)
    references: tuple[Reference, ...] = ()  # the pictures it follows (403)
    altered: bool = False  # the player changed the prompt before it was sent: "paint again" keeps their words (403)


def _same(text: str) -> str:
    return " ".join(text.split())


def _sentence(text: str) -> str:
    text = (text or "").strip()
    return text if not text or text[-1] in ".!?…\"'”’" else text + "."


def person_fields(npc) -> dict:
    return {"name": npc.name, "role": npc.template_title or "someone", "description": _sentence(npc.description)}


def place_fields(name: str, description: str, within: str = "", college: bool = False) -> dict:
    return {"name": name, "within": f" in {within}" if within else "", "description": _sentence(description), "college": college}


def thing_fields(name: str, what: str, description: str) -> dict:
    """Of a beast, a plant, a thing or a landscape (decision 387)."""
    return {"name": name, "what": what, "description": _sentence(description)}


class Painter:
    """Asks ComfyUI for pictures one after another, in its own thread; the game never waits for it."""

    def __init__(self, folder: Path, *, opener: Callable | None = None, now: Callable[[], float] = time.monotonic):
        self.folder = folder
        self.open = opener or urllib.request.urlopen
        self.now = now
        self.wishes: queue.Queue[Wish] = queue.Queue()
        self.waiting: set[tuple[str, str]] = set()
        self.tries: dict[tuple[str, str], int] = {}
        self.lock = threading.Lock()
        self.down_until = 0.0
        self.last_problem = ""
        self.unpainted: dict[tuple[str, str], Wish] = {}  # what failed, so that a prompt the player wrote is not lost (403)
        self.painted = 0
        self.thread: threading.Thread | None = None

    # --- what there is ---

    def path(self, kind: str, key: str) -> Path:
        return self.folder / kind / f"{key}.webp"

    def picture(self, kind: str, key: str) -> Path | None:
        path = self.path(kind, key)
        return path if path.is_file() else None

    def about(self, kind: str, key: str) -> dict:
        try:
            return json.loads(self.path(kind, key).with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def all(self) -> list[tuple[str, str, dict]]:
        found = []
        for kind in KINDS:
            for path in sorted((self.folder / kind).glob("*.webp")):
                found.append((kind, path.stem, self.about(kind, path.stem)))
        return found

    def busy(self) -> list[tuple[str, str]]:
        with self.lock:
            return sorted(self.waiting)

    # --- wishes ---

    def person(self, npc) -> bool:
        return self.ask("leute", npc.npc_id, fields=person_fields(npc))

    def place(self, location_id: str, name: str, description: str, within: str = "", college: bool = False) -> bool:
        return self.ask("orte", location_id, fields=place_fields(name, description, within, college))

    def scenes(self, turn: str) -> list[str]:
        """The keys of the pictures under a turn, in the order they were asked for."""
        return [key for key in self._scene_keys(turn) if self.picture("szenen", key)]

    @staticmethod
    def _scene_keys(turn: str) -> list[str]:
        return [turn, *(f"{turn}-{number}" for number in range(2, MAX_SCENES + 1))]

    def scene(self, turn: str, fields: dict, prompt: str = "", references: Iterable[Reference] = ()) -> bool:
        """One moment of the story (decision 346), or what the player's own words say (387), beside the pictures the turn
        has. The player asked for it: tried also after a failure. One at a time. `prompt`: as they looked it over (403)."""
        waiting = self.busy()
        keys = self._scene_keys(turn)
        free = [key for key in keys if not self.picture("szenen", key)]
        return bool(free) and not any(("szenen", key) in waiting for key in keys) and self.ask(
            "szenen", free[0], prompt, again=True, fields=fields, references=references)

    def ask(self, kind: str, key: str, prompt: str = "", *, again: bool = False, fields: dict | None = None,
            references: Iterable[Reference] = ()) -> bool:
        """Queue a picture; False when there is nothing to do (off, painted, waiting, ComfyUI down, given up)."""
        if not COMFY_URL or kind not in KINDS:
            return False
        own = prompt_for(kind, fields) if fields else ""
        prompt = prompt or own
        with self.lock:
            wish = (kind, key)
            if wish in self.waiting or len(self.waiting) >= MAX_WAITING:
                return False
            if not again and (self.picture(kind, key) or self.tries.get(wish, 0) >= MAX_TRIES or self.now() < self.down_until):
                return False
            self.waiting.add(wish)
            self.wishes.put(Wish(kind, key, prompt, random.randrange(1, 2**48), fields, tuple(references)[:slots()],
                                 altered=bool(own) and _same(prompt) != _same(own)))
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._work, name="pictures", daemon=True)
                self.thread.start()
        return True

    def drafted(self, kind: str, key: str, fields: dict) -> str:
        """The prompt to look over before a picture is painted (403): as the player left it if painting that failed."""
        keys = [key for key in self._scene_keys(key) if not self.picture(kind, key)][:1] if kind == "szenen" else [key]
        failed = self.unpainted.get((kind, keys[0])) if keys else None
        return failed.prompt if failed is not None and failed.fields == fields else prompt_for(kind, fields)

    def next_prompt(self, kind: str, key: str) -> str:
        """What a picture would be painted from now: today's prompt (decision 303), or the one it was painted from where
        the player had changed that (403) or its fields were not kept yet."""
        about = self.about(kind, key)
        if isinstance(about.get("fields"), dict) and not about.get("altered"):
            try:
                return prompt_for(kind, about["fields"])
            except (KeyError, IndexError, ValueError):
                pass
        return about.get("prompt") or ""

    def again(self, kind: str, key: str, prompt: str = "", references: Iterable[Reference] = ()) -> bool:
        """Paint a picture once more with a new seed, from `prompt` or what `next_prompt` says."""
        fields = self.about(kind, key).get("fields")
        prompt = prompt or self.next_prompt(kind, key)
        return bool(prompt) and self.ask(kind, key, prompt, again=True, fields=fields if isinstance(fields, dict) else None, references=references)

    def forget(self, kind: str, key: str) -> None:
        for path in (self.path(kind, key), self.path(kind, key).with_suffix(".json")):
            path.unlink(missing_ok=True)

    # --- the work ---

    def _work(self) -> None:
        while True:
            try:
                wish = self.wishes.get(timeout=IDLE_S)
            except queue.Empty:
                return
            try:
                self.paint(wish)
                self.unpainted.pop((wish.kind, wish.key), None)
                self.painted += 1
                self.last_problem = ""
            except (OSError, PictureError, ValueError, KeyError) as error:
                self.last_problem = f"{wish.kind}/{wish.key}: {error}"
                self.unpainted[(wish.kind, wish.key)] = wish
                print(f"Pictures: {self.last_problem}", file=sys.stderr)
                with self.lock:
                    if not isinstance(error, OSError):  # decision 309: ComfyUI away (the PC asleep) costs no try
                        self.tries[(wish.kind, wish.key)] = self.tries.get((wish.kind, wish.key), 0) + 1
                    if isinstance(error, OSError):  # not reachable: let it rest, and drop what waits
                        self.down_until = self.now() + DOWN_SECONDS
                        while not self.wishes.empty():
                            dropped = self.wishes.get_nowait()
                            self.waiting.discard((dropped.kind, dropped.key))
            finally:
                with self.lock:
                    self.waiting.discard((wish.kind, wish.key))

    def _call(self, path: str, body: dict | bytes | None = None, timeout: float = 20, content: str = "application/json") -> bytes:
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        request = urllib.request.Request(COMFY_URL.rstrip("/") + path, data=data, headers={"Content-Type": content} if data else {})
        try:
            with self.open(request, timeout=timeout) as answer:
                return answer.read()
        except urllib.error.HTTPError as error:  # it is there and says no: not the same as a PC that sleeps (309)
            if not 400 <= error.code < 500:
                raise
            told = error.read(65536)
            try:
                raise PictureError(f"ComfyUI refused the workflow: {_refusal(json.loads(told))}") from None
            except ValueError:
                raise PictureError(f"ComfyUI answered with error {error.code}.") from None

    def _upload(self, reference: Reference) -> str:
        """Puts a picture into ComfyUI's input folder, under valarrp, and gives the name its Load Image node knows it by. The
        name goes by the content, so a portrait painted anew is not taken for the old one."""
        try:
            data = reference.path.read_bytes()
        except OSError:  # deleted since it was offered; not a ComfyUI that is away
            raise PictureError(f"The picture of {reference.name} is not there any more.") from None
        name = f"{reference.kind}-{reference.key}-{hashlib.sha256(data).hexdigest()[:12]}{reference.path.suffix}"
        edge = "valarrp" + hashlib.sha256(data).hexdigest()[:32]
        parts = [f'--{edge}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode()
                 for field, value in (("subfolder", "valarrp"), ("type", "input"), ("overwrite", "true"))]
        parts += [f'--{edge}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
                  f"Content-Type: application/octet-stream\r\n\r\n".encode(), data, f"\r\n--{edge}--\r\n".encode()]
        kept = json.loads(self._call("/upload/image", b"".join(parts), 60, f"multipart/form-data; boundary={edge}"))
        return f"{kept['subfolder']}/{kept['name']}" if kept.get("subfolder") else kept["name"]

    def paint(self, wish: Wish) -> Path:
        """Paints a wish. A scene is painted by the workflow that follows pictures (decision 403), also where it has none to
        follow (407); where that one does not run, by the other, and `about` says why."""
        plain = ""
        if wish.kind == "szenen" and REFERENCES:
            asked = with_references(wish.prompt, wish.references)
            try:
                images = {f"image{number}": self._upload(one) for number, one in enumerate(wish.references, start=1)}
                return self._paint(wish, asked, REFERENCE_WORKFLOW, images, REFERENCE_TIMEOUT)
            except PictureError as error:
                plain = str(error)
                print(f"Pictures: {wish.kind}/{wish.key} not by the workflow for scenes: {plain}", file=sys.stderr)
        return self._paint(wish, wish.prompt, WORKFLOW, {}, TIMEOUT, plain)

    def _paint(self, wish: Wish, prompt: str, workflow: str, images: dict, timeout: float, plain: str = "") -> Path:
        graph = fill(workflow, {"prompt": prompt, "seed": wish.seed, **_size(wish.kind), **images})
        sent = json.loads(self._call("/prompt", {"prompt": graph, "client_id": "valarrp"}))
        prompt_id = sent.get("prompt_id")
        if not prompt_id:
            raise PictureError(f"ComfyUI refused the workflow: {_refusal(sent)}")
        started = self.now()
        while True:
            history = json.loads(self._call(f"/history/{prompt_id}")).get(prompt_id) or {}
            status = history.get("status") or {}
            if status.get("status_str") == "error":
                raise PictureError("ComfyUI stopped with an error: " + _stopped(status.get("messages")))
            images = [i for out in (history.get("outputs") or {}).values() for i in out.get("images", [])]
            if status.get("completed") and images:
                break
            if status.get("completed"):
                raise PictureError("The workflow made no picture.")
            if self.now() - started > timeout:
                raise PictureError(f"No picture after {round(timeout / 60)} minutes.")
            time.sleep(1)
        image = images[0]
        query = urllib.parse.urlencode({"filename": image["filename"], "subfolder": image.get("subfolder", ""),
                                        "type": image.get("type", "output")})
        data = self._call(f"/view?{query}", timeout=60)
        if not data:
            raise PictureError("ComfyUI sent an empty picture.")
        target = self.path(wish.kind, wish.key)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        part.write_bytes(data)
        part.replace(target)
        target.with_suffix(".json").write_text(json.dumps(
            {"prompt": wish.prompt, "seed": wish.seed, "at": time.strftime("%Y-%m-%d %H:%M"), "file": image["filename"], "model": _model(graph),
             **({"fields": wish.fields} if wish.fields else {}), **({"altered": True} if wish.altered else {}),
             **({"follows": [[one.kind, one.key, one.name] for one in wish.references]} if wish.references else {}),
             **({"plain_because": plain} if plain else {})},
            ensure_ascii=False, indent=1), encoding="utf-8")
        return target
