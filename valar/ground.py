"""The ground of Valar at any point (decision 384): how high it lies, whether it is water, which land, region and realm.

The continent's data (continent.json) knows cells of five kilometres; the college and the lake are written down in
metres (plan.yaml). Between them this works out one unbroken ground: coasts wind, hills rise, borders run crooked, and
the same point always gives the same answer. The page draws the map with the same reckoning in static/gelaende.js; a test
holds the two together, so what the map shows is what the game knows. Whoever changes one changes the other.
"""

import math
import re

SEA, LAKE = ".", "~"
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"  # heights in steps of 100 m
WARP = ((16500, 3400), (6100, 1600), (2300, 580), (760, 160))  # borders and coasts: wave length and swing in metres
WAVES = (26000, 12500, 6100, 2950, 1430, 690, 335, 160, 78)  # hills on hills
HOME_WARP = ((660, 78), (240, 30), (90, 11))  # the shore of the college's lake and the edges of its woods
ROCK_WARP = ((44, 9), (17, 3.5), (7, 1.4))  # the cliff under the castle
STILL = (900, 4300)  # metres round a place: within the first nothing winds, beyond the second everything does
PIN = 5200  # metres: so far round a town by the water the shore keeps off
_MASK = 0xFFFFFFFF
_D = 0.7071067811865476
_DIRS = ((1.0, 0.0), (_D, _D), (0.0, 1.0), (-_D, _D), (-1.0, 0.0), (-_D, -_D), (0.0, -1.0), (_D, -_D))


def spread(row: str) -> str:
    return "".join(letter * int(count or 1) for count, letter in re.findall(r"(\d*)(\D)", row))


def _corner(ix: int, iy: int, seed: int, fx: float, fy: float) -> float:
    h = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & _MASK
    h = ((h ^ (h >> 13)) * 1274126177) & _MASK
    dx, dy = _DIRS[(h ^ (h >> 16)) & 7]
    return dx * fx + dy * fy


def noise(x: float, y: float, wave: float, seed: int) -> float:
    """Smooth chance, about -1 to 1, the same for the same point."""
    x, y = x / wave, y / wave
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    u, v = fx * fx * fx * (fx * (fx * 6 - 15) + 10), fy * fy * fy * (fy * (fy * 6 - 15) + 10)
    a, b = _corner(ix, iy, seed, fx, fy), _corner(ix + 1, iy, seed, fx - 1, fy)
    c, d = _corner(ix, iy + 1, seed, fx, fy - 1), _corner(ix + 1, iy + 1, seed, fx - 1, fy - 1)
    low = a + (b - a) * u
    return (low + (c + (d - c) * u - low) * v) * 1.5


def step(low: float, high: float, value: float) -> float:
    t = min(1.0, max(0.0, (value - low) / (high - low)))
    return t * t * (3 - 2 * t)


def inside(line: list, x: float, y: float) -> float:
    """Metres to the edge of a closed line; more than 0 within it."""
    best, odd = math.inf, False
    ax, ay = line[-1]
    for bx, by in line:
        ex, ey, px, py = bx - ax, by - ay, x - ax, y - ay
        t = min(1.0, max(0.0, (px * ex + py * ey) / (ex * ex + ey * ey)))
        qx, qy = px - ex * t, py - ey * t
        best = min(best, qx * qx + qy * qy)
        if (ay > y) != (by > y) and x < ax + (y - ay) * ex / ey:
            odd = not odd
        ax, ay = bx, by
    return math.sqrt(best) if odd else -math.sqrt(best)


