from typing import get_args

import pytest

from valar import rules
from valar.models import AttemptDuration, DifficultyId, RouteKind


@pytest.mark.parametrize(
    "value, modifier", [(1, -5), (8, -1), (9, -1), (10, 0), (11, 0), (12, 1), (14, 2), (15, 2), (20, 5)]
)
def test_attribute_modifier_rounds_down(value, modifier):  # MECH-08
    assert rules.attribute_modifier(value) == modifier


@pytest.mark.parametrize("value, bonus", [(0, 0), (9, 0), (10, 1), (18, 1), (20, 2), (30, 3), (100, 10)])
def test_skill_bonus_rounds_down(value, bonus):  # MECH-02
    assert rules.skill_bonus(value) == bonus


def test_check_bonus_uses_the_better_lead_attribute():  # MECH-09
    # Bladed weapons: STR / DEX. Example from RULES.md: skill 30 (+3) and attribute 14 (+2) = +5.
    assert rules.check_bonus("SKILL-101", 30, {"STR": 14, "GES": 8}) == 5
    assert rules.check_bonus("SKILL-101", 30, {"STR": 8, "GES": 14}) == 5
    assert rules.check_bonus("SKILL-101", 30, {"STR": 8, "GES": 8}) == 2  # both -1, the higher counts
    assert rules.check_bonus("SKILL-102", 0, {"STR": 8, "GES": 18}) == -1  # heavy weapons: STR only


def test_skills_use_known_attributes_and_skip_the_gift_skill():
    assert len(rules.SKILLS) == 30
    for skill in rules.SKILLS.values():
        assert skill.attributes and set(skill.attributes) <= set(rules.ATTRIBUTES)
    assert "SKILL-501" not in rules.SKILLS


@pytest.mark.parametrize(
    "difficulty, dc, ticks",
    [
        ("DIFF-01", 8, 10),
        ("DIFF-02", 10, 20),
        ("DIFF-03", 12, 30),
        ("DIFF-04", 14, 40),
        ("DIFF-05", 16, 50),
        ("DIFF-06", 20, 70),
        ("DIFF-07", 24, 90),
    ],
)
def test_difficulty_table_matches_the_rules(difficulty, dc, ticks):
    """Decision 400: the harder a check, the more it teaches."""
    assert (rules.DIFFICULTIES[difficulty].dc, rules.DIFFICULTIES[difficulty].ticks) == (dc, ticks)


def test_difficulty_table_covers_exactly_the_model_literal():
    assert set(rules.DIFFICULTIES) == set(get_args(DifficultyId))


@pytest.mark.parametrize("bonus, ticks", [(0, 30), (6, 30), (7, 0), (8, 0)])
def test_no_ticks_when_at_most_a_5_was_needed(bonus, ticks):
    # DIFF-03 has DC 12: with bonus 7 a 5 is enough (routine), with bonus 6 it takes a 6.
    assert rules.ticks_on_success("DIFF-03", bonus) == ticks


@pytest.mark.parametrize(
    "die, total, dc, expected",
    [
        (20, 5, 12, "critical_success"),  # a natural 20 comes first, with a small sum too
        (1, 30, 12, "fumble"),  # a natural 1 comes first, with a large sum too
        (7, 12, 12, "success"),
        (15, 25, 12, "success"),
        (6, 11, 12, "near_miss"),
        (5, 10, 12, "near_miss"),
        (4, 9, 12, "failure"),
        (2, 3, 12, "failure"),
    ],
)
def test_outcome(die, total, dc, expected):
    assert rules.outcome(die, total, dc) == expected


@pytest.mark.parametrize(
    "target, cost",
    [(1, 30), (2, 32), (11, 50), (21, 70), (41, 110), (61, 150), (81, 190), (100, 228)],
)
def test_the_better_a_skill_the_more_the_next_point_needs(target, cost):  # decision 400
    assert rules.ticks_per_point(target) == cost


@pytest.mark.parametrize("target", [0, -1, 101])
def test_ticks_per_point_refuses_values_outside_the_scale(target):
    with pytest.raises(ValueError):
        rules.ticks_per_point(target)


