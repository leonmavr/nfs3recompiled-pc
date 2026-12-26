"""What stands beside Raceway #3 as models of the renderer's own: the bridge's spans, the natural arch over the road, the
ghost town (it falls to pieces when driven through), the temple's ruins with their torches, the cow skulls on sticks.

    python3 tools/desert_props.py /tmp/look        # their pictures, to look at

build_desert_track.py calls build(): the models go to assets/objects/<folder>, the lines that place them to props.txt
(native_world_objects.cpp).  All of it is made here, from the photographs in assets/textures (Poly Haven, CC0).
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_canyon_track as base  # noqa: E402
import make_desert_textures as art  # noqa: E402
import rock_art  # noqa: E402
from build_canyon_track import noise, unit  # noqa: E402
from make_canyon_textures import FONT, LUMA, blur, mix, photo, step  # noqa: E402
from make_canyon_textures import noise as grain  # noqa: E402
from track_model import write_model  # noqa: E402

UP = np.array([0.0, 1.0, 0.0])
FRAMES = 18                       # of a thing that falls to pieces, over native_world_objects.cpp's kFallSeconds
FALL = 2.6
LEFT, RIGHT = 0, 1
TOWARD = 1                        # the skulls look at who comes

# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------
STRIPS = 16                       # of boards across the left half of the wood's picture: .30 m each, 4.8 m long
GREY, TAN, DARK, RED, GREEN, WHITE = range(0, 5), range(5, 8), range(8, 10), range(10, 12), range(12, 14), range(14, 16)
BOARD_WIDE, BOARD_LONG = .30, 4.8
# Of the right half: x0, y0, x1, y1 of 1.
SIGNS = {"SALOON": (.5, 0, 1, .125), "GENERAL STORE": (.5, .125, 1, .25), "BANK": (.5, .25, .75, .375), "SHERIFF": (.75, .25, 1, .375),
         "LIVERY": (.5, .375, .75, .5), "HOTEL": (.75, .375, 1, .5)}
IRON, BONE, GLASS, BLACK = (.5, .5, .75, .75), (.75, .5, 1, .75), (.5, .75, .75, 1), (.78, .78, .97, .97)


def wood_picture(side=2048):
    p = photo("wood_planks", 2048)
    rows = [(6, 270), (292, 500), (522, 748), (772, 948), (970, 1160), (1184, 1412), (1436, 1610), (1636, 1820)]
    tone = {**{k: (150, 139, 124) for k in GREY}, **{k: (164, 132, 96) for k in TAN}, **{k: (92, 76, 62) for k in DARK}, **{k: (142, 74, 56) for k in RED},
            **{k: (112, 122, 100) for k in GREEN}, **{k: (196, 184, 162) for k in WHITE}}
    out = np.zeros((side, side, 3), np.float32)
    w = side // 2 // STRIPS
    rng = np.random.default_rng(5)
    for k in range(STRIPS):
        a, b = rows[k % 8]
        cut = p[a:b, ::-1 if k >= 8 else 1].transpose(1, 0, 2)
        q = np.asarray(Image.fromarray(cut.astype(np.uint8)).resize((w, side), Image.Resampling.LANCZOS), np.float32)
        lum = q @ LUMA
        g = lum / lum.mean()
        y, x = np.mgrid[:side, :w]
        crack = np.zeros((side, w), np.float32)
        for _ in range(5):                                    # splits along the grain
            cx, y0, long = rng.uniform(4, w - 4), rng.uniform(0, side), rng.uniform(.08, .5) * side
            cx = cx + 2.5 * np.sin(np.arange(side) / rng.uniform(60, 200) + rng.uniform(0, 6))
            crack = np.maximum(crack, np.exp(-((x - cx[:, None]) / 1.1) ** 2) * np.clip(1 - np.abs(y - y0) / long, 0, 1) ** .5)
        n = grain(side, (4.8, 4.8), .5, 300 + k)[:, :w]
        c = np.array(tone[k], np.float32) * (np.clip(.35 + .65 * g, .4, 1.4) * (1 + .10 * n))[..., None]
        if k >= 10:                                           # paint, most of it gone
            bare = np.array([146, 134, 118], np.float32) * np.clip(.35 + .65 * g, .4, 1.4)[..., None]
            c = mix(c, bare, step(grain(side, (4.8, 4.8), (.05, .5), 320 + k)[:, :w] + .5 * n, -.4, .2))
        edge = np.clip(np.minimum(x, w - 1 - x) / 4.0, 0, 1)
        c = c * ((1 - .75 * crack) * (.55 + .45 * edge))[..., None]
        for yy in (.012, .5, .988):                           # nails, their rust run down
            for xx in (.2, .8):
                d = np.hypot(x - xx * w, y - yy * side)
                run = np.exp(-((x - xx * w) / 2.6) ** 2) * np.clip(1 - (y - yy * side) / 90, 0, 1) * (y > yy * side)
                c = mix(c, np.array([88, 52, 34], np.float32), .45 * run)
                c = mix(c, np.array([44, 36, 32], np.float32), (d < 3.2) * .9)
        out[:, k * w:(k + 1) * w] = c
    def put(where, rgb):
        x0, y0, x1, y1 = (round(v * side) for v in where)
        out[y0:y1, x0:x1] = np.asarray(Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS), np.float32)
    for k, (text, (x0, y0, x1, y1)) in enumerate(SIGNS.items()):
        W, H = 1024 if x1 - x0 > .3 else 512, 256
        im = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(im)
        size = 400
        while True:
            f = ImageFont.truetype(str(FONT), size)
            bb = f.getbbox(text)
            if bb[2] - bb[0] < W * .86 and bb[3] - bb[1] < H * .60:
                break
            size -= 6
        d.text((W / 2 - (bb[0] + bb[2]) / 2, H / 2 - (bb[1] + bb[3]) / 2), text, font=f, fill=255)
        letters = np.asarray(im, np.float32) / 255
        wood = np.asarray(Image.fromarray(p[300 + 90 * k:300 + 90 * k + 700, :1600].astype(np.uint8)).resize((W, H)), np.float32)
        g = (wood @ LUMA) / (wood @ LUMA).mean()
        under = np.array([(120, 66, 48), (92, 100, 82), (96, 82, 66), (112, 100, 84), (118, 74, 52), (84, 92, 98)][k], np.float32)
        n = np.asarray(Image.fromarray(((grain(512, (4, 2), .35, 340 + k) + 3) * 40).clip(0, 255).astype(np.uint8)).resize((W, H)), np.float32) / 40 - 3
        rgb = mix(under * g[..., None], np.array([150, 138, 120], np.float32) * g[..., None], step(n, .1, .9))
        rgb = mix(rgb, np.array([228, 214, 180], np.float32) * np.clip(g, .6, 1.3)[..., None], letters * step(-n, -1.1, -.5))
        yy, xx = np.mgrid[:H, :W]
        frame = np.minimum(np.minimum(xx, W - 1 - xx), np.minimum(yy, H - 1 - yy))
        put((x0, y0, x1, y1), rgb * (.45 + .55 * step(frame.astype(np.float32), 5, 12))[..., None])
    s = 512
    y, x = np.mgrid[:s, :s] / s
    wave = .5 + .5 * np.sin(x * 2 * math.pi * 14)
    rust = step(grain(s, (3, 3), (.3, .9), 360) + .5 * grain(s, (3, 3), .15, 361), -.6, .8)
    put(IRON, mix(np.array([150, 146, 138], np.float32) * np.ones((s, s, 1)), np.array([136, 78, 46], np.float32), rust) * (.55 + .5 * wave)[..., None])
    n = grain(s, (1, 1), .22, 362) + .6 * grain(s, (1, 1), .05, 363)
    bone = np.array([226, 212, 184], np.float32) * (1 + .05 * n)[..., None]
    put(BONE, mix(bone, np.array([164, 140, 106], np.float32), step(n, .5, 2.2) * .7))
    pane = np.array([58, 62, 62], np.float32) * (1 + .25 * grain(s, (2, 2), .6, 364))[..., None]
    put(GLASS, pane + 40 * step(np.sin((x + y) * 9), .8, 1.0)[..., None])
    put((.75, .75, 1, 1), np.full((8, 8, 3), 18.0))
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


STONE_TILE = 6.0                  # metres the upper seven eighths... of the ruins' picture is across; its lowest eighth is a carved band
BAND = .125


def stone_picture(side=2048):
    """The ruins' stone: the cliff's own orange, full of small holes, and a band of carved frets at its foot."""
    m = (STONE_TILE,) * 2
    a, b = photo("rock_06", side), photo("rock_boulder_dry", side)
    ga, gb = (blur(x @ LUMA, side / 9) for x in (a, b))
    g = .45 * (a @ LUMA) / (ga + 1) + .55 * (b @ LUMA) / (gb + 1)
    n = grain(side, m, 1.6, 401)
    colour = np.array([186, 121, 76], np.float32) * (1 + .10 * n[..., None] * np.array([.8, 1.0, 1.25], np.float32))
    out = colour * np.clip(.42 + .58 * g, .35, 1.5)[..., None]
    hole = np.zeros((side, side), np.float32)
    rng = np.random.default_rng(9)
    size = grain(side, m, .9, 404)
    y0, x0 = np.mgrid[-14:15, -14:15]
    for _ in range(16000):                                    # pores, thicker in places
        cx, cy = rng.integers(0, side, 2)
        if size[cy, cx] < rng.uniform(-1.4, 1.2):
            continue
        r = rng.uniform(1.4, 4.0) if rng.random() < .93 else rng.uniform(5, 10)
        d = np.hypot(x0, y0 * rng.uniform(1, 1.6)) / r
        yy, xx = (cy + y0) % side, (cx + x0) % side
        hole[yy, xx] = np.maximum(hole[yy, xx], np.clip(1.5 - d, 0, 1))
    lit = np.roll(hole, -2, 0) - np.roll(hole, 2, 0)
    out = out * (1 - .55 * hole + .22 * np.clip(lit, 0, 1))[..., None]
    # The carved band.
    h = round(side * BAND)
    im = Image.new("L", (side, h), 0)
    d = ImageDraw.Draw(im)
    u = h / 9
    d.rectangle([0, 0, side, u * .8], fill=255)
    d.rectangle([0, h - u * .8, side, h], fill=255)
    step_ = side // 8
    for k in range(8):                                        # a stepped fret and its hook
        x = k * step_
        for i in range(4):
            d.rectangle([x + i * u * .85, h - u * (2.6 + i * 1.3), x + u * 4.6, h - u * (1.4 + i * 1.3)], fill=255)
        for i, (p, q) in enumerate((((5.4, 1.8), (6.2, 7.2)), ((5.4, 1.8), (8.6, 2.6)), ((7.8, 1.8), (8.6, 5.6)), ((6.9, 4.8), (8.6, 5.6)))):
            d.rectangle([x + p[0] * u * .85, p[1] * u, x + q[0] * u * .85, q[1] * u], fill=255)
    relief = np.asarray(im.filter(ImageFilter.GaussianBlur(2.2)), np.float32) / 255
    worn = step(grain(side, m, .8, 409)[:h], .5, 1.5)
    relief = relief * (1 - .75 * worn)
    edge = np.roll(relief, -3, 0) - np.roll(relief, 3, 0)
    band = out[-h:] * (.66 + .36 * relief - .35 * np.clip(edge, -1, 1))[..., None]
    out[-h:] = band
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


# ---------------------------------------------------------------------------
# Pieces
# ---------------------------------------------------------------------------
class Model:
    """Rigid pieces, each its own corners and quads, in metres; x along the front, z to the back, foot at 0."""

    def __init__(self, yaw, seed, soft=False):
        self.pieces, self.rng = [], np.random.default_rng(seed)
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        self.sun = np.array([base.SUN[0] * c + base.SUN[2] * s, base.SUN[1], -base.SUN[0] * s + base.SUN[2] * c])
        if soft:                                              # one model, turned many ways
            self.sun = np.array([0, .9, -.3])

    def lit(self, n):
        return .62 + .50 * np.clip(np.asarray(n) @ self.sun * 1.05 + .12, .08, 1)

    def mesh(self, v, uv, quads, long=None, shade=None, dim=1.0, two=False, keep=0.0):
        """One piece. shade: a corner's own share; two: lit from both sides (its inside darker)."""
        v, uv = np.asarray(v, float), np.asarray(uv, float)
        V, U, S, T = [], [], [], []
        mid = v.mean(0)
        for q in quads:
            p = v[list(q)]
            n = np.cross(p[1] - p[0], p[2] - p[0]) + np.cross(p[2] - p[0], p[-1] - p[0])
            n = unit(n)
            if n @ (p.mean(0) - mid) < 0 and not two:
                n = -n
            k = len(V)
            V += list(p)
            U += list(uv[list(q)] if uv.shape[0] == len(v) else uv[:len(q)])
            s = self.lit(n) * dim
            S += [s * (shade[i] if shade is not None else 1) for i in q]
            T += [(k, k + 1, k + 2), (k, k + 2, k + 3)][:len(q) - 2]
        self.pieces.append(dict(v=np.array(V), uv=np.array(U), s=np.array(S), t=np.array(T), long=long if long is not None else np.array([1.0, 0, 0]), keep=keep))
        return self.pieces[-1]

    def bar(self, a, b, wide, thick, side=UP, strip=None, where=None, dim=1.0, v0=None, inward=None, keep=0.0):
        """A board from a to b, `wide` along `side`, its broad faces a strip of the wood's picture (or all of `where`)."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        way = unit(b - a)
        long = np.linalg.norm(b - a)
        w = unit(np.asarray(side, float) - way * (np.asarray(side, float) @ way)) * wide / 2
        t = unit(np.cross(way, w)) * thick / 2
        c = np.array([p + i * w + j * t for p in (a, b) for i in (-1, 1) for j in (-1, 1)])      # a--, a-+, a+-, a++, b..
        faces = [((0, 2, 6, 4), -t, 1), ((1, 5, 7, 3), t, 1), ((0, 4, 5, 1), -w, 0), ((2, 3, 7, 6), w, 0), ((0, 1, 3, 2), -way, 2), ((4, 6, 7, 5), way, 2)]
        if where is None:
            strip = int(self.rng.integers(STRIPS)) if strip is None else strip
            u0, u1 = strip / STRIPS / 2 + .0012, (strip + 1) / STRIPS / 2 - .0012
            v0 = self.rng.uniform(0, max(0, 1 - long / BOARD_LONG)) if v0 is None else v0
            v1 = v0 + min(1, long / BOARD_LONG)
        V, U, S, T = [], [], [], []
        for q, n, kind in faces:
            k = len(V)
            V += [c[i] for i in q]
            s = self.lit(unit(n)) * dim
            if inward is not None and unit(n) @ np.asarray(inward, float) > .5:
                s *= .42
            S += [s * (.86 if c[i][1] < .35 else 1) for i in q]
            for i in q:
                along, over, deep = i >> 2, i >> 1 & 1, i & 1
                if where is None:
                    U.append((u0 + (u1 - u0) * (over if kind == 1 else deep * .2 if kind == 0 else over), v0 + (v1 - v0) * along if kind != 2 else v0 + .02 * deep))
                else:
                    x0, y0, x1, y1 = where
                    U.append((x0 + (x1 - x0) * along if kind == 1 else x0 + .01, y1 - (y1 - y0) * over if kind == 1 else y0 + .01 * deep))
            T += [(k, k + 1, k + 2), (k, k + 2, k + 3)]
        self.pieces.append(dict(v=np.array(V), uv=np.array(U), s=np.array(S), t=np.array(T), long=way, keep=keep))
        return self.pieces[-1]

    def joined(self, turned=None):
        out, tri, k = [], [], 0
        for i, p in enumerate(self.pieces):
            v = p["v"] if turned is None else turned[i]
            out.append(np.column_stack([v, p["uv"], p["s"]]))
            tri.append(p["t"] + k)
            k += len(v)
        return np.vstack(out), np.vstack(tri)

    def fall(self):
        """The frames of its going to pieces: what is low goes first, what is high comes down after it, all of it flat on a heap."""
        rng = self.rng
        frames = [[] for _ in range(FRAMES)]
        for p in self.pieces:
            c = p["v"].mean(0)
            high = c[1]
            out = unit(np.array([c[0], 0, c[2]]) + rng.normal(0, .8, 3) * [1, 0, 1]) * rng.uniform(.2, 1.0) * (1.0 + .32 * high)
            half = np.abs(p["v"] - c).max(0).min()
            heap = min(1.1, .10 * high + .15) * rng.random() ** 1.5
            to = np.array([c[0] * rng.uniform(.75, 1.05), max(.05, half) + heap, c[2] * rng.uniform(.75, 1.05)]) + out
            long = p["long"]
            flat = unit(np.array([long[0], 0, long[2]]) + rng.normal(0, .5, 3) * [1, 0, 1] + (1e-3, 0, 0)) + UP * rng.normal(0, .10)
            axis = np.cross(long, unit(flat))
            sin = np.linalg.norm(axis)
            turn = math.atan2(sin, long @ unit(flat))
            axis = axis / sin if sin > 1e-3 else unit(rng.normal(0, 1, 3))
            roll = rng.uniform(-1.2, 1.2)
            if rng.random() < p["keep"]:                      # a post that stays, leaning
                to, turn, roll = c + out * .06, rng.uniform(.05, .3), 0.0
            wait = rng.uniform(0, .10) + .055 * high
            lasts = max(.28, math.sqrt(2 * max(high - to[1], .1) / 9.0)) * rng.uniform(1.0, 1.25)
            for f in range(FRAMES):
                t = np.clip((f / (FRAMES - 1) * FALL - wait) / lasts, 0, 1)
                at = np.array([c[0] + (to[0] - c[0]) * (1 - (1 - t) ** 1.6), c[1] + (to[1] - c[1]) * t * t, c[2] + (to[2] - c[2]) * (1 - (1 - t) ** 1.6)])
                frames[f].append(turned(turned(p["v"] - c, axis, turn * t ** 1.2), unit(flat), roll * t) + at)
        for q in frames:                                      # nothing under the ground
            for v in q:
                v[:, 1] += max(0.0, .02 - v[:, 1].min())
        return [np.vstack(q) for q in frames]

    def write(self, folder, name, pictures, breaks=False):
        v, t = self.joined()
        write_model(folder / f"{name}.nfm", v, t, pictures)
        if breaks:
            write_model(folder / f"{name}_fall.nfm", v, t, pictures, frames=self.fall(), seconds=FALL)
        return len(t)


def turned(v, axis, angle):
    c, s = math.cos(angle), math.sin(angle)
    return v * c + np.cross(axis, v) * s + axis * (v @ axis)[:, None] * (1 - c)


# ---------------------------------------------------------------------------
# The town
# ---------------------------------------------------------------------------
class House(Model):
    def wall(self, a, b, y0, y1, out, holes=(), strips=GREY, upright=True, worn=.10, wide=.33, top=None):
        """Boards from a to b (x, z), y0 to y1 high (top(share) instead), round holes (from, to along it, low, high); `out`: the way it looks."""
        a, b, rng = np.array([a[0], 0, a[1]], float), np.array([b[0], 0, b[1]], float), self.rng
        long = np.linalg.norm(b - a)
        way = (b - a) / long
        out = np.asarray(out, float)
        high = lambda x: y1 if top is None else top(x / long)
        inn = -out

        def plank(p, q, **k):
            tilt = way * rng.normal(0, .02) if upright else UP * rng.normal(0, .012)
            self.bar(p + tilt, q - tilt + out * abs(rng.normal(0, .012)), wide * .97, .035, side=way if upright else UP, strip=int(rng.choice(list(strips))), inward=inn, **k)
        if upright:
            n = max(1, round(long / wide))
            wide = long / n
            for i in range(n):
                x = (i + .5) * wide
                if rng.random() < worn * .55:
                    continue                                  # gone
                parts = [(y0, high(x))]
                for h0, h1, l, u in holes:
                    if h0 < x < h1:
                        parts = [s for p in parts for s in ((p[0], min(p[1], l)), (max(p[0], u), p[1])) if s[1] - s[0] > .12]
                for l, u in parts:
                    if rng.random() < worn:
                        u = l + (u - l) * rng.uniform(.35, .85) if rng.random() < .7 else u
                    plank(a + way * x + UP * l, a + way * x + UP * u)
        else:
            y, row = y0, 0
            while y < max(high(0), high(long), high(long / 2)) - .1:
                x = 0.0
                while x < long - .1:
                    x1 = min(long, x + rng.uniform(2.2, 4.6))
                    if x1 - x < .4 or long - x1 < .6:
                        x1 = long
                    spans = [(x, x1)]
                    for h0, h1, l, u in holes:
                        if l < y + wide / 2 < u:
                            spans = [s for p in spans for s in ((p[0], min(p[1], h0)), (max(p[0], h1), p[1])) if s[1] - s[0] > .12]
                    for s0, s1 in spans:
                        while s0 < s1 and high(s0) < y + wide * .6:
                            s0 += .15
                        while s1 > s0 and high(s1) < y + wide * .6:
                            s1 -= .15
                        if s1 - s0 < .25 or rng.random() < worn * .6:
                            continue
                        if rng.random() < worn:
                            s1 = s0 + (s1 - s0) * rng.uniform(.4, .8)
                        plank(a + way * s0 + UP * (y + wide / 2), a + way * s1 + UP * (y + wide / 2))
                    x = x1
                y += wide
                row += 1

    def frame(self, at, along, w, h, out, cross=True, glass=.5, strips=WHITE):
        """A window or a door's casing; at: its middle low."""
        at, along, out, rng = np.asarray(at, float), np.asarray(along, float), np.asarray(out, float), self.rng
        o = out * .05
        L, R = at - along * w / 2 + o, at + along * w / 2 + o
        s = lambda: int(rng.choice(list(strips)))
        self.bar(L, L + UP * h, .13, .06, side=along, strip=s())
        self.bar(R, R + UP * h, .13, .06, side=along, strip=s())
        self.bar(L - along * .12 + UP * h, R + along * .12 + UP * h, .15, .08, strip=s())
        if cross:
            self.bar(L - along * .1, R + along * .1, .10, .14, strip=s())
            if rng.random() < .7:
                self.bar(L + UP * h * .5, R + UP * h * .5, .06, .05, strip=s())
            if rng.random() < .6:
                self.bar(at + o, at + o + UP * h, .05, .05, side=along, strip=s())
            if rng.random() < glass:                          # what is left of its panes
                self.bar(L - o * .9 + UP * h * .74, R - o * .9 + UP * h * .74, h * .5, .015, where=GLASS)
            if rng.random() < .45:                            # boarded up
                for _ in range(2):
                    y = rng.uniform(.25, .75) * h
                    self.bar(L - along * .2 + o * 2 + UP * (y + rng.uniform(-.25, .25)), R + along * .2 + o * 2 + UP * y, .2, .03, strip=int(rng.choice(list(GREY))))

    def floor(self, x0, x1, z0, z1, y=.18, strips=DARK, gone=.05):
        n = max(1, round((z1 - z0) / .55))
        for i in range(n):
            if self.rng.random() > gone:
                z = z0 + (i + .5) * (z1 - z0) / n
                self.bar((x0, y, z), (x1, y + self.rng.normal(0, .015), z), (z1 - z0) / n * .95, .05, side=(0, 0, 1), strip=int(self.rng.choice(list(strips))), dim=.9)

    def roof(self, x0, x1, za, ya, zb, yb, wide=.55, gone=.12, iron=False, strips=GREY):
        """Boards (or iron) from the line z = za up at ya to the one at zb, yb, and the rafters under them."""
        rng = self.rng
        n = max(1, round((x1 - x0) / wide))
        for i in range(n):
            x = x0 + (i + .5) * (x1 - x0) / n
            if rng.random() < gone:
                continue
            t = rng.uniform(.45, .9) if rng.random() < gone else 1.0
            a, b = np.array([x, ya, za]), np.array([x + rng.normal(0, .03), yb, zb])
            b = a + (b - a) * t
            if iron:
                self.bar(a, b, (x1 - x0) / n * 1.04, .03, side=(1, 0, 0), where=IRON, inward=(0, -1, 0))
            else:
                self.bar(a, b, (x1 - x0) / n * .97, .04, side=(1, 0, 0), strip=int(rng.choice(list(strips))), inward=(0, -1, 0))
        m = max(2, round((x1 - x0) / 2.4))
        for i in range(m + 1):
            x = x0 + .1 + i * (x1 - x0 - .2) / m
            self.bar((x, ya - .12, za), (x, yb - .12, zb), .16, .08, strip=int(rng.choice(list(DARK))), dim=.8)
        for f in (.0, .5, 1.0):
            z, y = za + (zb - za) * f, ya + (yb - ya) * f
            self.bar((x0, y - .22, z), (x1, y - .22, z), .16, .10, strip=int(rng.choice(list(DARK))), dim=.8)

    def corners(self, xs, zs, y, back=None):
        for x in xs:
            for z in zs:
                h = y if back is None or z != max(zs) else back
                self.bar((x, 0, z), (x + self.rng.normal(0, .03), h, z), .18, .18, side=(1, 0, 0), strip=int(self.rng.choice(list(DARK))), keep=.35)

    def porch(self, x0, x1, z0, deep, y=2.9, rail=True, posts=4):
        rng = self.rng
        self.floor(x0, x1, z0 - deep, z0, .24, GREY, .10)
        lean = rng.normal(0, .06)
        for i in range(posts):
            x = x0 + .12 + i * (x1 - x0 - .24) / (posts - 1)
            if i == posts - 1 and rng.random() < .5:
                self.bar((x, .2, z0 - deep + .1), (x + .55, y * .8, z0 - deep - .25), .15, .15, side=(1, 0, 0), strip=DARK[0])      # knocked out of place
            else:
                self.bar((x, 0, z0 - deep + .1), (x + lean, y - .1, z0 - deep + .1), .15, .15, side=(1, 0, 0), strip=int(rng.choice(list(GREY))), keep=.3)
            if rail and i + 1 < posts and i != (posts - 1) // 2 and rng.random() < .8:
                xn = x0 + .12 + (i + 1) * (x1 - x0 - .24) / (posts - 1)
                self.bar((x, 1.05, z0 - deep + .1), (xn, 1.05 + rng.normal(0, .08), z0 - deep + .1), .10, .06, strip=int(rng.choice(list(GREY))))
        self.roof(x0 - .15, x1 + .15, z0 - deep - .25, y - .12, z0, y + .42, .5, .16)

    def sign(self, text, x, y, z, wide, high, tilt=0.0):
        d = wide / 2
        self.bar((x + d, y + d * tilt, z), (x - d, y - d * tilt, z), high, .07, where=(SIGNS[text][2], SIGNS[text][1], SIGNS[text][0], SIGNS[text][3]))
        p = self.pieces[-1]
        # Its lettered side is the front's.
        n = np.cross(p["v"][1] - p["v"][0], p["v"][2] - p["v"][0])
        return n


