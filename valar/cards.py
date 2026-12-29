"""Rule cards on demand (decision 400): the prompt stays short, and the rule for a rare thing lies on the table when it comes up.

Every change the storyteller may propose has its form in the task. Most are for things that happen seldom: a loan, a sentence of
the law, a duel. Such a form is a card: it is shown when the player's words, what was told last or the state of the game call for
it. What is not shown still counts when it is proposed: a card is a reminder, never a prohibition."""

import re

from valar import rules

ON_DEMAND = 1  # 0: every card in every turn, as before decision 400


def _words(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{pattern})\b", re.IGNORECASE)


_MONEY = "|".join(re.escape(name) for name, _ in rules.CURRENCY)
_WAYS = (r"go(?:es|ing)?|set(?:s|ting)?\s+(?:out|off)|on\s+foot|walk\w*|rid(?:e|es|ing)|sail\w*|fly|flies|flying|travel\w*|journey|head\w*|leav(?:e|es|ing)|follow\w*|wander\w*|explor\w+|roads?|paths?|ways?"
         r"|where|villages?|towns?|farms?|inns?|ruins?|hills?|forests?|woods?|rivers?|coast|mountains?|north|south|east|west|map|look\w*|search\w*"
         r"|across|beyond|distance|home|from|visit\w*")
CARDS: dict[str, re.Pattern[str]] = {
    "new_place": _words(_WAYS),
    "buy": _words(rf"{_MONEY}|buy\w*|bought|sell\w*|sold|prices?|cost\w*|coins?|money|purse|order\w*|shops?|stalls?|market\w*|merchants?|traders?|pedlars?|counter|deal|wares"),
    "borrow": _words(r"lend\w*|lent|loans?|borrow\w*|ow(?:e|es|ed|ing)|debts?|pawn\w*|pledg\w+|advance|interest|repay\w*|pay\s+\w+\s+back"),
    "sentence": _words(r"watch(?:man|men)?|guards?|arrest\w*|sergeant|law|fine[ds]?|stocks|cells?|dungeon|jail|prison|caught|surrender\w*|thief|theft|steal\w*|stole"),
    "circle": _words(r"circles?|trial|storm-glass|glass|feast|choos\w+|chose"),
    "learn": _words(r"learn\w*|teach\w*|taught|lessons?|class|formula\w*|spells?|show\w*"),
    "growth": _words(r"learn\w*|teach\w*|taught|lessons?|class|stud(?:y|ies|ying|ied)|practi[sc]\w+|train\w*|exercis\w+|books?|read\w*|show\w*|explain\w*|watch\w*|understand\w*"),
    "milestone": _words(r"won|victor\w+|defeat\w*|beaten|saved|rescued|free[ds]?|triumph\w*|at\s+last|finally|pass(?:ed)?|examin\w+|graduat\w+|dead|over|done"),
    "appointment": _words(r"meet\w*|tomorrow|tonight|later|evening|afternoon|noon|midnight|dawn|dusk|\w+\s+o['’]clock|\d{1,2}:\d\d|(?:mon|tues|wednes|thurs|fri|satur|sun)day"
                          r"|appointment|invit\w+|see\s+you|after\s+(?:the\s+)?(?:lesson|class|dinner|supper|breakfast|lunch|curfew)"),
    "duel": _words(r"duel\w*|challeng\w+|wands?|fight\w*|yield\w*|satisfaction|second"),
    "timetable": _words(r"lessons?|class(?:es)?|lectures?|timetable|schedule|breakfast|lunch|supper|dinner|meals?|feast|exams?|examinations?|curfew|homework"
                        r"|what['’]?s\s+next|teach\w*|attend\w*"),  # when the talk is of it (404)
    "thread": _words(r"(?!)"), "gone": _words(r"(?!)"), "found": _words(r"(?!)"),  # by the state alone
    "afield": _words(_WAYS),  # what lies further off, with the distances
    "locked": _words(rf"{_WAYS}|enter\w*|open\w*|lock\w*|doors?|gates?|grille|keys?|break\w*|forc\w+|climb\w*|sneak\w*|slip\w*|into|inside"),
}


def shown(kind: str, words: str, state: frozenset[str] = frozenset()) -> bool:
    """Whether the form for this kind of change stands in the task. `state`: the kinds the game itself calls for now."""
    return not ON_DEMAND or kind not in CARDS or kind in state or CARDS[kind].search(words) is not None
