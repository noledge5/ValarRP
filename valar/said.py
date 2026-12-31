"""What the player's own words mean (decisions 310 and 359).

The code reads the player's input in many places: whether they lay hands on someone, set out for a place, speak to a
person, give a thing away, pay, or let a night pass. Single words are patterns in `turn_pipeline`; what needs the whole
clause (who, where, now or only as a plan) is answered here. Most answers look at one clause, so "I ask Lene whether
she will come to the lake" is a question and no walk."""

import re

# what is after something hidden, in the player's words, spoken ones too (decision 400)
_OWN_CANDOUR = re.compile(r"\b(?:I\s+(?:\w+\s+)?(?:admit|confess|hide|lie|reveal|keep)|(?:tell|give)\s+(?!me\b)(?:\w+\s+){1,3}the\s+truth)\b", re.IGNORECASE)
_AFTER_HIDDEN = re.compile(
    r"\b(?:secrets?|truth|confess\w*|admits?|reveals?|hid(?:e|es|ing|den)|conceal\w*|lying|interrogat\w*|pry|prying|probe|worm|coax"
    r"|(?:keep(?:s|ing)?|hold(?:s|ing)?)\s+(?:\w+\s+)?(?:from\s+me|back|quiet)|not\s+telling|(?:you|he|she|they|is|are)(?:['’]re|['’]s)?\s+up\s+to|come\s+clean|spill|real\s+reason"
    r"|(?:press|question|sound|pump|grill)(?:es|s|ing)?\s+(?:him|her|them|(?-i:[A-Z])\w+)(?!\s+(?:to\s+(?:come|go|let|lend|give)|for\s+(?:a|the|my|some)\s+(?:loan|coin|money))\b)"
    r"|(?:what|how\s+much)\s+(?:\w+\s+){1,4}(?:really|truly)\s+\w+|(?:what|how\s+much)\s+(?:do|does|did)\s+(?:you|he|she|they)\s+know"
    r"|(?:get|make|bring|talk)\s+(?:\w+\s+){1,3}(?:to\s+talk|talk|into\s+(?:talking|telling))|see\s+through|read\s+(?:him|her|them|(?-i:[A-Z])\w+)(?!\s+(?:my|a|an|the|his|her|their|from|out|aloud|something)))\b",
    re.IGNORECASE)


def after_hidden(text: str) -> bool:
    """The words want something out of somebody that they hide. Flattery, a loan and plain cheek do not (measured: a teacher told
    in class whom he works for, because an insult had been rolled as Persuasion and won)."""
    return _AFTER_HIDDEN.search(_OWN_CANDOUR.sub(" ", text)) is not None


SPEECH = re.compile(r"[\"“”„«»][^\"“”„«»]*[\"“”„«»]")
_END = re.compile(r"[.,;:!?\n]|\s(?:and|but|or|while|before|then|so\s+that)\s", re.IGNORECASE)
_THEM = r"(?:him|her|them)"
_NAME = r"(?-i:(?!(?:I|The|A|An|My|Your|His|Her|Their|Our|This|That|It)\b)[A-ZÄÖÜ][\wäöüß-]+)"
_WHO = rf"(?:{_THEM}|{_NAME}|the\s+(?:\w+\s+)?(?:man|woman|boy|girl|guard|watchman|student|teacher|thief|robber|bandit|stranger))"
_BODY = (r"(?:face|nose|chin|jaw|stomach|belly|gut|ribs?|head|eyes?|cheek|mouth|teeth|shoulders?|temple|neck|throat|collar|arms?"
         r"|wrists?|hands?|fingers?|hair|braid|back|knees?|shins?|legs?|hips?|waist|ears?|chest|heart)")
_ADVERB = r"(?:(?:now|just|again|quickly|quietly|secretly|softly|gently|hard|suddenly|angrily|simply|then|both|all)\s+){0,2}"


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


def clauses(text: str) -> list[str]:
    return [part.strip() for part in _END.split(text) if part and part.strip()]


def _parts(plain: str):
    start = 0
    for end in [*(m.start() for m in _END.finditer(plain)), len(plain)]:
        yield plain[start:end]
        start = end


# --- now, or only spoken of ---

_WHEN = _rx(r"\b(?:if|when|once|as\s+soon\s+as|unless|in\s+case)\b")
_LATER = _rx(r"\b(?:not|never|don't|won't|can't|tomorrow|later|soon|someday|some\s+day|one\s+day|whether|instead\s+of|would|could|might)\b")
_IF = _rx(r"\b(?:if|when|once|as\s+soon\s+as|unless|in\s+case|tomorrow)\b")
_TALK = _rx(r"\b(?:ask|inquire|suggest|say|tell|promise|mention|talk|speak|think|remember|remind|plan|read|complain|invite|know|explain"
            r"|wish|dream|wonder|warn|hear|look\s+forward)\b")


def not_now(plain: str) -> bool:
    """Only spoken of: "tomorrow", "if he comes"."""
    return bool(_WHEN.search(plain) or _LATER.search(plain))


# --- hands on someone (decisions 299 and 343) ---

_BLADE = r"(?:\w+\s+)?(?:knife|dagger|blade|sword|axe|hatchet|spear|scalpel|razor)"
_ATTACK = _rx(
    rf"\b(?:kill|murder|shoot(?:\s+at)?|attack|assault|ambush|poison|torture|maim|slash|slice|knife|bludgeon|club|whip|drown|smother|behead"
    rf"|gut|cripple|mutilate|batter|pummel|thrash|beat(?:\s+up)?|stab\s+at|lunge\s+at)\s+{_ADVERB}{_WHO}\b(?!\s+(?:at|in|to)\s+(?:chess|cards|dice|the\s+race|the\s+game|the\s+door|it)\b)"
    rf"|\b(?:knock|strike|cut|beat|punch)\s+{_ADVERB}{_WHO}\s+(?:out|down|unconscious|bloody|senseless|to\s+the\s+(?:ground|floor))\b"
    rf"|\b(?:throw|slam|hurl|fling)\s+{_ADVERB}{_WHO}\s+(?:against|into|onto|to|down|off|over)\b"
    rf"|\b(?:break|snap|twist|slit|cut|crush|smash|bite)\s+(?:his|her|their|{_NAME}['’]s)\s+(?:\w+\s+)?{_BODY}\b"
    rf"|\bgive\s+{_ADVERB}{_WHO}\s+(?:a\s+)?(?:\w+\s+)?(?:slap|punch|kick|blow|beating|thrashing|black\s+eye|bloody\s+nose)\b"
    rf"|\b(?:throw|hurl|fling)\s+(?:the|my|a|his|her)\s+{_BLADE}\s+at\b"
    rf"|\b(?:hold|press|put|set|point)\s+(?:the|my|a|his|her)\s+{_BLADE}\s+(?:to|at|against)\s+(?:his|her|their|{_THEM}|{_NAME})")
_ATTACK_NOT = _rx(r"\b(?:could|would|might|not|never|don't|almost|nearly|myself|with\s+words|verbally|time)\b")


def attacks(text: str) -> bool:
    """An attack on life and limb, beyond the single words of the engine room's list."""
    return any(_ATTACK.search(part) and not _ATTACK_NOT.search(part) for part in clauses(SPEECH.sub(" , ", text)))


