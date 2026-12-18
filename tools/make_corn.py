#!/usr/bin/env python3
"""Hometown's corn in 3D (assets/trees/corn_row.mesh, corn.png): a patch of a
corn field, drawn by src/lib/thrashmodels.cpp along the game's flat corn cards
(trk000, tr000.qfs #74) in place of them ("row" in assets/trees/models.txt).

    python3 tools/make_corn.py

Made here, not downloaded: each plant is a few strips, so the picture and the
mesh are the port's own.  The patch is a slot of field ROW_LENGTH long (x from
-1 to 1, the run of the card; the renderer draws one every ROW_LENGTH metres
along it, turned half of them end for end), ROWS rows deep front to back
(z, metres, about the card's plane), PLANTS plants a row, staggered from row to
row; y from 0 (the ground) to 1 (the tallest plant; times the plant height the
renderer takes from the game's card).  Each plant: a stalk (a tapering
three-sided prism), LEAVES leaves rising and arching over, alternate sides, at
two or three bends each; near only (lod 1, kNearPixels) NEAR_LEAVES more,
the tassel at the top and an ear.  The plants differ in height, lean and turn
(seeded: the same patch every time).

The picture (256 x 256): the leaves' strip (left half, along v: base to tip,
across u: edge, midrib, edge) in the game's corn's dry yellow-green, browner to
the tips and edges; the stalk; the tassel; the ear's husk.  Shade: darker low
and in the middle row, as in a field, times the game's light on its card.

    nfs3-model 1
    v x y z u v shade
    t a b c lod
"""
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "trees"
ROW_LENGTH = 2.0           # m: the patch's run (x from -1 to 1 is this)
ROWS = (-0.33, 0.0, 0.33)  # m: the rows, front to back
PLANTS = 6                 # a row, in the patch
DESIGN_HEIGHT = 1.9        # m: the plant height the shapes are made for (y is a share of the drawn height)
LEAVES = 7                 # each plant's, always drawn
NEAR_LEAVES = 3            # and near only
SEED = 74

# The picture's regions (u from, u to, v from, v to).
LEAF = (0.02, 0.48, 0.01, 0.99)
STALK = (0.52, 0.73, 0.01, 0.99)
TASSEL = (0.77, 0.98, 0.01, 0.48)
EAR = (0.77, 0.98, 0.52, 0.99)


class Mesh:
    def __init__(self):
        self.v = []
        self.t = []

    def vertex(self, x, y, z, u, v, shade):
        self.v.append((x, y, z, u, v, min(1.5, max(0.2, shade))))
        return len(self.v) - 1

    def tri(self, a, b, c, lod):
        self.t.append((a, b, c, lod))

    def write(self, path):
        lines = ["nfs3-model 1", "# Hometown's corn field patch: tools/make_corn.py"]
        lines += ["v %.4f %.4f %.4f %.4f %.4f %.3f" % v for v in self.v]
        lines += ["t %d %d %d %d" % t for t in self.t]
        path.write_text("\n".join(lines) + "\n")


def region(r, u, v):
    return r[0] + (r[1] - r[0]) * u, r[2] + (r[3] - r[2]) * v


def to_y(metres):
    return metres / DESIGN_HEIGHT


def strip(mesh, centre, side, widths, uvr, shades, lod):
    """A strip along points `centre` (x, y in metres, z), `side` its
    sideways unit (horizontal), widths at each point (0: a tip)."""
    rows = []
    n = len(centre)
    for i, (p, w, s) in enumerate(zip(centre, widths, shades)):
        v = i / (n - 1)
        if w <= 0:
            u, vv = region(uvr, 0.5, v)
            rows.append((mesh.vertex(p[0], to_y(p[1]), p[2], u, vv, s),))
            continue
        ua, va = region(uvr, 0.0, v)
        ub, vb = region(uvr, 1.0, v)
        rows.append((mesh.vertex(p[0] - side[0] * w, to_y(p[1]), p[2] - side[1] * w, ua, va, s),
                     mesh.vertex(p[0] + side[0] * w, to_y(p[1]), p[2] + side[1] * w, ub, vb, s)))
    for a, b in zip(rows, rows[1:]):
        if len(a) == 2 and len(b) == 2:
            mesh.tri(a[0], a[1], b[1], lod)
            mesh.tri(a[0], b[1], b[0], lod)
        elif len(a) == 2:
            mesh.tri(a[0], a[1], b[0], lod)
        elif len(b) == 2:
            mesh.tri(a[0], b[1], b[0], lod)


