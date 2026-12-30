"""What changed between two versions of a text, and those changes carried into a third one (decision 410): the built-in version moved on
while the author's own stood in its place."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

Change = tuple[list[str], list[str]]  # lines before, lines after
ALIKE = 0.4  # lines less alike than this are shown as one gone and one new, not word by word
LONG_RUN, EDGE = 26, 10  # so many unchanged words in a row are cut to the first and last few


def lines_of(text: str) -> list[str]:
    return [line.rstrip() for line in text.replace("\r\n", "\n").strip("\n").split("\n")]


def same(one: str, other: str) -> bool:
    return lines_of(one) == lines_of(other)


def _steps(before: list[str], after: list[str]) -> list[tuple[int, int, list[str]]]:
    """Each change as (from, to, what stands there now), in lines of `before`."""
    return [(i1, i2, after[j1:j2]) for tag, i1, i2, j1, j2 in SequenceMatcher(None, before, after).get_opcodes() if tag != "equal"]


def changes(before: str, after: str) -> list[Change]:
    old = lines_of(before)
    return [(old[i1:i2], new) for i1, i2, new in _steps(old, lines_of(after))]


def _meet(mine: tuple[int, int, list[str]], theirs: tuple[int, int, list[str]]) -> bool:
    """Whether two changes are about the same lines. Two additions at one place are not: both can stand there."""
    return mine[0] < theirs[1] and theirs[0] < mine[1]


def carry(base: str, own: str, new: str) -> tuple[str, list[Change]]:
    """What changed from `base` to `new`, put into `own`. Lines the author changed too stay as they are; those changes come back beside
    the text, to be seen."""
    lines = lines_of(base)
    mine = _steps(lines, lines_of(own))
    put: list[tuple[int, int, list[str]]] = []
    left: list[Change] = []
    for step in _steps(lines, lines_of(new)):
        if step in mine:
            continue  # the author's has it already
        if any(_meet(one, step) for one in mine):
            left.append((lines[step[0]:step[1]], step[2]))
        else:
            put.append(step)
    if not put:
        return own, left
    # from the end to the start, so the line numbers hold; at one place the author's addition stands before the new one
    for start, end, _, now in sorted([(a, b, 0, now) for a, b, now in mine] + [(a, b, 1, now) for a, b, now in put], reverse=True):
        lines[start:end] = now
    return "\n".join(lines) + ("\n" if own.endswith("\n") else ""), left


def marked(change: Change) -> list[tuple[str, str]]:
    """A change word by word, for the eye: pieces of ("same" | "gone" | "new" | "cut", text)."""
    old, new = ("\n".join(lines) for lines in change)
    before, after = (re.findall(r"\S+\s*", text) for text in (old, new))
    match = SequenceMatcher(None, before, after, autojunk=False)
    if not before or not after or match.ratio() < ALIKE:
        return [piece for piece in (("gone", old), ("new", new)) if piece[1].strip()]
    steps = match.get_opcodes()
    pieces: list[list[str]] = []

    def add(kind: str, words: list[str]) -> None:
        if words:
            pieces.append([kind, "".join(words)])

    gone: list[str] = []
    fresh: list[str] = []
    for n, (tag, i1, i2, j1, j2) in enumerate(steps):
        inside = 0 < n < len(steps) - 1
        if tag != "equal" or (inside and i2 - i1 <= 2):  # a word or two between two changes reads better as part of them
            gone += before[i1:i2]
            fresh += after[j1:j2]
            continue
        add("gone", gone)
        add("new", fresh)
        gone, fresh = [], []
        words = after[j1:j2]
        if len(words) > LONG_RUN:
            add("same", words[:EDGE] if n else [])
            add("cut", ["… "])
            add("same", words[-EDGE:] if n < len(steps) - 1 else [])
        else:
            add("same", words)
    add("gone", gone)
    add("new", fresh)
    return [(kind, text) for kind, text in pieces]
