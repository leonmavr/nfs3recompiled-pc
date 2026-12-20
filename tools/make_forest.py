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
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "trees"
TRACKS = ROOT / "gamedata" / "tracks"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_tree_pictures as mtp  # noqa: E402
import trees3d  # noqa: E402
from texture_pack import decode1555, fsh  # noqa: E402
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


def sample_palette(track, numbers):
    """Gather opaque RGB texels from one or more pictures in a track's trXX0.qfs."""
    folder = TRACKS / ("trk%03d" % track)
    qfs = folder / ("tr%02x0.qfs" % track)
    if not qfs.exists():
        qfs = sorted(folder.glob("tr*0.qfs"))[0]
    data, recs = fsh(qfs.read_bytes())
    pixels = []
    for n in numbers:
        _, _, w, h, off = recs[n]
        rgba = decode1555(data, off, w, h)
        px = rgba[rgba[..., 3] > 0][:, :3].astype(float)
        if len(px):
            pixels.append(px)
    return np.concatenate(pixels, axis=0) if pixels else np.array([[60.0, 90.0, 40.0]])


def make_row_picture(out_name, crown_rgb, trunk_rgb, foliage_kind, seed):
    """Paint a 512x512 three-cluster + bark atlas matching make_tree_pictures.py layout."""
    rng = random.Random(seed)
    rng_np = np.random.default_rng(seed)
    palette = crown_rgb[rng_np.integers(0, len(crown_rgb), 300)] if len(crown_rgb) else np.array([[60.0, 90.0, 40.0]])
    super_s = mtp.SUPER
    big = Image.new("RGBA", (SIDE * super_s, SIDE * super_s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)
    if foliage_kind == "palm":
        for k in range(3):
            mtp.palm_card(draw, trees3d.RECTS["card%d" % k], rng, palette, trunk_rgb * 0.8)
    elif foliage_kind == "leaves":
        for k in range(3):
            mtp.card(draw, trees3d.RECTS["card%d" % k], rng, palette, trunk_rgb * 0.8, True)
    else:
        for k in range(3):
            mtp.card(draw, trees3d.RECTS["card%d" % k], rng, palette, trunk_rgb * 0.8, False)
    out = np.asarray(big.resize((SIDE, SIDE), Image.LANCZOS)).copy()
    a = out[..., 3].astype(float) / 255.0
    out[..., 3] = (np.clip((a - 0.5) * 3.0 + 0.5, 0, 1) * 255).astype(np.uint8)
    out = mtp.dilate(out)
    if foliage_kind == "palm":
        mtp.palm_bark(out, trees3d.RECTS["bark"], trunk_rgb, rng_np)
    else:
        mtp.bark(out, trees3d.RECTS["bark"], trunk_rgb, rng_np)
    Image.fromarray(out).save(OUT / out_name)
    print("%s: %s row texture" % (out_name, foliage_kind))


def make_frost_corn(out_name="corn_frost.png"):
    """Desaturated, frosted variant of corn.png matching Country Woods' winter corn (#83)."""
    src = OUT / "corn.png"
    if not src.exists():
        print("skip %s: no %s" % (out_name, src))
        return
    arr = np.asarray(Image.open(src).convert("RGBA")).astype(float)
    rgb = arr[..., :3]
    lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2])[..., None]
    # Desaturate and lift toward pale winter corn RGB ~(163, 163, 148)
    frost = rgb * 0.25 + lum * 0.75
    tint = np.array([1.08, 1.06, 0.98])[None, None, :]
    arr[..., :3] = np.clip(frost * tint * 1.18 + 18.0, 0, 255)
    Image.fromarray(arr.astype(np.uint8)).save(OUT / out_name)
    print("%s: frosted corn texture" % out_name)


