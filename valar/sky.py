"""The sky over the character, for the page (decision 408): what falls from it, how the light stands, and whether there is a
roof. Read from the game's own weather and clock; it only draws, and nothing in the game follows from it."""

import re

from valar import climate, schedule

STILL = re.compile(r"windless|\b(?:without|no)\b[^,]*\bwind\b|clear after rain", re.IGNORECASE)
# the first that fits: dust is no rain however it storms, dry lightning brings none, and a snowstorm no thunder
KINDS = tuple((kind, re.compile(words, re.IGNORECASE)) for kind, words in (
    ("dust", r"(?:sand|dust|ash)\s?storm|full of (?:ash|dust)|dust (?:blowing|haze)|haze of fine dust|dust and haze"),
    ("snow", r"snow\s?storm|blizzard|white storm|snow above"),
    ("lightning", r"dry (?:storm|lightning)|thunder (?:far|on)|first thunder"),
    ("storm", r"storm|thunder|lightning|unwetter|\bhail\b"),
    ("sleet", r"sleet|schneeregen"),
    ("snow", r"snow"),
    ("rain", r"rain|drizzl|shower|regen"),
    ("fog", r"fog|\bmist|haze|nebel"),
    ("wind", r"wind|gale|gust|squall|breez"),
))
SUN = {"autumn": (7, 18), "winter": (8, 16), "spring": (6, 19), "summer": (5, 21)}  # up and down, by the season of the year


def kind(weather: str) -> str:
    """"Steady rain lashing the towers": rain. What names nothing that falls or blows is clear."""
    return "clear" if STILL.search(weather) else next((name for name, words in KINDS if words.search(weather)), "clear")


def light(minute: int, season: str) -> str:
    """How the light stands at a minute of the day: an hour of dusk on either side of the sun."""
    up, down = (60 * hour for hour in SUN.get(season, SUN["autumn"]))
    if up <= minute < up + 60:
        return "dawn"
    if down - 60 <= minute < down + 30:
        return "dusk"
    return "day" if up + 60 <= minute < down - 60 else "night"


def attrs(content, location_id: str, weather: str, day: int, time: str) -> str:
    """The attributes for a picture of the place as it is now."""
    place = content.locations.get(location_id)
    roof = " data-dach" if place is not None and place.indoors else ""
    return f' data-himmel="{kind(weather)}" data-licht-steht="{light(schedule.minute_of(time), climate.season(content, day))}"{roof}'


def of_status(content, status) -> str:
    return attrs(content, status.location_id, status.condition.weather, status.clock.day, status.clock.time)