def plant(mesh, rnd, x0, z0, row_shade):
    tall = rnd.uniform(0.82, 1.0) * DESIGN_HEIGHT
    lean = (rnd.uniform(-0.05, 0.05), rnd.uniform(-0.05, 0.05))
    turn = rnd.uniform(0, math.tau)
    top = tall * 0.9

    def at(height):   # the stalk's middle at a height
        f = height / tall
        return x0 + lean[0] * f * f, z0 + lean[1] * f * f

    def shade(height):
        return row_shade * (0.6 + 0.5 * height / tall)

    # The stalk: three sides, tapering, one segment (lod 0).
    base, tip = 0.022, 0.009
    ring = []
    for height, r in ((0.0, base), (top, tip)):
        cx, cz = at(height)
        ring.append([(cx + r * math.cos(turn + k * math.tau / 3), height, cz + r * math.sin(turn + k * math.tau / 3))
                     for k in range(3)])
    for k in range(3):
        a0, a1 = ring[0][k], ring[0][(k + 1) % 3]
        b0, b1 = ring[1][k], ring[1][(k + 1) % 3]
        ids = []
        for p, u, v in ((a0, 0, 1), (a1, 1, 1), (b0, 0, 0), (b1, 1, 0)):
            uu, vv = region(STALK, u, v)
            ids.append(mesh.vertex(p[0], to_y(p[1]), p[2], uu, vv, shade(p[1]) * (0.85 + 0.1 * k)))
        mesh.tri(ids[0], ids[1], ids[3], 0)
        mesh.tri(ids[0], ids[3], ids[2], 0)

    # The leaves: alternate sides, rising then arching over.
    count = LEAVES + NEAR_LEAVES
    for i in range(count):
        near = i >= LEAVES
        f = (i + 0.5) / count if not near else rnd.uniform(0.2, 0.8)
        h = tall * (0.1 + 0.72 * f)
        azim = turn + (math.pi if i % 2 else 0.0) + rnd.uniform(-0.5, 0.5)
        length = rnd.uniform(0.6, 0.85) * (1.15 - 0.45 * abs(f - 0.4))
        rise = rnd.uniform(0.7, 1.0)
        droop = rnd.uniform(0.45, 0.8)
        d = (math.cos(azim), math.sin(azim))
        side = (-d[1], d[0])
        cx, cz = at(h)
        steps = 3 if near else 2
        centre, widths, shades = [], [], []
        for s in range(steps + 1):
            u = s / steps
            out = length * 0.85 * u
            up = length * (rise * u - droop * u * u)
            centre.append((cx + d[0] * out, h + up, cz + d[1] * out))
            widths.append(0.0 if s == steps else 0.06 * (1 - u) ** 0.5 + 0.014)
            shades.append(shade(h + up) * (1.05 if s else 0.9))
        strip(mesh, centre, side, widths, LEAF, shades, 1 if near else 0)

    # Near only: the tassel and an ear.
    cx, cz = at(top)
    for k in range(3):
        azim = turn + k * math.tau / 3 + rnd.uniform(-0.3, 0.3)
        d = (math.cos(azim), math.sin(azim))
        reach = rnd.uniform(0.12, 0.22)
        centre = [(cx, top, cz), (cx + d[0] * reach * 0.5, top + 0.14, cz + d[1] * reach * 0.5),
                  (cx + d[0] * reach, top + 0.16, cz + d[1] * reach)]
        strip(mesh, centre, (-d[1], d[0]), (0.012, 0.009, 0.0), TASSEL, [shade(top) * 1.1] * 3, 1)
    he = tall * rnd.uniform(0.4, 0.5)
    ex, ez = at(he)
    azim = turn + math.pi / 2
    d = (math.cos(azim), math.sin(azim))
    centre = [(ex, he, ez), (ex + d[0] * 0.07, he + 0.12, ez + d[1] * 0.07), (ex + d[0] * 0.1, he + 0.24, ez + d[1] * 0.1)]
    strip(mesh, centre, (-d[1], d[0]), (0.02, 0.03, 0.0), EAR, [shade(he)] * 3, 1)


