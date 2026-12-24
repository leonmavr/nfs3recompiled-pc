#!/usr/bin/env python3
"""Raceway #2's own pictures: rock, ice, snow's ragged edges, the road under snow, the village and the lakes.

    python3 tools/make_canyon_textures.py /tmp/look      # write them as PNGs, to look at

build_canyon_track.py makes them as it builds.  All from Poly Haven's photographs
(CC0, assets/textures/): marble_cliff_02 (with _06's slabs) and _01 are the two rocks, _04 (hanging
columns) and _05 (veins) the ice, asphalt_pit_lane and snow_02 the road,
wood_planks and stone_wall the timber, the boards and the gantry's feet.  Every
picture has a size in metres, and its noise is made in metres and wraps round, so
it repeats without a seam and one picture's edge is the next one's.
"""

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SOURCES = Path(__file__).resolve().parent.parent / "assets" / "textures"
LUMA = np.array([.299, .587, .114], np.float32)

ROCK_TILE = 12.0                 # metres a rock or ice picture is, each way: two slices of road
FRINGE = (12.0, 2.6)             # snow's edge along a cliff: metres along, metres high
SIDE = (6.0, 6.0)                # snow over the end of a cliff
ROAD = (6.5, 12.0)               # half the road, two slices
SHOULDER = (4.5, 12.0)

ROCK_COLOUR = {"a": (104, 101, 101), "b": (102, 106, 114)}   # the two rocks' mean, a warm and a cold grey
SNOW_COLOUR = np.array([228, 232, 241], np.float32)          # The Summit's own snow, asphalt
ASPHALT_COLOUR = np.array([49, 49, 52], np.float32)
SLUSH = np.array([142, 146, 154], np.float32)
ICE_RAMP = ((0.0, (38, 78, 108)), (.28, (84, 136, 166)), (.55, (150, 192, 212)), (.8, (206, 228, 238)), (1.0, (240, 247, 251)))

# How far snow lies in from the road's outer edge at each depth, metres (4: all but the wheels' ruts; 5: all).
SNOW_LINE = (-2.2, .9, 2.3, 3.8)
DEPTHS = 6
RUTS = (1.75, 3.65)              # the ruts' middles, metres from the outer edge


@lru_cache(None)
def photo(name, side, kind="diff"):
    im = Image.open(SOURCES / f"{name}_{kind}_2k.jpg")
    im = im.convert("RGB" if kind == "diff" else "L").resize((side, side), Image.Resampling.LANCZOS)
    return np.asarray(im, np.float32)


def blur(a, px):
    """Gaussian blur that wraps round; px one width or (down, across)."""
    dy, dx = px if isinstance(px, tuple) else (px, px)
    fy, fx = np.fft.fftfreq(a.shape[0])[:, None], np.fft.rfftfreq(a.shape[1])[None]
    g = np.exp(-2 * np.pi ** 2 * ((fy * dy) ** 2 + (fx * dx) ** 2))
    f = lambda c: np.fft.irfft2(np.fft.rfft2(c) * g, a.shape[:2])
    return (f(a) if a.ndim == 2 else np.stack([f(a[..., k]) for k in range(a.shape[2])], 2)).astype(np.float32)


def noise(side, metres, grain, seed, rough=1.6):
    """Natural noise (its detail falling off by the power rough) that wraps round, mean 0 and deviation 1.
    metres: the picture's (across, down); grain: its largest shapes, metres (or across, down)."""
    gx, gy = grain if isinstance(grain, tuple) else (grain, grain)
    white = np.random.default_rng(seed).normal(size=(side, side))
    fy = np.fft.fftfreq(side, metres[1] / side)[:, None] * gy
    fx = np.fft.rfftfreq(side, metres[0] / side)[None] * gx
    f = np.hypot(fx, fy)
    amp = np.where(f > 0, np.minimum(1, np.maximum(f, 1e-6) ** 2) * np.maximum(f, 1) ** -(rough + 1.0), 0)
    out = np.fft.irfft2(np.fft.rfft2(white) * amp, (side, side))
    return ((out - out.mean()) / out.std()).astype(np.float32)


