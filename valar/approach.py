"""How the character goes about a weighty roll (decision 389): chosen before the die, on the page of the roll.

As said: the roll as it always was. Carefully: slower and a little harder, never brilliant, but a near miss costs nothing and
gains nothing. All in: better odds, but every miss is as bad as it gets, and it wears the character out. Magic can also take more
charge than it needs. Everyday rolls and hearings know no such choice, and nobody breaks off in a duel."""

import re

from valar import rules
from valar.models import Cast, CloseCharges, CloseFinal, Outcome, RollConsequence, Stake, SubmitRoll, Way

ON = True
CAREFUL_MALUS = 2
CAREFUL_REACH = 6  # missed by so much or less: broken off in time
ALL_IN_BONUS = 2
ALL_IN_HOURS = 3  # as if awake so much longer
CHARGE_BONUS = 2  # for every point of charge beyond what the magic needs
CHARGE_MOST = 3

ROLL_LINE = re.compile(r"(?:wurf|roll) (\d{1,2})(?: (careful|all_in))?(?: \+([1-9]))?")  # a roll as the session stores it


def line(action: SubmitRoll) -> str:
    """The roll as a line of the story's history; without a choice as it always was."""
    return (f"wurf {action.value}" + (f" {action.way}" if action.way != "plain" else "")
            + (f" +{action.charge}" if action.charge else ""))


def read(text: str) -> SubmitRoll | None:
    found = ROLL_LINE.fullmatch(" ".join(text.split()).casefold())
    if found is None or not 1 <= int(found[1]) <= 20:
        return None
    return SubmitRoll(value=int(found[1]), way=found[2] or "plain", charge=int(found[3] or 0))


def weighty(contest: bool, consequences: tuple[RollConsequence, ...], cast: Cast | None, held: int | None) -> bool:
    """Somebody rolls against the character, something can be lost, or magic is drawn raw or beyond what they hold (387)."""
    return (contest or any({"failure", "fumble"} & set(part.outcomes) for part in consequences if isinstance(part, Stake))
            or cast is not None and (cast.formula_id is None or held is not None and held < cast.cost))


def offered(heavy: bool, consequences: tuple[RollConsequence, ...], duel: bool) -> tuple[Way, ...]:
    """The ways this roll can be gone about; the page shows them, and the roll counts no other."""
    if not (ON and heavy) or _verdict(consequences):
        return ()
    # whoever breaks off in a duel has yielded, and an examination is not half sat (392)
    return ("plain", "all_in") if duel or _has(consequences, CloseFinal) else ("careful", "plain", "all_in")


def _verdict(consequences: tuple[RollConsequence, ...]) -> bool:
    """A verdict falls whatever the outcome: nobody breaks off a hearing."""
    return _has(consequences, CloseCharges)


def _has(consequences: tuple[RollConsequence, ...], kind: type) -> bool:
    return any(isinstance(effect, kind) for part in consequences if isinstance(part, Stake) for effect in part.effects)


def bonus(way: str, charge: int) -> int:
    return {"careful": -CAREFUL_MALUS, "all_in": ALL_IN_BONUS}.get(way, 0) + CHARGE_BONUS * charge


def outcome(die: int, total: int, dc: int, way: str) -> Outcome:
    found = rules.outcome(die, total, dc)
    won = found in ("success", "critical_success")
    if way == "all_in":
        return found if won else "fumble"
    if way == "careful":
        if won:
            return "success"
        return "near_miss" if die != 1 and total >= dc - CAREFUL_REACH else "failure"
    return found


def broken_off(way: str, found: Outcome | None) -> bool:
    """Gone about carefully and nearly missed: nothing is won and nothing is lost."""
    return way == "careful" and found == "near_miss"


def told(way: str, found: Outcome, charge: int) -> list[str]:
    """What the storyteller reads of it beside the roll; nothing for a roll gone about as said."""
    out = []
    if way == "careful":
        out.append("The character went about it carefully, slowly and ready to break off."
                   + (" It did not work, and they broke off in time: nothing is won and nothing is lost, but this chance is gone for now."
                      if broken_off(way, found) else ""))
    if way == "all_in":
        out.append("The character put everything they had into it."
                   + (" It went as wrong as it could." if found == "fumble" else ""))
    if charge:
        out.append("They put more charge into it than it needed.")
    return out
