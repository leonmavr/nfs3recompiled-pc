#!/usr/bin/env python3
"""The picture of the port's 3D trees (assets/trees/): leaf clusters and bark.

    python3 tools/generate_tree_atlas.py [OUT.png]

One 1024 x 1024 RGBA picture: five clusters of leaves, each a cut-out (its
alpha 0 or 1 but at the leaves' anti-aliased edges), and a strip of bark.  The
leaves' colours are Hometown's autumn tree's own (gamedata/tracks/trk000,
tr000.qfs #165: its solid texels from (74, 41, 16) to (123, 90, 49), mean
(99, 64, 34)), some a little redder and some yellower.  The colour of every
see-through texel is its nearest leaf's, spread out (dilate), so a filtered or
smaller level of the picture never takes a black or pink fringe from round the
leaves -- the halo a cut-out gets.  The rectangles (RECTS) are the ones
tools/make_tree3d.py lays on the cards; both read them from here.
"""
import math
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SIDE = 1024
SUPER = 2                       # drawn at twice the size, then made smaller: soft edges
# name: (x0, y0, x1, y1) in the picture's texels, y down
RECTS = {
    "leaves0": (0, 0, 512, 512),
    "leaves1": (512, 0, 1024, 512),
    "leaves2": (0, 512, 512, 1024),
    "leaves3": (512, 512, 768, 768),
    "leaves4": (512, 768, 768, 1024),
    "bark": (768, 512, 1024, 1024),
}
MARGIN = 10                     # texels kept clear inside each leaf rectangle
LEAF_DARK = np.array((74, 41, 16), float)
LEAF_MID = np.array((99, 64, 34), float)
LEAF_LIGHT = np.array((128, 92, 48), float)
LEAF_RED = np.array((112, 48, 22), float)
LEAF_YELLOW = np.array((132, 104, 44), float)
TWIG = (58, 44, 34)
BARK = np.array((78, 64, 52), float)
SEED = 1977


def leaf_outline(cx, cy, length, width, angle):
    """A leaf: a pointed oval along `angle`, its stalk end at (cx, cy)."""
    points = []
    for k in range(13):
        t = k / 12.0
        half = width * math.sin(math.pi * t) ** 0.8 * (1.0 - 0.25 * t)
        points.append((t * length, half))
    for k in range(12, -1, -1):
        t = k / 12.0
        half = width * math.sin(math.pi * t) ** 0.8 * (1.0 - 0.25 * t)
        points.append((t * length, -half))
    c, s = math.cos(angle), math.sin(angle)
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in points]


def cluster(draw, rect, rng):
    """Leaves on twigs filling an irregular round blob inside rect."""
    x0, y0, x1, y1 = (v * SUPER for v in rect)
    m = MARGIN * SUPER
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    r = min(x1 - x0, y1 - y0) / 2 - m
    # The blob: a few circles round the middle, never past the rectangle.
    lobes = [(cx, cy + 0.1 * r, 0.62 * r)]
    for _ in range(6):
        a = rng.uniform(0, 2 * math.pi)
        d = rng.uniform(0.25, 0.45) * r
        lobes.append((cx + d * math.cos(a), cy + d * math.sin(a), rng.uniform(0.35, 0.5) * r))

    def inside(x, y):
        return any((x - lx) ** 2 + (y - ly) ** 2 < lr ** 2 for lx, ly, lr in lobes)

    # Twigs from below the middle out to the lobes.
    base = (cx + rng.uniform(-0.1, 0.1) * r, cy + 0.95 * r)
    for lx, ly, _ in lobes:
        draw.line([base, (lx, ly)], fill=TWIG + (255,), width=max(2, int(0.022 * r)))
    leaves = []
    size = r / 12.0
    count = int(1500 * (r / (246 * SUPER)) ** 2) + 120
    while len(leaves) < count:
        x, y = rng.uniform(cx - r, cx + r), rng.uniform(cy - r, cy + r)
        if not inside(x, y):
            continue
        # How deep in the cluster, 0 at its edge: inner leaves darker, drawn first.
        edge = min(math.hypot(x - lx, y - ly) / lr for lx, ly, lr in lobes)
        depth = 1.0 - edge
        leaves.append((depth, x, y))
    leaves.sort(key=lambda v: -v[0])
    for depth, x, y in leaves:
        shade = rng.random()
        colour = LEAF_DARK + (LEAF_LIGHT - LEAF_DARK) * (0.35 + 0.65 * shade) * (1.0 - 0.55 * depth)
        tint = rng.random()
        if tint < 0.2:
            colour = colour * 0.6 + LEAF_RED * 0.4 * (colour.mean() / LEAF_MID.mean())
        elif tint > 0.8:
            colour = colour * 0.6 + LEAF_YELLOW * 0.4 * (colour.mean() / LEAF_MID.mean())
        # Lit from above: the top of the cluster a little lighter.
        colour = colour * (1.0 + 0.18 * (cy - y) / r)
        length = size * rng.uniform(0.8, 1.25)
        angle = rng.uniform(0, 2 * math.pi)
        fill = tuple(int(max(0, min(255, v))) for v in colour) + (255,)
        draw.polygon(leaf_outline(x, y, length, length * 0.42, angle), fill=fill)


