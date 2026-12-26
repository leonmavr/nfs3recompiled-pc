"""What stands on Raceway #4 as models of the renderer's own: the village's adobe houses, its chapel, walls, well and
pots; six cacti and desert plants and two shrubs; the spiral's concrete bridges, built slice by slice along their
curve; and the road itself as it is seen from far over it, where the game no longer draws it.

    python3 tools/mexican_props.py /tmp/look          # the models and their pictures alone, to look at

Everything is made here.  The pictures come from Poly Haven's photographs (CC0, assets/textures: white_plaster_02,
wood_planks, stone_wall, concrete_wall_008), the roof tiles, the cacti's skins and the shrubs are drawn.
A model stands on y = 0 with its front to -z; a house's walls go on down under it, for sloping ground.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_canyon_track as base  # noqa: E402
import make_desert_textures as art  # noqa: E402
from build_canyon_track import PER_BLOCK, UP, noise, unit  # noqa: E402
from make_canyon_textures import noise as wave, photo, step  # noqa: E402
from track_model import write_model  # noqa: E402

DEEP = 1.6                       # a house's walls go on this far under the ground


# ---------------------------------------------------------------------------
# Pictures: one sheet for the houses, one for the plants
# ---------------------------------------------------------------------------
# Cells of the sheets: left, top, wide, high (shares), and metres across and up.
CASA = {"white": (0, 0, .5, .5, 8, 8), "cream": (.5, 0, .5, .25, 8, 4), "rose": (.5, .25, .5, .25, 8, 4), "tile": (0, .5, .5, .25, 6, 3),
        "wood": (.5, .5, .25, .25, 3, 3), "door": (.75, .5, .125, .25, 1, 1), "window": (.875, .5, .125, .125, 1, 1), "dark": (.875, .625, .125, .125, 1, 1),
        "stone": (0, .75, .5, .25, 6, 3), "pot": (.5, .75, .125, .125, 1, 1), "gate": (.625, .75, .1875, .25, 1, 1), "blue": (.8125, .75, .1875, .25, 1, 1)}
PLANT = {"rib": (0, 0, .25, .5, 1, 1), "pad": (.25, 0, .25, .25, 1, 1), "gold": (.25, .25, .25, .25, 1, 1), "leaf": (.5, 0, .25, .25, 1, 1), "bark": (.5, .25, .25, .25, 1, 1),
         "fruit": (.75, 0, .125, .125, 1, 1), "bush": (0, .5, .5, .5, 1, 1), "sage": (.5, .5, .5, .5, 1, 1)}


def sheet(side, cells, make):
    out = np.zeros((side, side, 4), np.float32)
    for name, (x, y, w, h, *_) in cells.items():
        x0, y0, x1, y1 = (round(v * side) for v in (x, y, x + w, y + h))
        a = make[name](y1 - y0, x1 - x0)
        if a.shape[2] == 3:
            a = np.concatenate([a, np.full((*a.shape[:2], 1), 255, np.float32)], 2)
        out[y0:y1, x0:x1] = a
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def fit(name, h, w, tone, keep=1.0, crop=1.0):
    p = np.asarray(Image.fromarray(np.clip(photo(name, 1024), 0, 255).astype(np.uint8)).crop((0, 0, int(1024 * crop), int(1024 * crop * h / w) if h <= w else int(1024 * crop))).resize((w, h), Image.Resampling.LANCZOS), np.float32)
    lum = p.mean(2, keepdims=True)
    return np.array(tone, np.float32) * (1 + (np.clip(lum / lum.mean(), .3, 1.8) - 1) * keep)


def field(h, w, scale, seed):
    """Soft noise over a picture, about -1 to 1."""
    n = max(h, w)
    return wave(n, (1.0, 1.0), scale, seed)[:h, :w]


def plaster(tone, seed):
    def make(h, w):
        p = fit("white_plaster_02", h, w, tone, .55)
        y = np.arange(h)[:, None] / h
        p *= (1 + .05 * field(h, w, .30, seed) + .03 * field(h, w, .06, seed + 1))[..., None]
        worn = step(field(h, w, .17, seed + 2) + .35 * field(h, w, .03, seed + 3), 1.75, 2.0)[..., None]           # the mud under it
        p = p * (1 - worn) + np.array([170, 118, 84], np.float32) * worn * (1 + .1 * field(h, w, .02, seed + 4))[..., None] + 0 * y[..., None]
        return p
    return make


def tiles(h, w):
    """Barrel tiles: 0.25 m wide, 0.42 m to a row, each burnt its own colour."""
    x, y = np.meshgrid(np.arange(w) / w * 24, np.arange(h) / h * 7)
    rng = np.random.default_rng(5)
    tone = rng.normal(1, .13, (9, 26))[np.clip(y.astype(int), 0, 8), np.clip(x.astype(int), 0, 25)]
    hue = rng.uniform(0, 1, (9, 26))[np.clip(y.astype(int), 0, 8), np.clip(x.astype(int), 0, 25)][..., None]
    round_ = np.sin(np.pi * (x % 1)) ** .7
    lip = np.clip((y % 1 - .86 - .06 * round_) / .06, 0, 1)
    c = np.array([186, 98, 62], np.float32) * (1 - hue) + np.array([158, 74, 48], np.float32) * hue
    return c * (tone * (.42 + .68 * round_) * (1 - .55 * lip) * (1 + .08 * field(h, w, .03, 8)))[..., None]


def planks(h, w):
    return fit("wood_planks", h, w, (112, 76, 50), 1.1, .5)


def arched(inner, frame=(150, 128, 104)):
    """A door's or window's face in an arch, nothing outside it."""
    def make(h, w):
        big = Image.new("L", (w * 2, h * 2), 0)
        d = ImageDraw.Draw(big)
        r = min(w, h * .9)
        d.ellipse([0, 0, 2 * w - 1, 2 * r - 1], fill=255)
        d.rectangle([0, r, 2 * w - 1, 2 * h], fill=255)
        a = np.asarray(big.resize((w, h), Image.Resampling.BOX), np.float32)
        small = np.asarray(big.resize((int(w * .84), int(h * .92)), Image.Resampling.BOX), np.float32)
        core = np.zeros((h, w), np.float32)
        x0 = (w - small.shape[1]) // 2
        core[h - small.shape[0]:, x0:x0 + small.shape[1]] = small
        rgb = np.where(core[..., None] > 128, inner(h, w), np.array(frame, np.float32))
        return np.concatenate([rgb, np.where(a > 128, 255, 0)[..., None]], 2).astype(np.float32)
    return make


def door_face(tone):
    def make(h, w):
        p = planks(h, w) * (np.array(tone, np.float32) / [112, 76, 50])
        x = np.arange(w)[None] / w
        y = np.arange(h)[:, None] / h
        seam = np.exp(-((((x * 6) % 1) - .5) / .06) ** 2) * .45
        band = np.exp(-((y - .32) / .018) ** 2) + np.exp(-((y - .78) / .018) ** 2)
        mid = np.exp(-((x - .5) / .012) ** 2) * .8
        return p * (1 - np.clip(seam + .6 * band + mid, 0, .85))[..., None]
    return make


def window_face(h, w):
    x, y = np.arange(w)[None] / w, np.arange(h)[:, None] / h
    glass = np.array([44, 40, 42], np.float32) * (1 + .5 * (1 - y))[..., None] * np.ones((h, w, 1), np.float32)
    bars = (np.abs(((x * 5) % 1) - .5) < .10) | (np.abs(((y * 4) % 1) - .5) < .07)
    return np.where(bars[..., None], np.array([92, 58, 38], np.float32), glass)


def casa_sheet():
    solid = lambda tone: lambda h, w: np.array(tone, np.float32) * (1 + .1 * field(h, w, .1, 3))[..., None]
    return sheet(2048, CASA, {"white": plaster((246, 238, 224), 20), "cream": plaster((226, 196, 146), 30), "rose": plaster((206, 128, 92), 40), "tile": tiles, "wood": planks,
                              "door": arched(door_face((126, 74, 44))), "gate": arched(door_face((134, 86, 54)), (196, 170, 136)), "blue": arched(door_face((52, 104, 116))),
                              "window": arched(window_face), "dark": solid((38, 30, 28)), "stone": lambda h, w: fit("stone_wall", h, w, (164, 124, 96), 1.0), "pot": solid((178, 96, 62))})


def bush(leaf, twig, seed, tall):
    """A shrub's card: twigs from one foot, small leaves along them."""
    def make(h, w):
        k = 2
        im = Image.new("RGBA", (w * k, h * k), (*[int(c * .8) for c in leaf], 0))
        d = ImageDraw.Draw(im)
        rng = np.random.default_rng(seed)
        W, H = w * k, h * k

        def grow(x, y, a, long, wide, depth):
            for _ in range(5):
                x1, y1 = x + math.sin(a) * long / 5, y - math.cos(a) * long / 5
                d.line([(x, y), (x1, y1)], fill=(*twig, 255), width=max(2, int(wide)))
                x, y, a = x1, y1, a + rng.normal(0, .13)
                if depth < 2 and rng.random() < .75:
                    grow(x, y, a + rng.choice([-1, 1]) * rng.uniform(.3, .8), long * rng.uniform(.4, .65), wide * .6, depth + 1)
                if depth > 0:
                    for _ in range(7):
                        r = rng.uniform(.006, .013) * W
                        px, py = x + rng.normal(0, .024 * W), y + rng.normal(0, .02 * W)
                        c = np.array(leaf) * rng.uniform(.62, 1.25) * (.72 + .4 * (1 - py / H))
                        d.ellipse([px - r, py - r * .55, px + r, py + r * .55], fill=(*np.clip(c, 0, 255).astype(int).tolist(), 255))
        for _ in range(11):
            grow(W / 2 + rng.normal(0, .03 * W), H - 2, rng.uniform(-.78, .78), H * rng.uniform(.42, .68) * tall, W * .008, 0)
        return np.asarray(im.resize((w, h), Image.Resampling.BOX), np.float32)
    return make