def saloon(h):
    W, D = 6.0, 5.5                                           # half its width, half its depth
    f, b, L, R = -D, D, -W, W
    H = 6.6
    h.corners((L, R), (f, b), 6.0, 4.3)
    front = [(W - 1.0, W + 1.0, 0, 2.35), (1.0, 2.9, 1.0, 2.5), (2 * W - 2.9, 2 * W - 1.0, 1.0, 2.5), (1.4, 2.7, 3.9, 5.3), (W - .65, W + .65, 3.9, 5.3), (2 * W - 2.7, 2 * W - 1.4, 3.9, 5.3)]
    h.wall((L, f), (R, f), 0, H, (0, 0, -1), front, RED, worn=.13, top=lambda t: H + (1.25 if abs(t - .5) < .21 else .55 if abs(t - .5) < .36 else 0))
    for a, z, u, g in ((1.95, 1.0, 1.5, 1.9), (2 * W - 1.95, 1.0, 1.5, 1.9), (2.05, 3.9, 1.4, 1.3), (W, 3.9, 1.4, 1.3), (2 * W - 2.05, 3.9, 1.4, 1.3)):
        h.frame((L + a, z, f), (1, 0, 0), g, u, (0, 0, -1))
    h.frame((0, 0, f), (1, 0, 0), 2.0, 2.4, (0, 0, -1), cross=False)
    for s, open_ in ((-1, .55), (1, -.15)):                   # the swing doors, one off its hinge
        a = np.array([s * .95, 0, f])
        w = np.array([-s * math.cos(open_), 0, -math.sin(abs(open_))])
        for i in range(3):
            q = a + w * (.13 + i * .28) + UP * (.55 - (.12 if s < 0 else 0))
            h.bar(q, q + UP * 1.05, .27, .04, side=w, strip=int(h.rng.choice(list(GREEN))))
    side = [(2.2, 3.6, 1.1, 2.5), (6.6, 8.0, 1.1, 2.5), (4.2, 5.4, 3.9, 5.1)]
    roof = lambda t: 6.1 - 1.7 * t
    h.wall((R, f), (R, b), 0, 6, (1, 0, 0), side, GREY, False, .12, top=roof)
    h.wall((L, f), (L, b), 0, 6, (-1, 0, 0), side, GREY, False, .16, top=roof)
    h.wall((L, b), (R, b), 0, 4.4, (0, 0, 1), [(5.2, 6.4, 0, 2.1)], GREY, False, .15)
    for s in (L, R):
        for x, y, w in ((2.9, 1.1, 1.4), (7.3, 1.1, 1.4), (4.8, 3.9, 1.2)):
            h.frame((s, y, f + x), (0, 0, 1), w, 1.4, (math.copysign(1, s), 0, 0))
    h.roof(L - .2, R + .2, f + .1, 6.15, b + .35, 4.35, gone=.17)
    h.floor(L + .1, R - .1, f, b)
    h.bar((L, 3.3, 0), (R, 3.3, 0), .3, .2, strip=DARK[0], dim=.6)
    h.porch(L - .1, R + .1, f, 2.4, 3.15, posts=6)
    h.sign("SALOON", 0, 6.35, f - .12, 7.2, 1.25, .025)
    h.bar((-3.0, .2, f - 1.9), (-1.5, .75, f - 1.7), .3, .05, side=(0, 0, 1), strip=TAN[0])


