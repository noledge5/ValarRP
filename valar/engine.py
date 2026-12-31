"""The engine room (decision 301): every text the code sends to a model or shows in its own words, every number and
switch the code decides by, and the world's data files, each with the author's own version beside the built-in one,
and notes for Claude on any of them.

The author's versions live in the data folder (DATEN/werkstatt), never in the image: an update keeps them, and "back
to built-in" restores the shipped one. The engine room never touches the game state. It sets texts and numbers in the
modules that read them at call time, so a change applies from the next turn; the data files (rules.yaml,
content.yaml) are read once at the start and apply after a restart.

Layout of DATEN/werkstatt: texts/<key>.txt (own texts), data/<file> (own data files, read by valar.setting),
rules.json (own values), notes.json (notes for Claude), history/ (every replaced version), base/<key>.txt (the built-in
version the author's own was written beside, decision 410).
"""

from __future__ import annotations

import hashlib
import importlib
import json
import re
import string
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

import yaml
from pydantic import ValidationError

from valar import setting, textdiff, texts

ROOM_DIR = "werkstatt"
MAX_TEXT = 400_000  # characters; content.yaml is about 60 000
MAX_NOTE = 4000
MAX_NOTES = 500
MAX_WORDS = 300
MAX_LINES, LINE_CHARS = 40, 160  # sentences in a list of them (400)
HISTORY_KEPT = 20  # earlier versions kept per text
RETURNED = "returned.json"  # which of `ASKED_BACK` are done
# where the author asked for the built-in version again: at the next start, once, and their own is kept in the history. What they
# write after that stays (decision 399)
ASKED_BACK = {"399": ("prompt.storyteller", "prompt.world")}
GENERAL = "general"  # a note about nothing in particular
WORD = re.compile(r"[^\W\d_][\w' -]{0,40}")
TICK = chr(96)  # a backtick, for code in the Markdown export


@dataclass
class Text:
    """A text the author can rewrite: a prompt, a message of the code, or a data file."""

    key: str
    title: str
    group: str
    about: str
    decisions: str
    builtin: Callable[[], str]
    put: Callable[[str | None], None] | None  # into the modules (None: back to built-in); None: a data file
    check: Callable[[str], str | None] = lambda text: None  # why it cannot be used, or None
    lines: bool = False  # one entry per line
    file: str = ""  # a data file of the setting, read at the start

    @property
    def restart(self) -> bool:
        return self.put is None


@dataclass
class Knob:
    """A number, switch or word list the code decides by."""

    key: str
    title: str
    group: str
    about: str
    decisions: str
    targets: tuple[tuple[str, str], ...]  # (module, attribute), all set to the same value
    kind: str  # "int", "bool", "words", "lines", "line" or "url"
    low: int = 0
    high: int = 10_000
    after: tuple[str, str] | None = None  # (module, function) to call after setting
    default: Any = field(default=None)

    def __post_init__(self) -> None:
        module, attribute = self.targets[0]
        self.default = getattr(importlib.import_module(module), attribute)


# --- the texts ---


def _attribute(module: str, attribute: str, lines: bool = False) -> tuple[Callable[[], str], Callable[[str | None], None]]:
    mod = importlib.import_module(module)
    original = getattr(mod, attribute)

    def builtin() -> str:
        return "\n".join(original) if lines else original

    def put(value: str | None) -> None:
        if value is None:
            setattr(mod, attribute, original)
        else:
            setattr(mod, attribute, tuple(line.strip() for line in value.splitlines() if line.strip()) if lines else value)

    return builtin, put


def _story_prompt() -> tuple[Callable[[], str], Callable[[str | None], None]]:
    from valar import turn_pipeline

    def builtin() -> str:
        return turn_pipeline.PROMPT_PATH.read_text(encoding="utf-8").strip()

    def put(value: str | None) -> None:
        turn_pipeline.PROMPT_TEXT = value

    return builtin, put


def _world() -> tuple[Callable[[], str], Callable[[str | None], None]]:
    from valar import turn_pipeline

    def put(value: str | None) -> None:
        turn_pipeline.WORLD_TEXT = value

    return (lambda: setting.SETTING.world), put


_MESSAGES = dict(texts.TEXTS)  # as shipped


def _message(key: str) -> tuple[Callable[[], str], Callable[[str | None], None]]:
    def put(value: str | None) -> None:
        texts.TEXTS[key] = _MESSAGES[key] if value is None else value
        if key == "announce":  # read once at import by the turn pipeline
            from valar import turn_pipeline
            turn_pipeline.ANNOUNCE = texts.TEXTS[key]

    return (lambda: _MESSAGES[key]), put


def _fields(text: str) -> set[str] | None:
    try:
        return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
    except ValueError:
        return None


def _check_message(key: str) -> Callable[[str], str | None]:
    def check(value: str) -> str | None:
        fields = _fields(value)
        if fields is None:
            return "A brace that is not a placeholder: write {{ and }} for a brace of its own."
        allowed = _fields(_MESSAGES[key]) or set()
        unknown = fields - allowed
        if unknown:
            return ("Unknown placeholder: " + ", ".join("{" + f + "}" for f in sorted(unknown)) + ". Only these can be"
                    " filled: " + (", ".join("{" + f + "}" for f in sorted(allowed)) or "none"))
        return _not_empty(value)
    return check


def _check_yaml(file_name: str) -> Callable[[str], str | None]:
    def check(value: str) -> str | None:
        try:
            data = yaml.safe_load(value)
        except yaml.YAMLError as error:
            return f"Not valid YAML: {error}"
        try:
            if file_name == "rules.yaml":
                setting.RulesData.model_validate(data)
            else:
                from valar.content import Content
                Content.model_validate(data)
        except ValidationError as error:
            return f"Does not fit the shape the code reads: {error}"[:3000]
        return None
    return check


def _not_empty(value: str) -> str | None:
    return None if value.strip() else "Empty. To use the built-in text, choose Back to built-in."