class RowMesh:
    """Generic row mesh normalized to x, z over length/2 and y over design height."""
    def __init__(self, length, design):
        self.length = length
        self.design = design
        self.v, self.t = [], []

    def vertex(self, p, uv, shade):
        half = self.length / 2.0
        self.v.append((p[0] / half, p[1] / self.design, p[2] / half, uv[0], uv[1], max(0.3, min(1.4, shade))))
        return len(self.v) - 1

    def quad(self, a, b, c, d, lod):
        self.t.append((a, b, c, lod))
        self.t.append((a, c, d, lod))

    def write(self, path, comment):
        lines = ["nfs3-model 1", "# " + comment]
        lines += ["v %.4f %.4f %.4f %.4f %.4f %.3f" % v for v in self.v]
        lines += ["t %d %d %d %d" % t for t in self.t]
        path.write_text("\n".join(lines) + "\n")
        print("%s: %d vertices, %d triangles (%d far)"
              % (path.name, len(self.v), len(self.t), sum(1 for t in self.t if not t[3])))


def broadleaf_tree(mesh, rnd, x0, z0, height):
    """Compact autumn broadleaf tree for forest_hometown.mesh."""
    turn = rnd.uniform(0, math.tau)
    trunk_h = height * rnd.uniform(0.38, 0.48)
    r0, r1 = height * 0.025, height * 0.012
    ring = [[(x0 + r * math.cos(turn + k * math.tau / 4), y, z0 + r * math.sin(turn + k * math.tau / 4))
             for k in range(4)] for y, r in ((0.0, r0), (trunk_h, r1))]
    for k in range(4):
        n = (k + 1) % 4
        a = mesh.vertex(ring[0][k], rect_uv(BARK, 0, 1), 0.72)
        b = mesh.vertex(ring[0][n], rect_uv(BARK, 1, 1), 0.72)
        c = mesh.vertex(ring[1][n], rect_uv(BARK, 1, 0), 0.78)
        d = mesh.vertex(ring[1][k], rect_uv(BARK, 0, 0), 0.78)
        mesh.quad(a, b, c, d, 0)
    # Layered crown of leaf cluster cards (far + near)
    crown_cy = height * 0.64
    crown_rx = height * rnd.uniform(0.24, 0.30)
    crown_ry = height * rnd.uniform(0.30, 0.36)
    for near, count in ((0, 26), (1, 20)):
        for i in range(count):
            # Golden spiral distribution over ellipsoidal crown
            u = (i + 0.5) / count
            theta = i * 2.39996 + turn + near * 1.1
            phi = math.acos(1.0 - 2.0 * u)
            sx = math.sin(phi) * math.cos(theta)
            sz = math.sin(phi) * math.sin(theta)
            sy = math.cos(phi)
            rad = rnd.uniform(0.68, 1.05)
            cx = x0 + sx * crown_rx * rad
            cy = crown_cy + sy * crown_ry * rad
            cz = z0 + sz * crown_rx * rad
            # Card faces outward with a slight tilt
            dvec = (sx, sy * 0.4, sz)
            dl = math.sqrt(sum(c * c for c in dvec)) or 1.0
            dvec = tuple(c / dl for c in dvec)
            # Horizontal tangent + up-ish vector
            side = (-sz, 0.0, sx)
            sl = math.sqrt(side[0] * side[0] + side[2] * side[2])
            if sl < 1e-4:
                side = (1.0, 0.0, 0.0)
            else:
                side = (side[0] / sl, 0.0, side[2] / sl)
            up = (side[1] * dvec[2] - side[2] * dvec[1],
                  side[2] * dvec[0] - side[0] * dvec[2],
                  side[0] * dvec[1] - side[1] * dvec[0])
            size = height * rnd.uniform(0.18, 0.25)
            yaw_card = rnd.uniform(-0.7, 0.7)
            cyw, syw = math.cos(yaw_card), math.sin(yaw_card)
            s_r = tuple(side[k] * cyw + up[k] * syw for k in range(3))
            u_r = tuple(up[k] * cyw - side[k] * syw for k in range(3))
            pts = [
                (cx - s_r[0] * size - u_r[0] * size * 0.9, cy - s_r[1] * size - u_r[1] * size * 0.9, cz - s_r[2] * size - u_r[2] * size * 0.9),
                (cx + s_r[0] * size - u_r[0] * size * 0.9, cy + s_r[1] * size - u_r[1] * size * 0.9, cz + s_r[2] * size - u_r[2] * size * 0.9),
                (cx + s_r[0] * size + u_r[0] * size * 0.9, cy + s_r[1] * size + u_r[1] * size * 0.9, cz + s_r[2] * size + u_r[2] * size * 0.9),
                (cx - s_r[0] * size + u_r[0] * size * 0.9, cy - s_r[1] * size + u_r[1] * size * 0.9, cz - s_r[2] * size + u_r[2] * size * 0.9),
            ]
            shade = (0.65 + 0.42 * (0.5 + 0.5 * sy)) * (0.85 + 0.2 * rad)
            card = CARDS[(i + near) % 3]
            ids = [
                mesh.vertex(pts[0], rect_uv(card, 0.0, 1.0), shade * 0.85),
                mesh.vertex(pts[1], rect_uv(card, 1.0, 1.0), shade * 0.85),
                mesh.vertex(pts[2], rect_uv(card, 1.0, 0.0), shade * 1.08),
                mesh.vertex(pts[3], rect_uv(card, 0.0, 0.0), shade * 1.08),
            ]
            mesh.quad(*ids, near)