def store(h):
    W, D = 4.6, 4.6
    f, b, L, R = -D, D, -W, W
    h.corners((L, R), (f, b), 3.9, 2.7)
    h.wall((L, f), (R, f), 0, 5.0, (0, 0, -1), [(W - .6, W + .6, 0, 2.2), (.9, 3.2, .8, 2.3), (2 * W - 3.2, 2 * W - .9, .8, 2.3)], GREEN, worn=.15, top=lambda t: 5.0 if .1 < t < .9 else 4.3)
    h.frame((0, 0, f), (1, 0, 0), 1.25, 2.25, (0, 0, -1), cross=False)
    for x in (L + 2.05, R - 2.05):
        h.frame((x, .8, f), (1, 0, 0), 2.3, 1.5, (0, 0, -1))
    roof = lambda t: 4.0 - 1.2 * t
    h.wall((R, f), (R, b), 0, 4, (1, 0, 0), [(3, 4.4, 1, 2.2)], GREY, False, .13, top=roof)
    h.wall((L, f), (L, b), 0, 4, (-1, 0, 0), [(4, 5.4, 1, 2.2)], GREY, False, .22, top=roof)
    h.wall((L, b), (R, b), 0, 2.8, (0, 0, 1), [(1, 2.2, 0, 2.0)], GREY, False, .15)
    h.roof(L - .2, R + .2, f + .1, 4.05, b + .3, 2.75, .75, .14, iron=True)
    h.floor(L + .1, R - .1, f, b)
    h.porch(L, R, f, 2.0, 2.75, rail=False)
    h.sign("GENERAL STORE", 0, 4.35, f - .12, 7.0, .95, -.03)


def small(sign, paint):
    def make(h):
        W, D = 3.6, 3.8
        f, b, L, R = -D, D, -W, W
        h.corners((L, R), (f, b), 3.3, 2.4)
        h.wall((L, f), (R, f), 0, 4.2, (0, 0, -1), [(1.0, 2.1, 0, 2.15), (2 * W - 3.0, 2 * W - 1.2, 1.0, 2.2)], paint, worn=.14)
        h.frame((L + 1.55, 0, f), (1, 0, 0), 1.15, 2.2, (0, 0, -1), cross=False)
        h.frame((R - 2.1, 1.0, f), (1, 0, 0), 1.8, 1.2, (0, 0, -1))
        roof = lambda t: 3.4 - .9 * t
        h.wall((R, f), (R, b), 0, 3.4, (1, 0, 0), [(2.6, 3.8, 1, 2.0)], GREY, False, .16, top=roof)
        h.wall((L, f), (L, b), 0, 3.4, (-1, 0, 0), [], GREY, False, .13, top=roof)
        h.wall((L, b), (R, b), 0, 2.5, (0, 0, 1), [], GREY, False, .13)
        h.roof(L - .2, R + .2, f + .1, 3.45, b + .3, 2.45, gone=.2)
        h.floor(L + .1, R - .1, f, b)
        h.porch(L, R, f, 1.7, 2.6, rail=False, posts=3)
        h.sign(sign, 0, 3.55, f - .12, 4.2, .95, .05)
    return make


def barn(h):
    W, D, E, T = 5.2, 6.0, 3.4, 6.4                           # half width, half depth, its eaves, its ridge
    f, b, L, R = -D, D, -W, W
    gable = lambda t: E + (T - E) * (1 - abs(2 * t - 1))
    h.corners((L, R), (f, 0, b), E)
    h.wall((L, f), (R, f), 0, E, (0, 0, -1), [(W - 1.7, W + 1.7, 0, 3.0), (W - .7, W + .7, 3.9, 5.1)], RED, worn=.14, top=gable)
    h.wall((L, b), (R, b), 0, E, (0, 0, 1), [(W - 1.7, W + 1.7, 0, 3.0)], GREY, worn=.17, top=gable)
    h.wall((L, f), (L, b), 0, E, (-1, 0, 0), [], GREY, False, .15)
    h.wall((R, f), (R, b), 0, E, (1, 0, 0), [(4, 6.5, .8, 2.2)], GREY, False, .22)
    n = 24
    for s in (-1, 1):                                         # the roof runs across: its boards from the ridge down
        for i in range(n):
            z = f - .3 + (i + .5) * (2 * D + .6) / n
            if h.rng.random() < (.12 if s < 0 else .24):
                continue
            h.bar((0, T + .08, z), (s * (W + .35), E - .12, z + h.rng.normal(0, .04)), .52, .04, side=(0, 0, 1), strip=int(h.rng.choice(list(GREY))), inward=(0, -1, 0))
        for i in range(6):
            z = f + .1 + i * (2 * D - .2) / 5
            h.bar((0, T, z), (s * W, E, z), .16, .08, strip=DARK[0], dim=.8)
    h.bar((0, T, f), (0, T, b), .2, .1, strip=DARK[1])
    for s, a in ((-1, 1.9), (1, .7)):                         # its doors, open
        w = np.array([-s * math.cos(a), 0, -math.sin(a)])
        for i in range(5):
            q = np.array([s * 1.7, .1, f - .04]) + w * (.16 + .33 * i)
            h.bar(q, q + UP * 2.85, .32, .04, side=w, strip=int(h.rng.choice(list(RED))))
        for y in (.6, 2.4):
            h.bar(np.array([s * 1.7, y, f - .08]), np.array([s * 1.7, y, f - .08]) + w * 1.65, .16, .05, strip=DARK[0])
    h.sign("LIVERY", 0, 3.45, f - .1, 3.6, .75, -.02)