def picture(path):
    side = 256
    rnd = np.random.default_rng(SEED)
    img = np.zeros((side, side, 4), np.float32)
    img[..., 3] = 255
    u = (np.arange(side) + 0.5) / side
    U, V = np.meshgrid(u, u)

    def paint(r, fn):
        x0, x1 = int(r[0] * side) - 2, int(r[1] * side) + 2
        y0, y1 = int(r[2] * side) - 2, int(r[3] * side) + 2
        x0, y0 = max(x0, 0), max(y0, 0)
        uu = (U[y0:y1, x0:x1] - r[0]) / (r[1] - r[0])
        vv = (V[y0:y1, x0:x1] - r[2]) / (r[3] - r[2])
        img[y0:y1, x0:x1, :3] = fn(np.clip(uu, 0, 1), np.clip(vv, 0, 1))

    def noise(shape, scale):
        n = rnd.normal(0, 1, shape)
        return n * scale

    def leaf(uu, vv):
        green = np.array([118, 136, 70], np.float32)
        dry = np.array([176, 160, 104], np.float32)
        across = np.abs(uu - 0.5) * 2
        dryness = np.clip(0.15 + 0.6 * vv ** 2 + 0.35 * across ** 4, 0, 1)
        c = green * (1 - dryness[..., None]) + dry * dryness[..., None]
        rib = np.exp(-((uu - 0.5) / 0.05) ** 2)[..., None]
        c = c * (1 - 0.35 * rib) + np.array([190, 182, 130], np.float32) * 0.35 * rib
        veins = 1 + 0.06 * np.sin(uu * 60)[..., None]
        return c * veins + noise(c.shape, 5)

    def stalk(uu, vv):
        c = np.array([140, 146, 88], np.float32) * (0.9 + 0.15 * np.sin(uu * math.pi))[..., None]
        node = (np.abs(((vv * 6) % 1) - 0.5) < 0.04)[..., None]
        return np.where(node, c * 0.8, c) + noise(c.shape, 4)

    def tassel(uu, vv):
        c = np.array([190, 166, 98], np.float32) * (0.9 + 0.2 * (np.sin(vv * 40) > 0))[..., None]
        return c + noise(c.shape, 8)

    def ear(uu, vv):
        c = np.array([158, 166, 104], np.float32) * (0.85 + 0.2 * np.sin(uu * math.pi))[..., None]
        return c + noise(c.shape, 5)

    paint(LEAF, leaf)
    paint(STALK, stalk)
    paint(TASSEL, tassel)
    paint(EAR, ear)
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGBA").save(path)


def main():
    rnd = random.Random(SEED)
    mesh = Mesh()
    gap = ROW_LENGTH / PLANTS
    for r, z in enumerate(ROWS):
        row_shade = 0.88 if abs(z) < 0.01 else 1.0
        for k in range(PLANTS):
            x = -ROW_LENGTH / 2 + (k + 0.5) * gap + (r % 2) * gap * 0.5 + rnd.uniform(-0.05, 0.05)
            if x > ROW_LENGTH / 2:
                x -= ROW_LENGTH
            plant(mesh, rnd, x, z + rnd.uniform(-0.04, 0.04), row_shade)
    OUT.mkdir(parents=True, exist_ok=True)
    mesh.write(OUT / "corn_row.mesh")
    picture(OUT / "corn.png")
    far = sum(1 for t in mesh.t if not t[3])
    print("corn_row.mesh: %d vertices, %d triangles (%d far)" % (len(mesh.v), len(mesh.t), far))


if __name__ == "__main__":
    main()