BODILY = _rx(r"\b(?:climb|scale\s+(?:the|a)|clamber|swim|dive|jump|leap|vault\s+over|balance|haul\s+myself)\b")
# strength of the arm, where a model reads the magic called Force (354)
HEAVES = _rx(r"\b(?:throw\b[^.!?;]*\bover|overturn|tip\s+over|knock\s+over|flip|heave|lift|push|shove|kick|break|smash|tear|rip|rattle|drag)\b")
PLAYS_CARDS = _rx(r"\b(?:cards?|card\s+game|dice)\b")


# --- days, nights and hours (decisions 254, 265, 336, 354, 355) ---

_COUNT = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
HOURS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "eleven": 11, "twelve": 12, "noon": 12}


def day_ahead(said: str) -> int | None:
    """How many days ahead a word for a day lies; None when it is none (a weekday is the caller's)."""
    word = " ".join(said.strip().casefold().split())
    if re.match(r"(?:today|tonight|now|this\s+(?:morning|afternoon|evening))\b", word):
        return 0
    if re.match(r"(?:the\s+)?day\s+after\s+tomorrow\b", word):
        return 2
    if re.match(r"tomorrow\b|(?:the\s+)?next\s+day\b", word):
        return 1
    if word in ("next week", "a week from now"):
        return 7
    found = re.fullmatch(r"(?:in|within)\s+(\w+)\s+(days?|weeks?)", word)
    if found:
        count = _COUNT.get(found[1]) or (int(found[1]) if found[1].isdigit() else None)
        return None if count is None else count * (7 if found[2].startswith("week") else 1)
    return None


_AT_NIGHT = _rx(r"\b(?:(?:late\s+)?at\s+night|tonight|in\s+the\s+(?:middle|dead)\s+of\s+the\s+night|by\s+night|after\s+curfew)\b")
_AT_MIDNIGHT = _rx(r"\bat\s+midnight\b")
_GOES = _rx(r"\bI\s+(?:\w+ly\s+)?(?:go|sneak|creep|walk|run|climb|break|steal|slip|head|leave|set\s+out)\b"
            r"|^(?:go|sneak|creep|walk|run|climb|break|steal|slip|head|leave)\b")
# "my bed is calling my name" goes to no bed yet: the night was gone in a clause (measured, 394)
SLEEP = _rx(r"\b(?:sleep|asleep|(?:to|into|in)\s+(?:my\s+|the\s+|a\s+)?(?:\w+\s+)?bed|bedtime|turn\s+in|lie\s+down|nap)\b")
# words that let more than a moment pass; a remark does not (394)
TAKES_TIME = _rx(r"\b(?:wait\w*|until|till|finish\w*|skip|rest|relax|doze|linger|stay|spend|kill|pass\s+the\s+time|hang\s+around|read|study|revise|practi[sc]e|train|work"
                 r"|explore|wander|stroll|roam|write|copy|draw|paint|carve|clean|scrub|wash|bathe|unpack|repair|mend|sew|cook|bake|brew|fish|hunt|gather|forage"
                 r"|guard|keep\s+watch|sit\s+through|after|later|hours?|noon|midday|midnight|tonight|(?<!good\s)(?:evening|afternoon|night|morning)|tomorrow)\b")
_CHOOSES = _rx(r"\b(?:choose|(?:decide|settle|opt)\s+(?:for|on)|pick|take|join|want|go(?:ing)?\s+(?:with|for|to)|belong|name|say|prefer|be\s+(?:in|an?)|it(?:'s|\s+is|\s+shall\s+be)|then)\b|^\W*(?:the\s+)?\w+\W*$")
_LEAVES_IT = _rx(r"\b(?:let\s+(?:the\s+)?(?:glass|it|you|her|him|them)\s+(?:choose|decide|pick)|(?:the\s+)?(?:glass|you)\s+(?:chooses?|decides?|picks?)|wherever|whichever|don't\s+care)\b")
_PICKS = _rx(r"\b(?:circle|choose|pick|join|lean(?:ing)?|belong|prefer)\b")  # "the Circle of Winds": the storyteller knows which one is meant
_TAKES_IT = _rx(r"\b(?:I(?:'ll|\s+will)?\s+(?:take|accept)\s+(?:it|that)|that\s+one|so\s+be\s+it|agreed|yes|fine|suits\s+me|sounds\s+(?:good|right))\b")


SETS_OFF = _rx(r"\b(?:go(?:ing)?|walk|run|leav\w+|left|head\w*|follow\w*|lead|com(?:e|ing)|slip|sneak|creep|crawl|climb|step|hurry|return|enter|move|march|storm|dash|rush|flee|escape"
                r"|out|outside|away|off|back|door|exit|join|visit|meet|find|look\s+for|to\s+(?:the|my|our|his|her|their)\s+\w+|after|let['’]s|with\s+(?:you|him|her|them))\b")


def circle_chosen(names: dict[str, str], plain: str, told: str) -> str | None:
    """The Circle the player's own words take at the Trial: named by them, or agreed to when the story just named one.
    "" when the storyteller must know which one they mean, or they leave it to the glass; None when they have not chosen (394)."""
    here = [key for key, name in names.items() if re.search(rf"\b{re.escape(name)}\b", plain, re.IGNORECASE)]
    if len(here) == 1:
        clause = next(part for part in re.split(r"(?<=[.!?;])\s+", plain) if re.search(rf"\b{re.escape(names[here[0]])}\b", part, re.IGNORECASE))
        if not re.search(r"\b(?:not|never|\w+n't|anything\s+but)\b", clause, re.IGNORECASE) and (
                _TAKES_IT.search(plain) or _CHOOSES.search(clause) and not clause.rstrip(" \t\"'“”„«»").endswith("?")):
            return here[0]
        return None
    if here:
        return None
    if "?" not in plain and (_LEAVES_IT.search(plain) or _PICKS.search(plain) and not re.search(r"\b(?:not|never|\w+n't|which)\b", plain, re.IGNORECASE)):
        return ""
    before = [key for key, name in names.items() if re.search(rf"\b{re.escape(name)}\b", told, re.IGNORECASE)]
    return before[0] if len(before) == 1 and _TAKES_IT.search(plain) and not re.search(r"\b(?:not|\w+n't)\b", plain, re.IGNORECASE) else None


def circle_named(names: dict[str, str], plain: str) -> str | None:
    """The one Circle the player's words name, not asked and not turned down: enough where the reply takes it for the choice (397)."""
    here = [key for key, name in names.items() if re.search(rf"\b{re.escape(name)}\b", plain, re.IGNORECASE)]
    return here[0] if len(here) == 1 and "?" not in plain and not re.search(r"\b(?:not|never|\w+n't|anything\s+but)\b", plain, re.IGNORECASE) else None


def unclaimed(names: dict[str, str], story: str) -> str:
    """The story at the storm-glass without the sentence that gives the character a Circle nobody has chosen: "“Wardstone,” the
    Rector says, and writes it in her book" (measured although the task forbids it, 397)."""
    circle = "|".join(re.escape(name) for name in names.values())
    verdict = re.compile(rf"\s*(?:\[\[[^\[\]]+\]\])?“(?:The\s+)?(?:{circle})(?:\s+Circle)?[.,!]?”(?:\s*,?\s*(?:[a-z]|the\s|(?:Rector|Raabe|Mechthild)\b)[^.!?“”]*[.!?])?")
    left = verdict.sub("", story).strip()
    return left if len(left) > 40 else story


