# Feature plan: the full school year

Status: 2026-11-29. ValarRP stays a private game for one player (the author). Publishing, accounts, hosting for many
and cost control are out of scope. The aim now is **feature-complete first**; then the author plays and changes what
real play shows.

An outside review (written from an old Valar 1 handover) was weighed against the code; what holds for one player is
below. Reliability work done so far (decision 263): daily backups, an invariant checker, and a long-run harness that
found two bugs. The long-run harness is parked for now.

## Features, in build order

Each is kept small: the model proposes, the code decides, as before.

All ten are built (decisions 264 to 270, 2026-11-29); the author's playtest comes next.

| # | Feature | What the player gets |
|---|---|---|
| F1 | Day summaries and "previously" | At night the day is summed up in a few sentences; the model remembers weeks back, and a returning player reads what happened last |
| F2 | Appointments and promises | "Meet me at the library at eight": the code keeps it, shows it in the day plan, and a missed meeting is remembered |
| F3 | Standing: merits, demerits, detention | Points lost to teachers add up; enough demerits bring a detention as an appointment |
| F4 | Grades and exams | Rolls in class count toward a grade per subject; exam days in the calendar; a report at the end of term |
| F5 | Threads that react | When the character acts on what they found out, the thread takes their outcome; later events of it follow that outcome instead of the script |
| F6 | The castle talks about the character | What the character did that others saw (points, detention, a duel) becomes talk of the castle for a few days |
| F7 | Duels | A formal duel: up to three exchanges, each a contested roll with charge at stake |
| F8 | Terms, holidays, the end of the year | Terms and holidays in the calendar, the Circle Cup awarded at year's end, the second year begins |
| F9 | Outings | Places around the lake reachable on free days |
| F10 | Streaming | The narration appears while it is written |

## Not now

Multi-player hosting, accounts, cost control, moderation, a long-run campaign milestone, local models, a German
version, a complex economy.