def bones_of_house(h):
    """A house whose frame is all that stands."""
    W, D, H = 4.0, 3.6, 3.0
    for x in (-W, -W / 3, W / 3, W):
        for z in (-D, D):
            y = H if h.rng.random() < .8 else H * h.rng.uniform(.4, .8)
            h.bar((x, 0, z), (x + h.rng.normal(0, .12), y, z + h.rng.normal(0, .1)), .17, .17, side=(1, 0, 0), strip=int(h.rng.choice(list(DARK) + list(GREY))), keep=.4)
    for z in (-D, D):
        h.bar((-W, H, z), (W, H + .1, z), .17, .15, strip=GREY[1])
    for x in (-W, W / 3):
        h.bar((x, H, -D), (x, H + .05, D), .17, .15, strip=GREY[2])
        for z in (-D, D):
            h.bar((x, H, z), (x, H + 1.9, 0), .15, .08, side=(1, 0, 0), strip=GREY[3])
    h.bar((-W, H + 1.9, 0), (W / 3 + .4, H + 1.9, 0), .15, .1, strip=GREY[0])
    h.wall((-W, D), (W, D), 0, H, (0, 0, 1), [(3, 4.4, 1, 2.2)], GREY, False, .45)
    h.wall((-W, -D), (-W, D), 0, H, (-1, 0, 0), [], GREY, False, .55)
    h.floor(-W, W, -D, D, gone=.3)
    for _ in range(9):
        a = np.array([h.rng.uniform(-W, W), .3, h.rng.uniform(-D - 1, D)])
        w = unit(h.rng.normal(0, 1, 3) * [1, .1, 1])
        h.bar(a, a + w * h.rng.uniform(1.2, 3), .3, .04, side=(0, 0, 1) if abs(w[2]) < .8 else (1, 0, 0), strip=int(h.rng.choice(list(GREY))))


def tower(h):
    """The water tower: its tank of staves, one side sagging."""
    for sx in (-1, 1):
        for sz in (-1, 1):
            h.bar((sx * 2.0, 0, sz * 2.0), (sx * 1.45, 5.6, sz * 1.45), .24, .24, side=(1, 0, 0), strip=int(h.rng.choice(list(DARK))), keep=.2)
    for y0, y1 in ((.5, 2.8), (2.9, 5.2)):
        w0, w1 = 2.0 - .55 * y0 / 5.6, 2.0 - .55 * y1 / 5.6
        for a, b in (((-1, -1), (1, -1)), ((1, -1), (1, 1)), ((1, 1), (-1, 1)), ((-1, 1), (-1, -1))):
            h.bar((a[0] * w0, y0, a[1] * w0), (b[0] * w1, y1, b[1] * w1), .14, .06, strip=GREY[1])
            h.bar((a[0] * w1, y1, a[1] * w1), (b[0] * w1, y1, b[1] * w1), .16, .08, strip=GREY[2])
    for i in range(9):
        x = -1.9 + i * .475
        h.bar((x, 5.7, -2), (x, 5.7, 2), .45, .07, side=(1, 0, 0), strip=int(h.rng.choice(list(GREY))))
    n = 18
    for i in range(n):
        a = 2 * math.pi * i / n
        if i in (4, 5, 11):
            continue
        c, s = math.cos(a), math.sin(a)
        t = np.array([-s, 0, c])
        h.bar((c * 1.75, 5.75, s * 1.75), (c * 1.68, 8.5, s * 1.68), .60, .05, side=t, strip=int(h.rng.choice(list(TAN) + list(GREY))), inward=(-c, 0, -s))
        for y in (6.2, 7.2, 8.1):
            if i % 2 == 0:
                b = a + 2 * 2 * math.pi / n
                h.bar((c * 1.80, y, s * 1.80), (math.cos(b) * 1.80, y, math.sin(b) * 1.80), .07, .02, strip=DARK[0], dim=.6)
    for i in range(10):
        a, b = 2 * math.pi * i / 10, 2 * math.pi * (i + 1) / 10
        if i != 7:
            v = [(0, 9.7, 0), (math.cos(a) * 1.95, 8.45, math.sin(a) * 1.95), (math.cos(b) * 1.95, 8.45, math.sin(b) * 1.95)]
            u = GREY[i % 5] / STRIPS / 2
            h.mesh(v, [(u + .015, .1), (u + .002, .5), (u + .029, .5)], [(0, 1, 2)], two=True)


def wagon(h):
    for i in range(4):
        h.bar((-1.6, .95, -.66 + i * .44), (1.6, 1.0, -.66 + i * .44), .42, .05, side=(0, 0, 1), strip=int(h.rng.choice(list(GREY))))
    for z in (-.9, .9):
        for y in (1.15, 1.47):
            h.bar((-1.65, y, z), (1.65 if z > 0 else .9, y, z), .3, .04, strip=int(h.rng.choice(list(TAN))))
    for x in (-1.65, 1.65):
        h.bar((x, 1.3, -.9), (x, 1.3, .9), .5, .04, strip=TAN[1])
    h.bar((1.6, .8, 0), (4.0, .15, .3), .1, .1, strip=DARK[0])
    for x, z, r, lean in ((-1.05, 1.12, .72, .1), (-1.05, -1.12, .72, 0), (1.1, 1.12, .6, 0), (1.5, -1.9, .6, 1.2)):
        c = np.array([x, r * math.cos(lean) + .02, z])
        u, w = np.array([1.0, 0, 0]), np.array([0, math.cos(lean), math.sin(lean)])
        for i in range(12):
            a, b = 2 * math.pi * i / 12, 2 * math.pi * (i + 1) / 12
            h.bar(c + (u * math.cos(a) + w * math.sin(a)) * r, c + (u * math.cos(b) + w * math.sin(b)) * r, .08, .07, side=np.cross(u, w), strip=DARK[1])
            if i % 2 == 0:
                h.bar(c, c + (u * math.cos(a) + w * math.sin(a)) * r, .06, .05, side=np.cross(u, w), strip=GREY[0])


def barrel(h):
    n = 12
    for i in range(n):
        a = 2 * math.pi * (i + .5) / n
        c, s = math.cos(a), math.sin(a)
        t = np.array([-s, 0, c]) * math.tan(math.pi / n)
        v, uv = [], []
        k = int(h.rng.choice(list(TAN))) / STRIPS / 2
        for y, r in ((0, .27), (.24, .33), (.5, .345), (.72, .325), (.92, .27)):
            for e in (-1, 1):
                v.append(np.array([c, 0, s]) * r + t * r * e + UP * y)
                uv.append((k + .003 + .025 * (e > 0), .1 + y / BOARD_LONG))
        h.mesh(v, uv, [(2 * j, 2 * j + 1, 2 * j + 3, 2 * j + 2) for j in range(4)], long=UP, two=True, dim=.95)
        p = h.pieces[-1]
        out = np.array([c, 0, s])
        p["s"][:] = h.lit(out)
        for y, r in ((.2, .328), (.7, .335)):
            b0, b1 = a - math.pi / n, a + math.pi / n
            if i % 1 == 0:
                h.bar((math.cos(b0) * r * 1.05, y, math.sin(b0) * r * 1.05), (math.cos(b1) * r * 1.05, y, math.sin(b1) * r * 1.05), .05, .012, strip=DARK[0], dim=.55)
    for z, w in ((-.165, .16), (0, .25), (.165, .16)):
        h.bar((-w, .87, z), (w, .87, z), .16, .03, side=(0, 0, 1), strip=TAN[0], dim=.8)


def crate(h):
    s = .42
    for a, out in (((0, 0, -1), 0), ((0, 0, 1), 0), ((1, 0, 0), 1), ((-1, 0, 0), 1)):
        a = np.array(a, float)
        w = np.array([a[2], 0, -a[0]])
        for i in range(3):
            c = a * s + UP * (.14 + .28 * i)
            h.bar(c - w * s, c + w * s, .27, .03, strip=int(h.rng.choice(list(TAN))), inward=-a)
        h.bar(a * (s + .03) - w * s + UP * .05, a * (s + .03) + w * s + UP * .8, .1, .03, strip=GREY[0])
    for i in range(3):
        h.bar((-s, .85, -.28 + i * .28), (s, .85, -.28 + i * .28), .27, .03, side=(0, 0, 1), strip=TAN[i])


def rail(h):
    """A rail horses were tied to."""
    for x in (-1.7, 0, 1.7):
        h.bar((x, 0, 0), (x + h.rng.normal(0, .06), 1.1, h.rng.normal(0, .05)), .13, .13, side=(1, 0, 0), strip=int(h.rng.choice(list(GREY))), keep=.4)
    h.bar((-2.1, 1.05, 0), (2.1, 1.12, 0), .12, .12, strip=GREY[2])


def fence(h):
    for x in (-1.5, 1.5):
        h.bar((x, 0, 0), (x + h.rng.normal(0, .12), 1.25, h.rng.normal(0, .08)), .14, .14, side=(1, 0, 0), strip=int(h.rng.choice(list(GREY))), keep=.4)
    h.bar((-1.7, 1.0, -.08), (1.7, 1.02, -.08), .14, .05, strip=GREY[4])
    h.bar((-1.6, .6, -.08), (1.7, .3 if h.rng.random() < .5 else .62, -.08), .14, .05, strip=GREY[0])


def cross(h):
    h.bar((0, 0, 0), (.06, 1.25, .04), .14, .05, side=(1, 0, 0), strip=GREY[2])
    h.bar((-.34, .92, -.04), (.38, .86, -.04), .14, .04, strip=GREY[1])


