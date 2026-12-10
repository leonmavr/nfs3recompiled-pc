#!/usr/bin/env python3
"""Generate the flying leaves' sprites: the atlas the game loads.

Eight leaves, plain and a little stylised, each in a tile of its own, packed
into assets/leaves/leaf-atlas.png (the game's side is the particles' kLeaf in
src/lib/thrashrenderer.cpp; its `leaves::kColumns`, `kRows` must match COLUMNS
and ROWS here).  `--preview` also writes them enlarged and coloured as the game
colours them, for a look.

    python3 tools/generate_leaves.py [--preview sheet.png]

Each leaf lies along its tile's up, its stem at the bottom, inside the circle
the tile's quad is cut to (the particle shader discards outside radius 1).  Its
midrib is bent (BEND) and its blade twisted (TWIST: one half lit, the other in
shade), as a fallen leaf is, curled at its edges.  The game colours them, so
the atlas holds no colour of its own, only four channels to colour by:

    R  the light on it: 0 dark to 1 lit (veins, edges, twist, curl, crumples)
    G  how brown it turns first: its rim, its tip and a few spots (0 none, 1 first)
    B  the stem and the midrib (0 blade, 1 stem): browner and darker
    A  how much of the texel is leaf
"""

import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image


TILE = 128            # a leaf's tile, texels
COLUMNS, ROWS = 4, 2  # the atlas: COLUMNS x ROWS tiles
SUPER = 4             # drawn at SUPER times the size and averaged down: smooth edges
BASE, TIP = -0.62, 0.90   # where the blade starts and ends along the tile's up (-1 .. 1)
STEM_END = -0.93          # and where the stem ends, below the blade
STEM_WIDTH = 0.016        # half its width at the blade
LIGHT = 0.80              # the blade's light, before the shading


def grid():
    n = TILE * SUPER
    a = (np.arange(n) + 0.5) / n * 2.0 - 1.0
    x, y = np.meshgrid(a, -a)   # y up
    return x, y


def value_noise(seed, cells, x, y):
    """Smooth noise in -1..1 over the tile's (-1..1) coordinates."""
    rng = np.random.default_rng(seed)
    lattice = rng.random((cells + 2, cells + 2)) * 2.0 - 1.0
    gx = (x * 0.5 + 0.5) * cells
    gy = (y * 0.5 + 0.5) * cells
    i0 = np.clip(np.floor(gx).astype(int), 0, cells)
    j0 = np.clip(np.floor(gy).astype(int), 0, cells)
    fx = gx - np.floor(gx)
    fy = gy - np.floor(gy)
    fx = fx * fx * (3 - 2 * fx)
    fy = fy * fy * (3 - 2 * fy)
    a = lattice[j0, i0] * (1 - fx) + lattice[j0, i0 + 1] * fx
    b = lattice[j0 + 1, i0] * (1 - fx) + lattice[j0 + 1, i0 + 1] * fx
    return a * (1 - fy) + b * fy


# ------------------------------------------------------------------ the leaves
#
# A blade leaf is a width along its midrib: t from 0 (the base) to 1 (the tip),
# the midrib bent sideways by `bend` (t squared), the blade `width(t)` either
# side of it (`right` scales the right half: an elm's lopsided base).  A maple
# is drawn round a centre instead (polar, its lobes).

def oval(t):        # beech: an even oval, pointed a little, fine teeth
    return 0.40 * np.sin(np.pi * t) ** 0.75 * (1 - 0.22 * t) * (1 + 0.035 * np.sin(t * np.pi * 18))


def willow(t):      # long and narrow
    return 0.15 * np.sin(np.pi * t) ** 0.9


def birch(t):       # broad near its base, a long point, double teeth
    return 1.75 * 0.42 * t ** 0.55 * (1 - t) ** 0.95 * (1 + 0.06 * np.abs(np.sin(t * np.pi * 22)))


def oak(t):         # round lobes down both sides
    lobes = 0.70 + 0.30 * np.abs(np.sin(t * np.pi * 4.5 + 0.4)) ** 0.6
    return 0.38 * np.sin(np.pi * t) ** 0.65 * lobes


def linden(t):      # a heart: wide at its base, a short point
    return 0.44 * np.sin(np.pi * np.clip(t, 0, 1) ** 0.62) ** 0.8 * (1 - 0.3 * t ** 3)


def elm(t):         # an oval with coarse teeth; one side of its base shorter
    return 0.36 * np.sin(np.pi * t) ** 0.8 * (1 + 0.07 * np.abs(np.sin(t * np.pi * 14)))


def curled(t):      # a dry one: an oval, strongly bent and crumpled
    return 0.33 * np.sin(np.pi * t) ** 0.7


