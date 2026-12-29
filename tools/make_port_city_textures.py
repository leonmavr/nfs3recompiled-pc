#!/usr/bin/env python3
"""Raceway #5's own pictures: its streets, pavements and quays, the windows lit at night, the bars' fronts and neon signs,
containers, crates and signs.

    python3 tools/make_port_city_textures.py /tmp/look      # write them as PNGs, to look at

build_port_city_track.py makes them as it builds.  The photographs are Poly Haven's (CC0, assets/textures/); the
concrete's light and dark is Atlantica's own (its picture 41); the buildings' faces are assets/textures/port_city_facades,
whose lit windows are found here by their colour.  Everything else is drawn.
"""
import math
import re
import sys
from functools import lru_cache
from pathlib import Path

import cairo
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.ndimage import binary_dilation, binary_fill_holes, distance_transform_edt

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_canyon_textures import LUMA, blur, mix, noise, photo, picture, step  # noqa: E402
from make_desert_textures import repeated  # noqa: E402
from neon_svg_data import NEON_SVGS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FACADES = ROOT / "assets" / "textures" / "port_city_facades"
HOTEL_SIGNS = ROOT / "assets" / "textures" / "hotel_oceanic"
HOUSES = ("glass_tower", "concrete_tower", "steel_port_hq", "harbor_condo", "dock_loft", "port_terminal")
STOREYS = {"harbor_condo": 3}
ROAD, WALK, TILE = (6.5, 12.0), (3.7, 12.0), 12.0
FONT = "/usr/share/fonts/opentype/lobstertwo/LobsterTwo-BoldItalic.otf"
ROUND = "/usr/share/fonts/truetype/comfortaa/Comfortaa-Bold.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
QUILL = "/usr/share/fonts/opentype/urw-base35/Z003-MediumItalic.otf"          # calligraphy
SERIF = "/usr/share/fonts/opentype/urw-base35/C059-BdIta.otf"
BLACK = str(ROOT / "assets/fonts/GermaniaOne-Regular.woff")
DECO = str(Path.home() / ".local/share/fonts/Dosis/Dosis-ExtraBold.ttf")
if not Path(DECO).exists():
    DECO = ROUND
RACE = str(ROOT / "assets/fonts/NFSVelocity.ttf")
rgb = lambda *c: np.array(c, np.float32)


def grid(side, metres):
    """Each pixel's place in metres: across, down."""
    return np.meshgrid((np.arange(side) + .5) / side * metres[0], (np.arange(side) + .5) / side * metres[1])


def line(d, wide, soft):
    """1 on a line so wide, fading out: d how far each pixel is from it."""
    return step(-np.abs(d), -(wide / 2 + soft), -wide / 2)


# ---------------------------------------------------------------------------
# The streets
# ---------------------------------------------------------------------------
def even(p, side, metres, over):
    """A photograph's light and dark without what is wider than `over` metres: its grain alone, mean 1.  Its broad blotches, the same on
    the asphalt, the pavements and the grass, were the first thing one saw."""
    p = p @ LUMA if p.ndim == 3 else p
    return p / (blur(p, (over / metres[1] * side, over / metres[0] * side)) + 1e-3)


def asphalt(side, metres, seed=0, tone=(112, 110, 104)):
    """Hometown's kind (its picture 127): one even grey, fine stones in it, some lighter, some darker."""
    q = even(repeated("asphalt_pit_lane", side, metres, 2.4), side, metres, .10)
    stones = noise(side, metres, .035, 71 + seed, .5)
    a = np.clip(1 + (q - 1) * 1.15, .45, 1.8) * (1 + .055 * stones + .10 * step(stones, 1.9, 2.8) - .10 * step(-stones, 1.9, 2.8))
    a = a * (1 + .012 * noise(side, metres, 2.5, 72 + seed))
    return rgb(*tone) * a[..., None]


@lru_cache(None)
def crack_lines(side, metres, seed, many, wide=.013):
    """Cracks as they grow: crooked, thinner towards their ends, some with a branch.  many: how many starts on 100 square metres."""
    ppm = min(side / min(metres), 3072 / max(metres))
    W, H = (int(round(m * ppm)) for m in metres)
    im = Image.new("L", (W, H))
    d, rng = ImageDraw.Draw(im), np.random.default_rng(900 + seed)

    def grow(x, y, way, long, w):
        turn, gone = way, 0.0
        while gone < long:
            leg = rng.uniform(.03, .12)
            turn = way + (turn - way) * .7 + rng.normal(0, .42)
            u, v = x + math.cos(turn) * leg, y + math.sin(turn) * leg
            px = max(1, int(round(w * (1 - .75 * gone / long) * rng.uniform(.6, 1.3) * ppm)))
            for i in (-W, 0, W):
                for j in (-H, 0, H):
                    d.line([(x * ppm + i, y * ppm + j), (u * ppm + i, v * ppm + j)], fill=int(255 * (1 - .45 * gone / long)), width=px)
            x, y, gone = u, v, gone + leg
            if rng.random() < .05 and long > .8:
                grow(x, y, turn + rng.choice([-1, 1]) * rng.uniform(.6, 1.2), (long - gone) * .6, w * .7)
    for _ in range(max(1, round(many * metres[0] * metres[1] / 100))):
        grow(rng.uniform(0, metres[0]), rng.uniform(0, metres[1]), rng.uniform(0, 2 * math.pi), rng.uniform(.7, 3.4), wide)
    return np.asarray(im.resize((side, side), Image.Resampling.LANCZOS), np.float32) / 255


def cracked(a, side, metres, seed, many, deep=.72, wide=.013):
    """Cracks in it: dark in the crack, a shadow on the side towards the sun, a lit edge on the other, rougher and a little darker about it."""
    m = crack_lines(side, metres, seed, many, wide)
    px = lambda w: (w / metres[1] * side, w / metres[0] * side)
    s = blur(m, px(.012))
    k = [max(1, int(round(q))) for q in px(.016)]
    edge = np.roll(s, (k[0], k[1]), (0, 1)) - np.roll(s, (-k[0], -k[1]), (0, 1))
    near = np.clip(blur(m, px(.055)) * 4.5, 0, 1)
    rough = noise(side, metres, .06, 960 + seed, .8)
    return a * (np.clip(1 - .55 * edge, .6, 1.4) * (1 - .10 * near + .07 * near * rough) * (1 - deep * np.clip(m, 0, 1)))[..., None]


def street(seed, zebra=False, manhole=False):
    """Half a street: its gutter on the left, its middle on the right."""
    def make(side):
        x, y = grid(side, ROAD)
        a = asphalt(side, ROAD, seed)
        rng = np.random.default_rng(seed + 5)
        for _ in range(0 if zebra else 3):                    # where it was dug up and filled again
            w, h = rng.uniform(.7, 2.2), rng.uniform(1.2, 3.6)
            cx, cy = rng.uniform(1.4, 5.0), rng.uniform(2.5, 9.5)
            d = np.maximum(np.abs(x - cx) - w / 2, np.abs(y - cy) - h / 2)
            a = mix(a, a * rng.uniform(.74, .88), step(-d, -.015, .015))
            a = mix(a, a * .52, line(d + .006 * noise(side, ROAD, .6, seed + 6, 1.4), .040, .018) * .85)      # tar along its edge
        for r in (1.75, 3.6):                                 # the wheels' way, a little darker
            a = a * (1 - .05 * np.exp(-((x - r) / .34) ** 2))[..., None]
        a = cracked(a, side, ROAD, seed, 5)
        a = mix(a, a * .72, step(-x, -.34, -.06))              # the gutter
        if manhole:
            d = np.hypot(x - 4.6, y - 5.0)
            iron = rgb(74, 72, 70) * (1 + .35 * np.sign(np.sin(x * 46) * np.sin(y * 46)))[..., None]
            a = mix(a, iron, step(-d, -.36, -.33))
            a = mix(a, a * .4, line(d - .36, .03, .02))
            g = np.maximum(np.abs(x - .30) - .20, np.abs(y - 9.0) - .34)                                   # and a drain
            a = mix(a, rgb(38, 38, 40) * (1 + 1.1 * (np.sin(y * 60) > 0))[..., None], step(-g, -.02, .01))
        if zebra:
            band = step(-np.abs(y - 6.0), -1.62, -1.55) * step(np.sin((x - .25) * 2 * math.pi / 1.1), -.05, .10)
            wear = np.clip(.92 - .35 * step(noise(side, ROAD, .5, 85, 1.0), .6, 2.0), 0, 1)
            a = mix(a, rgb(206, 204, 196) * (a / a.mean((0, 1))) ** .5, band * wear * .92)
            stop = step(-np.abs(y - 9.4), -.22, -.18)
            a = mix(a, rgb(206, 204, 196), stop * wear * .85)
        return picture(a)
    return make


def crossing(side):
    """A crossing's paint alone, 4.4 m of its length by 3.6 m: four worn bars."""
    m = (4.4, 3.6)
    x, y = grid(side, m)
    bar = step(-np.abs((x % 1.1) - .55), -.29, -.27) * step(-np.abs(y - 1.8), -1.72, -1.70)
    wear = 1 - .55 * step(noise(side, m, .16, 85, .8), 1.0, 2.0) - .25 * step(noise(side, m, .03, 86, .5), 1.0, 2.0)
    c = rgb(214, 212, 204) * (1 + .05 * noise(side, m, .05, 87, .6))[..., None]
    return picture(c, bar * np.clip(wear, 0, 1) * .94)


def concrete(side, metres, tone=(158, 152, 142), seed=0, slab=(3.0, 3.0), joint=.035, split=7):
    """Cast slabs: each its own grey, dark joints between them, small patches where they are worn, cracks (split: how many)."""
    x, y = grid(side, metres)
    p = even(repeated("concrete_wall_008", side, metres, 6.0), side, metres, .10)
    pores = noise(side, metres, .05, 209 + seed, .6)
    grey = np.clip(1 + (p - 1) * .8, .6, 1.4) * (1 + .035 * pores - .16 * step(pores, 2.3, 3.2))
    nx, ny = max(1, round(metres[0] / slab[0])), max(1, round(metres[1] / slab[1]))
    i, j = np.minimum((x / metres[0] * nx).astype(int), nx - 1), np.minimum((y / metres[1] * ny).astype(int), ny - 1)
    rng = np.random.default_rng(300 + seed)
    own = np.clip(rng.normal(1, .04, (ny, nx)), .92, 1.08)[j, i]
    u, v = (x / metres[0] * nx) % 1 * metres[0] / nx, (y / metres[1] * ny) % 1 * metres[1] / ny
    edge = np.minimum(np.minimum(u, metres[0] / nx - u), np.minimum(v, metres[1] / ny - v))
    small = noise(side, metres, .30, 210 + seed, 1.0)          # patches of a hand or two, no clouds
    grey = grey * (1 + .018 * small - .09 * step(small, 1.0, 1.7) + .05 * step(-small, 1.1, 1.9))
    out = rgb(*tone) * (grey * own * (1 + .015 * noise(side, metres, 4.0, 212 + seed)))[..., None]
    if split:
        out = cracked(out, side, metres, 40 + seed, split)
    chip = edge - .022 * step(noise(side, metres, .16, 214 + seed, .9), 1.0, 2.2)      # its edges chipped here and there
    out = mix(out, out * .36, step(-chip, -joint, -joint * .3) * .85)
    return mix(out, out * 1.10, step(-np.abs(edge - joint * 2.2), -joint, 0) * .5)


def pavement(side):
    """A pavement four paving stones wide, its kerb on the right."""
    x, y = grid(side, WALK)
    a = concrete(side, WALK, (158, 152, 143), 3, (.925, .8), .016, 16)
    kerb = step(x, WALK[0] - .34, WALK[0] - .32)
    stone = concrete(side, WALK, (188, 184, 176), 5, (3.7, 1.0), .018, 0)
    a = mix(a, stone, kerb)
    a = mix(a, a * .5, line(x - (WALK[0] - .33), .022, .012))
    gum = step(noise(side, WALK, .16, 230, .6), 2.6, 3.0)
    return picture(mix(a, a * .62, gum * .7))


