"""Works out the continent Valar once (decision 369): coast, heights, rain, rivers, lands, regions, realms, towns, roads.

    python tools/make_continent.py [--map FILE.png]

Writes valar/settings/academy/continent.json. The result is data like any other and is kept in the repository: every game
has the same continent. Run it again only when the shape of the world is meant to change; towns then lie elsewhere, and
places the games already know keep the name and point they had (places.py).

Everything is in kilometres east (x) and north (y) of the ferry landing at Kesselhaven; the grid has cells of 5 km. What
the author wrote is fixed: the places of content.yaml, the seats of the realms (wiki, valar.realm) and their regions.
"""

import heapq
import json
import math
import os
import random
import sys
from pathlib import Path

os.environ["VALAR_SETTING"] = "academy"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from valar import wiki  # noqa: E402
from valar.content import CONTENT  # noqa: E402

OUT = ROOT / "valar/settings/academy/continent.json"
SEED = 1187
CELL, WEST, SOUTH, COLS, ROWS = 5, -310, -930, 260, 372
SEA, LAKE = ".", "~"
LANDS = {  # the letter of a cell: the page of the wiki that describes the land
    "m": "mountains", "h": "high-moor", "c": "cold-barrens", "n": "north-forest", "b": "bog", "f": "old-forest",
    "F": "farmland", "g": "grass-steppe", "t": "thorn-scrub", "d": "sand-desert", "G": "glass-heath", "r": "rainforest",
    "e": "river-delta", "s": "sea-coast", "l": "lake-and-shore"}

COAST = [(-236, -45), (-226, 0), (-190, 40), (-214, 100), (-222, 170), (-190, 215), (-156, 262), (-196, 320), (-214, 385), (-150, 410), (-119, 470),
         (-190, 540), (-160, 600), (-70, 640), (-110, 720), (-40, 800), (60, 780), (90, 838), (210, 870), (290, 820), (330, 740), (365, 760),
         (390, 850), (520, 868), (610, 800), (640, 720), (690, 790), (790, 812), (880, 740), (905, 640), (830, 570), (815, 500), (905, 440),
         (912, 350), (850, 290), (872, 184), (915, 110), (850, 40), (838, -50), (905, -110), (925, -210), (870, -290), (905, -390),
         (860, -500), (740, -505), (690, -560), (735, -650), (700, -760), (610, -850), (500, -862), (450, -800), (380, -790), (330, -850),
         (240, -830), (205, -740), (130, -690), (110, -620), (20, -610), (-60, -575), (-85, -520), (-170, -500), (-215, -410), (-165, -330),
         (-150, -270), (-215, -225), (-205, -140), (-232, -95)]
ISLANDS = [(75, -800, 24), (128, -838, 12), (22, -772, 10), (150, -776, 8), (-20, -826, 9), (-205, 520, 13), (-190, 455, 8),
           (-215, 600, 10), (-178, 690, 14), (-249, -39, 6), (935, 20, 9), (928, -90, 8)]
PASSES = [("The Grey Stair", 352, 440), ("The Wolf Gate", 394, 291), ("The High Toll", 421, 130), ("The Salt Stair", 449, -185)]  # the only ways over the Eastwall
RANGES = [  # points, height in metres, width in km
    ([(-150, 172), (-60, 168), (6, 166), (80, 182), (150, 205)], 2800, 24),
    ([(322, 545), (352, 440), (384, 330), (412, 220), (424, 150), (404, 0), (428, -90), (452, -150), (438, -300)], 3500, 34),
    ([(180, 600), (260, 640), (330, 625)], 1700, 30),
    ([(700, 440), (770, 470), (820, 420)], 1300, 26),
    ([(660, -180), (720, -220), (742, -300)], 1900, 26),
    ([(180, -560), (300, -590), (420, -600), (520, -640)], 2200, 24),
    ([(-120, -330), (-40, -345), (60, -330), (130, -350)], 1000, 26),
    ([(-80, 40), (-40, 20)], 420, 26)]
LAKES = [(616, 42, 56, 37), (230, 440, 24, 14), (690, 560, 16, 10), (330, 60, 9, 6), (100, 560, 14, 8)]  # x, y, half axes
# decision 369: regions by the nearest centre; the last number makes a centre count from so much nearer
CENTRES = [("sturmsee", 0, 3, 0), ("salt-coast", -215, -120, 0), ("salt-coast", -190, 60, 0), ("salt-coast", -160, -40, 0),
           ("kornmark", 160, -60, 0), ("kornmark", 230, 60, 0), ("kornmark", 310, -120, 0), ("weald", 60, 60, 0),
           ("weald", 160, 290, 0), ("weald", 280, 330, 0), ("weald", -40, 330, 0), ("skerry-coast", -120, 560, 0),
           ("skerry-coast", -40, 700, 0), ("long-north", 130, 560, 0), ("long-north", 260, 760, 0), ("long-north", 520, 740, 0),
           ("grass-sea", 520, 400, 0), ("grass-sea", 700, 420, 0), ("grass-sea", 780, 560, 0), ("grass-sea", 560, 220, 0),
           ("inner-sea", 620, 60, 20), ("inner-sea", 680, 20, 20), ("lantern-coast", 850, 60, 0), ("lantern-coast", 840, -120, 0),
           ("lantern-coast", 840, 300, 0), ("lantern-coast", 760, -430, 0), ("red-waste", 300, -420, 0), ("red-waste", 520, -420, 0),
           ("red-waste", 620, -260, 0), ("red-waste", 260, -330, 0), ("ash-heath", 90, -200, 0), ("ash-heath", -40, -220, 0),
           ("ash-heath", 110, -290, 0), ("thornlands", 80, -440, 0), ("thornlands", 0, -520, 0), ("thornlands", 180, -520, 0),
           ("southlands", 200, -690, 0), ("southlands", 400, -780, 0), ("green-reach", 560, -700, 0), ("green-reach", 620, -620, 0)]
NORTHERN = {"skarn", "hearth"}