def test_the_way_to_mastery_stays_as_long_as_it_was():
    """About as many successes as before decision 400 at the difficulty that fits the skill: some 320 from 0 to 100."""
    checks = 0.0
    for value in range(100):
        tier = rules.practice_difficulty(2 + rules.skill_bonus(value))
        checks += rules.ticks_per_point(value + 1) / rules.DIFFICULTIES[tier].ticks
    assert 280 < checks < 420


@pytest.mark.parametrize("outcome, much, xp", [
    ("success", "step", 50), ("critical_success", "step", 50), ("near_miss", "step", 25), ("failure", "step", 25), ("fumble", "step", 25),
    ("success", "leap", 100), ("failure", "leap", 50), ("success", "none", 0),
])
def test_what_a_check_teaches(outcome, much, xp):  # decision 400
    assert rules.xp_for(50, outcome, much) == xp


@pytest.mark.parametrize("bonus, dc", [(-5, 8), (2, 8), (3, 10), (5, 12), (9, 16), (12, 20), (18, 24), (30, 24)])
def test_an_exercise_is_as_hard_as_it_has_to_be(bonus, dc):
    assert rules.DIFFICULTIES[rules.practice_difficulty(bonus)].dc == dc


@pytest.mark.parametrize("dc, bonus, number", [(12, 5, 7), (12, 0, 12), (8, 10, 2), (24, 2, 20), (12, -3, 15)])
def test_the_number_to_roll(dc, bonus, number):
    assert rules.needed(dc, bonus) == number


@pytest.mark.parametrize(
    "start, gained, expected",
    [
        ((0, 0), 20, (0, 20, 0)),  # no point yet
        ((0, 20), 10, (1, 0, 1)),  # exactly 30
        ((19, 0), 70, (20, 2, 1)),  # 68 for the 20th point, the rest stays
        ((0, 0), 80, (2, 18, 2)),  # two raises at once: 30 + 32
        ((99, 200), 90, (100, 0, 1)),  # skill 100 reached, the rest is lost
        ((100, 0), 90, (100, 0, 0)),  # at the end of the scale
        ((10, 10), 0, (10, 10, 0)),
    ],
)
def test_add_ticks(start, gained, expected):
    assert rules.add_ticks(*start, gained) == expected


@pytest.mark.parametrize("ups, level", [(0, 1), (9, 1), (10, 2), (19, 2), (20, 3), (100, 11)])
def test_level_from_skill_ups(ups, level):
    assert rules.level(ups) == level


# --- time and scene ---


def test_attempt_durations_are_fixed_by_the_code():  # decision 59
    assert rules.ATTEMPT_MINUTES == {"moment": 5, "hour": 60, "half_day": 360}
    assert set(rules.ATTEMPT_MINUTES) == set(get_args(AttemptDuration))


@pytest.mark.parametrize(
    "game_minutes, start, day, minute",
    [
        (0, 480, 1, 480),  # Spielbeginn 8:00
        (959, 480, 1, 1439),  # 23:59
        (960, 480, 2, 0),  # Mitternacht: Tag 2
        (960 + 1440, 480, 3, 0),
        (0, 0, 1, 0),  # Spielbeginn um Mitternacht
        (1439, 0, 1, 1439),
    ],
)
def test_clock_derives_day_and_time_from_game_minutes(game_minutes, start, day, minute):
    assert rules.clock(game_minutes, start) == (day, minute)


@pytest.mark.parametrize(
    "game_minutes, start, midnight",
    [
        (0, 480, -480),  # before the first midnight: the one before the game began
        (959, 480, -480),
        (960, 480, 960),  # exactly midnight counts already
        (2000, 480, 960),
        (2400, 480, 2400),
        (0, 0, 0),
    ],
)
def test_last_midnight(game_minutes, start, midnight):
    assert rules.last_midnight(game_minutes, start) == midnight


@pytest.mark.parametrize(
    "arrived_at, game_minutes, scene",
    [
        (0, 0, 0),
        (0, 959, 0),  # the same scene until just before midnight
        (0, 960, 960),  # midnight begins a new one
        (100, 500, 100),  # arriving begins a new one
        (1000, 1100, 1000),  # arrival after midnight: the arrival counts
        (900, 1100, 960),  # arrival before midnight: the midnight counts
        (960, 960, 960),  # both at once: one scene
    ],
)
def test_scene_starts_at_the_later_of_arrival_and_midnight(arrived_at, game_minutes, scene):
    assert rules.scene_start(arrived_at, game_minutes, 480) == scene


