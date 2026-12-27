"""Pictures from the author's ComfyUI (decision 302): a portrait of every person met and a picture of every place,
painted in the background while play goes on and kept in DATEN/bilder. Off while no ComfyUI address is set; a
ComfyUI that does not answer (the PC is off) costs a turn nothing, the pictures come once it answers again.

The workflow is ComfyUI's API format with placeholders: "{prompt}" inside any text, and "{seed}", "{width}",
"{height}", "{out_width}", "{out_height}" as whole values. The engine room shows and edits all of it."""

from __future__ import annotations

import json
import queue
import random
import sys
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

COMFY_URL = ""  # e.g. http://192.168.1.179:8188 (the PC in the home network); empty: no pictures
PORTRAIT_PX = 768  # the side of a portrait as kept (decision 309: big enough to be shown large)
PLACE_PX = 1024  # the width of a place picture as kept (decision 309)
STYLE = ("A real photograph, not a painting or illustration, like a frame from a quiet historical film: natural light,"
         " muted colours, true-to-life skin, hair, wool, leather and stone, shot on a full-frame camera with a 50 mm lens,"
         " shallow depth of field, fine film grain. Nothing modern. No text, no frame, no border.")
# decision 303: photographs, no longer oil paintings; decision 345: the look of the pictures that ship
PORTRAIT_PROMPT = ("Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking"
                   " slightly toward the camera, soft window light from the left, plain dark warm-grey backdrop. {name},"
                   " {role}, in the world of Sturmfels, a castle college for mages; an adult, in plain heavy wool and"
                   " linen of an older century. {description} " + STYLE)
PLACE_PROMPT = ("A wide photograph of {name}{within}, in a rough old country of lakes, storms and stone around"
                " Sturmfels, a castle college for mages, taken on location. {description} No people in the foreground. " + STYLE)
SCENE_PROMPT = ("A wide photograph of one moment as it happens, not posed. The place: {place}. {description} The light: {light}."
                " {people} The main character, {character}, is seen from behind or in half profile, the face not shown. What"
                " happens, from the story, only what can be seen of it: {moment} " + STYLE)  # decision 346
WORDS_PROMPT = ("A photograph of this: {words} Taken in a rough old country of lakes, storms and stone, at or near {place}, in"
                " {light}. {people} " + STYLE)  # decision 387: what the player asked for in words of their own
WORLD_PROMPT = ("A photograph of {name}, {what}, seen whole and close in the place where it belongs, in a rough old country of"
                " lakes, storms and stone. {description} No people. " + STYLE)  # decision 387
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
FIELDS = {"leute": {"name", "role", "description"}, "orte": {"name", "within", "description"},
          "szenen": {"place", "description", "light", "people", "character", "moment"},
          "worte": {"words", "place", "light", "people"}, "welt": {"name", "what", "description"}}
KINDS = {"leute": (1024, 1024), "orte": (1344, 768), "szenen": (1344, 768), "welt": (1344, 768)}  # what is painted; kept smaller (PORTRAIT_PX, PLACE_PX)
TIMEOUT = 300  # seconds a picture may take
DOWN_SECONDS = 120  # after ComfyUI did not answer, nothing is asked of it for this long
IDLE_S = 30  # the painter's thread ends when nobody asked for a picture this long
MAX_TRIES = 3  # a picture that failed this often is not asked for again until a restart
MAX_WAITING = 20
MAX_SCENES = 4  # pictures one turn can hold (decision 387)


class PictureError(Exception):
    pass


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
    return wanted["worte" if kind == "szenen" and "words" in fields else kind].format(**fields)


def fill(workflow: str, values: dict) -> dict:
    """The graph with the placeholders filled: whole values keep their type, {prompt} goes into the text."""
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
    return walk(json.loads(workflow))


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