# How names sound among the peoples: beginnings, endings, and what a chapel town or a fort is called there
PEOPLES = {
    "hill": (["Ahorn", "Alten", "Birken", "Brunn", "Buchen", "Eber", "Eichen", "Erlen", "Falken", "Fuchs", "Gans", "Hain", "Hasel", "Hirsch",
              "Kalten", "Kirsch", "Kranich", "Krumm", "Langen", "Linden", "Mühl", "Nessel", "Ober", "Otter", "Reb", "Rosen", "Rot", "Schaf",
              "Schilf", "Stein", "Tannen", "Ulmen", "Wachol", "Weiden", "Weissen", "Wiesen", "Ziegen", "Zwiesel", "Dach", "Mohn", "Grün", "Barten"],
             ["bach", "berg", "brück", "burg", "dorf", "feld", "furt", "hag", "hausen", "heim", "hof", "kirchen", "rain", "rode", "see",
              "stein", "tal", "wald", "wiesen", "winkel", "zell"], ["Sankt Merten", "Sankt Oda", "Sankt Veit", "Sankt Irmel"]),
    "vesmark": (["Bel", "Bran", "Dob", "Dres", "Gol", "Grab", "Jar", "Kar", "Kol", "Kras", "Lub", "Mal", "Mil", "Ost", "Pol", "Rad", "Rud",
                 "Slav", "Star", "Strel", "Tepl", "Tor", "Tur", "Vel", "Vlad", "Zell"],
                ["enitz", "in", "itz", "mark", "ow", "owitz", "schau", "stadt", "wald", "witz", "zin", "grätz"], ["Königsgrab", "Ottokarsburg"]),
    "skarn": (["Aske", "Bjorn", "Dun", "Eld", "Fisk", "Gran", "Grim", "Hav", "Hel", "Hval", "Is", "Kald", "Kol", "Lang", "Mork", "Orm", "Ravn",
               "Rod", "Sel", "Skar", "Sten", "Storm", "Svart", "Tor", "Ulv", "Varg"],
              ["by", "dal", "fjell", "fjord", "havn", "holm", "moor", "nes", "sund", "ting", "vaag", "vik"], ["Tolv Stener"]),
    "hearth": (["Ahto", "Halla", "Harma", "Hiisi", "Illa", "Jaa", "Kaamo", "Kiru", "Kuusa", "Lumi", "Muon", "Nil", "Outa", "Pohja", "Routa",
                "Sal", "Suo", "Tala", "Tuli", "Ura", "Vaara"],
               ["joki", "jaur", "koski", "la", "lahti", "lampi", "lme", "niemi", "ranta", "selka", "vaara"], []),
    "asar": (["Ak", "Altan", "Bai", "Boro", "Chagan", "Dal", "Erke", "Kara", "Khar", "Kok", "Mun", "Sary", "Shan", "Tas", "Temir", "Ulan", "Yesh"],
             [" Bulak", " Dag", " Gol", " Kul", " Orda", " Sai", " Tol", " Ur", "gai", "kent", "tau", "su"], []),
    "ostrev": (["Bel", "Bor", "Cher", "Dub", "Gor", "Il", "Klin", "Kos", "Krasn", "Les", "Mur", "Nov", "Ozer", "Pesk", "Pestr", "Rog", "Sosn",
                "Svet", "Tverd", "Usol", "Vysh", "Yel", "Zvon"],
               ["any", "etsk", "evo", "gorod", "ichi", "ino", "ov", "ovka", "ovo", "polye", "sk", "yansk"], []),
    "velm": (["Acqua", "Bel", "Cal", "Cor", "Ferr", "Gal", "Lun", "Mar", "Mira", "Mont", "Ner", "Or", "Pal", "Ram", "Ser", "Tor", "Val", "Ver", "Vol"],
             ["amara", "anza", "ara", "ello", "ena", "etta", "ino", "ione", "isola", "onda", "osso", "ova"], ["Porto Chiaro", "San Dario", "Santa Lume", "Porto Grano"]),
    "sarran": (["Aigre", "Beau", "Bel", "Cha", "Clair", "Cour", "Fon", "Grand", "Haute", "Lan", "Mar", "Mon", "Noir", "Pui", "Roche", "Saur", "Val", "Vieux"],
               ["bourg", "brune", "clos", "court", "fleur", "laine", "lac", "mont", "pierre", "rac", "sac", "val", "vigne", "ville"], ["Saint-Aubry", "Sainte-Ysolde", "Saint-Mard"]),
    "tamesh": (["Agad", "Amra", "Azel", "Dades", "Idr", "Ifra", "Imil", "Izem", "Tafra", "Tagh", "Tam", "Tan", "Taza", "Tin", "Tiz", "Zagh"],
               ["alt", "an", "aout", "az", "ert", "esh", "ghir", "ildi", "ir", "it", "mart", "oudan"], []),
    "qashar": (["Abr", "Bir ", "Dar ", "Hamr", "Jal", "Khas", "Mah", "Nahr", "Omr", "Qas", "Ras ", "Sahr", "Shir", "Tel ", "Wadi ", "Zar"],
               ["abad", "adan", "alim", "ameh", "aq", "ariyah", "azin", "ef", "ellah", "im", "oud", "un"], []),
    "naharat": (["Amb", "Anur", "Bhad", "Chand", "Dev", "Ila", "Jala", "Kam", "Kesh", "Lak", "Mandr", "Nil", "Pad", "Rav", "Sah", "Tara", "Var"],
                ["agar", "ali", "apur", "ara", "ati", "avan", "ighat", "ipur", "ola", "ora", "oti", "uram"], []),
    "reach": (["Aba", "Bala", "Dio", "Ede", "Ifo", "Kasa", "Keba", "Lobi", "Mbe", "Nda", "Obi", "Oru", "Sele", "Tamba", "Uli", "Yola", "Zua"],
              ["bo", "do", "kana", "ko", "la", "ma", "mbo", "nga", "ra", "re", "ta", "we", "yo"], []),
}
CALLED = {  # what people are called there
    "hill": "Adelheid Berthold Gesine Konrad Mechthild Ulrich Wiltrud Volkmar", "vesmark": "Bohdan Dobra Jarmila Kasimir Ludmila Radek Vojtech Zdena",
    "skarn": "Asbjorn Eyvind Gudrun Hallvard Sigrun Torunn Yngve Solveig", "hearth": "Aino Ilmari Kaisu Nilla Ounas Rauna Suvi Taavi",
    "asar": "Aigul Batu Dilara Erden Nomin Saran Temur Yesun", "ostrev": "Danilo Fenya Grigor Ivanka Miron Oksana Taras Yelena",
    "velm": "Aurelio Bianca Corrado Fiametta Lucio Nerina Silvio Tessa", "sarran": "Amaury Blanche Corentin Isabeau Mahaut Odilon Perrin Solange",
    "tamesh": "Amayas Dihya Idir Lunja Massin Tala Tiziri Yufran", "qashar": "Bahram Darya Farid Jamila Kaveh Nasrin Omid Shirin",
    "naharat": "Arjun Devika Ishan Kamala Nalini Rohan Suresh Vimala", "reach": "Abena Efua Kofi Makena Sefu Yaa Zuberi Diallo"}
