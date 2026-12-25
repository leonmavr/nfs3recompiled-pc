#!/usr/bin/env python3
"""Raceway #3's bridge: one span of an open-spandrel arched bridge of concrete, a block of road long.

    python3 tools/make_arch_bridge.py            # assets/trees/arch_bridge.{mesh,png}, assets/textures/arch_bridge_card.png

No free model that fits was found (the CC0 bridges to be had are short, of stone, and few-sided), so it is made here:
two arch ribs from pier to pier, columns standing on them that carry the deck on an arcade of small arches, struts
between the ribs, a cornice on brackets and a balustrade.  Its concrete is Poly Haven's concrete_wall_008 (CC0)
under stains and streaks.  build_desert_track.py puts one under each block of its bridge ("row ... set" in models.txt).
The brackets, the balusters and the struts' edges are drawn near by only.
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_desert_textures as art  # noqa: E402
from model_mesh import Mesh  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LONG, HIGH = 48.0, 48.0          # metres: a span, and from the balustrade's top to the piers' feet
DECK = 1.35                      # the road under the balustrade's top
WALL, EDGE = 10.5, 12.2          # the balustrade's inner face, the cornice's edge, from the road's middle
RIB = (4.6, 8.4)                 # a rib's inner and outer side
SPRING, CROWN = 35.0, 6.3        # the ribs' underside at the pier and in the middle, below the top
PIER = 2.3                       # half a pier, along the road
BAY = 4.05                       # a column to the next
COLUMN = .42                     # half of one
SLAB = 3.0                       # the deck's underside
TILE = 12.0
SUN = np.array([-.64, .62, -.46])


class Bridge(Mesh):
    def face(self, p, n, near=False, tint=1.0, map_=None):
        """A flat face: its light from the way it looks and how deep it is under the deck, its picture by the metre."""
        p, n = np.array(p, float), np.asarray(n, float)
        n = n / np.linalg.norm(n)
        uv = np.stack([p[:, 0] + p[:, 2] * .73, -p[:, 1]] if abs(n[1]) < .75 else [p[:, 0], p[:, 2]], 1) / TILE if map_ is None else np.array(map_) / TILE
        uv = uv - np.floor(uv.min(0) + 1e-6)
        light = .66 + .50 * max(0.0, float(n @ SUN)) + .10 * max(0, n[1])
        under = np.where((np.abs(p[:, 2]) < RIB[1] - .2) & (p[:, 1] < -SLAB + .2), .82, 1.0)
        inner = np.where(np.abs(p[:, 2]) < RIB[0] + .1, .74, 1.0)
        near_deck = 1 - .22 * np.exp(-np.maximum(0, -SLAB - p[:, 1]) / 1.6) * (np.abs(p[:, 2]) < EDGE - .4)
        foot = 1 - .22 * np.clip((-p[:, 1] - 30) / 18, 0, 1)
        q = p + [0, HIGH, 0]
        self.quad(q, uv, np.clip(light * under * inner * near_deck * foot * tint, .12, 1.25), near)

    def box(self, x0, x1, y0, y1, z0, z1, near=False, skip="", tint=1.0):
        """y down from the balustrade's top (y0 over y1)."""
        y0, y1 = -y0, -y1
        faces = {"-z": ([(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)], (0, 0, -1)), "+z": ([(x1, y0, z1), (x0, y0, z1), (x0, y1, z1), (x1, y1, z1)], (0, 0, 1)),
                 "-x": ([(x0, y0, z1), (x0, y0, z0), (x0, y1, z0), (x0, y1, z1)], (-1, 0, 0)), "+x": ([(x1, y0, z0), (x1, y0, z1), (x1, y1, z1), (x1, y1, z0)], (1, 0, 0)),
                 "+y": ([(x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0)], (0, 1, 0)), "-y": ([(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)], (0, -1, 0))}
        for name, (p, n) in faces.items():
            if name in skip.split():
                continue
            p = np.array(p, float)
            tall = np.abs(p[0] - p[3]).max()
            m = max(1, math.ceil(tall / 11.0))                # no longer than its picture
            wide = max(1, math.ceil(np.abs(p[0] - p[1]).max() / 11.5))
            for i in range(m):
                for j in range(wide):
                    at = lambda a, b: (p[0] * (1 - a) + p[1] * a) * (1 - b) + (p[3] * (1 - a) + p[2] * a) * b
                    self.face([at(j / wide, i / m), at((j + 1) / wide, i / m), at((j + 1) / wide, (i + 1) / m), at(j / wide, (i + 1) / m)], n, near, tint)


def arch_low(x):
    """The rib's underside below the top, x from the span's middle: a segment of a flat ellipse."""
    a = LONG / 2 - PIER
    return SPRING - (SPRING - CROWN) * math.sqrt(max(0.0, 1 - (x / a) ** 2)) ** 1.12