# ---------------------------------------------------------------------------
# A cow's skull on a stick
# ---------------------------------------------------------------------------
def skull(h):
    rng = h.rng
    high = rng.uniform(1.75, 2.15)
    lean = rng.normal(0, .07)
    h.bar((0, -.2, 0), (lean, high, .02), .085, .085, side=(1, 0, 0), strip=GREY[int(rng.integers(5))])
    h.bar((lean - .42, high - .42, -.02), (lean + .45, high - .36, -.02), .07, .06, strip=GREY[0])
    x0, y0, x1, y1 = BONE
    # Rings from the poll down to the muzzle: how far down, half width, front to back, forward of the stick.
    rings = [(-.03, .06, .05, .10), (0, .115, .09, .10), (.05, .15, .115, .11), (.11, .165, .125, .12), (.17, .17, .13, .125), (.23, .145, .125, .13), (.30, .115, .11, .135),
             (.38, .092, .092, .14), (.46, .080, .078, .14), (.53, .078, .066, .14), (.58, .066, .052, .14), (.60, .03, .025, .14)]
    n = 18
    v, uv, sh, q = [], [], [], []
    for i, (d, w, f, z) in enumerate(rings):
        for k in range(n):
            a = 2 * math.pi * k / n
            c, s = math.cos(a), math.sin(a)                   # s < 0: the face
            x, y, zz = c * w, high - .02 - d, -z + s * f * (1.0 if s < 0 else .8)
            dark = 1.0
            eye = math.exp(-(((d - .19) / .042) ** 2 + ((abs(math.degrees(math.atan2(-s, abs(c)))) - 22) / 17) ** 2)) if s < .3 else 0
            nose = math.exp(-(((d - .50) / .05) ** 2 + (((abs(c)) - .30) / .18) ** 2)) if s < -.3 else 0
            x *= 1 - .30 * eye
            zz += .075 * eye + .03 * nose
            dark = 1 - .82 * min(1, 1.25 * eye) - .7 * min(1, 1.2 * nose)
            dark *= .72 if s > .3 else 1
            v.append((x + lean, y, zz))
            uv.append((x0 + (x1 - x0) * (.05 + .9 * k / n), y0 + (y1 - y0) * (.05 + .9 * i / len(rings))))
            sh.append(dark * (.80 + .2 * (s < 0)))
    for i in range(len(rings) - 1):
        for k in range(n):
            e = (k + 1) % n
            q.append((i * n + k, i * n + e, (i + 1) * n + e, (i + 1) * n + k))
    h.mesh(v, uv, q, long=UP, shade=sh, dim=1.12)
    smooth_light(h.pieces[-1], h)
    for sg in (-1, 1):                                        # the horns: out, then up and forward
        path = [np.array([lean + sg * (.10 + .40 * math.sin(t * 1.35)), high - .055 + .02 * t + .30 * t ** 2.2, -.10 - .10 * t * t]) for t in np.linspace(0, 1, 9)]
        v, uv, q, sh = [], [], [], []
        for i, p in enumerate(path):
            way = unit(path[min(i + 1, 8)] - path[max(i - 1, 0)])
            a = unit(np.cross(way, (0, 0, 1.0)))
            b = np.cross(way, a)
            r = .046 * (1 - .92 * (i / 8) ** 1.4)
            for k in range(8):
                t = 2 * math.pi * k / 8
                v.append(p + (a * math.cos(t) + b * math.sin(t)) * r)
                uv.append((x0 + (x1 - x0) * (.1 + .1 * k), y0 + (y1 - y0) * (.1 + .09 * i)))
                sh.append(.95 - .5 * (i / 8) ** 2)
        for i in range(8):
            for k in range(8):
                q.append((i * 8 + k, i * 8 + (k + 1) % 8, (i + 1) * 8 + (k + 1) % 8, (i + 1) * 8 + k))
        h.mesh(v, uv, q, long=np.array([1.0, 0, 0]), shade=sh)
        smooth_light(h.pieces[-1], h)
    for p in h.pieces[2:]:                                    # a bull's: seen from a car that goes by
        p["v"] = (p["v"] - [lean, high, 0]) * 1.55 + [lean, high + .06, 0]


def smooth_light(p, h):
    """A rounded piece: its corners' light that of the faces round each."""
    key = np.round(p["v"], 4)
    _, at = np.unique(key, axis=0, return_inverse=True)
    at = at.ravel()
    p["s"] = (np.bincount(at, p["s"]) / np.bincount(at))[at]


# ---------------------------------------------------------------------------
# The temple's ruins
# ---------------------------------------------------------------------------
class Ruin(Model):
    def lit(self, n):                                         # the sun off the sand before it
        return .72 + .52 * np.clip(np.asarray(n) @ self.sun * 1.05 + .12, .08, 1)

    def block(self, c, x, y, z, turn=0.0, tip=0.0, band=False, rough=.05, dim=1.0, taper=0.0):
        """A stone: c the middle of its foot, half sizes x and z, height y; worn corners; band: its front carved."""
        rng = self.rng
        c = np.asarray(c, float)
        v = np.array([[i * (x - taper * k), k * y, j * (z - taper * k)] for k in (0, 1) for j in (-1, 1) for i in (-1, 1)], float)
        # Its upper edge is worn round: a second ring, in and up a little.
        r = min(.16, .22 * min(x, z, y))
        rows = []
        for j, i in ((-1, -1), (-1, 1), (1, 1), (1, -1)):
            wear = rng.uniform(0, rough, (3, 3)) * 1.6
            rows.append([np.array([i * x, 0, j * z]) - wear[0] * [i, 0, j], np.array([i * (x - taper), y - r, j * (z - taper)]) - wear[1] * [i, 1, j],
                         np.array([i * (x - taper - r), y, j * (z - taper - r)]) - wear[2] * [i, 1, j]])
        rows = np.array(rows)                                 # corner, ring
        ct, st = math.cos(turn), math.sin(turn)
        R = np.array([[ct, 0, st], [0, 1, 0], [-st, 0, ct]])
        ca, sa = math.cos(tip), math.sin(tip)
        R = R @ np.array([[ca, -sa, 0], [sa, ca, 0], [0, 0, 1]])
        off = rng.uniform(0, 1, 2)
        V, U, S, T = [], [], [], []

        def quad(p, n, uv, s=1.0):
            k = len(V)
            w = p @ R.T + c
            V.extend(w)
            U.extend(uv)
            foot = np.clip((w[:, 1] + .1) / 1.1, 0, 1)
            S.extend(self.lit(R @ n) * s * dim * (.74 + .26 * foot))
            T.extend([(k, k + 1, k + 2), (k, k + 2, k + 3)])
        tone = rng.uniform(.88, 1.06)
        for i, n in enumerate(((0, 0, -1), (1, 0, 0), (0, 0, 1), (-1, 0, 0))):
            a, b = rows[i], rows[(i + 1) % 4]
            n = np.array(n, float)
            wide = np.linalg.norm(b[0] - a[0])
            uv = lambda q: (off[0] + q[0] / STONE_TILE, (off[1] + (1 - BAND - .5) * 0 + .30 - q[1] / STONE_TILE * 1.0) % 1)
            if band and i == 0:
                m = max(1, round(wide / 2.2))
                quad(np.array([a[0], b[0], b[1], a[1]]), n, [(off[0], .998), (off[0] + m * .25, .998), (off[0] + m * .25, 1 - BAND + .002), (off[0], 1 - BAND + .002)], tone)
            else:
                v0 = off[1] * (1 - BAND - min(.8, y / STONE_TILE))
                h = min(1 - BAND - v0 - .004, y / STONE_TILE)
                quad(np.array([a[0], b[0], b[1], a[1]]), n, [(off[0], v0 + h), (off[0] + wide / STONE_TILE, v0 + h), (off[0] + wide / STONE_TILE, v0), (off[0], v0)], tone)
            quad(np.array([a[1], b[1], b[2], a[2]]), unit(n + UP), [(off[0], .1), (off[0] + wide / STONE_TILE, .1), (off[0] + wide / STONE_TILE, .1 - r / STONE_TILE), (off[0], .1 - r / STONE_TILE)], tone * 1.05)
        t = rows[:, 2]
        v0 = off[1] * (1 - BAND - min(.8, 2 * z / STONE_TILE))
        k = min(1.0, (1 - BAND - v0) / (2 * z / STONE_TILE))
        quad(t, UP, [(off[0] + q[0] / STONE_TILE, v0 + (q[2] + z) / STONE_TILE * k) for q in t], tone)
        self.pieces.append(dict(v=np.array(V), uv=np.array(U), s=np.array(S), t=np.array(T), long=UP, keep=0))

    def course(self, a, b, y, high, thick, size=1.1, gone=0.0, band=False, out=None):
        """A row of stones from a to b (x, z)."""
        a, b = np.array(a, float), np.array(b, float)
        long = np.linalg.norm(b - a)
        way = (b - a) / long
        turn = math.atan2(-way[1], way[0])
        x = 0.0
        while x < long - .05:
            w = min(self.rng.uniform(.7, 1.3) * size, long - x)
            if long - x - w < .35 * size:
                w = long - x
            if self.rng.random() >= gone:
                m = a + way * (x + w / 2)
                self.block((m[0], y, m[1]), w / 2 - .012, high, thick / 2 * self.rng.uniform(.94, 1.04), turn + self.rng.normal(0, .012), band=band)
            x += w

    def column(self, x, z, r, high, square=False):
        """Drums on each other, the last one broken."""
        y = 0.0
        self.block((x, -.4, z), r * 1.35, .75, r * 1.35, self.rng.normal(0, .05))
        y = .35
        while y < high:
            h = min(self.rng.uniform(.7, 1.0), high - y + .05)
            if h < .25:
                break
            if square:
                self.block((x, y, z), r, h, r, self.rng.normal(0, .05), rough=.09)
            else:
                self.drum(x + self.rng.normal(0, .025), y, z + self.rng.normal(0, .025), r * self.rng.uniform(.95, 1.02), h)
            y += h
        return y

    def drum(self, x, y, z, r, h, n=14, low=None, hollow=False, dim=1.0):
        low = r if low is None else low
        off = self.rng.uniform(0, 1, 2)
        a = 2 * math.pi * np.arange(n + 1) / n
        rag = 1 + self.rng.uniform(-.05, .02, n + 1)
        rag[-1] = rag[0]
        ring = lambda q, yy: np.stack([x + np.cos(a) * q * rag, np.full(n + 1, y + yy), z + np.sin(a) * q * rag], 1)
        rings = [ring(low, 0), ring(r, h - .09), ring(r - .09, h)]
        V, U, S, T = [], [], [], []
        v0 = off[1] * .5
        for j in range(2):
            for k in range(n):
                i = len(V)
                V += [rings[j][k], rings[j][k + 1], rings[j + 1][k + 1], rings[j + 1][k]]
                for m, jj in ((k, 0), (k + 1, 0), (k + 1, 1), (k, 1)):
                    U.append((off[0] + a[m] * r / STONE_TILE, v0 + .3 - (rings[j + jj][0][1] - y) / STONE_TILE))
                    S.append(self.lit(unit(np.array([math.cos(a[m]), .0 if j == 0 else .8, math.sin(a[m])]))) * dim * (.74 + .26 * min(1, (rings[j + jj][0][1] + .1) / 1.1)))
                T += [(i, i + 1, i + 2), (i, i + 2, i + 3)]
        i = len(V)
        V += [np.array([x, y + h * (.55 if hollow else 1), z]), *rings[2][:-1]]
        U += [(off[0], v0)] + [(off[0] + (p[0] - x) / STONE_TILE, v0 + .1 + (p[2] - z) / STONE_TILE) for p in rings[2][:-1]]
        S += [.12 if hollow else self.lit(UP) * dim] + [(.5 if hollow else self.lit(UP)) * dim] * n
        T += [(i, i + 1 + k, i + 1 + (k + 1) % n) for k in range(n)]
        self.pieces.append(dict(v=np.array(V), uv=np.array(U), s=np.array(S), t=np.array(T), long=UP, keep=0))

    def rubble(self, x0, x1, z0, z1, count):
        for _ in range(count):
            s = self.rng.uniform(.16, .55)
            self.block((self.rng.uniform(x0, x1), -.12 - .2 * s, self.rng.uniform(z0, z1)), s, s * self.rng.uniform(.8, 1.5), s * self.rng.uniform(.6, 1.0), self.rng.uniform(0, 3), self.rng.normal(0, .35), rough=.12)