_TONIGHT = _rx(r"\btonight\b")
_LEAVES = _rx(r"\bI\s+(?:\w+ly\s+)?(?:leave|set\s+(?:out|off)|depart)\b|^\W*(?:leave|set\s+(?:out|off)|depart)\b")


def by_night(plain: str) -> str | None:
    """"night" or "midnight" when the character sets out at that hour in these very words, not as a plan or a habit."""
    if "?" in plain or not_now(plain):
        return None
    hour = "midnight" if _AT_MIDNIGHT.search(plain) else "night" if _AT_NIGHT.search(plain) else None
    if hour is None or re.search(r"\b(?:every|each|last)\s+night\b", plain, re.IGNORECASE):
        return None
    # "At night, I sneak to the vault": the hour may stand in a clause of its own
    goes = [part for part in clauses(plain) if _GOES.search(part)]
    if hour == "night" and goes and _LEAVES.search(goes[0]) and not re.search(r"\bat\s+night\b|\bcurfew\b", plain, re.IGNORECASE):
        return None  # "I leave the college tonight": a quarter past eleven, and no ferry goes (measured, 413)
    return hour if goes and not any(SLEEP.search(part) or _TALK.search(part) for part in goes) else None


BY_MORNING = _rx(r"\b(?:(?:early\s+)?in\s+the\s+morning|(?:the\s+)?next\s+(?:morning|day)|the\s+morning\s+after|at\s+(?:dawn|daybreak|sunrise|first\s+light)"
                 r"|(?:after|when)\s+(?:I\s+)?(?:wake\s+up|waking(?:\s+up)?|wake))\b")
_ACTS = _rx(r"\b(?:I|we)\s+(?!(?:promise|say|tell|ask|explain|think|dream|want|will|would|plan|might|could|shall|hope|mean|intend|am|was|have|had"
            r"|wake)\b)\w+")


_SPEAKS = _rx(r"\b(?:I|we)\s+(?:say|tell|ask|explain)\b")
_LEADS = re.compile(r"(?:^|[.!;,])\W*(?:(?:and|then|so|but|now|early|later)\s+)*$", re.IGNORECASE)


def by_morning(plain: str) -> bool:
    """The character does something the next morning in these very words: they sleep first. Not a plan for others."""
    found = BY_MORNING.search(plain)
    if "?" in plain or found is None or _WHEN.search(BY_MORNING.sub(" ", plain)):
        return False
    acts = [part for part in clauses(BY_MORNING.sub(" ", plain)) if part]
    return bool(acts) and _does(acts[0], _LEADS.search(plain[:found.start()]) is not None)


def _does(clause: str, leads: bool) -> bool:
    """The clause is something they do. To speak to somebody counts where the hour stands before it: "In the morning I ask the
    innkeeper", not "I tell Ida we leave in the morning" (413)."""
    act, speaks = _ACTS.search(clause), _SPEAKS.search(clause)
    if speaks is not None and (act is None or speaks.start() < act.start()):
        return leads
    return act is not None


# --- the hour the player's words have reached (decision 412) ---

# measured: "It gets dark. I stay out here tonight", and it was half past two on the clock; the night under the boat became a nap
_DARKENS = _rx(r"\b(?:it(?:['’]s|\s+is)?\s+(?:(?:now|already|slowly|finally|quickly|soon)\s+)?(?:gets?|getting|grows?|growing|turns?|turning)\s+(?:(?:quite|really|properly|completely|slowly)\s+)?dark"
               r"|(?:the\s+)?(?:night|dusk|evening|darkness|twilight)\s+(?:falls?|comes?|sets?\s+in|draws?\s+(?:in|near)|settles?|is\s+(?:falling|coming)|has\s+(?:fallen|come))"
               r"|(?:the\s+)?sun\s+(?:slowly\s+)?(?:sets?|goes\s+down|sinks?|is\s+(?:setting|sinking|going\s+down|down|gone)|has\s+(?:set|gone\s+down))"
               r"|it(?:['’]s|\s+is)\s+(?:(?:now|already|finally|almost|nearly|long)\s+)?(?:evening|night|dusk|night-?time|after\s+dark))\b"
               r"(?!\s+(?:in|inside|down|under|behind|between|early|earlier|sooner|at)\b)")
_EVEN_LEAD = re.compile(r"\W*(?:(?:and|then|so|now|slowly|finally|later|soon|outside|already|at\s+last|meanwhile)\s+)*(?P<when>(?:as|when|once|after|while|as\s+soon\s+as)\s+)?$", re.IGNORECASE)
_BY_EVENING = _rx(r"(?<!until\s)(?<!till\s)(?<!before\s)\b(?:(?:later\s+)?(?:in|that|this)\s+(?:the\s+)?(?:same\s+)?(?:early\s+|late\s+)?evening|at\s+(?:dusk|nightfall|sunset|sundown)"
                  r"|by\s+(?:the\s+)?(?:evening|dusk|nightfall|sunset)|towards?\s+(?:the\s+)?evening|after\s+(?:dark|sunset|dusk|nightfall|sundown))\b")
_DIMS = _rx(r"\b(?:candles?|lamps?|lanterns?|torch(?:es)?|lights?|eyes|shutters?|curtains?|lid|blindfold\w*)\b[^.!?]*\bdark\b")  # it is they who made it dark
_FOR_LATER = _rx(r"\b(?:agree|arrange|invite|suggest|propose|offer|remind|warn|remember|wonder|decide|need|prefer|like|love|know|expect|look\s+forward|mention|appoint|try\s+to\s+remember|'ll|’ll)\b")
_NIGHT_HERE = _rx(r"\b(?:I|we)(?:['’]ll|\s+will)?\s+(?:\w+\s+){0,3}?(?:sleep|lie\s+down|curl\s+up|bed\s+down|camp|stay|spend)\b(?=[^.!?;]*\b(?:tonight|for\s+the\s+night|the\s+(?:whole\s+)?night|overnight|all\s+night)\b)")
# "until I find an empty hut, and stay there for the night" (413)
_STAYS_ON = _rx(r"^\W*(?:(?:and|then)\s+)*(?:sleep|lie\s+down|curl\s+up|bed\s+down|camp|stay|spend)\b(?=[^.!?;]*\b(?:tonight|for\s+the\s+night|the\s+(?:whole\s+)?night|overnight|all\s+night)\b)")
_NO_NIGHT = _rx(r"\b(?:not|never|don['’]t|won['’]t|can['’]t|cannot|ask|wonder|want|wish|hope|plan|like|might|could|would|should|whether|if|where)\b")
UNTIL_EVENING = _rx(r"\b(?:until|till|['’]til)\s+(?:(?:the|late|early|it\s+is|it['’]s|it\s+gets|it\s+grows|in\s+the)\s+)*(?P<till>evening|dusk|dark|nightfall|night(?:\s+falls)?|sunset|sundown|sun\s+(?:sets|goes\s+down))\b"
                    r"|\b(?:all\s+day(?:\s+long)?|the\s+(?:whole|entire|rest\s+of\s+the)\s+day)\b"
                    r"|\b(?:work|toil|help|labou?r|slave)\s+(?:\w+\s+){0,3}?(?:another|a|one)\s+(?:(?:whole|full|entire|second|third)\s+)?day\b")


_BEHIND = _rx(r"\b(?:been|had|was|were|did|after|every|usually|always|often|yesterday)\b")