LEAVES = [
    # name, width, bend, twist, right half's share, crumple, seed
    ("beech", oval, 0.18, 0.22, 1.0, 0.0, 3),
    ("willow", willow, 0.42, 0.30, 1.0, 0.0, 5),
    ("birch", birch, -0.20, -0.25, 1.0, 0.05, 7),
    ("oak", oak, 0.12, 0.18, 1.0, 0.08, 11),
    ("maple", None, 0.10, -0.20, 1.0, 0.06, 13),
    ("linden", linden, -0.25, 0.24, 1.0, 0.0, 17),
    ("elm", elm, 0.30, -0.22, 0.82, 0.05, 19),
    ("curled", curled, 0.85, 0.40, 1.0, 0.35, 23),
]


def blade_leaf(width, bend, twist, right, crumple, seed):
    x, y = grid()
    t = (y - BASE) / (TIP - BASE)
    mid = bend * 0.35 * np.clip(t, 0, 1) ** 2       # the midrib, bent
    xr = x - mid                                     # across, from the midrib
    # The base: the right half starts higher up the midrib for a lopsided one,
    # its outline squeezed into what is left, so its edge stays smooth.
    start = np.where(xr >= 0, (1 - right) * 0.5, 0.0)
    ts = (t - start) / (1 - start)
    w = width(np.clip(ts, 1e-4, 1 - 1e-4))
    half = np.where(xr >= 0, w * (0.5 + 0.5 * right), w)
    blade = (ts > 0) & (t < 1) & (np.abs(xr) < half)
    if width is linden:
        blade &= ~((t < 0.12) & (np.abs(xr) < (0.12 - t) * 1.1))   # the heart's notch
    across = np.clip(np.abs(xr) / np.maximum(half, 1e-4), 0, 1)
    return x, y, t, xr, across, blade, mid


def maple_leaf(bend, seed):
    x, y = grid()
    cy = -0.22
    dx, dy = x, y - cy
    r = np.hypot(dx, dy)
    phi = np.arctan2(dx, dy)                          # 0 straight up
    lobes = np.abs(np.cos(phi * 2.5)) ** 0.55         # five lobes, pointed
    teeth = 1 + 0.06 * np.abs(np.sin(phi * 17))
    reach = 0.66 * (0.42 + 0.58 * lobes) * teeth
    reach = np.where(np.abs(phi) > 2.35, 0.0, reach)  # the base's gap, the stem in it
    blade = r < reach
    t = np.clip((y - BASE) / (TIP - BASE), 0, 1)
    xr = x - bend * 0.2 * t ** 2
    across = np.clip(r / np.maximum(reach, 1e-4), 0, 1)
    return x, y, t, xr, across, blade, np.zeros_like(x), phi, r


def shade_leaf(index):
    name, width, bend, twist, right, crumple, seed = LEAVES[index]
    if name == "maple":
        x, y, t, xr, across, blade, mid, phi, r = maple_leaf(bend, seed)
    else:
        x, y, t, xr, across, blade, mid = blade_leaf(width, bend, twist, right, crumple, seed)
    side = np.sign(xr)
    # The light: lit in its middle, darker to its edge (curling away), one half
    # lit and the other in shade (its twist), a little crumpled.
    light = np.full_like(x, LIGHT)
    light *= 1 - 0.22 * across ** 2.2
    light *= 1 + twist * side * across
    light *= 1 + crumple * value_noise(seed, 9, x, y) + 0.04 * value_noise(seed + 1, 20, x, y)
    # Veins: the midrib, and side veins running out and up from it.
    if name == "maple":
        vein_angle = np.abs(np.sin(phi * 2.5))       # one vein down each lobe
        veins = (vein_angle < 0.05 + 0.02 * (1 - across)) & (across < 0.85)
        midrib = veins
    else:
        midrib = np.abs(xr) < 0.016 * (1 - 0.6 * np.clip(t, 0, 1)) + 0.004
        s = np.clip(t, 0, 1) * 9.0 - np.abs(xr) * 7.0
        veins = (np.abs(s - np.round(s)) < 0.06) & (across < 0.85) & (across > 0.08)
    light = np.where(veins, light * 0.86, light)
    light = np.where(midrib, light * 0.8 + 0.08, light)
    # Brown first at its rim, its tip and a few spots.
    spots = np.clip(value_noise(seed + 2, 7, x, y) * 2.2 - 1.2, 0, 1)
    brown = np.clip(across ** 4 * 1.1 + np.clip(t - 0.82, 0, 1) * 3.0 + spots, 0, 1)
    # The stem: on from the midrib's base, thin, a little bent.
    stem_t = np.clip((BASE - y) / (BASE - STEM_END), 0, 1)
    stem_x = (0.0 if name == "maple" else bend * 0.35 * 0.0) + bend * 0.06 * stem_t ** 2
    stem = (y < BASE + 0.03) & (y > STEM_END) & (np.abs(x - stem_x) < STEM_WIDTH * (1 - 0.45 * stem_t) + 0.004)
    if name == "maple":
        stem = (y < -0.22) & (y > STEM_END) & (np.abs(x - stem_x) < STEM_WIDTH * (1 - 0.45 * stem_t) + 0.004)
    cover = blade | stem
    # Inside the tile's circle, always: the shader cuts its quad there.
    cover &= np.hypot(x, y) < 0.97
    r_ch = np.where(stem & ~blade, 0.62, np.clip(light, 0, 1))
    g_ch = np.where(stem & ~blade, 1.0, brown)
    b_ch = np.where(stem & ~blade, 1.0, np.where(midrib, 0.6, 0.0))
    a_ch = cover.astype(np.float32)
    channels = np.stack([r_ch * a_ch, g_ch * a_ch, b_ch * a_ch, a_ch], axis=-1)
    # Averaged down: the edges smooth; colour kept straight where there is leaf.
    n = TILE
    small = channels.reshape(n, SUPER, n, SUPER, 4).mean(axis=(1, 3))
    alpha = small[..., 3:4]
    rgb = np.where(alpha > 1e-4, small[..., :3] / np.maximum(alpha, 1e-4), 0.0)
    return np.concatenate([rgb, alpha], axis=-1)