def _texts() -> dict[str, Text]:
    items = [
        Text("prompt.storyteller", "The storyteller", "Prompts",
             "The system prompt of every turn: who the model is, how it tells, how the world answers, when it asks for a"
             " roll. {world} is filled with the world text and {language} with the language, English.",
             "252 and every decision since that changed it, recently 294, 295, 299", *_story_prompt(), check=_not_empty),
        Text("prompt.world", "The world in a few lines", "Prompts",
             "What the storyteller knows of the world before anything else; it goes where the storyteller prompt says"
             " {world}.", "252, 291, 298", *_world()),
        Text("prompt.forms", "The change forms", "Prompts",
             "The list in every turn's task of the changes the model may ask for, one form per line. Reword them freely;"
             " a new type or field needs code (leave a note for Claude). A form whose type the code does not know is"
             " ignored.", "252 and the decisions of each change", *_attribute("valar.turn_pipeline", "CHANGE_FORMS", True),
             check=_not_empty, lines=True),
        Text("prompt.roll_form", "The roll form", "Prompts",
             "How the model asks for a roll, in every turn's task. Reword freely; new fields need code.",
             "233, 296, 298", *_attribute("valar.turn_pipeline", "ROLL_FORM"), check=_not_empty),
        Text("prompt.die_decides", "The die is asked for", "Prompts",
             "In the task when the player's words are plainly a matter for the die. {why} is the reason the code saw.", "377",
             *_attribute("valar.turn_pipeline", "DIE_DECIDES"), check=_not_empty),
        Text("prompt.die_weighed", "Is the die asked for?", "Prompts",
             "In the task when the code cannot tell: the storyteller settles it before the story.", "377",
             *_attribute("valar.turn_pipeline", "DIE_WEIGHED"), check=_not_empty),
        Text("prompt.journey", "A far way", "Prompts",
             "In the task when the player's words set out for a far place. {place} is its name, {told} the distance and times.",
             "376", *_attribute("valar.turn_pipeline", "JOURNEY"), check=_not_empty),
        Text("prompt.weeks", "Weeks that pass at once", "Prompts",
             "In the task when the player's words let a longer time pass (\"I study until the holidays\"). The code has settled what the time"
             " brought; the storyteller only sums it up. {span} is how long, {weekday} and {season} the morning it ends on, {place} where"
             " the character wakes.", "393", *_attribute("valar.turn_pipeline", "WEEKS_TASK"), check=_not_empty),
        Text("prompt.library", "From the library", "Prompts",
             "The heading over the entries of the world that the player's words touch: how the storyteller may use them, and"
             " what people know. It must stay one line and begin with \"From the library\": the page of the turns finds it by that.", "371, 385", *_attribute("valar.context", "LIBRARY"),
             check=lambda text: _not_empty(text) or ("One line only." if "\n" in text.strip() else None if text.startswith("From the library")
                                                     else "It must begin with: From the library")),
        Text("prompt.tidings", "News of the realms", "Prompts",
             "The heading over what people speak of when something has happened in the realms. {news} is filled with it.", "374, 386",
             *_attribute("valar.context", "TIDINGS"), check=lambda text: None if "{news}" in text else "It needs {news}."),
        Text("prompt.unwritten", "Nothing is written about it", "Prompts",
             "Told to the storyteller when the player asks for something of the world that stands in no entry.", "370, 385",
             *_attribute("valar.librarian", "UNWRITTEN"), check=_not_empty),
        Text("prompt.outcome_task", "Telling a roll's outcome", "Prompts",
             "The instruction in the task after the die has spoken, before the code's result.", "233",
             *_attribute("valar.turn_pipeline", "OUTCOME_TASK"), check=_not_empty),
        Text("prompt.opening_task", "The opening", "Prompts",
             "The instruction for the first scene of a new game, after the code has named where it plays.", "218",
             *_attribute("valar.turn_pipeline", "OPENING_TASK"), check=_not_empty),
        Text("prompt.brief", "How much is told: usually", "Prompts",
             "Stands right before the player's words in every turn: how long the story is as a rule.", "366",
             *_attribute("valar.turn_pipeline", "BRIEF"), check=_not_empty),
        Text("prompt.closer", "How much is told: when the player looks", "Prompts",
             "The same place, when the player looks around, examines something or comes to a place for the first time.",
             "366", *_attribute("valar.turn_pipeline", "CLOSER"), check=_not_empty),
        Text("prompt.ideas", "What the player might say or do next", "Prompts",
             "In the task of every turn: how the storyteller writes the suggestions under the story, out of its last lines.", "414",
             *_attribute("valar.nexts", "TASK"), check=_not_empty),
        Text("prompt.night", "The night", "Prompts",
             "The system prompt of the night: what the world does while the character sleeps (word that travels, what"
             " people decide, who is summoned).", "295, 298", *_attribute("valar.night", "PROMPT"), check=_not_empty),
        Text("prompt.days", "The diary", "Prompts",
             "The system prompt that sums up a finished day for the memory of later turns.", "280",
             *_attribute("valar.days", "PROMPT"), check=_not_empty),
        Text("prompt.chapter", "The long memory", "Prompts",
             "The system prompt that retells the story so far once the older days no longer fit into a turn, and says"
             " which lasting facts still hold.", "315", *_attribute("valar.days", "CHAPTER_PROMPT"), check=_not_empty),
    ]
    from valar import pictures
    items += [
        Text("pictures.sight", "What the character sees", "Pictures",
             "The system prompt for Paint this scene: the model reads the last three turns and says what stands before the"
             " character's eyes at the end of the newest. Its words become {sight} in the prompt for the picture. One short call for"
             " a scene, kept with the turn.", "415", *_attribute("valar.scene", "SIGHT_PROMPT"), check=_not_empty),
        Text("pictures.look", "How scenes and places look", "Pictures",
             "Stands at the end of the prompts for a scene, a place and a picture in your own words, as {look}: the kind of film they"
             " could come from.", "415", *_attribute("valar.pictures", "LOOK"), check=_not_empty),
        Text("pictures.magic", "Magic in pictures of the college", "Pictures",
             "Filled in for {magic} in scenes and places of the college: which small signs of magic may be seen there.", "415",
             *_attribute("valar.pictures", "MAGIC"), check=_not_empty),
        Text("pictures.magic_away", "Magic in pictures of the world outside", "Pictures",
             "Filled in for {magic} everywhere else.", "415", *_attribute("valar.pictures", "MAGIC_AWAY"), check=_not_empty),
        Text("pictures.period", "The world in every picture", "Pictures",
             "Stands before every prompt with people or a place: clothes, buildings, light and things of Valar, so that nothing modern"
             " comes in. Say what is to be seen: naming modern things to forbid them rather brings them in.", "403, 415",
             *_attribute("valar.pictures", "PERIOD"), check=_not_empty),
        Text("pictures.portrait", "A portrait", "Pictures",
             "The text ComfyUI paints a person from: {name}, {role} (what they are, e.g. teacher, student) and"
             " {description} (as the game knows them) are filled in. Already painted portraits stay; Paint again on the"
             " pictures page paints one from this text as it is now.", "302, 303", *_attribute("valar.pictures", "PORTRAIT_PROMPT"),
             check=pictures.check_prompt("leute")),
        Text("pictures.place", "A place", "Pictures",
             "The text ComfyUI paints a place from: {name}, {within} (the larger place it belongs to), {description}, {magic} and"
             " {look}.", "302, 303, 415", *_attribute("valar.pictures", "PLACE_PROMPT"), check=pictures.check_prompt("orte")),
        Text("pictures.scene", "A scene", "Pictures",
             "The text ComfyUI paints a moment from, when you choose Paint this scene under a turn: {sight} (what your character"
             " sees at the end of it), {people} (up to three of whom it names, with their looks), {place}, {description} (of the"
             " place), {light} (by the hour), {magic} and {look}. {moment} is the same as {sight}, and {character} is yours, for"
             " versions from before.", "346, 415",
             *_attribute("valar.pictures", "SCENE_PROMPT"), check=pictures.check_prompt("szenen")),
        Text("pictures.words", "A picture in your own words", "Pictures",
             "The text ComfyUI paints from when you write under a turn what you want to see: {words}, {place} and {light} (of the"
             " turn), {people} (up to three you name, with their looks), {magic} and {look}.", "387, 415",
             *_attribute("valar.pictures", "WORDS_PROMPT"), check=pictures.check_prompt("worte")),
        Text("pictures.world", "A creature, a plant, a thing or a landscape", "Pictures",
             "The text ComfyUI paints an entry of the world from: {name}, {what} (e.g. creature, plant) and {description}.", "387",
             *_attribute("valar.pictures", "WORLD_PROMPT"), check=pictures.check_prompt("welt")),
        Text("pictures.workflow", "The ComfyUI workflow", "Pictures",
             "ComfyUI's API format (in ComfyUI: Workflow, Export (API)), pasted whole. Placeholders: \"{prompt}\" in the"
             " text node, and \"{seed}\", \"{width}\", \"{height}\", \"{out_width}\", \"{out_height}\" as whole"
             " values. The first picture it saves is kept; a WebP keeps the data folder small.", "302",
             *_attribute("valar.pictures", "WORKFLOW"), check=pictures.check_workflow),
        Text("pictures.scene_workflow", "The workflow for scenes that follow pictures", "Pictures",
             "Paint this scene sends along the pictures of the place and of up to three people in it. The built-in workflow is"
             " Ideogram 4.6 and needs ComfyUI 0.48 or newer and three files: ideogram_4.6_int8_convrot.safetensors in"
             " models/diffusion_models, from"
             " huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy (sign in there and accept the terms: not for commercial use);"
             " qwen3vl_8b_int8_convrot.safetensors in models/text_encoders, from huggingface.co/Comfy-Org/Qwen3-VL; and"
             " flux2-vae.safetensors in models/vae, from huggingface.co/Comfy-Org/flux2-dev. Until they are there, a scene is"
             " painted by the workflow above, without the pictures, and the reason stands under it. Placeholders as above, and \"{image1}\" to \"{image4}\" as"
             " the image of the Load Image nodes: the place first, then the people; nodes without a picture are left out, also all of them."
             " A workflow with fewer Load Image nodes gets"
             " fewer pictures. Beside each name in the prompt the game writes the number of its picture: Ida (image 2).", "403",
             *_attribute("valar.pictures", "REFERENCE_WORKFLOW"), check=pictures.check_references),
        Text("pictures.place_reference", "What a scene keeps of the place", "Pictures",
             "Added to the prompt when the picture of the place is sent along: {number} is its number, {name} the place.", "403",
             *_attribute("valar.pictures", "PLACE_REFERENCE"), check=pictures.check_prompt("vorlage")),
        Text("pictures.person_reference", "What a scene keeps of a person", "Pictures",
             "Added to the prompt for each person whose picture is sent along: {number} and {name}.", "403",
             *_attribute("valar.pictures", "PERSON_REFERENCE"), check=pictures.check_prompt("vorlage")),
    ]
    for key in sorted(_MESSAGES):
        items.append(Text(f"message.{key}", key.replace("_", " ").capitalize(), "Messages",
                          "A sentence the code writes itself, to the player or to the model. Words in braces are filled"
                          " by the code and must stay as they are.", "242, 254", *_message(key),
                          check=_check_message(key)))
    for file_name in setting.OWN_DATA:
        about = ("The rules data: attributes, skills, difficulties, the coins, magic and formulas." if file_name == "rules.yaml"
                 else "The world's data: places, ways, people, the timetable, Circles, threads, start kits. Add and"
                      " reword freely; renaming or removing a place or person the running game uses can break it.")
        items.append(Text(f"data.{file_name.split('.')[0]}", file_name, "Data (after a restart)", about, "241, 249, 254",
                          (lambda name=file_name: setting.builtin_data(name)), None, check=_check_yaml(file_name),
                          file=file_name))
    return {item.key: item for item in items}


