#!/usr/bin/env python3
"""Rocky Pass's forest strips in 3D (assets/trees/forest_pass.mesh): a patch of
firs, drawn by src/lib/thrashmodels.cpp along the game's flat forest cards
(trk003, tr030.qfs #153, a wall of pines 16 to 19 m tall) in place of them
("row" in assets/trees/models.txt), with the needles of Rocky Pass's small
pine's picture (trk003_191.png, tools/make_tree_pictures.py: three sprays of
needles and a strip of bark).

    python3 tools/make_forest.py

Each fir is light, for a forest of them: a trunk (three sides) and tiers of
sprays -- each spray a card of the picture's, its twig's foot at the trunk, its
tip out and down -- wide and long at the foot, short at the top, a spray
standing up at the very top.  TIERS tiers of SPRAYS sprays always; near only
(lod 1) as many again, turned half a step, between them.  The patch: ROWS rows
front to back, the firs of each row LENGTH apart, staggered row to row, of
heights from 65% to 100% (seeded: the same every time).  Made in metres and put
in the mesh's units: x and z over LENGTH / 2 (the renderer's reach at the
DESIGN height), y over DESIGN.

    nfs3-model 1
    v x y z u v shade
    t a b c lod
"""
import math
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "trees"
DESIGN = 17.0              # m: the tallest fir (y 1)
LENGTH = 8.0               # m: the patch's run (x from -1 to 1)
ROWS = (-2.0, 1.4)         # m: the rows, front to back about the card's plane
PER_ROW = 3                # firs a row
TIERS = 11
SPRAYS = 5
SIDE = 512                 # the picture (tools/trees3d.py RECTS, MARGIN)
CARDS = [(0, 0, 256, 256), (256, 0, 512, 256), (0, 256, 256, 512)]
BARK = (256, 256, 384, 512)
MARGIN = 4
SEED = 153


def rect_uv(rect, u, v):
    x0, y0, x1, y1 = rect
    return ((x0 + MARGIN + (x1 - x0 - 2 * MARGIN) * u) / SIDE, (y0 + MARGIN + (y1 - y0 - 2 * MARGIN) * v) / SIDE)


class Mesh:
    def __init__(self):
        self.v, self.t = [], []

    def vertex(self, p, uv, shade):
        half = LENGTH / 2
        self.v.append((p[0] / half, p[1] / DESIGN, p[2] / half, uv[0], uv[1], max(0.3, min(1.4, shade))))
        return len(self.v) - 1

    def quad(self, a, b, c, d, lod):   # a b (the foot), c d (the tip)
        self.t.append((a, b, c, lod))
        self.t.append((a, c, d, lod))


def fir(mesh, rnd, x0, z0, height):
    turn = rnd.uniform(0, math.tau)
    radius = height * rnd.uniform(0.22, 0.27)
    # The trunk.
    r0, r1 = height * 0.012, height * 0.003
    ring = [[(x0 + r * math.cos(turn + k * math.tau / 3), y, z0 + r * math.sin(turn + k * math.tau / 3))
             for k in range(3)] for y, r in ((0.0, r0), (height * 0.95, r1))]
    for k in range(3):
        n = (k + 1) % 3
        a = mesh.vertex(ring[0][k], rect_uv(BARK, 0, 1), 0.7)
        b = mesh.vertex(ring[0][n], rect_uv(BARK, 1, 1), 0.7)
        c = mesh.vertex(ring[1][n], rect_uv(BARK, 1, 0), 0.7)
        d = mesh.vertex(ring[1][k], rect_uv(BARK, 0, 0), 0.7)
        mesh.quad(a, b, c, d, 0)
    # The tiers: from a fifth of the way up to the top.
    for i in range(TIERS):
        f = i / (TIERS - 1)
        y = height * (0.14 + 0.8 * f)
        reach = radius * (1.0 - 0.85 * f) * rnd.uniform(0.9, 1.1)
        drop = reach * rnd.uniform(0.75, 1.05)
        shade = 0.62 + 0.45 * f
        for near in (0, 1):
            for k in range(SPRAYS):
                a = turn + (k + 0.5 * near + rnd.uniform(-0.15, 0.15)) * math.tau / SPRAYS + i * 0.7
                d = (math.cos(a), math.sin(a))
                side = (-d[1], d[0])
                w = reach * 0.55
                foot = (x0 + d[0] * 0.05, y, z0 + d[1] * 0.05)
                tip = (x0 + d[0] * reach, y - drop, z0 + d[1] * reach)
                card = CARDS[(i + k + near) % 3]
                # The card: its twig's foot (v 1) at the trunk, its tip (v 0) out.
                p = [(foot[0] - side[0] * w * 0.25, foot[1], foot[2] - side[1] * w * 0.25),
                     (foot[0] + side[0] * w * 0.25, foot[1], foot[2] + side[1] * w * 0.25),
                     (tip[0] + side[0] * w, tip[1], tip[2] + side[1] * w),
                     (tip[0] - side[0] * w, tip[1], tip[2] - side[1] * w)]
                ids = [mesh.vertex(p[0], rect_uv(card, 0.35, 1), shade * 0.85),
                       mesh.vertex(p[1], rect_uv(card, 0.65, 1), shade * 0.85),
                       mesh.vertex(p[2], rect_uv(card, 1, 0), shade * 1.05),
                       mesh.vertex(p[3], rect_uv(card, 0, 0), shade * 1.05)]
                mesh.quad(*ids, near)
    # A spray standing up at the top, two ways.
    top = height * 0.9
    for k in range(2):
        a = turn + k * math.pi / 2
        side = (math.cos(a), math.sin(a))
        w = radius * 0.18
        p = [(x0 - side[0] * w * 0.3, top, z0 - side[1] * w * 0.3), (x0 + side[0] * w * 0.3, top, z0 + side[1] * w * 0.3),
             (x0 + side[0] * w, height, z0 + side[1] * w), (x0 - side[0] * w, height, z0 - side[1] * w)]
        card = CARDS[k]
        ids = [mesh.vertex(p[0], rect_uv(card, 0.35, 1), 1.1), mesh.vertex(p[1], rect_uv(card, 0.65, 1), 1.1),
               mesh.vertex(p[2], rect_uv(card, 1, 0), 1.15), mesh.vertex(p[3], rect_uv(card, 0, 0), 1.15)]
        mesh.quad(*ids, 0)


def main():
    rnd = random.Random(SEED)
    mesh = Mesh()
    gap = LENGTH / PER_ROW
    for r, z in enumerate(ROWS):
        for k in range(PER_ROW):
            x = -LENGTH / 2 + (k + 0.5) * gap + (0.5 * gap if r % 2 else 0.0) + rnd.uniform(-0.4, 0.4)
            if x > LENGTH / 2:
                x -= LENGTH
            fir(mesh, rnd, x, z + rnd.uniform(-0.3, 0.3), DESIGN * rnd.uniform(0.65, 1.0))
    lines = ["nfs3-model 1", "# Rocky Pass's forest patch: tools/make_forest.py"]
    lines += ["v %.4f %.4f %.4f %.4f %.4f %.3f" % v for v in mesh.v]
    lines += ["t %d %d %d %d" % t for t in mesh.t]
    (OUT / "forest_pass.mesh").write_text("\n".join(lines) + "\n")
    print("forest_pass.mesh: %d vertices, %d triangles (%d far)" % (len(mesh.v), len(mesh.t),
                                                                   sum(1 for t in mesh.t if not t[3])))


if __name__ == "__main__":
    main()
