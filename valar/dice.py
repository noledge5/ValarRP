"""Whether the die is asked for (decision 377), settled before the story is told.

A roll needs three things: the outcome is open, failure would cost something, and it is the character who tries. The code
says yes or no where the player's words are plain either way; the rest is `open`, and the storyteller answers the three
points before it tells anything. Nothing here rolls or changes the game.
"""

import re
from dataclasses import dataclass
from typing import Literal

from valar import said

Answer = Literal["yes", "no", "open"]


@dataclass(frozen=True)
class Ruling:
    answer: Answer
    why: str  # a few words, for the task and for the author's page of the turn


# Decision 400: the storyteller decides whether the die falls, by the one rule in its prompt. 1: the words below decide it first, as before
CODE_DECIDES = 0
# What the player sent back with "That needed a roll", newest last: the storyteller reads the latest of them beside the rule
EXAMPLES: tuple[str, ...] = ()
EXAMPLES_SHOWN = 6
EXAMPLES_KEPT = 40

# The engine room's to change (decision 301); rebuild() makes them into patterns again. Every entry is the start of a phrase.
DARES = (  # someone resists, or the body or the hands are put to a test: the die decides
    "sneak past", "sneak by", "slip past", "creep past", "steal past", "get past", "hide from", "pickpocket", "pick the lock", "pick a lock",
    "pick its lock", "force the door", "force the lock", "break down the", "break open", "break the lock", "pry open", "swim across", "swim out",
    "jump off", "jump over", "jump across", "jump from", "leap off", "leap over", "leap across", "leap from", "climb down the wall",
    "climb the wall", "climb up the wall", "climb over the wall", "climb the tower", "climb the cliff", "climb the crag", "climb out of the window",
    "climb onto the roof", "climb the roof", "outrun", "outwit", "tackle", "disarm", "dodge", "parry", "break free", "wrench free", "tear myself loose",
    "lie to", "bluff", "deceive", "trick", "con", "cheat", "threaten", "intimidate", "blackmail", "scare", "convince", "persuade", "talk her into",
    "talk him into", "talk them into", "talk her out of", "talk him out of", "talk them out of", "seduce", "forge a letter", "forge a signature", "forge the", "tame", "calm the beast",
    "arm wrestle", "arm-wrestle", "chase", "hunt down", "hunt the",
)
PLAIN = (  # what anyone does without a second thought; every act of the sentence must be one of these
    "go", "walk", "run", "head", "stroll", "wander", "return", "come", "leave", "enter", "arrive", "turn", "stop", "stay", "wait", "stand", "sit",
    "lie down", "lean", "rest", "sleep", "wake", "get up", "get dressed", "dress", "wash", "bathe", "shave", "comb", "yawn", "stretch",
    "look", "watch", "see", "listen", "smell", "glance", "stare", "gaze", "peer", "admire", "read", "leaf through", "browse", "write", "copy it", "copy out", "copy down", "copy the recipe", "copy the page", "sketch", "draw a", "count", "eat", "drink", "taste",
    "chew", "sip", "breakfast", "cook", "make tea", "pour", "light", "get a fire going", "get the fire going", "blow out", "say", "tell", "ask", "answer", "reply", "talk", "chat", "speak", "greet", "thank",
    "apologise", "apologize", "introduce", "call", "whisper", "mumble", "sigh", "laugh", "smile", "grin", "nod", "shrug", "wave", "bow", "frown",
    "wink", "blush", "cry", "sing", "hum", "whistle", "give", "hand", "show", "offer", "pay", "buy", "order", "pack", "unpack", "put", "lay", "place",
    "open", "close", "shut", "knock on", "knock at", "pick up", "pull up", "fold", "hang", "clean", "sweep", "tidy", "fetch", "carry", "bring", "feed", "pet",
    "sit down", "stand up", "join", "accompany", "meet", "visit", "think", "wonder", "remember", "decide", "consider", "enjoy", "relax", "feel",
    "take a seat", "take a bite", "take a sip", "take a walk", "take a look", "take notes", "take my", "take off", "do my homework", "start", "begin", "finish",
    "keep", "spend", "warm", "dry", "make a fire", "build a fire", "lay a fire", "climb the stairs", "climb the steps", "climb into bed", "climb out of bed", "climb the hundred steps",
)
# plain words that are no longer plain with this beside them: a favour that costs the other, danger, someone's eyes, haste
WEIGHTY = re.compile(
    r"\b(?:try|tries|attempt|manage|risk|dare|secretly|unnoticed|unseen|without\s+(?:being|anyone|anybody|him|her|them|making)|quietly|stealthily"
    r"|as\s+fast\s+as|for\s+my\s+life|away\s+from\s+(?:him|her|them|the)|race|(?<!by the )(?<!at the )(?<!near the )(?<!beside the )(?<!before the )(?<!around the )fire(?!\s+(?:under|beneath|in\s+the\s+(?:hearth|stove|grate|oven|fireplace)|going))|storm|ice|icy|rope|ledge|roof|cliff|cellar\s+window|window|poison\w*"
    r"|traps?|blood\w*|wound\w*|locked|guards?|patrol|hidden|secret\w*|beasts?|wolf|wolves|bear|horse|broom|knife|dagger|sword|weapon"
    r"|lend|loan|borrow|let\s+me|allow|permission|hid(?:e|es|ing)|excuse\s+me\s+from|discount|cheaper|for\s+free|confess|admit|truth|lie|alibi|pretend\w*|fake|bribe"
    r"|rebel\w*|enem(?:y|ies)|besieg\w+|conspir\w+|mutin\w+|riot\w*|revolt\w*|uprising"  # "I open the gate to the rebels" (388)
    r"|for\s+peace|peace\s+(?:with|between)|truce|treat(?:y|ies)|mercy|pardon|plead\w*"  # a word before a lord (390)
    r"|before\s+(?:the\s+)?(?:king|queen|duke|duchess|prince|princess|count|countess|margrave|baron|lord|lady|abbot|abbess|bishop|doge|judge|court|council|assembly|throne)s?)\b",
    re.IGNORECASE)