def arch_thick(x):
    return 1.45 + 1.0 * (abs(x) / (LONG / 2)) ** 1.5


def make():
    m = Bridge()
    half = LONG / 2
    # The ribs.
    a = half - PIER
    turn = np.linspace(-math.pi / 2, math.pi / 2, 31)
    xs = np.sin(turn) * a
    low = np.array([arch_low(x) for x in xs])
    d = np.gradient(-low, xs)
    d[0], d[-1] = d[1] * 2.2, d[-2] * 2.2
    nrm = np.stack([-d, np.ones_like(d)], 1)
    nrm /= np.linalg.norm(nrm, axis=1)[:, None]
    thick = np.array([arch_thick(x) for x in xs])
    inside = np.stack([xs, -low], 1)
    outside = inside + nrm * thick[:, None]
    outside[:, 0] = np.clip(outside[:, 0], -half + .3, half - .3)
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(inside, axis=0), axis=1))])
    for z0, z1 in (RIB, (-RIB[1], -RIB[0])):
        for i in range(len(xs) - 1):
            p, q, s, t = inside[i], inside[i + 1], outside[i + 1], outside[i]
            u0, u1 = run[i], run[i + 1]
            for z, n in ((z0, -1), (z1, 1)):
                m.face([(*t, z), (*s, z), (*q, z), (*p, z)], (0, 0, n), map_=[(u0, 0), (u1, 0), (u1, 2), (u0, 2)])
            mid = nrm[i] + nrm[i + 1]
            m.face([(*p, z0), (*q, z0), (*q, z1), (*p, z1)], (-mid[0], -mid[1], 0), map_=[(u0, z0), (u1, z0), (u1, z1), (u0, z1)])
            m.face([(*t, z1), (*s, z1), (*s, z0), (*t, z0)], (mid[0], mid[1], 0), map_=[(u0, z1), (u1, z1), (u1, z0), (u0, z0)])
        # A raised edge along the rib's outer face.
        z, n = (z1, 1) if z1 > 0 else (z0, -1)
        for i in range(len(xs) - 1):
            p, q = outside[i], outside[i + 1]
            r = lambda w, k: w - nrm[k] * .34
            m.face([(*p, z + n * .14), (*q, z + n * .14), (*r(q, i + 1), z + n * .14), (*r(p, i), z + n * .14)], (0, 0, n), True, 1.06)
            m.face([(*r(p, i), z + n * .14), (*r(q, i + 1), z + n * .14), (*r(q, i + 1), z), (*r(p, i), z)], (-nrm[i][0], -nrm[i][1], 0), True, .9)
    top = lambda x: -float(np.interp(x, outside[:, 0], outside[:, 1]))        # the rib's back, below the top
    # Columns on the ribs, and the arcade over them.
    n_bays = int((half - PIER) // BAY)
    first = half - PIER
    lines = [s * (first - k * BAY) for k in range(1, n_bays + 1) for s in (-1, 1)]
    lines = sorted({round(x, 3) for x in lines if top(x) > SLAB + .9} | {round(-first, 3), round(first, 3)})
    for z0, z1 in ((RIB[1] - 1.15, RIB[1] - .1), (-RIB[1] + .1, -RIB[1] + 1.15), (RIB[0] + .1, RIB[0] + 1.0), (-RIB[0] - 1.0, -RIB[0] - .1)):
        for x in lines[1:-1]:
            m.box(x - COLUMN, x + COLUMN, SLAB, top(x) + .8, z0, z1, skip="+y -y")
            if top(x) > SLAB + 4:
                m.box(x - COLUMN - .12, x + COLUMN + .12, SLAB + 1.95, SLAB + 2.2, z0 - .12, z1 + .12, True)
        for x0, x1 in zip(lines, lines[1:]):
            if x1 - x0 > BAY * 1.3:
                continue                                      # over the crown the ribs carry the deck themselves
            l, r = x0 + (COLUMN if x0 != lines[0] else 0), x1 - (COLUMN if x1 != lines[-1] else 0)
            c, rad = (l + r) / 2, (r - l) / 2
            t = np.linspace(0, math.pi, 9)
            arc = [(c - rad * math.cos(k), -(SLAB + 2.0 - rad * .98 * math.sin(k))) for k in t]
            for p, q in zip(arc, arc[1:]):
                for z, n in ((z0, -1), (z1, 1)):
                    m.face([(p[0], -SLAB, z), (q[0], -SLAB, z), (*q, z), (*p, z)], (0, 0, n))
                k = (c - (p[0] + q[0]) / 2, -(SLAB + 2.0) - (p[1] + q[1]) / 2)
                m.face([(*p, z0), (*q, z0), (*q, z1), (*p, z1)], (k[0], k[1], 0), tint=.85)
    crown = [x for x in lines if abs(x) < BAY * 2.6]
    if crown:                                                 # solid from the ribs' back to the deck in the middle
        x0, x1 = min(crown), max(crown)
        inner = [x for x in np.linspace(x0, x1, 9)]
        for z0, z1 in (RIB, (-RIB[1], -RIB[0])):
            for p, q in zip(inner, inner[1:]):
                if top(p) < SLAB and top(q) < SLAB:
                    continue
                for z, n in ((z0 + .12, -1), (z1 - .12, 1)):
                    m.face([(p, -SLAB, z), (q, -SLAB, z), (q, -max(top(q), SLAB) - .3, z), (p, -max(top(p), SLAB) - .3, z)], (0, 0, n))
    # Struts between the ribs.
    for x in (-15.2, -9.0, 0.0, 9.0, 15.2):
        y = arch_low(x) - arch_thick(x) * .8
        m.box(x - .55, x + .55, y, y + 1.2, -RIB[0], RIB[0], skip="-z +z")
    # The pier, half of it at each end, stepping out as it goes down.
    for sg in (-1, 1):
        for y0, y1, out, side in ((SLAB, 12.0, 0.0, 9.0), (12.0, SPRING - 1.2, .15, 9.25), (SPRING - 1.2, SPRING + .5, .75, 9.9), (SPRING + .5, HIGH, .45, 9.6)):
            x0, x1 = sorted((sg * half, sg * (half - PIER - out)))
            m.box(x0, x1, y0, y1, -side, side, skip="-x" if sg < 0 else "+x")
        for z in (-9.6, 9.6):                                 # a flat buttress up its face to the balustrade
            x0, x1 = sorted((sg * half, sg * (half - 1.25)))
            m.box(x0, x1, 2.2, HIGH, z - .55, z + .55, skip=("-x" if sg < 0 else "+x") + " +y")
            zo = math.copysign(EDGE - .75, z)
            m.box(x0, x1, 1.2, 3.6, min(zo, z), max(zo, z), skip="-x" if sg < 0 else "+x")
            w = math.copysign(1, z)
            a_, b_ = sorted((w * (WALL - .02), w * (WALL + .75)))
            m.box(x0, x1, -.18, DECK + .1, a_, b_, skip="-x" if sg < 0 else "+x")
    # The deck: its underside, the cornice with its brackets, the balustrade.
    m.box(-half, half, DECK + .30, SLAB, -9.4, 9.4, skip="-x +x +y")
    for w in (-1, 1):
        def bar(y0, y1, a_, b_, **k):
            p, q = sorted((w * a_, w * b_))
            m.box(-half, half, y0, y1, p, q, skip="-x +x", **k)
        bar(DECK - .02, DECK + .42, 9.3, EDGE)
        bar(DECK + .42, DECK + .75, 9.3, EDGE - .35)
        bar(0, .20, WALL - .04, WALL + .44, tint=1.08)
        bar(DECK - .30, DECK, WALL, WALL + .40)
        count = 16
        for k in range(count):
            x = -half + (k + .5) * LONG / count
            p, q = sorted((w * (WALL + .02), w * (WALL + .38)))
            m.box(x - .19, x + .19, .20, DECK - .30, p, q, skip="+y -y")
            for j in range(1, 7):                             # balusters
                c = x + j * LONG / count / 7
                if abs(abs(c) - half) < 1.3:
                    continue
                p, q = sorted((w * (WALL + .12), w * (WALL + .28)))
                m.box(c - .085, c + .085, .20, DECK - .30, p, q, True, skip="+y -y")
        for k in range(32):
            x = -half + (k + .5) * LONG / 32
            if abs(abs(x) - half) < 1.6:
                continue
            p, q = sorted((w * 9.4, w * (EDGE - .5)))
            m.box(x - .16, x + .16, DECK + .75, DECK + 1.35, p, q, True, skip="+y")
    return m


def main():
    pic = art.picture(art.concrete(2048, (TILE, TILE)))
    m = make()
    m.write(ROOT / "assets/trees/arch_bridge.mesh", "Raceway #3's arched bridge, a span of it (tools/make_arch_bridge.py)", HIGH, LONG / 2)
    pic.convert("RGB").save(ROOT / "assets/trees/arch_bridge.png", compress_level=6)
    m.flat(pic, -LONG / 2, LONG / 2, 0, HIGH, 512, near=True).save(ROOT / "assets/textures/arch_bridge_card.png")
    print(f"arch bridge: {len(m.t)} triangles, {sum(m.lod)} of them near only")


if __name__ == "__main__":
    main()
