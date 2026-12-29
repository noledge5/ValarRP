"""Grades, exams, terms and the school year (decision 266)."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, clock, conn, turn  # noqa: F401 (fixture)
from valar import invariants, queries, schedule
from valar.content import CONTENT
from valar.models import AttemptAction, JoinCircle, Move, PassTime, SubmitRoll


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def marks(conn):
    return [tuple(row) for row in conn.execute("SELECT subject, day, kind, score FROM mark ORDER BY mark_id")]


def test_the_year_has_terms_holidays_and_exam_days():
    assert [e.what for e in schedule.on_day(CONTENT, 80) if e.kind == "exam"]
    assert not [e for e in schedule.on_day(CONTENT, 90) if e.kind in ("class", "exam")]  # holidays
    assert schedule.year_of(CONTENT, 337) == (2, 1)
    assert "second-year" in schedule.calendar_lines(CONTENT, 337)[0]
    assert any(e.what.startswith("End-of-year feast") for e in schedule.on_day(CONTENT, 280))


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_a_class_attended_a_roll_in_class_and_a_class_missed(conn):
    turn(conn, "c", JoinCircle(circle_id="farsight"))
    turn(conn, "t1", PassTime(minutes=14 * 60 + 20))  # day 2 (Monday), 08:20
    turn(conn, "t2", Move(destination_id="formulae_room"))
    turn(conn, "t3", PassTime(minutes=15))
    assert ("Formulae", 2, "present", 0) in marks(conn)
    turn(conn, "r1", AttemptAction(skill_id="SKILL-101", difficulty="DIFF-04", duration="moment", reason="answer"))
    turn(conn, "r2", SubmitRoll(value=20))
    assert any(m[0] == "Formulae" and m[2] == "class" and m[3] >= 3 for m in marks(conn))
    turn(conn, "t4", PassTime(minutes=4 * 60))  # past History of the Realms (10:30–12:00)
    assert ("History of the Realms", 2, "absent", 0) in marks(conn)
    grades = {g.subject: g for g in status(conn).grades}
    assert grades["History of the Realms"].absent == 1 and grades["History of the Realms"].grade == "Poor"
    assert grades["Formulae"].grade in ("Good", "Excellent")
    assert invariants.check(conn, CAMPAIGN) == []


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_a_missed_exam_scores_nothing(conn):
    conn.execute("UPDATE campaign SET game_minutes = ?", ((80 - 1) * 1440 + 6 * 60 - 1080,))  # day 80, 06:00
    conn.commit()
    turn(conn, "t1", PassTime(minutes=15 * 60))
    exams = [m for m in marks(conn) if m[2] == "exam"]
    assert exams and all(m[3] == 0 for m in exams)
    assert all(g.grade == "Failing" and g.exam == "Failing" for g in status(conn).grades)


def test_a_new_year_awards_the_cup_and_starts_at_nothing(conn):
    turn(conn, "c", JoinCircle(circle_id="farsight"))
    conn.execute("INSERT OR REPLACE INTO circle_points (campaign_id, circle_id, points) VALUES (?, 'ironwind', 500)",
                 (CAMPAIGN,))
    conn.execute("UPDATE campaign SET game_minutes = ?", ((336 - 1) * 1440 + 22 * 60 - 1080,))  # day 336, 22:00
    conn.commit()
    turn(conn, "t1", PassTime(minutes=3 * 60))
    s = status(conn)
    assert s.cup_winners == [(1, "Ironwind")]
    assert max(points for _, points in s.cup) < 50
    assert "second-year" in s.calendar[0]