# --- the rules ---


def _knobs() -> dict[str, Knob]:
    T, Rz, N, C, Ru, D = "valar.turn_pipeline", "valar.resolve", "valar.night", "valar.context", "valar.rules", "valar.days"
    hands, points, law, night, sees, turn = ("Hands and violence", "Points and standing", "The law and money",
                                             "The night", "What the storyteller sees", "A turn")
    words, world = (T, "rebuild_acts"), "The realms"
    P = "valar.pictures"
    items = [
        Knob("rule.comfy_url", "ComfyUI's address", "Pictures",
             "Where the game asks for pictures, e.g. http://192.168.1.179:8188 (the PC in the home network; the"
             " Synology does not reach Tailscale addresses). Empty: no pictures.", "302", ((P, "COMFY_URL"),), "url"),
        Knob("rule.scene_references", "Scenes follow the pictures of the place and the people", "Pictures",
             "On: Paint this scene sends those pictures along, so that a face and a room stay the same; the workflow for it is among"
             " the texts, Pictures. Off: scenes are painted from words alone, by the workflow of all other pictures.", "403", ((P, "REFERENCES"),), "bool"),
        Knob("rule.scene_sight", "The model says what is seen", "Pictures",
             "On: Paint this scene first has the language model read the last three turns and say what stands before the character's"
             " eyes (the text What the character sees). Off: the story's last sentences stand for it, without a call.", "415",
             (("valar.scene", "LOOKS"),), "bool"),
        Knob("rule.own_pictures_first", "Your ComfyUI's pictures first", "Pictures",
             "The written people and places come with fixed pictures. On: your ComfyUI paints them too, and its picture is"
             " shown instead as soon as there is one. Off: ComfyUI paints only who and what the game invented.", "345",
             (("valar.webview", "OWN_FIRST"),), "bool"),
        Knob("rule.big_rolls", "Weighty rolls fill the page", "Pictures",
             "When someone rolls against the character, something can be lost, or magic is drawn raw or beyond the charge"
             " held, the roll stands on a page of its own with the scene and who is there. Off: always the small sheet.", "387",
             (("valar.webview", "BIG_ROLLS"),), "bool"),
        Knob("rule.ideas", "Suggestions under the story", turn, "Two or three things to say or do next, written by the storyteller out of the"
             " last lines. A tap only fills the field. Off: none are asked for, and a turn is ready a little sooner.", "414",
             (("valar.nexts", "ON"),), "bool"),
        Knob("rule.ways", "Choose how to go about a weighty roll", turn, "Before such a roll the player chooses: carefully, as said or all in; with"
             " magic also how much charge. Off: the roll is only rolled.", "389", (("valar.approach", "ON"),), "bool"),
        Knob("rule.careful_malus", "Carefully: off the roll", turn, "", "389", (("valar.approach", "CAREFUL_MALUS"),), "int", 0, 10),
        Knob("rule.careful_reach", "Carefully: missed by so much and still broken off", turn, "Nothing won, nothing lost.", "389",
             (("valar.approach", "CAREFUL_REACH"),), "int", 0, 19),
        Knob("rule.all_in_bonus", "All in: on the roll", turn, "", "389", (("valar.approach", "ALL_IN_BONUS"),), "int", 0, 10),
        Knob("rule.all_in_hours", "All in: tired as if awake so many hours longer", turn, "", "389",
             (("valar.approach", "ALL_IN_HOURS"),), "int", 0, 24),
        Knob("rule.charge_bonus", "A point of charge more: on the roll", turn, "", "389", (("valar.approach", "CHARGE_BONUS"),), "int", 0, 10),
        Knob("rule.moving_places", "Moving places", "Pictures",
             "A few places move silently when the character arrives. A device set to less motion shows the still picture"
             " anyway.", "345", (("valar.webview", "FILMS"),), "bool"),
        Knob("rule.portrait_px", "Portrait size (pixels)", "Pictures", "The side of a portrait as kept.", "302",
             ((P, "PORTRAIT_PX"),), "int", 64, 1024),
        Knob("rule.place_px", "Place picture width (pixels)", "Pictures", "", "302", ((P, "PLACE_PX"),), "int", 128, 1920),
        Knob("rule.hands_to_body", "A hand on someone is rolled on the body", hands,
             "A roll the model opens on a word skill for an act of the hands is moved to the body skill.", "299",
             ((T, "HANDS_TO_BODY"),), "bool"),
        Knob("rule.hands_no_favour", "Success at a wrong act wins no favour", hands,
             "Whoever the character lays hands on never thinks better of them for it, thinks worse once it is settled,"
             " and tells no secret for it.", "299", ((T, "HANDS_NO_FAVOUR"),), "bool"),
        Knob("rule.hands_answer", "Those in charge answer an assault", hands,
             "A teacher or prefect present takes Circle points for an assault when nobody else did, and nobody gives"
             " points in that reply.", "299", ((T, "HANDS_ANSWER"),), "bool"),
        Knob("rule.hands_points", "Points taken for an assault", hands, "How many Circle points the backstop takes.",
             "299", ((T, "HANDS_POINTS"),), "int", 0, 100),
        Knob("rule.foot_km", "A day on foot (km)", "The road", "The usual day; a told journey is checked against it. The words for the storyteller stand in the world page Travelling.", "376", (("valar.travel", "FOOT_KM"),), "int", 5, 80),
        Knob("rule.cart_km", "A day by cart (km)", "The road", "", "376", (("valar.travel", "CART_KM"),), "int", 5, 80),
        Knob("rule.horse_km", "A day on horseback (km)", "The road", "", "376", (("valar.travel", "HORSE_KM"),), "int", 10, 150),
        Knob("rule.coach_km", "A day by mail coach (km)", "The road", "With changed horses.", "376", (("valar.travel", "COACH_KM"),), "int", 10, 250),
        Knob("rule.ship_km", "A day by ship (km)", "The road", "Told to the storyteller.", "376", (("valar.travel", "SHIP_KM"),), "int", 20, 400),
        Knob("rule.broom_km", "A day by broom (km)", "The road", "", "376", (("valar.travel", "BROOM_KM"),), "int", 1, 200),
        Knob("rule.die_examples", "These needed a roll", "The die",
             "What you sent back in play with “That needed a roll”, one in a line, the newest last. The storyteller reads the last six of them beside its rule.",
             "400", (("valar.dice", "EXAMPLES"),), "lines"),
        Knob("rule.die_by_code", "The code decides first whether the die falls", "The die",
             "0: the storyteller decides by its rule 16. 1: the two lists below decide it wherever they fit, as before decision 400. An attack, a theft and magic always bring a roll.",
             "377, 400", (("valar.dice", "CODE_DECIDES"),), "int", 0, 1),
        Knob("rule.cards_on_demand", "Rules for rare things only when they come up", "What the storyteller sees",
             "1: the forms for a loan, a sentence of the law, a duel and other rare things stand in the storyteller's task only when the words or the state"
             " call for them. 0: all of them in every turn.", "400", (("valar.cards", "ON_DEMAND"),), "int", 0, 1),
        Knob("rule.die_words", "Words the die decides", "The die",
             "Only with the switch above. What the character does begins with one of these: always a roll. The first words of the act (sneak past, lie to).",
             "377", (("valar.dice", "DARES"),), "words", after=("valar.dice", "rebuild")),
        Knob("rule.plain_words", "Everyday doings", "The die",
             "Only with the switch above. Every act of the sentence begins with one of these and nothing weighty stands beside it: never a roll.", "377",
             (("valar.dice", "PLAIN"),), "words", after=("valar.dice", "rebuild")),
        Knob("rule.harm_words", "Words for a blow", hands,
             "Words that make an act an assault whatever the die says. List every form (slap, slaps, slapped).", "299",
             ((T, "HARM_WORDS"),), "words", after=words),
        Knob("rule.not_blows", "Phrases that only look like blows", hands, "Never an assault (hit on, strike up).",
             "299", ((T, "NOT_BLOWS"),), "words", after=words),
        Knob("rule.touch_words", "Words for a touch", hands,
             "A touch is wrong only when it was rolled against the person or lands on an intimate place.", "299",
             ((T, "TOUCH_WORDS"),), "words", after=words),
        Knob("rule.intimate_words", "Intimate places", hands, "A touch here is an assault without a roll.", "299",
             ((T, "INTIMATE_WORDS"),), "words", after=words),
        Knob("rule.body_skill", "The body skill", hands, "The skill an act of the hands is moved to.", "299",
             ((T, "BODY_SKILL"),), "line"),
        Knob("rule.word_skills", "Word skills", hands, "Skills for words meant to change a mind; never for hands.",
             "299", ((T, "WORD_SKILLS"),), "words"),
        Knob("rule.confession_skills", "Skills that can win a secret", hands,
             "A success on one of these against someone makes them tell a secret, when the player's words were after something hidden.", "239, 299, 400",
             ((T, "CONFESSION_SKILLS"),), "words"),
        Knob("rule.library_found", "Entries the librarian finds", sees,
             "At most this many entries of the world come into a turn because the player's words mean them; those named come beside them.",
             "385", (("valar.librarian", "LIMIT"),), "int", 0, 12),
        Knob("rule.learned", "Skill from which one knows a subject", sees,
             "Who has this much of a skill knows the entries it teaches (Beast Lore: the beasts), wherever they come from.", "371, 385",
             (("valar.knowing", "LEARNED"),), "int", 1, 100),
        Knob("rule.hearsay_false", "False hearsay (percent)", sees,
             "How much of what people only have from hearsay is wrong in one thing.", "371, 385", (("valar.knowing", "WRONG"),), "int", 0, 100),
        Knob("rule.points_per_change", "Most points at once", points,
             "The most a teacher or prefect gives or takes in one go.", "256", ((Rz, "POINTS_PER_CHANGE"),), "int", 1, 500),
        Knob("rule.talk_points", "Points that get talked about", points,
             "A gain or loss of this many points at once is talked about in the school.", "267",
             ((Rz, "TALK_POINTS"),), "int", 1, 500),
        Knob("rule.talk_lifts_up_to", "Talk alone lifts an attitude while it is at most", points,
             "Without a success or a gift, talk makes someone think better of the character only up to here"
             " (-2 to 2).", "252", ((T, "TALK_LIFTS_UP_TO"),), "int", -2, 2),
        Knob("rule.max_fine", "Highest fine (Pfennig)", law, "200 is two Gulden.", "298", ((Rz, "MAX_FINE"),), "int",
             1, 100_000),
        Knob("rule.max_stocks_hours", "Longest time in the stocks (hours)", law, "", "298",
             ((Rz, "MAX_STOCKS_HOURS"),), "int", 1, 168),
        Knob("rule.max_cell_hours", "Longest time in the cell (hours)", law, "", "298", ((Rz, "MAX_CELL_HOURS"),),
             "int", 1, 24 * 60),
        Knob("rule.cell_hours_per_groschen", "Cell hours for each Groschen not paid", law, "", "298",
             ((Rz, "CELL_HOURS_PER_GROSCHEN"),), "int", 0, 168),
        Knob("rule.max_debt_days", "A loan is due within (days)", law, "", "297", ((Rz, "MAX_DEBT_DAYS"),), "int",
             1, 1000),
        Knob("rule.max_interest", "At most this many times what was lent is owed", law, "", "297",
             ((Rz, "MAX_INTEREST"),), "int", 1, 20),
        Knob("rule.night_talk", "Word passed on per night", night, "", "295", ((N, "MAX_TALK"),), "int", 0, 20),
        Knob("rule.night_states", "People who change their mind per night", night, "", "295", ((N, "MAX_STATES"),),
             "int", 0, 20),
        Knob("rule.school_binds", "The college insists on its timetable", points,
             "Off: lessons, meals and curfew go on without the character and have no effect on whoever stays away. On: missed lessons count as absences,"
             " three demerits bring a detention, the caretaker's patrol is a roll after curfew, and a night away is noticed.", "404",
             (("valar.schedule", "BINDS"),), "bool"),
        Knob("rule.night_summons", "Summons per night", night, "", "295", ((N, "MAX_SUMMONS"),), "int", 0, 5),
        Knob("rule.public_witnesses", "Witnesses that make a deed school news", night,
             "A deed this many saw may reach the whole school in one night.", "295", ((N, "PUBLIC_WITNESSES"),), "int",
             1, 50),
        Knob("rule.max_facts", "Notes of the story shown each turn", sees, "", "158", ((C, "MAX_FACTS"),), "int", 0, 50),
        Knob("rule.max_heard", "What a person has heard of the character", sees, "Lines per person, newest.", "295",
             ((C, "MAX_HEARD"),), "int", 0, 20),
        Knob("rule.max_seen_deeds", "What a person saw the character do", sees, "Deeds per person.", "294",
             ((C, "MAX_SEEN_DEEDS"),), "int", 0, 20),
        Knob("rule.npc_memory", "Lines of what passed between the character and a person", sees, "", "",
             ((Ru, "MAX_NPC_MEMORY_SHOWN"),), "int", 0, 20),
        Knob("rule.catch_up_minutes", "Apart this long, the storyteller tells how a person moved on (minutes)", sees, "",
             "294", ((C, "CATCH_UP_MINUTES"),), "int", 0, 100_000),
        Knob("rule.crowd", "A crowd is more people than", sees,
             "In a crowd a thread's person counts only when named.", "", ((C, "CROWD"),), "int", 1, 100),
        Knob("rule.max_stories", "Storylines named in the state", sees, "", "361", ((C, "MAX_STORIES_SHOWN"),), "int", 0, 40),
        Knob("rule.max_founded", "Places grown in play among the far places", sees, "", "361", ((C, "MAX_FOUNDED_AFIELD"),),
             "int", 0, 100),
        Knob("rule.max_afield", "Far places named in the state", sees, "", "298", ((C, "MAX_AFIELD"),), "int", 0, 100),
        Knob("rule.near_km", "Sleeping towns are named round about (km)", sees, "The continent's towns sleep until somebody names them; the storyteller hears of the nearest.", "382",
             (("valar.continent", "NEAR_KM"),), "int", 0, 300),
        Knob("rule.near_shown", "Sleeping towns named round about", sees, "", "382", (("valar.continent", "NEAR_SHOWN"),), "int", 0, 40),
        Knob("rule.on_the_way", "Places named along a journey", sees, "", "382", (("valar.continent", "ON_THE_WAY"),), "int", 0, 20),
        Knob("rule.drift_days", "The realms move every so many game days", world, "0: the world stands still.", "374, 386",
             (("valar.drift", "EVERY_DAYS"),), "int", 0, 60),
        Knob("rule.drift_step", "The largest step of a condition", world, "Conditions go from 0 to 100. A larger step makes a wilder world:"
             " more wars, hungers and falls.", "374, 386", (("valar.drift", "STEP"),), "int", 1, 30),
        Knob("rule.drift_bad", "Something happens from this value down", world, "Dear bread, robbers, empty treasuries, unrest.", "374, 386",
             (("valar.drift", "BAD"),), "int", 16, 50),
        Knob("rule.drift_worse", "The worst happens from this value down", world, "Famine and closed roads; a ruler with half of it as hold is"
             " driven out.", "374, 386", (("valar.drift", "WORSE"),), "int", 0, 15),
        Knob("rule.drift_war", "War between neighbours from this value down", world, "It ends when the value has climbed to 34 again.", "374, 386",
             (("valar.drift", "WAR"),), "int", 0, 30),
        Knob("rule.drift_dear", "Dear food costs (percent)", world, "What food on the price list costs where bread is dear.", "374, 386",
             (("valar.drift", "DEAR"),), "int", 100, 1000),
        Knob("rule.drift_famine", "Food in a famine costs (percent)", world, "", "374, 386", (("valar.drift", "FAMINE"),), "int", 100, 2000),
        Knob("rule.deed_week", "What the character's deeds move in a week", world, "The most that all deeds of seven days together move one"
             " condition of a realm. 0: what the character does moves no realm.", "388", (("valar.drift", "DEED_WEEK"),), "int", 0, 100),
        Knob("rule.deed_small", "A deed without a roll moves", world, "With a roll won it is more: the harder the roll, the further.", "388",
             (("valar.drift", "DEED_SMALL"),), "int", 0, 20),
        Knob("rule.deed_topple", "A ruler falls at once to a roll won against", world, "The difficulty the roll must have had (hard 14, very"
             " hard 16, extreme 20); two less where there is unrest.", "388", (("valar.drift", "TOPPLE"),), "int", 8, 30),
        Knob("rule.decree", "A decree of the character's goes this far", world, "Points for whom it helps and from who pays, where the character rules;"
             " half by letter, half again where nobody obeys.", "391", (("valar.drift", "DECREE"),), "int", 1, 40),
        Knob("rule.decrees", "So many decrees stand at a time", world, "In one realm the character rules.", "391", (("valar.drift", "DECREES"),), "int", 1, 20),
        Knob("rule.final_hard", "The final examination without marks in the first year", world, "0 trivial, 3 hard, 6 beyond extreme. Every finished year"
             " makes it one step easier, good marks one, excellent ones two.", "392", (("valar.graduation", "HARDEST"),), "int", 0, 6),
        Knob("rule.offer_enough", "A power writes from so many points", world, "Its Circle 2, the marks it looks for 1 or 2, a distinction 2, people who"
             " speak for the character up to 2, deeds in the realm 2, the war 1.", "392", (("valar.graduation", "ENOUGH"),), "int", 0, 12),
        Knob("rule.offers", "Letters after school, at most", world, "0: no power writes.", "392", (("valar.graduation", "MOST"),), "int", 0, 7),
        Knob("rule.offer_days", "A letter stands open so many days", world, "", "392", (("valar.graduation", "LETTER_DAYS"),), "int", 1, 365),
        Knob("rule.weeks_most", "Days that pass at once, at most", world, "When the player's words let weeks pass (\"I study until the holidays\")."
             " A letter, an appointment, a debt or a war stops them earlier.", "393", (("valar.weeks", "MOST"),), "int", 7, 3360),
        Knob("rule.weeks_called", "Lessons in which the character is called on (percent)", world, "While weeks pass at once: a d20 each time, with a mark"
             " and what is learned from it. Whoever studies hard is called on half as often again.", "393", (("valar.weeks", "CALLED"),), "int", 0, 100),
        Knob("rule.weeks_harder", "Lessons get a step harder every so many school years", world, "Only while weeks pass at once.", "393",
             (("valar.weeks", "HARDER"),), "int", 1, 10),
        Knob("rule.weeks_practice_xp", "What a good week of practice brings", world, "Experience for the skill the player names, while weeks pass at once.", "393, 400",
             (("valar.weeks", "PRACTICE"),), "int", 0, 200),
        Knob("rule.news_km", "News travels so many km a day", world, "", "374, 386", (("valar.drift", "NEWS_KM"),), "int", 1, 500),
        Knob("rule.news_days", "People speak of it for so many days", world, "", "374, 386", (("valar.drift", "NEWS_DAYS"),), "int", 0, 365),
        Knob("rule.news_shown", "News of the realms named in the state", world, "0: the storyteller hears of them only when they are asked"
             " about.", "374, 386", (("valar.drift", "NEWS_SHOWN"),), "int", 0, 10),
        Knob("rule.summary_budget", "Tokens of earlier days in a prompt", sees, "", "280", ((D, "SUMMARY_BUDGET"),),
             "int", 0, 20_000),
        Knob("rule.lasting_budget", "Tokens of lasting facts in a prompt", sees, "", "280", ((D, "LASTING_BUDGET"),),
             "int", 0, 20_000),
        Knob("rule.thread_truth_after", "Clues on a hidden thread before its truth is in reach", sees, "", "262",
             ((Rz, "THREAD_TRUTH_AFTER"), (C, "TRUTH_AFTER")), "int", 0, 20),
        Knob("rule.max_hard", "Changes with consequences per turn", turn, "More are corrections.", "252",
             ((T, "MAX_HARD"),), "int", 1, 20),
        Knob("rule.max_lore", "Lines of lore kept per turn", turn, "", "289", ((T, "MAX_LORE"),), "int", 0, 10),
        Knob("rule.max_corrections", "Corrections shown per turn", turn, "", "", ((T, "MAX_CORRECTIONS"),), "int", 0, 20),
        Knob("rule.appointment_wait", "How long someone waits at an appointment (minutes)", turn, "", "265",
             ((Rz, "APPOINTMENT_MINUTES"),), "int", 0, 24 * 60),
        Knob("rule.appointment_ahead", "A lesson or meal the player names is waited for up to (minutes)", turn, "",
             "258", ((T, "APPOINTMENT_MINUTES"),), "int", 0, 48 * 60),
        Knob("rule.routine_needed", "A roll that needed at most this teaches nothing", turn, "Against grinding.", "",
             ((Ru, "ROUTINE_NEEDED"),), "int", 0, 20),
        Knob("rule.xp_per_dc", "Experience: so much for every point of the target number above 6", turn, "5: an average check (12) teaches 30, a very hard one (20) 70.",
             "400", ((Ru, "XP_PER_DC"),), "int", 1, 50),
        Knob("rule.xp_base", "Experience: the next skill point needs at least", turn, "", "400", ((Ru, "XP_BASE"),), "int", 1, 1000),
        Knob("rule.xp_per_skill", "Experience: and so much more for every point the skill has", turn, "2: a skill of 50 needs 130 for the next point.",
             "400", ((Ru, "XP_PER_SKILL"),), "int", 0, 100),
        Knob("rule.xp_failed", "Experience from a failed check (percent)", turn, "", "400", ((Ru, "XP_FAILED"),), "int", 0, 100),
        Knob("rule.xp_again", "Experience for the same skill again in the same scene (percent)", turn, "Magic always teaches in full: it costs charge.",
             "400", ((Ru, "XP_AGAIN"),), "int", 0, 100),
        Knob("rule.xp_leap", "A leap teaches so many times as much", turn, "The storyteller says when it is one.", "400", ((Ru, "XP_LEAP"),), "int", 1, 10),
        Knob("rule.xp_lesson", "Experience learned without a check", turn, "A lesson followed, a trick shown.", "400", ((Ru, "XP_LESSON"),), "int", 0, 500),
        Knob("rule.milestone_days", "A level from the story at most every so many days", turn, "", "400", ((Ru, "MILESTONE_DAYS"),), "int", 1, 365),
        Knob("rule.passive_base", "Passive checks: this plus the bonus", turn, "", "", ((Ru, "PASSIVE_BASE"),), "int",
             0, 30),
        Knob("rule.skill_ups_per_level", "Skill points per level", turn, "", "", ((Ru, "SKILL_UPS_PER_LEVEL"),), "int",
             1, 100),
    ]
    return {item.key: item for item in items}