def by_evening(plain: str) -> str | None:
    """"dark" or "evening" when the player's own words have reached that hour: "It gets dark.", "In the evening I sit in the tavern",
    "I sleep here tonight". Not when they only speak of it, plan for it or stop before it (decision 412)."""
    if "?" in plain:
        return None
    for part in _parts(plain):
        found = _DARKENS.search(part)
        lead = _EVEN_LEAD.fullmatch(part[:found.start()]) if found else None
        if lead is not None and not _DIMS.search(plain) and (not lead["when"] or _acts_now(plain.replace(part[:found.end()], " ", 1))):
            return "dark"
    if any(_NIGHT_HERE.search(part) and not _NO_NIGHT.search(part) for part in clauses(plain)):
        return "evening"
    for sentence in re.split(r"[.!?;]", plain):
        parts = [part for part in clauses(sentence) if part.strip()]
        if any(_STAYS_ON.search(part) and not _NO_NIGHT.search(part) for part in parts[1:]) and _ACTS.search(parts[0]) and not _TALK.search(parts[0]):
            return "evening"
    if _TONIGHT.search(plain) and any(_LEAVES.search(part) for part in clauses(plain)) and _acts_now(plain):
        return "evening"
    found = _BY_EVENING.search(plain)
    return "evening" if found and _acts_now(_BY_EVENING.sub(" ", plain), _LEADS.search(plain[:found.start()]) is not None) else None


def _acts_now(plain: str, leads: bool = False) -> bool:
    """The first thing these words do is done now, not wished, told or arranged."""
    first = next((part for part in clauses(plain) if re.search(r"\w", part)), "")
    return _does(first, leads) and not (_FOR_LATER.search(first) or _LATER.search(first) or _WHEN.search(first))


def until_evening(plain: str) -> str | None:
    """"dark" or "evening" when what the character does goes on until then: "I work until the evening", "all day long" (412)."""
    found = None if "?" in plain else UNTIL_EVENING.search(plain)
    if found is None or _NO_NIGHT.search(plain[max((m.end() for m in _END.finditer(plain) if m.end() <= found.start()), default=0):found.start()]):
        return None
    whole = re.split(r"[.!?;]", plain[:found.end()])[-1]  # "She has been at me all day" is no day's work of theirs
    if _ACTS.search(whole) is None or _BEHIND.search(whole):
        return None
    return "dark" if re.match(r"dark|sun\b|sunset|sundown|night", found["till"] or "", re.IGNORECASE) else "evening"


# --- the timetable (decisions 258, 335, 354) ---

_LESSON = r"(?:lesson|class|lecture|meal)"
_ARTICLE = r"(?:(?:the|my|this|today's|our|a)\s+)?"
_WHICH = rf"{_ARTICLE}(?:(?:next|first|last|quick|late|early|morning['’]s|afternoon['’]s)\s+)?$"
AFTER_CLASS = _rx(rf"\bafter\s+{_ARTICLE}(?:next\s+)?(?:lesson|class|lecture)\b")
CLASSES = frozenset({"class", "classes", "lesson", "lessons", "lecture", "lectures"})
_TABLE = frozenset({"breakfast", "lunch", "supper", "dinner", "meal", "feast", "opening feast"})
# decision 404: a lesson or meal is gone to only when the words go there. Its name alone is no reason: "I don't feel like Storm Lore",
# "I ditch Storm Lore with Ida" and 26 more of 42 such sentences had taken the character into the lesson they stayed away from
_STAYS_AWAY = _rx(r"\b(?:not|never|no|nobody|neither|nor|without|refus\w+|avoid\w*|rather|than|should|would(?!\s+like\s+to)|could|might|supposed|ought|if|whether|unless|instead\s+of|hate|forget"
                  r"|skip\w*|miss\w*|cut\w*|ditch\w*|bunk\w*|blow\w*|dodge|ignore|past|while|tell|ask|let(?!['’]s|\s+us)|watch|see|send|persuade|convince|order|help|warn|remind)\b|n['’]t\b")
_OTHERS_GO = _rx(r"\b(?:they|others|every(?:one|body)|(?:the|all|my|most|many|some)\s+(?:\w+\s+)?\w+s)\s+(?:all\s+|now\s+)?$")
_ON_THE_WAY = _rx(r"\b(?:go|going|walk|walking|run|running|head|heading|hurry|hurrying|stroll|return|come|get|make\s+(?:my|our)\s+way|trudge|march|rush|dash|slip|sneak|creep|follow|accompany|take|bring|lead|drag"
                  r"|invite|on\s+(?:my|our)\s+way|off|on|back|over|turn\s+up|show\s+up|late)\b[^.!?;,]*\b(?:to|into)\s+" + _WHICH)
_MAKES_FOR = _rx(r"\b(?:head|heading|leave|set\s+(?:off|out)|time|stay|sit(?:\s+down)?|arrive|show\s+up|turn\s+up|late|dressed|changed|ready|hall|wait|waiting)\s+(?:\w+\s+)?for\s+" + _WHICH)
_WALKS_FOR = _rx(r"\b(?:go|walk|run|head|hurry|come|return)\b[^.!?;,]*\bfor\s+" + _WHICH)  # "to the Storm Hall for my examination", but not "to the kitchen for lunch"
_TAKES_PART = _rx(r"\b(?:attend|attending|join|visit|sit\s+through|take\s+part\s+in|sit|take|face|serve|start|begin)\s+" + _WHICH)
_SITS_IN = _rx(r"\b(?:am|['’]m|are|['’]re|sit|sitting|settle|seat|listen|listening|arrive|appear|stay|talk|chat|speak|meet|join|whisper|eat|show\s+up|turn\s+up|take\s+notes)\b(?:(?!\b(?:in|at|by|on|outside|near|under)\b)[^.!?;,])*\b(?:in|at)\s+" + _WHICH)
_EATS = _rx(r"\b(?:have|having|eat|eating|enjoy|grab|share)\s+" + _WHICH)
_ELSEWHERE = _rx(r"^\s+(?:\w+\s+){0,3}?(?:at|in|by|on|under|outside|near)\s+(?!the\s+(?:storm\s+)?hall\b|peace\b|silence\b|time\b)|^\s+to\b")
_AT_IT = _rx(rf"^\s*(?:(?:then|and|later|so|well|now)\s+)*(?:at|in)\s+{_WHICH}")
_THROUGH_IT = _rx(rf"^\s*(?:(?:then|and|later|so|well|now)\s+)*(?:during|over)\s+{_WHICH}")
_BARE = _rx(rf"^\s*(?:(?:okay|ok|well|then|now|so|next|and|off\s+to|on\s+to|time\s+for|it['’]s\s+time\s+for)\s+)*{_WHICH}")
_AWAY_FROM_IT = _rx(r"\b(?:go|walk|run|sneak|slip|stay|leave|climb|creep|steal|search|swim|sleep|ride|fly|hide|skip|work|train|practi[sc]e|follow|fetch|wait\s+(?:in|at|by|outside))\b")
_AT_THE_TABLE = _rx(r"\b(?:sit|eat|listen|ask|whisper|talk|chat|pass|take\s+notes|copy|lean|tell|answer|raise)\b")