# a claim may be a lie, a wish may cost the other something: only the storyteller knows
CLAIMS = re.compile(r"^(?:(?:say|tell|claim|answer|reply|explain)\b.*\bthat\b|(?:ask|tell|order|invite|call)\b.*\b(?:to|into)\s+[a-z]+|talk\b.*\binto\b)",
                    re.IGNORECASE | re.S)
# talk without quotation marks, as people type it on a phone ("Tell that to my stomach, Magister"): a remark is no gamble
# (measured: a joke about dinner was rolled on Persuasion, 394). What wants something of somebody stays open
_TALKS = re.compile(r"\b(?:you|your|yours|my|mine|me|we|our|i['’](?:m|d|ll|ve)|it['’]s|that['’]s|\w+n['’]t|thanks|thank|yes|yeah|no|well|sure|right|great|fine|okay|ok|hello|hey|hi"
                    r"|good\s+(?:morning|evening|day|night|luck|to\s+know))\b", re.IGNORECASE)
_WANTS = re.compile(r"\b(?:please|let['’]?s|let\s+(?:me|us|him|her|them|go)|give|lend|hand\s+(?:me|it|over)|show\s+me|take\s+me|believe|trust|promise|swear|vow|bet|wager|dare|challenge"
                    r"|come\s+(?:with|along)|join\s+me|help|or\s+else|if\s+you|unless|kiss|marry|dance|deal|offer|owe|price|leave\s+(?:me|him|her|them|us)|get\s+out|coward|liar|thief|idiot|fool)\b", re.IGNORECASE)
REMARK_WORDS = 24
# a hand offered for nothing: whoever is asked says yes or no; "for a few coins" is a bargain and stays open (394)
_HELPS = re.compile(r"\b(?:(?:need|want|could\s+use|like)\s+(?:(?:a|some|any|an\s+extra)\s+)?(?:help(?:ing)?|hand)|(?:can|may|could|shall|let|want)\s+(?:i|me(?:\s+to)?)\s+(?:help|give\s+you\s+a\s+hand"
                    r"|lend\s+(?:you\s+)?a\s+hand|carry\s+that)|i(?:['’]ll|\s+can|\s+could)\s+(?:help|give\s+you\s+a\s+hand|lend\s+(?:you\s+)?a\s+hand))\b", re.IGNORECASE)
_FOR_GAIN = re.compile(r"\b(?:coins?|pay|paid|wages?|job|work|groschen|pfennig|gulden|price|deal|return|exchange|if\s+you|in\s+turn|trip|across|cross|passage|ride|for\s+a|(?:steal|sneak|break|kill|escap|fight|robb?|hid|smuggl)\w*)\b", re.IGNORECASE)
_IF = re.compile(r"^~\s*(?:if|when|once|as\s+soon\s+as|unless|in\s+case)\b", re.IGNORECASE)
_VERB = re.compile(
    r"^(?:(?:and|then|but|so|now|first|after\s+that|afterwards|finally|slowly|calmly)[\s,]+)*i\s+(?:(?:just|simply|only|then|also|first|now|slowly|calmly|quickly|politely|briefly"
    r"|softly|gladly|\w+ly)\s+)*(.+)$", re.IGNORECASE | re.S)