def plant_sheet():
    def rib(tone, ribs, spine):
        def make(h, w):
            x, y = np.arange(w)[None] / w * ribs, np.arange(h)[:, None] / h
            crest = np.cos((x % 1 - .5) * 2 * np.pi) * .5 + .5
            out = np.array(tone, np.float32) * ((.50 + .62 * crest) * (1 + .09 * field(h, w, .08, 60)))[..., None]
            dots = (np.exp(-(((x % 1) - .5) / .09) ** 2) * (np.abs((y * h / 13) % 1 - .5) < .24))[..., None]
            return out * (1 - .75 * dots) + np.array(spine, np.float32) * .75 * dots
        return make

    def pad(h, w):
        x, y = np.meshgrid(np.arange(w) / w * 7, np.arange(h) / h * 7)
        dots = np.exp(-(((x + .5 * (y.astype(int) % 2)) % 1 - .5) ** 2 + (y % 1 - .5) ** 2) / .012)[..., None]
        return np.array([112, 136, 78], np.float32) * (1 + .12 * field(h, w, .3, 61) + .05 * field(h, w, .04, 62))[..., None] * (1 - dots * .8) + np.array([226, 206, 150], np.float32) * dots * .8

    def leaf(h, w):
        x = np.abs(np.arange(w)[None] / w - .5) * 2
        c = np.array([124, 146, 122], np.float32) * (1.05 - .25 * (1 - x) + .05 * field(h, w, .05, 63))[..., None]
        return np.where((x > .88)[..., None], np.array([196, 184, 122], np.float32), c)
    bark = lambda h, w: fit("wood_planks", h, w, (132, 104, 78), 1.0, .3)
    fruit = lambda h, w: np.array([176, 48, 62], np.float32) * (1 + .1 * field(h, w, .1, 64))[..., None]
    return sheet(1024, PLANT, {"rib": rib((98, 122, 74), 7, (222, 206, 160)), "gold": rib((122, 140, 66), 9, (240, 206, 92)), "pad": pad, "leaf": leaf, "bark": bark, "fruit": fruit,
                               "bush": bush((128, 132, 66), (104, 78, 56), 7, 1.0), "sage": bush((152, 152, 118), (124, 98, 74), 12, .85)})