def bark(image, rect, rng):
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    noise = np.zeros((h, w))
    # Fibres along the trunk (y), cracks across a few of them.
    for scale, weight in ((2, 0.5), (6, 0.3), (18, 0.2)):
        cols = rng.normal(size=(max(2, h // (scale * 8)), max(2, w // scale)))
        small = Image.fromarray(((cols - cols.min()) / np.ptp(cols) * 255).astype(np.uint8))
        noise += weight * np.asarray(small.resize((w, h), Image.BICUBIC), float) / 255.0
    noise = (noise - noise.mean()) / noise.std()
    shade = 1.0 + 0.16 * noise
    rgb = np.clip(BARK[None, None, :] * shade[..., None], 0, 255)
    part = np.dstack([rgb, np.full((h, w), 255.0)]).astype(np.uint8)
    image[y0:y1, x0:x1] = part


def dilate(rgba, rounds=48):
    """Each see-through texel takes its solid neighbours' colour, round by round."""
    rgb = rgba[..., :3].astype(float)
    solid = rgba[..., 3] > 0
    weight = solid.astype(float)
    acc = rgb * weight[..., None]
    for _ in range(rounds):
        if weight.all():
            break
        s = np.zeros_like(acc)
        n = np.zeros_like(weight)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            s += np.roll(np.roll(acc, dy, 0), dx, 1)
            n += np.roll(np.roll(weight > 0, dy, 0), dx, 1)
        fill = (weight == 0) & (n > 0)
        new = np.zeros_like(acc)
        new[fill] = s[fill] / n[fill][:, None]
        acc = np.where(fill[..., None], new, acc)
        weight = np.where(fill, 1.0, weight)
    out = rgba.copy()
    out[..., :3] = np.clip(np.where(weight[..., None] > 0, acc, LEAF_MID), 0, 255).astype(np.uint8)
    return out


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "assets" / "trees" / "autumn_tree.png"
    rng = random.Random(SEED)
    big = Image.new("RGBA", (SIDE * SUPER, SIDE * SUPER), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)
    for name, rect in RECTS.items():
        if name.startswith("leaves"):
            cluster(draw, rect, rng)
    small = big.resize((SIDE, SIDE), Image.LANCZOS)
    rgba = np.asarray(small).copy()
    # Alpha to a cut-out with a texel of soft edge (the game tests it at 0.5).
    a = rgba[..., 3].astype(float) / 255.0
    rgba[..., 3] = (np.clip((a - 0.5) * 3.0 + 0.5, 0, 1) * 255).astype(np.uint8)
    rgba = dilate(rgba)
    bark(rgba, RECTS["bark"], np.random.default_rng(SEED))
    Image.fromarray(rgba).save(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