# a second act of the same "I": "I walk up to him and threaten him" was read as "walk up to him" alone, and no die fell (measured, 395).
# What is done to someone or something begins with a bare verb and its object; "bread and the cheese" does not. One's own ("shake my head") is no gamble
_DOES = re.compile(
    r"^(?:(?:then|quietly|quickly|slowly|\w+ly)\s+)*(?!(?:and|or|but|not|as|like|than|with|without|for|from|of|to|into|onto|in|on|at|by|over|under|through|across|behind|after|before|until|till"
    r"|about|around|near|where|when|while|because|since|that|which|who|if|is|are|was|were|be|has|have|had|all|even|both|then|so|just|only|she|he|they|it|we|you)\b|(?!(?:bring|fling|swing|wring)\b)\w+ing\b|(?:slip|tuck|stuff|stash|slide)\b[^.!?;]*\b(?:in|into|under)\s+my\b)"
    r"[a-z]{2,}(?:\s+(?:up|down|out|off|in|over|away|back))?\s+(?:him|her|them|it|the|an?|his|their|its|some|any|one|every|both|as\s+(?:many|much))\b"
    r"|^(?:(?:then|\w+ly)\s+)*(?:swim|climb|jump|leap|crawl|sneak|creep|hide|break|squeeze|dive|ride|haggle|bargain|flirt|fight|duel|gamble|bet|train|practi[sc]e|search|hunt|fish|forage|gather"
    r"|brew|work|steal|beg|perform|dance|race|escape|flee|follow|spy|eavesdrop|dig|track|sell)\b", re.IGNORECASE)
_NEXT = re.compile(r"[.,;:!?\n]+\s*|\s+(?:and\s+then|and|then|but|while)\s+", re.IGNORECASE)
_QUESTION_ONLY = re.compile(r"^[^.!]*\?\s*$", re.S)
_AUTHOR = re.compile(r"^\s*author['’]s\s+note\s*:", re.IGNORECASE)


def _starts(words: tuple[str, ...]) -> re.Pattern[str]:
    words = sorted({" ".join(w.split()).lower() for w in words if w.strip()}, key=len, reverse=True)
    if not words:
        return re.compile(r"(?!x)x")
    return re.compile(r"(?:" + "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in words) + r")\b", re.IGNORECASE)


def rebuild() -> None:
    global _DARES, _PLAIN
    _DARES, _PLAIN = _starts(DARES), _starts(PLAIN)


rebuild()


def _acts(plain: str) -> list[str]:
    """What the character does, verb first, one entry per part of the sentence ("I sit down and eat" → "sit down",
    "eat"). A part that names no act of theirs ("the bread is good") is left as it stands, marked with a leading '~'."""
    found, doing = [], False
    for part in _NEXT.split(plain):
        part = part.strip(" \t\n\"'“”„«»()–—-")
        if not part:
            continue
        said_so = _VERB.match(part)
        if said_so:
            found.append(said_so.group(1).strip())
            doing = True
        elif doing and re.match(r"[a-z]+", part) and (_PLAIN.match(part) or _DARES.match(part) or _DOES.match(part)):
            found.append(part)
        else:
            found.append("~" + part)
    return found


def only_talk(text: str) -> bool:
    """Nothing in the player's words is an act of the character: what they say, or a remark typed without quotation marks (394)."""
    return all(act.startswith("~") for act in _acts(said.SPEECH.sub(" ", text).strip()))


# in a duel, what is no exchange of it: a word, a hand held out, a breath (decision 402)
_PAUSES = re.compile(r"(?:(?:slowly|then|now|just|only|first|again)\s+)*(?:ask|tell|say|(?:answer|reply)\b(?!.*\b(?:with|by|blows?|strikes?|attack))|call\s+(?:out|over|to)|shout|thank|apologi[sz]e|bow|nod|smile|grin|laugh|wait|pause|rest|breathe"
                     r"|catch\s+my\s+breath|look|watch|listen|hold\s+(?:out|up)\s+(?:my|a|both|an\s+open)\s+(?:\w+\s+)?hands?|(?:offer|give|reach)\s+(?:out\s+)?(?:him|her|them|my|a)\s+(?:(?:my|a)\s+)?hand"
                     r"|help\s+(?:him|her|them|\w+)\s+(?:up|to\s+(?:his|her|their)\s+feet)|(?:lower|put\s+(?:away|down)|drop|sheathe)\s+(?:my|the)\s+(?:wand|focus|hands?|guard)"
                     r"|yield|give\s+up|surrender|concede|stop(?=\s*(?:$|here|there|fighting|the\s+duel)))\b", re.IGNORECASE)