# ---------------------------------------------------------------------------
# A model
# ---------------------------------------------------------------------------
class Mesh:
    def __init__(self, cells, turn=0.0):
        self.cells, self.v, self.t = cells, [], []
        self.windows = []                                    # each: middle of its foot, wide, high, which side
        a = math.radians(turn)                               # which way it will stand: its light is baked
        self.sun = np.array([base.SUN @ [math.cos(a), 0, math.sin(a)], base.SUN[1], base.SUN @ [-math.sin(a), 0, math.cos(a)]])

    def lit(self, n):
        return float(np.clip(.66 + .46 * max(0.0, np.dot(n, self.sun)) + .06 * n[1], .3, 1.08))

    def uv(self, cell, u, v):
        x, y, w, h, *_ = self.cells[cell]
        e = .012
        return x + w * (e + (1 - 2 * e) * min(max(u, 0), 1)), y + h * (e + (1 - 2 * e) * min(max(v, 0), 1))

    def quad(self, pts, cell, uv=((0, 1), (1, 1), (1, 0), (0, 0)), shade=None, normal=None):
        p = [np.asarray(q, float) for q in pts]
        n = unit(np.cross(p[2] - p[0], p[3] - p[1])) if normal is None else normal
        k = len(self.v)
        for i, (q, (u, v)) in enumerate(zip(p, uv)):
            s = self.lit(n if np.ndim(n) == 1 else n[i]) if shade is None else shade if np.isscalar(shade) else shade[i]
            self.v.append((*q, *self.uv(cell, u, v), s))
        self.t += [(k, k + 1, k + 2), (k, k + 2, k + 3)]

    def wall(self, a, b, y0, top, cell, seed=0.0, n=None):
        """A wall from a to b (x, z), from y0 up to top (a height, or a function of the way along it); its front to the right of a to b's left."""
        a, b = np.array(a, float), np.array(b, float)
        long = np.linalg.norm(b - a)
        f = top if callable(top) else (lambda t: top)
        m = n or (14 if callable(top) else 1)
        W, H = self.cells[cell][4:6]
        d = (b - a) / long
        nrm = np.array([d[1], 0, -d[0]])
        off = seed % 1 * max(0, 1 - long / W)
        ts = np.unique(np.round([*np.linspace(0, 1, m + 1), *(k * W / long for k in range(1, int(long / W) + 1) if k * W < long)], 5))
        for t0, t1 in zip(ts, ts[1:]):
            p, q = a + (b - a) * t0, a + (b - a) * t1
            turn = int((t0 + t1) / 2 * long / W)               # past the picture's edge it comes back the other way
            u0, u1 = (off + (x if turn % 2 == 0 else 1 - x) for x in (t0 * long / W - turn, t1 * long / W - turn))
            rows = [y0, min(.5, f(t0)), None]
            for low, high, s0, s1 in ((rows[0], rows[1], .62, .84), (rows[1], None, .84, 1.0)):    # darker at its foot
                h0, h1 = (high, high) if high is not None else (f(t0), f(t1))
                l = self.lit(nrm)
                self.quad([(p[0], low, p[1]), (q[0], low, q[1]), (q[0], h1, q[1]), (p[0], h0, p[1])], cell,
                          [(u0, 1 - (low - y0) / H), (u1, 1 - (low - y0) / H), (u1, 1 - (h1 - y0) / H), (u0, 1 - (h0 - y0) / H)],
                          shade=(l * s0, l * s0, l * s1, l * s1), normal=nrm)

    def cope(self, a, b, top, thick, cell):
        """The top of a wall so thick, inwards."""
        a, b = np.array(a, float), np.array(b, float)
        d = unit(b - a)
        inn = np.array([-d[1], d[0]]) * thick
        f = top if callable(top) else (lambda t: top)
        ts = np.linspace(0, 1, 15 if callable(top) else 2)
        for t0, t1 in zip(ts, ts[1:]):
            p, q = a + (b - a) * t0, a + (b - a) * t1
            self.quad([(p[0], f(t0), p[1]), (q[0], f(t1), q[1]), (q[0] + inn[0], f(t1), q[1] + inn[1]), (p[0] + inn[0], f(t0), p[1] + inn[1])], cell, ((0, .1), (.2, .1), (.2, 0), (0, 0)), normal=UP)

    def box(self, c, half, cell, y=0.0, span=(.3, .3)):
        x, h, z = half
        cx, cy, cz = c[0], c[1] + y, c[2]
        P = lambda i, j, k: (cx + i * x, cy + j * h, cz + k * z)
        u, v = span
        uv = ((0, v), (u, v), (u, 0), (0, 0))
        for q in ([P(-1, -1, -1), P(1, -1, -1), P(1, 1, -1), P(-1, 1, -1)], [P(1, -1, -1), P(1, -1, 1), P(1, 1, 1), P(1, 1, -1)], [P(1, -1, 1), P(-1, -1, 1), P(-1, 1, 1), P(1, 1, 1)],
                  [P(-1, -1, 1), P(-1, -1, -1), P(-1, 1, -1), P(-1, 1, 1)], [P(-1, 1, -1), P(1, 1, -1), P(1, 1, 1), P(-1, 1, 1)]):
            mid = np.mean(q, 0) - (cx, cy, cz)
            self.quad(q, cell, uv, normal=unit(mid))

    def tube(self, path, radii, sides, cell, ribs=0.0, v_long=1.0, cap=True):
        """A round stem along a path; ribs: how far every second line stands in."""
        path = [np.asarray(p, float) for p in path]
        rings, normals = [], []
        for i, p in enumerate(path):
            way = unit(path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)])
            a = unit(np.cross(way, [0.0, 0.0, 1.0] if abs(way[2]) < .9 else [1.0, 0, 0]))
            b = np.cross(way, a)
            ang = 2 * np.pi * np.arange(sides + 1) / sides
            out = np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b
            r = radii[i] * np.where(np.arange(sides + 1) % 2, 1 - ribs, 1)
            rings.append(p + out * r[:, None])
            normals.append(out)
        came = np.concatenate([[0], np.cumsum([np.linalg.norm(q - p) for p, q in zip(path, path[1:])])])
        for i in range(len(path) - 1):
            for k in range(sides):
                u0, u1 = (k / sides * 2) % 1, ((k + 1) / sides * 2) % 1 or 1.0
                v0, v1 = (1 - (came[j] / v_long) % 1.0001 for j in (i, i + 1))
                if v1 > v0:
                    v1 = max(0.0, v0 - (came[i + 1] - came[i]) / v_long)
                dark = [.80 if (k + j) % 2 else 1.06 for j in (0, 1, 1, 0)] if ribs else [1] * 4
                foot = [.72 + .28 * min(1, q / .6) for q in (came[i], came[i], came[i + 1], came[i + 1])]
                sh = [self.lit(n) * d * f for n, d, f in zip((normals[i][k], normals[i][k + 1], normals[i + 1][k + 1], normals[i + 1][k]), dark, foot)]
                self.quad([rings[i][k], rings[i][k + 1], rings[i + 1][k + 1], rings[i + 1][k]], cell, ((u0, v0), (u1, v0), (u1, v1), (u0, v1)), shade=sh)
        if cap:
            top = path[-1] + unit(path[-1] - path[-2]) * radii[-1] * .35
            for k in range(0, sides, 2):
                self.quad([rings[-1][k], rings[-1][k + 1], rings[-1][min(k + 2, sides)], top], cell, ((.1, .2), (.3, .2), (.5, .2), (.3, .05)), shade=self.lit(UP))

    def card(self, wide, high, cell, count=3, sink=.08, turn=0.0):
        for k in range(count):
            a = turn + math.pi * k / count
            x, z = math.cos(a) * wide / 2, math.sin(a) * wide / 2
            for s in (1, -1):
                self.quad([(-x * s, -sink, -z * s), (x * s, -sink, z * s), (x * s, high, z * s), (-x * s, high, -z * s)], cell, ((0, 1), (1, 1), (1, 0), (0, 0)) if s > 0 else ((1, 1), (0, 1), (0, 0), (1, 0)),
                          shade=(.62, .62, .98, .98))

    def write(self, path, picture):
        write_model(path, self.v, self.t, (picture,))
        return len(self.t)


# ---------------------------------------------------------------------------
# The houses
# ---------------------------------------------------------------------------
def shell(m, w, d, h, plaster, parapet=None, back=None, roof=True):
    """Four walls (half w, half d), a parapet's line over the front, a flat roof within them."""
    f = parapet or h
    m.wall((-w, -d), (w, -d), -DEEP, f, plaster, .2)
    m.wall((w, -d), (w, d), -DEEP, back or h, plaster, .7)
    m.wall((w, d), (-w, d), -DEEP, back or h, plaster, .4)
    m.wall((-w, d), (-w, -d), -DEEP, back or h, plaster, .9)
    if roof:
        t = .38
        for a, b, top in (((-w, -d), (w, -d), f), ((w, -d), (w, d), back or h), ((w, d), (-w, d), back or h), ((-w, d), (-w, -d), back or h)):
            m.cope(a, b, top, t, plaster)
        y = h - .5
        m.quad([(-w + t, y, -d + t), (w - t, y, -d + t), (w - t, y, d - t), (-w + t, y, d - t)], plaster, ((0, 1), (.9, 1), (.9, 0), (0, 0)), shade=.62)
        for a, b, n in (((-w + t, d - t), (w - t, d - t), (0, 0, -1)), ((-w + t, -d + t), (-w + t, d - t), (1, 0, 0)), ((w - t, -d + t), (w - t, d - t), (-1, 0, 0)), ((-w + t, -d + t), (w - t, -d + t), (0, 0, 1))):
            m.quad([(a[0], y, a[1]), (b[0], y, b[1]), (b[0], h - .02, b[1]), (a[0], h - .02, a[1])], plaster, ((0, .1), (.8, .1), (.8, 0), (0, 0)), normal=np.array(n, float))


def opening(m, x, y, z, w, h, cell, side="front", deep=.05):
    """A door or window's face on a wall, and the sill or step under it."""
    if cell == "window":
        m.windows.append((x, y, z, w, h, side, deep))
    if side == "front":
        m.quad([(x - w / 2, y, z - deep), (x + w / 2, y, z - deep), (x + w / 2, y + h, z - deep), (x - w / 2, y + h, z - deep)], cell, normal=np.array([0, 0, -1.0]))
        if cell == "window":
            m.box((x, y - .06, z - .08), (w / 2 + .1, .06, .12), "white")
    else:
        s = 1 if side == "right" else -1
        m.quad([(x + s * deep, y, z - s * w / 2), (x + s * deep, y, z + s * w / 2), (x + s * deep, y + h, z + s * w / 2), (x + s * deep, y + h, z - s * w / 2)], cell, normal=np.array([s, 0, 0.0]))


def vigas(m, w, z, y, count, out=.55):
    """The roof beams' round ends out of the wall."""
    for x in np.linspace(-w + .8, w - .8, count):
        m.tube([(x, y, z + .1), (x, y, z - out)], [.11, .10], 6, "wood", v_long=3)