KINDS = {"city": (45, 160), "town": (15, 60), "village": (2, 9), "harbour": (12, 50), "castle": (1, 4), "abbey": (1, 3), "mine": (2, 12),
         "inn": (0.1, 0.3), "ruin": (0, 0), "camp": (1, 6), "oasis": (2, 14), "tower": (0.1, 0.2), "pass": (0.3, 0.6)}  # people in hundreds, from and to

rng = random.Random(SEED)


def noise_field(cells: float, octaves: int, seed: int):
    """Smooth noise between -1 and 1 over the plane; `cells`: width of its coarsest bumps in km."""
    lattice: dict[tuple[int, int, int], float] = {}

    def corner(o: int, i: int, j: int) -> float:
        key = (o, i, j)
        if key not in lattice:
            lattice[key] = random.Random(f"{seed}/{o}/{i}/{j}").uniform(-1, 1)
        return lattice[key]

    def at(x: float, y: float) -> float:
        total, weight, size = 0.0, 0.0, cells
        for o in range(octaves):
            u, v = x / size, y / size
            i, j = math.floor(u), math.floor(v)
            s, t = u - i, v - j
            s, t = s * s * (3 - 2 * s), t * t * (3 - 2 * t)
            value = ((corner(o, i, j) * (1 - s) + corner(o, i + 1, j) * s) * (1 - t)
                     + (corner(o, i, j + 1) * (1 - s) + corner(o, i + 1, j + 1) * s) * t)
            total += value / 2 ** o
            weight += 1 / 2 ** o
            size /= 2.1
        return total / weight * 1.5
    return at


def to_line(x: float, y: float, points) -> float:
    """Distance to a line of points."""
    best = math.inf
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(x - ax - t * dx, y - ay - t * dy))
    return best


def inside(x: float, y: float, polygon) -> bool:
    odd = False
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            odd = not odd
    return odd


