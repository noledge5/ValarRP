"""The storyteller's marks for who speaks (decision 306), and what to do with one that went wrong (decision 312).

`[[Name]]“…”` puts the right face beside the words. Measured in German play: models took the mark for a heading
(`[[Ida Kessler]]Ein alter Katalog. Nichts für dich. Sie schließt das Buch`), left the quotation marks out, and then
copied that from the history into every later turn. The page showed "Ida KesslerEin alter Katalog"."""

import re

from valar.setting import SETTING

OPENING, CLOSING = ("„", "“") if SETTING.rules.language == "German" else ("“", "”")
QUOTE = "\"“”„‘’'«»"
MARK = re.compile(rf"\[\[([^\[\]\n]{{1,80}})\]\]\s*(?=[{QUOTE}])")  # [[Name]]“…”
ANY_MARK = re.compile(r"\[\[([^\[\]\n]{1,80})\]\]")
_STRAY = re.compile(r"(\[\[[^\[\]\n]{1,80}\]\])|\[\[|\]\]")  # a whole mark stays, half a one goes (decision 329)
_INSIDE = re.compile(rf"(?<=[\w,;–-] )\[\[([^\[\]\n]{{1,80}})\]\](?!\s*[{QUOTE}])")  # "Drinnen sitzt [[Ida Kessler]] am Tisch"
# "„Frag beim Hufschmied.[[der Händler]]“": the mark stands behind the words (decision 335)
_BEHIND = re.compile(r"[„“]([^„“”\[\]\n]+?)\s*(\[\[[^\[\]\n]{1,80}\]\])[“”](?!\w)")
_HEADING = re.compile(rf"(?:(?<=\n)|(?<=[.!?…:”“\"»] )|^)\[\[([^\[\]\n]{{1,80}})\]\](?::\s*|\s*\n?)(?=[^\s{QUOTE}\[])", re.MULTILINE)
_SENTENCE = re.compile(r"[^.!?…]+[.!?…]+[”“\"»]?\s*|[^.!?…]+$")
_NARRATOR = {"er", "sie", "es", "ihr", "ihre", "ihren", "ihrem", "sein", "seine", "seinen", "seinem", "du", "der", "die", "das",
             "den", "dem", "ein", "eine", "einen", "einem", "he", "she", "they", "his", "her", "their", "you", "the", "a",
             "an", "dann", "then", "als", "as", "langsam", "slowly"}
_PEOPLE = {"er", "sie", "es", "ihr", "ihre", "ihren", "sein", "seine", "seinen", "du", "he", "she", "they", "his", "her",
           "their", "you"}  # these begin a narrator's sentence however short it is
MAX_SPOKEN = 12  # words: a longer first sentence after a heading is taken for narration


def tidy(text: str, opening: str = OPENING, closing: str = CLOSING) -> str:
    """The narration with every mark right before a quotation mark, or gone. A mark used as a heading moves to the next
    spoken line of its paragraph; without one, short sentences before the narrator takes over ("Ernst? Er zögert")
    are what was said and get their quotation marks."""
    text = _STRAY.sub(lambda m: m.group(1) or "", text)
    if opening == "„":
        text = re.sub(r"(?<![\w,]),,(?=\w)", "„", text)
    text = _BEHIND.sub(rf"\2{opening}\1{closing}", text)
    text = _INSIDE.sub(r"\1", text)  # a name in the middle of a sentence is no speaker (decision 324)
    text = re.sub(rf"(?<=[.!?…,]{closing})(?=\w|\[\[|{opening})", " ", text)  # "dran?“Drinnen", "verflucht.“[[Fenna]]„Aber"
    return "\n".join(_paragraph(line, opening, closing) for line in text.split("\n"))


_YOURS = {"die": "deine", "das": "dein", "den": "deinen", "dem": "deinem"}  # "der" may be either gender's: left alone


def as_you(text: str) -> str:
    """German: the player is "du", also where a small model wrote "der Charakter" as its instructions do (measured in 3
    of 14 turns of a fight: "die Hand des Charakters", "sieht den Charakter an", decision 341). Only what can be put
    right without touching a verb; "der Charakter eines Menschen" and what someone says out loud stay."""
    def narrated(part: str) -> str:
        part = re.sub(r"\b([Dd]ie|[Dd]as|[Dd]en|[Dd]em) ([A-ZÄÖÜ][\wäöüß]+) des Charakters\b",
                      lambda m: (_YOURS[m[1].lower()].capitalize() if m[1][0] == "D" else _YOURS[m[1]]) + f" {m[2]}", part)
        for case, you in (("den", "dich"), ("dem", "dir")):
            part = re.sub(rf"\b{case} Charakter\b(?!\s+(?:de[rs]|dieser|dieses|eine[rs]|seine[rs]|ihre[rs]|von|nach)\b)", you, part)
        return part

    parts = re.split(r"([„“][^„“”]*[“”])", text)
    return "".join(part if at % 2 else narrated(part) for at, part in enumerate(parts))


def _paragraph(line: str, opening: str, closing: str) -> str:
    out, pos = [], 0
    while (found := _HEADING.search(line, pos)) is not None:
        name, rest = found.group(1), line[found.end():]
        first = rest.split(maxsplit=1)[0] if rest.split() else ""
        if first[:1].islower():  # "[[Lene]] winkt": the name is part of the sentence
            out.append(line[pos:found.start()] + name + " ")
            pos = found.end()
            continue
        out.append(line[pos:found.start()])
        pos = found.end()
        until = ANY_MARK.search(rest)
        part = rest[:until.start()] if until else rest
        quote = re.search(r"[“„«»\"]", part)
        if quote is not None:  # the words come later in the paragraph: the mark goes there
            out.append(f"{part[:quote.start()]}[[{name}]]")
            pos += quote.start()
            continue
        if until is not None and MARK.match(rest, until.start()):
            continue  # the words follow with a mark of their own
        spoken = _spoken(part, name)
        if line[:found.start()].rstrip().endswith(":"):  # "und sagt: [[Casimir]]Du suchst mich?": what follows is said
            first_sentence = _SENTENCE.match(part)
            start = first_sentence.end() if first_sentence else len(part)
            spoken = max(spoken, start + _spoken(part[start:], name))
        if spoken:
            words = part[:spoken].rstrip()
            out.append(f"[[{name}]]{opening}{words}{closing}" + (" " if part[spoken:].strip() else ""))
            pos += spoken
    out.append(line[pos:])
    return "".join(out)


def _spoken(part: str, name: str) -> int:
    """How far the words after a heading are speech: up to the first sentence the narrator tells."""
    names = {word.casefold() for word in name.split()}
    end = 0
    for found in _SENTENCE.finditer(part):
        sentence = found.group()
        words = [word.casefold() for word in re.findall(r"[\w'’-]+", sentence)]
        if not words:
            return end
        told = words[0] in names or words[0].rstrip("s") in names or words[0] in _PEOPLE or len(words) > MAX_SPOKEN
        if told or (words[0] in _NARRATOR and len(words) > 3):
            return end
        end = found.end()
    return end


def unmarked(text: str) -> str:
    """The narration without marks, as a reader sees it."""
    return ANY_MARK.sub(r"\1", MARK.sub("", tidy(text)))


def live(text: str) -> str:
    """The story while it is still being written, without marks, also one that is only half there yet."""
    return re.sub(r"\[(?:\[[^\[\]\n]{0,80}\]?)?$", "", ANY_MARK.sub(lambda m: "" if MARK.match(text, m.start())
                  or not text[m.end():m.end() + 1].isspace() else m.group(1), text))