def tiled(m, x0, x1, z0, y0, z1, y1, thick=.14):
    """A slope of roof tiles from its eave (z0, y0) to its ridge (z1, y1)."""
    n = max(1, math.ceil((x1 - x0) / 6))
    long = math.hypot(z1 - z0, y1 - y0)
    s = 1 if z1 > z0 else -1
    for i in range(n):
        a, b = x0 + (x1 - x0) * i / n, x0 + (x1 - x0) * (i + 1) / n
        if s < 0:
            a, b = b, a
        u, v = abs(b - a) / 6, min(1, long / 3)
        m.quad([(a, y0, z0), (b, y0, z0), (b, y1, z1), (a, y1, z1)], "tile", ((0, v), (u, v), (u, 0), (0, 0)))
        m.quad([(a, y0 - thick, z0), (b, y0 - thick, z0), (b, y0, z0), (a, y0, z0)], "tile", ((0, .08), (u, .08), (u, 0), (0, 0)), shade=.6)
    m.quad([(x1, y0 - thick, z0), (x0, y0 - thick, z0), (x0, y1 - thick, z1), (x1, y1 - thick, z1)], "wood", shade=.32)


def pot(m, x, z, r=.24, plant=None):
    m.tube([(x, 0, z), (x, r * 1.0, z), (x, r * 1.7, z), (x, r * 2.0, z)], [r * .6, r, r * .85, r * .95], 8, "pot", cap=False)
    m.quad([(x - r, r * 1.8, z - r), (x + r, r * 1.8, z - r), (x + r, r * 1.8, z + r), (x - r, r * 1.8, z + r)], "dark", shade=.5)


def casona(m):
    """Leo's first picture: rounded parapets that rise and fall, an arched wooden gate, beam ends in a row."""
    def top(t):
        x = abs(t - .5) * 2
        return 3.35 + 1.05 * (1 / (1 + math.exp((x - .42) * 26))) + .75 * max(0, 1 - ((x - 1.0) / .16) ** 2) ** .5 * (x > .84)
    shell(m, 5.8, 3.8, 3.4, "white", top)
    m.wall((5.8, -2.6), (9.6, -2.6), -DEEP, lambda t: 2.3 + .35 * math.cos(t * math.pi * 2), "white", .1)      # the yard's wall
    m.cope((5.8, -2.6), (9.6, -2.6), lambda t: 2.3 + .35 * math.cos(t * math.pi * 2), .35, "white")
    m.wall((9.6, -2.25), (5.8, -2.25), -DEEP, 1.95, "white", .5)
    opening(m, 0, 0, -3.8, 2.3, 2.75, "gate")
    for x in (-3.8, 3.7):
        opening(m, x, 1.0, -3.8, 1.0, 1.35, "window")
    opening(m, 7.7, 0, -2.6, 1.1, 1.95, "blue")
    opening(m, -5.8, 1.0, 0, 1.0, 1.3, "window", "left")
    vigas(m, 5.6, -3.8, 3.02, 9)
    pot(m, -1.7, -4.3)
    pot(m, 1.8, -4.35, .28)


def porche(m):
    """The second: a curved gable, and a porch of clay tiles on timber posts."""
    def top(t):
        x = abs(t - .5) * 2
        return 3.1 + 1.9 * math.exp(-(x / .34) ** 4) + .45 * math.exp(-((x - .97) / .07) ** 2)
    shell(m, 5.2, 3.6, 3.15, "white", top)
    tiled(m, -5.5, 5.5, -6.1, 2.35, -3.6, 3.0)
    for x in (-5.1, -1.8, 1.8, 5.1):
        m.box((x, 1.1, -5.8), (.11, 1.2, .11), "wood")
        m.box((x, -.5, -5.8), (.22, .75, .22), "stone")
    m.box((0, 2.2, -5.8), (5.4, .10, .10), "wood", span=(1, .1))
    m.box((0, -.72, -4.9), (5.5, .80, 1.2), "stone", span=(1, .15))
    opening(m, 0, .06, -3.6, 1.35, 2.2, "door")
    for x in (-3.3, 3.3):
        opening(m, x, .95, -3.6, 1.05, 1.25, "window")
    opening(m, 5.2, .95, .4, 1.0, 1.25, "window", "right")
    m.tube([(0, 3.9, -3.55), (0, 3.9, -3.68)], [.42, .42], 12, "dark")
    pot(m, -2.5, -4.4, .3)
    pot(m, 4.4, -5.2, .26)


def casita(m, plaster="cream"):
    """The third: a small house under a tiled roof, arched windows."""
    w, d, h = 4.4, 3.2, 2.7
    shell(m, w, d, h, plaster, roof=False)
    ridge = h + 1.55
    for s in (-1, 1):                                        # its gables
        p = [(s * w, h, -s * -d), (s * w, h, -s * d), (s * w, ridge, 0)]
        m.quad([p[0], p[1], p[2], p[2]] if s < 0 else [p[0], p[1], p[2], p[2]], plaster, ((0, .5), (.8, .5), (.4, .1), (.4, .1)), normal=np.array([s, 0, 0.0]))
    tiled(m, -w - .45, w + .45, -d - .6, h - .28, 0, ridge + .08)
    tiled(m, -w - .45, w + .45, d + .6, h - .28, 0, ridge + .08)
    m.tube([(-w - .45, ridge + .10, 0), (w + .45, ridge + .10, 0)], [.15, .15], 6, "tile", v_long=9)
    m.box((2.7, ridge + .1, 1.0), (.35, .8, .35), plaster)
    opening(m, 0, 0, -d, 1.15, 2.1, "door")
    for x in (-2.6, 2.6):
        opening(m, x, .85, -d, 1.05, 1.3, "window")
    opening(m, w, .85, 0, 1.0, 1.25, "window", "right")
    opening(m, -w, .85, 0, 1.0, 1.25, "window", "left")
    pot(m, -1.2, -d - .45, .28)
    pot(m, 1.3, -d - .4, .22)


def tienda(m):
    """A long low house of rose plaster behind three arches."""
    w, d, h = 7.0, 3.4, 3.2
    shell(m, w, d, h, "rose", lambda t: h + .5 + .4 * math.exp(-((t - .5) / .12) ** 4))
    vigas(m, 6.8, -d, 2.95, 11, .45)
    for i, x in enumerate((-4.9, -2.45, 0, 2.45, 4.9)):
        opening(m, x, 0 if i in (1, 3) else .9, -d, 1.3 if i in (1, 3) else 1.05, 2.25 if i in (1, 3) else 1.3, "blue" if i in (1, 3) else "window")
    m.box((0, -.72, -d - .75), (6.6, .78, .75), "stone", span=(1, .15))
    m.box((-4.9, .28, -d - .9), (1.0, .06, .22), "wood")
    for x in (-5.7, -4.1):
        m.box((x, .1, -d - .9), (.06, .15, .2), "wood")
    pot(m, 3.7, -d - .5, .3)
    pot(m, 6.2, -d - .6, .24)


def capilla(m):
    """The chapel: a white front with a bell in its gable."""
    w, d = 3.6, 6.2
    f = lambda t: 4.6 + 2.5 * math.exp(-(abs(t - .5) * 2 / .36) ** 4) + .6 * math.exp(-((abs(t - .5) * 2 - .95) / .09) ** 2)
    shell(m, w, d, 4.4, "white", f)
    m.wall((w, -d + .4), (-w, -d + .4), 3.9, f, "white", .3)
    opening(m, 0, 0, -d, 1.8, 3.0, "door")
    opening(m, 0, 4.7, -d, 1.0, 1.5, "dark" if False else "window")
    m.tube([(0, 5.9, -d - .12), (0, 5.45, -d - .12), (0, 5.2, -d - .12)], [.12, .22, .34], 8, "gate")
    m.box((0, 7.65, -d + .2), (.06, .55, .06), "wood")
    m.box((0, 7.8, -d + .2), (.28, .055, .055), "wood")
    for z in (-2.5, 1.0, 4.0):
        opening(m, w, 1.8, z, .8, 1.5, "window", "right")
        opening(m, -w, 1.8, z, .8, 1.5, "window", "left")
    m.box((0, -.7, -d - .8), (2.4, .80, .8), "stone", span=(.8, .15))