def atlas():
    sheet = np.zeros((ROWS * TILE, COLUMNS * TILE, 4), np.float32)
    for index in range(COLUMNS * ROWS):
        col, row = index % COLUMNS, index // COLUMNS
        sheet[row * TILE:(row + 1) * TILE, col * TILE:(col + 1) * TILE] = shade_leaf(index)
    return Image.fromarray((np.clip(sheet, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")


# ------------------------------------------------------------------ the preview
#
# As the shader colours them (thrashrenderer.cpp, kLeaf): the leaf's colour --
# green to brown, the game's pick for each leaf -- browned further where G says
# by its age, the stem browner, all times the light in R.

PALETTE = [(0.33, 0.52, 0.16), (0.58, 0.62, 0.18), (0.82, 0.66, 0.16), (0.80, 0.42, 0.12),
           (0.55, 0.22, 0.10), (0.42, 0.30, 0.17)]
DRY = np.array((0.42, 0.27, 0.14))


def colour(texels, tint, age):
    rgb, a = texels[..., :3], texels[..., 3:4]
    light, brown, stem = rgb[..., 0:1], rgb[..., 1:2], rgb[..., 2:3]
    tint = np.array(tint)
    c = tint + (DRY - tint) * np.clip(brown * (0.35 + age), 0, 1)
    c = c + (DRY * 0.8 - c) * stem * 0.7
    c = c * (0.35 + 0.85 * light)
    return np.concatenate([np.clip(c, 0, 1), a], axis=-1)


def preview(sheet_path, path):
    texels = np.asarray(Image.open(sheet_path), np.float32) / 255.0
    scale = 2
    pad = 12
    rows = len(PALETTE)
    cols = COLUMNS * ROWS
    w = cols * (TILE * scale + pad) + pad
    h = rows * (TILE * scale + pad) + pad + 40
    canvas = np.zeros((h, w, 3), np.float32)
    canvas[:] = (0.30, 0.31, 0.30)
    for ci, tint in enumerate(PALETTE):
        for index in range(cols):
            col, row = index % COLUMNS, index // COLUMNS
            tile = texels[row * TILE:(row + 1) * TILE, col * TILE:(col + 1) * TILE]
            coloured = colour(tile, tint, 0.15 + 0.12 * ((index + ci) % 4))
            big = np.kron(coloured, np.ones((scale, scale, 1)))
            y0 = pad + 40 + ci * (TILE * scale + pad)
            x0 = pad + index * (TILE * scale + pad)
            region = canvas[y0:y0 + TILE * scale, x0:x0 + TILE * scale]
            a = big[..., 3:4]
            region[:] = region * (1 - a) + big[..., :3] * a
    image = Image.fromarray((canvas * 255 + 0.5).astype(np.uint8), "RGB")
    try:
        from PIL import ImageDraw
        draw = ImageDraw.Draw(image)
        for index, leaf in enumerate(LEAVES):
            draw.text((pad + index * (TILE * scale + pad) + 6, 14), leaf[0], fill=(235, 235, 235))
    except Exception:
        pass
    image.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "assets/leaves/leaf-atlas.png"))
    parser.add_argument("--preview", help="also write the leaves enlarged and coloured here")
    args = parser.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    atlas().save(out)
    print(f"{out}: {COLUMNS * TILE}x{ROWS * TILE}, {COLUMNS * ROWS} leaves")
    if args.preview:
        preview(out, args.preview)
        print(f"{args.preview}: the preview")


if __name__ == "__main__":
    main()