def lane(side):
    """A concrete road, 12 m square: slabs 6 m long and half the road wide, tar in their joints, tyres' marks along it."""
    m = (12.0, 12.0)
    x, y = grid(side, m)
    a = concrete(side, m, (150, 147, 140), 14, (6.0, 6.0), .030)
    for r in (2.0, 3.9, 8.1, 10.0):                           # (its middle at 6 m)
        a = a * (1 - .06 * np.exp(-((x - r) / .42) ** 2))[..., None]
    broom = .5 + .5 * np.sin(y * 2 * math.pi / .10)            # brushed across
    a = a * (1 + .025 * (broom - .5))[..., None]
    return picture(a)


def quay_wall(side, metres=(12.0, 12.0)):
    """Cast blocks, dark and green towards the water (the picture's height is by the metre: its own lies about the sea)."""
    a = concrete(side, metres, (150, 144, 134), 9, (4.0, 2.0), .05)
    streak = noise(side, metres, (.4, 6.0), 240, 1.2)
    return a * (1 - .10 * np.clip(streak, -1, 2))[..., None]


def planks(side, metres=(12.0, 12.0)):
    p = repeated("wood_planks", side, metres, 3.0)
    x, y = grid(side, metres)
    n = round(metres[1] / .3)
    rng = np.random.default_rng(8)
    own = rng.normal(1, .10, n)[np.minimum((y / metres[1] * n).astype(int), n - 1)]
    v = (y / metres[1] * n) % 1
    return rgb(134, 112, 90) * (p / p.mean((0, 1))) * (own * (1 - .6 * step(-np.minimum(v, 1 - v), -.05, -.015)))[..., None]


def grass(side, metres=(TILE, TILE), dry=.12):
    """Lush grass: the photograph's blades alone, their own greens, small lighter and darker tufts, a few dry ones (dry: how many)."""
    g = even(repeated("leafy_grass", side, metres, 2.4), side, metres, .30)
    s = even(repeated("sparse_grass", side, metres, 3.0), side, metres, .30)
    blade = noise(side, metres, (.030, .10), 253, .5)
    tuft, wide = noise(side, metres, .38, 250, 1.0), noise(side, metres, 4.0, 252)
    c = mix(rgb(62, 90, 38) + 0 * g[..., None], rgb(104, 130, 56), step(tuft + .35 * wide + .5 * blade, -1.7, 1.9))
    c = mix(c, rgb(150, 146, 78), step(noise(side, metres, .55, 251, .9) + .3 * blade, 2.6 - 6 * dry, 3.6 - 6 * dry) * .55)
    return c * (np.clip(1 + (g - 1) * .75, .5, 1.6) * np.clip(1 + (s - 1) * .30, .7, 1.4) * (1 + .09 * blade + .03 * wide))[..., None]


def cliff(side):
    p, high = photo("marble_cliff_03", side), blur(photo("marble_cliff_03", side, "disp"), 1.2)
    lum = p @ LUMA
    even = lum / (blur(lum, 190 * side / 1024) + 1)
    face = np.roll(high, -2, 0) - np.roll(high, 2, 0)
    # Earth brown, darker than the photograph and with half its orange: in the sun that was yellow like a toy (Leo, 2026-12-29).
    out = rgb(150, 132, 114) * (p / (lum[..., None] + 1)) ** .5 * (np.clip(even, .1, 1.7) * (1 + np.clip(face * .016, -.24, .26)))[..., None]
    out *= 88 / out.mean()
    ledge = blur(face, 4 * side / 1024) + noise(side, (TILE,) * 2, 1.5, 21)
    line_ = np.percentile(ledge, 93)
    return mix(out, grass(side) * .95, step(ledge, line_, line_ + 1.6) * .75)


def fringe(side):
    """Grass run up against a rock's foot (as Raceway #3's sand)."""
    size = (12.0, 2.6)
    y = 1 - (np.arange(side) + .5)[:, None] / side
    n = noise(side, size, (2.6, 9.0), 61) * .15 + noise(side, size, .3, 62, 1.0) * .10
    a = step(.45 + n * step(y, 0, .25) - y + .9 * step(-y, -.06, 0), -.05, .05) * step(1 - y, .01, .03)
    return picture(grass(side, size), a)


@lru_cache(None)
def roadside(side):
    """The hill road's edge, 8 m by 12 m, the lane on its left: whole asphalt, dirt blown on it, grass in its cracks and tufts on it, more
    and more of them, gravel between them, then grass alone.  One picture, so nothing begins or ends where its two halves meet."""
    m = (8.0, 12.0)
    x, y = grid(side, m)
    ragged = .42 * noise(side, m, 1.5, 260) + .22 * noise(side, m, .35, 261, 1.0) + .10 * noise(side, m, .10, 262, .7)
    e = x - 4.0 + ragged                                      # metres out from the shoulder's end
    g = even(repeated("sandy_gravel_02", side, m, 2.0), side, m, .5)
    dirt = rgb(126, 114, 88) * np.clip(g, .5, 1.6)[..., None]
    green = grass(side, m)
    a = cracked(asphalt(side, m, 8), side, m, 31, 9)
    a = mix(a, dirt * .92, step(.55 * noise(side, m, (.9, 2.4), 266) + .5 * noise(side, m, .18, 267, .9) + 1.1 * (e + 1.3), .1, 2.4) * .8)
    out = mix(a, dirt, step(e, .15, .75))
    low = noise(side, m, .26, 265, 1.0) + .45 * noise(side, m, .07, 268, .7)
    tufts = step(low + 1.25 * (e - .35), .35, 1.05)             # single tufts out on the asphalt, closing up to a lawn
    shade = np.roll(tufts, (int(.03 * side / 12), int(.03 * side / 8) + 1), (0, 1)) * (1 - tufts)
    return mix(out * (1 - .35 * shade)[..., None], green, tufts)


def verge(side):
    """The outer 4 m of it, its road on the right."""
    return picture(roadside(side * 2)[:, :side - 1:-1]).resize((side, side), Image.Resampling.LANCZOS)


def shoulder_hill(side):
    """The inner 4 m, the hill road's shoulder: the lane on its left."""
    return picture(roadside(side * 2)[:, :side]).resize((side, side), Image.Resampling.LANCZOS)


def rail(side):
    """A road's steel rail and its posts; clear round them."""
    x, y = grid(side, (6.0, 1.3))
    steel = np.zeros((side, side, 3), np.float32) + rgb(176, 180, 184)
    wave = np.cos((y - .47) * 2 * math.pi / .31)
    steel *= (.78 + .24 * wave)[..., None]
    band = (np.abs(y - .47) < .31)
    post = (np.abs((x % 2.0) - 1.0) < .075) & (y > .2)
    out = np.where(band[..., None], steel, rgb(120, 122, 124))
    return picture(out, (band | post).astype(np.float32))


def void(side):
    return Image.new("RGBA", (side, side), (0, 0, 0, 0))


def jump_board(side):
    from make_desert_textures import jump_sign
    return jump_sign(side)


def hazard(side):
    x, y = np.meshgrid(np.arange(side) / side, np.arange(side) / side)
    out = np.where((((x * 4 + y) % 1) < .5)[..., None], rgb(232, 178, 28), rgb(30, 29, 28))
    return picture(out * (1 + .07 * noise(side, (4.0, 1.0), .5, 240))[..., None])


def puddle(side):
    """Shallow water along a sewer's floor, soft at both sides (across: x; goes on along y): dark, a little green, paler threads in it."""
    y, x = np.meshgrid(np.arange(side) / side * 2 * np.pi, np.arange(side) / side, indexing="ij")
    wave = .035 * np.sin(y + 1.0) + .02 * np.sin(2 * y + 4 + 6 * x)
    near = np.minimum(x + wave, 1 - x + .03 * np.sin(y + 3.1) + .02 * np.sin(3 * y))
    alpha = np.clip((near - .05) / .13, 0, 1)
    alpha = alpha * alpha * (3 - 2 * alpha)
    thread = sum(np.sin(x * 2 * np.pi * k + p + 1.2 * np.sin(y * m + p)) for k, m, p in ((5, 1, .3), (9, 2, 2.2), (14, 1, 4.1))) / 3
    glint = np.clip((thread - .35) / .5, 0, 1)[..., None]
    out = np.array([44, 58, 54]) * (1 - glint * .5) + np.array([150, 166, 156]) * glint * .5
    return Image.fromarray(np.dstack([out, alpha * 205]).clip(0, 255).astype(np.uint8), "RGBA")