# "What did I miss?" I ask Linus at supper: asked at eight in the morning, of nobody (measured, 412)
_WITH_THEM_AT_IT = _rx(r"^\s*(?:(?:then|and|later|so|well|now)\s+)*I\s+(?:ask|tell|meet|join|greet|(?:sit|talk|speak|chat|eat|whisper)\s+(?:down\s+)?(?:to|with|beside|by|next\s+to))"
                       r"\s+(?:(?!(?:that|if|whether|to|about|what|how|who|why|when|where|not|be)\b)[\w'’-]+\s+){1,3}?at\s+(?:the\s+)?$")


def attends(names: set[str] | frozenset[str], plain: str) -> bool:
    """The words go to the lesson or meal, now: "I go to lunch", "At lunch I sit with Ida", "Off to Storm Lore". Who stays away from
    it, talks of it, lets others go or only does something at that hour is left where they are (decision 404)."""
    pattern = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return any(_goes_there(found, plain) for found in re.finditer(rf"\b(?:{pattern})\b", plain, re.IGNORECASE))


def _goes_there(found: re.Match[str], plain: str) -> bool:
    start = max((m.end() for m in _END.finditer(plain) if m.end() <= found.start()), default=0)
    end = min((m.start() for m in _END.finditer(plain) if m.start() >= found.end()), default=len(plain))
    lead, rest = plain[start:found.start()], plain[found.end():end]
    rest_of_it = re.split(r"[.!?;\n]", plain[found.end():])[0]
    if found.group().casefold() in _TABLE and _WITH_THEM_AT_IT.search(lead):
        return not _AWAY_FROM_IT.search(rest_of_it)
    if _STAYS_AWAY.search(lead) or _IDLE_MEAL.search(lead):
        return False
    if re.match(r"\s+(?:is|was|isn['’]t|wasn['’]t|sounds?|looks?|smells?|tastes?|will|would|can|could|had|has)\b", rest, re.IGNORECASE):
        return False  # "Lunch is overrated", said in the library, and they stood in the dining hall (394)
    way = _ON_THE_WAY.search(lead) or found.group().casefold() not in _TABLE and _WALKS_FOR.search(lead) or _MAKES_FOR.search(lead) or _SITS_IN.search(lead) or _TAKES_PART.search(lead)
    if way is not None:
        return not _OTHERS_GO.search(lead[:way.start()]) and not (_TAKES_PART.search(lead) and re.match(r"\s+to\b", rest))
    if _EATS.search(lead):
        return found.group().casefold() in _TABLE and not _ELSEWHERE.match(rest)
    if _AT_IT.search(lead):
        return not _AWAY_FROM_IT.search(rest_of_it)
    if _THROUGH_IT.search(lead):
        return _AT_THE_TABLE.search(rest_of_it) is not None and not _AWAY_FROM_IT.search(rest_of_it)
    opens = start == 0 or re.search(r"[.!?\n]\s*$", plain[:start]) is not None
    return opens and _BARE.search(lead) is not None and re.match(r"\s*(?:$|with\b|first\b|now\b|then\b|together\b)", rest, re.IGNORECASE) is not None


def to_class(plain: str) -> bool:
    """ "I go to class", now: the next lesson there is (335)."""
    return attends(CLASSES, plain) and not re.search(r"\b(?:tomorrow|later|soon|some\s?day|one\s+day)\b", plain, re.IGNORECASE)


_IDLE_MEAL = _rx(r"\b(?:enough|hop(?:e|ing)|hungry|starving|smells?|here\s+(?:only\s+|just\s+)?for|finish)\b")


_CHALLENGES = _rx(
    r"\bchallenge\b[^.!?;]*\b(?:duel|fight|bout|match)\b|\bchallenge\s+(?:you|him|her|them)\b(?=\s*(?:[.,!;”\"]|here|now|$))|\b(?:fight|duel)\s+me\b|\bface\s+me\b(?!\s+(?:when|while|and\s+tell))"
    r"|\b(?:duel|(?:a|this|that|our|to|for)\s+duel\s+(?:with|against))\s+(?:you|him|her|with)\b|\blet['’]?s\s+(?:duel|fight\s+(?:it\s+out|this\s+out)|(?:settle|end)\s+(?:this|it)\s+(?:with\s+(?:our\s+)?(?:wands?|magic)|in\s+a\s+duel))"
    r"|\ba\s+duel\s*[,:!.]+\s*(?:right\s+)?(?:here|now|tonight|then|you\s+and\s+(?:I|me))\b"
    r"|\bdemand\s+(?:satisfaction|a\s+duel)\b|\b(?:want|have|fight)\s+a\s+duel\b|\b(?:throw|cast|fling)\s+(?:down\s+)?my\s+(?:glove|gauntlet)\b|\bdraw\s+your\s+wand\b|\bwands\s+out\b")
_NO_CHALLENGE = _rx(r"\b(?:not|never|don['’]t|won['’]t|wouldn['’]t|can['’]t|if|whether|would|could|ask|asks|about|watch|saw|see|heard|yesterday|once)\b")
_ASKS_DUEL = _rx(r"\b(?:ask|invite|dare)\s+(?:\w+\s+){1,4}(?:(?:for|to)\s+(?:a\s+)?duel|(?:whether|if)\s+(?:he|she|they)(?:['’]d|\s+would|\s+will)\s+(?:duel|fight))\b")
_TAKES_DUEL = _rx(
    r"\b(?:accepts?|as\s+you\s+(?:wish|like|please)|with\s+pleasure|gladly|very\s+well|so\s+be\s+it|oblige|no\s+reason\s+to\s+(?:deny|refuse)|i['’]?m\s+ready|let['’]s\s+(?:see|begin|do|get|settle)|show\s+me\s+what"
    r"|on\s+your\s+guard|when(?:ever)?\s+you(?:\s+are|['’]re)\s+ready|your\s+move|after\s+you|you\s+first|come\s+(?:on|at\s+me)\s*(?:then)?|(?:draws?|draw(?:ing|n)|raises?|raising|lifts?|lifting|levels?|levell?ing)\s+(?:his|her|their|a|the)\s+(?:\w+\s+)?(?:wand|focus|hands?|guard|ward)"
    r"|takes?\s+(?:up\s+)?(?:his|her|their)\s+(?:stance|position|place|mark)|steps?\s+(?:out\s+)?(?:onto|into)\s+the\s+(?:sand|circle|ring|middle|cent(?:re|er)|open))\b")
_REFUSES_DUEL = _rx(
    r"\b(?:refus(?:es?|ing|al)|declin(?:es?|ing)|will\s+not\s+(?:fight|duel)|won['’]t\s+(?:fight|duel|be)|(?:do\s+not|don['’]t)\s+(?:fight|duel|have\s+time)|not\s+(?:here|today|now|tonight|worth|interested|going\s+to)|another\s+(?:time|day)"
    r"|tomorrow|no\s+(?:duels?|fighting|thank)|(?:forbidden|forbids?)|shakes?\s+(?:his|her|their)\s+head|waves?\s+(?:you|it|the\s+challenge)\s+(?:off|away|aside)|(?:turns|walks)\s+away|steps?\s+between\s+you)\b")


def takes_duel(story: str) -> bool:
    """The story has whoever was challenged take it up, and nobody refuse, put it off or step between (396)."""
    return _TAKES_DUEL.search(story) is not None and _REFUSES_DUEL.search(story) is None


