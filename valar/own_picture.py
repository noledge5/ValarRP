"""The author's own picture for a character (decision 401), in DATEN/bilder/eigene. The page's script cuts it square and sends a
JPEG; whatever arrives here is taken apart, kept only when it is one, and stored without anything a camera writes beside the
picture (place, time, device). The picture stays on the author's own server and goes to no model."""

import re
from pathlib import Path

FOLDER = "eigene"
MAX_BYTES = 1_500_000
SMALLEST, LARGEST = 64, 1024  # pixels a side
_KEY = re.compile(r"[a-z0-9_\-]{1,60}")
_FRAMES = (0xC0, 0xC1, 0xC2)  # baseline, extended, progressive
_KEPT = (0xDB, 0xC4, 0xDD, 0xE0, 0xEE, *_FRAMES)  # tables, restart interval, JFIF and colour notes; not EXIF and the like


class NoPicture(ValueError):
    pass


def path(folder: Path, player_id: str) -> Path | None:
    return folder / FOLDER / f"{player_id}.jpg" if _KEY.fullmatch(player_id) else None


def cleaned(data: bytes) -> bytes:
    """The JPEG without its notes; NoPicture for anything else."""
    if len(data) > MAX_BYTES or not data.startswith(b"\xff\xd8\xff"):
        raise NoPicture("no JPEG")
    out, at, size = bytearray(b"\xff\xd8"), 2, None
    while True:
        while data[at:at + 2] == b"\xff\xff":  # fill bytes
            at += 1
        if len(data) < at + 4 or data[at] != 0xFF:
            raise NoPicture("broken")
        kind, length = data[at + 1], int.from_bytes(data[at + 2:at + 4], "big")
        if length < 2 or len(data) < at + 2 + length:
            raise NoPicture("broken")
        if kind == 0xDA:  # from here on the picture itself
            break
        if kind in _FRAMES:
            if length < 8:
                raise NoPicture("broken")
            size = int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
        elif 0xC0 <= kind <= 0xCF and kind != 0xC4:
            raise NoPicture("a kind of JPEG no browser shows")
        if kind in _KEPT:
            out += data[at:at + 2 + length]
        at += 2 + length
    end = data.rfind(b"\xff\xd9")
    if size is None or not all(SMALLEST <= side <= LARGEST for side in size) or end < at:
        raise NoPicture("no size, too small, too large or cut off")
    return bytes(out + data[at:end + 2])


def keep(folder: Path, player_id: str, data: bytes) -> Path:
    target = path(folder, player_id)
    if target is None:
        raise NoPicture("no such character")
    picture = cleaned(data)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    part.write_bytes(picture)
    part.replace(target)
    return target


def drop(folder: Path, player_id: str) -> None:
    if (target := path(folder, player_id)) is not None:
        target.unlink(missing_ok=True)