def works(side):
    """The board before the unfinished bridge's gap: orange, its words on it, black and yellow above and below."""
    im = Image.new("RGB", (side, side), (238, 122, 22))
    d, S = ImageDraw.Draw(im), side
    for y0 in (0, S * .86):                                    # hazard stripes
        d.rectangle([0, y0, S, y0 + S * .14], fill=(24, 24, 26))
        for k in range(-1, 12):
            x = k * S / 11
            d.polygon([(x, y0 + S * .14), (x + S / 22, y0 + S * .14), (x + S / 22 + S * .05, y0), (x + S * .05, y0)], fill=(240, 186, 30))
    for text, y in (("UNDER", .33), ("CONSTRUCTION", .655)):
        size = 10
        while ImageFont.truetype(BOLD, size + 4).getlength(text) < S * .90 and size < S * .27:
            size += 4
        glyph = Image.new("L", (S, round(size * 1.3)), 0)
        ImageDraw.Draw(glyph).text((S / 2, glyph.height / 2), text, font=ImageFont.truetype(BOLD, size), fill=255, anchor="mm")
        tall = glyph.crop(glyph.getbbox())
        tall = tall.resize((tall.width, round(S * .25)), Image.Resampling.LANCZOS)      # (the board is four times as wide as high)
        im.paste((22, 22, 24), (S // 2 - tall.width // 2, round(S * y - tall.height / 2)), tall)
    return im.convert("RGBA")


def start_board(side):
    """The start's gantry: white letters on the harbour's blue."""
    w, h = 1024, 200
    im = Image.new("RGB", (w, h), (18, 34, 60))
    d = ImageDraw.Draw(im)
    for k in range(0, w, 40):
        for j in (0, 1):
            d.rectangle([k + 20 * j, h - 40 + 20 * j, k + 20 * j + 19, h - 21 + 20 * j], fill=(232, 232, 228))
            d.rectangle([k + 20 * (1 - j), h - 40 + 20 * j, k + 20 * (1 - j) + 19, h - 21 + 20 * j], fill=(24, 24, 26))
    f = ImageFont.truetype(str(ROOT / "assets" / "fonts" / "NFSVelocity.ttf"), 120)
    d.text((w / 2, 76), "RACEWAY 5", font=f, fill=(244, 240, 230), anchor="mm")
    return im.resize((side, side), Image.Resampling.LANCZOS).convert("RGBA")


def track_pictures():
    """What the game's own part of the track is painted with: name, maker, side in the pack, side in the game's file."""
    out = {f"street_{k}": (street(k * 11), 1024, 64) for k in range(3)}
    out["street_iron"] = (street(47, manhole=True), 1024, 64)
    out["crossing"] = (crossing, 512, 64)
    out["street_zebra"] = (street(58, zebra=True), 1024, 64)
    out |= {"road_bare": (lambda s: picture(cracked(asphalt(s, ROAD, 7), s, ROAD, 7, 4)), 1024, 64), "road_hill": (lambda s: picture(asphalt(s, ROAD, 9)), 1024, 64),
            "shoulder_bare": (lambda s: picture(asphalt(s, (4.0, 12.0), 8)), 512, 64), "shoulder_hill": (shoulder_hill, 1024, 64), "pavement": (pavement, 1024, 64), "verge": (verge, 1024, 64),
            "paving": (lambda s: picture(concrete(s, (12.0, 12.0))), 1024, 64), "quay_wall": (lambda s: picture(quay_wall(s)), 1024, 64),
            "lane": (lane, 1024, 64),
            "planks": (lambda s: picture(planks(s)), 1024, 64), "concrete": (lambda s: picture(concrete(s, (6.0, 6.0), (170, 165, 156), 4, (6.0, 3.0))), 1024, 64),
            "rock_hill": (lambda s: picture(cliff(s)), 2048, 128), "ground_hill": (lambda s: picture(grass(s)), 2048, 128), "fringe_hill": (fringe, 1024, 128),
            "rail": (rail, 512, 64), "void": (void, 32, 32), "hazard": (hazard, 256, 32), "jump": (jump_board, 512, 64), "start": (start_board, 1024, 64),
            "works": (works, 2048, 128), "puddle": (puddle, 512, 64),
            "beam": (lambda s: picture(np.zeros((s, s, 3), np.float32) + rgb(58, 60, 64)), 32, 32)}
    return out


# ---------------------------------------------------------------------------
# The buildings' windows at night
# ---------------------------------------------------------------------------
LAMPS = ((255, 172, 84), (255, 188, 104), (255, 206, 134), (255, 222, 168), (255, 150, 62), (196, 214, 236))


# Each kind's ground floor on its foot's picture: its glass from where to where down, and its bays across.
GROUND = {"glass_tower": (.77, .98, ((.01, .22), (.27, .475), (.525, .725), (.785, .99))), "concrete_tower": (.79, .975, ((.06, .215), (.30, .465), (.545, .705), (.785, .94))),
          "steel_port_hq": (.77, .98, ((.04, .24), (.29, .48), (.53, .73), (.785, .96))), "harbor_condo": (.725, .945, ((.055, .215), (.29, .455), (.54, .705), (.785, .955))),
          "dock_loft": (.765, .905, ((.05, .20), (.295, .455), (.785, .945))), "port_terminal": (.80, .97, ())}


# How far down a top's picture its roof goes: louvres, parapet, sheet.
ROOF = {"glass_tower": .46, "concrete_tower": .42, "steel_port_hq": .78, "harbor_condo": .25, "dock_loft": .20, "port_terminal": .36}


def lit_windows(name, part, variant, side=512):
    """A face's windows alone, those with somebody in: the picture that is added over it at night."""
    p = np.asarray(Image.open(FACADES / f"{name}_{part}.png").convert("RGB").resize((side, side), Image.Resampling.LANCZOS), np.float32)
    lum = p @ LUMA
    cool = p[..., 2] - p[..., 0]
    if name == "glass_tower":
        pane = step(cool, 9, 17) * step(lum, 44, 58)
    elif name == "harbor_condo":
        pane = step(cool, 1, 8) * step(-lum, -128, -112) * step(lum, 28, 42)
    else:
        pane = step(cool, *((15, 25) if name == "steel_port_hq" else (9, 22))) * step(lum, 40, 60)
    pane = step(blur(pane, side / 260), .42, .62) * np.maximum(pane, .55)      # whole panes, not a wall's blue specks
    if name == "steel_port_hq":
        pane = pane * step(blur(pane, side / 60), .30, .45)
    if name == "port_terminal":                               # its windows are the dark strips alone, not the grey sheet between them
        pane = pane * step(blur(lum, side / 18) - lum, 5, 12)
    if part == "top":                                         # above the last storey is the roof's edge: nobody lives there
        pane[:round(ROOF[name] * side)] = 0
    if part == "base":                                        # the doors and the shops: dark glass between its frames
        v, u = np.mgrid[0:side, 0:side] / side
        y0, y1, bays_at = GROUND[name]
        room = sum((step(-np.maximum(np.abs(u - (a + b) / 2) - (b - a) / 2, np.abs(v - (y0 + y1) / 2) - (y1 - y0) / 2), -.003, .002) for a, b in bays_at), np.zeros((side, side)))
        frame = step(np.abs(lum - blur(lum, side / 110)), 5, 15)
        pane = np.where(v > y0 - .03, room * (1 - .72 * frame) * .9, pane)
    rng = np.random.default_rng(abs(hash((HOUSES.index(name), "base mid top".split().index(part), variant))) % (1 << 32))
    rows, bays = STOREYS.get(name, 4), 4
    x, y = np.meshgrid(np.arange(side) / side * bays, np.arange(side) / side * rows)
    i, j = np.minimum(x.astype(int), bays - 1), np.minimum(y.astype(int), rows - 1)
    share = {"glass_tower": .55, "steel_port_hq": .50, "port_terminal": .42}.get(name, .46)
    on = (rng.random((rows, bays)) < share).astype(np.float32) * rng.uniform(.55, 1.0, (rows, bays))
    if part == "base":                                        # the lobby and the shops
        on[-1] = rng.uniform(.65, 1.0, bays)
    office = name in ("glass_tower", "steel_port_hq", "concrete_tower")
    pick = rng.integers(0, len(LAMPS), (rows, bays))
    if office:                                                # a whole floor's lamps are the same
        pick = np.where(rng.random((rows, 1)) < .6, rng.integers(2, 4, (rows, 1)), pick)
    tone = np.array(LAMPS, np.float32)[pick[j, i]]
    low = 1.12 - .55 * (y % 1)                                # brightest under the ceiling
    blind = rng.choice([0, 0, .35, .55], (rows, bays))[j, i]  # a blind half down
    low = low * np.where((y % 1) < .15 + blind * .7, 1, .74 + .26 * (blind == 0)) * (1 + .07 * noise(side, (16.0, 16.0), (1.1, 1.6), 640 + variant))
    if part == "base":
        low = np.where(np.mgrid[0:side, 0:side][0] / side > GROUND[name][0] - .03, 1.0, low)
    inside = np.clip(lum / np.maximum(blur(lum, side / 24), 1), .6, 1.5)
    strong = pane * on[j, i] * low * inside
    a = np.clip(blur(strong, .6) + .10 * blur(strong, side / 60), 0, 1)
    return Image.fromarray(np.dstack([np.clip(tone, 0, 255), a * 255]).astype(np.uint8), "RGBA")


# ---------------------------------------------------------------------------
# Neon
# ---------------------------------------------------------------------------
PINK, CYAN, AMBER, RED, GREEN, VIOLET, WHITE, BLUE = (255, 58, 150), (40, 226, 255), (255, 168, 36), (255, 52, 44), (70, 255, 130), (176, 84, 255), (255, 238, 214), (70, 120, 255)
ORANGE, CREAM, SHELL = (255, 138, 42), (255, 206, 132), (255, 198, 102)
_PALETTE_BY_NAME = {
    "PINK": PINK, "CYAN": CYAN, "AMBER": AMBER, "RED": RED,
    "GREEN": GREEN, "VIOLET": VIOLET, "WHITE": WHITE, "BLUE": BLUE,
    "ORANGE": ORANGE, "CREAM": CREAM, "SHELL": SHELL,
}
# The writing, its colour, its letters, the frame's colour (or (outer, inner) pair); then the frame's kind and a figure before the writing.
SIGNS = [
    ("Blue Marlin", CYAN, FONT, PINK, "none", "marlin"),
    ("El Puerto", PINK, QUILL, PINK, "line"),
    ("Anchor Bar", AMBER, SERIF, AMBER, "box", "anchor_bar"),
    ("La Sirena", GREEN, QUILL, GREEN, "none"),
    ("NEON TIDE", VIOLET, DECO, (VIOLET, VIOLET), "double"),
    ("CANTINA", ORANGE, DECO, AMBER, "zigzag"),
    ("Cocktails", CYAN, QUILL, CYAN, "none", "cocktails_glass"),
    ("KARAOKE", PINK, DECO, (VIOLET, PINK), "double"),
    ("Casablanca", AMBER, QUILL, AMBER, "swash"),
    ("NOODLES 24h", CREAM, ROUND, SHELL, "box", "noodles_bowl"),
    ("Oyster House", CYAN, SERIF, (AMBER, CYAN), "double", "oyster_shell"),
    ("DINER", RED, DECO, (RED, RED), "double"),
    ("Pacifico", BLUE, FONT, BLUE, "none"),
    ("OPEN", RED, ROUND, RED, "box"),
    ("TATTOO", GREEN, DECO, GREEN, "zigzag"),
    ("ARCADE", VIOLET, DECO, (VIOLET, VIOLET), "double", "star"),
]
HOLLOW_SIGNS = {"NEON TIDE", "CANTINA", "KARAOKE", "DINER", "TATTOO", "ARCADE"}
HOLLOW_TALL = {"CLUB", "BAR", "JAZZ", "PARK", "DISCO"}
TALL = [("HOTEL", RED, RED), ("CLUB", PINK, PINK), ("BAR", CYAN, CYAN), ("MOTEL", AMBER, AMBER), ("JAZZ", VIOLET, VIOLET), ("PARK", BLUE, BLUE), ("SUSHI", RED, RED), ("DISCO", GREEN, GREEN)]
SHEET = 2048
# Where each lies on the sheet, in shares of it: across, down, wide, high.  The long ones 4 to 1, the tall ones 1 to 4, the figures square.
LONG_AT = [((k % 4) * .25, (k // 4) * .0625, .25, .0625) for k in range(16)]
TALL_AT = [(k * .0625, .25, .0625, .25) for k in range(8)]
FIGURES = ("glass", "palm", "fish", "anchor", "wave", "arrow_l", "arrow_r", "star")
# Bigger ones with a shape of their own, on the sheet's free quarter; what is outside their shape is cut out.
SPECIAL_AT = {"sushi": (.5, .5, .25, .125), "nigiri": (.75, .5, .125, .125), "hotel": (.5, .625, .5, .125), "hotel_tall": (.5, .75, .078125, .25), "quill": (.625, .75, .25, .125)}
FIGURE_AT = {n: (.5 + (k % 4) * .125, .25 + (k // 4) * .125, .125, .125) for k, n in enumerate(FIGURES)}


_SVG_TOK = re.compile(r"[MmLlHhVvCcSsQqZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def cairo_svg_path(ctx, d):
    """Append an SVG path string onto a pycairo context."""
    toks = _SVG_TOK.findall(d)
    i, cmd, prev = 0, "", ""
    cx = cy = sx = sy = lcx = lcy = 0.0
    num = lambda: float(toks[i])
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
        if cmd in ("Z", "z"):
            ctx.close_path()
            cx, cy = sx, sy
            prev, cmd = cmd, ""
            continue
        if cmd == "M":
            cx, cy = float(toks[i]), float(toks[i + 1]); i += 2
            ctx.move_to(cx, cy); sx, sy = cx, cy; prev, cmd = cmd, "L"
        elif cmd == "m":
            cx += float(toks[i]); cy += float(toks[i + 1]); i += 2
            ctx.move_to(cx, cy); sx, sy = cx, cy; prev, cmd = cmd, "l"
        elif cmd == "L":
            cx, cy = float(toks[i]), float(toks[i + 1]); i += 2
            ctx.line_to(cx, cy); prev = cmd
        elif cmd == "l":
            cx += float(toks[i]); cy += float(toks[i + 1]); i += 2
            ctx.line_to(cx, cy); prev = cmd
        elif cmd == "H":
            cx = float(toks[i]); i += 1
            ctx.line_to(cx, cy); prev = cmd
        elif cmd == "h":
            cx += float(toks[i]); i += 1
            ctx.line_to(cx, cy); prev = cmd
        elif cmd == "V":
            cy = float(toks[i]); i += 1
            ctx.line_to(cx, cy); prev = cmd
        elif cmd == "v":
            cy += float(toks[i]); i += 1
            ctx.line_to(cx, cy); prev = cmd
        elif cmd == "C":
            x1, y1, x2, y2, x, y = (float(toks[i + k]) for k in range(6)); i += 6
            ctx.curve_to(x1, y1, x2, y2, x, y)
            lcx, lcy, cx, cy, prev = x2, y2, x, y, cmd
        elif cmd == "c":
            x1, y1 = cx + float(toks[i]), cy + float(toks[i + 1])
            x2, y2 = cx + float(toks[i + 2]), cy + float(toks[i + 3])
            x, y = cx + float(toks[i + 4]), cy + float(toks[i + 5]); i += 6
            ctx.curve_to(x1, y1, x2, y2, x, y)
            lcx, lcy, cx, cy, prev = x2, y2, x, y, cmd
        elif cmd == "S":
            x1, y1 = (2 * cx - lcx, 2 * cy - lcy) if prev in "CcSs" else (cx, cy)
            x2, y2, x, y = (float(toks[i + k]) for k in range(4)); i += 4
            ctx.curve_to(x1, y1, x2, y2, x, y)
            lcx, lcy, cx, cy, prev = x2, y2, x, y, cmd
        elif cmd == "s":
            x1, y1 = (2 * cx - lcx, 2 * cy - lcy) if prev in "CcSs" else (cx, cy)
            x2, y2 = cx + float(toks[i]), cy + float(toks[i + 1])
            x, y = cx + float(toks[i + 2]), cy + float(toks[i + 3]); i += 4
            ctx.curve_to(x1, y1, x2, y2, x, y)
            lcx, lcy, cx, cy, prev = x2, y2, x, y, cmd
        elif cmd == "Q":
            qx, qy, x, y = (float(toks[i + k]) for k in range(4)); i += 4
            c1x, c1y = cx + (2 / 3) * (qx - cx), cy + (2 / 3) * (qy - cy)
            c2x, c2y = x + (2 / 3) * (qx - x), y + (2 / 3) * (qy - y)
            ctx.curve_to(c1x, c1y, c2x, c2y, x, y)
            lcx, lcy, cx, cy, prev = qx, qy, x, y, cmd
        elif cmd == "q":
            qx, qy = cx + float(toks[i]), cy + float(toks[i + 1])
            x, y = cx + float(toks[i + 2]), cy + float(toks[i + 3]); i += 4
            c1x, c1y = cx + (2 / 3) * (qx - cx), cy + (2 / 3) * (qy - cy)
            c2x, c2y = x + (2 / 3) * (qx - x), y + (2 / 3) * (qy - y)
            ctx.curve_to(c1x, c1y, c2x, c2y, x, y)
            lcx, lcy, cx, cy, prev = qx, qy, x, y, cmd
        else:
            break


def _cairo_surface_to_l(surf, w, h):
    return Image.fromarray(np.frombuffer(surf.get_data(), np.uint8).reshape(h, surf.get_stride())[:, :w].copy(), "L")


def _cairo_round_rect(ctx, x, y, w, h, r):
    r = max(0.0, min(r, w / 2, h / 2))
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def _cairo_draw_spec(ctx, spec, default_w):
    if isinstance(spec, str):
        ctx.new_path()
        cairo_svg_path(ctx, spec)
        ctx.set_line_width(default_w)
        ctx.stroke()
    elif isinstance(spec, tuple):
        tag = spec[0]
        if tag == "fill":
            ctx.new_path()
            cairo_svg_path(ctx, spec[1])
            ctx.fill()
        elif tag == "circle":
            _, cx, cy, r, sw = spec
            ctx.new_path()
            ctx.arc(cx, cy, r, 0, 2 * math.pi)
            if sw <= 0:
                ctx.fill()
            else:
                ctx.set_line_width(sw)
                ctx.stroke()
        elif tag == "ellipse":
            _, cx, cy, rx, ry, sw = spec
            ctx.save()
            ctx.new_path()
            ctx.translate(cx, cy)
            ctx.scale(rx, ry)
            ctx.arc(0, 0, 1.0, 0, 2 * math.pi)
            ctx.restore()
            if sw <= 0:
                ctx.fill()
            else:
                ctx.set_line_width(sw)
                ctx.stroke()
        elif tag == "rect":
            _, x, y, rw, rh, rad, sw = spec
            _cairo_round_rect(ctx, x, y, rw, rh, rad)
            if sw <= 0:
                ctx.fill()
            else:
                ctx.set_line_width(sw)
                ctx.stroke()
        elif tag == "stroke":
            _, d, sw = spec
            ctx.new_path()
            cairo_svg_path(ctx, d)
            ctx.set_line_width(sw)
            ctx.stroke()
        else:
            d, mult = spec
            ctx.new_path()
            cairo_svg_path(ctx, d)
            ctx.set_line_width(default_w * mult)
            ctx.stroke()


def render_svg_mask(size, specs, view=(256.0, 256.0), default_w=8.0):
    """Rasterize a list of SVG specs into a single anti-aliased L mask via pycairo."""
    w, h = size
    surf = cairo.ImageSurface(cairo.FORMAT_A8, w, h)
    ctx = cairo.Context(surf)
    ctx.set_antialias(cairo.ANTIALIAS_BEST)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.set_source_rgba(1, 1, 1, 1)
    ctx.scale(w / view[0], h / view[1])
    for spec in specs:
        _cairo_draw_spec(ctx, spec, default_w)
    surf.flush()
    return _cairo_surface_to_l(surf, w, h)


def render_svg_strokes(size, items, view=(256.0, 256.0), default_w=8.0):
    """Group (colour, spec) SVG items by colour and rasterize with pycairo."""
    by = {}
    for colour, spec in items:
        by.setdefault(colour, []).append(spec)
    return [(colour, render_svg_mask(size, specs, view=view, default_w=default_w)) for colour, specs in by.items()]


def hollow_neon(mask_im, tube_w):
    """Convert filled display lettering into uniform-width hollow bent-glass neon tubes."""
    m = np.asarray(mask_im, np.float32) / 255.0
    if not np.any(m > 0.5):
        return mask_im
    d = distance_transform_edt(m > 0.5)
    cut = np.clip((d - (tube_w - 0.75)) / 1.5, 0.0, 1.0)
    return Image.fromarray(np.clip(m * (1.0 - cut) * 255.0, 0, 255).astype(np.uint8), "L")


def _wave_svg(x0, x1, y, amp, turns, n=64, phase=0.0):
    pts = [(x0 + (x1 - x0) * k / n, y + amp * math.sin(phase + k / n * turns * 2 * math.pi)) for k in range(n + 1)]
    return f"M {pts[0][0]:.2f},{pts[0][1]:.2f} " + " ".join(f"L {x:.2f},{yy:.2f}" for x, yy in pts[1:])


def _svg_entry_items(name):
    vw, vh, sw, raw = NEON_SVGS[name]
    return vw, vh, sw, [(_PALETTE_BY_NAME[c], spec) for c, spec in raw]


def figure(name):
    """A neon figure's clean SVG primitives: (view_w, view_h, default_w, items)."""
    if name in NEON_SVGS:
        return _svg_entry_items(name)
    if name == "star":
        pts = [(128 + r * math.sin(math.radians(a)), 128 - r * math.cos(math.radians(a))) for a, r in zip(range(0, 360, 36), [94, 39] * 5)]
        d = f"M {pts[0][0]:.1f},{pts[0][1]:.1f} " + " ".join(f"L {x:.1f},{y:.1f}" for x, y in pts[1:]) + " Z"
        return 256, 256, 8.0, [(AMBER, ("stroke", d, 8.2))]
    # Hollow double-tube neon chevrons matching reference arrow_l / arrow_r
    s = -1 if name == "arrow_l" else 1
    def chevron(cx):
        p = [(cx - s * 42, 62), (cx - s * 20, 62), (cx + s * 38, 128), (cx - s * 20, 194), (cx - s * 42, 194), (cx + s * 16, 128)]
        return f"M {p[0][0]},{p[0][1]} " + " ".join(f"L {x},{y}" for x, y in p[1:]) + " Z"
    return 256, 256, 7.2, [(RED, ("stroke", chevron(98), 7.2)), (RED, ("stroke", chevron(160), 7.2))]


def strokes(name, size):
    """The sheet's cell as pairs (colour, mask of its tubes)."""
    w, h = size
    if isinstance(name, str):
        vw, vh, sw, items = figure(name)
        return render_svg_strokes(size, items, view=(vw, vh), default_w=sw)
    text, colour, *more = name
    im = Image.new("L", size, 0)
    d = ImageDraw.Draw(im)
    t = max(3, int(min(w, h) * .028))
    if len(more) == 1:
        face = DECO if text in HOLLOW_TALL else ROUND
        f = ImageFont.truetype(face, int(min(w * .82, h * .84 / len(text) / .84)))
        for i, ch in enumerate(text):
            d.text((w / 2, h * (.10 + .80 * (i + .5) / len(text))), ch, font=f, fill=255, anchor="mm")
        if text in HOLLOW_TALL:
            im = hollow_neon(im, max(6.2, w * .030))
        edge = render_svg_mask(size, [("rect", t * 1.6, t * 1.6, w - t * 3.2, h - t * 3.2, min(w, h) * .16, t)], view=(w, h))
        return [(colour, im), (more[0], edge)]
    font, frame, kind, *icon = more
    x0, x1 = (w * .27 if icon else w * .08), w * .92
    max_h = h * (.60 if kind in ("box", "double") else (.64 if kind == "none" else .58))
    f = fitted(font, text, (x1 - x0), max_h)
    yc = h * (.50 if kind in ("box", "double", "none") else .45)
    d.text(((x0 + x1) / 2, yc), text, font=f, fill=255, anchor="mm")
    if text in HOLLOW_SIGNS:
        im = hollow_neon(im, max(6.0, h * .028))
    out = [(colour, im)]
    if kind == "line":
        edge = render_svg_mask(size, [("stroke", _wave_svg(x0, x1, h * .86, h * .018, 1), t + 1)], view=(w, h))
        out.append((frame, edge))
    elif kind == "waves":
        edge = render_svg_mask(size, [
            ("stroke", _wave_svg(x0, x1, h * .84, h * .035, 6), t),
            ("stroke", _wave_svg(x0, x1, h * .93, h * .035, 6), t),
        ], view=(w, h))
        out.append((frame, edge))
    elif kind == "swash":                                      # single graceful continuous calligraphic underline
        edge = render_svg_mask(size, [
            ("stroke", f"M {x0:.1f},{h * .88:.1f} C {x0 + (x1 - x0) * .28:.1f},{h * .76:.1f} {x0 + (x1 - x0) * .68:.1f},{h * .95:.1f} {x1:.1f},{h * .84:.1f}", t + 1),
        ], view=(w, h))
        out.append((frame, edge))
    elif kind == "zigzag":
        specs = []
        for y in (.09, .91):
            pts = [(w * (.06 + .88 * k / 28), h * (y + (.032 if k % 2 else -.032))) for k in range(29)]
            specs.append(("stroke", f"M {pts[0][0]:.1f},{pts[0][1]:.1f} " + " ".join(f"L {px:.1f},{py:.1f}" for px, py in pts[1:]), t))
        out.append((frame, render_svg_mask(size, specs, view=(w, h))))
    elif kind == "double":
        outer_c, inner_c = frame if isinstance(frame[0], tuple) else (frame, frame)
        out.append((outer_c, render_svg_mask(size, [("rect", t * 1.6, t * 1.6, w - t * 3.2, h - t * 3.2, h * .16, t)], view=(w, h))))
        out.append((inner_c, render_svg_mask(size, [("rect", t * 4.4, t * 4.4, w - t * 8.8, h - t * 8.8, h * .11, max(3, t - 1))], view=(w, h))))
    elif kind == "box":
        out.append((frame, render_svg_mask(size, [("rect", t * 1.6, t * 1.6, w - t * 3.2, h - t * 3.2, h * .16, t)], view=(w, h))))
    if icon:
        side = int(h * (.82 if kind == "none" else .78))
        ix = int(w * (.045 if kind == "none" else .065))
        iy = int((h - side) * 0.5)
        for c, m in strokes(icon[0], (side, side)):
            full = Image.new("L", size, 0)
            full.paste(m, (ix, iy))
            out.append((c, full))
    return out


def fitted(font, text, wide, high):
    """The font as big as the writing fits so wide and high."""
    big = int(high * 1.4)
    while big > 8:
        f = ImageFont.truetype(font, big)
        a, b, c, d = f.getbbox(text)
        if c - a <= wide and d - b <= high:
            break
        big -= 2
    return f


def special(name, size):
    """A bigger sign: (colour, tubes) each, and the mask of its board."""
    w, h = size
    out, board = {}, Image.new("L", size, 0)
    b = ImageDraw.Draw(board)

    def add_svg(colour, specs, view, default_w):
        m = render_svg_mask(size, specs, view=view, default_w=default_w)
        if colour in out:
            out[colour] = Image.fromarray(np.maximum(np.asarray(out[colour], np.uint8), np.asarray(m, np.uint8)), "L")
        else:
            out[colour] = m

    def on(colour):
        return ImageDraw.Draw(out.setdefault(colour, Image.new("L", size, 0)))

    t = max(4, int(h * .022))
    if name == "sushi":                                        # sleek neon fish from neon_svg_data, SUSHI inside
        vw, vh, sw, items = _svg_entry_items("sushi_fish")
        for col, m in render_svg_strokes(size, items, view=(vw, vh), default_w=sw):
            if col in out:
                out[col] = Image.fromarray(np.maximum(np.asarray(out[col], np.uint8), np.asarray(m, np.uint8)), "L")
            else:
                out[col] = m
        cyan_b = np.asarray(out[CYAN], np.uint8) > 32
        filled = binary_fill_holes(binary_dilation(cyan_b, iterations=12))
        board = Image.fromarray((binary_dilation(filled, iterations=10) * 255).astype(np.uint8), "L")
        on(RED).text((w * .495, h * .50), "SUSHI", font=fitted(DECO, "SUSHI", w * .36, h * .31), fill=255, anchor="mm")
    elif name == "nigiri":                                     # clean ramen noodle bowl with chopsticks lifting wavy noodles
        vw, vh, sw, items = _svg_entry_items("nigiri_noodles")
        comb = np.zeros((h, w), bool)
        for col, m in render_svg_strokes(size, items, view=(vw, vh), default_w=sw):
            comb |= np.asarray(m, np.uint8) > 32
            if col in out:
                out[col] = Image.fromarray(np.maximum(np.asarray(out[col], np.uint8), np.asarray(m, np.uint8)), "L")
            else:
                out[col] = m
        filled = binary_fill_holes(binary_dilation(comb, iterations=14))
        board = Image.fromarray((binary_dilation(filled, iterations=12) * 255).astype(np.uint8), "L")
    elif name == "quill":                                      # the calligrapher's bar, on an oval
        b.ellipse([2, 2, w - 3, h - 3], fill=255)
        add_svg(AMBER, [
            ("ellipse", w * .5, h * .5, w * (.5 - .015), h * (.5 - .025), t),
            ("ellipse", w * .5, h * .5, w * (.5 - .038), h * (.5 - .062), t),
        ], view=(w, h), default_w=t)
        on(PINK).text((w * .5, h * .42), "Le Capitaine", font=fitted(QUILL, "Le Capitaine", w * .76, h * .40), fill=255, anchor="mm")
        add_svg(CYAN, [("stroke", _wave_svg(w * .22, w * .78, h * .665, h * .018, 2), t)], view=(w, h), default_w=t)
        on(CYAN).text((w * .5, h * .79), "bar & grill", font=fitted(QUILL, "bar & grill", w * .30, h * .13), fill=255, anchor="mm")
    elif name == "hotel":                                      # HOTEL OCEANIC on a roof: hollow cyan OCEANIC + amber curling wave
        f, g = fitted(DECO, "HOTEL", w * .23, h * .28), fitted(DECO, "OCEANIC", w * .68, h * .64)
        b.text((w * .15, h * .30), "HOTEL", font=f, fill=255, anchor="mm", stroke_width=int(h * .035), stroke_fill=255)
        on(AMBER).text((w * .15, h * .30), "HOTEL", font=f, fill=255, anchor="mm")
        ocean_m = Image.new("L", size, 0)
        ImageDraw.Draw(ocean_m).text((w * .635, h * .41), "OCEANIC", font=g, fill=255, anchor="mm")
        b.text((w * .635, h * .41), "OCEANIC", font=g, fill=255, anchor="mm", stroke_width=int(h * .035), stroke_fill=255)
        out[CYAN] = hollow_neon(ocean_m, max(8.0, h * .021))
        add_svg(CYAN, [("stroke", _wave_svg(w * .03, w * .97, h * .80, h * .028, 9, n=180), t)], view=(w, h), default_w=t)
        add_svg(BLUE, [("stroke", _wave_svg(w * .03, w * .97, h * .90, h * .028, 9, n=180), t)], view=(w, h), default_w=t)
        b.rectangle([w * .02, h * .73, w * .98, h * .97], fill=255)
    else:                                                      # the hotel's tall one, out from its corner
        b.rounded_rectangle([1, 1, w - 2, h - 2], int(w * .45), fill=255)
        rw = max(4, int(w * .024))
        add_svg(AMBER, [("rect", w * .03, w * .03, w * .94, h - w * .06, w * .42, rw)], view=(w, h), default_w=rw)
        add_svg(CYAN, [("rect", w * .09, w * .09, w * .82, h - w * .18, w * .36, rw)], view=(w, h), default_w=rw)
        on(AMBER).text((w * .5, h * .115), "HOTEL", font=fitted(DECO, "HOTEL", w * .62, h * .06), fill=255, anchor="mm")
        f = fitted(DECO, "O", w * .60, h * .085)
        for i, ch in enumerate("OCEANIC"):
            on(CYAN).text((w * .5, h * (.21 + .097 * i)), ch, font=f, fill=255, anchor="mm")
        add_svg(BLUE, [
            ("stroke", _wave_svg(w * .22, w * .78, h * .885, h * .007, 3, n=48), max(4, int(w * .026))),
            ("stroke", _wave_svg(w * .22, w * .78, h * .910, h * .007, 3, n=48), max(4, int(w * .026))),
        ], view=(w, h), default_w=rw)
    return list(out.items()), board


def metallic_plaque(kind, size):
    """Fit a cropped brushed-steel HOTEL OCEANIC plaque (day & lit) into `size` without stretching."""
    w0, h0 = size
    day_src = Image.open(HOTEL_SIGNS / f"{kind}_day.png").convert("RGB")
    lit_src = Image.open(HOTEL_SIGNS / f"{kind}_lit.png").convert("RGB")
    sw, sh = day_src.size
    scale = min((w0 - 4) / sw, (h0 - 4) / sh)
    nw, nh = max(1, int(round(sw * scale))), max(1, int(round(sh * scale)))
    px, py = (w0 - nw) // 2, (h0 - nh) // 2
    d_rs = day_src.resize((nw, nh), Image.Resampling.LANCZOS)
    l_rs = lit_src.resize((nw, nh), Image.Resampling.LANCZOS)
    board = Image.new("RGB", (w0, h0), (20, 21, 26))
    board.paste(d_rs, (px, py))
    mask = Image.new("L", (w0, h0), 0)
    mask.paste(255, (px, py, px + nw, py + nh))
    df = np.asarray(d_rs, np.float32) / 255.0
    lf = np.asarray(l_rs, np.float32) / 255.0
    # Additive night glow calibrated for GL_SRC_ALPHA, GL_ONE over dimmed (~0.18x) day surface
    light_patch = np.clip(lf - 0.18 * df, 0.0, 1.0)
    light = np.zeros((h0, w0, 3), np.float32)
    light[py:py + nh, px:px + nw] = light_patch
    return board, mask, light


@lru_cache(None)
def neon():
    """The signs by day (their tubes pale on a dark board) and their light alone."""
    day = Image.new("RGB", (SHEET, SHEET), (22, 22, 26))
    glow = np.zeros((SHEET, SHEET, 3), np.float32)
    cells = [(s, at) for s, at in zip(SIGNS, LONG_AT)] + [(s, at) for s, at in zip(TALL, TALL_AT)] + [(n, at) for n, at in FIGURE_AT.items()]
    cells += [("*" + n, at) for n, at in SPECIAL_AT.items()]
    shape = Image.new("L", (SHEET, SHEET), 255)
    for sign, (x, y, w, h) in cells:
        x0, y0, w0, h0 = (round(v * SHEET) for v in (x, y, w, h))
        if sign in ("*hotel", "*hotel_tall"):
            board, mask, light = metallic_plaque("wide" if sign == "*hotel" else "tall", (w0, h0))
            day.paste(board, (x0, y0))
            shape.paste(mask, (x0, y0))
            glow[y0:y0 + h0, x0:x0 + w0] = light
            continue
        big = (w0 * 2, h0 * 2)
        board = Image.new("RGB", (w0, h0), (20, 21, 26))
        light = np.zeros((h0, w0, 3), np.float32)
        own = None
        if isinstance(sign, str) and sign[0] == "*":
            tubes_, own = special(sign[1:], big)
            shape.paste(own.resize((w0, h0), Image.Resampling.LANCZOS), (x0, y0))
        else:
            tubes_ = strokes(sign, big)
        for colour, mask in tubes_:
            m = np.asarray(mask.resize((w0, h0), Image.Resampling.LANCZOS), np.float32) / 255
            k_min = 3 if min(w0, h0) <= 140 else 5
            core = np.asarray(mask.filter(ImageFilter.MinFilter(k_min)).resize((w0, h0), Image.Resampling.LANCZOS), np.float32) / 255
            pale = tuple(int(150 + .38 * c) for c in colour)
            board.paste(pale, mask=Image.fromarray((m * 255).astype(np.uint8)))
            halo = sum(np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), np.float32) / 255 * k for r, k in ((3, .55), (9, .65), (22, .8)))
            c = rgb(*colour) / 255
            light += c * (m * 1.0 + halo * .75)[..., None] + (1 - c) * (core * .62)[..., None]
        edge = np.minimum(np.minimum(np.arange(w0), np.arange(w0)[::-1])[None], np.minimum(np.arange(h0), np.arange(h0)[::-1])[:, None])
        light *= np.clip(edge / (min(w0, h0) * .05), 0, 1)[..., None]
        day.paste(board, (x0, y0))
        glow[y0:y0 + h0, x0:x0 + w0] = light
    # A soft round light, and a lamp's pool, in the sheet's lower half.
    yy, xx = np.mgrid[0:512, 0:512] / 255.5 - 1
    r = np.clip(1 - np.hypot(xx, yy), 0, 1)
    glow[1024:1536, 0:512] = (r * r * (3 - 2 * r))[..., None]
    glow[1024:1536, 512:1024] = (r ** 3)[..., None]
    # Not quite solid: the renderer lays its fine grain over what is (alpha > .99), and over a sheet this big the grain is
    # blotches a hand wide, as if the signs were rusty.
    day.putalpha(shape.point(lambda v: min(v, 250)))
    a = np.clip(glow.max(2), 0, 1)
    tone = np.clip(glow / np.maximum(glow.max(2, keepdims=True), 1e-3), 0, 1)
    return day, Image.fromarray((np.dstack([tone, a]) * 255).astype(np.uint8), "RGBA")


POOL, SPARK = (0, .5, .25, .25), (.25, .5, .25, .25)


# ---------------------------------------------------------------------------
# The bars
# ---------------------------------------------------------------------------
FRONTS = 4                       # each 16 m by 4 m


@lru_cache(None)
def bars():
    """Four bars' fronts, 16 m by 4 m each: by day, and what is lit of them at night."""
    W, H, S = 2048, 512, 128                                   # pixels a metre
    day, lit = Image.new("RGB", (W, H * FRONTS)), Image.new("RGBA", (W, H * FRONTS), (0, 0, 0, 0))
    walls = (("white_plaster_02", (206, 188, 160)), ("wood_planks", (96, 62, 42)), ("stone_wall", (150, 134, 116)), ("wood_planks", (40, 74, 84)))
    for k, (name, tone) in enumerate(walls):
        rng = np.random.default_rng(k + 3)
        p = photo(name, 1024)
        p = np.concatenate([p, p], 1)[:H]
        a = rgb(*tone) * np.clip(p / p.mean((0, 1)), .35, 1.8)
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        glow = Image.new("RGB", (W, H), (0, 0, 0))
        g = ImageDraw.Draw(glow)
        d.rectangle([0, H - int(.45 * S), W, H], fill=tuple(int(c * .42) for c in tone))                 # its foot
        trim = ((58, 34, 24), (28, 22, 20), (48, 46, 44), (206, 196, 170))[k]
        x = .5
        door = int(rng.integers(1, 3))
        spans = [3.0, 3.2, 1.5, 3.0, 3.2] if door == 1 else [3.2, 1.5, 3.2, 3.0, 3.0]
        gap = (15 - sum(spans)) / 4
        for w in spans:
            x0, x1 = int(x * S), int((x + w) * S)
            is_door = w < 2
            y0, y1 = int(1.05 * S), int((4.0 - (.05 if is_door else .95)) * S)
            d.rectangle([x0 - 14, y0 - 14, x1 + 14, y1 + (0 if is_door else 14)], fill=trim)
            room = Image.new("RGB", (x1 - x0, y1 - y0), (0, 0, 0))
            q = ImageDraw.Draw(room)
            hh, ww = y1 - y0, x1 - x0
            warm = ((255, 176, 92), (255, 150, 74), (255, 196, 120), (255, 128, 110))[k]
            yy = np.linspace(0, 1, hh)[:, None, None]
            xx = np.linspace(-1, 1, ww)[None, :, None]
            room = Image.fromarray(np.clip(rgb(*warm) * (1.0 - .55 * yy) * (1 - .18 * xx ** 2) * np.ones((hh, ww, 1)), 0, 255).astype(np.uint8))
            q = ImageDraw.Draw(room)
            if is_door:
                q.rectangle([0, int(hh * .58), ww, hh], fill=tuple(int(c * .5) for c in trim))
                q.line([(ww // 2, 0), (ww // 2, hh)], fill=trim, width=12)
                q.rectangle([ww // 2 + 16, int(hh * .5), ww // 2 + 26, int(hh * .66)], fill=(214, 180, 96))
            else:
                for row in (.30, .52):                        # shelves of bottles behind the bar
                    yb = int(hh * row)
                    q.rectangle([0, yb, ww, yb + 7], fill=(92, 50, 26))
                    bx = 10
                    while bx < ww - 14:
                        bw, bh = int(rng.integers(7, 13)), int(rng.integers(24, 44))
                        c = ((96, 140, 60), (150, 60, 30), (220, 220, 200), (60, 90, 130), (190, 120, 30))[int(rng.integers(5))]
                        q.rectangle([bx, yb - bh, bx + bw, yb], fill=c)
                        q.rectangle([bx + bw // 3, yb - bh - 10, bx + 2 * bw // 3, yb - bh], fill=c)
                        bx += bw + int(rng.integers(5, 18))
                for _ in range(int(rng.integers(2, 5))):      # people at it
                    cx, top = int(rng.uniform(.1, .9) * ww), int(hh * rng.uniform(.50, .60))
                    q.ellipse([cx - 17, top - 40, cx + 17, top], fill=(42, 24, 18))
                    q.rounded_rectangle([cx - 38, top - 2, cx + 38, hh + 40], 26, fill=(48, 28, 22))
                for cx in np.linspace(.2, .8, 3) * ww:        # hanging lamps
                    q.line([(cx, 0), (cx, 24)], fill=(40, 24, 16), width=4)
                    q.pieslice([cx - 24, 16, cx + 24, 60], 180, 360, fill=(255, 244, 214))
                for m in (1, 2):
                    q.line([(ww * m // 3, 0), (ww * m // 3, hh)], fill=trim, width=9)
            im.paste(Image.eval(room, lambda v: int(v * .42 + 10)), (x0, y0))
            glow.paste(room, (x0, y0))
            if not is_door:                                   # a planter under it
                d.rectangle([x0, y1 + 18, x1, y1 + 62], fill=(84, 56, 40))
                for _ in range(150):
                    cx, cy, r = rng.uniform(x0, x1), y1 + 20 + rng.normal(0, 9), rng.uniform(5, 12)
                    c = ((70, 104, 48), (92, 126, 56), (54, 84, 42), (206, 60, 74), (236, 168, 60))[int(rng.choice(5, p=(.36, .3, .22, .07, .05)))]
                    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c)
            x += w + gap
        d.rectangle([0, 0, W, int(.75 * S)], fill=tuple(int(c * .8) for c in trim))                       # where its name hangs
        d.rectangle([0, int(.75 * S), W, int(.80 * S)], fill=tuple(min(255, int(c * 1.5 + 18)) for c in trim))
        day.paste(im, (0, k * H))
        ga = np.asarray(glow, np.float32)
        alpha = np.clip(ga.max(2) / 255, 0, 1) * .85
        lit.paste(Image.fromarray(np.dstack([ga, alpha * 255]).astype(np.uint8), "RGBA"), (0, k * H))
    return day, lit


# ---------------------------------------------------------------------------
# The port's things
# ---------------------------------------------------------------------------
LINES = (("SOLMAR", (168, 52, 38)), ("PACIFICA", (36, 82, 140)), ("NORDWIND", (206, 130, 34)), ("KAIYO", (44, 116, 88)), ("ATLAS", (150, 152, 150)), ("TERRANOVA", (112, 44, 40)),
         ("BLUE STAR", (24, 52, 92)), ("ORO LINE", (196, 168, 60)))


@lru_cache(None)
def containers():
    """Eight containers, a row each: the side (12.2 m by 2.6 m) in three quarters of it, the doors in the last."""
    W, H = 2048, 256
    out = Image.new("RGB", (W, H * 8))
    for k, (name, tone) in enumerate(LINES):
        x = np.arange(W)[None] / W
        wave = np.where(x < .75, np.sin(x / .75 * 2 * math.pi * 43), 0)
        lum = 1 + .20 * np.clip(wave * 2.2, -1, 1)
        rust = noise(W, (16.0, 16.0), .8, 500 + k)[:H] + .6 * noise(W, (16.0, 16.0), (.25, 1.6), 520 + k)[:H]
        y = np.arange(H)[:, None] / H
        a = rgb(*tone) * (lum * (1 - .10 * y) * np.ones((H, 1)))[..., None]
        a = mix(a, rgb(104, 62, 40), step(rust + .8 * (y > .93) + .5 * (y < .05), 1.7, 2.6) * .8)
        a = a * (1 + .05 * noise(W, (16.0, 16.0), 2.0, 540 + k)[:H])[..., None]
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        edge = tuple(int(c * .55) for c in tone)
        for x0, x1 in ((0, 1535), (1536, 2047)):
            d.rectangle([x0, 0, x1, H - 1], outline=edge, width=9)
        f = ImageFont.truetype(BOLD, 104)
        d.text((770, 124), name, font=f, fill=(236, 232, 222), anchor="mm")
        d.text((1700, 40), f"{name[:3]}U {31 + k}{4170 * (k + 3) % 9973:04d}", font=ImageFont.truetype(BOLD, 21), fill=(230, 226, 216), anchor="mm")
        d.line([(1792, 6), (1792, 250)], fill=edge, width=7)
        for x0 in (1600, 1716, 1868, 1984):
            d.line([(x0, 10), (x0, 246)], fill=(176, 174, 168), width=9)
            d.rectangle([x0 - 13, 128, x0 + 13, 146], fill=(120, 118, 112))
        out.paste(im, (0, k * H))
    return out


@lru_cache(None)
def crate():
    """A side of a wooden crate: boards in a frame, a stencil on it."""
    S = 512
    p = photo("wood_planks", S)
    p = p / p.mean((0, 1))
    y, x = np.mgrid[0:S, 0:S] / S
    boards = 1 - .55 * step(-np.abs((y * 6) % 1 - .5), -.5, -.47) * 0
    gap = step(np.abs((y * 6) % 1 - .5), .47, .49)
    a = rgb(172, 132, 86) * p * (np.random.default_rng(2).normal(1, .07, 6)[np.minimum((y * 6).astype(int), 5)] * (1 - .65 * gap) * boards)[..., None]
    frame = (np.minimum(np.minimum(x, 1 - x), np.minimum(y, 1 - y)) < .115) | (np.abs(x - y) < .075)
    q = rgb(150, 110, 68) * np.transpose(p, (1, 0, 2))
    a = np.where(frame[..., None], q, a)
    soft = blur(frame.astype(np.float32), 5)
    a = np.where(frame[..., None], a, a * (1 - .5 * soft)[..., None])
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    d.text((S * .64, S * .36), "FRAGILE", font=ImageFont.truetype(BOLD, 40), fill=(70, 40, 28), anchor="mm")
    return im


PALETTE = {"white": (222, 222, 216), "black": (24, 25, 28), "steel": (120, 124, 128), "red": (164, 42, 32), "yellow": (222, 160, 32), "hull": (30, 52, 84), "rust": (118, 64, 44), "deck": (96, 60, 46),
           "wood": (124, 86, 56), "blue": (44, 92, 150), "green": (46, 104, 74), "cream": (226, 208, 176), "orange": (216, 98, 34), "glass": (58, 78, 92), "stone": (176, 168, 154), "water": (70, 150, 160),
           "teal": (40, 128, 132), "tile": (158, 82, 58), "dark": (50, 52, 56), "bronze": (122, 92, 54), "earth": (84, 66, 50), "leaf": (66, 98, 48), "navy": (24, 34, 58), "lamp": (255, 226, 178), "pool": (64, 178, 200), "asphalt": (64, 65, 68)}


def palette():
    """A sheet of plain colours, each a little worn."""
    im = np.zeros((512, 512, 3), np.float32)
    for k, tone in enumerate(PALETTE.values()):
        x, y = k % 8 * 64, k // 8 * 64
        im[y:y + 64, x:x + 64] = tone
    n = noise(512, (8.0, 8.0), .5, 600, 1.0)
    return Image.fromarray(np.clip(im * (1 + .06 * n)[..., None], 0, 255).astype(np.uint8))


def flat(name):
    """The middle of a colour's square: u, v."""
    k = list(PALETTE).index(name)
    return (k % 8 * 64 + 32) / 512, (k // 8 * 64 + 32) / 512


def ground_city(side=1024):
    """Between the buildings: old concrete and asphalt."""
    a = concrete(side, (TILE, TILE), (138, 132, 122), 21, (4.0, 4.0), .04)
    b = asphalt(side, (TILE, TILE), 23, (106, 104, 99))
    return picture(mix(a, b, step(noise(side, (TILE, TILE), 5.0, 270), -.2, .5) * .85)).convert("RGB")


def shed(side=1024):
    """Corrugated sheet, 6 m a tile, for the sheds' walls and roofs."""
    x, y = grid(side, (6.0, 6.0))
    a = rgb(128, 142, 150) * (1 + .17 * np.sin(x * 2 * math.pi / .25))[..., None]
    rust = noise(side, (6.0, 6.0), (.5, 2.6), 610, 1.1)
    a = mix(a, rgb(132, 82, 54), step(rust + 1.2 * step(-np.abs((y % 3.0) - .05), -.12, 0), 1.0, 2.2) * .7)
    return Image.fromarray(np.clip(a * (1 - .30 * step(-np.abs(y % 3.0 - .03), -.05, -.02))[..., None], 0, 255).astype(np.uint8))


def waterfall(side=512, tone=(206, 226, 236), floor=.10):
    """Falling water, over and over both ways: long white threads, a thin veil between them, gaps where the stone shows."""
    m = (8.0, 8.0)
    thread = noise(side, m, (.10, 1.9), 701) + .7 * noise(side, m, (.045, .9), 702) + .5 * noise(side, m, (.22, 3.2), 703)
    veil = noise(side, m, (1.1, 3.4), 704)
    drops = step(noise(side, m, (.05, .16), 705) + .5 * thread, 1.5, 2.6)
    a = floor + .52 * step(thread + .55 * veil, -.3, 2.0) + .30 * step(thread, .9, 2.2) + .25 * drops
    a = a * (.25 + .75 * step(veil, -1.5, -.3))
    white = step(thread + drops, .2, 2.4)[..., None]
    c = rgb(*tone) * (.80 + .20 * white) + (255 - rgb(*tone)) * white * .8
    return Image.fromarray(np.dstack([np.clip(c, 0, 255), np.clip(a, 0, .97) * 255]).astype(np.uint8), "RGBA")


def arrow(way, cx=.5):
    """A chevron's outline on a square, pointing left (-1) or right (1): x, y from the top."""
    return [(cx + way * (x - .5), y) for x, y in ((.16, .10), (.50, .10), (.84, .50), (.50, .90), (.16, .90), (.50, .50))]


def boards():
    """The corners' big arrow boards by day, two rows of a board's half (4 arrows, one lit slot in two): left, right.
    The lit arrows are models of their own over them (port_city_props.chevrons)."""
    S = 1024
    day = Image.new("RGB", (S, S), (20, 20, 24))
    d = ImageDraw.Draw(day)
    for row, way in ((0, -1), (1, 1)):
        y0 = row * S // 2
        d.rectangle([0, y0, S, y0 + S // 2 - 1], fill=(20, 20, 24))
        for k in range(4):
            x0 = k * S // 4
            for grow, tone in ((0, (64, 18, 18) if k % 2 else (92, 22, 20)),):
                d.polygon([(x0 + x * S / 4, y0 + y * S / 2) for x, y in arrow(way)], fill=tone)
        d.rectangle([0, y0, S, y0 + 12], fill=(206, 204, 198))
        d.rectangle([0, y0 + S // 2 - 13, S, y0 + S // 2 - 1], fill=(206, 204, 198))
    return day


def blink():
    """What the arrows' light runs over: left half on, then off; right half the other way about."""
    p = np.zeros((64, 64, 4), np.uint8)
    p[..., :3] = (255, 44, 34)
    p[:32, :32, 3] = p[32:, 32:, 3] = 255
    return Image.fromarray(p, "RGBA")


def iron(side=1024, tone=(164, 42, 32)):
    """Old painted steel, 12 m: brushed grain, plates with their rivets, paint gone to rust along the seams and down from them."""
    m = (12.0, 12.0)
    x, y = grid(side, m)
    a = rgb(*tone) * (1 + .13 * noise(side, m, (.03, .8), 801, .8) + .10 * noise(side, m, (.9, 2.2), 802) + .07 * noise(side, m, .07, 803, .8))[..., None]
    u, v = x % 1.5, y % 3.0
    seam = np.minimum(np.minimum(u, 1.5 - u), np.minimum(v, 3.0 - v))
    rust = noise(side, m, .7, 804) + .7 * noise(side, m, .13, 805, .9) + 1.5 * step(-seam, -.16, -.01)
    streak = noise(side, m, (.09, 1.6), 806, 1.0) + .9 * step(-(v), -1.2, 0)
    a = mix(a, a * rgb(.60, .62, .62), step(streak, .9, 2.4) * .55)
    old = repeated("rusty_metal_04", side, m, 4.0)            # where the paint is gone, what is under it
    bare = step(old[..., 0] - 1.25 * old[..., 1], 8, 34)
    a = mix(a, old * rgb(1.15, 1.0, .95), np.clip(step(rust, .7, 2.0) * bare * .85 + step(rust, 2.0, 2.9) * .6, 0, .9))
    a = mix(a, a * .42, step(-seam, -.030, -.008) * .85)
    du, dv = np.minimum(np.abs(u - .10), np.abs(u - 1.40)), np.abs((y % .30) - .15)
    r = np.hypot(du, dv)                                     # the rivets, lit from above
    a = a * (1 + .55 * step(-r, -.040, -.022) * np.clip((.15 - (y % .30)) / .04, -1, 1) + .10 * step(-r, -.040, -.022))[..., None]
    return picture(a * rgb(*tone) / a.mean((0, 1))).convert("RGB")      # (on the whole the colour it was)


def cast(side=1024):
    """Shuttered concrete, 12 m: boards' marks, ties' holes, damp under its joints."""
    m = (12.0, 12.0)
    x, y = grid(side, m)
    a = concrete(side, m, (176, 168, 154), 33, (3.0, 2.4), .028)
    board = (y % .30) / .30
    own = np.random.default_rng(12).normal(1, .035, 40)[(y / .30).astype(int) % 40]
    a = a * (own * (1 - .16 * step(-np.minimum(board, 1 - board), -.06, -.01)))[..., None]
    hole = np.hypot((x % 1.5) - .75, (y % 1.2) - .60)
    a = mix(a, a * .35, step(-hole, -.050, -.034))
    damp = noise(side, m, (.30, 2.6), 811, 1.0) + .8 * step(-(y % 2.4), -.9, 0)
    return picture(mix(a, a * rgb(.70, .69, .64), step(damp, .8, 2.3) * .7)).convert("RGB")


def plaster(side=1024, tone=(226, 216, 198)):
    """A villa's wall, 12 m: rough lime plaster, a little uneven, darker from the rain."""
    m = (12.0, 12.0)
    p, q = repeated("white_plaster_02", side, m, 3.0), repeated("white_rough_plaster", side, m, 2.4)
    p = p / p.mean((0, 1)) * (1 + .32 * np.clip(q / q.mean((0, 1)) - 1, -.45, .3))      # its scratches and flakes, faintly
    x, y = grid(side, m)
    a = rgb(*tone) * np.clip(1 + (p / p.mean((0, 1)) - 1) * 1.1, .5, 1.5) * (1 + .045 * noise(side, m, 2.2, 821) + .03 * noise(side, m, .25, 822, 1.0))[..., None]
    return picture(mix(a, a * rgb(.80, .77, .70), step(noise(side, m, (.35, 3.2), 823, 1.0), .7, 2.4) * .55)).convert("RGB")


def rooftile(side=1024):
    """Clay roof tiles, 5 m."""
    p = repeated("clay_roof_tiles_02", side, (5.0, 5.0), 2.5)
    grey = (p @ LUMA)[..., None]
    return picture((grey + (p - grey) * .72) * rgb(1.10, 1.02, .98) * (1 + .07 * noise(side, (5.0, 5.0), 1.6, 831))[..., None]).convert("RGB")


def cobbles(side=2048):
    """A square's floor, 12 m: granite setts between bands of flat stone."""
    m = (12.0, 12.0)
    x, y = grid(side, m)
    a = repeated("cobblestone_square", side, m, 1.0)
    a = a * (1.12 + .10 * noise(side, m, 1.7, 841) + .06 * noise(side, m, .5, 842))[..., None]
    band = np.minimum(np.abs(x % 6.0 - 3.0), np.abs(y % 6.0 - 3.0))
    slab = concrete(side, m, (186, 178, 164), 41, (1.0, 1.0), .014)
    return picture(mix(a, slab, step(-band, -.27, -.25))).convert("RGB")


def fence_steel(wide=1024, high=256):
    """A city fence's bay, 6.6 m by 1.2 m: dark bars between two rails; clear between them."""
    im = Image.new("RGBA", (wide, high), (58, 62, 66, 0))
    d = ImageDraw.Draw(im)
    k = wide / 6.6
    for q in np.arange(.06, 6.6, .132):
        d.rectangle([q * k - 3, high * .05, q * k + 3, high * .96], fill=(66, 70, 74, 255))
        d.rectangle([q * k - 3, high * .05, q * k - 2, high * .96], fill=(112, 116, 120, 255))
    for y, t in ((.12, 9), (.88, 9)):
        d.rectangle([0, high * y - t, wide, high * y + t], fill=(60, 64, 68, 255))
        d.rectangle([0, high * y - t, wide, high * y - t + 5], fill=(126, 130, 134, 255))
    return im


def fence_wood(wide=1024, high=256):
    """A country fence's bay, 6.6 m by 1.25 m: three rough rails."""
    p = photo("wood_planks", 1024)
    p = np.clip(p / p.mean((0, 1)), .4, 1.7)
    out = np.zeros((high, wide, 4), np.float32)
    x = np.arange(wide)
    for r, (at, tall, tone) in enumerate(((.16, .16, (142, 112, 82)), (.50, .15, (126, 100, 74)), (.83, .15, (134, 106, 78)))):
        bend = (4 * np.sin(x / wide * 2 * math.pi + r) + 2.5 * np.sin(x / wide * 14 * math.pi + 2 * r)) * (high / 256)
        y = np.arange(high)[:, None] - (at * high + bend[None])
        on = np.abs(y) < tall * high / 2
        grain = p[np.clip((np.arange(high)[:, None] + 260 * r) % 1024, 0, 1023), x[None] % 1024]
        shade = 1.18 - .55 * (y / (tall * high / 2) * .5 + .5)
        a = rgb(*tone) * grain * np.clip(shade, .4, 1.3)[..., None]
        out[..., :3] = np.where(on[..., None], a, out[..., :3])
        out[..., 3] = np.where(on, 255, out[..., 3])
    out[..., :3] = np.where(out[..., 3:] > 0, out[..., :3], rgb(120, 94, 68))
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")


def freight_sign(wide=2048, high=768):
    """The warehouse's name, sprayed through a stencil on old steel sheet."""
    m = (8.4, 3.15)
    side = 1024
    x, y = grid(side, m)
    a = rgb(92, 106, 114) * (1 + .10 * noise(side, m, (.05, .9), 851, .9) + .07 * noise(side, m, 1.2, 852))[..., None]
    seam = np.minimum(x % 2.1, 2.1 - x % 2.1)
    a = mix(a, a * .45, step(-seam, -.022, -.006))
    edge = np.minimum(np.minimum(x, m[0] - x), np.minimum(y, m[1] - y))
    letters = Image.new("L", (wide, high), 0)
    d = ImageDraw.Draw(letters)
    for text, cy, tall in (("WAVEBREAKER", .315, .40), ("FREIGHT", .725, .40)):
        f = fitted(BOLD, text, wide * .86, high * tall * .78)
        layer = Image.new("L", (wide, high), 0)
        q = ImageDraw.Draw(layer)
        q.text((wide / 2, high * cy), text, font=f, fill=255, anchor="mm")
        at = wide / 2 - q.textlength(text, font=f) / 2
        for ch in text:                                       # the stencil's bridges
            w = q.textlength(ch, font=f)
            cut = f.size * .055
            q.rectangle([at + w * .5 - cut / 2, 0, at + w * .5 + cut / 2, high], fill=0)
            at += w
        letters.paste(255, mask=layer)
    ink = np.asarray(letters.resize((side, side), Image.Resampling.LANCZOS), np.float32) / 255
    worn = np.clip(1 - .75 * step(noise(side, m, .10, 853, .9) + .7 * noise(side, m, .9, 854), .9, 2.2), 0, 1)
    a = mix(a, rgb(226, 220, 204) * (1 + .05 * noise(side, m, .05, 855, .8))[..., None], ink * worn)
    rust = noise(side, m, .55, 856) + .8 * noise(side, m, .11, 857, .9) + 1.6 * step(-edge, -.16, -.02) + .7 * step(-seam, -.10, -.01)
    a = mix(a, rgb(122, 72, 46) * (1 + .25 * noise(side, m, .07, 858, .8))[..., None], step(rust, 1.7, 2.8) * .85)
    r = np.hypot(np.minimum(x % 1.05, 1.05 - x % 1.05) * 1, np.minimum(np.abs(y - .10), np.abs(y - m[1] + .10)))
    a = mix(a, rgb(60, 62, 64), step(-r, -.040, -.030))
    return picture(a).convert("RGB").resize((1024, 512), Image.Resampling.LANCZOS)


def steel_crate(side=512):
    """A side of a steel case, 2.4 m: pressed ribs in a frame, a warning band, a number."""
    m = (2.4, 2.4)
    x, y = grid(side, m)
    rib = np.sin((x - .2) / 2.0 * 2 * math.pi * 7)
    a = rgb(96, 112, 104) * (1 + .20 * np.clip(rib * 2.4, -1, 1) + .09 * noise(side, m, (.02, .5), 861, .9))[..., None]
    band = (np.abs(y - 1.95) < .13)
    a = np.where(band[..., None], np.where((((x + y) * 3.2) % 1 < .5)[..., None], rgb(222, 164, 36), rgb(34, 34, 36)), a)
    edge = np.minimum(np.minimum(x, 2.4 - x), np.minimum(y, 2.4 - y))
    frame = edge < .16
    a = np.where(frame[..., None], rgb(74, 86, 82) * (1 + .5 * step(-np.abs(edge - .15), -.03, 0))[..., None], a)
    cx, cy = np.minimum(x, 2.4 - x), np.minimum(y, 2.4 - y)
    a = np.where((np.maximum(cx, cy) < .22)[..., None], rgb(58, 62, 62), a)
    a = mix(a, a * .5, step(np.hypot(cx - .11, cy - .11) * -1, -.06, -.045))
    a = mix(a, rgb(116, 68, 44), step(noise(side, m, .30, 862) + .7 * noise(side, m, .06, 863, .9) + .9 * step(-edge, -.2, 0), 1.5, 2.6) * .8)
    im = picture(a).convert("RGB")
    d = ImageDraw.Draw(im)
    d.text((side * .5, side * .36), "WB-07", font=ImageFont.truetype(BOLD, side // 7), fill=(222, 218, 204), anchor="mm")
    d.text((side * .5, side * .50), "MAX 24 000 KG", font=ImageFont.truetype(BOLD, side // 17), fill=(214, 210, 196), anchor="mm")
    return im


# The villas' doors and windows, on a sheet of four by four: name to its square.  Each fills its square.
VILLA = {n: (k % 4 * .25, k // 4 * .25, .25, .25) for k, n in enumerate((
    "shutters", "tall", "arch", "door", "glazing", "slats", "garage", "attic", "slide", "small", "balustrade", "vine", "steps", "deck", "stonewall", "hedge"))}


@lru_cache(None)
def villa_sheet():
    """The villas' windows, doors and walls' dressings: by day, and what is lit of them at night."""
    S = 512
    day, lit_ = Image.new("RGBA", (S * 4, S * 4), (0, 0, 0, 0)), Image.new("RGBA", (S * 4, S * 4), (0, 0, 0, 0))
    wood = photo("wood_planks", S)
    wood = np.clip(wood / wood.mean((0, 1)), .45, 1.7)
    stone = photo("stone_wall", S)
    stone = np.clip(stone / stone.mean((0, 1)), .35, 1.8)
    sky = lambda w, h: np.linspace(1, 0, h)[:, None, None] * rgb(126, 156, 178) + np.linspace(0, 1, h)[:, None, None] * rgb(44, 60, 70) + np.zeros((h, w, 1))
    warm = (255, 196, 122)

    def panes(d, g, box, nx, ny, frame, t=9, lit=True):
        """Glass and its bars: the sky in it by day, a warm room at night."""
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        glass = sky(w, h) * (1 + .20 * (((np.arange(w)[None] + np.arange(h)[:, None]) % (w * .9)) < w * .18))[..., None]
        d._image.paste(Image.fromarray(np.clip(glass, 0, 255).astype(np.uint8)), (x0, y0))
        d.rectangle([x0, y0, x0 + w * .16, y1], fill=(170, 164, 152))           # the curtains
        d.rectangle([x1 - w * .16, y0, x1, y1], fill=(170, 164, 152))
        if lit:
            room = np.dstack([np.clip(rgb(*warm) * (1.05 - .5 * np.linspace(0, 1, h)[:, None, None]) + np.zeros((h, w, 1)), 0, 255), np.full((h, w), 225.)])
            g._image.paste(Image.fromarray(room.astype(np.uint8), "RGBA"), (x0, y0))
        for q in (d, g) if lit else (d,):
            c = frame if q is d else (0, 0, 0, 0)
            for i in range(nx + 1):
                x = x0 + w * i / nx
                q.rectangle([x - t / 2, y0, x + t / 2, y1], fill=c)
            for j in range(ny + 1):
                y = y0 + h * j / ny
                q.rectangle([x0, y - t / 2, x1, y + t / 2], fill=c)
    for name, (u, v, _, _) in VILLA.items():
        im, gl = Image.new("RGBA", (S, S), (0, 0, 0, 0)), Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d, g = ImageDraw.Draw(im), ImageDraw.Draw(gl)
        surround = (206, 194, 170)
        if name in ("shutters", "small"):
            d.rectangle([118, 20, 394, 492], fill=surround + (255,))
            panes(d, g, (142, 48, 370, 456), 2, 3 if name == "shutters" else 2, (238, 234, 224))
            d.rectangle([104, 456, 408, 492], fill=(188, 176, 152))
            for x0, x1 in ((8, 124), (388, 504)):
                d.rectangle([x0, 40, x1, 464], fill=(58, 92, 88))
                for y in range(62, 446, 15):
                    d.rectangle([x0 + 14, y, x1 - 14, y + 8], fill=(84, 124, 118))
                    d.rectangle([x0 + 14, y + 8, x1 - 14, y + 11], fill=(32, 54, 52))
        elif name == "tall":
            d.rectangle([40, 0, 472, 511], fill=surround + (255,))
            panes(d, g, (72, 40, 440, 511), 4, 5, (240, 236, 226))
            d.rectangle([250, 40, 262, 511], fill=(222, 218, 206))
        elif name in ("arch", "door"):
            d.pieslice([40, 0, 472, 432], 180, 360, fill=surround + (255,))
            d.rectangle([40, 216, 472, 511], fill=surround + (255,))
            if name == "arch":
                panes(d, g, (76, 40, 436, 511), 3, 4, (92, 66, 46))
                keep = Image.new("L", (S, S), 0)
                k = ImageDraw.Draw(keep)
                k.pieslice([76, 36, 436, 396], 180, 360, fill=255), k.rectangle([76, 216, 436, 511], fill=255)
                ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
                r = ImageDraw.Draw(ring)
                r.pieslice([40, 0, 472, 432], 180, 360, fill=surround + (255,)), r.rectangle([40, 216, 472, 511], fill=surround + (255,))
                im = Image.composite(im, ring, keep)
                gl = Image.composite(gl, Image.new("RGBA", (S, S), (0, 0, 0, 0)), keep)
            else:
                body = Image.fromarray(np.clip(rgb(122, 76, 48) * np.transpose(wood, (1, 0, 2)), 0, 255).astype(np.uint8)).convert("RGBA")
                keep = Image.new("L", (S, S), 0)
                k = ImageDraw.Draw(keep)
                k.pieslice([82, 42, 430, 390], 180, 360, fill=255), k.rectangle([82, 216, 430, 511], fill=255)
                im.paste(body, mask=keep)
                d = ImageDraw.Draw(im)
                d.rectangle([251, 60, 261, 511], fill=(52, 32, 22))
                for x0 in (112, 282):
                    for y0, y1 in ((190, 320), (350, 490)):
                        d.rectangle([x0, y0, x0 + 118, y1], outline=(66, 40, 26), width=8)
                d.ellipse([266, 340, 284, 358], fill=(214, 180, 96))
        elif name in ("glazing", "slide"):
            d.rectangle([0, 0, 511, 511], fill=(48, 50, 54))
            panes(d, g, (14, 14, 498, 498), 3 if name == "glazing" else 2, 1, (48, 50, 54), 16)
        elif name in ("slats", "deck", "garage"):
            tone = {"slats": (150, 104, 66), "deck": (142, 116, 88), "garage": (196, 190, 178)}[name]
            q = np.transpose(wood, (1, 0, 2)) if name == "slats" else wood
            a = rgb(*tone) * q
            n = np.arange(S) % (32 if name != "garage" else 64)
            gap = (n < (4 if name != "garage" else 5)).astype(np.float32)
            a = a * (1 - .7 * (gap[None, :, None] if name == "slats" else gap[:, None, None]))
            im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")
        elif name == "attic":
            d.polygon([(60, 511), (60, 240), (256, 60), (452, 240), (452, 511)], fill=surround + (255,))
            panes(d, g, (140, 250, 372, 480), 2, 2, (238, 234, 224))
        elif name == "balustrade":
            d.rectangle([0, 40, 511, 110], fill=(214, 204, 184)), d.rectangle([0, 440, 511, 511], fill=(200, 190, 170))
            for k in range(8):
                x = 32 + k * 64
                d.polygon([(x - 13, 110), (x + 13, 110), (x + 10, 170), (x + 23, 290), (x + 21, 350), (x + 9, 400), (x + 16, 440), (x - 16, 440), (x - 9, 400), (x - 21, 350), (x - 23, 290), (x - 10, 170)], fill=(208, 198, 178))
                d.polygon([(x + 4, 110), (x + 13, 110), (x + 10, 170), (x + 23, 290), (x + 21, 350), (x + 9, 400), (x + 16, 440), (x + 5, 440)], fill=(160, 150, 132))
        elif name in ("vine", "hedge"):
            rng = np.random.default_rng(3 if name == "vine" else 4)
            if name == "hedge":
                d.rectangle([0, 0, 511, 511], fill=(44, 62, 32))
            for _ in range(2600):
                x, y = rng.uniform(0, 512), rng.uniform(0, 512)
                if name == "vine" and y > 200 + 170 * math.sin(x / 60) + 120 * rng.random():
                    continue
                r = rng.uniform(6, 13)
                c = ((66, 96, 44), (84, 116, 52), (52, 78, 38), (104, 132, 64), (198, 62, 128))[int(rng.choice(5, p=(.32, .26, .24, .12, .06) if name == "vine" else (.36, .24, .30, .10, 0)))]
                d.ellipse([x - r, y - r * .7, x + r, y + r * .7], fill=c)
        elif name == "steps":
            for k in range(6):
                y = k * 86
                d.rectangle([0, y, 511, y + 30], fill=(214, 206, 188)), d.rectangle([0, y + 30, 511, y + 86], fill=(156, 146, 128))
        else:
            im = Image.fromarray(np.clip(rgb(158, 140, 118) * stone, 0, 255).astype(np.uint8)).convert("RGBA")
        at = (round(u * S * 4), round(v * S * 4))
        day.paste(im, at), lit_.paste(gl, at)
    half = lambda im: im.resize((1024, 1024), Image.Resampling.LANCZOS)
    a = np.asarray(half(day)).copy()                          # (the colour runs on under what is cut out: no dark rim)
    a[a[..., 3] == 0, :3] = (150, 140, 122)
    return Image.fromarray(a, "RGBA"), half(lit_)


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for name, (make, side, _) in track_pictures().items():
        make(min(side, 512)).save(folder / f"{name}.png")
    day, glow = neon()
    day.save(folder / "neon.png"), glow.save(folder / "neon_glow.png")
    day, glow = bars()
    day.save(folder / "bars.png"), glow.save(folder / "bars_glow.png")
    boards().save(folder / "boards.png")
    for name in ("iron", "cast", "plaster", "rooftile", "cobbles", "fence_steel", "fence_wood", "freight_sign", "steel_crate"):
        globals()[name]().save(folder / f"{name}.png")
    day, glow = villa_sheet()
    day.save(folder / "villa.png"), glow.save(folder / "villa_glow.png")
    containers().save(folder / "containers.png"), crate().save(folder / "crate.png"), palette().save(folder / "palette.png"), shed().save(folder / "shed.png"), ground_city().save(folder / "ground_city.png")
    for h in HOUSES:
        for part in ("base", "mid", "top"):
            lit_windows(h, part, 0).save(folder / f"lit_{h}_{part}.png")


if __name__ == "__main__":
    main()