class Ground:
    def __init__(self, data: dict, home: dict | None, dry: list[tuple[int, int]]) -> None:
        """`dry`: the places. They lie on land whatever the coast does, and in the land and realm their cell says."""
        self.size = data["cell_km"] * 1000
        self.west, self.south = data["west"] * 1000, data["south"] * 1000
        self.cols, self.rows = data["cols"], data["rows"]
        self.home = home
        self.names = {name: data[f"{name}s"] for name in ("land", "region", "realm")}
        self.letter = {key: letter for letter, key in self.names["land"].items()}
        self.maps = {name: "".join(spread(row) for row in data[name]) for name in ("land", "region", "realm")}
        self.high = self._heights("".join(spread(row) for row in data["height"]))
        self.pins: list[tuple[int, int, float]] = []
        self._near: dict[int, list[tuple[int, int, float]]] = {}
        self.still = sorted(set(dry))
        self._calm: dict[int, list[tuple[int, int]]] = {}
        for point in self.still:
            for cell in self._about(*point, STILL[1]):
                self._calm.setdefault(cell, []).append(point)
        for x, y in self.still:
            share = self._share(*self._warped(x, y))
            if share < 0.72:
                self._pin(x, y, round(0.72 - share, 3))

    def _heights(self, letters: str) -> list[int]:
        """Hundreds of metres in every cell; a lake lies as high as the lowest land beside it."""
        high = [LETTERS.index(letter) if letter in LETTERS else 0 for letter in letters]
        land = self.maps["land"]
        todo = [i for i, letter in enumerate(land) if letter == LAKE]
        while todo:
            found = {}
            for i in todo:
                beside = [high[j] for j in (i - 1, i + 1, i - self.cols, i + self.cols) if land[j] not in (SEA, LAKE) or high[j] > 0]
                if beside:
                    found[i] = min(beside)
            if not found:
                break
            for i, value in found.items():
                high[i] = value
            todo = [i for i in todo if i not in found and high[i] == 0]
        return high

    def _pin(self, x: int, y: int, strength: float) -> None:
        self.pins.append((x, y, strength))
        for cell in self._about(x, y, PIN):
            self._near.setdefault(cell, []).append((x, y, strength))

    def _about(self, x: int, y: int, far: int) -> list[int]:
        """The cells that a square of so many metres round a point touches."""
        return [row * self.cols + col for col in range(int((x - far - self.west) // self.size), int((x + far - self.west) // self.size) + 1)
                for row in range(int((y - far - self.south) // self.size), int((y + far - self.south) // self.size) + 1)]

    def _number(self, x: float, y: float) -> int:
        return int((y - self.south) // self.size) * self.cols + int((x - self.west) // self.size)

    def _warped(self, x: float, y: float) -> tuple[float, float]:
        wx = wy = 0.0
        loose = 1.0
        for sx, sy in self._calm.get(self._number(x, y), ()):
            loose = min(loose, step(*STILL, math.sqrt((x - sx) ** 2 + (y - sy) ** 2)))
        for seed, (wave, swing) in enumerate(WARP) if loose > 0 else ():
            wx += noise(x, y, wave, 11 + seed) * swing
            wy += noise(x, y, wave, 31 + seed) * swing
        return x + wx * loose, y + wy * loose

    def _corners(self, x: float, y: float) -> tuple[int, int, float, float]:
        u, v = (x - self.west) / self.size - 0.5, (y - self.south) / self.size - 0.5
        col, row = math.floor(u), math.floor(v)
        return col, row, u - col, v - row

    def _cell(self, col: int, row: int) -> int:
        return min(self.rows - 1, max(0, row)) * self.cols + min(self.cols - 1, max(0, col))

    def _share(self, x: float, y: float) -> float:
        """How much of the ground about a point is land, 0 to 1; half is the shore."""
        col, row, fu, fv = self._corners(x, y)
        land = self.maps["land"]
        dry = [0.0 if land[self._cell(col + a, row + b)] in (SEA, LAKE) else 1.0 for b in (0, 1) for a in (0, 1)]
        return (dry[0] * (1 - fu) + dry[1] * fu) * (1 - fv) + (dry[2] * (1 - fu) + dry[3] * fu) * fv

    def _pinned(self, x: float, y: float) -> float:
        more = 0.0
        for px, py, strength in self._near.get(self._number(x, y), ()):
            near = 1 - ((x - px) ** 2 + (y - py) ** 2) / (PIN * PIN)
            if near > 0:
                more = max(more, strength * near * near)
        return more

    def _height(self, x: float, y: float) -> float:
        """Metres in the wide, without the hills upon it: a smooth surface through the cells."""
        col, row, u, v = self._corners(x, y)
        us = ((1 - u) ** 3 / 6, (3 * u * u * u - 6 * u * u + 4) / 6, (-3 * u * u * u + 3 * u * u + 3 * u + 1) / 6, u * u * u / 6)
        vs = ((1 - v) ** 3 / 6, (3 * v * v * v - 6 * v * v + 4) / 6, (-3 * v * v * v + 3 * v * v + 3 * v + 1) / 6, v * v * v / 6)
        return 100 * sum(vs[b] * us[a] * self.high[self._cell(col - 1 + a, row - 1 + b)] for b in range(4) for a in range(4))

    def _at_home(self, x: float, y: float) -> tuple[float, float]:
        """(how much the ground is the written one of the college, 0 to 1; metres from the lake's shore, below 0 in it)."""
        if self.home is None:
            return 0.0, math.inf
        cx, cy = self.home["centre"]
        near, end = self.home["reach"]
        far = math.sqrt((x - cx) ** 2 + (y - cy) ** 2)
        return (0.0, math.inf) if far >= end else (1 - step(near, end, far), -inside(self.home["lake"], *self._bent(x, y)))

    def _bent(self, x: float, y: float) -> tuple[float, float]:
        """Where to look a point up among the written lines of the college's land, so that they wind; still round what stands there."""
        loose = 1.0
        for sx, sy, wide in self.home["still"]:
            loose = min(loose, step(wide, wide + 240, math.sqrt((x - sx) ** 2 + (y - sy) ** 2)))
        for number, (wave, swing) in enumerate(HOME_WARP) if loose > 0 else ():
            bx, by = noise(x, y, wave, 111 + number), noise(x, y, wave, 121 + number)
            x, y = x + bx * swing * loose, y + by * swing * loose
        return x, y

    def _home_height(self, x: float, y: float, shore: float) -> float:
        level = self.home["level"]
        if shore <= 0:
            return level
        h = level + 1.5 + 64 * (1 - math.exp(-shore / 900))
        for hx, hy, high, wide in self.home["hills"]:
            h += high * math.exp(-((x - hx) ** 2 + (y - hy) ** 2) / (wide * wide)) * step(0, 160, shore)
        rough = step(20, 420, shore)
        for number, wave in enumerate((620, 270, 118, 52)):
            h += noise(x, y, wave, 71 + number) * rough * wave * 0.022
        cx, cy = self.home["rock"]["edge"][0]
        if abs(x - cx) > 420 or abs(y - cy) > 420:
            return h
        rock = inside(self.home["rock"]["edge"], x, y)
        for number, (wave, swing) in enumerate(ROCK_WARP) if -40 < rock < 14 else ():
            rock += noise(x, y, wave, 131 + number) * swing
        return h + (level + self.home["rock"]["top"] - h) * (step(-17, -7, rock) * 0.62 + step(-6, 2, rock) * 0.38)

    def at(self, x: float, y: float) -> dict | None:
        """{"water": "" | "sea" | "lake" | "home", "height": metres above the sea, "land", "region", "realm": pages of the
        wiki, "" where there is none}; None off the map."""
        if not (self.west <= x < self.west + self.cols * self.size and self.south <= y < self.south + self.rows * self.size):
            return None
        qx, qy = self._warped(x, y)
        col, row, fu, fv = self._corners(qx, qy)
        weights = sorted(((1 - fu if a == 0 else fu) * (1 - fv if b == 0 else fv), -(b * 2 + a), self._cell(col + a, row + b)) for b in (0, 1) for a in (0, 1))[::-1]
        land = self.maps["land"]
        at_home, shore = self._at_home(x, y)
        share = self._share(qx, qy) + self._pinned(x, y)
        wet = shore < 0 if at_home > 0.5 else share < 0.5
        cells = [cell for _, _, cell in weights if (land[cell] in (SEA, LAKE)) == wet] or [weights[0][2]]
        over = {name: self.names[name].get(next((self.maps[name][c] for _, _, c in weights if self.maps[name][c] in self.names[name]), ""), "") for name in ("region", "realm")}
        if wet:
            kind = "home" if at_home > 0.5 else "lake" if land[cells[0]] == LAKE else "sea"
            height = self.home["level"] if kind == "home" else 0 if kind == "sea" else round(self._height(qx, qy))
            return {"water": kind, "height": height, "land": "", "region": over["region"], "realm": over["realm"]}
        wide = self._height(qx, qy)
        height = 0.0
        if at_home < 1:
            height = max(1.0, (wide + self.hills(x, y, wide)) * step(0.5, 0.9, share) + 2)
        letter = land[cells[0]]
        if at_home > 0:
            height += (self._home_height(x, y, shore) - height) * at_home
            if at_home > 0.5:
                letter = self.letter["high-moor"]
                bx, by = self._bent(x, y)
                for name, line in self.home["lands"]:
                    if inside(line, bx, by) > 0:
                        letter = self.letter[name]
        return {"water": "", "height": round(height), "land": self.names["land"].get(letter, ""), "region": over["region"], "realm": over["realm"]}

    def hills(self, x: float, y: float, wide: float) -> float:
        """The hills upon the wide shape, in metres: rolling below, with ridges among the mountains."""
        steep = step(600, 1500, wide)
        swing = 14 + wide * 0.17
        total, share = 0.0, 1.0
        for number, wave in enumerate(WAVES):
            n = noise(x, y, wave, 51 + number)
            total += share * (n * (1 - steep) + (0.55 - abs(n) * 1.7) * steep)
            share *= 0.52
        return total * swing * (1 + steep * 0.9)