def _sentence(text: str) -> str:
    text = (text or "").strip()
    return text if not text or text[-1] in ".!?…\"'”’" else text + "."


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

    def person(self, npc, *, again: bool = False) -> bool:
        fields = {"name": npc.name, "role": npc.template_title or "someone", "description": _sentence(npc.description)}
        return self.ask("leute", npc.npc_id, again=again, fields=fields)

    def place(self, location_id: str, name: str, description: str, within: str = "", *, again: bool = False) -> bool:
        fields = {"name": name, "within": f" in {within}" if within else "", "description": _sentence(description)}
        return self.ask("orte", location_id, again=again, fields=fields)

    def thing(self, page_id: str, name: str, what: str, description: str) -> bool:
        """A beast, a plant, a thing or a landscape (decision 387), always because the player asked."""
        return self.ask("welt", page_id, again=True, fields={"name": name, "what": what, "description": _sentence(description)})

    def scenes(self, turn: str) -> list[str]:
        """The keys of the pictures under a turn, in the order they were asked for."""
        return [key for key in self._scene_keys(turn) if self.picture("szenen", key)]

    @staticmethod
    def _scene_keys(turn: str) -> list[str]:
        return [turn, *(f"{turn}-{number}" for number in range(2, MAX_SCENES + 1))]

    def scene(self, turn: str, fields: dict) -> bool:
        """One moment of the story (decision 346), or what the player's own words say (387), beside the pictures the turn
        has. The player asked for it: tried also after a failure. One at a time."""
        waiting = self.busy()
        keys = self._scene_keys(turn)
        free = [key for key in keys if not self.picture("szenen", key)]
        return bool(free) and not any(("szenen", key) in waiting for key in keys) and self.ask("szenen", free[0], again=True, fields=fields)

    def ask(self, kind: str, key: str, prompt: str = "", *, again: bool = False, fields: dict | None = None) -> bool:
        """Queue a picture; False when there is nothing to do (off, painted, waiting, ComfyUI down, given up)."""
        if not COMFY_URL or kind not in KINDS:
            return False
        prompt = prompt or prompt_for(kind, fields or {})
        with self.lock:
            wish = (kind, key)
            if wish in self.waiting or len(self.waiting) >= MAX_WAITING:
                return False
            if not again and (self.picture(kind, key) or self.tries.get(wish, 0) >= MAX_TRIES or self.now() < self.down_until):
                return False
            self.waiting.add(wish)
            self.wishes.put(Wish(kind, key, prompt, random.randrange(1, 2**48), fields))
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._work, name="pictures", daemon=True)
                self.thread.start()
        return True

    def again(self, kind: str, key: str) -> bool:
        """Paint a picture once more with a new seed, from today's portrait or place prompt (decision 303); a picture
        painted before the fields were kept uses the prompt it was painted from."""
        about = self.about(kind, key)
        prompt = about.get("prompt")
        fields = about["fields"] if isinstance(about.get("fields"), dict) else None
        if fields is not None:
            try:
                prompt = prompt_for(kind, fields)
            except (KeyError, IndexError, ValueError):
                pass
        return bool(prompt) and self.ask(kind, key, prompt, again=True, fields=fields)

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
                self.painted += 1
                self.last_problem = ""
            except (OSError, PictureError, ValueError, KeyError) as error:
                self.last_problem = f"{wish.kind}/{wish.key}: {error}"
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

    def _call(self, path: str, body: dict | None = None, timeout: float = 20) -> bytes:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(COMFY_URL.rstrip("/") + path, data=data,
                                         headers={"Content-Type": "application/json"} if data else {})
        with self.open(request, timeout=timeout) as answer:
            return answer.read()

    def paint(self, wish: Wish) -> Path:
        graph = fill(WORKFLOW, {"prompt": wish.prompt, "seed": wish.seed, **_size(wish.kind)})
        sent = json.loads(self._call("/prompt", {"prompt": graph, "client_id": "valarrp"}))
        prompt_id = sent.get("prompt_id")
        if not prompt_id:
            raise PictureError(f"ComfyUI refused the workflow: {str(sent.get('error') or sent)[:300]}")
        started = self.now()
        while True:
            history = json.loads(self._call(f"/history/{prompt_id}")).get(prompt_id) or {}
            status = history.get("status") or {}
            if status.get("status_str") == "error":
                raise PictureError("ComfyUI stopped with an error: " + str(status.get("messages", ""))[-300:])
            images = [i for out in (history.get("outputs") or {}).values() for i in out.get("images", [])]
            if status.get("completed") and images:
                break
            if status.get("completed"):
                raise PictureError("The workflow made no picture.")
            if self.now() - started > TIMEOUT:
                raise PictureError("No picture after five minutes.")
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
            {"prompt": wish.prompt, "seed": wish.seed, "at": time.strftime("%Y-%m-%d %H:%M"), "file": image["filename"],
             **({"fields": wish.fields} if wish.fields else {})},
            ensure_ascii=False, indent=1), encoding="utf-8")
        return target