def pyramid(r):
    """Steps of stone against the cliff, a stair up its middle, a broken doorway on top."""
    W, D, T = 7.4, 5.6, 5
    for k in range(T):
        w, y = W - 1.12 * k, 1.25 * k - .5
        f = -D + .95 * k
        r.course((-w, f), (-1.7, f), y, 1.27 if k else 1.75, 1.5, 1.5, .03 * k, band=k in (1, 3))
        r.course((1.7, f), (w, f), y, 1.27 if k else 1.75, 1.5, 1.5, .05 * k, band=k in (1, 3))
        for s in (-1, 1):
            r.course((s * w, f + .7), (s * w, D), y, 1.27 if k else 1.75, 1.5, 1.6, .05 * k)
        r.block((0, y - .15, (f + D) / 2 + .4), w - .6, 1.27 if k else 1.75, (D - f) / 2 - .4, rough=.01, dim=.9)
    n = 5 * 4
    for i in range(n):
        y, z = 1.25 * T * (i + 1) / n - .5 + .05, -D - .9 + (.95 * (T - 1) + 1.1) * i / n
        if i in (7, 13):
            r.block((-.45, y - .8, z + .6), 1.0, .8, .6)
            continue
        r.block((0, y - .8, z + .6), 1.62, .8, .6, r.rng.normal(0, .01), rough=.07)
    for s in (-1, 1):
        r.course((s * 1.95, -D - .7), (s * 1.95, -D + 3.6), -.4, 1.2, .5, 1.3)
    top = 1.25 * T - .55
    for s in (-1, 1):
        r.course((s * .75, -.9), (s * 2.6, -.9), top, .8, .7, .9)
        r.course((s * .75, -.9), (s * 2.6, -.9), top + .8, .8, .7, .9, .1)
        r.course((s * 1.15, -.9), (s * 2.6, -.9), top + 1.6, .7, .7, .8, .1 if s < 0 else .5)
    r.block((-.2, top + 2.3, -.9), 2.0, .5, .42, .02, .035, band=True)
    r.course((-2.5, -.5), (-2.5, 2.5), top, .9, .7, .9, .1)
    r.course((2.5, -.5), (2.5, 2.5), top, .9, .7, .9, .3)
    r.rubble(-W - 1, W + 1, -D - 2.2, -D - .5, 9)


def doorway(r):
    """A wall with a door as wide at its shoulders as a T, stepped where it has come down."""
    L = 6.2
    for k in range(6):
        y, h = .72 * k - .35, .74
        left = L - .55 * max(0, k - 2) * 1.5 - (r.rng.uniform(0, .6) if k > 2 else 0)
        right = L * .9 - 1.25 * max(0, k - 1) - r.rng.uniform(0, .5)
        door = .72 if k < 3 else 1.25
        if k < 5:
            r.course((-left, 0), (-door, 0), y, h, .85, 1.25, .02 * k, band=k == 4)
        if right > door + .5 and k < 5:
            r.course((door, 0), (right, 0), y, h, .85, 1.25, .03 * k)
        if k == 5:
            r.block((-.3, y, 0), 2.1, .62, .46, 0, .02, band=True)
            r.course((-3.9, 0), (-2.4, 0), y, h, .8, .9, .2)
    r.course((-L, .4), (-L, 4.6), -.35, .8, .8, 1.2)
    r.course((-L, .4), (-L, 3.8), .45, .8, .8, 1.2, .15)
    r.course((-L, .4), (-L, 2.2), 1.25, .75, .8, 1.0, .2)
    r.rubble(1.5, L + .8, -1.6, 1.4, 8)
    r.rubble(-L, 0, -1.7, -.8, 3)


def colonnade(r):
    tall = [4.6, 4.6, 2.9, 4.6, 1.5, 3.6]
    tops = [r.column(-7.5 + 3.0 * i, 0, .52, h) for i, h in enumerate(tall)]
    y = max(tops[0], tops[1]) - .02
    r.block((-6.0, y, 0), 2.15, .62, .55, 0, .012, band=True)
    r.block((-6.2, y + .6, 0), 1.5, .38, .75)
    r.block((1.5, tops[3] - .05, 0), .85, .55, .6, .1, .05)
    r.course((-8.6, 0), (8.6, 0), -.62, .45, 2.2, 2.0)
    for i, (x, z) in enumerate(((-1.2, -1.9), (4.9, -1.6), (5.8, 1.3))):      # drums that lie there
        d = Ruin(0, 50 + i)
        d.sun = r.sun
        d.drum(0, -.45, 0, .5, .9)
        for p in d.pieces:
            p["v"] = turned(turned(p["v"], np.array([1.0, 0, 0]), math.pi / 2), UP, i * 1.1) + [x, .42, z]
        r.pieces += d.pieces
    r.rubble(-8, 8, -2.4, 2.0, 9)


def kiva(r):
    """A round room's wall, half of it down."""
    n = 20
    for k in range(4):
        for i in range(n):
            a = 2 * math.pi * (i + .5 * (k % 2)) / n
            low = 1.6 + 1.5 * math.cos(a - 1.2) + r.rng.uniform(-.3, .3)
            if k * .55 > low + .3 or (abs(i - 15) < 1 and k < 3):
                continue
            r.block((4.0 * math.cos(a), k * .58 - .35, 4.0 * math.sin(a)), .66, .6, .42, -a + math.pi / 2, rough=.06)
    r.rubble(-4.5, 4.5, -5.6, -4.4, 6)
    r.rubble(-2, 2, -2, 2, 4)


def stela(r):
    """A standing stone, carved, and a smaller one that leans."""
    r.block((0, -.4, 0), 1.0, .8, .7, .0)
    for k in range(4):
        r.block((0, .35 + k * .74, 0), .62 - .03 * k, .75, .32, band=True, rough=.03)
    r.block((0, 3.3, 0), .74, .32, .42)
    r.block((1.9, -.3, .3), .42, 1.7, .26, .3, .16, band=True)
    r.rubble(-1.8, 2.2, -1.4, -.6, 3)


def torch(r):
    r.block((0, -.3, 0), .55, .55, .55, rough=.03)
    r.block((0, .24, 0), .42, .32, .42, rough=.03)
    r.block((0, .55, 0), .30, 1.15, .30, rough=.02, taper=.04)
    r.block((0, 1.69, 0), .38, .2, .38, rough=.02)
    r.drum(0, 1.80, 0, .56, .42, 12, low=.26, hollow=True)


def parapet(r):
    """A length of the low fence where a stream leaves the road: two carved posts, a pierced slab between them; never whole."""
    for x in (-1.25, 1.25):
        high = .92 if r.rng.random() < .75 else .55
        r.block((x, -.6, 0), .30, .78, .30, rough=.05)
        r.block((x, .16, 0), .22, high - .16, .22, r.rng.normal(0, .03), band=True, rough=.05, taper=.02)
        if high > .8:
            r.block((x, high - .02, 0), .30, .17, .30, r.rng.normal(0, .08), rough=.08)
            r.block((x, high + .13, 0), .17, .16, .17, r.rng.uniform(0, 1), rough=.08, taper=.06)
    for x in (-.62, -.21, .21, .62):                          # uprights, light between them
        if r.rng.random() < .85:
            r.block((x, -.4, 0), .10, 1.02 if r.rng.random() < .8 else .72, .13, r.rng.normal(0, .05), rough=.05)
    r.block((0, -.5, 0), .98, .62, .19, rough=.05)
    if r.rng.random() < .7:
        r.block((-.02, .60, 0), .98, .20, .20, 0, r.rng.normal(0, .015), band=True, rough=.05)
    else:                                                     # its rail broken, the rest of it on the ground
        r.block((-.52, .60, 0), .46, .20, .20, 0, -.03, band=True, rough=.08)


FLAME = 2.04                      # over a torch's foot


# ---------------------------------------------------------------------------
# The arch
# ---------------------------------------------------------------------------
def arch(folder, name, rd, land, s, pictures):
    """Rock from one side of the road over to the other, of the land's own pictures."""
    p, r, f = rd.pos[s], rd.flat[s], unit(rd.fwd[s] * [1, 0, 1])
    nt, nk = 120, 64
    feet = [land.ground(k, s, 11.5)[1] - p[1] for k in (0, 1)]
    out = [rd.out[k][s] + 11.5 for k in (0, 1)]
    top = 17.5
    V = np.zeros((nt, nk, 3))
    way = lambda t: np.array([-out[0] + (out[0] + out[1]) * (.5 - .5 * math.copysign(abs(math.cos(t)) ** .86, math.cos(t))), 0])
    for i, t in enumerate(np.linspace(0, math.pi, nt)):
        x = way(t)[0]
        side = 0 if t < math.pi / 2 else 1
        low = feet[side] - 5.0
        c = abs(math.cos(t))
        y = low + (top - low) * math.sin(t) ** .72 + 1.6 * math.sin(2.3 * t + .4) * math.sin(t)
        out_, up_ = -math.copysign(c, math.cos(t)), math.sin(t) ** 1.0
        n = unit(np.array([out_, .15 + up_]))                 # away from the hole
        thick, long = 2.7 + 5.2 * c ** 3, 4.4 + 5.5 * c ** 2.2 + 1.2 * math.sin(t * 3.1 + 1)
        for k in range(nk):
            a = 2 * math.pi * k / (nk - 1)
            b, e = math.copysign(abs(math.cos(a)) ** .8, math.cos(a)), math.copysign(abs(math.sin(a)) ** .8, math.sin(a))
            V[i, k] = [x + n[0] * b * thick, y + n[1] * b * thick, e * long + 1.8 * math.sin(t * 1.7)]
    W = p + V[..., :1] * r + V[..., 1:2] * UP + V[..., 2:] * f
    for _ in range(2):
        du = np.gradient(W, axis=0)
        dv = np.concatenate([W[:, 1:2] - W[:, -2:-1], W[:, 2:] - W[:, :-2], W[:, 1:2] - W[:, -2:-1]], 1)
        nn = unit(np.cross(du, dv))
        mid = W[:, :-1].mean(1, keepdims=True)
        nn = np.where(((nn * (W - mid)).sum((1, 2)) < 0)[:, None, None], -nn, nn)
        if _ == 0:                                            # weathered: broad bulges, layers cut back, small breaks
            layer = np.clip(noise(W * [.22, 1, .22], 2.3, 502) * 3.2, -1, 1)
            crack = np.clip(1 - np.abs(noise(W * [1, .35, 1], 5.5, 505)) * 7, 0, 1)
            broken = np.clip(noise(W, 3.4, 503) * 2.4, -1, 1)
            W = W + nn * (1.7 * noise(W, 8.5, 501) + .60 * layer - 1.0 * crack + .60 * broken + .30 * noise(W, 1.4, 504))[..., None]
            q = W - p
            x, y = q @ r, q[..., 1]
            into = (np.abs(x) < np.where(x < 0, rd.out[0][s], rd.out[1][s]) + 1.0) & (y < 9.5)
            W[..., 1] = np.where(into, p[1] + 9.5 + .2 * (y - 9.5), W[..., 1])
    lit = np.clip(nn @ base.SUN * 1.05 + .12, .08, 1)
    under = np.clip(.5 - nn[..., 1], 0, 1)
    lit = lit * (1 - .45 * under)
    # Its picture's place comes from the way each corner looks: an underside is rock as a side is.
    h = nn[..., [0, 2]]
    long = np.linalg.norm(h, axis=-1, keepdims=True)
    h = np.where((nn[..., 1:2] < .1) & (long < .85), h / np.maximum(long, 1e-3) * .85, h)
    foot = np.round(p / 12) * 12.0
    tri = []
    for i in range(nt - 1):
        for k in range(nk - 1):
            a, b, c, d = i * nk + k, (i + 1) * nk + k, (i + 1) * nk + k + 1, i * nk + k + 1
            tri += [(a, b, c), (a, c, d)]
    write_model(folder / f"{name}.nfm", np.concatenate([W - foot, h, lit[..., None]], -1).reshape(-1, 6), tri, pictures, land=True)
    return f"object {folder.name}/{name} {foot[0]:.1f} {foot[1]:.1f} {foot[2]:.1f} 0 1 700 1", len(tri)


# ---------------------------------------------------------------------------
# All of it
# ---------------------------------------------------------------------------
def facing(rd, side, s, away=False):
    """The yaw of a thing beside slice s whose front (its -z) is to the road, or away from it."""
    z = rd.flat[s] * (1 if side == RIGHT else -1) * (-1 if away else 1)
    return math.degrees(math.atan2(-z[0], z[2]))