def pauses(text: str) -> bool:
    """Nothing in these words strikes, wards or dodges: between two exchanges of a duel people talk, too."""
    plain = said.SPEECH.sub(" ", text).strip()
    return plain.endswith("?") or all(_PAUSES.match(re.sub(r"^~?\W*(?:(?:and|then)\s+)?", "", act)) for act in _acts(plain))


_FALLBACK = (  # the skill of a roll the player asked for and the storyteller would not propose (decision 400)
    (r"\b(?:pick|open|force)\b[^.!?]*\block|\blockpick", "Locks and Latches"),
    (r"\b(?:sneak|creep|hide|unnoticed|unseen|quietly|silently|tiptoe|slip\s+(?:past|out|away|in))", "Stealth"),
    (r"\b(?:lie|bluff|deceive|pretend|trick|forge|cheat)", "Deception"),
    (r"\b(?:threaten|intimidate|scare|menace|frighten)", "Intimidation"),
    (r"\b(?:broom|fly)\b", "Broom Flying"),
    (r"\b(?:brew|draught|potion|salve)", "Brewing"),
    (r"\b(?:heal|bandage|wound|fever)", "Healing"),
    (r"\b(?:tame|beast|horse|wolf|animal|dog)\b", "Beast Lore"),
    (r"\b(?:balance|somersault|vault|dodge|duck|roll\s+(?:aside|away))", "Acrobatics"),
    (r"\b(?:climb|swim|jump|leap|run|chase|lift|push|pull|wrestle|break|throw|carry|hit|strike|kick|grab|hold)", "Athletics"),
    (r"\b(?:search|look|listen|spot|notice|watch|find|examine)", "Perception"),
    (r"\b(?:read\s+(?:him|her|them|their)|see\s+through|guess|sense\s+whether)", "Insight"),
    (r"[\"“„]|\b(?:ask|tell|say|talk|convince|persuade|beg|plead|flirt|seduce|haggle|bargain|charm)", "Persuasion"),
)


def skill_for(text: str) -> str | None:
    """The skill these words come down to, as a name. Only where the storyteller has twice left a demanded roll out."""
    return next((name for pattern, name in _FALLBACK if re.search(pattern, text, re.IGNORECASE)), None)


def is_author(text: str) -> bool:
    return _AUTHOR.match(text) is not None


def ruling(text: str) -> Ruling:
    """The code's own answer from the player's words. Magic, blows, theft, locks and the curfew have rules of their own in the
    turn, asked before this one."""
    if _AUTHOR.match(text):
        return Ruling("no", "the player speaks as the author")
    plain = said.SPEECH.sub(" ", text).strip()
    spoken = [m.strip("\"“”„«» ") for m in said.SPEECH.findall(text)]
    if not re.search(r"\w", plain) and not spoken:
        return Ruling("open", "")
    acts = _acts(plain)
    for act in acts:
        bare = re.sub(r"^~?(?:(?:try|attempt|want|start|begin|am\s+going|decide)\s+to\s+|manage\s+to\s+)?", "", act)
        dare = _DARES.match(bare)
        if dare and not act.startswith("~") and not any(_IF.match(other) for other in acts):
            return Ruling("yes", " ".join(dare.group(0).lower().split()))
    weighs = WEIGHTY.search(plain) or any(WEIGHTY.search(words) for words in spoken)
    if weighs:
        return Ruling("open", "")
    doing = [act for act in acts if not act.startswith("~")]
    if doing and all(_PLAIN.match(act) and not CLAIMS.match(act) for act in doing):
        if not spoken or all(_QUESTION_ONLY.match(words) or len(words.split()) <= 12 for words in spoken):
            return Ruling("no", "everyday doings")
    if spoken and not doing and all(_QUESTION_ONLY.match(words) or len(words.split()) <= 12 for words in spoken):
        return Ruling("no", "ordinary talk")
    if not spoken and not doing and _TALKS.search(plain) and not _WANTS.search(plain) and len(plain.split()) <= REMARK_WORDS \
            and not any(_DARES.match(act.lstrip("~")) for act in acts):
        return Ruling("no", "a remark")
    if _HELPS.search(plain) and not doing and not _FOR_GAIN.search(plain) and not any(_DARES.match(act.lstrip("~")) for act in acts):
        return Ruling("no", "a hand offered")
    return Ruling("open", "")