def centre(i: int) -> tuple[float, float]:
    return WEST + (i % COLS + 0.5) * CELL, SOUTH + (i // COLS + 0.5) * CELL


def cell(x: float, y: float) -> int:
    return min(ROWS - 1, max(0, int((y - SOUTH) // CELL))) * COLS + min(COLS - 1, max(0, int((x - WEST) // CELL)))


def around(i: int, wide: bool = True):
    c, r = i % COLS, i // COLS
    for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))[:8 if wide else 4]:
        if 0 <= c + dc < COLS and 0 <= r + dr < ROWS:
            yield i + dc + dr * COLS, 1.4142 if dc and dr else 1.0


WORLD = wiki.load(ROOT / "valar/settings/academy/wiki")
REALMS = {key: page.game for key, page in WORLD.pages.items() if page.game.realm is not None}
WRITTEN = {key: (place.x / 1000, place.y / 1000) for key, place in CONTENT.locations.items() if place.parent_id is None}
SEATS = {key: (WRITTEN[g.realm.seat] if g.realm.seat in WRITTEN else g.realm.at) for key, g in REALMS.items()}
N = COLS * ROWS


def crest(x: float, y: float) -> bool:
    """The ice of the Eastwall, which nobody crosses but by a pass."""
    return to_line(x, y, RANGES[1][0]) < 11 and all(math.hypot(x - px, (y - py) * 1.6) > 17 for _, px, py in PASSES)


def terrain():
    """Sea and land, heights in metres, lakes."""
    rough, hills = noise_field(120, 5, 1), noise_field(60, 4, 2)
    pins = [*WRITTEN.values(), *SEATS.values()]
    height = [0.0] * N
    water = [SEA] * N
    ring = COAST + COAST[:1]
    for i in range(N):
        x, y = centre(i)
        depth = to_line(x, y, ring) * (1 if inside(x, y, COAST) else -1)
        near = min(math.hypot(x - px, y - py) for px, py in pins)
        ragged = 1.7 if y > 380 and x < 40 else 1.0  # the skerries
        depth += rough(x, y) * 40 * ragged * min(1.0, near / 45)
        for px, py, size in ISLANDS:
            depth = max(depth, size - math.hypot(x - px, y - py) + rough(x * 2, y * 2) * 4)
        if depth <= 0:
            height[i] = depth
            continue
        water[i] = " "
        h = min(180.0, depth * 1.6) + 150 * (hills(x, y) + 0.6) * min(1.0, depth / 60)
        for points, top, wide in RANGES:
            off = to_line(x, y, points)
            h += top * math.exp(-(off / wide) ** 2) * (0.75 + 0.45 * hills(x * 2.2, y * 2.2))
        height[i] = max(4.0, h)
    for i in range(N):
        x, y = centre(i)
        for lx, ly, a, b in LAKES:
            if ((x - lx) / a) ** 2 + ((y - ly) / b) ** 2 + 0.18 * rough(x * 3, y * 3) < 1 and water[i] == " ":
                water[i] = LAKE
    for name, (x, y) in {**WRITTEN, **SEATS}.items():  # a town stands on land
        i = cell(x, y)
        if water[i] != " ":
            water[i], height[i] = " ", 8.0
    # small inland specks of sea become land
    seen = {i for i in range(N) if water[i] == SEA and (i % COLS in (0, COLS - 1) or i // COLS in (0, ROWS - 1))}
    todo = list(seen)
    while todo:
        i = todo.pop()
        for j, _ in around(i):
            if j not in seen and water[j] == SEA:
                seen.add(j)
                todo.append(j)
    for i in range(N):
        if water[i] == SEA and i not in seen:
            water[i], height[i] = " ", 6.0
    return water, height


def rivers(water, height, rain):
    """Rain runs downhill into the sea and the lakes; where much of it meets, a river flows. Returns the flow and each cell's way down."""
    down = [-1] * N
    filled = [math.inf] * N
    heap = []
    for i in range(N):
        if water[i] != " ":
            filled[i] = height[i] if water[i] == SEA else 0
            heap.append((filled[i], i))
    heapq.heapify(heap)
    order = []
    while heap:
        level, i = heapq.heappop(heap)
        if level > filled[i]:
            continue
        order.append(i)
        for j, _ in around(i):
            if filled[j] == math.inf:
                filled[j] = max(height[j], level + 0.01)
                down[j] = i
                heapq.heappush(heap, (filled[j], j))
    flow = [0.0] * N
    for i in reversed(order):
        if water[i] == " ":
            flow[i] += rain[i]
            if down[i] >= 0:
                flow[down[i]] += flow[i]
    return flow, down


BEND, BOW = noise_field(130, 4, 7), noise_field(130, 4, 8)


def bent(x: float, y: float) -> tuple[float, float]:
    """The point a little aside, so that no land ends along a ruler."""
    return x + 75 * BEND(x, y), y + 75 * BOW(x, y)


def climate(water, height):
    """Warmth in degrees and rain from 0 to 1."""
    drift, wet = noise_field(200, 3, 3), noise_field(170, 3, 4)
    warm, rain = [0.0] * N, [0.0] * N
    for r in range(ROWS):
        damp = 1.0  # what the west wind still carries on its way east
        for c in range(COLS):
            i = r * COLS + c
            x, y = centre(i)
            warm[i] = 9 - y * (0.0142 if y > 0 else 0.0165) - max(0.0, height[i]) * 0.0055 + 1.5 * drift(x, y)
            if water[i] != " ":
                damp = min(1.0, damp + 0.05)
                rain[i] = 1.0
                continue
            u, v = bent(x, y)
            damp = max(0.35, damp - 0.0022 - max(0.0, height[i] - 900) * 0.00002)
            dry = math.exp(-((v + 400) / 125) ** 2) * (0.62 + 0.38 * min(1.0, max(0.0, (u + 60) / 260))) * max(0.0, min(1.0, (770 - u) / 90))
            hot = max(0.0, min(1.0, (-v - 590) / 90))
            rain[i] = max(0.0, min(1.0, 0.72 * damp + 0.26 * wet(x, y) + 0.12 - 0.85 * dry + 0.45 * hot))
    return warm, rain


def lands(water, height, warm, rain, flow):
    """The land of every cell, one letter."""
    patches = noise_field(48, 3, 5)
    out = []
    for i in range(N):
        if water[i] != " ":
            out.append(water[i])
            continue
        x, y = centre(i)
        u, v = bent(x, y)
        h, t, w, p = height[i], warm[i], rain[i], patches(x, y)
        if math.hypot((x - 30) / 1.25, y + 245) < 58 + 14 * p:
            land = "G"
        elif h > 1150:
            land = "m"
        elif t < -1.4 + 0.9 * BOW(y, x):
            land = "c"
        elif x > 455 and u < 865 and 95 < v < 575 and t > -0.8 and h < 900 and p < 0.75:
            land = "g"
        elif t < 4.4 + 0.9 * BEND(y, x):
            land = "b" if p > 0.62 and h < 260 else "n"
        elif w < 0.2 and u > 130:
            land = "d"
        elif w < 0.4:
            land = "t"
        elif math.hypot((x - 30) / 1.45, y + 240) < 112 + 16 * p and x > -150:  # the dry country round the glass
            land = "h" if p > 0.25 else "t" if p < -0.2 else "g"
        elif any(water[j] == SEA for j, _ in around(i)):
            land = "s"
        elif any(water[j] == LAKE for j, _ in around(i)):
            land = "l"
        elif t > 18.5 and w > 0.68 and h < 900 and u > 430:
            land = "r"
        elif t > 18 and flow[i] > 18 and h < 200:
            land = "e"
        elif h > 520:
            land = "h"
        elif p > 0.72 and h < 230 and w > 0.5:
            land = "b"
        elif p < -0.12 - (0.25 if t > 6 else 0) + (0.35 if v > 200 else 0):
            land = "f"
        else:
            land = "F"
        out.append(land)
    return out


def regions(water, height):
    centres = [*CENTRES, *((g.region, *SEATS[key], 0) for key, g in REALMS.items() if g.region)]
    centres += [(page.game.region, *WRITTEN[key], 0) for key, place in CONTENT.locations.items()
                if place.parent_id is None and (page := WORLD.pages.get(place.wiki or "")) is not None and page.game.region]
    waver = noise_field(70, 3, 6)
    keys = sorted({name for name, *_ in centres} | {"eastwall", "thunder-mountains"})
    out = []
    for i in range(N):
        if water[i] == SEA:
            out.append("")
            continue
        x, y = centre(i)
        if to_line(x, y, RANGES[1][0]) < 48 + 9 * waver(x, y):
            out.append("eastwall")
        elif to_line(x, y, RANGES[0][0]) < 34 + 8 * waver(x, y):
            out.append("thunder-mountains")
        elif math.hypot(x, y - 3) < 9:
            out.append("sturmsee")
        else:
            sx, sy = x + 22 * waver(x, y), y + 22 * waver(y, x)
            found = min((c for c in centres if c[0] not in ("eastwall", "thunder-mountains", "sturmsee")),
                        key=lambda c: math.hypot(sx - c[1], sy - c[2]) - c[3])
            if found[0] == "rauhenau" and math.hypot(x - 8, y + 30) > 62:  # small, and known
                found = min((c for c in centres if c[0] in ("weald", "kornmark", "salt-coast", "ash-heath")),
                            key=lambda c: math.hypot(sx - c[1], sy - c[2]))
            out.append(found[0])
    return keys, out


EFFORT = {"m": 5.0, "h": 1.9, "c": 2.4, "n": 1.7, "b": 2.8, "f": 1.5, "F": 1.0, "g": 1.05, "t": 1.4, "d": 2.2, "G": 1.9, "r": 2.6, "e": 1.7, "s": 1.1, "l": 1.1}


def realms(land):
    """Whose word holds: every seat reaches as far as its strength carries over the land."""
    owner = [""] * N
    best = [math.inf] * N
    heap = []
    for key, (x, y) in SEATS.items():
        i = cell(x, y)
        if best[i] > 0:
            best[i], owner[i] = 0.0, key
        heapq.heappush(heap, (0.0, key, i))
    while heap:
        cost, key, i = heapq.heappop(heap)
        if cost > best[i] or owner[i] != key:
            continue
        for j, step in around(i):
            if land[j] == SEA and key not in ("skarn", "coral-houses", "league"):
                continue
            more = cost + step * CELL * EFFORT.get(land[j], 1.2) / REALMS[key].realm.reach
            if more < best[j] and more < 190:
                best[j], owner[j] = more, key
                heapq.heappush(heap, (more, key, j))
    return ["" if land[i] == SEA else owner[i] for i in range(N)]


def people_at(i: int, realm: str, region: str) -> str:
    if realm:
        return REALMS[realm].realm.people
    return {"skerry-coast": "skarn", "long-north": "hearth", "grass-sea": "asar", "inner-sea": "velm", "lantern-coast": "velm", "red-waste": "qashar",
            "thornlands": "tamesh", "southlands": "naharat", "green-reach": "reach", "ash-heath": "tamesh"}.get(region, "hill")


def forbidden() -> set[str]:
    """Words a town may not be called by: what the world already has a name for."""
    words = {page.title for page in WORLD.pages.values()} | {a for p in WORLD.pages.values() for a in p.game.aliases}
    words |= {place.name for place in CONTENT.locations.values()} | {part for m in CONTENT.cast for part in m.name.split()}
    words |= {part for g in REALMS.values() for part in g.realm.ruler.split()} | {"Dorf", "Male", "Mali", "Marino", "Milan", "Torino", "Verona", "Karin", "Ferrara", "Palermo", "Novgorod", "Belgorod", "Ravenna", "Beaumont", "Clairvaux", "Belfort"}
    return {w.casefold() for w in words}


def sites(water, height, land, region, realm, flow):
    taken = forbidden()
    used: set[str] = set()

    def name(people: str) -> str:
        first, last, whole = PEOPLES[people]
        for _ in range(400):
            if whole and rng.random() < 0.03:
                said = rng.choice(whole)
            else:
                a, b = rng.choice(first), rng.choice(last)
                if b.startswith(a[-4:].casefold()):  # "Courcourt"
                    continue
                said = a + b
                if a[-1] == b[0] and a[-1] in "aeioul" and not b.startswith(" "):
                    said = a + b[1:]
            said = said.strip()
            if said.casefold() not in taken and said.casefold() not in used and 4 <= len(said) <= 18:
                used.add(said.casefold())
                return said
        raise SystemExit(f"no names left for {people}")

    found: list[dict] = []
    points = list(WRITTEN.values())

    def free(x: float, y: float, apart: float, college: float = 45) -> bool:
        return (math.hypot(x, y) > college and all(math.hypot(x - a, y - b) >= min(apart, 14) for a, b in points)
                and all(math.hypot(x - s["x"], y - s["y"]) >= apart for s in found))

    def put(kind: str, i: int, said: str | None = None, at=None) -> dict:
        x, y = at or tuple(round(v + rng.uniform(-2, 2), 1) for v in centre(i))
        people = people_at(i, realm[i], region[i])
        low, high = KINDS[kind]
        site = {"kind": kind, "x": x, "y": y, "name": said or name(people), "people": people, "realm": realm[i], "region": region[i],
                "land": LANDS[land[i]], "pop": int(round(100 * low * (high / low) ** (rng.random() ** 1.6), -1 if kind in ("inn", "tower") else -2)) if low else 0,
                "sea": any(water[j] == SEA for j, _ in around(i)), "river": flow[i] > 45}
        found.append(site)
        return site

    for key, (x, y) in SEATS.items():
        if REALMS[key].realm.seat not in WRITTEN:
            i = cell(x, y)
            seat = put("city" if key not in ("donnerstein", "frost-hearths", "nine-parishes", "river-houses", "coral-houses", "grauenfels", "asar") else "town", i, REALMS[key].realm.seat, (float(x), float(y)))
            seat["realm"], seat["seat"], seat["region"] = key, key, REALMS[key].region or seat["region"]
            seat["pop"] = int(round(6000 + 30000 * min(1.6, REALMS[key].realm.reach) * rng.uniform(0.5, 1.0), -2)) if seat["kind"] == "city" else rng.randrange(1800, 6000, 100)
            used.add(REALMS[key].realm.seat.casefold())

    def worth(i: int) -> float:
        base = {"F": 1.0, "l": 0.95, "s": 0.8, "e": 1.0, "f": 0.55, "h": 0.4, "g": 0.42, "t": 0.36, "n": 0.34, "r": 0.4, "b": 0.2, "G": 0.1, "d": 0.12, "c": 0.12, "m": 0.12}[land[i]]
        return base + (0.5 if flow[i] > 45 else 0) + (0.25 if realm[i] else 0)

    dry = [i for i in range(N) if water[i] == " "]

    def scatter(kind: str, wanted: int, apart: float, fits, weight=worth, college: float = 45) -> None:
        cells = [i for i in dry if fits(i)]
        cells.sort(key=lambda i: -weight(i) * (0.45 + 0.55 * rng.random()))
        count = 0
        for i in cells:
            if count >= wanted:
                break
            if free(*centre(i), apart, college):
                put(kind, i)
                count += 1

    rich = set("Fleshf")
    for said, x, y in PASSES:  # the Toll Cantons hold all four
        put("pass", cell(x, y), said, (float(x), float(y)))["realm"] = "toll-cantons"
    wild = {"heath-clans", "asar", "river-houses", "frost-hearths", "coral-houses", "nine-parishes"}  # peoples without cities
    shore = [i for i in dry if centre(i)[0] > 760 and -330 < centre(i)[1] < 450 and any(water[j] == SEA for j, _ in around(i, False))]
    lamps = 1  # eleven Lantern Cities, Pharane the first; as far apart as the coast allows
    for apart in range(70, 20, -5):
        for i in sorted(shore, key=lambda i: rng.random()):
            if lamps < 11 and free(*centre(i), apart):
                put("city", i)["realm"] = "lantern-cities"
                lamps += 1
    scatter("city", 24, 95, lambda i: land[i] in "Fles" and realm[i] and realm[i] not in wild and flow[i] > 25, college=110)
    scatter("harbour", 46, 46, lambda i: any(water[j] == SEA for j, _ in around(i, False)) and land[i] != "m")
    scatter("town", 130, 36, lambda i: (land[i] in rich or land[i] in "gtr") and realm[i] not in wild and region[i] != "ash-heath")
    scatter("oasis", 26, 40, lambda i: land[i] in "dG", lambda i: 0.3 + rng.random())
    scatter("mine", 38, 28, lambda i: 450 < height[i] < 1900 and not crest(*centre(i)), lambda i: 0.3 + rng.random())
    scatter("abbey", 26, 40, lambda i: land[i] in "Ffhlsm" and people_at(i, realm[i], region[i]) in ("hill", "vesmark", "ostrev", "velm", "sarran"), lambda i: rng.random() + 0.2)
    scatter("castle", 60, 28, lambda i: land[i] in "Ffhgt" and realm[i], lambda i: 0.4 + min(1.0, height[i] / 700))
    scatter("tower", 30, 45, lambda i: any(water[j] == SEA for j, _ in around(i)) or realm[i] == "ostrevna" and land[i] in "g", lambda i: 0.3 + rng.random())
    scatter("camp", 60, 34, lambda i: land[i] in "gcntrG", lambda i: 0.3 + rng.random())
    scatter("ruin", 46, 30, lambda i: land[i] not in "m", lambda i: 0.3 + rng.random())
    scatter("village", 330, 21, lambda i: land[i] not in "mdG" and not (region[i] == "ash-heath" and rng.random() < 0.6))
    return found


def simplify(points, off):
    """Leaves out points that lie closer than `off` km to the line."""
    if len(points) < 3:
        return points
    (ax, ay), (bx, by) = points[0], points[-1]
    far, k = 0.0, 0
    for n, p in enumerate(points[1:-1], 1):
        d = to_line(*p, [(ax, ay), (bx, by)]) if (ax, ay) != (bx, by) else math.dist(p, (ax, ay))
        if d > far:
            far, k = d, n
    if far <= off:
        return [points[0], points[-1]]
    return simplify(points[:k + 1], off)[:-1] + simplify(points[k:], off)


def search(origin: int, goals: set[int], cost, limit: float) -> dict[int, tuple[float, list[int]]]:
    """The cheapest ways over the grid to every goal within the limit."""
    best, came, found = {origin: 0.0}, {}, {}
    heap = [(0.0, origin)]
    left = set(goals)
    while heap and left:
        so_far, i = heapq.heappop(heap)
        if so_far > best[i]:
            continue
        if i in left:
            left.discard(i)
            way, j = [i], i
            while j != origin:
                j = came[j]
                way.append(j)
            found[i] = (so_far, way[::-1])
        for j, step in around(i):
            price = cost(i, j)
            if price is None:
                continue
            total = so_far + step * CELL * price
            if total < best.get(j, limit):
                best[j], came[j] = total, i
                heapq.heappush(heap, (total, j))
    return found


def roads(all_sites, water, height, land, flow):
    """Ways between neighbours over the easiest ground, then the great roads between the seats and the sea lanes."""
    nodes = [(f"w:{key}", *at) for key, at in WRITTEN.items() if key not in (
        "ferry_landing", "lake_shore", "crystal_shoals", "sturmfels", "blackpine_wood", "watchtower", "rabenforst", "schwarzbruch", "glasgrund", "kesselhaven", "silberjoch")]
    nodes += [(n, s["x"], s["y"]) for n, s in enumerate(all_sites)]
    where = {node[0]: cell(node[1], node[2]) for node in nodes}
    point = {node[0]: (node[1], node[2]) for node in nodes}

    closed = {i for i in range(N) if water[i] == " " and crest(*centre(i))}
    main, todo = {where["w:meerwacht"]}, [where["w:meerwacht"]]  # the land that hangs together
    while todo:
        for j, _ in around(todo.pop()):
            if water[j] != SEA and j not in main:
                main.add(j)
                todo.append(j)

    def by_land(i: int, j: int):
        if water[j] != " " or j in closed:
            return None
        return EFFORT[land[j]] + abs(height[j] - height[i]) / 220 + (0.8 if flow[j] > 45 and flow[i] <= 45 else 0)

    def by_sea(i: int, j: int):
        return 1.0 if water[j] == SEA or water[i] == SEA else 3.0 if j not in main else None  # a small island is soon crossed

    def by_lake(i: int, j: int):
        return 1.0 if water[j] == LAKE or water[i] == LAKE else None

    parent = {node[0]: node[0] for node in nodes}

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    written = [n for n in parent if isinstance(n, str)]
    for n in written:  # the written roads already join these
        parent[root(n)] = root(written[0])
    candidates = []
    for n, x, y in nodes:
        near = sorted((math.hypot(x - point[m][0], y - point[m][1]), str(m), m) for m in point if m != n)[:9]
        ways = search(where[n], {where[m] for _, _, m in near}, by_land, 420)
        for _, _, m in near:
            if (isinstance(n, str) and isinstance(m, str)) or where[m] not in ways or where[m] == where[n]:
                continue
            price, way = ways[where[m]]
            candidates.append((price, str(n), str(m), n, m, way))
    candidates.sort(key=lambda c: c[:3])
    chosen: dict[tuple, dict] = {}
    joined: dict = {}

    def detour(a, b, most: float) -> bool:
        best, heap = {a: 0.0}, [(0.0, str(a), a)]
        while heap:
            d, _, i = heapq.heappop(heap)
            if i == b:
                return False
            if d > best[i]:
                continue
            for j, step in joined.get(i, {}).items():
                if d + step < min(best.get(j, math.inf), most):
                    best[j] = d + step
                    heapq.heappush(heap, (d + step, str(j), j))
        return True

    def add(a, b, price, way, kind):
        key = tuple(sorted((a, b), key=str))
        if key in chosen:
            return
        line = [point[a], *(centre(i) for i in way[1:-1]), point[b]]
        if key != (a, b):
            line.reverse()
        chosen[key] = {"a": key[0], "b": key[1], "kind": kind, "line": simplify(line, 2.6), "price": price}
        joined.setdefault(a, {})[b] = price
        joined.setdefault(b, {})[a] = price
        parent[root(a)] = root(b)

    big = {"city", "town", "harbour", "castle", "inn", "pass"}

    def kind_of(a, b, way) -> str:
        great = [isinstance(n, str) or all_sites[n]["kind"] in big for n in (a, b)]
        wild = sum(land[i] in "dcrGbm" for i in way) / len(way)
        return "road" if all(great) and wild < 0.5 else "rough" if wild > 0.85 and not any(great) else "path"

    for price, _, _, a, b, way in candidates:
        if root(a) != root(b):
            add(a, b, price, way, kind_of(a, b, way))
    for price, _, _, a, b, way in candidates:
        if tuple(sorted((a, b), key=str)) not in chosen and detour(a, b, price * 1.75):
            add(a, b, price, way, kind_of(a, b, way))

    # what the sea parts, and the lanes between the harbours
    ports = [n for n, x, y in nodes if (n in ("w:meerwacht", "w:grauwerder") or not isinstance(n, str)
             and (all_sites[n]["sea"] and all_sites[n]["kind"] in ("harbour", "city", "town") or where[n] not in main))]
    for kind_ports, cost, reach in ((ports, by_sea, 520),
                                    ([n for n, x, y in nodes if not isinstance(n, str) and all_sites[n]["kind"] in ("city", "town", "village")
                                      and any(water[j] == LAKE for j, _ in around(where[n]))], by_lake, 160)):
        lanes = []
        for n in kind_ports:
            ways = search(where[n], {where[m] for m in kind_ports if m != n}, cost, reach)
            lanes += [(ways[where[m]][0], str(n), str(m), n, m, ways[where[m]][1]) for m in kind_ports if str(m) > str(n) and where[m] in ways]
        water_joined: dict = {}
        lanes.sort(key=lambda c: c[:3])
        for price, _, _, a, b, way in lanes:
            best, heap = {a: 0.0}, [(0.0, str(a), a)]
            while heap:  # a lane of its own only where the others are a long way round
                d, _, i = heapq.heappop(heap)
                if d > best[i] or i == b:
                    continue
                for j, step in water_joined.get(i, {}).items():
                    if d + step < min(best.get(j, math.inf), price * 1.25):
                        best[j] = d + step
                        heapq.heappush(heap, (d + step, str(j), j))
            if b not in best:
                key = tuple(sorted((a, b), key=str))
                if key in chosen:  # there is a road too: the sea gives way
                    water_joined.setdefault(a, {})[b] = price
                    water_joined.setdefault(b, {})[a] = price
                    continue
                add(a, b, price, way, "water")
                water_joined.setdefault(a, {})[b] = price
                water_joined.setdefault(b, {})[a] = price

    for n in sorted((n for n in point if root(n) != root("w:meerwacht")), key=str):  # an islet with no harbour: a boat
        near = min((m for m in point if m != n and root(m) != root(n)), key=lambda m: (math.dist(point[m], point[n]), str(m)))
        add(n, near, math.dist(point[near], point[n]), [where[n], where[near]], "water")

    # the great roads: the best way between neighbouring seats is a road all along
    seats = [n for n in point if isinstance(n, str) or all_sites[n]["kind"] == "city"]
    for a in seats:
        best, came, heap = {a: 0.0}, {}, [(0.0, str(a), a)]
        while heap:
            d, _, i = heapq.heappop(heap)
            if d > best[i]:
                continue
            for j, step in joined.get(i, {}).items():
                key = tuple(sorted((i, j), key=str))
                if chosen[key]["kind"] != "water" and d + step < min(best.get(j, math.inf), 420):
                    best[j], came[j] = d + step, i
                    heapq.heappush(heap, (d + step, str(j), j))
        for b in sorted((n for n in seats if n != a and n in best), key=lambda n: best[n])[:4]:
            while b != a:
                key = tuple(sorted((b, came[b]), key=str))
                if chosen[key]["kind"] != "water":
                    chosen[key]["kind"] = "road"
                b = came[b]
    return list(chosen.values()), root


def inns(all_sites, ways, water, land, region, realm, flow, height):
    """An inn stands halfway where a road is longer than a day."""
    spots = []
    for way in ways:
        length = sum(math.dist(p, q) for p, q in zip(way["line"], way["line"][1:]))
        if way["kind"] != "road" or length < 34:
            continue
        half, so_far = length / 2, 0.0
        for p, q in zip(way["line"], way["line"][1:]):
            step = math.dist(p, q)
            if so_far + step >= half:
                t = (half - so_far) / step
                spots.append((length, round(p[0] + t * (q[0] - p[0]), 1), round(p[1] + t * (q[1] - p[1]), 1), way))
                break
            so_far += step
    return sorted(spots, key=lambda s: -s[0])


def squeeze(letters) -> list[str]:
    """Rows of cells, runs shortened: "12F" are twelve cells of farmland."""
    rows = []
    for r in range(ROWS):
        row, out = letters[r * COLS:(r + 1) * COLS], []
        for c, letter in enumerate(row):
            if c and row[c - 1] == letter:
                out[-1][0] += 1
            else:
                out.append([1, letter])
        rows.append("".join((str(n) if n > 1 else "") + letter for n, letter in out))
    return rows


def main() -> None:
    water, height = terrain()
    warm, rain = climate(water, height)
    flow, down = rivers(water, height, rain)
    land = lands(water, height, warm, rain, flow)
    region_keys, region = regions(water, height)
    realm = realms(land)
    found = sites(water, height, land, region, realm, flow)
    ways, root = roads(found, water, height, land, flow)
    taken = {s["name"].casefold() for s in found} | forbidden()
    signs = ["Anchor", "Bear", "Bell", "Black Horse", "Blue Lantern", "Crown", "Dry Boot", "Eagle", "Fiddler", "Four Winds", "Goose", "Green Man", "Half Moon", "Hart", "Kettle", "Last Mile", "Long Table",
             "Old Bridge", "Ox", "Pilgrim", "Plough", "Red Cock", "Salt Cart", "Seven Stars", "Silver Key", "Three Barrels", "Tollgate", "Traveller", "Two Brothers", "Warm Stone", "Wheel", "White Hound", "Wolf's Head", "Wayside", "Swan"]
    towns = [s["name"] for s in found]
    for length, x, y, way in inns(found, ways, water, land, region, realm, flow, height)[:90]:
        i = cell(x, y)
        if water[i] != " " or math.hypot(x, y) < 45:
            continue
        ends = [end if isinstance(end, str) else towns[end] for end in (way["a"], way["b"])]
        near = next((e for e in ends if not e.startswith("w:")), None)
        said = f"The {rng.choice(signs)}"
        if said.casefold() in taken:
            said = f"{said} at {near}" if near else said
        if said.casefold() in taken:
            continue
        taken.add(said.casefold())
        found.append({"kind": "inn", "x": x, "y": y, "name": said, "people": people_at(i, realm[i], region[i]), "realm": realm[i], "region": region[i], "land": LANDS[land[i]],
                      "pop": rng.randrange(8, 30), "sea": False, "river": flow[i] > 45})
        n = len(found) - 1
        k = min(range(1, len(way["line"])), key=lambda k: to_line(x, y, way["line"][k - 1:k + 1]))
        first, second = way["line"][:k] + [(x, y)], [(x, y)] + way["line"][k:]
        ways.remove(way)
        for a, b, line in ((way["a"], n, first), (n, way["b"], second)):
            ways.append({"a": a, "b": b, "kind": way["kind"], "line": line})

    ids: list[str] = []
    for site in found:
        base = wiki.slug(site["name"])
        while base in ids or base in CONTENT.locations:
            base += "-2"
        ids.append(base)
    realm_keys = sorted(REALMS)
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    region_letter = dict(zip(region_keys, letters, strict=False)) | {"": "."}
    realm_letter = dict(zip(realm_keys, letters, strict=False)) | {"": "."}
    streams = []  # the rivers as lines, for the map
    drawn: set[int] = set()
    for i in sorted((i for i in range(N) if water[i] == " " and flow[i] > 45), key=lambda i: -height[i]):
        if i in drawn or any(down[j] == i and flow[j] > 45 and water[j] == " " for j, _ in around(i)):
            continue
        line, j = [centre(i)], i
        while water[j] == " " and j not in drawn:
            drawn.add(j)
            j = down[j]
            line.append(centre(j))
        if len(line) > 3:
            streams.append({"w": min(5, 1 + int(max(flow[cell(*p)] for p in line[:-1]) / 220)), "line": [v for p in simplify(line, 2.6) for v in map(round, p)]})

    def end(n) -> str:
        return n if isinstance(n, str) else ids[n]

    data = {
        "about": "Made by tools/make_continent.py (decision 369). Kilometres east and north of the ferry landing at Kesselhaven.",
        "cell_km": CELL, "west": WEST, "south": SOUTH, "cols": COLS, "rows": ROWS,
        "lands": LANDS, "regions": {v: k for k, v in region_letter.items() if k}, "realms": {v: k for k, v in realm_letter.items() if k},
        "peoples": {key: {"places": sorted(rng.sample([a + b for a in first for b in last if len(a + b) < 12 and a[-1] != b[0]], 4)), "people": CALLED[key].split()} for key, (first, last, _) in PEOPLES.items()},
        "titles": {key: page.title for key, page in WORLD.pages.items() if page.type == "Region" or page.game.realm is not None},
        "land": squeeze(land), "region": squeeze([region_letter[r] for r in region]), "realm": squeeze([realm_letter[r] for r in realm]),
        "height": squeeze([letters[min(51, int(max(0, height[i]) / 100))] if water[i] == " " else "." for i in range(N)]),
        "rivers": streams,
        "sites": {ids[n]: {k: v for k, v in s.items() if v not in ("", False, 0)} for n, s in enumerate(found)},
        "ways": [[end(w["a"]), end(w["b"]), w["kind"], [round(v, 1) for p in w["line"][1:-1] for v in p]] for w in ways],
    }
    lines = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    for mark in ('"land":[', '"region":[', '"realm":[', '"height":[', '"rivers":[', '"sites":{', '"ways":[', '"peoples":{'):
        lines = lines.replace("," + mark, ",\n" + mark, 1)
    lines = lines.replace('},"', '},\n"').replace('"],["', '"],\n["').replace(']],["', ']],\n["').replace('},{"w"', '},\n{"w"')
    json.loads(lines)
    OUT.write_text(lines + "\n", encoding="utf-8")
    from collections import Counter
    print(len(found), "sites", Counter(s["kind"] for s in found), "\n", len(ways), "ways", Counter(w["kind"] for w in ways), len(streams), "rivers",
          OUT.stat().st_size // 1024, "KB")
    print(Counter(land), "\n", Counter(region), "\n", Counter(realm))
    print("parts not joined:", Counter(str(root(n)) for n in range(len(ids)) if n < len(towns)).most_common(6))
    if "--map" in sys.argv:
        picture(sys.argv[sys.argv.index("--map") + 1], land, height, realm, found, ways, streams)


def picture(path, land, height, realm, found, ways, streams) -> None:
    """A quick look at the result, for whoever runs the tool; the map in the game is drawn by the page."""
    from PIL import Image, ImageDraw

    colours = {".": (170, 196, 214), "~": (150, 185, 210), "m": (150, 140, 135), "h": (190, 185, 150), "c": (225, 228, 230), "n": (110, 140, 120), "b": (150, 160, 120), "f": (125, 155, 105), "F": (205, 212, 155),
               "g": (216, 210, 140), "t": (205, 180, 130), "d": (235, 210, 150), "G": (120, 115, 120), "r": (70, 125, 80), "e": (160, 195, 130), "s": (225, 215, 175), "l": (190, 210, 170)}
    k = 5
    image = Image.new("RGB", (COLS * k, ROWS * k))
    draw = ImageDraw.Draw(image)
    for i in range(N):
        c, r = i % COLS, ROWS - 1 - i // COLS
        draw.rectangle([c * k, r * k, c * k + k, r * k + k], fill=colours[land[i]])
        if realm[i] and any(realm[j] != realm[i] and land[j] != SEA for j, _ in around(i, False)):
            draw.rectangle([c * k + 1, r * k + 1, c * k + 3, r * k + 3], fill=(170, 60, 90))
    at = lambda x, y: ((x - WEST) / CELL * k, (ROWS - (y - SOUTH) / CELL) * k)  # noqa: E731
    for s in streams:
        draw.line([at(*s["line"][n:n + 2]) for n in range(0, len(s["line"]), 2)], fill=(80, 130, 180), width=s["w"])
    for w in ways:
        draw.line([at(*p) for p in w["line"]], fill={"road": (120, 60, 30), "path": (160, 120, 80), "rough": (190, 160, 120), "water": (90, 110, 170)}[w["kind"]], width=2 if w["kind"] == "road" else 1)
    for s in found:
        x, y = at(s["x"], s["y"])
        size = {"city": 6, "town": 4, "harbour": 4}.get(s["kind"], 2)
        draw.ellipse([x - size, y - size, x + size, y + size], fill=(180, 30, 30) if s["kind"] == "city" else (40, 40, 60))
        if s["kind"] == "city" or "seat" in s:
            draw.text((x + 7, y - 6), s["name"], fill=(0, 0, 0))
    for key, (x, y) in WRITTEN.items():
        x, y = at(x, y)
        draw.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(0, 90, 200))
    image.save(path)


if __name__ == "__main__":
    main()