def muro(m):
    """A length of low adobe wall."""
    f = lambda t: 1.15 + .12 * math.sin(t * 9) - .25 * (abs(t - .5) > .46)
    m.wall((-3, -.2), (3, -.2), -DEEP, f, "white", .3, 8)
    m.wall((3, .2), (-3, .2), -DEEP, f, "white", .6, 8)
    m.cope((-3, -.2), (3, -.2), f, .4, "white")
    for x, s in ((3, 1), (-3, -1)):
        m.quad([(x, -DEEP, -.2 * s), (x, -DEEP, .2 * s), (x, .95, .2 * s), (x, .95, -.2 * s)], "white", ((0, .3), (.05, .3), (.05, 0), (0, 0)), normal=np.array([s, 0, 0.0]))


def pozo(m):
    """The well."""
    m.tube([(0, -.5, 0), (0, .8, 0), (0, .95, 0)], [1.05, 1.05, 1.0], 14, "stone", v_long=4, cap=False)
    m.quad([(-.7, .6, -.7), (.7, .6, -.7), (.7, .6, .7), (-.7, .6, .7)], "dark", shade=.4)
    for x in (-1.0, 1.0):
        m.box((x, 1.5, 0), (.09, 1.1, .09), "wood")
    m.tube([(-1.1, 2.0, 0), (1.1, 2.0, 0)], [.09, .09], 6, "wood")
    tiled(m, -1.4, 1.4, -1.0, 2.35, 0, 3.0)
    tiled(m, -1.4, 1.4, 1.0, 2.35, 0, 3.0)


def alcorque(m):
    """What the villagers built round a pine: a ring of whitewashed stone, dark watered earth in it, the trunk limed against the ants."""
    ring = [(math.cos(a) * r, math.sin(a) * r) for r in (1.35, 1.08) for a in np.linspace(0, 2 * math.pi, 15)]
    for k in range(14):
        a, b, c, d = ring[k], ring[k + 1], ring[15 + k + 1], ring[15 + k]
        out = unit(np.array([a[0] + b[0], 0, a[1] + b[1]]))
        P = lambda p, y: (p[0], y, p[1])
        l = m.lit(out)
        m.quad([P(a, -DEEP), P(b, -DEEP), P(b, .46), P(a, .46)], "white", ((0, .3), (.08, .3), (.08, 0), (0, 0)), shade=(l * .6, l * .6, l, l))
        m.quad([P(b, -DEEP), P(a, -DEEP), P(a, .46), P(b, .46)], "white", ((0, .3), (.08, .3), (.08, 0), (0, 0)), shade=(l * .6, l * .6, l, l))
        m.quad([P(a, .46), P(b, .46), P(c, .46), P(d, .46)], "white", ((0, .05), (.08, .05), (.08, 0), (0, 0)), normal=UP)
        m.quad([P(d, .46), P(c, .46), P(b, .46), P(a, .46)], "white", ((0, .05), (.08, .05), (.08, 0), (0, 0)), shade=1.0)
        for q in ([P(c, .1), P(d, .1), P(d, .46), P(c, .46)], [P(d, .1), P(c, .1), P(c, .46), P(d, .46)]):
            m.quad(q, "white", ((0, .1), (.08, .1), (.08, 0), (0, 0)), shade=.62)
        for q in ([P(c, .3), P(d, .3), (0, .36, 0)], [P(d, .3), P(c, .3), (0, .36, 0)]):
            m.quad([*q, q[2]], "pot", ((.3, .4), (.5, .4), (.4, .5), (.4, .5)), shade=.45)


PINES = {"pino_a": ("pine_umbrella", 8.6, .345), "pino_b": ("pine_aleppo", 9.4, .30)}      # Raceway #3's (make_pines.py): how tall, and the lime round the trunk


def pine(folder, name):
    """One of make_pines.py's trees at its height in metres, its trunk's foot limed (a sleeve of its own, `name`_cal)."""
    source, high, thick = PINES[name]
    v, t, near = [], [], []
    for line in (base.ROOT / "assets" / "trees" / f"{source}.mesh").read_text().splitlines():
        q = line.split()
        if q and q[0] == "v":
            x = [float(c) for c in q[1:7]]
            v.append((x[0] * high, x[1] * high, x[2] * high, *x[3:]))
        elif q and q[0] == "t":
            t.append([int(c) for c in q[1:4]])
            near.append(int(q[4]))
    wide = max(math.hypot(p[0], p[2]) for p in v)
    spread = wide / {"pine_umbrella": 6.24 / 12, "pine_aleppo": 4.80 / 12}[source] / high       # the mesh is as wide as its card asks
    v = [(p[0] / spread, p[1], p[2] / spread, *p[3:]) for p in v]
    (folder / "pine.png").write_bytes((base.ROOT / "assets" / "trees" / f"{source}.png").read_bytes())
    write_model(folder / f"{name}.nfm", v, t, ("pine.png",), near=near)
    foot = np.array([(p[0], p[2]) for p in v if p[1] < .3 and math.hypot(p[0], p[2]) < 1.0]).mean(0)
    up = np.array([(p[0], p[2]) for p in v if 1.0 < p[1] < 2.4 and math.hypot(p[0], p[2]) < 1.2] or [foot]).mean(0)
    m = Mesh(CASA)
    m.tube([(foot[0], .2, foot[1]), ((foot[0] + up[0]) / 2, .9, (foot[1] + up[1]) / 2), (up[0], 1.55, up[1])], [thick, thick * .96, thick * .92], 10, "white", v_long=8, cap=False)
    m.write(folder / f"{name}_cal.nfm", "casa.png")
    return len(t)


HOUSES = {"alcorque": (alcorque, (1.15, 1.15), 2.2), "casona": (casona, (5.8, 3.8), 4.4), "porche": (porche, (5.4, 4.8), 4.0), "casita": (casita, (4.6, 3.4), 3.6), "casita_rose": (lambda m: casita(m, "rose"), (4.6, 3.4), 3.6),
          "tienda": (tienda, (7.0, 3.9), 3.8), "capilla": (capilla, (3.7, 6.4), 6.5), "muro": (muro, (3.0, .3), 1.2), "pozo": (pozo, (1.1, 1.1), 2.5)}


# ---------------------------------------------------------------------------
# The plants
# ---------------------------------------------------------------------------
def arm(m, y, a, out, up, r):
    c, s = math.cos(a), math.sin(a)
    p = [(c * k, y + h, s * k) for k, h in ((.1, 0), (out * .65, .02), (out, .22), (out * 1.04, .6), (out * 1.02, up))]
    m.tube(p, [r * .8, r * .95, r, r, r * .72], 8, "rib", .16)


def saguaro(arms, tall, seed):
    def make(m):
        rng = np.random.default_rng(seed)
        m.tube([(0, y, 0) for y in (-.4, tall * .3, tall * .7, tall * .94, tall)], [.27, .30, .30, .24, .13], 12, "rib", .15)
        for k in range(arms):
            arm(m, tall * rng.uniform(.34, .56), k * 2 * math.pi / max(arms, 1) + rng.uniform(-.4, .4), rng.uniform(.75, 1.0), tall * rng.uniform(.26, .42), .19)
    return make


