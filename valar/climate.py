"""Season, climate and weather by region (decision 362).

The day's d20 stays as it was: from seed and day, fixed for every day (decision 109). What it means depends on where the
character is: every region page of the wiki may have a climate, for each season a line of what the land is like and a
weather table. A region without one takes that of the region above it, and at last the setting's own table.
"""

from valar import rules, schedule
from valar.content import Content
from valar.wiki import SEASONS, SeasonDef, Wiki


def season(content: Content, day: int) -> str:
    """The season of a game day: the school year begins with autumn and has four of equal length."""
    return SEASONS[_quarter(content, day)[0]]


def season_name(content: Content, day: int) -> str:
    """"early autumn", "autumn", "late autumn"."""
    quarter, share = _quarter(content, day)
    return ("early " if share < 1 / 3 else "late " if share >= 2 / 3 else "") + SEASONS[quarter]


def _quarter(content: Content, day: int) -> tuple[int, float]:
    if content.year is None:
        return 0, 0.5  # the setting's table is one of autumn (decision 101)
    at = (schedule.year_of(content, day)[1] - 1) * len(SEASONS) / content.year.days
    return min(len(SEASONS) - 1, int(at)), at % 1


def here(content: Content, wiki: Wiki, location_id: str, day: int) -> SeasonDef | None:
    """What this season is like where the character is, or None where no region says it."""
    if location_id not in content.locations:
        return None
    now = season(content, day)
    try:
        regions = wiki.surroundings(content, location_id).regions
    except KeyError:  # a content whose places another wiki describes: no climate is known
        return None
    return next((page.game.climate[now] for page in regions if now in page.game.climate), None)


def weather(content: Content, wiki: Wiki, location_id: str, seed: int, day: int) -> rules.Weather:
    """The day's weather where the character is. The first day is calm: the first row of the table."""
    found = here(content, wiki, location_id, day)
    if found is None or not found.weather:
        return rules.weather_of_day(seed, day)
    roll = 1 if day <= 1 else rules.weather_roll(seed, day)
    row = next(w for w in found.weather if roll <= w.up_to)
    return rules.Weather(row.name, row.perception, row.checks, row.travel)