def challenges(text: str) -> bool:
    """The player's words, spoken ones too, challenge someone to a duel. "Fight me, here and now, before witnesses" was heard
    as talk, and four rounds of magic were rolled against nobody (measured, 396)."""
    return any(_ASKS_DUEL.search(part) or _CHALLENGES.search(part) and not _NO_CHALLENGE.search(part) for part in re.split(r"(?<=[.!?;])\s*", text))


def ends(names: set[str], plain: str) -> bool:
    """The words wait for the end of what is on now: "after the lesson", "when supper is over"."""
    what = "|".join([_LESSON, *(re.escape(n) for n in sorted(names, key=len, reverse=True))])
    if re.search(rf"\b(?:ask|look|call|long|yearn)\s+after\s+{_ARTICLE}(?:{what})\b", plain, re.IGNORECASE):
        return False
    return re.search(rf"\bafter\s+{_ARTICLE}(?:{what})\b"
                     rf"|\b(?:when|once|until|till|as\s+soon\s+as)\s+{_ARTICLE}(?:{what})\s+(?:is\s+(?:over|done|finished)|ends?|finishes|lets\s+out)\b"
                     rf"|\b(?:the\s+)?end\s+of\s+{_ARTICLE}(?:{what})\b", plain, re.IGNORECASE) is not None


# --- the way to a place or a person (decisions 318, 322, 336, 353) ---

_WALK = _rx(r"\b(?:go|walk|run|head|hurry|stroll|climb|sneak|creep|return|wander|march|stride|ride|slip|set\s+out|make\s+(?:my|our)\s+way|lead|take|follow"
            r"|bring|travel|sail|flee|rush|dash|come|cross|step|move|back|down|up|over"
            r"|rent|spend|sleep|eat|drink|dine|study|read|work|sit|train|practi[sc]e|wait|meet)\b")  # done only there (353)
SETS_OUT = _rx(r"\b(?:go|walk|run|head|hurry|wander|march|ride|sail|flee|return|make\s+(?:my|our)\s+way)\b")  # for a land far off (382)
_STAYS = _rx(r"\b(?:rent|spend|sleep|eat|drink|dine|study|read|work|sit|train|practi[sc]e|wait|meet)\b")
_TO = r"(?:to|into|towards?|up\s+to|down\s+to|over\s+to|back\s+to|out\s+to|for)\s+(?:(?:the|my|our)\s+)?(?:old\s+)?$"
_IN = r"(?:in|at|by|inside|on)\s+(?:(?:the|my|our)\s+)?$"


def _place(name: str) -> re.Pattern[str]:
    return re.compile(rf"\b{re.escape(re.sub(r'^the ', '', name, flags=re.IGNORECASE))}\b(?!['’]s)", re.IGNORECASE)


def heads_for(names: tuple[str, ...], plain: str) -> bool:
    """The character sets out for a place that goes by one of `names`, now, not as a plan or in talk."""
    if _IF.search(plain):
        return False
    for clause in _parts(plain):
        for name in names:
            found = _place(name).search(clause)
            if found is None or _LATER.search(clause):
                continue
            lead = clause[:found.start()]
            to = re.search(rf"\b{_TO}", lead, re.IGNORECASE) and _WALK.search(lead)
            there = re.search(rf"\b{_IN}", lead, re.IGNORECASE) and _STAYS.search(lead)
            if (to or there or re.search(r"\b(?:visit|enter|leave\s+for)\s+(?:the\s+)?$", lead, re.IGNORECASE)) and not _TALK.search(lead):
                return True
    return False


_BOAT = r"(?:ferry|ferry\s?boat|boat|skiff|barge|rowing\s?boat)"
_BOARDS = _rx(rf"\b(?:board(?:ing)?|(?:step|stepping|climb|climbing|hop|hopping|jump|jumping|get|getting|clamber)\s+(?:aboard|(?:on|onto|on\s+to|into|in)\s+(?:the|his|her|your|that)\s+(?:\w+\s+)?{_BOAT})"
              rf"|(?:take|catch)\s+the\s+(?:next\s+|first\s+|last\s+)?{_BOAT}"
              r"|(?:get|take|row|bring|carry|ferry|sail)\s+(?:us|me)\s+(?:across|over)|(?:cross|row\s+(?:across|over))\s+the\s+(?:lake|water|river))\b")


def boards(plain: str) -> bool:
    """The character takes the ferry they stand at ("I step onto the ferry", "just get us across"), now (394)."""
    plain = re.sub(r"[^.!?]*\?", " ", plain)  # "What does it cost to take the ferry?"
    return not _IF.search(plain) and any(
        found is not None and not _LATER.search(clause) and not _TALK.search(clause[:found.start()])
        for clause in _parts(plain) for found in [_BOARDS.search(clause)])


# decision 413: "I ask in the harbour for a ship that goes north to Kaldvik", a good roll, and they were there, thirteen days later
_ASKS_WAY = _rx(r"\b(?:ask(?![^.!?]*\bto\s+(?:take|bring|carry|drive|row|let|come)\b)|inquire|enquire|look(?:\s+around)?\s+for|search\s+for|find\s+out|wonder|want\s+to\s+know)\b")
_GOES_OFF = _rx(r"(?:\b(?:I|we|and|then|let['’]?s|let\s+us)|(?:['’](?:ll|re|m))|^\W*)\s*(?:(?:then|\w+ly|start|begin|keep|to)\s+)*(?:go(?:ing)?|walk(?:ing)?|rid(?:e|ing)|sail(?:ing)?|travel(?:ling|ing)?"
                r"|journey|board|embark|set\s+(?:out|off|sail)|leave|leaving|depart|head|follow|march|hike|wander|continue|return|cross|flee|run|fly|drive|hurry|hire|join|stow\s+away|sneak|hitch\w*"
                r"|make\s+(?:for|(?:my|our)\s+way)|(?:take|catch)\s+(?:the|a|an|my|our|that|this)|(?:get|climb|step|hop)\s+(?:on|in|into|onto|up|aboard)|let\s+\w+\s+(?:take|bring)|sign\s+on|accept)\b")


def only_asks_the_way(plain: str, names: tuple[str, ...] = ()) -> bool:
    """The words ask or look for a passage and do not begin the journey: nothing after the asking goes, nor does anything before it
    go to a place by one of `names`."""
    parts = clauses(plain)
    asks = [number for number, part in enumerate(parts) if _ASKS_WAY.search(part)]
    if not asks or any(_GOES_OFF.search(part) for part in parts[asks[-1] + 1:]):
        return False
    return not any(_GOES_OFF.search(part) and not _ASKS_WAY.search(part) and any(_place(name).search(part) for name in names) for part in parts)


# whoever gives a lift goes their own way at the end of it (413)
LIFT = _rx(r"\b(?:take|bring|carry|drive|give)\s+(?:me|us)\s+(?:along|with|a\s+(?:lift|ride)|to|as\s+far|part\s+of)\b|\bride\s+along\b|\ba\s+(?:lift|ride)\b|\bhitch\b")


def names_place(names: tuple[str, ...], plain: str) -> bool:
    """One of these names stands after "to", "at", "by" anywhere in the words, also as a plan (decision 337)."""
    return any(re.search(rf"\b(?:{_TO}|{_IN}|(?:near|outside|before|in\s+front\s+of)\s+(?:the\s+)?$)", plain[:found.start()], re.IGNORECASE)
               for name in names for found in _place(name).finditer(plain))