LAMPLIGHT = np.array([255, 206, 138]) / 255
LAMP_HIGH = 7.45                                # a lamp's rim over the road
ART_BEND = .528                                 # of the art's height, from the top: where a wall's two quads meet
LAMP_LIFT, LAMP_POWER = .05, .62


LAMP_AROUND = 18
# A lamp from its rim up: how far out, how high over the rim, and its place in the picture (0 the black shell, 1 the bright inside).
SHELL = ((.36, .02, .02), (.42, -.01, .06), (.44, .05, .10), (.43, .12, .20), (.38, .26, .36), (.29, .38, .50), (.20, .45, .58), (.17, .47, .60), (.17, .60, .72),
         (.19, .66, .80), (.10, .68, .84), (.05, .69, .86))
LENS = ((.36, .02), (.33, -.05), (.24, -.11), (.12, -.145), (0, -.155))


def lamp_sheet():
    """Left the shell's black paint from the rim up, right the glass over its silver reflector (unlit)."""
    y, x = np.mgrid[0:256, 0:256] / 256
    im = np.empty((256, 512, 3), np.float32)
    black = 30 + 26 * np.exp(-((x - .3) / .09) ** 2) + 12 * np.exp(-((x - .75) / .12) ** 2)      # it shines a little on two sides
    black += 20 * np.exp(-((y - .07) / .02) ** 2) - 12 * (np.abs(((y - .60) * 60) % 1 - .5) < .2) * ((y > .6) & (y < .73))   # the rim, the neck's grooves
    im[:, :256] = black[..., None] * np.array([1.0, 1.0, 1.04])
    d = np.hypot(x - .5, y - .5) * 2
    turn = np.arctan2(y - .5, x - .5)
    glass = 128 + 46 * np.cos(turn * 2 - .6) * d - 60 * np.exp(-(d / .16) ** 2) + 12 * np.cos(d * 19) * (d > .2) - 60 * np.clip((d - .9) / .1, 0, 1)
    im[:, 256:] = glass[..., None] * np.array([.96, .98, 1.0])
    im = np.concatenate([im, im])
    return Image.fromarray(np.clip(im, 0, 255).astype(np.uint8))


def lamp_shape(at, x, z, top):
    """A round black projector lamp looking down from a tunnel's roof, on a stem from a plate: its triangles (points, uv, light), and its glass's."""
    turn = np.linspace(0, 2 * math.pi, LAMP_AROUND + 1)
    out = [x * math.cos(a) + z * math.sin(a) for a in turn]
    shell, glass = [], []

    def round_(rows, into, how):
        for (r0, y0, v0), (r1, y1, v1) in zip(rows, rows[1:]):
            for k in range(LAMP_AROUND):
                q = [at + out[k + e] * r + UP * y for e, r, y in ((0, r0, y0), (1, r0, y0), (1, r1, y1), (0, r1, y1))]
                uv = [how(k + e, r, v) for e, r, v in ((0, r0, v0), (1, r0, v0), (1, r1, v1), (0, r1, v1))]
                for t in ((0, 1, 2), (0, 2, 3)):
                    if not (r0 < 1e-6 and t == (0, 1, 2)) and not (r1 < 1e-6 and t == (0, 2, 3)):
                        into.append(([q[i] for i in t], [uv[i] for i in t]))
    paint = lambda k, r, v: (.01 + .48 * k / LAMP_AROUND, .005 + .49 * v)
    round_(SHELL, shell, paint)
    up = top - at[1]
    round_(((.045, .66, .3), (.045, up - .05, .3)), shell, paint)
    round_(((.02, up - .07, .3), (.17, up - .06, .3), (.20, up - .02, .3), (.20, up + .12, .3)), shell, paint)
    round_([(r, y, 0) for r, y in LENS], glass, lambda k, r, v: (.75 + .245 * r / .36 * math.cos(turn[k]), .25 + .245 * r / .36 * math.sin(turn[k])))
    return shell, glass


ART_EVERY, ART_FIRST = 12, (4, 10)              # slices from one panel of rock art to the next on a wall, and the first on each
ART_WALLS = {2: 0, 3: 0, 8: 1, 9: 1}             # a tunnel's columns the art is on: its walls from the road to 5.7 m, left and right
ART_LIFT, ART_SHADE = .03, 1.0


def art_sheets(track, folder, climate, uv):
    """A climate's rock with art, for each wall two panels one over the other: the figures alone (cut out along their edges),
    and the whole of it in the lamps' light.  uv: the rock's picture up each wall, (from the top, where the two quads meet, to the foot)."""
    rock = np.asarray(art.picture(art.rock(climate, 2048)).convert("RGB"), np.float32)
    for side, (top, bend, foot) in enumerate(uv):
        t = (np.arange(1024) + .5) / 1024
        v = np.where(t < ART_BEND, top + (bend - top) * t / ART_BEND, bend + (foot - bend) * (t - ART_BEND) / (1 - ART_BEND))
        wall = rock[(v % 1 * 2048).astype(int) % 2048]
        wall = wall[:, ::-1] if side else wall                # the right wall runs the other way for who looks at it
        cut = [rock_art.cut(2 * n + side, wall) for n in (0, 1)]
        full, where = (np.concatenate([c[k] for c in cut]) for k in (0, 1))
        figures = np.dstack([full, where * 255.0])
        near = ndimage.binary_dilation(where, iterations=12)
        figures[~near] = 0
        Image.fromarray(figures.astype(np.uint8)).save(folder / f"art_{climate}_{side}.png", compress_level=6)
        Image.fromarray(np.clip(full * LAMPLIGHT, 0, 255).astype(np.uint8)).resize((1024, 1024), Image.Resampling.LANCZOS).save(folder / f"art_lit_{climate}_{side}.png", compress_level=6)


def art_panel(track, b, s, tube, side):
    """Which panel is on this slice of a tunnel's wall and which half of it: (0 or 1, 0 or 1), or None."""
    first, last = track.run_of(b)
    n, r = divmod(s - first - ART_FIRST[side], ART_EVERY)
    return ((n + tube) % 2, r) if n >= 0 and r < 2 and s - r + 2 <= last - 2 else None


def tunnel_lamps(track, folder):
    """The tunnels' lamps, black and round, hung from their roofs, and the rock art on their walls.  At night the lamps are lit, and light the rock and the road round them: light alone (props.txt's "glow"),
    on the tunnel's own corners, each picture the surface's own in the lamps' colour."""
    rd = track.road
    def lit(picture, gain, file):                             # twice over, one under the other: v runs past 1; square, as the game reads them
        im = np.asarray(art.picture(picture).convert("RGB"), np.float32) * LAMPLIGHT * gain
        Image.fromarray(np.clip(np.concatenate([im, im]), 0, 255).astype(np.uint8)).resize((1024, 1024), Image.Resampling.LANCZOS).save(folder / file, compress_level=6)
    climates = {track.climate(b * 8) for b in range(track.count) if track.cover(b) == 1}
    for c in climates:
        lit(art.rock(c, 512), 1.0, f"lamp_rock_{c}.png")
    lit(art.asphalt(512, art.ROAD), 1.7, "lamp_road.png")
    lamp_sheet().save(folder / "lamp.png", compress_level=6)
    y, x = np.mgrid[0:128, 0:128] / 64 - 1                    # the glass lit: white in the middle, warm to its edge
    d = np.clip(np.hypot(x, y), 0, 1)[..., None]
    Image.fromarray(np.clip(np.array([255, 246, 222]) * (1 - d ** 2) + np.array([255, 190, 104]) * d ** 2, 0, 255).astype(np.uint8)).save(folder / "lamp_lit.png")

    seen = {}                                                 # the rock's picture up each wall, a climate
    runs, lines, count = [], [], 0
    for b in range(track.count):
        if track.cover(b) == 1:
            c = track.climate(b * 8)
            if c not in seen:
                v = {q: make(b * 8, 1)[1] for q, make in track.section(b)[1][:12]}
                seen[c] = ((v[2][1], v[2][5], v[3][5]), (v[9][5], v[9][1], v[8][1]))
            if runs and runs[-1][-1] == b - 1 and len(runs[-1]) < 3 and track.climate(b * 8) == track.climate(runs[-1][0] * 8):
                runs[-1].append(b)
            else:
                runs.append([b])
    for c, uv in seen.items():
        art_sheets(track, folder, c, uv)
    for run in runs:
        foot = np.round(rd.pos[run[0] * 8 + 4 * len(run)] + UP * 4)
        meshes = {k: ([], []) for k in ("rock", "road", "lit", "body", "art_0", "art_1", "shine_0", "shine_1")}

        def triangle(kind, points, uv, strong):
            v, t = meshes[kind]
            t.append((len(v), len(v) + 1, len(v) + 2))
            v.extend((*(p - foot), u, w / 2, l) for p, (u, w), l in zip(points, uv, strong))

        for b in run:
            cols, quads = track.section(b)
            tubes = len(cols) // 13
            for i in range(tubes):
                ring = cols[13 * i:13 * i + 13]
                first, last = track.run_of(b)
                lamps = [(ring[6](s % rd.n)[0] + UP * LAMP_HIGH, s) for s in range(b * 8 - 8, b * 8 + 16) if s % 8 in (1, 4, 7) and first <= s < last]
                at = np.array([q for q, _ in lamps])
                rows, dim = ([np.array([c(s % rd.n)[j] for c in ring]) for s in range(b * 8, b * 8 + 9)] for j in (0, 1))

                def light(p, normal):
                    d = p[None] - at
                    far = np.linalg.norm(d, axis=1)
                    d = d / far[:, None]
                    leaves = .14 + .86 * np.clip(-d[:, 1], 0, 1)
                    meets = .25 + .75 * np.clip(-(d @ normal), 0, 1)
                    return float(1 - math.exp(-LAMP_POWER * (LAMP_HIGH ** 2 / np.maximum(far, 2.5) ** 2 * leaves * meets).sum()))

                mouths = [ring[6](m % rd.n)[0] for m in (first, last)]
                fade = lambda q: float(np.clip((min(np.linalg.norm(q - m) for m in mouths) - 1) / 15, 0, 1))
                for r in range(8):
                    s = b * 8 + r
                    axis = (rows[r][6] + rows[r + 1][6]) / 2 + UP * 4
                    for column, make in quads[12 * i:12 * i + 12]:
                        k = column - 13 * i
                        _, tc, _ = make(s, 1)
                        floor = 4 <= k <= 7
                        p = np.array([rows[r][k], rows[r + 1][k], rows[r + 1][k + 1], rows[r][k + 1]])
                        uv = np.array(tc, float).reshape(4, 2)
                        uv[:, 1] -= math.floor(uv[:, 1].min())
                        lift = np.array([UP if floor else unit(rows[x][6] + UP * 4 - q) for q, x in zip(p, (r, r + 1, r + 1, r))]) * LAMP_LIFT
                        kind = "road" if floor else "rock"
                        panel = art_panel(track, b, s, i, ART_WALLS[k]) if k in ART_WALLS else None
                        if panel:                             # a wall with art: its own picture, and its figures on the rock
                            side, (n, half) = ART_WALLS[k], panel
                            kind = f"shine_{side}"
                            up = {2: (0, ART_BEND), 3: (ART_BEND, 1), 8: (1, ART_BEND), 9: (ART_BEND, 0)}[k]
                            uv = np.array([((half + e) / 2, (n + .001 + .998 * up[c]) / 2) for e, c in ((0, 0), (1, 0), (1, 1), (0, 1))])
                            if side:
                                uv[:, 0] = 1 - uv[:, 0]
                            uv[:, 0] = .001 + .998 * uv[:, 0]
                            glim = np.array([dim[r][k], dim[r + 1][k], dim[r + 1][k + 1], dim[r][k + 1]])
                            for tri in ((0, 1, 3), (1, 2, 3)):
                                triangle(f"art_{side}", [p[j] + lift[j] / LAMP_LIFT * ART_LIFT for j in tri], [(uv[j][0], 2 * uv[j][1]) for j in tri], [ART_SHADE * (.536 + .414 * glim[j]) for j in tri])
                            uv[:, 1] *= 2
                        for tri in ((0, 1, 3), (1, 2, 3)):    # as the game cuts them, each in four, a finger's breadth nearer
                            P, T = p[list(tri)], uv[list(tri)]
                            n = np.cross(P[1] - P[0], P[2] - P[0])
                            if np.linalg.norm(n) < 1e-6:
                                continue
                            n = unit(n)
                            n = n if n @ (axis - P.mean(0)) > 0 else -n
                            P = P + lift[list(tri)]
                            P, T = (np.concatenate([m, [(m[0] + m[1]) / 2, (m[1] + m[2]) / 2, (m[2] + m[0]) / 2]]) for m in (P, T))
                            L = [light(q, n) for q in P]
                            if floor:                         # it goes out softly at the mouths, on the road that runs on
                                L = [l * fade(q) for q, l in zip(P, L)]
                            for f in ((0, 3, 5), (3, 1, 4), (5, 4, 2), (3, 4, 5)):
                                triangle(kind, P[list(f)], T[list(f)], [L[j] for j in f])
                for q, s in lamps:
                    if not b * 8 <= s < b * 8 + 8:
                        continue
                    x, z = unit(rd.flat[s] * [1, 0, 1]), unit(rd.fwd[s] * [1, 0, 1])
                    shell, glass = lamp_shape(q, x, z, float(ring[0](s % rd.n)[0][1]))
                    for points, uv in shell + glass:
                        triangle("body", points, [(u, 2 * w) for u, w in uv], [.9] * 3)
                    for points, uv in glass:
                        triangle("lit", [p - UP * .015 for p in points], [((u - .5) * 2, w * 4) for u, w in uv], [1.0] * 3)
        for kind, (v, t) in meshes.items():
            if not t:
                continue
            climate, solid = track.climate(run[0] * 8), kind[:3] in ("bod", "art")
            picture = {"rock": f"lamp_rock_{climate}.png", "body": "lamp.png", "art": f"art_{climate}_{kind[-1]}.png", "shine": f"art_lit_{climate}_{kind[-1]}.png"}.get(kind.split("_")[0], f"lamp_{kind}.png")
            file = f"lamps_{run[0]}_{kind}"
            write_model(folder / f"{file}.nfm", v, t, (picture,), land=0 if solid else 2)
            lines.append(f"{'object' if solid else 'glow'} {folder.name}/{file} {foot[0]:.1f} {foot[1]:.1f} {foot[2]:.1f} 0 1 520 .6")
            count += len(t)
    return lines, count