def test_the_same_skill_again_in_a_scene_teaches_half():  # decisions 58 and 400
    assert rules.ticks_on_success("DIFF-04", 0) == 40
    assert rules.ticks_on_success("DIFF-04", 0, ticked_this_scene=True) == 20
    assert rules.ticks_on_success("DIFF-01", 5, ticked_this_scene=False) == 0  # Routine bleibt Routine


# --- Raum ---


@pytest.mark.parametrize(
    "points, length",
    [([(0, 0), (3, 4)], 5), ([(0, 0), (3, 4), (3, 10)], 11), ([(0, 0), (1, 1)], 1), ([(5, 5), (5, 5)], 0)],
)
def test_path_length_rounds_the_sum_to_meters(points, length):
    assert rules.path_length(points) == length


@pytest.mark.parametrize(
    "length, kind, minutes",
    [
        (5000, "road", 60),
        (5001, "road", 61),  # a minute begun counts
        (4000, "path", 60),
        (2500, "rough", 60),
        (0, "road", 1),  # one minute at least
        (10, "rough", 1),
    ],
)
def test_travel_minutes_round_up(length, kind, minutes):
    assert rules.travel_minutes(length, kind) == minutes


def test_every_route_kind_has_a_pace():
    assert set(rules.TRAVEL_METERS_PER_HOUR) == set(get_args(RouteKind))


@pytest.mark.parametrize(
    "target, direction",
    [
        ((0, 10), "N"), ((10, 10), "NE"), ((10, 0), "E"), ((10, -10), "SE"),
        ((0, -10), "S"), ((-10, -10), "SW"), ((-10, 0), "W"), ((-10, 10), "NW"),
        ((3, 10), "N"), ((5, 10), "NE"),  # 16.7° and 26.6°: the border is at 22.5°
        ((0, 0), None),
    ],
)
def test_compass_uses_eight_directions(target, direction):
    assert rules.compass((0, 0), target) == direction


# --- Zufall, Untersuchen, Sammeln (Schritt 1e) ---


def test_turn_rng_is_fixed_by_seed_and_revision():
    first = [rules.turn_rng(7, 3).randint(1, 100) for _ in range(3)]
    assert first == [rules.turn_rng(7, 3).randint(1, 100) for _ in range(3)]
    assert rules.turn_rng(7, 3).random() != rules.turn_rng(7, 4).random()
    assert rules.turn_rng(7, 3).random() != rules.turn_rng(8, 3).random()


@pytest.mark.parametrize("bonus, dc, seen", [(0, 10, True), (0, 11, False), (4, 14, True), (-1, 10, False)])
def test_passive_knowledge_is_ten_plus_bonus(bonus, dc, seen):
    assert rules.passive_known(bonus, dc) is seen


def test_gathering_gets_harder_and_smaller_with_rarity():
    order = ["common", "uncommon", "rare", "very_rare"]
    dcs = [rules.DIFFICULTIES[rules.GATHER[f][0]].dc for f in order]
    most = [rules.GATHER[f][1] for f in order]
    assert dcs == sorted(dcs) and most == sorted(most, reverse=True) and min(most) >= 1


# --- Charaktererschaffung (CHAR) ---


def test_attribute_points_spent_counts_above_eight():
    assert rules.attribute_points_spent({"STR": 8, "GES": 15, "KON": 9}) == 8


def test_start_skills_main_thirty_side_fifteen():
    assert rules.start_skills(("A", "B"), ("C",)) == {"A": 30, "B": 30, "C": 15}


def test_attribute_names_and_ids_match_the_table():
    from typing import get_args

    from valar.models import AttributeId

    assert tuple(rules.ATTRIBUTE_NAMES) == rules.ATTRIBUTES == get_args(AttributeId)
    assert not set(rules.LOCKED_SKILLS) & set(rules.SKILLS)