_SEEK = _rx(r"\b(?:look(?:ing)?\s+for|search\s+for|seek\s+out|seek|find|visit|(?:go|walk|run|head|hurry|return|stroll|sneak|come)\s+(?:(?!up\b|over\b|across\b)\w+\s+){0,2}?to)\s+"
            r"(?:(?:see|find|look\s+for|visit|talk\s+to|speak\s+to|speak\s+with|the)\s+)?(?:(?:magister|magistra|brother|mother|rector|old|young|dear)\s+)?$")


def seeks(name: str, plain: str) -> bool:
    """The character goes to find this person ("I look for Wendel", "I go to Ida"), now, not in talk (decision 322)."""
    if _IF.search(plain):
        return False
    for clause in _parts(plain):
        found = names_in(name, clause)
        if found and (sought := _SEEK.search(clause[:found.start()])) and not _LATER.search(clause) and not _TALK.search(
                clause[:sought.start()]):
            return True
    return False


# someone is spoken to or touched by name: "I ask Casimir", "I play cards with Konrad" (decisions 336 and 354)
_ADDRESS = _rx(
    r"\b(?:ask|beg|tell|show|give|hand|kiss|hug|greet|challenge|insult|thank|rob|accuse|mock|tease|provoke|watch|follow|shadow|threaten|help|warn"
    r"|comfort|pester|bribe|blackmail|confront|interrupt"
    # "I walk up to Casimir" is a few steps, not the way across the lake after him (measured: 37 minutes, 398)
    r"|(?:go|walk|step|stroll|run|rush|storm|stride|head|come|sneak)\s+(?:(?:right|straight|back|quietly|slowly)\s+)?(?:up|over|across)\s+to|(?:talk|speak|say|apologi[sz]e|confess|lie|whisper|listen|wave|sit|stand|play|dance|drink|eat|bet"
    r"|gamble|fight|argue|quarrel|flirt|eavesdrop|spy|join|steal|side)\b(?:\s+(?!and\b|to\b|with\b|from\b|on\b|by\b|at\b)[\w']+){0,3}?\s+(?:to|with|from|on|by|at|beside|next\s+to))"
    r"\s+(?:(?:magister|magistra|brother|mother|rector|old|young|dear|the|quietly|secretly|openly)\s+){0,2}$")
_BORROWS = _rx(r"\bborrow\s+(?:[\w']+\s+){1,4}from\s+$")


def addresses(name: str, plain: str) -> bool:
    """The character speaks to this person or does something to them now, not to another about them."""
    if _WHEN.search(plain):
        return False
    for clause in _parts(plain):
        found = names_in(name, clause)
        # "I ask Lene whether she comes along tomorrow" asks now: tomorrow counts only before the asking
        if found and re.match(r"\s+(?:tomorrow|later|soon)\b", clause[found.end():], re.IGNORECASE):
            continue
        if found and not _LATER.search(lead := clause[:found.start()]) and (_ADDRESS.search(lead) or _BORROWS.search(lead)):
            return True
    return False


_WITH = re.compile(r"\b[Ww]ith\s+((?i:(?:magister|magistra|brother|mother|rector)\s+)?[A-ZÄÖÜ][\wäöüß]{2,}"
                   r"|(?:her|him)(?=\s*(?:$|[.,;!?]|(?:to|into|down|up|back|over|and|along|for|in|on|at|through|now|outside|across)\b)))"
                   r"|\b(?:[Tt]ake|[Bb]ring|[Ll]ead|[Dd]rag)\s+(her|him|[A-ZÄÖÜ][\wäöüß]{2,})\s+(?=(?:along|with|to|into|down|up|over|out)\b)")


def with_whom(plain: str) -> str | None:
    """Whom the words take along: a name, "her" or "him"."""
    found = _WITH.search(plain)
    return (found[1] or found[2]) if found else None


# --- things and money (decisions 334 to 342, 348 to 355) ---

_STOP = (r"(?:to|for|and|with|as|so|from|in|into|on|onto|at|if|that|while|but|of|off|back|before|after|when|now|right|again|instead|over|because|under"
         r"|up|out|by|then|please|too|there|here|is|are|who|which)")
_THING = rf"((?:(?!{_STOP}\b)[\w'’-]+\s*){{1,4}})"
_LIFTED = _rx(rf"\b(?:steal|pocket|take|grab|snatch|lift|pilfer|filch|swipe|put|slip|stuff|pack|hide|tuck|conceal|stash|slide|shove|get|pull|draw|fish|pick\s+up|rob)\s+(?:out\s+)?"
              rf"(?:(?:one|some|two|three)\s+of\s+)?(?:(?:a|an|the|some|one|two|three|his|her|their|{_NAME}['’]s)\s+){{0,2}}{_THING}")
_COUNTS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def lifted(text: str) -> str:
    """The thing a hand reaches for in the player's words, "" when they name none (decision 400)."""
    found = _LIFTED.search(text)
    thing = found[1].strip(" '’-") if found else ""
    return "" if thing.casefold() in ("it", "them", "him", "her", "one", "that", "this") else thing[:60]


NOT_NOW = _rx(r"\b(?:not|don't|never|later|tomorrow|soon|if|when|until|unless|promise|offer|could|would|want|wish)\b")

# "pay" for the bill, not a visit, attention or respects
SETTLES = _rx(r"\bpay\b(?!\s+(?:(?:\w+\s+)?attention|a\s+visit|\w+\s+a\s+visit|(?:my|her|his|their)?\s*respects|heed|no|nothing|later|tomorrow|the\s+price)\b)")
PIECE = _rx(r"\b(?:each|apiece|a\s+piece|per\s+piece|the\s+piece|every\s+one|for\s+one|per)\b")
PURSE = _rx(r"\b(?:purses?|wallet|money|coins?|coin\s+purse|groschen|gulden|pfennigs?)\b")
BUYS = _rx(r"\b(?:buy|purchase|order|get\s+(?:me|myself))\b")
_WARE = _rx(rf"\b(?:buy|purchase|order|get)\s+(?:(?:me|myself|us|her|him|them|{_NAME})\s+)?(a|an|one|two|three|four|five|six|seven|eight|nine|ten|\d{{1,2}})\s+{_THING}")
_NO_WARE = _rx(r"\b(?:rooms?|beds?|meals?|drinks?|beers?|ales?|wines?|mugs?|cups?|bowls?|soup|stew|supper|breakfast|lunch|dinner|rounds?|passage|tickets?|night"
               r"|couple|few|pint|glass|plate)\b")  # had at once, not carried off: that is paid (342)


def ware(plain: str) -> tuple[int, str] | None:
    """How many of what the player's words buy, where they say it plainly and it is a thing to keep."""
    found = _WARE.search(plain)
    if found is None or _LATER.search(plain) or _WHEN.search(plain) or "?" in plain or _NO_WARE.search(found[2]):
        return None
    count = found[1].casefold()
    return int(count) if count.isdigit() else _COUNTS[count], found[2].strip()


_GIVES = _rx(r"\b(?:give|gift|hand|pass|bring|present|slip)\b([^.!?;]*)")
DECLINES = _rx(r"\b(?:declin(?:es?|ing)|refus(?:es?|ing)|waves?\s+(?:it|them|you)\s+(?:off|away))\b|\bpush(?:es)?\s+(?:it|them|the\s+\w+)\s+(?:back|away)\b"
                r"|\b(?:doesn't|does\s+not|won't|will\s+not)\s+(?:take|want|accept|touch)\s+(?:it|them|the)\b|\bkeep\s+(?:it|them)\b|\bshakes?\s+(?:his|her|their)\s+head\b")