def make_hometown_forest():
    rnd = random.Random(156)
    length, design = 8.0, 16.0
    mesh = RowMesh(length, design)
    rows = (-1.8, 1.5)
    per_row = 3
    gap = length / per_row
    for r, z in enumerate(rows):
        for k in range(per_row):
            x = -length / 2.0 + (k + 0.5) * gap + (0.5 * gap if r % 2 else 0.0) + rnd.uniform(-0.35, 0.35)
            if x > length / 2.0:
                x -= length
            broadleaf_tree(mesh, rnd, x, z + rnd.uniform(-0.3, 0.3), design * rnd.uniform(0.70, 1.0))
    mesh.write(OUT / "forest_hometown.mesh", "Hometown's autumn broadleaf forest patch: tools/make_forest.py")


def palm_tree(mesh, rnd, x0, z0, height, frond_count=12, is_understory=False):
    """Lightweight curved tropical palm with slender trunk and arching pinnate frond cards."""
    turn = rnd.uniform(0, math.tau)
    lean_ang = rnd.uniform(0, math.tau)
    lean_amt = 0.0 if is_understory else height * rnd.uniform(0.04, 0.14)
    ldx, ldz = math.cos(lean_ang), math.sin(lean_ang)
    if not is_understory:
        segs = 4
        r0, r1 = height * 0.018, height * 0.009
        rings = []
        for s in range(segs + 1):
            f = s / segs
            cx = x0 + ldx * lean_amt * f * f
            cz = z0 + ldz * lean_amt * f * f
            cy = height * 0.90 * f
            r = r0 + (r1 - r0) * f
            rings.append([(cx + r * math.cos(turn + k * math.tau / 4), cy, cz + r * math.sin(turn + k * math.tau / 4))
                          for k in range(4)])
        for s in range(segs):
            v0, v1 = 1.0 - s / segs, 1.0 - (s + 1) / segs
            for k in range(4):
                n = (k + 1) % 4
                a = mesh.vertex(rings[s][k], rect_uv(BARK, 0, v0), 0.78 + 0.12 * (s / segs))
                b = mesh.vertex(rings[s][n], rect_uv(BARK, 1, v0), 0.78 + 0.12 * (s / segs))
                c = mesh.vertex(rings[s + 1][n], rect_uv(BARK, 1, v1), 0.78 + 0.12 * ((s + 1) / segs))
                d = mesh.vertex(rings[s + 1][k], rect_uv(BARK, 0, v1), 0.78 + 0.12 * ((s + 1) / segs))
                mesh.quad(a, b, c, d, 0)
        top_x, top_y, top_z = x0 + ldx * lean_amt, height * 0.90, z0 + ldz * lean_amt
        frond_len = height * rnd.uniform(0.24, 0.30)
    else:
        top_x, top_y, top_z = x0, 0.15, z0
        frond_len = height * rnd.uniform(0.75, 1.05)

    for i in range(frond_count):
        az = turn + i * (math.tau / frond_count) + rnd.uniform(-0.18, 0.18)
        dx, dz = math.cos(az), math.sin(az)
        sx, sz = -dz, dx
        tier = (i % 2)
        fl = frond_len * (0.95 if tier == 0 else 0.78)
        rise = fl * (0.48 if is_understory else (0.42 if tier == 1 else 0.12))
        droop = fl * (0.15 if is_understory else (0.05 if tier == 1 else -0.35))
        hw = fl * 0.30
        p0 = (top_x, top_y, top_z)
        p1 = (top_x + dx * fl * 0.55, top_y + rise, top_z + dz * fl * 0.55)
        p2 = (top_x + dx * fl, top_y + rise + droop, top_z + dz * fl)
        card = CARDS[i % 3]
        lod = 1 if (i >= frond_count // 2 and i % 2 == 1) else 0
        shade = 0.72 + 0.32 * (0.5 if is_understory else (0.85 if tier else 0.55))
        rows = []
        for idx, p in enumerate((p0, p1, p2)):
            v = 1.0 - idx * 0.5
            w_here = hw * (0.35 if idx == 0 else (1.0 if idx == 1 else 0.75))
            a = mesh.vertex((p[0] - sx * w_here, p[1], p[2] - sz * w_here), rect_uv(card, 0.0, v), shade * (0.85 + 0.15 * idx))
            b = mesh.vertex((p[0] + sx * w_here, p[1], p[2] + sz * w_here), rect_uv(card, 1.0, v), shade * (0.85 + 0.15 * idx))
            rows.append((a, b))
        for r0, r1 in zip(rows, rows[1:]):
            mesh.quad(r0[0], r0[1], r1[1], r1[0], lod)


def make_palm_forest():
    rnd = random.Random(77)
    length, design = 8.0, 18.0
    mesh = RowMesh(length, design)
    rows = (-1.6, 1.4)
    per_row = 3
    gap = length / per_row
    for r, z in enumerate(rows):
        for k in range(per_row):
            x = -length / 2.0 + (k + 0.5) * gap + (0.5 * gap if r % 2 else 0.0) + rnd.uniform(-0.4, 0.4)
            if x > length / 2.0:
                x -= length
            palm_tree(mesh, rnd, x, z + rnd.uniform(-0.3, 0.3), design * rnd.uniform(0.68, 1.0), frond_count=14)
    # Low fan-palm understory filling between trunks
    for k in range(5):
        x = -length / 2.0 + (k + 0.5) * (length / 5.0) + rnd.uniform(-0.35, 0.35)
        palm_tree(mesh, rnd, x, rnd.uniform(-1.4, 1.4), design * rnd.uniform(0.24, 0.36), frond_count=9, is_understory=True)
    mesh.write(OUT / "forest_palm.mesh", "Atlantica/Aquatica palm treeline patch: tools/make_forest.py")


def make_hedge_row():
    rnd = random.Random(71)
    length, design = 6.0, 6.5
    mesh = RowMesh(length, design)
    # Staggered overlapping foliage clusters filling a 6 m hedge wall
    cols = 6
    rows_y = 4
    for near, count_mul in ((0, 1), (1, 1)):
        for r in range(rows_y):
            fy = (r + 0.5) / rows_y
            for c in range(cols):
                fx = -length / 2.0 + (c + 0.5 + (0.35 if r % 2 else 0.0) + (0.2 if near else 0.0)) * (length / cols)
                if fx > length / 2.0:
                    fx -= length
                cx = fx + rnd.uniform(-0.25, 0.25)
                cy = design * (0.14 + 0.78 * fy) + rnd.uniform(-0.2, 0.2)
                cz = rnd.uniform(-0.7, 0.7) + (0.45 if near else -0.25)
                ang = rnd.uniform(-0.5, 0.5)
                tilt = rnd.uniform(-0.35, 0.35)
                sx, sz = math.cos(ang), math.sin(ang)
                hw = rnd.uniform(0.95, 1.35)
                hh = rnd.uniform(0.95, 1.35)
                pts = [
                    (cx - sx * hw, cy - hh, cz - sz * hw + tilt * hh),
                    (cx + sx * hw, cy - hh, cz + sz * hw + tilt * hh),
                    (cx + sx * hw, cy + hh, cz + sz * hw - tilt * hh),
                    (cx - sx * hw, cy + hh, cz - sz * hw - tilt * hh),
                ]
                shade = 0.62 + 0.46 * fy
                card = CARDS[(r + c + near) % 3]
                ids = [
                    mesh.vertex(pts[0], rect_uv(card, 0.0, 1.0), shade * 0.85),
                    mesh.vertex(pts[1], rect_uv(card, 1.0, 1.0), shade * 0.85),
                    mesh.vertex(pts[2], rect_uv(card, 1.0, 0.0), shade * 1.08),
                    mesh.vertex(pts[3], rect_uv(card, 0.0, 0.0), shade * 1.08),
                ]
                mesh.quad(*ids, near)
    mesh.write(OUT / "hedge_row.mesh", "Atlantica/Aquatica roadside hedge wall patch: tools/make_forest.py")


def make_conifer_forest():
    """Lighter fir-row patch for Country Woods and The Summit (650-800 tris)."""
    rnd = random.Random(164)
    length, design = 10.0, 17.0
    tiers, sprays, per_row = 8, 4, 3
    rows = (-2.0, 1.4)
    mesh = RowMesh(length, design)
    gap = length / per_row
    for r, z in enumerate(rows):
        for k in range(per_row):
            x = -length / 2.0 + (k + 0.5) * gap + (0.5 * gap if r % 2 else 0.0) + rnd.uniform(-0.4, 0.4)
            if x > length / 2.0:
                x -= length
            x0, z0 = x, z + rnd.uniform(-0.3, 0.3)
            height = design * rnd.uniform(0.65, 1.0)
            turn = rnd.uniform(0, math.tau)
            radius = height * rnd.uniform(0.24, 0.29)
            r0, r1 = height * 0.012, height * 0.003
            ring = [[(x0 + rad * math.cos(turn + j * math.tau / 3), y, z0 + rad * math.sin(turn + j * math.tau / 3))
                     for j in range(3)] for y, rad in ((0.0, r0), (height * 0.95, r1))]
            for j in range(3):
                n = (j + 1) % 3
                a = mesh.vertex(ring[0][j], rect_uv(BARK, 0, 1), 0.7)
                b = mesh.vertex(ring[0][n], rect_uv(BARK, 1, 1), 0.7)
                c = mesh.vertex(ring[1][n], rect_uv(BARK, 1, 0), 0.7)
                d = mesh.vertex(ring[1][j], rect_uv(BARK, 0, 0), 0.7)
                mesh.quad(a, b, c, d, 0)
            for i in range(tiers):
                f = i / (tiers - 1)
                y = height * (0.14 + 0.8 * f)
                reach = radius * (1.0 - 0.85 * f) * rnd.uniform(0.9, 1.1)
                drop = reach * rnd.uniform(0.75, 1.05)
                shade = 0.62 + 0.45 * f
                for near in (0, 1):
                    for j in range(sprays):
                        a = turn + (j + 0.5 * near + rnd.uniform(-0.15, 0.15)) * math.tau / sprays + i * 0.7
                        d = (math.cos(a), math.sin(a))
                        side = (-d[1], d[0])
                        w = reach * 0.62
                        foot = (x0 + d[0] * 0.05, y, z0 + d[1] * 0.05)
                        tip = (x0 + d[0] * reach, y - drop, z0 + d[1] * reach)
                        card = CARDS[(i + j + near) % 3]
                        p = [(foot[0] - side[0] * w * 0.25, foot[1], foot[2] - side[1] * w * 0.25),
                             (foot[0] + side[0] * w * 0.25, foot[1], foot[2] + side[1] * w * 0.25),
                             (tip[0] + side[0] * w, tip[1], tip[2] + side[1] * w),
                             (tip[0] - side[0] * w, tip[1], tip[2] - side[1] * w)]
                        ids = [mesh.vertex(p[0], rect_uv(card, 0.35, 1), shade * 0.85),
                               mesh.vertex(p[1], rect_uv(card, 0.65, 1), shade * 0.85),
                               mesh.vertex(p[2], rect_uv(card, 1, 0), shade * 1.05),
                               mesh.vertex(p[3], rect_uv(card, 0, 0), shade * 1.05)]
                        mesh.quad(*ids, near)
            top = height * 0.9
            for j in range(2):
                a = turn + j * math.pi / 2
                side = (math.cos(a), math.sin(a))
                w = radius * 0.2
                p = [(x0 - side[0] * w * 0.3, top, z0 - side[1] * w * 0.3),
                     (x0 + side[0] * w * 0.3, top, z0 + side[1] * w * 0.3),
                     (x0 + side[0] * w, height, z0 + side[1] * w),
                     (x0 - side[0] * w, height, z0 - side[1] * w)]
                card = CARDS[j]
                ids = [mesh.vertex(p[0], rect_uv(card, 0.35, 1), 1.1),
                       mesh.vertex(p[1], rect_uv(card, 0.65, 1), 1.1),
                       mesh.vertex(p[2], rect_uv(card, 1, 0), 1.15),
                       mesh.vertex(p[3], rect_uv(card, 0, 0), 1.15)]
                mesh.quad(*ids, 0)
    mesh.write(OUT / "forest_conifer.mesh", "Country Woods/Summit lighter conifer forest patch: tools/make_forest.py")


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
    # Additional forest, palm treeline, hedge meshes and textures
    make_conifer_forest()
    make_hometown_forest()
    make_palm_forest()
    make_hedge_row()

    pine_bark = np.array([88.0, 64.0, 46.0])
    palm_trunk = np.array([105.0, 86.0, 65.0])
    make_row_picture("forest_hometown_a.png", sample_palette(0, [156, 159]), np.array([72.0, 56.0, 38.0]), "leaves", 156)
    make_row_picture("forest_hometown_b.png", sample_palette(0, [157, 158]), np.array([72.0, 56.0, 38.0]), "leaves", 157)
    make_row_picture("forest_woods.png", sample_palette(4, [138, 139, 140, 141]), pine_bark, "needles", 138)
    make_row_picture("forest_summit.png", sample_palette(7, [164, 165]), pine_bark, "needles", 164)
    make_row_picture("forest_summit_heavy.png", sample_palette(7, [166]), pine_bark, "needles", 166)
    make_row_picture("hedge_atlantica.png", sample_palette(2, [71]), np.array([62.0, 50.0, 35.0]), "leaves", 71)
    make_row_picture("hedge_aquatica.png", sample_palette(6, [67]), np.array([62.0, 50.0, 35.0]), "leaves", 67)
    make_row_picture("forest_palm_atlantica.png", sample_palette(2, [77, 78, 79, 80]), palm_trunk, "palm", 77)
    make_row_picture("forest_palm_aquatica.png", sample_palette(6, [74, 75, 76, 77]), palm_trunk, "palm", 74)
    make_frost_corn("corn_frost.png")


if __name__ == "__main__":
    main()