def step(a, lo, hi):
    t = np.clip((a - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return a + (b - a) * (t[..., None] if np.ndim(t) == 2 else t)


def picture(rgb, alpha=None):
    a = np.full(rgb.shape[:2], 255.0) if alpha is None else alpha * 255
    return Image.fromarray(np.clip(np.dstack([rgb, a]) + .5, 0, 255).astype(np.uint8), "RGBA")


def snow(side, metres, seed=3):
    """Snow: the photograph's grain (its footprints left out) with soft drifts."""
    p = photo("snow_02", 1024) @ LUMA
    grain = p - blur(p, 5)
    grain = np.clip(grain, -7, 7)
    reps = [max(1, round(m / 3)) for m in metres]
    x, y = np.arange(side) * reps[0] * 1024 // side % 1024, np.arange(side) * reps[1] * 1024 // side % 1024
    lum = grain[y][:, x] * .9 + noise(side, metres, 2.2, seed) * 3.2
    return SNOW_COLOUR + lum[..., None] * np.array([1.05, 1.0, .85], np.float32)


# ---------------------------------------------------------------------------
# Rock and ice
# ---------------------------------------------------------------------------

@lru_cache(None)
def rock(which, side):
    """A cliff's rock: the photograph in a mountain's grey, its relief lit from above, snow on what faces up."""
    name = {"a": "marble_cliff_02", "b": "marble_cliff_01"}[which]
    k = side / 1024
    p, high = photo(name, side), photo(name, side, "disp")
    if which == "a":                                            # broad slabs under the fine fractures
        slabs = np.roll(photo("marble_cliff_06", side, "disp"), (side // 3, side // 5), (0, 1))
        high = high * .55 + blur(slabs, 5 * k) * .75
    lum = p @ LUMA
    even = lum / (blur(lum, 150 * k) + 1)                       # no bright or dark patch to be seen repeating
    hue = p / (lum[..., None] + 1)
    hue = 1 + (blur(hue, 6 * k) - 1) * .13                      # its rust and ochre, faintly
    tone = np.clip(even, .12, 1.6) ** 1.25
    high = blur(high, 1.2 * k)
    facing = np.roll(high, -2, 0) - np.roll(high, 2, 0)         # over 0: the face leans back, looking up
    across = np.roll(high, -2, 1) - np.roll(high, 2, 1)
    light = 1 + np.clip(facing * .030 * k + across * .014 * k, -.40, .45)
    hollow = np.clip((high - blur(high, 22 * k)) / 40, -.45, .12)
    weather = noise(side, (ROCK_TILE,) * 2, 4.0, 11) * .055
    out = np.array(ROCK_COLOUR[which], np.float32) * hue * (tone * light * (1 + hollow) * (1 + weather))[..., None]
    out *= np.array(ROCK_COLOUR[which], np.float32).mean() / out.mean()
    ledge = blur(facing, 5 * k) * k * 2.0 + noise(side, (ROCK_TILE,) * 2, 1.5, 21) * 1.1 - hollow * 2
    line = np.percentile(ledge, 92)
    lies = step(ledge, line, line + 1.6)
    return mix(out, snow(side, (ROCK_TILE,) * 2) * .95, lies * .92)


@lru_cache(None)
def ice(side):
    """Glacier ice: frozen falls over veined blue ice, frosted where it bulges."""
    k = side / 1024
    m = (ROCK_TILE,) * 2
    hang, vein = photo("marble_cliff_04", side) @ LUMA, photo("marble_cliff_05", side) @ LUMA
    h_hang, h_vein = photo("marble_cliff_04", side, "disp"), photo("marble_cliff_05", side, "disp")
    # The photographs bent by broad noise: no straight column, no line that a wall of stone would have.
    y, x = np.mgrid[:side, :side]
    bx = noise(side, m, 3.5, 5) * 26 * k + noise(side, m, 1.0, 6) * 5 * k
    by = noise(side, m, 4.5, 7) * 30 * k
    def bent(a):
        u, v = x + bx, y + by
        i, j = np.floor(u).astype(int), np.floor(v).astype(int)
        f, g = (u - i).astype(np.float32), (v - j).astype(np.float32)
        at = lambda jj, ii: a[jj % side, ii % side]
        return (at(j, i) * (1 - f) + at(j, i + 1) * f) * (1 - g) + (at(j + 1, i) * (1 - f) + at(j + 1, i + 1) * f) * g
    hang, vein, h_hang, h_vein = map(bent, (hang, vein, h_hang, h_vein))
    flat = lambda a, r: (a - blur(a, r * k)) / (np.std(a) + 1)
    body = blur(h_hang, 3 * k)
    bulge = flat(body, 120)
    where = step(noise(side, m, 4.0, 8), -.7, .9)               # falls here, bare blue ice there
    flow = noise(side, m, (.55, 5.0), 9, 1.3)                   # long soft runs, down the fall
    tone = .53 + .10 * bulge + .085 * flow * where + .10 * noise(side, m, 3.0, 10)
    tone += .055 * flat(blur(hang, 1.5 * k), 40) * where
    cracks = np.clip(-flat(vein, 14), 0, 3)                     # the marble's veins: white fractures in the ice
    tone += .10 * step(cracks, .55, 1.9) * (1 - .5 * where)
    deep = step(-flat(blur(h_vein, 6 * k), 90), .5, 2.0)
    tone -= .22 * deep * (1 - .4 * where)
    gx = np.roll(body, -2, 1) - np.roll(body, 2, 1)
    gy = np.roll(body, -2, 0) - np.roll(body, 2, 0)
    tone += np.clip((gx * .012 + gy * .02) * k, -.14, .16)
    frost = step(blur(gy, 6 * k) * k * .8 + noise(side, m, 1.8, 12) * .8, 1.2, 2.4)
    t = np.clip(tone, 0, 1)
    at, col = zip(*ICE_RAMP)
    rgb = np.stack([np.interp(t, at, [c[q] for c in col]) for q in range(3)], 2).astype(np.float32)
    bubbles = noise(side, m, .12, 13, .6) * 3.5
    return mix(rgb + bubbles[..., None], snow(side, m), frost * .9)


def ragged_end(side, metres, seed, middle=.55, wide=.20):
    """1 at the picture's left, 0 at its right, ragged between."""
    x = (np.arange(side) + .5)[None] / side
    n = noise(side, metres, 3.2, seed) * wide * .62 + noise(side, metres, .5, seed + 1, 1.1) * wide * .22
    n *= np.sin(np.pi * x) ** .5                               # all there at one edge, gone at the other
    return step(middle - x + n, -.012, .012)


def rock_end(side):
    return picture(rock("b", side), ragged_end(side, (ROCK_TILE,) * 2, 31))


def rock_start(side):
    """Not rock_end turned round: beside the rock it goes on into, that shows as a mirror."""
    return picture(rock("b", side), ragged_end(side, (ROCK_TILE,) * 2, 35)[:, ::-1])


def ice_end(side, starts=False):
    a = ragged_end(side, (ROCK_TILE,) * 2, 45 if starts else 41, .60, .24)
    a = a[:, ::-1] if starts else a
    rim = np.clip(blur(1 - a, side / 110) * 2.2, 0, 1)
    return picture(mix(ice(side), np.array([236, 244, 249], np.float32), rim * .75), a)


def snow_side(side):
    a = ragged_end(side, SIDE, 51, .5, .26)
    rim = np.clip(blur(1 - a, side / 60) * 1.4, 0, 1)
    return picture(snow(side, SIDE) * (1 - .10 * rim[..., None]), a[:, ::-1] * 0 + a)


def snow_fringe(side):
    """A drift against a rock face: whole at the bottom, its top a ragged line."""
    y = 1 - (np.arange(side) + .5)[:, None] / side
    n = noise(side, FRINGE, (2.6, 9.0), 61) * .15 + noise(side, FRINGE, .42, 62, 1.2) * .075
    a = step(.52 + n * step(y, 0, .25) - y + .9 * step(-y, -.06, 0), -.02, .02) * step(1 - y, .01, .03)
    rim = np.clip(blur(1 - a, (side / 26, side / 120)) * 1.3, 0, 1)
    return picture(snow(side, FRINGE) * (1 - .10 * rim[..., None]), a)


# ---------------------------------------------------------------------------
# The road
# ---------------------------------------------------------------------------

def asphalt(side, metres):
    p = photo("asphalt_pit_lane", 1024)
    reps = [m / 2.4 for m in metres]
    x = (np.arange(side) * reps[0] * 1024 / side).astype(int) % 1024
    y = (np.arange(side) * round(reps[1]) * 1024 / side).astype(int) % 1024
    q = p[y][:, x]
    return ASPHALT_COLOUR * np.clip(q / p.mean((0, 1)), .3, 2.4)


def covered(x, depth, wander):
    """How surely snow lies x metres in from the road's outer edge, at a depth: over 0 it does."""
    if depth < len(SNOW_LINE):
        return (SNOW_LINE[depth] - x) / 1.1 + wander
    rut = sum(np.exp(-((x - r) / .42) ** 2) for r in RUTS)
    return 1.15 + .35 * wander - rut * (2.1 if depth == 4 else .25)


def snowy(side, metres, a, b, seed, base_x):
    """A stretch of road (or shoulder) whose snow goes from depth a to b along it; base_x: metres in at its left edge."""
    x = base_x + (np.arange(side)[None] + .5) / side * metres[0]
    t = step((np.arange(side)[:, None] + .5) / side, 0, 1)
    t = 1 - t                                                  # the picture's bottom is the near end
    wander = noise(side, metres, (3.0, 4.5), seed) * .33 + noise(side, metres, .8, seed + 1) * .22
    f = covered(x, a, wander) * (1 - t) + covered(x, b, wander) * t
    fine = noise(side, metres, .16, seed + 2, .9)
    lies = step(f + fine * .16, -.05, .28)
    dust = step(f + noise(side, metres, .7, seed + 3) * .45, -1.3, .2) * .42   # blown thin before it
    ground = mix(asphalt(side, metres), SLUSH, np.clip(dust * (.75 + .25 * fine), 0, .6))
    top = snow(side, metres, seed + 4)
    full = max(a, b) >= 4
    if full:                                                   # driven snow: ruts pressed into it
        rut = sum(np.exp(-((x - r) / .40) ** 2) for r in RUTS)
        press = rut * (.55 + .45 * step(noise(side, metres, (.3, 2.5), seed + 5), -1, 1)) * (t if b >= 4 and a < 4 else 1 - t if a >= 4 and b < 4 else 1)
        top = top * (1 - .13 * np.clip(press, 0, 1))[..., None]
    rim = np.clip(lies * (1 - lies) * 4, 0, 1)
    return picture(mix(ground, top, lies) * (1 - .10 * rim[..., None]))


SEED_ROAD = 70


def road_snow(a, b):
    return lambda side: snowy(side, ROAD, a, b, SEED_ROAD, 0.0)


def shoulder_snow(a, b):
    """The strip between the road's line and the canyon wall, its outer edge at the picture's left."""
    return lambda side: snowy(side, SHOULDER, min(a, 1), min(b, 1), SEED_ROAD + 20, -SHOULDER[0])


def bare(metres):
    return lambda side: picture(asphalt(side, metres))


# ---------------------------------------------------------------------------
# The village: timber, stone and carved boards (its houses are make_snow_lodges.py's)
# ---------------------------------------------------------------------------

MODULE = 3.0                     # metres a wall's picture is, each way
WOOD = np.array([118, 80, 50], np.float32)
WOOD_DARK = np.array([70, 46, 30], np.float32)


@lru_cache(None)
def timber(side, tone=0, turned=False):
    """The planks' photograph brought to a dark, weathered brown; its grain runs across, or down when turned."""
    p = photo("wood_planks", side)
    lum = p @ LUMA
    grain = np.clip(lum / (blur(lum, side / 5) + 1), .25, 1.7)
    out = (WOOD, WOOD_DARK)[tone] * grain[..., None]
    return out.transpose(1, 0, 2) if turned else out


def box(x, y, x0, x1, y0, y1, soft=.012):
    return step(x, x0 - soft, x0 + soft) * step(-x, -x1 - soft, -x1 + soft) * step(y, y0 - soft, y0 + soft) * step(-y, -y1 - soft, -y1 + soft)


def foot(side):
    """Field stone, grey and cold, drifts of snow in its joints."""
    p = photo("stone_wall", side)
    lum = p @ LUMA
    out = np.array([112, 112, 114], np.float32) * np.clip(lum / lum.mean(), .2, 1.5)[..., None] * (1 + .25 * (p / (lum[..., None] + 1) - 1))
    ledge = np.roll(blur(lum, side / 300), -side // 200, 0) - np.roll(blur(lum, side / 300), side // 200, 0)
    lies = step(ledge / 14 + noise(side, (MODULE,) * 2, .7, 251) * .55, 1.5, 2.2)
    return mix(out, snow(side, (MODULE,) * 2, 252), lies * .85)


FONT = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "GermaniaOne-Regular.woff"


def lettered(side, text, metres, high, gap, down=False):
    """Words for a board (Germania One, OFL): 1 in a letter; its capitals `high` metres, under each other or side by side."""
    px = 220                                                     # texels a metre, before it is fitted to the picture
    w, h = round(metres[0] * px), round(metres[1] * px)
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype(str(FONT), 100)
    font = ImageFont.truetype(str(FONT), round(100 * high * px / (font.getbbox("E")[3] - font.getbbox("E")[1])))
    boxes = [font.getbbox(c) for c in text]
    sizes = [(b[3] - b[1] if down else b[2] - b[0]) for b in boxes]
    at = ((h if down else w) - sum(sizes) - gap * px * (len(text) - 1)) / 2
    top = (h - (font.getbbox("E")[3] - font.getbbox("E")[1])) / 2 - font.getbbox("E")[1]
    for c, b, z in zip(text, boxes, sizes):
        d.text((w / 2 - (b[0] + b[2]) / 2, at - b[1]) if down else (at - b[0], top), c, font=font, fill=255)
        at += z + gap * px
    return np.asarray(im.resize((side, side), Image.Resampling.LANCZOS), np.float32) / 255


def board(side, metres, letters, upright):
    """A weathered board: greyed planks, a chiselled edge, letters cut in and painted long ago, snow on its top."""
    x, y = (np.arange(side)[None] + .5) / side * metres[0], (np.arange(side)[:, None] + .5) / side * metres[1]
    grain = photo("wood_planks", side) @ LUMA
    grain = grain.T if upright else grain
    fine = grain / (blur(grain, side / 60) + 1)
    wood = timber(side, 0, upright)
    grey = np.array([104, 92, 80], np.float32) * np.clip(fine, .4, 1.35)[..., None]
    wood = mix(wood * .74, grey * .86, .55 + .10 * np.clip(noise(side, metres, .8, 283), -1, 1))
    edge = np.minimum(np.minimum(x, metres[0] - x), np.minimum(y, metres[1] - y))
    edge = edge + .0035 * noise(side, metres, .25, 284)
    wood = wood * (1 - .45 * step(-edge, -.05, -.01))[..., None]
    groove = np.exp(-((edge - .13) / .011) ** 2)
    wood = wood * (1 - .55 * groove)[..., None]
    k = side / np.array(metres)
    soft = blur(letters, (.012 * k[1], .012 * k[0]))
    fall = np.roll(soft, round(.018 * k[1]), 0) - np.roll(soft, -round(.018 * k[1]), 0)    # the cut's upper side in shade, its lower lit
    worn = step((fine - 1) * 3.2 + noise(side, metres, .35, 285) * .55 + noise(side, metres, .05, 286) * .35, -1.5, -.6)
    paint = np.array([226, 218, 198], np.float32) * np.clip(.72 + .30 * fine, .5, 1.08)[..., None]
    out = mix(wood * (1 - .35 * soft)[..., None], paint, letters * (.18 + .80 * worn))
    out = out * (1 - np.clip(fall, -.5, .8) * .75)[..., None]
    lies = step(.055 + .03 * noise(side, metres, (.5, 9.0), 281) - y, -.008, .008)
    return picture(mix(out, snow(side, metres, 282), lies))


NAME_BOARD, START_BOARD = (1.3, 5.9), (10.4, 2.05)


def name_board(word):
    return lambda side: board(side, NAME_BOARD, lettered(side, word, NAME_BOARD, .60, .13, True), True)


def start_board(side):
    return board(side, START_BOARD, lettered(side, "START", START_BOARD, 1.22, .30), False)


def lodge_card(name):
    """A house as the game draws it past the models' reach (make_snow_lodges.py's picture of it)."""
    return lambda side: Image.open(SOURCES / f"{name}_card.png").convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------------------
# The lakes
# ---------------------------------------------------------------------------

WATER_TILE = 16.0
ICE_EDGE = (11.0, 17.0)          # a piece of shore ice: along it, and out from it (under the snow at the picture's foot)


def water(side):
    """What the game draws where the port's water (NFS_WATER) is off, and that water's own colour, its average."""
    m = (WATER_TILE,) * 2
    n = noise(side, m, (3.2, 1.7), 301) * .55 + noise(side, m, .8, 302) * .45
    out = np.array([22, 50, 60], np.float32) * (1 + .16 * n)[..., None]
    return picture(mix(out, np.array([104, 134, 148], np.float32), step(n, 1.5, 3.0) * .5))


def lake_sheet(side, metres, seed):
    """Lake ice: snow blown thin over it, dark and glassy where it is bare, a few long cracks."""
    k = side / 1024
    bare = step(noise(side, metres, (4.5, 3.0), seed) + .35 * noise(side, metres, .7, seed + 1), -.1, 1.3)
    glass = np.array([112, 150, 166], np.float32) * (1 + .10 * noise(side, metres, 2.0, seed + 2) + .05 * noise(side, metres, .3, seed + 3))[..., None]
    vein = photo("marble_cliff_05", side) @ LUMA
    fine = np.clip((blur(vein, 12 * k) - vein) / 16, 0, 1)
    crack = np.exp(-(noise(side, metres, 4.0, seed + 4, 2.2) / .022) ** 2) + .6 * np.exp(-(noise(side, metres, 2.6, seed + 5, 2.2) / .016) ** 2)
    glass = mix(glass, np.array([226, 238, 244], np.float32), np.clip(crack * .8 + fine * .35, 0, .9))
    return mix(snow(side, metres, seed + 6), glass, bare * .82)


def lake_ice(side):
    """The ice from the shore (the picture's foot, all snow) out to its broken edge."""
    y = (np.arange(side)[:, None] + .5) / side                  # 0 the open water, 1 the shore
    out = lake_sheet(side, ICE_EDGE, 311)
    out = mix(out, snow(side, ICE_EDGE, 317), step(y + .06 * noise(side, ICE_EDGE, 3.0, 318), .52, .74))
    n = noise(side, ICE_EDGE, 3.4, 312) * .085 + noise(side, ICE_EDGE, .8, 313) * .03
    a = step(y - .24 + n * step(y, 0, .1), -.006, .006)
    wet = np.clip(blur(1 - a, side / 30) * 1.7, 0, 1)            # thin and grey where the water has it
    out = mix(out, np.array([132, 164, 176], np.float32), wet * .65)
    rim = np.clip(blur(1 - a, side / 220) * 2.0, 0, 1) * a
    return picture(mix(out, np.array([236, 244, 248], np.float32), rim * .8), a)


def floes(side):
    """Plates broken off the ice: a few cells, their edges lifted white."""
    m = (8.0, 8.0)
    rng = np.random.default_rng(321)
    x, y = np.meshgrid((np.arange(side) + .5) / side * 8, (np.arange(side) + .5) / side * 8)
    x, y = x + .10 * noise(side, m, .9, 322), y + .10 * noise(side, m, .9, 323)
    at = np.array([[i * 1.6 + rng.uniform(.2, 1.4), j * 1.6 + rng.uniform(.2, 1.4)] for i in range(5) for j in range(5)])
    d = np.stack([np.hypot(x - a, y - b) for a, b in at])
    who, d = d.argmin(0), np.sort(d, 0)
    keep = (rng.random(len(at)) < .68) & (np.hypot(at[:, 0] - 4, at[:, 1] - 4) < 3.1)
    a = step(d[1] - d[0], .14, .17) * keep[who] * step(3.75 - np.hypot(x - 4, y - 4), 0, .05)
    rim = np.clip(blur(1 - a, side / 90) * 1.8, 0, 1) * a
    return picture(mix(lake_sheet(side, m, 324), np.array([240, 246, 250], np.float32), rim * .85), a)


WATER = ("water",)                # the renderer's own water goes over these (water.txt)
LODGES = ("lodge_long", "lodge_hall", "lodge_inn", "lodge_tower")


def all_pictures():
    """Every picture: name, its maker (a side in, an RGBA picture out), its side in the pack, its side in the game's file."""
    out = {
        "rock_a": (lambda s: picture(rock("a", s)), 2048, 128), "rock_b": (lambda s: picture(rock("b", s)), 2048, 128),
        "ice": (lambda s: picture(ice(s)), 2048, 128), "ice_end": (ice_end, 2048, 128), "rock_b_end": (rock_end, 2048, 128),
        "ice_start": (lambda s: ice_end(s, True), 2048, 128), "rock_b_start": (rock_start, 2048, 128),
        "snow_side": (snow_side, 512, 64), "snow_fringe": (snow_fringe, 1024, 128),
        "shoulder_bare": (bare(SHOULDER), 512, 64), "shoulder_0": (shoulder_snow(0, 0), 1024, 64),
        "shoulder_1": (shoulder_snow(1, 1), 512, 64), "shoulder_01": (shoulder_snow(0, 1), 1024, 64),
        "shoulder_10": (shoulder_snow(1, 0), 1024, 64)}
    whole = lambda f, *more: lambda s: picture(f(s, *more))
    out |= {
        "stone": (whole(foot), 1024, 64), "beam": (lambda s: picture(timber(s, 1) * 1.15), 512, 64),
        "name_a": (name_board("GLACIER"), 1024, 64), "name_b": (name_board("VILLAGE"), 1024, 64), "start": (start_board, 1024, 64),
        "water": (water, 512, 64), "lake_ice": (lake_ice, 1024, 64), "floes": (floes, 1024, 64)}
    out |= {name: (lodge_card(name), 256, 64) for name in LODGES}
    for a in range(DEPTHS):
        out[f"road_{a}{a}"] = (road_snow(a, a), 1024, 64)
        if a + 1 < DEPTHS:
            out[f"road_{a}{a + 1}"] = (road_snow(a, a + 1), 1024, 64)
            out[f"road_{a + 1}{a}"] = (road_snow(a + 1, a), 1024, 64)
    return out


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for name, (make, side, _) in all_pictures().items():
        make(side).save(folder / f"{name}.png", compress_level=1)
        print(name, side)


if __name__ == "__main__":
    main()
