"""Player-facing strings of the code that the engine room can change (decisions 242, 301 and 359)."""

TEXTS: dict[str, str] = {
    "not_happened": "Did not happen: {what}",
    "too_much": "Too much at once, did not happen: {what}",
    "trimmed_gift": "Trimmed: {who} gives only {got} instead of {asked}",
    "more": "… and {count} more",
    "not_here": "“{who}” is not here",
    "not_here_gives": "“{who}” is not here and gives nothing",
    "wants_all": "{who} wants all of it at once, {amount}; the money stays in your purse",
    "not_here_paid": "“{who}” is not here; the money stays in your purse",
    "found_not_won": "“{item}” into the pack (found things come into the pack only as the win of a roll)",
    "does_not_grow": "{item} (it does not grow around here now)",
    "failed_gives": "{who} gives nothing, the attempt failed",
    "no_place": "go to “{to}” (there is no such place)",
    "way_took": "{place} is {far} away: {way} it took {took}, not what the story said",
    "not_in_pack": "hand over “{item}” (not in the pack)",
    "no_circle": "join “{name}” (there is no such Circle)",
    "unknown_change": "unknown change",
    "no_realm": "something changes in “{realm}” (there is no such realm)",
    "failed_decree": "“{what}” is decreed (the attempt failed)",
    "gone_needs_failure": "“{who}” dies or vanishes (only as the price of a failed roll)",
    "found_needs_win": "“{who}” is found again (only as the win of a roll)",
    "as_told": "as told",
    "announce": "The roll:",
    "announce_end": "Now the die decides.",
    "chronicle_talk": "Day {day}, {time}: “{text}”",
    "no_check": "No roll: {why}",
    "no_skill": "there is no skill “{skill}”",
    "roll_first": "A roll is open: roll your d20 first.",
    "wait_busy": "skipping ahead ({what} is going on here)",
    "wait_overnight": "waiting until tomorrow's {what} (that is sleep)",
    "no_day_sleep": "a night's sleep in the middle of the day",
    "no_formula": "learn “{name}” (there is no such formula)",
    "no_appointment_place": "an appointment at “{place}” (there is no such place)",
    "no_appointment_day": "an appointment on “{day}” (name today, tomorrow, a weekday or day N)",
    "wait_past": "waiting until {at} (that time has passed today)",
}


def t(key: str, **values) -> str:
    return TEXTS[key].format(**values)