def build(track, folder, say=print):
    rd, land = track.road, track.land
    name = folder.name
    lines, boxes, count = [], [], 0
    wood_picture().save(folder / "wood.png", compress_level=6)
    stone_picture().save(folder / "stone.png", compress_level=6)

    # The bridge.
    import make_arch_bridge as bridge
    m = bridge.make()
    h = bridge.LONG / 2
    y = bridge.HIGH - bridge.DECK - .35
    m.quad([(-h, y, bridge.WALL), (h, y, bridge.WALL), (h, y, -bridge.WALL), (-h, y, -bridge.WALL)], [(0, 0), (4, 0), (4, 2), (0, 2)], .8)
    v = np.array(m.v)
    v[:, 5] = np.clip(v[:, 5] * .95, 0, 1.2)
    write_model(folder / "arch_bridge.nfm", v, m.t, ("../../trees/arch_bridge.png",), near=m.lod)
    count += len(m.t)
    for at, along, wide in track.spans:
        lines.append(f"object {name}/arch_bridge {at[0]:.3f} {at[1]:.3f} {at[2]:.3f} {math.degrees(math.atan2(along[2], along[0])):.3f} {wide / bridge.LONG:.5f} 1500 .44")

    line, n = arch(folder, "arch", rd, land, track.spec["props"]["arch"], ("rock_med.png", "ground_med.png"))
    lines.append(line)
    count += n

    def place(kind, file, side, s, d, yaw=0.0, away=False, along=0.0, half=None, high=1.0, keep=1.0, make=None, seed=1, sink=0.0, soft=False, scale=1):
        """One thing at a slice, d metres past the wall line; half: its box, and it breaks."""
        nonlocal count
        at = land.ground(side, s, d) + unit(rd.fwd[s] * [1, 0, 1]) * along - UP * sink
        turn = facing(rd, side, s, away) + yaw
        if make is not None:
            t = kind(0.0 if soft else turn, seed, soft)
            make(t)
            count += t.write(folder, file, ("stone.png",) if kind is Ruin else ("wood.png",), half is not None)
        where = f"{name}/{file} {at[0]:.2f} {at[1]:.2f} {at[2]:.2f} {turn:.1f} {scale}"
        lines.append(f"object {where} 480 1" if half is None else f"break {where} {half[0]} {half[1]} {high} {keep}")
        c, q = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        return at, np.array([c, 0, q]), np.array([-q, 0, c])

    def solid(p, x, z, dx, dz, a, b, high):
        o = p + x * dx + z * dz
        boxes.append((o[0], o[1] - .5, o[2], x[0], x[2], z[0], z[2], a, b, high))

    # The ghost town.
    T = track.spec["props"].get("town")
    if T:
        side, s0 = ("left", "right").index(T["side"]), T["at"]
        row = [(bones_of_house, "frame", -13, 27, -4, (4.0, 3.7), 3.0, .78), (barn, "barn", -9, 32, 4, (5.4, 6.2), 6.4, .66), (store, "store", -6, 29, -2, (4.7, 5.6), 4.6, .66),
               (saloon, "saloon", -3, 30, 1, (6.1, 6.6), 6.8, .58), (small("BANK", WHITE), "bank", 0, 28, -3, (3.7, 4.6), 3.8, .70),
               (small("SHERIFF", GREY), "sheriff", 2, 28.5, 3, (3.7, 4.6), 3.8, .70), (small("HOTEL", GREEN), "hotel", 5, 28, -5, (3.7, 4.6), 3.8, .70)]
        for k, (make, file, ds, d, yaw, half, high, keep) in enumerate(row):
            place(House, file, side, s0 + ds, d, yaw, half=half, high=high, keep=keep, make=make, seed=70 + k)
        place(House, "tower", side, s0 + 8, 33, 20, half=(1.9, 1.9), high=8.0, keep=.8, make=tower, seed=84)
        place(House, "wagon", side, s0 - 5, 17, 25, half=(1.8, 1.2), high=1.5, keep=.93, make=wagon, seed=85)
        for k, (what, file, high, half, spots) in enumerate((
                (barrel, "barrel", .9, (.36, .36), ((-3, 20.5, -5.2), (-3, 20.3, -4.4), (-6, 21.4, 3.2), (3, 21.2, 0), (5, 21.6, 2.6), (-7, 20.0, 1.0), (0, 21.0, 2.5))),
                (crate, "crate", .9, (.45, .45), ((-6, 21.4, -3.6), (-6, 20.5, -2.4), (-9, 23.0, 4.8), (2, 21.2, 2.7), (-4, 20.5, 1))),
                (rail, "rail", 1.1, (2.1, .15), ((-3, 19.3, 3.0), (2, 19.6, -1.2), (-6, 19.2, .6))),
                (fence, "fence", 1.2, (1.7, .15), tuple((x, 11.0 + .6 * (x % 3), 0) for x in (-15, -14, -12, -7, 4, 6, 8, 9)) + ((11, 34, 0), (12, 35, 0), (-16, 33, 0), (-17, 34, 0))),
                (cross, "cross", 1.1, (.4, .1), ((12, 40, 0), (12, 42.5, 2.2), (13, 40.5, -1), (13, 43.5, .8), (14, 41, 0))))):
            for i, (ds, d, along) in enumerate(spots):
                place(House, file, side, s0 + ds, d, float(np.random.default_rng(900 + 31 * k + i).uniform(-14, 14)) + (0 if what is not barrel else 40 * i), along=along, half=half, high=high,
                      keep=.96, make=what if i == 0 else None, seed=90 + k, soft=True)

    # The tunnels' lamps, lit at night.
    lit, n = tunnel_lamps(track, folder)
    lines += lit
    count += n

    # The temple's ruins and the torches.
    R = track.spec["props"].get("ruins")
    if R:
        side = ("left", "right").index(R["side"])
        for k, (what, s, d, yaw) in enumerate(R["at"]):
            make = {"pyramid": pyramid, "doorway": doorway, "colonnade": colonnade, "kiva": kiva, "stela": stela}[what]
            p, x, z = place(Ruin, f"{what}_{k}", side, s, d, yaw, make=make, seed=120 + k)
            for dx, dz, a, b, high in {"pyramid": ((0, .2, 8.2, 6.4, 7.0),), "doorway": ((-3.5, 0, 2.8, .5, 3.4), (3.0, 0, 2.3, .5, 2.2), (-6.2, 2.4, .5, 2.2, 2.0)),
                                       "colonnade": tuple((-7.5 + 3.0 * i, 0, .7, .7, 3.0) for i in range(6)), "kiva": ((0, 0, 4.0, 4.0, 2.2),), "stela": ((.6, 0, 1.7, .7, 3.4),)}[what]:
                solid(p, x, z, dx, dz, a, b, high)
        for i, (s, d, along) in enumerate(R["torches"]):
            p, x, z = place(Ruin, "torch", side, s, d, 0, along=along, make=torch if i == 0 else None, seed=140, soft=True)
            solid(p, x, z, 0, 0, .5, .5, 2.4)
            lines.append(f"torch {p[0]:.2f} {p[1] + FLAME:.2f} {p[2]:.2f} 1.15")

    # A low fence of the same stone where each stream leaves the road: nobody can drive down it.
    made = set()
    for q, (s, st) in enumerate(rd.streams):
        side = 1 - ("left", "right").index(st["side"])
        for k in range(-4, 5):                                # a gap between each and the next, narrower than a car
            off = k * 3.75
            ds = round(off / rd.step)
            kind = (k + 4 + q) % 4
            place(Ruin, f"parapet_{kind}", side, s + ds, land.strip[side][s + ds] + .45, along=off - ds * rd.step, sink=.05,
                  make=parapet if kind not in made else None, seed=160 + kind, soft=True)
            made.add(kind)

    # The skulls.
    K = track.spec["props"].get("skulls")
    if K:
        rng = np.random.default_rng(K.get("seed", 3))
        for i, (s, side) in enumerate(K["at"]):
            side = ("left", "right").index(side)
            wide = land.limit[side][s % rd.n]
            d = rng.uniform(.8, max(1.1, min(wide - .6, 4.0)))
            place(House, f"skull_{i % 3}", side, s % rd.n, d, float(rng.uniform(-14, 14)) + (58 if side == RIGHT else -58) * TOWARD, along=float(rng.uniform(-2, 2)), half=(.35, .25), high=2.8, keep=.985, scale=1.25,
                  make=skull if i < 3 else None, seed=150 + i % 3, soft=True)
    (folder / "models.txt").write_text("".join(f"{p.name} {p.stat().st_size}\n" for p in sorted(folder.glob("*.nfm"))))
    say(f"[LAND] the track's own models: {count} triangles, {len(lines)} lines, {len(boxes)} boxes to hit")
    return lines, boxes


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    wood_picture().save(folder / "wood.png")
    stone_picture().save(folder / "stone.png")