TEXTS = _texts()
KNOBS = _knobs()
GROUPS = ("Prompts", "Pictures", "Messages", "Data (after a restart)")
URL = re.compile(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?(/[A-Za-z0-9._~\-/]*)?")


def label(key: str) -> str:
    """The title of an aspect for notes and pages."""
    if key == GENERAL:
        return "General"
    item = TEXTS.get(key) or KNOBS.get(key)
    return item.title if item else key


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")


def when(stamp: str) -> str:
    """A history stamp as a date for the page."""
    try:
        return datetime.strptime(stamp[:15], "%Y%m%d-%H%M%S").strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return stamp


def mark_of(text: str) -> str:
    """A short mark of a built-in version, for a form to say which one the author has seen (decision 410)."""
    return hashlib.sha256("\n".join(textdiff.lines_of(text)).encode()).hexdigest()[:16]


def shown(knob: Knob, value: Any) -> str:
    """A rule's value as the page shows it."""
    if knob.kind == "bool":
        return "on" if value else "off"
    if knob.kind == "words":
        return ", ".join(value)
    if knob.kind == "lines":
        return "\n".join(value)
    return str(value)


@dataclass(frozen=True)
class Newer:
    """The built-in version has moved on under the author's own (decision 410)."""

    before: str | None  # the built-in one the author's was written beside; None: from before the game kept it
    now: str
    changes: list[textdiff.Change]  # from `before` to `now`; without `before` from the author's to `now`
    carried: str | None  # the author's with those changes in it, where there is something to put in
    left: list[textdiff.Change]  # changes in lines the author changed too, not in `carried`


class Room:
    """The engine room of one data folder."""

    def __init__(self, data_dir: str | Path) -> None:
        self.dir = Path(data_dir) / ROOM_DIR
        self.lock = threading.Lock()
        self._waiting: list[str] | None = None  # `with_newer`, as last found

    # --- files ---

    def _text_path(self, key: str) -> Path:
        item = TEXTS[key]
        return self.dir / "data" / item.file if item.file else self.dir / "texts" / f"{key}.txt"

    def _write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".neu")
        temporary.write_text(text, encoding="utf-8", newline="\n")
        temporary.replace(path)
        self._waiting = None

    def _keep(self, key: str, text: str) -> None:
        folder = self.dir / "history" / key
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{_stamp()}.txt").write_text(text, encoding="utf-8", newline="\n")
        for old in sorted(folder.glob("*.txt"))[:-HISTORY_KEPT]:
            old.unlink(missing_ok=True)

    # --- texts ---

    def own_text(self, key: str) -> str | None:
        try:
            return self._text_path(key).read_text(encoding="utf-8")
        except OSError:
            return None

    # --- the built-in version under the author's own (decision 410) ---

    def _base_path(self, key: str) -> Path:
        return self.dir / "base" / f"{key}.txt"

    @staticmethod
    def builtin(key: str) -> str:
        return shown(KNOBS[key], KNOBS[key].default) if key in KNOBS else TEXTS[key].builtin()

    def _own(self, key: str) -> str | None:
        if key in TEXTS:
            return self.own_text(key)
        return shown(KNOBS[key], self.value(key)) if key in self.own_values() else None

    def _base(self, key: str) -> str | None:
        try:
            return self._base_path(key).read_text(encoding="utf-8")
        except OSError:
            return None

    def _settle(self, key: str) -> None:
        """The author's version stands beside the built-in one of today."""
        self._write(self._base_path(key), self.builtin(key))

    def _find_bases(self) -> None:
        """Own versions from before 410: where the history holds the built-in version of today, the author's was written over it."""
        before = {}
        for line in self.rule_history(limit=100_000):
            before.setdefault(line.get("key"), []).append(line.get("before"))
        for key in self.changed():
            if self._base(key) is None:
                now = self.builtin(key)
                kept = (self.version(key, stamp) for stamp in self.versions(key)) if key in TEXTS else before.get(key, ())
                if any(isinstance(text, str) and textdiff.same(text, now) for text in kept):
                    self._settle(key)

    def newer(self, key: str) -> Newer | None:
        """What changed in the built-in version since the author wrote theirs, and what putting it into theirs would give. None: nothing,
        or theirs has it already."""
        own = self._own(key)
        if own is None:
            return None
        now, base = self.builtin(key), self._base(key)
        if textdiff.same(own, now) or (base is not None and textdiff.same(base, now)):
            return None
        knob = KNOBS.get(key)
        if knob is None:
            if base is None:
                return Newer(None, now, textdiff.changes(own, now), None, [])
            carried, left = textdiff.carry(base, own, now)
            if textdiff.same(carried, own):
                return Newer(base, now, textdiff.changes(base, now), None, left) if left else None
            return Newer(base, now, textdiff.changes(base, now), carried, left)
        if knob.kind not in ("words", "lines"):  # from before 410: the built-in value stands beside it on the page anyway
            return Newer(base, now, [([base], [now])], None, []) if base is not None else None
        mark = ", " if knob.kind == "words" else "\n"
        mine, today, then = ([one for one in text.split(mark) if one] for text in (own, now, own if base is None else base))
        fresh = [one for one in today if one not in then and one not in mine]
        gone = [one for one in then if one not in today and one in mine] if base is not None else []  # without it: just the author's words
        if not fresh and not gone:
            return None
        carried = "\n".join([one for one in mine if one not in gone] + fresh) if base is not None else None
        return Newer(base, now, [(gone, fresh)], carried, [])

    def with_newer(self) -> list[str]:
        """The author's versions under which the built-in one has changed. Kept until something is saved: the game's page asks each turn."""
        if self._waiting is None:
            self._waiting = [key for key in self.changed() if self.newer(key)]
        return self._waiting

    def keep_mine(self, key: str) -> None:
        """The author has seen what changed and keeps theirs: silent until the built-in one changes again."""
        with self.lock:
            if self._own(key) is not None:
                self._settle(key)

    def take_newer(self, key: str) -> str | None:
        """A list of words or sentences: what came and went in the built-in one, put into the author's."""
        found = self.newer(key)
        problem = self.set_value(key, found.carried) if found and found.carried is not None else None
        if not problem:
            self.keep_mine(key)
        return problem

    def since(self, key: str) -> str | None:
        try:
            return datetime.fromtimestamp(self._text_path(key).stat().st_mtime, UTC).strftime("%Y-%m-%d %H:%M UTC")
        except OSError:
            return None

    def text(self, key: str) -> str:
        own = self.own_text(key)
        return own if own is not None else TEXTS[key].builtin()

    def save_text(self, key: str, value: str, seen: str = "") -> str | None:
        """The author's version. `seen`: the mark of the built-in one whose changes are in it (decision 410)."""
        item = TEXTS[key]
        value = value.replace("\r\n", "\n")
        if len(value) > MAX_TEXT:
            return f"Too long: at most {MAX_TEXT} characters."
        problem = item.check(value)
        if problem:
            return problem
        with self.lock:
            before = self.text(key)
            if self.own_text(key) is not None and seen == mark_of(item.builtin()):
                self._settle(key)
            if value.strip() == before.strip():
                return None
            if self.own_text(key) is None:
                self._settle(key)
            self._keep(key, before)
            self._write(self._text_path(key), value)
            if item.put is not None:
                item.put(value)
        return None

    def reset_text(self, key: str) -> None:
        item = TEXTS[key]
        with self.lock:
            own = self.own_text(key)
            if own is not None:
                self._keep(key, own)
                self._text_path(key).unlink(missing_ok=True)
                self._base_path(key).unlink(missing_ok=True)
                self._waiting = None
            if item.put is not None:
                item.put(None)

    def versions(self, key: str) -> list[str]:
        folder = self.dir / "history" / key
        return sorted((p.stem for p in folder.glob("*.txt")), reverse=True) if folder.is_dir() else []

    def version(self, key: str, stamp: str) -> str | None:
        if not re.fullmatch(r"\d{8}-\d{6}-\d{6}", stamp):
            return None
        try:
            return (self.dir / "history" / key / f"{stamp}.txt").read_text(encoding="utf-8")
        except OSError:
            return None

    def data_state(self, key: str) -> str:
        """Where a data file stands: "builtin", "own" (in use), "saved" (applies after a restart), "reset" (the
        built-in one returns after a restart) or "problem" (could not be used at this start)."""
        item = TEXTS[key]
        own = self.own_text(key)
        loaded = setting.OWN_LOADED.get(item.file)
        if item.file in setting.OWN_PROBLEMS and own is not None:
            return "problem"
        if own is None:
            return "reset" if loaded is not None else "builtin"
        return "own" if loaded is not None and loaded == own else "saved"

    # --- rules ---

    def own_values(self) -> dict[str, Any]:
        try:
            data = json.loads((self.dir / "rules.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {key: value for key, value in data.items() if key in KNOBS} if isinstance(data, dict) else {}

    def value(self, key: str) -> Any:
        own = self.own_values()
        if key not in own:
            return KNOBS[key].default
        parsed, problem = self.parse(key, self._raw(KNOBS[key], own[key]))
        return KNOBS[key].default if problem else parsed

    @staticmethod
    def _raw(knob: Knob, stored: Any) -> str:
        if knob.kind == "bool":
            return "an" if stored is True else "aus"
        if knob.kind in ("words", "lines"):
            return (", " if knob.kind == "words" else "\n").join(str(w) for w in stored) if isinstance(stored, list) else ""
        return str(stored)

    def parse(self, key: str, raw: str) -> tuple[Any, str | None]:
        knob = KNOBS[key]
        raw = raw.strip()
        if knob.kind == "bool":
            return raw in ("an", "on", "1", "true"), None
        if knob.kind == "int":
            try:
                number = int(raw)
            except ValueError:
                return None, "A whole number, please."
            if not knob.low <= number <= knob.high:
                return None, f"Between {knob.low} and {knob.high}."
            return number, None
        if knob.kind == "line":
            return (raw, None) if WORD.fullmatch(raw) else (None, "A single name.")
        if knob.kind == "url":
            return (raw.rstrip("/"), None) if not raw or URL.fullmatch(raw) else (None, "An address like http://192.168.1.179:8188, or empty.")
        if knob.kind == "lines":  # whole sentences, one in a line (decision 400)
            lines = dict.fromkeys(" ".join(re.sub(r"[^\w\s.,;:!?'’()-]", "", line).split())[:LINE_CHARS] for line in raw.splitlines())
            return tuple(line for line in lines if line)[-MAX_LINES:], None
        found = [w.strip() for w in re.split(r"[,\n]", raw) if w.strip()]
        seen: list[str] = []
        for word in found:
            if not WORD.fullmatch(word):
                return None, f"Not a word: {word!r}. Letters, spaces, hyphens and apostrophes only."
            if word.casefold() not in (s.casefold() for s in seen):
                seen.append(word)
        if len(seen) > MAX_WORDS:
            return None, f"At most {MAX_WORDS} words."
        return tuple(seen), None

    def set_value(self, key: str, raw: str) -> str | None:
        value, problem = self.parse(key, raw)
        if problem:
            return problem
        with self.lock:
            own = self.own_values()
            before = self.value(key)
            if value == before and key in own:
                return None
            if value == KNOBS[key].default and key not in own:
                return None
            if key not in own:
                self._settle(key)
            own[key] = list(value) if isinstance(value, tuple) else value
            self._save_values(own, key, before, value)
            self._put(KNOBS[key], value)
        return None

    def add_line(self, key: str, line: str) -> str | None:
        """One sentence more in a list of them, as the newest (decision 400)."""
        lines = [one for one in self.value(key) if one != line]
        return self.set_value(key, "\n".join([*lines, line]))

    def reset_value(self, key: str) -> None:
        with self.lock:
            own = self.own_values()
            if key in own:
                before = self.value(key)
                own.pop(key)
                self._save_values(own, key, before, KNOBS[key].default)
                self._base_path(key).unlink(missing_ok=True)
                self._waiting = None
            self._put(KNOBS[key], KNOBS[key].default)

    def _save_values(self, own: dict[str, Any], key: str, before: Any, after: Any) -> None:
        self._write(self.dir / "rules.json", json.dumps(own, ensure_ascii=False, indent=1, sort_keys=True))
        folder = self.dir / "history"
        folder.mkdir(parents=True, exist_ok=True)
        line = {"at": _stamp(), "key": key, "before": shown(KNOBS[key], before), "after": shown(KNOBS[key], after)}
        with (folder / "rules.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(line, ensure_ascii=False) + "\n")

    def rule_history(self, limit: int = 30) -> list[dict[str, str]]:
        try:
            lines = (self.dir / "history" / "rules.jsonl").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in reversed(lines[-limit:]):
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    @staticmethod
    def _put(knob: Knob, value: Any) -> None:
        if knob.kind in ("words", "lines"):
            value = tuple(value)
        for module, attribute in knob.targets:
            setattr(importlib.import_module(module), attribute, value)
        if knob.after:
            getattr(importlib.import_module(knob.after[0]), knob.after[1])()

    # --- all of it into the modules ---

    def apply(self) -> list[str]:
        """Every text and rule into the modules: the author's where there is one, else the built-in (so a second room,
        as in the tests, starts from the shipped state). Returns what could not be used."""
        problems = []
        with self.lock:
            for key, item in TEXTS.items():
                if item.put is None:
                    continue
                own = self.own_text(key)
                problem = item.check(own) if own is not None else None
                if problem:
                    problems.append(f"{item.title}: {problem}")
                item.put(own if own is not None and not problem else None)
            own_values = self.own_values()
            for key, knob in KNOBS.items():
                value = knob.default
                if key in own_values:
                    parsed, problem = self.parse(key, self._raw(knob, own_values[key]))
                    if problem:
                        problems.append(f"{knob.title}: {problem}")
                    else:
                        value = parsed
                self._put(knob, value)
            try:
                self._find_bases()
            except (OSError, ValueError):
                pass  # the game starts all the same; the page then says that it does not know
            self._waiting = None
        for file_name, why in setting.OWN_PROBLEMS.items():
            problems.append(f"{file_name}: set aside at this start, the built-in one is used ({why[:300]})")
        return problems

    def asked_back(self) -> dict[str, tuple[str, ...]]:
        """What still has to go back to the built-in version, by decision. A list that cannot be read counts as done: nothing of the
        author's is set aside twice."""
        try:
            done = json.loads((self.dir / RETURNED).read_text(encoding="utf-8"))
        except FileNotFoundError:
            done = []
        except (OSError, ValueError):
            return {}
        return {decision: keys for decision, keys in ASKED_BACK.items() if decision not in done} if isinstance(done, list) else {}

    def keep(self, key: str, text: str) -> None:
        """An earlier version kept beside the others, such as the world note of the vault."""
        with self.lock:
            self._keep(key, text)

    def went_back(self) -> None:
        with self.lock:
            self._write(self.dir / RETURNED, json.dumps(sorted(ASKED_BACK)))

    def changed(self) -> list[str]:
        """The keys where the author's version is in place."""
        return [key for key in TEXTS if self.own_text(key) is not None] + sorted(self.own_values())

    # --- notes for Claude ---

    def notes(self) -> list[dict[str, Any]]:
        try:
            data = json.loads((self.dir / "notes.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [n for n in data if isinstance(n, dict) and {"id", "key", "text"} <= n.keys()] if isinstance(data, list) else []

    def add_note(self, key: str, text: str) -> str | None:
        text = text.strip().replace("\r\n", "\n")
        if not text:
            return "The note is empty."
        if len(text) > MAX_NOTE:
            return f"Too long: at most {MAX_NOTE} characters."
        if key != GENERAL and key not in TEXTS and key not in KNOBS:
            return "Unknown aspect."
        with self.lock:
            notes = self.notes()
            if len(notes) >= MAX_NOTES:
                return "Too many notes: mark some done and delete them first."
            number = max((n["id"] for n in notes), default=0) + 1
            notes.append({"id": number, "key": key, "text": text, "at": datetime.now(UTC).isoformat(timespec="seconds"),
                          "done": False})
            self._write(self.dir / "notes.json", json.dumps(notes, ensure_ascii=False, indent=1))
        return None

    def mark(self, number: int, action: str) -> None:
        with self.lock:
            notes = self.notes()
            if action == "loeschen":
                notes = [n for n in notes if n["id"] != number]
            else:
                for note in notes:
                    if note["id"] == number:
                        note["done"] = action == "erledigt"
            self._write(self.dir / "notes.json", json.dumps(notes, ensure_ascii=False, indent=1))

    def notes_markdown(self) -> str:
        """What Claude reads: the open notes by aspect, what the author has changed, and the done notes."""
        notes = self.notes()
        lines = ["# ValarRP engine room: notes for Claude", "",
                 f"Exported {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')} from the engine room (decision 301).",
                 "The author's own versions live in DATEN/werkstatt; the built-in ones in the code.", ""]
        open_notes = [n for n in notes if not n.get("done")]
        lines.append(f"## Open notes ({len(open_notes)})")
        if not open_notes:
            lines.append("None.")
        for key in dict.fromkeys(n["key"] for n in open_notes):
            item = TEXTS.get(key) or KNOBS.get(key)
            code = f"{TICK}{key}{TICK}"
            where = f" ({code}, decisions {item.decisions})" if item and item.decisions else (f" ({code})" if item else "")
            lines += ["", f"### {label(key)}{where}"]
            for note in (n for n in open_notes if n["key"] == key):
                lines.append(f"- #{note['id']} ({str(note.get('at', ''))[:10]}): " + note["text"].replace("\n", "\n  "))
        lines += ["", "## What the author changed"]
        changed = self.changed()
        if not changed:
            lines.append("Nothing: everything is built-in.")
        for key in changed:
            code = f"{TICK}{key}{TICK}"
            newer = "; the built-in one has changed since" if self.newer(key) else ""
            if key in KNOBS:
                lines.append(f"- {label(key)} ({code}): {shown(KNOBS[key], self.value(key))}"
                             f" (built-in: {shown(KNOBS[key], KNOBS[key].default)}{newer})")
            else:
                path = self._text_path(key).relative_to(self.dir).as_posix()
                lines.append(f"- {label(key)} ({code}): own version since {self.since(key)}, file werkstatt/{path}{newer}")
        done = [n for n in notes if n.get("done")]
        if done:
            lines += ["", f"## Done ({len(done)})"]
            lines += [f"- #{n['id']} {label(n['key'])}: {n['text'].splitlines()[0][:160]}" for n in done]
        return "\n".join(lines) + "\n"