def organ_pipe(m):
    """Many stems from one foot."""
    rng = np.random.default_rng(4)
    for k in range(11):
        a, r = k * 2.4, .16 + .075 * k
        h = rng.uniform(2.3, 3.7) * (1 - .03 * k)
        c, s = math.cos(a), math.sin(a)
        m.tube([(c * r * .5, -.3, s * r * .5), (c * r * 1.15, .5, s * r * 1.15), (c * r * 1.4, h * .9, s * r * 1.4), (c * r * 1.42, h, s * r * 1.42)], [.12, .145, .14, .07], 8, "rib", .18)


def prickly_pear(m):
    """Flat pads, one growing on another, red fruit on their rims."""
    rng = np.random.default_rng(9)

    def pad(foot, a, lean, r, depth):
        way = unit(np.array([math.cos(a) * math.sin(lean), math.cos(lean), math.sin(a) * math.sin(lean)]))
        face = a + math.pi / 2 + rng.uniform(-.5, .5)
        side = unit(np.cross(way, [math.cos(face), 0, math.sin(face)]))
        n = unit(np.cross(side, way))
        c = foot + way * r * .95
        ring = [c + (side * math.cos(t) * .74 + way * math.sin(t)) * r for t in np.linspace(0, 2 * math.pi, 11)[:-1]]
        for s in (1, -1):
            mid = c + n * s * r * .16
            for i in range(0, 10, 2):
                q = [ring[i], ring[(i + 1) % 10], ring[(i + 2) % 10]]
                uv = [(.5 + .46 * math.cos(t), .5 - .46 * math.sin(t)) for t in (2 * math.pi * j / 10 for j in (i, i + 1, i + 2))]
                l = m.lit(n * s) * (.75 + .25 * min(1, c[1]))
                m.quad([*(q if s > 0 else q[::-1]), mid], "pad", [*(uv if s > 0 else uv[::-1]), (.5, .5)], shade=[l * .92, l * .92, l * .92, l * 1.05])
        if depth == 0:
            for t in (.9, 1.57, 2.2):
                p = c + (side * math.cos(t) * .74 + way * math.sin(t)) * r
                m.tube([p, p + way * .12], [.045, .05], 5, "fruit")
            return
        for t in rng.choice([.55, 1.1, 1.75, 2.4], 2 if depth > 1 else rng.integers(1, 3), False):
            p = c + (side * math.cos(t) * .70 + way * math.sin(t) * .95) * r
            pad(p, a + (t < 1.57) * .4 - .2 + rng.uniform(-.7, .7), lean + rng.uniform(-.1, .55), r * rng.uniform(.74, .92), depth - 1)
    for k in range(5):
        a = k * 1.26 + rng.uniform(-.3, .3)
        pad(np.array([math.cos(a) * .22, -.10, math.sin(a) * .22]), a, rng.uniform(.25, .8), rng.uniform(.27, .36), 2)


def barrels(m):
    """Golden barrels, three together."""
    for x, z, r in ((0, 0, .42), (.72, .22, .30), (.12, -.66, .24)):
        m.tube([(x, y * r, z) for y in (-.3, .25, .85, 1.35, 1.62)], [r * .72, r * .96, r, r * .72, r * .30], 14, "gold", .12)


def agave(m):
    rng = np.random.default_rng(12)
    for ring, (count, lean, long) in enumerate(((9, 1.18, 1.05), (8, .82, 1.05), (6, .42, .90))):
        for k in range(count):
            a = 2 * math.pi * (k + .5 * ring) / count + rng.uniform(-.1, .1)
            out, side = np.array([math.cos(a), 0, math.sin(a)]), np.array([-math.sin(a), 0, math.cos(a)])
            pts = [out * (.06 + long * t * math.sin(lean + .25 * t)) + UP * (long * t * math.cos(lean) + .05) for t in (0, .5, 1.0)]
            wide = (.10, .115, .012)
            for i in (0, 1):
                for s in (1, -1):
                    q = [pts[i] - side * wide[i] * s, pts[i] + side * wide[i] * s, pts[i + 1] + side * wide[i + 1] * s, pts[i + 1] - side * wide[i + 1] * s]
                    m.quad(q, "leaf", ((0, 1), (1, 1), (1, 0), (0, 0)), shade=[(.55 if i == 0 else .85)] * 2 + [(.85 if i == 0 else 1.0)] * 2)


def yucca(m):
    """A Joshua tree's kind: a forked trunk, tufts of blades at its ends."""
    rng = np.random.default_rng(15)

    def tuft(c, r):
        for k in range(16):
            a, up = k * 2.4, rng.uniform(-.35, 1.2)
            out = unit(np.array([math.cos(a) * math.cos(up), math.sin(up), math.sin(a) * math.cos(up)]))
            side = unit(np.cross(out, UP + .01)) * .035
            for s in (1, -1):
                m.quad([c - side * s, c + side * s, c + out * r + side * .1 * s, c + out * r - side * .1 * s], "leaf", shade=(.5, .5, 1, 1))
    m.tube([(0, -.3, 0), (.05, .9, 0), (.02, 1.7, .05)], [.20, .16, .15], 7, "bark", cap=False)
    for a, h in ((.4, 1.3), (2.6, 1.0), (4.6, 1.5)):
        e = np.array([math.cos(a) * .75, 1.7 + h, math.sin(a) * .75])
        m.tube([(.02, 1.65, .05), (math.cos(a) * .55, 1.8 + h * .4, math.sin(a) * .55), e], [.13, .11, .10], 6, "bark", cap=False)
        tuft(e, .62)


PLANTS = {"saguaro_a": (saguaro(3, 5.4, 1), 480), "saguaro_b": (saguaro(2, 4.4, 2), 480), "saguaro_c": (saguaro(0, 3.2, 3), 420), "organ_pipe": (organ_pipe, 420), "prickly_pear": (prickly_pear, 300),
          "barrels": (barrels, 220), "agave": (agave, 240), "yucca": (yucca, 420), "bush": (lambda m: m.card(2.3, 1.5, "bush"), 300), "sage": (lambda m: m.card(1.7, 1.0, "sage"), 260)}


# ---------------------------------------------------------------------------
# The bridges, and the road from afar
# ---------------------------------------------------------------------------
TILED = {"all": (0, 0, 1, 1, 6, 6)}


class Free(Mesh):
    """A mesh whose picture repeats: u and v as they come."""

    def __init__(self):
        super().__init__(TILED)

    def uv(self, cell, u, v):
        return u, v


