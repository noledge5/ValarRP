"""Player-facing strings of the code in the game's language (decisions 242 and 254).

The setting's `language` picks the table; German stays for the old setting valar1 until it goes. A key missing in a
table falls back to English.
"""

from valar.setting import SETTING

TEXTS: dict[str, dict[str, str]] = {
    "English": {
        "not_happened": "Did not happen: {what}",
        "too_much": "Too much at once, did not happen: {what}",
        "trimmed_gift": "Trimmed: {who} gives only {got} instead of {asked}",
        "more": "… and {count} more",
        "not_here": "“{who}” is not here",
        "not_here_gives": "“{who}” is not here and gives nothing",
        "not_here_paid": "“{who}” is not here; the money stays in your purse",
        "found_not_won": "“{item}” into the pack (found things come into the pack only as the win of a roll)",
        "failed_gives": "{who} gives nothing, the attempt failed",
        "no_place": "go to “{to}” (there is no such place)",
        "not_in_pack": "hand over “{item}” (not in the pack)",
        "no_circle": "join “{name}” (there is no such Circle)",
        "unknown_change": "unknown change",
        "gone_needs_failure": "“{who}” dies or vanishes (only as the price of a failed roll)",
        "found_needs_win": "“{who}” is found again (only as the win of a roll)",
        "as_told": "as told",
        "announce": "You set out to:",
        "announce_end": "Now the die decides.",
        "chronicle_talk": "Day {day}, {time}: “{text}”",
        "no_skill": "there is no skill “{skill}”",
        "roll_first": "A roll is open: roll your d20 first.",
        "wait_busy": "skipping ahead ({what} is going on here)",
        "wait_overnight": "waiting until tomorrow's {what} (that is sleep)",
        "no_day_sleep": "a night's sleep in the middle of the day",
        "no_formula": "learn “{name}” (there is no such formula)",
        "no_appointment_place": "an appointment at “{place}” (there is no such place)",
        "no_appointment_day": "an appointment on “{day}” (name today, tomorrow, a weekday or day N)",
        "wait_past": "waiting until {at} (that time has passed today)",
    },
    "German": {
        "not_happened": "Nicht geschehen: {what}",
        "too_much": "Zu viel auf einmal, nicht geschehen: {what}",
        "trimmed_gift": "Gekürzt: {who} gibt nur {got} statt {asked}",
        "more": "… und {count} weitere",
        "not_here": "„{who}“ ist nicht hier",
        "not_here_gives": "„{who}“ ist nicht hier und gibt nichts",
        "not_here_paid": "„{who}“ ist nicht hier; das Geld bleibt in deinem Beutel",
        "found_not_won": "„{item}“ ins Gepäck (Gefundenes kommt nur als Gewinn einer Probe ins Gepäck)",
        "failed_gives": "{who} gibt nichts, der Versuch ist gescheitert",
        "no_place": "gehen nach „{to}“ (diesen Ort gibt es nicht)",
        "not_in_pack": "„{item}“ abgeben (nicht im Gepäck)",
        "no_circle": "„{name}“ beitreten (diesen Zirkel gibt es nicht)",
        "unknown_change": "unbekannte Änderung",
        "gone_needs_failure": "„{who}“ stirbt oder verschwindet (nur als Preis eines gescheiterten Wurfs)",
        "found_needs_win": "„{who}“ wird wiedergefunden (nur als Gewinn eines Wurfs)",
        "as_told": "laut Erzählung",
        "announce": "Du setzt an:",
        "announce_end": "Jetzt entscheidet der Wurf.",
        "chronicle_talk": "Tag {day}, {time}: „{text}“",
        "no_skill": "den Skill „{skill}“ gibt es nicht",
        "roll_first": "Eine Probe ist offen: erst würfeln.",
        "wait_busy": "vorspulen ({what} läuft hier gerade)",
        "wait_overnight": "warten bis morgen, {what} (das ist Schlaf)",
        "no_day_sleep": "Nachtschlaf mitten am Tag",
        "no_formula": "„{name}“ lernen (diese Formel gibt es nicht)",
        "wait_past": "warten bis {at} (die Zeit ist heute vorbei)",
        "no_appointment_place": "eine Verabredung in „{place}“ (diesen Ort gibt es nicht)",
        "no_appointment_day": "eine Verabredung am „{day}“ (nenne heute, morgen, einen Wochentag oder Tag N)",
    },
}


def t(key: str, language: str | None = None, **values) -> str:
    table = TEXTS.get(language or SETTING.rules.language, TEXTS["English"])
    return (table.get(key) or TEXTS["English"][key]).format(**values)
