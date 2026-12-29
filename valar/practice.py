"""Practising a skill is an exercise (decision 400): the player's words name what is practised, and the code opens the roll.

Found with the player's own words: "I practice Ember" was told as a story, without a roll, without charge and without anything
learned, because only the formulas were known by name and not the effects they belong to. Nothing here rolls or changes the game."""

import re
from dataclasses import dataclass

from valar import dice, rules
from valar.said import SPEECH

_VERB = r"(?:practi[sc](?:e|es|ing)|train(?:ing)?|exercis(?:e|ing)|drill(?:ing)?|rehears(?:e|ing)|work(?:ing)?\s+on)"
_PRACTISES = re.compile(rf"\b{_VERB}\b", re.IGNORECASE)
_BETWEEN = r"(?:(?:my|the|a|an|some|little|bit|more|raw|skill|skills|power|powers|magic|effect|art|gift|formula|spell|of|on|with|in|again|using)\s+){0,5}"
# "Amber" is what a phone hears for Ember; a piece of amber in the pocket stays one
_AMBER = re.compile(rf"(\b(?:{_VERB}|cast(?:s|ing)?|channel(?:s|ing)?|(?:skill|power|magic|effect|art|gift)\s+of)\s+"
                    r"(?:(?:my|the|some|skill|power|magic|effect|art|gift|of|raw)\s+){0,4})amber\b", re.IGNORECASE)
# what others do, what is over or still to come, and what is done to somebody: no exercise of the character's own now
_OTHERS = re.compile(r"^(?:ask|tell|invite|watch|see|help|think|talk|read|hear|listen|remember|teach|show|stop|finish|quit|want\s+(?:him|her|them)|let\s+(?:him|her|them))\b", re.IGNORECASE)
_NOT_NOW = re.compile(r"\b(?:not|never|\w+n['’]t|without|instead\s+of|unless|tomorrow|later|next\s+(?:week|day|time)|if|when)\b", re.IGNORECASE)
_AT_SOMEBODY = re.compile(r"\b(?:on|at|against)\s+(?:him|her|them|(?-i:[A-Z])\w+)", re.IGNORECASE)
_WISH = re.compile(r"\bI(?:['’]d|\s+would)\s+like\s+to\s+|\bI(?:['’]m|\s+am)\s+going\s+to\s+|\bI(?:['’]ll|\s+will)\s+|\blet\s+me\s+", re.IGNORECASE)
_SHORT = re.compile(r"\b(?:moment|minutes?|briefly|quick(?:ly)?|once|short(?:ly)?)\b", re.IGNORECASE)
_ANY_MAGIC = re.compile(rf"\b{_VERB}\s+(?:(?:my|the|some|a|little|bit|of|more)\s+){{0,4}}(?:magic|spells?|formulas?|formulae)\b", re.IGNORECASE)
_WORKS = r"(?:cast(?:s|ing)?|channel(?:s|ing)?|shape|summon|wield|call\s+(?:on|up|upon)|draw(?:\s+(?:on|up|upon))?)"
_USES = r"(?:use|using|try|with|through)"
# magic sent at something without a word of casting: "hurl raw Force at his chest", "throw a hard push of force" (measured in a duel, 402)
_SENDS = r"(?:throw|hurl|fling|send|shoot|launch|loose|release|unleash|slam|drive|hit|strike|push|knock|blast|sweep|lash)"
_BLAST = r"(?:blast|bolt|wave|burst|surge|push|shove|jolt|lash|gust|thrust|spike|stroke)"
_STARTS = r"(?:~?\W*(?:(?:and|then|now|first|again|I)\s+|\w+ly\s+)*)"


@dataclass(frozen=True)
class Practice:
    skill_id: str
    formula_id: str | None = None  # the player named it
    short: bool = False  # a few minutes, no hour


def heard(text: str) -> str:
    """The player's words with "Amber" as Ember where they speak of the magic."""
    if not rules.FORMULAS or "Ember" not in {skill.name for skill in rules.SKILLS.values()}:
        return text
    return _AMBER.sub(lambda found: found.group(1) + "Ember", text)


def _effects() -> dict[str, str]:
    return {skill_id: skill.name for skill_id, skill in rules.SKILLS.items() if rules.effect_skill(skill_id)}


def sends_effect(text: str) -> str | None:
    """The effect the character throws at something in these words, as its skill (decision 402)."""
    for act in dice._acts(_WISH.sub("I ", SPEECH.sub(" ", text))):
        if re.match(rf"{_STARTS}{_SENDS}\b", act, re.IGNORECASE) is None or _NOT_NOW.search(act):
            continue
        for skill_id, name in _effects().items():
            effect = re.escape(name)
            if re.search(rf"\b{_BLAST}\s+of\s+(?:my\s+)?(?:(?:raw|pure)\s+)?{effect}\b|\braw\s+{effect}\b", act, re.IGNORECASE) \
                    or re.match(rf"{_STARTS}(?i:{_SENDS})\s+(?:.{{1,60}}\bwith\s+)?(?:(?:my|all|some)\s+){{0,2}}{effect}\b", act):  # with a capital it is the name
                return skill_id
    return None


def works_effect(clause: str) -> str | None:
    """The effect these words work by its own name ("I use Ember on the candle"), as its skill. "By force" and a lesson in Ember
    Arts are none."""
    for skill_id, name in _effects().items():
        named = rf"{_BETWEEN}{re.escape(name)}\b(?!\s+(?:Arts?|lessons?|class)\b)"
        if re.search(rf"\b(?:{_VERB}|{_WORKS})\s+{named}", clause, re.IGNORECASE):
            return skill_id
        # an everyday word is the effect only as a name, with a capital: "I use force to open the crate"
        found = re.search(rf"\b(?:{_USES})\s+{named}", clause, re.IGNORECASE)
        if found and (name.casefold() not in ("force", "shield") or found.group(0).endswith(name)):
            return skill_id
    return None


def any_magic(clause: str) -> bool:
    return bool(rules.FORMULAS) and _ANY_MAGIC.search(clause) is not None


def meant(text: str) -> Practice | None:
    """The skill the player's words practise now, by themselves. None too where they name none: the storyteller weighs that."""
    plain = _WISH.sub("I ", SPEECH.sub(" ", text))
    if plain.rstrip().endswith("?"):
        return None
    for number, act in enumerate(dice._acts(plain)):
        if act.startswith("~"):
            if number or not re.match(rf"~\s*{_VERB}\b", act, re.IGNORECASE):  # "Practice Ember", as people type it
                continue
            act = act[1:].strip()
        verb = _PRACTISES.search(act)
        if verb is None or _OTHERS.match(act) or _NOT_NOW.search(act) or _AT_SOMEBODY.search(act[verb.end():]):
            continue
        rest, short = act[verb.end():], _SHORT.search(act) is not None
        for formula_id, formula in rules.FORMULAS.items():
            if re.match(rf"\s+{_BETWEEN}{re.escape(formula.name)}\b", rest, re.IGNORECASE):
                return Practice(formula.effect, formula_id, short)
        for skill_id, skill in sorted(rules.SKILLS.items(), key=lambda row: -len(row[1].name)):
            if re.match(rf"\s+{_BETWEEN}{re.escape(skill.name)}\b", rest, re.IGNORECASE):
                return Practice(skill_id, None, short)
    return None