def bridge(folder, file, rd, land, a, z):
    """A deck over its parapets, two arched ribs under it from cliff to cliff, a pair of posts every other slice."""
    m = Free()
    foot = np.round(rd.pos[(a + z) // 2] / 12) * 12.0
    out = lambda s, x, y: rd.pos[s] + rd.right[s] * x + UP * y - foot
    w = [rd.wall[s] + Own_walk for s in range(a, z + 1)]
    span = (z - a) * rd.step
    rise = min(.30 * span, 34.0)
    S = 6.0
    came = lambda s: (s - a) * rd.step / S
    under = lambda s: -2.4 - rise * (2 * (s - a) / (z - a) - 1) ** 2      # the ribs' upper face under the road
    for s in range(a, z):
        e, i, j = s + 1, s - a, s - a + 1
        u0, u1 = came(s), came(e)

        def strip(p, q, v0, v1, shade=None):
            m.quad([out(s, *p(i)), out(e, *p(j)), out(e, *q(j)), out(s, *q(i))], "all", ((u0, v0), (u1, v0), (u1, v1), (u0, v1)), shade=shade)
        for sg in (-1, 1):
            edge, inner = (lambda k, d=0.0: sg * (w[k] + d)), None
            strip(lambda k: (edge(k, .40), -1.5), lambda k: (edge(k, .40), .95), .4, 0, shade=.88 if sg > 0 else .62)        # its side
            strip(lambda k: (edge(k, 0), .95), lambda k: (edge(k, .40), .95), 0, .07, shade=1.0)
            strip(lambda k: (edge(k, 0), -.2), lambda k: (edge(k, 0), .95), .2, 0, shade=.72 if sg > 0 else .92)              # and towards the road
        strip(lambda k: (-w[k] - .4, -1.5), lambda k: (w[k] + .4, -1.5), 0, 3.5, shade=.34)
        for sg in (-1, 1):
            x0, x1 = (lambda k: sg * (w[k] - 4.6)), (lambda k: sg * (w[k] - 1.6))
            y = lambda k: under(a + k)
            strip(lambda k: (x1(k), y(k) - 2.6), lambda k: (x1(k), y(k)), .45, 0, shade=.84 if sg > 0 else .60)
            strip(lambda k: (x0(k), y(k) - 2.6), lambda k: (x0(k), y(k)), .45, 0, shade=.50)
            strip(lambda k: (x0(k), y(k)), lambda k: (x1(k), y(k)), 0, .5, shade=.92)
            strip(lambda k: (x0(k), y(k) - 2.6), lambda k: (x1(k), y(k) - 2.6), 0, .5, shade=.32)
            if i % 2 == 1 and y(i) < -3.6:                    # a post
                f = unit(rd.fwd[s] * [1, 0, 1]) * .55
                P = lambda x, y_, k: out(s, x, y_) + f * k
                xa, xb, lo, v = x0(i) + sg * .7, x1(i) - sg * .7, y(i) - .3, (-1.5 - y(i)) / S
                for q, sh in (([(xa, -1), (xb, -1)], .7), ([(xa, 1), (xb, 1)], .7), ([(xb, -1), (xb, 1)], .85 if sg > 0 else .6), ([(xa, -1), (xa, 1)], .5)):
                    m.quad([P(q[0][0], lo, q[0][1]), P(q[1][0], lo, q[1][1]), P(q[1][0], -1.5, q[1][1]), P(q[0][0], -1.5, q[0][1])], "all", ((0, v), (.3, v), (.3, 0), (0, 0)), shade=sh)
    for s, way in ((a, -1), (z, 1)):                          # what it stands on, against the rock at each end
        f = unit(rd.fwd[s] * [1, 0, 1]) * way * 7.0
        for sg in (-1, 1):
            q = [out(s, sg * (w[0] + .4), y) for y in (-rise - 9, 0)]
            m.quad([q[0], q[0] + f, q[1] + f, q[1]], "all", ((0, 7), (1.2, 7), (1.2, 0), (0, 0)), shade=.8 if sg > 0 else .58)
        q = [out(s, x, y) for x, y in ((-w[0] - .4, -rise - 9), (w[0] + .4, -rise - 9), (w[0] + .4, -1.4), (-w[0] - .4, -1.4))]
        m.quad(q, "all", ((0, 7), (4, 7), (4, 0), (0, 0)), shade=.46)
    write_both(folder / f"{file}.nfm", m, "concrete.png")
    return f"object {folder.name}/{file} {foot[0]:.1f} {foot[1]:.1f} {foot[2]:.1f} 0 1 2600 .52", len(m.t)


Own_walk = 1.5                   # build_desert_track.Own.walk: the deck past the wall line


def write_both(path, m, picture):
    write_model(path, m.v, m.t, (picture,))


def far_road(folder, rd, chunk=72):
    """The road a little under itself: what is seen of it past the game's own far distance."""
    lines, count = [], 0
    for s0 in range(0, rd.n, chunk):
        m = Free()
        foot = np.round(rd.pos[(s0 + chunk // 2) % rd.n] / 12) * 12.0
        for second in (False, True):
            mid = rd.second if second else (lambda s: rd.pos[s])
            for s in range(s0, min(s0 + chunk, rd.n)):
                e = (s + 1) % rd.n
                if second and min(rd.off[s], rd.off[e]) < 9 or rd.gap[s] or rd.gap[e]:
                    continue
                k = rd.slant if second else np.ones(rd.n)
                P = lambda q, sg: mid(q) + rd.right[q] * sg * (rd.half[q] + .6) * k[q] - UP * .62 - foot
                t = s % 2 / 2
                m.quad([P(s, -1), P(e, -1), P(e, 1), P(s, 1)], "all", ((0, 1 - t), (0, .5 - t), (2, .5 - t), (2, 1 - t)), shade=.9)
        if m.t:
            write_both(folder / f"far_road_{s0 // chunk}.nfm", m, "road.png")
            lines.append(f"object {folder.name}/far_road_{s0 // chunk} {foot[0]:.1f} {foot[1]:.1f} {foot[2]:.1f} 0 1 2600 .52")
            count += len(m.t)
    return lines, count


# ---------------------------------------------------------------------------
# All of it
# ---------------------------------------------------------------------------
def pictures(folder):
    casa_sheet().save(folder / "casa.png", compress_level=6)
    plant_sheet().save(folder / "plants.png", compress_level=6)
    warm = np.asarray(art.picture(art.concrete(1024)).convert("RGB"), np.float32) * np.array([1.02, .93, .84])
    Image.fromarray(np.clip(warm, 0, 255).astype(np.uint8)).save(folder / "concrete.png", compress_level=6)
    art.picture(art.asphalt(512, art.ROAD)).convert("RGB").save(folder / "road.png", compress_level=6)


GLOW = {"pane": (0, 0, .5, .5, 1, 1), "pool": (.5, 0, .5, .5, 1, 1)}


def glow_sheet():
    """A lit window behind its bars, and a soft round light."""
    def pane(h, w):
        y, x = np.arange(h)[:, None] / h, np.arange(w)[None] / w
        bright = np.clip(1.05 - .9 * ((x - .5) ** 2 + (y - .62) ** 2) - .12 * field(h, w, .2, 71), .4, 1.1)     # the lamp stands low in the room
        bars = (np.abs(((x * 5) % 1) - .5) < .10) | (np.abs(((y * 4) % 1) - .5) < .07)
        return np.stack([255 * bright, 172 * bright ** 1.5, 74 * bright ** 2.2], 2) * np.where(bars, .16, 1)[..., None]

    def pool(h, w):
        y, x = (np.arange(h)[:, None] + .5) / h * 2 - 1, (np.arange(w)[None] + .5) / w * 2 - 1
        a = np.clip(1 - np.hypot(x, y) / .97, 0, 1)
        return np.concatenate([np.ones((h, w, 1)) * np.array([255, 146, 58.0]), 255 * (a * a * (3 - 2 * a))[..., None]], 2).astype(np.float32)
    im = np.asarray(sheet(512, GLOW, {"pane": arched(pane, (0, 0, 0)), "pool": pool})).copy()
    im[256:] = 0
    return Image.fromarray(im)


class Ground:
    """The track's own ground, corner for corner, between two slices: how high it is at a place."""
    def __init__(self, track, a, z):
        A, B, C = [], [], []
        for b in range(a // PER_BLOCK, (z + PER_BLOCK - 1) // PER_BLOCK):
            cols, _ = track.section(b)
            rows = [np.array([c(b * PER_BLOCK + r)[0] for c in cols]) for r in range(PER_BLOCK + 1)]
            for p, q in zip(rows, rows[1:]):
                A += [p[:-1], p[:-1]]
                B += [q[:-1], q[1:]]
                C += [q[1:], p[1:]]
        self.a, self.b, self.c = (np.concatenate(k) for k in (A, B, C))
        e, f = self.b - self.a, self.c - self.a
        self.e, self.f, self.d = e, f, e[:, 0] * f[:, 2] - e[:, 2] * f[:, 0]

    def __call__(self, x, z, about):
        px, pz = x - self.a[:, 0], z - self.a[:, 2]
        with np.errstate(all="ignore"):
            u, v = (px * self.f[:, 2] - pz * self.f[:, 0]) / self.d, (self.e[:, 0] * pz - self.e[:, 2] * px) / self.d
        y = self.a[:, 1] + u * self.e[:, 1] + v * self.f[:, 1]
        on = (np.abs(self.d) > 1e-6) & (u > -1e-3) & (v > -1e-3) & (u + v < 1.002) & (np.abs(y - about) < 4)
        return float(y[on].max()) if on.any() else None


FLOORS = {"porche": (5.5, 6.1, .08), "tienda": (6.6, 4.9, .06), "capilla": (2.4, 7.8, .10)}      # a step before a house: half as wide, how far out, how high


def lit_windows(track, folder, houses, windows):
    """At night about every second house has light in its windows, and that a weak glow on the wall round them and on the ground."""
    glow_sheet().save(folder / "glow.png", compress_level=6)
    rng = np.random.default_rng(track.spec["seed"] + 77)
    homes = [h for h in houses if windows.get(h[0])]
    lit = set()
    for i in range(0, len(homes), 2):                        # of each two neighbours one, so that no end of the village is dark
        lit.add(i + int(rng.integers(2)))
    groups = {}
    for i, h in enumerate(homes):
        if i in lit:
            groups.setdefault(h[1] // 24, []).append(h)
    lines, count = [], 0
    for g, some in sorted(groups.items()):
        ground = Ground(track, max(0, min(h[1] for h in some) - 8), max(h[1] for h in some) + 9)
        foot = np.round(np.mean([h[2] for h in some], 0))
        v, t = [], []

        def face(corners, cell, uv, strong):
            x, y, w, high = GLOW[cell][:4]
            k = len(v)
            for p, (a, b), l in zip(corners, uv, strong):
                v.append((*(p - foot), x + w * (.008 + .984 * a), y + high * (.008 + .984 * b), l))
            t.extend([(k, k + 1, k + 2), (k, k + 2, k + 3)])
        whole = ((0, 1), (1, 1), (1, 0), (0, 0))
        for kind, s, at, X, Z in some:
            wins = windows[kind]
            on = [w for w in wins if rng.random() < .75] or [wins[int(rng.integers(len(wins)))]]
            for x, y, z, w, h, side, deep in on:
                # Its wall: out of it, along it.
                out, way = (-Z, X) if side == "front" else (X, Z) if side == "right" else (-X, -Z)
                mid = at + X * x + Z * z + out * deep
                strong = rng.uniform(.8, 1.0)
                P = lambda a, up, o: mid + way * a + UP * up + out * o
                face([P(-w / 2, y, .02), P(w / 2, y, .02), P(w / 2, y + h, .02), P(-w / 2, y + h, .02)], "pane", whole, [strong] * 4)
                a, c = w * .5 + .75, y + h * .5
                face([P(-a, c - 1.35, .03), P(a, c - 1.35, .03), P(a, c + 1.35, .03), P(-a, c + 1.35, .03)], "pool", whole, [.60 * strong] * 4)
                if y > 3:
                    continue                                 # a gable's: too high for the ground
                # The ground before it: a soft half round, on the ground's own corners.
                wide, far, m, n = 1.9, 3.6, 5, 5
                grid = []
                for j in range(n + 1):
                    for i in range(m + 1):
                        q = P((i / m * 2 - 1) * wide * (.7 + .3 * j / n), 0, j / n * far + .02)
                        high = ground(q[0], q[2], at[1])
                        local = q - at
                        lx, lz = float(local @ X), float(-(local @ Z))
                        if kind in FLOORS and abs(lx) < FLOORS[kind][0] and lz < FLOORS[kind][1]:
                            high = max(high if high is not None else -1e9, at[1] + FLOORS[kind][2])
                        grid.append(q * [1, 0, 1] + UP * ((at[1] if high is None else high) + .06))
                for j in range(n):
                    for i in range(m):
                        k = [j * (m + 1) + i, j * (m + 1) + i + 1, (j + 1) * (m + 1) + i + 1, (j + 1) * (m + 1) + i]
                        uv = [((q % (m + 1)) / m, .42 + .58 * (q // (m + 1)) / n) for q in k]
                        face([grid[q] for q in k], "pool", uv, [.62 * strong] * 4)
        write_model(folder / f"glow_{len(lines)}.nfm", v, t, ("glow.png",), land=2)
        lines.append(f"glow {folder.name}/glow_{len(lines)} {foot[0]:.1f} {foot[1]:.1f} {foot[2]:.1f} 0 1 470 .6")
        count += len(t)
    return lines, len(lit), len(homes), count


def models(folder, windows=None):
    count = {}
    for name, (make, *_) in HOUSES.items():
        m = Mesh(CASA)
        make(m)
        if windows is not None:
            windows[name] = m.windows
        count[name] = m.write(folder / f"{name}.nfm", "casa.png")
    for name in PINES:
        count[name] = pine(folder, name)
    for name, (make, _) in PLANTS.items():
        m = Mesh(PLANT)
        make(m)
        count[name] = m.write(folder / f"{name}.nfm", "plants.png")
    return count


def build(track, folder, say=print):
    rd, land = track.road, track.land
    name = folder.name
    pictures(folder)
    windows, houses = {}, []
    count = models(folder, windows)
    lines, boxes, tris = [], [], 0
    for i, (a, z, _) in enumerate(rd.decks):
        line, n = bridge(folder, f"bridge_{i}", rd, land, a, z)
        lines.append(line)
        tris += n
    more, n = far_road(folder, rd)
    lines += more
    tris += n
    rng = np.random.default_rng(track.spec["seed"])
    left_out = []
    taken = []                                                # where houses stand: x, z, half of their longest
    for h in track.spec["props"]["houses"]:
        kind, s, side, d, yaw = h[:5]
        tree = kind if kind in PINES else None
        kind = "alcorque" if tree else kind
        half, high = HOUSES[kind][1:3]
        at, front = track.stand(s, side, d)
        yaw += front
        c, q = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        x, zz = np.array([c, 0, q]), np.array([-q, 0, c])
        under = [track.floor(at + x * i * half[0] + zz * j * half[1]) for i in (-1, 0, 1) for j in (-1, 0, 1)]
        low = min(under)
        if max(under) - low > 2.6:                            # no house halfway up a rock
            left_out.append(f"{kind} {s}")
            continue
        at = at * [1, 0, 1] + UP * min(at[1], low + .9)
        lines.append(f"object {name}/{kind} {at[0]:.2f} {at[1]:.2f} {at[2]:.2f} {yaw:.1f} 1 900 .52")
        if tree:
            lines += [f"object {name}/{part} {at[0]:.2f} {at[1]:.2f} {at[2]:.2f} {yaw:.1f} 1 900 .6" for part in (tree, f"{tree}_cal")]
        houses.append((kind, s, at, x, zz))
        boxes.append((at[0], at[1] - .5, at[2], x[0], x[2], zz[0], zz[2], *half, high))
        taken.append((at[0], at[2], max(half) + 1.5))
    more, lit, homes, n = lit_windows(track, folder, houses, windows)
    lines += more
    tris += n
    say(f"[LAND] windows lit at night in {lit} of {homes} houses, {n} triangles of light")
    plants = track.plants(rng, taken)
    for kind, at, yaw, scale in plants:
        lines.append(f"object {name}/{kind} {at[0]:.2f} {at[1]:.2f} {at[2]:.2f} {yaw:.0f} {scale:.2f} {PLANTS[kind][1]} .8")
    (folder / "models.txt").write_text("".join(f"{p.name} {p.stat().st_size}\n" for p in sorted(folder.glob("*.nfm"))))
    say(f"[LAND] models' triangles: {count}; bridges and far road {tris}; {len(taken)} houses and walls, {len(plants)} plants, {len(boxes)} boxes to hit; too steep: {', '.join(left_out) or 'none'}")
    return lines, boxes


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    pictures(folder)
    print(models(folder))