def _titled(title: str) -> re.Pattern[str]:
    """A thing by its title, in singular and plural: "honey sweets" also as "a honey sweet"."""
    stem = re.escape(title[:-1] if title.endswith("s") and not title.endswith("ss") else title)
    return re.compile(rf"\b{stem}(?:es|s)?\b", re.IGNORECASE)


def gives(plain: str, things: dict[str, tuple[str, int]]) -> tuple[str, int] | None:
    """Which thing of the pack ({id: (title, how many)}) the player's words give away now, and how many (decision 338)."""
    if "?" in plain or _WHEN.search(plain):
        return None
    for found in _GIVES.finditer(plain):
        clause = found[1]
        if NOT_NOW.search(clause) or _LATER.search(_END.split(plain[:found.start()])[-1]):
            continue  # "I ask Ida whether I should give her …"
        for title, have in sorted(things.values(), key=lambda thing: -len(thing[0])):
            named = _titled(title).search(clause) or (_titled(title.split()[-1]).search(clause) if " " in title else None)
            if named is None:
                continue
            count = re.search(r"\b(all|both|\d{1,2}|" + "|".join(_COUNTS) + r")\s+(?:(?:of\s+)?(?:my|the)\s+)?(?:\w+\s+)?$", clause[:named.start()], re.IGNORECASE)
            word = count[1].casefold() if count else "one"
            return title, have if word in ("all", "both") else int(word) if word.isdigit() else _COUNTS[word]
    return None


_OWN_THING = _rx(rf"\bmy\s+{_THING}")  # "give him my apple pie": the thing of one's own that is given
# a body part, a word, money, what one wears: nothing that is looked for in the pack
_NO_THING = _rx(r"^(?:hands?|arms?|fingers?|forehead|shoulders?|cheek|mouth|lips|head|heart|life|love|trust|attention|word|honou?r|secrets?|story|stories"
                r"|information|knowledge|truth|soul|news|promise|help|blessing|name|money|purse|coins?|groschen|pfennigs?|gulden|best|opinion|answers?"
                r"|thanks|respects?|regards|consent|permission|agreement|debts?|share|part|mother|father|brother|sister|friends?|seat|place|body|back|support|side|time"
                r"|pockets?|sleeves?|satchel|pack|backpack|sock|lap|coat|jacket|cloak|robes?|dress|skirt|clothes|scarf|handkerchief|gloves?|hat|cap|hood|shoes?|boots?|shirt|belt"
                r"|blanket|trunk|bag|pen|quill|notebook|notes|homework|smile|condolences|apology|apologies|reasons?|turn|all|own|report)$")
_SELLS = _rx(rf"\b(?:sell|pawn)\s+(?:(?:her|him|them|{_NAME})\s+)?(?:the|my|an?|this)\s+{_THING}")


def gives_missing(plain: str, titles: list[str]) -> str | None:
    """The thing of their own the player's words give away now that is not in the pack (decision 351)."""
    if "?" in plain or _WHEN.search(plain):
        return None
    given = [(m[1], own[1]) for m in _GIVES.finditer(plain) if (own := _OWN_THING.search(m[1]))]
    given += [(m[0], m[1]) for m in _SELLS.finditer(plain)]
    held = {word.casefold().rstrip("s") for title in titles for word in re.findall(r"\w+", title)
            if len(word) > 2 and word.casefold() not in ("from", "for", "the", "with")}
    for words, thing in given:
        named = re.findall(r"[\w'’-]+", thing)
        if not named or NOT_NOW.search(words) or _NO_THING.match(named[-1]):
            continue
        if not held & {word.casefold().rstrip("s") for word in named if len(word) > 2}:
            return " ".join(named)
    return None


_PICKED = _rx(rf"\b(?:pick\s+up|pick|take|pocket|grab|collect|gather)\s+(?:me\s+)?(?:an?|the|one|some|this|that)\s+{_THING}")


def picked(plain: str) -> str | None:
    """The thing the player's words pick up from where it lies."""
    found = _PICKED.search(plain)
    return found[1].strip() if found else None


# work someone pays for (decisions 355 and 360): hauling, a trade, a service, a show
# "working in the kitchen", said of a whole winter, brought nothing before the -ing was read (394)
WORKS = _rx(r"\b(?:(?:work|toil|labou?r|haul|unload|scrub|sew|mend|repair|harvest|earn|perform|busk)(?:ing)?|dig(?:ging)?|chop(?:ping)?|forg(?:e|ing)|help(?:ing)?\s+out|lending\s+a\s+hand"
            r"|carry\b[^.!?;]*\b(?:crates?|sacks?|barrels?|loads?|cargo|messages?|parcels?)|deliver\b[^.!?;]*\b(?:messages?|parcels?|letters?|goods)"
            r"|(?:sing|play|dance|juggle)\b[^.!?;]*\b(?:for\s+(?:money|coins?|pennies|a\s+few|supper)|crowd|guests|patrons|tavern|inn|taproom|market)"
            r"|(?:stand|keep)\s+(?:guard|watch)|escort(?:ing)?|wait(?:ing)?\s+tables|lend\s+a\s+hand|(?:take|do|finish)\s+(?:the|a|this|that)\s+(?:job|shift|commission))\b")
SELLS = _rx(r"\b(?:sell|pawn)\b")
# weeks in a hut of one's own had cost what a room at the inn costs, and the fish they lived on as well (measured twice of two, 413)
OWN_ROOF = _rx(r"\b(?:(?:hut|cabin|cottage|cave|tent|shack|camp|ruin|shelter|barn|hermitage)|my\s+(?:own\s+|new\s+)?(?:house|home|room|place|rooms|farm))\b")
OWN_FOOD = _rx(r"\b(?:fish(?:ing)?|hunt(?:ing)?|trap(?:s|ping)?|forag(?:e|ing)|gather(?:ing)?|live\s+(?:off|on)\s+the\s+land|(?:grow|plant|dig|tend|farm)\w*[^.!?;]*\b(?:garden|field|vegetables?|turnips?|cabbages?|food))\b")
FOR_HIRE = _rx(r"\b(?:work(?:ing)?\s+(?:for|as|at|in|there|here)|earn|sell|job|wages?|hire\w*|for\s+(?:money|pay|coins?)|help(?:ing)?|lend\w*\s+a\s+hand|haul|unload|harvest|deliver|escort|guard)\b")
A_CHARGE = _rx(r"\b(?:costs?|rent|you\s+(?:owe|pay)|(?:room|bed|stall|stable|lodging)\s+is|for\s+(?:the|a|this)\s+(?:room|bed|stall|stable|horse))\b")  # so much a day, and no wage

# --- people ---


def names_in(name: str, text: str) -> re.Match[str] | None:
    """A part of a person's name as a whole word, not what is theirs ("Ida's book")."""
    return re.search(rf"\b{re.escape(name)}\b(?!['’]s\b)", text, re.IGNORECASE)


def names(name: str, text: str) -> bool:
    """A part of a person's name as a whole word, also in the genitive ("Ida's book")."""
    return re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) is not None
