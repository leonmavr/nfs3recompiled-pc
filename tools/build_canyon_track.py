#!/usr/bin/env python3
"""Build a canyon track (Raceway #2) from a drawn route: tools/tracks/raceway_2.json.

    python3 tools/build_canyon_track.py tools/tracks/raceway_2.json --slot trk013
    python3 tools/build_canyon_track.py tools/tracks/raceway_2.json --out /tmp/try --preview /tmp/map.png

build_track.py lays a strip of the same few shapes beside the road and lists every
block within 560 m as seen: the game drops a block whole once its centre is past
the view's far distance (500 m, sub_41cdc0), so whatever stands in plain view out
there pops.  The game's own tracks never let that be seen: a block lists about 14
others, 330 to 370 m of road, and the land hides the rest.  This tool works the
same way round:

  1. the route is traced from the drawing, its bends opened to a least radius;
  2. one land is made round it: each side of each slice runs out to a ridge, and
     where two legs of the road lie near each other both sides climb to the same
     ridge half way between, higher than either road;
  3. what each block sees is then *looked at*: the land is drawn from the road
     (a small depth-buffer renderer in C), all round, with every block in it, and
     a block's list is what showed.  Where something past Tuning.sight still
     shows, the ridge in front of it is raised and it is looked at again.

The pictures are The Summit's own (trk007, whose set is Rocky Pass's under snow),
copied texel for texel, so the texture pack, the 3D trees, fences and the horizon
that know them by their hash apply here too.  The cliffs, the ice, snow's ragged
edges and the road under snow are tools/make_canyon_textures.py's.
"""

import argparse
import configparser
import ctypes
import hashlib
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_track  # noqa: E402
import build_track as bt  # noqa: E402
import make_canyon_textures as art  # noqa: E402
from export_textures import fsh as read_fsh  # noqa: E402
from texture_pack import fnv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TRACKS_DIR = ROOT / "gamedata" / "tracks"
TEXPACK_DIR = ROOT / "gamedata" / "texturepack"
MODELS = ROOT / "assets" / "trees" / "models.txt"
PER_BLOCK = 8                     # slices a block
ROWS = [0, 4, 8, 2, 6, 1, 3, 5, 7]  # a block's rows, coarsest first (lores, medres, hires)
ROW_AT = {r: i for i, r in enumerate(ROWS)}


class Tuning:
    """Every number the land is made with, in one place (metres unless said)."""
    sight = 462.0            # the furthest a block's middle may be and still be listed (half a block inside the far distance)
    beyond = 90.0            # land this much further must not show: it would appear as it came within sight
    far = 500.0              # the game's far distance at View Distance Full
    reach = 78.0             # how far a side runs out to its ridge
    reach_ledge = 112.0      # ... over a drop
    apart = 90.0             # road this far along is another leg
    crest = 8.5              # a shared ridge over the higher of its two roads
    crest_free = 21.0        # a ridge with nothing behind it, over its road
    raise_step = 5.0         # a ridge seen over is raised by this and looked at again
    raise_rounds = 7
    leak = 0.0006            # this much of the picture past the sight distance is let be
    sliver = 0.0008          # a ridge seen from behind and showing less face than this is left out
    listed = 0.00004         # a block showing more than this is listed
    tunnel_half = 9.0        # the wall line in a tunnel
    tunnel_high = 7.0
    portal_height = 29.0     # the rock face over a tunnel's mouth
    tunnel_height = 7.0      # simhts.dat: the ceiling over each slice
    gallery_height = 6.2
    open_height = 65.0       # high enough for a jump
    trees_block = 3.45       # trees a block, about
    tree_clear = 5.0         # from the wall line
    rocks_block = 0.34
    grade_smooth = 9.0       # slices, the height's smoothing
    arena_share = 0.985      # nothing but the track is read into it
    rock_steps = 6           # a cliff's picture meets its corners at so many places up it
    fringe_high = 2.6        # snow against a rock's foot, metres
    cap_high = 1.7           # ... hanging over its top
    lift = 0.13              # an edge's picture stands this far off what it covers
    ice_thick = (0.30, 0.60) # how far a frozen fall stands out: at least, and more by noise
    ice_least = 5            # pairs of slices a fall is long, at least
    snow_from = ((138, 0.0), (164, 1.0), (209, 1.6), (242, 2.3), (283, 3.2))   # height: how deep snow lies on the road
    jump_run = 54.0          # a jump's ramp, and the way down from its lip
    jump_land = 72.0
    jump_level = 170.0       # ... and back to the road's own height
    jump_air = 14            # slices past a lip a car may be in the air, and see further
    high = 176.0             # over this the trees are the summit's, white
    cliff_tall = 29.0        # a cliff is no taller than this before the land leans back
    drop_deep = (32.0, 8.0)  # a drop's depth, and how much it wanders
    shore_rise = (.12, .0105)   # a lake's bank: its rise a metre, and a metre squared
    lake_deep = 3.0          # the bed under the water, nowhere to be seen
    lake_cell = 16.0         # a quad of water, and its picture
    ice_segment = 11.0       # a piece of the ice round a lake, along the shore
    ice_reach = (9.0, 17.0)  # how far out it reaches
    ice_lift = 0.15          # it lies this much over the water
    lake_shelf = 0.04        # the ground under the ice a car drives on, over the water
    lake_brink = 0.8         # it ends this far inside the ice's edge: the brink gives way
    lake_drop = (3.2, 1.9)   # the bed goes down in so many metres, by so many: a car's roof under, the camera's eye not
    lake_drive = 12.0        # past the brink, how far a car can go
    lake_most = 48.0         # open water further from the wall line than this is out of reach
    strip = (0.9, 0.9, 1.1, 0.9, 0.3, 12.0, 3.0, 32.0, 26.0)   # by KINDS: level ground from the wall line to where it rises, all of it driven on
    strip_covered = 0.25     # ... in a tunnel or a gallery
    drive_turn = 1.5         # its edge moves out or in by this from slice to slice at most: a wall to slide along, not a step
    lake_turn = 2.8          # ... beside a lake
    trunk = 0.9              # a tree's trunk to a car, metres round
    rail_high = 1.15         # a guard rail's top over the ground, and its foot under it
    rail_deep = 0.15
    fence_high = 1.3         # a wooden fence's (the spec's "fences")
    fence_before = 0.12      # it stands this far before the driven ground's edge
    solid_most = 500         # things that can be hit, the game's table holds 512


# The Summit's pictures by their place in tr070.qfs.
ROAD_L, ROAD_R, SHOULDER, SHOULDER_BARE = 82, 81, 52, 11
START_ROAD, START_EDGE = 8, 9
SNOW, SNOW_SOFT, SNOW_GREY, BANK_BROWN = 128, 129, 130, 131
RAIL, BRIDGE_RAIL = 78, 58
RANCH_FENCE = (5, 149)        # another track's: Lost Canyons' two rails on posts, a model by its hash (assets/trees/models.txt)
CONCRETE, TUNNEL_WALL, TUNNEL_CEIL = 175, 184, 185
GALLERY_WALL, GALLERY_CEIL = 182, 183
LAMP = 179
POST, CHEVRON = 15, 18
SIGN_HAIRPIN, SIGN_BENDS, SIGN_TUNNEL, SIGN_BEND = 20, 21, 23, 22
PINES_LOW, PINES_HIGH, BARE_TREE, BUSH = (53, 54), (161, 162), 163, 127
FOREST_LOW, FOREST_HIGH = 165, 166
LOG_WALL, LOG_WINDOW, LOG_DOOR = 145, 146, 143
# What the ground is under each (the game's own choice on The Summit).
SURFACE = {ROAD_L: 1, ROAD_R: 1, START_ROAD: 1, SHOULDER: 138, SHOULDER_BARE: 138, START_EDGE: 74}
SNOW_GROUND, SCENERY, SHOULDER_GROUND = 15, 14, 138
INSET = 3 / 128
# A thing to hit, as The Summit has its own: how far round (1/256 m, halved by the game for a tree), and what it is.
SOLID_ROUND = {1: round(Tuning.trunk * 2 * 256), 2: 0x3D, 3: round(1.9 * 256)}
SOLID_KIND = {1: (0x26, 0, 0, 1), 2: (0x09, 0, 0, 2), 3: (0x09, 0, 0, 2)}
NOT_LIT = 0x00
LANE_EDGE = bytes.fromhex("10001000f81dde010000003d0000003d0000783f0000003d0000783f0000783f0000003d0000783f04ff0000010500")
LANE_MIDDLE = bytes.fromhex("10001000581dde010000003d0000003d0000783f0000003d0000783f0000783f0000003d0000783f04ff0000010100")
# The baked light, B G R as the game stores it: its shade is blue, its sun white.
SHADE, SUNLIT = np.array([182.0, 142.0, 118.0]), np.array([255.0, 250.0, 242.0])
SUN = np.array([0.46, 0.62, -0.64]) / np.linalg.norm([0.46, 0.62, -0.64])
UP = np.array([0.0, 1.0, 0.0])


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


def blur(a, sigma):
    """A closed lap's values smoothed by a Gaussian of so many slices."""
    n = len(a)
    f = np.fft.rfftfreq(n)
    g = np.exp(-2 * (math.pi * f * sigma) ** 2)
    return np.fft.irfft(np.fft.rfft(a, axis=0) * (g if a.ndim == 1 else g[:, None]), n, axis=0)


def polygon(corners, block, both=False):
    """A quad as the game reads it (sub_41ae90, sub_41b640): its flags are the thirteenth byte, 0x10 drawn from both sides."""
    return struct.pack("<4HHHBB", *corners, block, 0, 0x10 if both else 0, 0)


def noise(p, scale, seed):
    """Value noise in the world (so two strips that meet agree), -1 to 1."""
    q = np.asarray(p) / scale
    i = np.floor(q).astype(np.int64)
    f = q - i
    f = f * f * (3 - 2 * f)
    out = 0.0
    for k in range(8):
        c = np.array([k & 1, k >> 1 & 1, k >> 2 & 1])
        j = i + c
        h = (j[..., 0] * 374761393 + j[..., 1] * 668265263 + j[..., 2] * 2147483647 + seed * 1274126177) & 0xFFFFFFFF
        h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
        v = ((h ^ (h >> 16)) & 0xFFFF) / 32767.5 - 1
        out = out + v * np.prod(np.where(c == 1, f, 1 - f), axis=-1)
    return out


# ---------------------------------------------------------------------------
# The route
# ---------------------------------------------------------------------------

def route(spec):
    pts = spec["path"]
    xy = np.array([[p[0], -p[1]] for p in pts], float)
    n = spec["blocks"] * PER_BLOCK

    def even(p, count):
        """A closed line at equal steps, and where each came from (0 to 1)."""
        q = np.vstack([p, p[:1]])
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        t = np.arange(count) / count * s[-1]
        return np.stack([np.interp(t, s, q[:, k]) for k in range(2)], 1), s

    # A smooth line through the points (Catmull-Rom), at the lap's scale.
    dense = []
    m = len(xy)
    for i in range(m):
        a, b, c, d = xy[i - 1], xy[i], xy[(i + 1) % m], xy[(i + 2) % m]
        for t in np.arange(16) / 16:
            dense.append(bt.catmull_rom(a, b, c, d, t))
    dense = np.array(dense)
    marks = np.arange(m) * 16
    line, s = even(dense, n)
    mark_at = s[marks] / s[-1]        # each drawn point's place round the lap
    line = blur(line, 1.6)

    keyed = [(mark_at[i], p[2]) for i, p in enumerate(pts) if len(p) > 2]
    kt, kh = np.array([k for k, _ in keyed]), np.array([h for _, h in keyed], float)
    at = np.arange(n) / n
    high = np.interp(at, np.concatenate([kt - 1, kt, kt + 1]), np.tile(kh, 3))
    high = blur(high, Tuning.grade_smooth)

    centre = line.mean(0)
    line -= line[0]
    least = spec["road"]["least_radius"]
    for _ in range(4000):            # the drawing's bends, opened where they are too tight
        length = np.linalg.norm(np.roll(line, -1, 0) - line, axis=1).sum()
        scale = spec["length_m"] / length
        w = line * scale
        d = np.roll(w, -2, 0) - np.roll(w, 2, 0)
        a = np.arctan2(d[:, 0], d[:, 1])
        turn = np.abs((np.roll(a, -2) - np.roll(a, 2) + math.pi) % (2 * math.pi) - math.pi)
        r = 4 * spec["length_m"] / n / np.maximum(turn, 1e-6)
        tight = blur((r < least).astype(float), 3) > 0.02
        if not (r < least).any():
            break
        soft = (np.roll(line, 1, 0) + np.roll(line, -1, 0)) / 2
        line = np.where(tight[:, None], line + 0.5 * (soft - line), line)
        if _ % 20 == 0:
            line, _s = even(line, n)
    line, _s = even(line, n)
    line = blur(line, 1.0) * scale
    line -= line[0]
    # Rises and dips of a mountain road, over the long climb.
    arc = np.arange(n) * spec["length_m"] / n
    roll = np.sin(arc / spec["length_m"] * 2 * math.pi * 23 + 0.7) * 1.9 + np.sin(arc / spec["length_m"] * 2 * math.pi * 37) * 1.0
    calm = 1 - np.exp(-(np.minimum(arc, spec["length_m"] - arc) / 160.0) ** 2)   # level at the grid
    pos = np.stack([line[:, 0], high + roll * calm, line[:, 1]], 1)
    lips = []
    for jump in spec.get("jumps", []):
        x, y = jump["at"]
        lip = int(np.argmin(np.hypot(pos[:, 0] - (x - pts[0][0]) * scale, pos[:, 2] + (y - pts[0][1]) * scale)))
        lips.append(lip)
        d = ((np.arange(n) - lip + n // 2) % n - n // 2) * spec["length_m"] / n
        T = Tuning
        up, drop = jump["height"], jump["drop"]
        add = np.where(d <= 0, up * np.clip(1 + d / T.jump_run, 0, 1) ** 2, up - (up + drop) * np.clip(d / T.jump_land, 0, 1))
        back = np.clip((d - T.jump_land) / T.jump_level, 0, 1)
        add = np.where(d > T.jump_land, -drop * (1 - back * back * (3 - 2 * back)), add)
        pos[:, 1] += blur(add, 1.1)
    place = lambda p: int(np.argmin(np.hypot(*(np.array([(xy[:, 0]), (xy[:, 1])]) - np.array([[p[0]], [-p[1]]])))))
    slice_of = lambda p: int(round(mark_at[place(p)] * n)) % n
    return pos, slice_of, lips


class Road:
    def __init__(self, spec):
        self.spec = spec
        self.pos, self.slice_of, self.lips = route(spec)
        n = self.n = len(self.pos)
        d = np.roll(self.pos, -1, 0) - np.roll(self.pos, 1, 0)
        self.fwd = unit(d)
        self.flat = unit(np.cross(UP, self.fwd))
        step = np.linalg.norm(np.roll(self.pos, -1, 0) - self.pos, axis=1)
        self.length, self.step = step.sum(), step.mean()
        a = np.arctan2(self.fwd[:, 0], self.fwd[:, 2])
        turn = (np.roll(a, -2) - np.roll(a, 2) + math.pi) % (2 * math.pi) - math.pi
        self.curve = blur(turn / (4 * self.step), 1.5)      # over 0 turning right
        bank = np.clip(-self.curve * 330, -6.0, 6.0)        # degrees, the outside raised
        self.bank = np.radians(blur(bank, 3))
        u0 = np.cross(self.fwd, self.flat)
        c, s = np.cos(self.bank)[:, None], np.sin(self.bank)[:, None]
        self.right = c * self.flat + s * u0
        self.normal = -s * self.flat + c * u0
        r = spec["road"]
        bend = np.clip(np.abs(self.curve) * 60, 0, 1)
        self.half = blur(np.full(n, float(r["half"])) + 0.8 * bend, 4)
        self.wall = self.half + r["shoulder"]
        self.cover = np.zeros(n // PER_BLOCK, int)          # 1 a tunnel's block, 2 a gallery's
        for st in spec["stretches"]:
            if st.get("cover"):
                b0, b1 = (round(self.slice_of(st[k]) / PER_BLOCK) for k in ("cover_from", "cover_to"))
                self.cover[b0:b1] = 1 if st["cover"] == "tunnel" else 2
        near = np.repeat(self.cover == 1, PER_BLOCK).astype(float)
        t = np.clip(blur(near, 3) * 2, 0, 1)                # the road narrows into a tunnel
        self.wall = np.where(near > 0, Tuning.tunnel_half, self.wall + (Tuning.tunnel_half - self.wall) * t)
        self.half = np.minimum(self.half, self.wall - 3.2)
        self.in_tunnel = near > 0
        self.snow = self.snow_depth()

    def snow_depth(self):
        """How deep snow lies on each half of the road (0 none to 5 all of it) at every second slice, a step at a time."""
        n = self.n
        at = np.arange(0, n, 2)
        arc = np.stack([at * self.step, np.zeros(len(at)), np.zeros(len(at))], 1)
        height, depth = zip(*Tuning.snow_from)
        base = np.interp(self.pos[at, 1], height, depth)
        want = [np.round(base + (base > .2) * noise(arc + np.array([0, 700.0 * k, 0]), 58.0, 97) * 1.15) for k in (0, 1)]
        want = [np.clip(w, 0, 3) for w in want]
        for st in self.spec.get("snowed_in", []):            # driven right over the road
            a, b = self.slice_of(st["from"]) // 2, self.slice_of(st["to"]) // 2
            for w in want:
                w[a:b + 1] = st["depth"]
        most = np.full(len(at), 5)
        for k in range(len(at)):
            for q in (k, k - 1):                             # none in a tunnel, little under the snow shed
                c = self.cover[(at[k] - (q != k)) % n // PER_BLOCK]
                most[k] = min(most[k], {0: 5, 1: 0, 2: 1}[int(c)])
        most[[0, 1, 2, 3, -1, -2, -3, -4]] = 0               # the grid is swept
        both = np.minimum(np.maximum(want[0], want[1]), most)
        out = []
        for w in want:
            w = np.where(both >= 4, both, np.minimum(w, most))
            for _ in range(5):                               # deep snow thins out on both halves alike
                w = np.maximum(w, np.where(both >= 4, both, 0))
                near = np.maximum(np.roll(both * (both >= 4), 1), np.roll(both * (both >= 4), -1)) - 1
                both = np.minimum(np.maximum(both, np.where(near >= 4, near, 0)), most)
                w = np.minimum(np.maximum(w, near), most)
            for _ in range(6):                               # a step at a time, the less winning
                w = np.minimum(w, np.minimum(np.roll(w, 1), np.roll(w, -1)) + 1)
            out.append(w.astype(int))
        return out


# ---------------------------------------------------------------------------
# The land: seven quads out from the wall line on each side
# ---------------------------------------------------------------------------

NODES = 8
KINDS = ("cliff", "grey", "slope", "bank", "ledge", "meadow", "lake", "village", "verge")
LAKE, VILLAGE, VERGE = 6, 7, 8


class Lake:
    """Still water: a level, and an outline of its own round a middle."""

    def __init__(self, at, turn, spec, seed):
        self.at, self.turn, self.level, self.size, self.seed = at, turn, float(spec["level"]), spec["size"], seed

    def radius(self, angle):
        """From the middle to the shore that way."""
        a, b = self.size
        c, s = np.cos(angle - self.turn), np.sin(angle - self.turn)
        oval = 1 / np.sqrt((c / a) ** 2 + (s / b) ** 2)
        round_ = np.stack([np.cos(angle), np.sin(angle), np.zeros_like(angle)], -1)
        return oval * (1 + .16 * noise(round_, .62, self.seed) + .07 * noise(round_, .27, self.seed + 1))

    def outside(self, x, z):
        """How far a place is from the shore: over 0 on land."""
        dx, dz = x - self.at[0], z - self.at[1]
        return np.hypot(dx, dz) - self.radius(np.arctan2(dz, dx))

    def ice(self, angle):
        """How far out from the shore the ice reaches that way."""
        lo, hi = Tuning.ice_reach
        deep = (lo + hi) / 2 + (hi - lo) * .5 * noise(np.stack([np.cos(angle), np.sin(angle), np.zeros_like(angle)], -1), .35, self.seed + 7)
        return np.minimum(deep, self.radius(angle) * .55)

    def brink(self, x, z):
        """How far a place is past the ice's edge, less what gives way: over 0 is open water."""
        dx, dz = x - self.at[0], z - self.at[1]
        return -self.outside(x, z) - self.ice(np.arctan2(dz, dx)) + Tuning.lake_brink

    def bed(self, x, y, z):
        """The land's height made a basin round the water, the same whichever leg's land it is."""
        a, b = Tuning.shore_rise
        off = self.outside(x, z)
        out, into = np.maximum(off, 0), np.maximum(-off, 0)
        most = self.level + out * a + out * out * b - np.minimum(into * .3, Tuning.lake_deep)
        least = np.where(off > 0, self.level + np.minimum(out * .06, 1.2), -1e3)
        return np.where(off < 45, np.maximum(np.minimum(y, most), least), np.minimum(y, most))


class Land:
    def __init__(self, road, seed):
        self.road, self.seed = road, seed
        self.lakes = []
        for i, k in enumerate(road.spec.get("lakes", [])):
            q = road.slice_of(k["beside"])
            at = road.pos[q] + road.flat[q] * k["away"] * {"left": -1, "right": 1}[k["side"]]
            self.lakes.append(Lake(at[[0, 2]], math.atan2(road.fwd[q][2], road.fwd[q][0]), k, seed + 900 + 10 * i))
        n = road.n
        self.kind = [np.zeros(n, int), np.zeros(n, int)]
        self.low = np.zeros(n, bool)
        self.own_reach, self.rise = np.zeros((2, n)), np.zeros((2, n))
        for st in road.spec["stretches"]:
            a, b = road.slice_of(st["from"]), road.slice_of(st["to"])
            if a == b:
                raise SystemExit(f"a stretch of no length (its ends go to the nearest point of the path): {st}")
            idx = np.arange(a, b if b > a else b + n) % n
            for side, name in enumerate(("left", "right")):    # a later one goes over an earlier one, a side at a time
                if name in st:
                    self.kind[side][idx] = KINDS.index(st[name])
            if "low" in st or "left" in st and "right" in st:
                self.low[idx] = st.get("low", False)
            for what, into in (("reach", self.own_reach), ("rise", self.rise)):
                for side, metres in st.get(what, {}).items():
                    into[("left", "right").index(side)][idx] = metres
        self.rise = [blur(x, 8) for x in self.rise]
        self.raised = [np.zeros(n), np.zeros(n)]
        self.room()
        self.shape()

    def room(self):
        """How far each side can run out before it is nearer another piece of road, and that road's height."""
        rd = self.road
        n = rd.n
        P, F = rd.pos[:, [0, 2]], rd.flat[:, [0, 2]]
        self.reach, self.other = [], []
        for side, sign in ((0, -1), (1, 1)):
            want = np.where(self.kind[side] == KINDS.index("ledge"), Tuning.reach_ledge, Tuning.reach)
            want = np.where(self.own_reach[side] > 0, self.own_reach[side], want)
            want = blur(want, 6)
            reach, other = want.copy(), rd.pos[:, 1].copy()
            shared = np.zeros(n)
            for i in range(n):
                d = np.arange(4.0, want[i] + 4, 2.0)
                q = P[i] + sign * F[i] * (rd.wall[i] + d)[:, None]
                away = np.linalg.norm(q[:, None] - P[None], axis=2)
                j = away.argmin(1)
                over = away[np.arange(len(d)), j] < (rd.wall[i] + d) * 0.985 - 0.4
                if over.any():
                    k = over.argmax()
                    reach[i] = max(5.0, d[k] - 1.0)
                    other[i] = max(rd.pos[i, 1], rd.pos[j[k], 1])
                    shared[i] = 1
            # The ridge's line may not jump from slice to slice.
            most = np.where(self.own_reach[side] > 0, 7.0, 2.2)
            low = np.minimum.reduce([np.roll(reach, k) + most * abs(k) for k in range(-12, 13)])
            reach = np.minimum(low, np.maximum(blur(low, 1.5), 5))
            self.reach.append(reach)
            self.other.append(blur(np.maximum.reduce([np.roll(other, k) for k in (-2, -1, 0, 1, 2)]), 2) )
            self.__dict__.setdefault("shared", []).append(blur(shared, 2))

    def shape(self):
        """Every node's place: lat (from the road's middle, outwards) and height over the road's edge."""
        rd, T = self.road, Tuning
        n = rd.n
        arc = np.arange(n) * rd.step
        self.nodes = np.zeros((2, n, NODES, 3))
        self.profile = np.zeros((2, n, NODES, 2))
        for side, sign in ((0, -1), (1, 1)):
            E = self.reach[side]
            y = rd.pos[:, 1]
            along = np.stack([arc, np.zeros(n) + 900 * side, np.zeros(n)], 1)
            big, small = noise(along, 95, self.seed + side), noise(along, 31, self.seed + 7 + side)
            free = 1 - self.shared[side]
            R = np.maximum(self.other[side] - y, 0) + T.crest + free * (T.crest_free - T.crest)
            R = R + 3.5 * big + 1.5 * small + self.raised[side]
            R = np.maximum(R, 4.5)
            H = np.clip(R * 0.62 + 3 * small, 4.5, T.cliff_tall) * np.clip(E / 14, 0.55, 1)
            H = np.minimum(H, R - 0.8)
            zero = np.zeros(n)
            e = np.maximum(E - 6, 1)
            deep = T.drop_deep[0] + T.drop_deep[1] * big
            # Each kind: its nodes 2 to 4 past the strip's edge, 5 to 7 as shares of the way from there to the ridge, and the heights of 1 to 7.
            # What a car drives on is level and ends at something seen to stand up: a slow rise there would be a ramp (native_ground.cpp).
            one = lambda *x: np.stack([np.broadcast_to(k, n) for k in x], 1).astype(float)
            rock = one(.05, .36 * H, .74 * H, H, H + .28 * (R - H) + .4, H + .72 * (R - H), R)
            table = [
                (one(.7, 1.7 + .5 * big, 3.7), (.22, .58, 1), rock),
                (one(.7, 1.7 + .5 * big, 3.7), (.22, .58, 1), rock),
                (one(.9, 4.5, 10), (.30, .62, 1), one(.05, 1.5, .24 * R + 1.2, .50 * R + .4, .72 * R, .90 * R, R)),
                (one(1.0, 3.4, 8), (.33, .66, 1), one(.05, 1.6, 3.5 + .7 * small, 3.9 + .05 * R, .5 * R, .82 * R, R)),
                (one(.9, 4.6, 10.5), (.30, .64, 1), one(.10, .45, -.42 * deep, -.86 * deep, -deep, -.30 * deep, R + 3)),
                (one(1.0, 7, 14), (.30, .62, 1), one(.15, 1.5, 2.0 + .3 * small, 2.8 + .5 * small, .42 * R, .78 * R, R)),
                (one(.9, 8, np.maximum(.2 * E - 3, 12)), (.25, .57, 1), one(-.05, .5, -1.8, -2.2 + .2 * small, .15 * R - 1, .55 * R, R)),
                (one(1.0, 6, 12), (.28, .62, 1), one(.15, 1.6, 2.2, 3.0, .42 * R, .78 * R, R)),
                (one(1.0, 7, 13), (.22, .58, 1), one(.20, 1.6, 2.3, 2.9 + .4 * small, .36 * R + 1, .80 * R, R)),
            ]
            kind = self.kind[side].copy()
            kind = np.where((kind == 4) & (E < 78), 0, kind)       # no room for a drop
            kind = np.where((kind == 5) & (E < 52), 3, kind)
            kind = np.where((kind == VILLAGE) & (E < 52), 5, kind)
            kind = np.where((kind == VERGE) & (E < T.strip[VERGE] + 14), 2, kind)
            kind = np.where((kind == LAKE) & (E < 40), 3, kind)
            kind = np.where((kind == 2) & (E < 30), 3, kind)
            self.kind[side] = kind
            weight = np.stack([blur((kind == k).astype(float), 2.6) for k in range(len(KINDS))])
            weight /= weight.sum(0)
            # How wide the level strip is, its edge a line a car can slide along.
            covered = np.repeat(rd.cover > 0, PER_BLOCK)
            W = np.maximum(np.minimum(np.array(T.strip)[kind], .45 * E - 1), .3)
            town = np.maximum.reduce([np.roll(kind == VILLAGE, k) for k in range(-16, 17)])      # as wide at its last houses
            W = np.where(town, np.clip(.45 * E - 1, W, T.strip[VILLAGE]), W)
            W = np.where(covered | np.roll(covered, 1) | np.roll(covered, -1), T.strip_covered, W)
            hem = lambda w: np.minimum.reduce([np.roll(w, k) + T.drive_turn * abs(k) for k in range(-24, 25)])
            W = np.minimum(blur(hem(W), 1.5), hem(W) + .2)
            self.__dict__.setdefault("strip", [None, None])[side] = W
            d, h = np.zeros((n, NODES)), np.zeros((n, NODES))
            d[:, 1] = W
            for w, (near, far, high) in zip(weight, table):
                h += w[:, None] * np.concatenate([zero[:, None], high], 1)
                d[:, 2:5] += w[:, None] * (W[:, None] + near)
                rest = np.maximum(E - W - near[:, 2], 3)
                d[:, 5:] += w[:, None] * ((W + near[:, 2])[:, None] + rest[:, None] * np.array(far))
            h = h + (self.rise[side] * np.clip(free * 1.5, 0, 1))[:, None] * np.array([0, 0, 0, 0, .04, .22, .62, 1])[None]
            squeeze = np.minimum(1, (E - W) / (d[:, -1] - W))[:, None]          # a narrow side keeps its order
            d[:, 2:] = W[:, None] + (d[:, 2:] - W[:, None]) * squeeze
            d = np.maximum.accumulate(d, axis=1)
            lat = rd.wall[:, None] + d
            edge = rd.pos + sign * rd.right * rd.wall[:, None]
            p = edge[:, None] + sign * rd.flat[:, None] * d[..., None]
            p[..., 1] = edge[:, None, 1] + h
            # The rock's own shape, from the world, so it is never a straight wall.
            steep = np.clip(weight[0] + weight[1] + weight[4], 0, 1)[:, None]
            depth = np.array([0, 0, .5, 1.25, 1.1, 1.6, 1.6, 0])[None] * (0.35 + 0.65 * steep)
            depth = depth * np.clip(E / 22, .3, 1)[:, None]
            out = noise(p, 9.0, self.seed + 40) * .75 + noise(p, 21.0, self.seed + 41) * .9
            p += sign * rd.flat[:, None] * (np.maximum(out, -1.0) * depth)[..., None]
            rough = np.array([0, .04, .25, .9, .9, 1.6, 2.0, 1.2])[None]
            rough = rough * (1 - .75 * weight[VERGE][:, None] * np.array([1, 1, 1, 1, .8, 0, 0, 0])[None])
            rough = rough * (1 - .92 * weight[VILLAGE][:, None] * np.array([1, 1, 1, 1, 1, .3, 0, 0])[None])
            p[..., 1] += noise(p, 17.0, self.seed + 42) * rough * np.clip(E / 22, .3, 1)[:, None]
            for lake in self.lakes:                 # not the road's own edge
                p[:, 1:, 1] = lake.bed(p[:, 1:, 0], p[:, 1:, 1], p[:, 1:, 2])
            self.into_lakes(side, sign, edge, p, W)
            # Nothing hangs into the road's space.
            now = sign * ((p - edge[:, None]) * rd.flat[:, None]).sum(-1)
            least = np.where(self.driven[side][:, None] > 1, 0, W[:, None]) + np.array([-99, -99, .45, .7, 1, 2, 2, 2])[None]
            p += sign * rd.flat[:, None] * np.maximum(0, least - now)[..., None]
            self.nodes[side] = p
            self.profile[side] = np.stack([sign * ((p - rd.pos[:, None]) * rd.flat[:, None]).sum(-1), p[..., 1] - y[:, None]], -1)
            self.__dict__.setdefault("weight", [None, None])[side] = weight
            edge_at = np.take_along_axis(self.profile[side][..., 0], self.driven[side][:, None], 1)[:, 0] - rd.wall
            self.__dict__.setdefault("edge", [None, None])[side] = np.where(np.repeat(rd.cover == 1, PER_BLOCK), 0, edge_at)
            self.limit[side] = np.minimum.reduce([np.roll(edge_at, k) for k in (-1, 0, 1)])

    def into_lakes(self, side, sign, edge, p, W):
        """Where a side looks onto open water, its nodes are laid for a car: the shore, the ice's brink, and the bed below it;
        beside that the ground's edge comes back to the strip's.  self.driven: the node each slice's driven ground ends at."""
        T, rd = Tuning, self.road
        n = rd.n
        if side == 0:
            self.driven = np.ones((2, n), int)
            self.limit = np.zeros((2, n))

        def put(s, node, at, high):
            p[s, node] = (edge[s] + sign * rd.flat[s] * at) * [1, 0, 1] + UP * high

        for lake in self.lakes:
            d = np.arange(0, T.lake_most, .25)
            outs = np.full(n, np.nan)
            near = [s for s in range(n) if np.hypot(*(rd.pos[s][[0, 2]] - lake.at)) < max(lake.size) * 1.3 + T.lake_most + 60]
            ray = lambda s: [edge[s][a] + sign * rd.flat[s][a] * d for a in (0, 2)]
            for s in near:
                x, z = ray(s)
                off, open_ = lake.outside(x, z), lake.brink(x, z)
                wet = open_ > 0
                if not wet.any() or off[0] < 2:
                    continue
                k = int(wet.argmax())
                if d[k] + T.lake_drop[0] + 5 > d[-1] or open_[k:k + int((T.lake_drop[0] + 5) * 4)].min() <= 0:      # only just touched
                    continue
                outs[s] = d[k]
                shore, ground = float(d[(off <= 0).argmax()]), lake.level + T.lake_shelf
                far = max(float(sign * ((p[s, 6] - edge[s]) @ rd.flat[s])), d[k] + T.lake_drop[0] + T.lake_drive)
                keep, bed = p[s, 6, 1], lake.level - T.lake_drop[1]
                for node, at, high in ((1, shore / 3, edge[s, 1] + (ground - edge[s, 1]) / 3), (2, shore * 2 / 3, edge[s, 1] + (ground - edge[s, 1]) * 2 / 3),
                                       (3, shore, ground), (4, d[k], ground), (5, d[k] + T.lake_drop[0], bed),
                                       (6, far, bed)):
                    put(s, node, at, high)
                if lake.outside(p[s, 7, 0], p[s, 7, 2]) < 1:       # two sides' ridge in the middle of the water
                    p[s, 7, 1] = bed
                elif lake.outside(p[s, 6, 0], p[s, 6, 2]) > 0:      # the far shore
                    p[s, 6, 1] = max(keep, lake.level + .3)
                self.driven[side][s] = 6
            open_at = np.nonzero(~np.isnan(outs))[0]
            for s in near if len(open_at) else ():
                if not np.isnan(outs[s]):
                    continue
                away = np.abs((open_at - s + n // 2) % n - n // 2)
                k = away.argmin()
                B = outs[open_at[k]] - T.lake_turn * away[k]
                off = lake.outside(*ray(s))
                if (off < 1.5).any():
                    B = min(B, float(d[(off < 1.5).argmax()]) - .5)
                if B < W[s] + 1.0:
                    continue
                a, b = T.shore_rise
                out = max(float(np.interp(B, d, off)), 0)
                low = max(lake.level + T.lake_shelf, min(lake.level + out * a + out * out * b, edge[s, 1]))
                for node in range(1, 5):
                    put(s, node, B * node / 4, edge[s, 1] + (low - edge[s, 1]) * node / 4)
                put(s, 5, B + 1.0, low + 1.3)
                if (off < 0).any():                             # water past it: the land goes under it
                    put(s, 6, float(d[(off < 0).argmax()]) + 6, lake.level - T.lake_drop[1])
                self.driven[side][s] = 4

    def ground(self, side, s, d):
        """The land's point d past the wall line on a side, at slice s (whole)."""
        p = self.nodes[side][s]
        lat = self.profile[side][s][:, 0] - self.road.wall[s]
        k = int(np.clip(np.searchsorted(lat, d) - 1, 0, NODES - 2))
        t = np.clip((d - lat[k]) / max(lat[k + 1] - lat[k], .01), 0, 1)
        return p[k] + (p[k + 1] - p[k]) * t


# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------

class Pictures:
    """The base track's container kept as it is, and the port's own after it."""

    def __init__(self, base):
        folder = TRACKS_DIR / f"trk{base:03d}"
        self.data, recs = read_fsh((folder / f"tr{base:02x}0.qfs").read_bytes())
        self.entries = []
        for name, code, w, h, off in recs:
            if code != 0x7E:
                raise SystemExit(f"picture {name}: format {code:#x}, expected 1555")
            self.entries.append((str(name), w, h, bytes(self.data[off + 16:off + 16 + 2 * w * h])))
        self.own = {}

    def add(self, name, make, side, small):
        """A picture of the port's own: what makes it at a size, its size in the texture pack and in the game's file."""
        raw = bt.rgba_to_argb1555_bytes(make(max(small * 4, 256)).resize((small, small), Image.Resampling.LANCZOS))
        self.own[len(self.entries)] = (raw, make, side, small)
        self.entries.append((name, small, small, raw))
        return len(self.entries) - 1

    def borrow(self, track, i):
        """A picture of another of the game's tracks, texel for texel: the 3D models know it by its hash."""
        entry = Pictures(track).entries[i]
        self.entries.append(entry)
        return len(self.entries) - 1

    def rgba(self, i):
        _, w, h, raw = self.entries[i]
        a = np.frombuffer(raw, "<u2").reshape(h, w)
        return np.dstack([((a >> 10) & 31) * 255 // 31, ((a >> 5) & 31) * 255 // 31, (a & 31) * 255 // 31, (a >> 15) * 255]).astype(np.uint8)

    def container(self):
        at = (16 + 8 * len(self.entries) + 15) & ~15
        head, body = b"", b""
        for name, w, h, raw in self.entries:
            head += name[:4].ljust(4).encode("latin-1") + struct.pack("<I", at + len(body))
            body += struct.pack("<B3sHHHH4s", 0x7E, b"\0\0\0", w, h, 0, 0, b"\0\0\0\0") + raw
        out = b"SHPI" + struct.pack("<II", at + len(body), len(self.entries)) + b"GIMX" + head
        return bt.encode_refpack(out.ljust(at, b"\0") + body)


def lodge_sizes():
    """Each house's width, height and depth, from its mesh's own heading and corners."""
    out = {}
    for name in art.LODGES:
        text = (MODELS.parent / f"{name}.mesh").read_text(encoding="utf-8")
        wide, high = (float(x) for x in re.search(r"W=([\d.]+) m, H=([\d.]+) m", text).groups())
        z = [float(x.split()[3]) for x in text.splitlines() if x.startswith("v ")]
        out[name] = wide, high, (max(z) - min(z)) * wide / 2
    return out


class Blocks:
    """The track's texture blocks: a picture, its corners' u and v, and its flag."""

    def __init__(self, pictures):
        self.pictures, self.at, self.rows = pictures, {}, []

    def __call__(self, picture, uv, flag=0):
        uv = tuple(round(float(x) * 128) / 128 for x in uv)
        key = (picture, uv, flag)
        if key not in self.at:
            if len(self.rows) >= bt.MAX_TEXBLOCKS:
                raise SystemExit(f"too many texture blocks: {self.most_used()}")
            _, w, h, _ = self.pictures.entries[picture]
            self.at[key] = len(self.rows)
            self.rows.append(struct.pack("<HH4s8f5BH", w, h, b"\0" * 4, *uv, flag, 0, 0, 0, 0, picture))
        return self.at[key]

    def most_used(self):
        names = {}
        for key in self.at:
            if isinstance(key, tuple):
                name = self.pictures.entries[key[0]][0]
                names[name] = names.get(name, 0) + 1
        return sorted(names.items(), key=lambda x: -x[1])[:12]

    def raw(self, data):
        if data not in self.at:
            self.at[data] = len(self.rows)
            self.rows.append(data)
        return self.at[data]


# ---------------------------------------------------------------------------
# The scenery that stands on the land
# ---------------------------------------------------------------------------

class Thing:
    """An object of the world: corners, their light, and its quads (corner numbers, texture block, both faces)."""

    solid = 0                    # 1 a car bounces off it (a tree is knocked down), 2 a sign, knocked down

    def __init__(self, at):
        self.at, self.v, self.c, self.q = np.asarray(at, float), [], [], []

    def quad(self, pts, block, light=1.0, both=False):
        k = len(self.v)
        self.v += [np.asarray(p, float) for p in pts]
        light = np.broadcast_to(light, 4)
        self.c += [SHADE + (SUNLIT - SHADE) * float(t) for t in light]
        self.q.append((k, k + 1, k + 2, k + 3, block, both))

    def box(self, centre, r, f, w, h, l, block, light=1.0, top=None):
        c = np.asarray(centre, float)
        p = lambda a, b, y: c + r * (a * w / 2) + f * (b * l / 2) + UP * y
        for (a0, b0), (a1, b1), k in (((-1, -1), (1, -1), .55), ((1, -1), (1, 1), .8), ((1, 1), (-1, 1), 1), ((-1, 1), (-1, -1), .7)):
            self.quad([p(a0, b0, h), p(a1, b1, h), p(a1, b1, 0), p(a0, b0, 0)], block, light * k, True)
        self.quad([p(-1, 1, h), p(1, 1, h), p(1, -1, h), p(-1, -1, h)], top if top is not None else block, light, True)
        self.quad([p(-1, -1, 0), p(1, -1, 0), p(1, 1, 0), p(-1, 1, 0)], block, light * .3, True)


WHOLE = (0, 0, 1, 0, 1, 1, 0, 1)
FLIP = (1, 0, 0, 0, 0, 1, 1, 1)


def tree(at, picture, high, wide, turn, blocks, light):
    """The game's own tree: three half cards from the trunk."""
    # Eight corners, the trunk's two shared: what the port knows a tree by, to be knocked down (native_objects.cpp).
    t = Thing(at)
    c, top = np.asarray(at, float), UP * high
    t.v = [c + top, c]
    for k, uv in enumerate((WHOLE, FLIP, WHOLE)):
        a = turn + k * 2 * math.pi / 3
        o = c + wide * np.array([math.cos(a), 0, math.sin(a)])
        q = len(t.v)
        t.v += [o + top, o]
        t.q.append((q, 0, 1, q + 1, blocks(picture, uv, 4), True) if uv is WHOLE else (0, q, q + 1, 1, blocks(picture, uv, 4), True))
    t.c = [SHADE + (SUNLIT - SHADE) * float(light)] * len(t.v)
    return t


ICO_V = None


def boulder(at, size, seed, blocks, light, rock):
    """A rock: a ball of 80 faces knocked about, snow lying on whatever faces up."""
    global ICO_V
    if ICO_V is None:
        g = (1 + 5 ** .5) / 2
        v = [(-1, g, 0), (1, g, 0), (-1, -g, 0), (1, -g, 0), (0, -1, g), (0, 1, g), (0, -1, -g), (0, 1, -g), (g, 0, -1), (g, 0, 1), (-g, 0, -1), (-g, 0, 1)]
        f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
             (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
        v = [np.array(p) / np.linalg.norm(p) for p in v]
        mid, out = {}, []
        def m(a, b):
            k = (min(a, b), max(a, b))
            if k not in mid:
                mid[k] = len(v)
                v.append(unit(v[a] + v[b]))
            return mid[k]
        for a, b, c in f:
            x, y, z = m(a, b), m(b, c), m(c, a)
            out += [(a, x, z), (b, y, x), (c, z, y), (x, y, z)]
        ICO_V = np.array(v), out
    v, faces = ICO_V
    rng = np.random.default_rng(seed)
    stretch = np.array([rng.uniform(.8, 1.35), rng.uniform(.6, .95), rng.uniform(.8, 1.25)])
    bump = noise(v * 1.7 + seed, 1.0, seed) * .30 + noise(v * 3.9 + seed, 1.0, seed + 1) * .12
    p = v * (1 + bump)[:, None] * stretch * size
    turn = rng.uniform(0, 6.28)
    c, s = math.cos(turn), math.sin(turn)
    p = np.stack([p[:, 0] * c - p[:, 2] * s, p[:, 1], p[:, 0] * s + p[:, 2] * c], 1)
    n = unit(p)
    t = Thing(at)
    t.v = [np.asarray(at) + q for q in p]
    t.c = [SHADE + (SUNLIT - SHADE) * light * float(np.clip(q @ SUN * .75 + .35, 0, 1)) for q in n]
    for a, b, d in faces:
        up = unit(np.cross(p[b] - p[a], p[d] - p[a]))
        up = up if up @ (p[a] + p[b] + p[d]) > 0 else -up
        if p[[a, b, d], 1].max() < -.45 * size:
            continue                                         # in the ground
        u, w = (a + b) % 4 / 4, (b + d) % 4 / 4
        uv = (0, 1, .5, 0, 1, 1, 1, 1) if up[1] > .62 else (u, w + .25, u + .125, w, u + .25, w + .25, u + .25, w + .25)
        pic = SNOW if up[1] > .62 else rock
        t.q.append((a, b, d, d, blocks(pic, uv), True))
    return t


# ---------------------------------------------------------------------------
# The track, put together
# ---------------------------------------------------------------------------

class Canyon:
    def __init__(self, spec):
        self.spec = spec
        self.road = Road(spec)
        self.land = Land(self.road, spec["seed"])
        self.pictures = Pictures(bt.resolve_base_slot(spec["base"]))
        self.own = {}
        for i, (name, (make, side, small)) in enumerate(art.all_pictures().items()):
            self.own[name] = self.pictures.add(f"R2{i:02d}", make, side, small)
        self.fence = self.pictures.borrow(*RANCH_FENCE) if spec.get("fences") else None
        self.count = spec["blocks"]

    def light(self):
        """The baked light of every node: its slope to the sun, and the canyon wall between it and the sun."""
        rd, land = self.road, self.land
        n = rd.n
        self.shade = np.zeros((2, n, NODES))
        toward = rd.flat @ np.array([SUN[0], 0, SUN[2]])       # over 0: the sun is on the right
        rise = SUN[1]
        def sheltered(point_lat, point_h):
            """How far below the line to the sun a point is, for the wall on the sun's side (-lat left)."""
            block = np.full(n, -9.0)
            for side, sign in ((0, -1), (1, 1)):
                facing = np.maximum(sign * toward, 1e-3)
                for k in range(3, NODES):
                    lat, h = sign * land.profile[side][:, k, 0], land.profile[side][:, k, 1]
                    gap = sign * (lat - point_lat)
                    over = h - point_h - gap * rise / facing
                    block = np.maximum(block, np.where((gap > .5) & (sign * toward > .06), over, -9))
            return np.clip(block / 5 + .5, 0, 1)
        self.road_sun = 1 - blur(sheltered(np.zeros(n), np.zeros(n)), 1.2) * .85
        for side, sign in ((0, -1), (1, 1)):
            p = land.nodes[side]
            du = np.roll(p, -1, 0) - np.roll(p, 1, 0)
            dv = np.concatenate([p[:, 1:2] - p[:, :1], p[:, 2:] - p[:, :-2], p[:, -1:] - p[:, -2:-1]], 1)
            nn = unit(np.cross(du, dv) * sign)
            nn = np.where(nn[..., 1:2] < -.6, -nn, nn)
            for k in range(NODES):
                open_ = 1 - sheltered(sign * land.profile[side][:, k, 0], land.profile[side][:, k, 1])
                self.shade[side][:, k] = np.clip(nn[:, k] @ SUN * 1.05 + .12, .08, 1) * (.18 + .82 * open_)
            self.shade[side] = np.clip(blur(self.shade[side], .7), 0, 1)
            self.shade[side][:, 0] = self.road_sun

    # -- the strip's quads ------------------------------------------------

    def side_picture(self, side, s, k, length):
        """The picture and corners' u, v (bottom near, bottom far, top far, top near) of quad k at slice s."""
        rd, land = self.road, self.land
        kind = KINDS[int(land.kind[side][s])]
        steep = self.steep[side][s]
        rise = land.nodes[side][s][k + 1][1] - land.nodes[side][s][k][1]
        if steep[k]:
            return self.own["rock_b" if self.cold[side][s] == 2 else "rock_a"], self.rock_uv(side, s, k, int(length))
        if kind == "slope" and k in (2, 3) and land.low[s] and self.brown[side][s] and rise > 0:
            return BANK_BROWN, (0, 1 - INSET, length, 1 - INSET, length, INSET, 0, INSET)
        m = 2.0 if k > 4 else 1.0
        if k == 0:
            wide = land.strip[side][s]
            m = 4.0 if wide > 21 else 2.0 if wide > 9 else 1.0
        return SNOW, (0, m, length, m, length, 0, 0, 0)

    def rock_uv(self, side, s, k, length):
        """Where quad k's corners are on a cliff's picture, which runs unbroken along and up it (near, far of its road side; far, near of its other)."""
        if length > 1:                               # further off than View Distance Full ever draws: a picture a quad
            return 0, 1, length / 2, 1, length / 2, 0, 0, 0
        e = (s + length) % self.road.n
        q = self.up_rock[side]
        v = np.array([q[s][k], q[e][k], q[e][k + 1], q[s][k + 1]])
        if self.land.nodes[side][s][k + 1][1] > self.land.nodes[side][s][k][1]:
            v = -v                                   # a picture's top is its 0
        v = v - math.floor(v.min())
        u = (s % 2) / 2
        z = u + length / 2
        return u, v[0], z, v[1], z, v[2], u, v[3]

    def faces(self):
        """What each side is made of, slice by slice: rock where it is steep, which rock, and the frozen falls over it."""
        rd, land, T = self.road, self.land, Tuning
        n = rd.n
        arc = np.stack([np.arange(n) * rd.step, np.zeros(n), np.zeros(n)], 1)
        self.brown = [noise(arc + np.array([0, 9000 * (k + 1), 0]), 60, 77) > .25 for k in (0, 1)]
        self.steep, self.up_rock, self.cold, self.fall, self.thick = [], [], [], [], []
        for side in (0, 1):
            p, q = land.nodes[side], land.profile[side]
            rise, run = np.diff(p[..., 1], axis=1), np.abs(np.diff(q[..., 0], axis=1))
            how = blur(np.clip(np.abs(rise) / np.maximum(run, .3), 0, 3), 2.2)
            tall = blur(np.abs(rise), 2.2)
            steep = (how > 1.05) & (tall > 1.7)
            steep[:, 0] = False
            steep[:, 4:] &= (land.rise[side] < 2)[:, None]       # the hill raised behind a lake is all snow
            for _ in range(2):                       # no rock or snow of a single slice
                around = np.roll(steep, 1, 0).astype(int) + np.roll(steep, -1, 0)
                steep = np.where(around == 2, True, np.where(around == 0, False, steep))
            self.steep.append(steep)
            up = np.concatenate([np.zeros((n, 1)), np.cumsum(np.hypot(rise, run), 1)], 1)
            self.up_rock.append(np.round(blur(up, 1.0) / art.ROCK_TILE * T.rock_steps) / T.rock_steps)
            # The cold grey rock, by pairs of slices: 2 all of it, 1 its ragged end over the other (3 the end where it starts).
            pair = land.kind[side].reshape(-1, 2)[:, 0] == KINDS.index("grey")
            before, after = np.roll(pair, 1), np.roll(pair, -1)
            self.cold.append(np.repeat(np.where(pair, 2, np.where(before, 1, np.where(after, 3, 0))), 2))
            # Falls: 2 the body, 3 the pair it starts with, 1 the pair it ends with.
            froze = noise(arc + np.array([0, 5000 * (side + 1), 0]), 46, 91) > .30
            rock = steep[:, 1] & steep[:, 2] & (rise[:, 1] > 0)
            ok = (froze & rock & np.roll(rock, -1) & np.roll(rock, 1)).reshape(-1, 2).all(1)
            ok &= ~np.repeat(self.road.cover > 0, PER_BLOCK // 2)
            fall, a = np.zeros(n, int), 0
            while a < len(ok):
                z = a
                while z < len(ok) and ok[z]:
                    z += 1
                if z - a >= T.ice_least:
                    fall[2 * a:2 * z] = 2
                    fall[2 * a:2 * a + 2], fall[2 * z - 2:2 * z] = 3, 1
                a = max(z, a + 1)
            self.fall.append(fall)
            there = (fall > 0) & (np.roll(fall, 1) > 0)
            grow = np.minimum.reduce([np.roll(there, k).astype(float) + abs(k) * 0 for k in (-2, -1, 0, 1, 2)])
            grow = blur(grow, 1.2)
            bulge = np.clip(.5 + .5 * noise(p, 7.5, 303), 0, 1)
            thick = grow[:, None] * (T.ice_thick[0] + T.ice_thick[1] * bulge)
            thick[:, 4:] *= .25
            self.thick.append(np.where((fall > 0)[:, None] | (np.roll(fall, 1) > 0)[:, None], thick, 0))

    def dress(self, b, add):
        """The ragged edges over a block's land: ice on rock, one rock on the other, snow at a cliff's foot, top and ends."""
        rd, land, T, own, blocks = self.road, self.land, Tuning, self.own, self.texblocks
        n = rd.n
        out, kept = bytearray(), {}
        if self.cover(b) == 1:
            return out
        for side, sign in ((0, -1), (1, 1)):
            P, steep, shade = land.nodes[side], self.steep[side], self.shade[side]

            def face(s, k):
                a = unit(np.cross(rd.fwd[s], P[s][k + 1] - P[s][k]))
                return a if a @ (UP * .3 - sign * rd.flat[s]) > 0 else -a

            def at(s, k, t, off, bright=1.0, slide=0.0):
                key = (side, s, k, round(t, 3), round(off, 3), bright, slide)
                if key not in kept:
                    out_of = face(s, k)              # at a corner two quads share, between their two ways out: no gap
                    if t <= 0 and steep[s][k - 1]:
                        out_of = unit(out_of + face(s, k - 1))
                    elif t >= 1 and k + 2 < NODES and steep[s][k + 1]:
                        out_of = unit(out_of + face(s, k + 1))
                    q = P[s][k] + (P[s][k + 1] - P[s][k]) * t + out_of * off + rd.fwd[s] * slide
                    kept[key] = add(q, min(1, (shade[s][k] * (1 - t) + shade[s][k + 1] * t) * bright))
                return kept[key]

            def quad(s, e, k, t0, t1, off, pic, uv, bright=1.0, slide=(0.0, 0.0)):
                """From t0 to t1 up quad k; off: how far out at (s, t0), (e, t0), (e, t1), (s, t1); uv in that order."""
                i = [at(s, k, t0, off[0], bright, slide[0]), at(e, k, t0, off[1], bright, slide[1]),
                     at(e, k, t1, off[2], bright, slide[1]), at(s, k, t1, off[3], bright, slide[0])]
                return polygon(i, blocks(own[pic], uv, 4), True)

            for r in range(PER_BLOCK):
                s = (b * PER_BLOCK + r) % n
                e, half = (s + 1) % n, (s % 2) / 2
                fall, cold = self.fall[side][s], self.cold[side][s]
                for k in range(1, NODES - 1):
                    if not steep[s][k]:
                        continue
                    up = P[s][k + 1][1] > P[s][k][1]
                    icy = fall > 0 and k <= 3 and up
                    ice = [self.thick[side][x][y] if icy else 0.0 for x, y in ((s, k), (e, k), (e, k + 1), (s, k + 1))]
                    uv = self.rock_uv(side, s, k, 1)
                    if cold in (1, 3):
                        out += quad(s, e, k, 0, 1, [T.lift * .6] * 4, "rock_b_end" if cold == 1 else "rock_b_start", uv)
                    if icy:
                        out += quad(s, e, k, 0, 1, [T.lift + x for x in ice], {1: "ice_end", 2: "ice", 3: "ice_start"}[fall], uv, 1.12)
                    long = float(np.linalg.norm(P[s][k + 1] - P[s][k]))
                    over = [T.lift * 1.7 + x for x in ice]
                    ends, starts = not steep[e][k], not steep[(s - 1) % n][k]
                    if ends != starts and not icy:           # the rock runs out into snow
                        u0, u1 = (1 - INSET, INSET) if ends else (INSET, 1 - INSET)
                        out += quad(s, e, k, -.04, 1.04, [T.lift * 1.3] * 4, "snow_side", (u0, 1, u1, 1, u1, 0, u0, 0),
                                    slide=(0.0, .5) if ends else (-.5, 0.0))
                    if up and (k == 1 or not steep[s][k - 1]):
                        t = min(.92, T.fringe_high / long)
                        out += quad(s, e, k, -.35 / long, t, [over[0] + .30, over[1] + .30, over[1], over[0]], "snow_fringe",
                                    (half, 1 - INSET, half + .5, 1 - INSET, half + .5, INSET, half, INSET))
                    if up and (k == NODES - 2 or not steep[s][k + 1]):
                        t = 1 - min(.8, T.cap_high / long)
                        out += quad(s, e, k, 1, t, [over[3], over[2], over[2], over[3]], "snow_fringe",
                                    (half, 1 - INSET, half + .5, 1 - INSET, half + .5, INSET, half, INSET))
                    if not up and not steep[s][k - 1]:
                        out += quad(s, e, k, 0, min(.8, T.cap_high / long), over, "snow_fringe",
                                    (half, 1 - INSET, half + .5, 1 - INSET, half + .5, INSET, half, INSET))
        return out

    def strips(self):
        """Every block's corners, light, quads at three levels, lanes and rails."""
        rd, land = self.road, self.land
        n = rd.n
        self.light()
        self.faces()
        T = Tuning
        blocks = self.texblocks = Blocks(self.pictures)
        self.parts = []
        for b in range(self.count):
            tunnel = self.cover(b) == 1
            cols, info = [], []
            for r in ROWS:
                s = (b * PER_BLOCK + r) % n
                p, right, flat, up = rd.pos[s], rd.right[s], rd.flat[s], rd.normal[s]
                sun = self.road_sun[s]
                if tunnel:
                    w, h = T.tunnel_half, T.tunnel_high
                    half = w - 4.0
                    inside = min(b * PER_BLOCK + r - self.run_of(b)[0], self.run_of(b)[1] - b * PER_BLOCK - r)
                    glow = .16 + .5 * math.exp(-max(inside, 0) / 3.0)
                    side = lambda sg: [(0, h + .25), (sg * w * .5, h + .1), (sg * (w + .7), h), (sg * (w + .7), 1.6), (sg * w, 0)]
                    pts = [(a, y) for a, y in side(-1)] + [(-half, 0), (0, 0), (half, 0)] + [(a, y) for a, y in side(1)[::-1]]
                    c = [p + right * a + up * y for a, y in pts]
                    lum = [glow * .8, glow * .9, glow, glow, glow] + [glow] * 3 + [glow, glow, glow, glow * .9, glow * .8]
                else:
                    c = list(land.nodes[0][s][::-1]) + [p - right * rd.half[s], p, p + right * rd.half[s]] + list(land.nodes[1][s])
                    lum = list(self.shade[0][s][::-1]) + [sun] * 3 + list(self.shade[1][s])
                    if self.cover(b) == 2:                   # under the gallery's roof
                        dim = .2
                        for k in range(NODES - 2, len(c) - NODES + 2):
                            lum[k] = min(lum[k], dim)
                cols.append(c)
                info.append(lum)
            width = len(cols[0])
            v = np.array(cols).reshape(-1, 3)
            colour = SHADE + (SUNLIT - SHADE) * np.array(info).reshape(-1)[:, None]
            levels, meta = [], []
            for pairs in ([(0, 4), (4, 8)], [(0, 2), (2, 4), (4, 6), (6, 8)], [(r, r + 1) for r in range(8)]):
                data = bytearray()
                for r0, r1 in pairs:
                    s = (b * PER_BLOCK + r0) % n
                    a, z = ROW_AT[r0] * width, ROW_AT[r1] * width
                    for c in range(width - 1):
                        pic, uv, surf = self.quad_picture(b, s, c, width, tunnel, r1 - r0)
                        # corners: far left, far right, near right, near left; uv given near left, far left, far right, near right
                        nl, fl, fr, nr = (uv[2 * k:2 * k + 2] for k in range(4))
                        t = blocks(pic, (*fl, *fr, *nr, *nl))
                        data += polygon((z + c, z + c + 1, a + c + 1, a + c), t)
                        if r1 - r0 == 1:
                            meta.append((s, c, surf, z + c, z + c + 1, a + c + 1))
                levels.append(bytes(data))
            extra_v, extra_c, lanes, rails = [], [], bytearray(), bytearray()
            def add(p, light):
                extra_v.append(p)
                extra_c.append(SHADE + (SUNLIT - SHADE) * light)
                return len(v) + len(extra_v) - 1
            for r in range(PER_BLOCK):                       # the lines
                s, e = (b * PER_BLOCK + r) % n, (b * PER_BLOCK + r + 1) % n
                half0, half1 = (T.tunnel_half - 4.0,) * 2 if tunnel else (rd.half[s], rd.half[e])
                g = float(np.mean(info[ROW_AT[r]][width // 2 - 1:width // 2 + 2]))
                deep = [max(rd.snow[k][s // 2], rd.snow[k][(s // 2 + 1) % (n // 2)]) for k in (0, 1)]
                for a0, a1, tb, under in ((-half0, -half1, LANE_EDGE, deep[0] > 0), (half0 - .5, half1 - .5, LANE_EDGE, deep[1] > 0),
                                          (-.25, -.25, LANE_MIDDLE, max(deep) > 3)):
                    if under:                                # under the snow
                        continue
                    i = [add(q, g) for q in (rd.pos[s] + rd.right[s] * a0, rd.pos[s] + rd.right[s] * (a0 + .5),
                                             rd.pos[e] + rd.right[e] * a1, rd.pos[e] + rd.right[e] * (a1 + .5))]
                    lanes += polygon((i[2], i[3], i[1], i[0]), blocks.raw(tb))
                if tunnel or s == 0:
                    continue
                for side, sign in ((0, -1), (1, 1)):         # a rail over each drop
                    if land.weight[side][4][s] < .3 or land.weight[side][4][e] < .3:
                        continue
                    if self.cover(b) == 2:
                        continue
                    q = [rd.pos[x] + sign * rd.right[x] * (rd.wall[x] + .25) for x in (s, e)]
                    rails += self.rail(*q, add)
                for q in self.edge_fences(s):
                    rails += self.rail(*q, add, self.fence, T.fence_high)
            edges = self.dress(b, add)
            if extra_v:
                v = np.vstack([v, np.array(extra_v)])
                colour = np.vstack([colour, np.array(extra_c)])
            self.parts.append(dict(v=v, c=colour, levels=levels, meta=meta, lanes=bytes(lanes), rails=bytes(rails), edges=bytes(edges),
                                   width=width, main=9 * width))

    def rail(self, a, z, add, picture=RAIL, high=Tuning.rail_high):
        """A guard rail or a fence from a to z, two places on the ground."""
        deep = Tuning.rail_deep
        i = [add(a + UP * high, .9), add(z + UP * high, .9), add(z - UP * deep, .6), add(a - UP * deep, .6)]
        return polygon(i, self.texblocks(picture, WHOLE, 4), True)

    def edge_fences(self, s):
        """The spec's "fences" from slice s to the next: along the edge of the ground a car can drive on (quad_picture's
        SCENERY starts there), where the land past it looks as if it could be driven on too.  Pairs of places on the ground."""
        land, n = self.land, self.road.n
        out = []
        for spec in self.spec.get("fences", ()):
            first, last = spec["slices"]
            if not first <= s < last:
                continue
            side = ("left", "right").index(spec["side"])
            driven, nodes = land.driven[side], land.nodes[side]

            def foot(x, k):                          # on the ground's own mesh: between two of its corners in a slice
                x %= n
                back = nodes[x][k - 1] - nodes[x][k]
                return nodes[x][k] + back * min(1.0, Tuning.fence_before / np.hypot(back[0], back[2]))

            k = min(driven[s], driven[(s + 1) % n])
            if s > first:                            # the edge steps in or out at a slice: along the slice
                was = min(driven[(s - 1) % n], driven[s])
                if was != k:
                    out.append((foot(s, was), foot(s, k)))
            a, z = foot(s, k), foot(s + 1, k)
            parts = max(1, round(float(np.linalg.norm(z - a)) / self.road.step))
            out += [(a + (z - a) * i / parts, a + (z - a) * (i + 1) / parts) for i in range(parts)]
        return out

    def cover(self, b):
        return self.road.cover[b % self.count]

    def run_of(self, b):
        """The first and last slice line of the covered run block b is in."""
        a = z = b
        while self.cover(a - 1) == self.cover(b):
            a -= 1
        while self.cover(z + 1) == self.cover(b):
            z += 1
        return a * PER_BLOCK, (z + 1) * PER_BLOCK

    def quad_picture(self, b, s, c, width, tunnel, length):
        """Picture, u v (near left, far left, far right, near right) and surface of the strip's quad c."""
        L = float(length)
        if tunnel:
            if 4 <= c <= 7:
                return self.road_picture(s, c - 4, L, True)
            table = {0: TUNNEL_CEIL, 1: TUNNEL_WALL, 2: TUNNEL_WALL, 3: CONCRETE, 8: CONCRETE, 9: TUNNEL_WALL, 10: TUNNEL_WALL, 11: TUNNEL_CEIL}
            pic = table[c]
            if pic == CONCRETE:
                return (pic, (0, 0, L, 0, L, 1, 0, 1) if c == 3 else (0, 1, L, 1, L, 0, 0, 0), SCENERY)
            out = c < 6                               # the ceiling's pictures: u across, from the middle out
            return pic, ((0, 0, 0, L, 1, L, 1, 0) if out else (1, 0, 1, L, 0, L, 0, 0)), SCENERY
        left = NODES - 1
        if left <= c < left + 4:                      # shoulder, road, road, shoulder
            return self.road_picture(s, c - left, L, False)
        side = 0 if c < left else 1
        k = left - 1 - c if side == 0 else c - left - 4
        pic, (bnu, bnv, bfu, bfv, tfu, tfv, tnu, tnv) = self.side_picture(side, s, k, L)
        # The game's walls are the edges of what is not SCENERY: one line, at the driven ground's end.
        surf = SNOW_GROUND if k < min(self.land.driven[side][s], self.land.driven[side][(s + 1) % self.road.n]) else SCENERY
        if side == 0:                                 # the top (outside) is on the left
            return pic, (tnu, tnv, tfu, tfv, bfu, bfv, bnu, bnv), surf
        return pic, (bnu, bnv, bfu, bfv, tfu, tfv, tnu, tnv), surf

    def road_picture(self, s, k, L, tunnel):
        """Shoulder, road, road, shoulder (k): the picture of the snow on it from this pair of slices to the next."""
        if s == 0:
            pic = (START_EDGE, START_ROAD, START_ROAD, START_EDGE)[k]
            return pic, ((0, 0, 0, L, 1, L, 1, 0) if k < 3 else (1, 0, 1, L, 0, L, 0, 0)), SURFACE[pic]
        snow = self.road.snow[0 if k < 2 else 1]
        a, b = snow[s // 2], snow[(s // 2 + 1) % len(snow)]
        near = 1 - (s % 2) / 2                        # a picture's bottom is its near end
        far = near - L / 2
        lift = max(0, math.ceil(-far))
        near, far = near + lift, far + lift
        o, i = INSET, 1 - INSET                       # its outer and inner edge
        uv = (o, near, o, far, i, far, i, near) if k < 2 else (i, near, i, far, o, far, o, near)
        if k in (1, 2):
            return self.own[f"road_{a}{b}"], uv, SNOW_GROUND if max(a, b) >= 4 else 1
        a, b = min(a, 1), min(b, 1)
        name = "shoulder_bare" if tunnel else f"shoulder_{a}" if a == b else f"shoulder_{a}{b}"
        return self.own[name], uv, 1 if tunnel else SNOW_GROUND if a and b else SHOULDER_GROUND

    # -- scenery ----------------------------------------------------------

    def scenery(self):
        rd, land, T, blocks = self.road, self.land, Tuning, self.texblocks
        n = rd.n
        rng = np.random.default_rng(self.spec["seed"])
        self.things = [[] for _ in range(self.count)]
        put = lambda s, t: self.things[(s % n) // PER_BLOCK].append(t)
        lum = lambda side, s, d: float(self.shade[side][s][int(np.clip(np.searchsorted(land.profile[side][s][:, 0] - rd.wall[s], d), 0, NODES - 1))])
        clear = np.zeros(n, bool)
        for b in range(self.count):
            if self.cover(b):
                clear[max(0, b * 8 - 6):b * 8 + 14] = True
        self.boxes = []                              # what a car is stopped by as a box: middle, its two ways, half sizes, height
        spots = self.village(put)
        wet = lambda q, over=.5: any(k.outside(q[0], q[2]) < 2 or q[1] < k.level + over and k.outside(q[0], q[2]) < 30 for k in land.lakes)
        self.water(put)
        self.drive = land.limit
        # Trees, in clumps: the noise says where they like to grow.
        for b in range(self.count):
            if self.cover(b) == 1:
                continue
            want = rng.poisson(T.trees_block)
            run_out = [k for k in (0, 1) if land.kind[k][b * 8 + 4] == VERGE]
            want += 3 * len(run_out)
            tries = 0
            while want > 0 and tries < 40:
                tries += 1
                s, side = b * 8 + int(rng.integers(8)), int(rng.integers(2))
                if run_out and rng.random() < .6:
                    side = run_out[0]
                E = land.reach[side][s]
                kind = land.kind[side][s]
                first = {0: 7.0, 1: 7.0, 2: 9.0, 3: 6.0, 4: 40.0, 5: 12.0, LAKE: 9.0, VILLAGE: 34.0, VERGE: 9.0}[kind]
                if clear[s] and self.cover(b):
                    if side == 0:
                        continue
                if E < first + 3:
                    first = max(T.tree_clear, E * .6)
                    if E < T.tree_clear + 2:
                        continue
                if kind == LAKE and rng.random() < .6:       # the water is there to be seen
                    first = 60.0
                d = first + (min(E - 2, {4: 100, LAKE: 130}.get(kind, 52)) - first) * rng.random() ** 1.5
                if -1.8 < d - self.drive[side][s] < 1.8:        # none at the driven ground's edge, to catch a car sliding along it
                    d = self.drive[side][s] + 1.8 + rng.uniform(0, 2)
                at = land.ground(side, s, d)
                if noise(at[None], 34.0, 555)[0] < -.12 + .4 * rng.random() - .2:
                    continue
                a, z = land.ground(side, s, d - 1.5), land.ground(side, s, d + 1.5)
                if abs(z[1] - a[1]) > 3.6 or wet(at) or any(np.linalg.norm((at - q)[[0, 2]]) < far for q, far in spots):
                    continue
                high = rd.pos[s, 1] > T.high
                r = rng.random()
                if r < .07 and not high:
                    pic, h, w = BARE_TREE, rng.uniform(8, 11), 2.6
                elif high and r < .72 or not high and r < .16:
                    pic = PINES_HIGH[int(rng.integers(2))]
                    h = rng.uniform(15, 25)
                    w = h * .235
                else:
                    pic = PINES_LOW[int(rng.integers(2))]
                    h = rng.uniform(13, 23)
                    w = h * .235
                if E < 20:
                    h, w = h * .7, w * .7
                t = tree(at - UP * .6, pic, h, w, rng.uniform(0, 6.28), blocks, .35 + .65 * lum(side, s, d))
                t.solid = int(d < self.drive[side][s])
                put(s, t)
                want -= 1
        # Woods along the ridges, where nothing else stands against the sky.
        for side in (0, 1):
            along = np.stack([np.arange(n) * rd.step, np.full(n, 3000.0 * side), np.zeros(n)], 1)
            wood = noise(along, 130, 321) > -.18
            for b in range(self.count):
                if self.cover(b) == 1:
                    continue
                for r in range(0, 8, 2):
                    s, e = b * 8 + r, (b * 8 + r + 2) % n
                    if not (wood[s] and land.reach[side][s] > 24 and land.reach[side][e] > 24):
                        continue
                    a, z = land.nodes[side][s][6] * .35 + land.nodes[side][s][7] * .65, land.nodes[side][e][6] * .35 + land.nodes[side][e][7] * .65
                    if not 6 < np.linalg.norm(a - z) < 26 or wet(a, 2) or wet(z, 2):
                        continue
                    high = rd.pos[s, 1] > T.high
                    h = 15.0 + 2.5 * math.sin(s * .7)
                    t = Thing((a + z) / 2)
                    q = [a + UP * h, z + UP * h, z - UP * 1.5, a - UP * 1.5]
                    t.quad(q, blocks(FOREST_HIGH if high else FOREST_LOW, WHOLE, 4), .4 + .6 * lum(side, s, land.reach[side][s] * .9), True)
                    put(s, t)
        # Rocks fallen from the cliffs, some of ice under a frozen fall.
        for b in range(self.count):
            if self.cover(b):
                continue
            for _ in range(rng.poisson(T.rocks_block)):
                s, side = b * 8 + int(rng.integers(8)), int(rng.integers(2))
                kind = land.kind[side][s]
                if kind == VILLAGE:
                    continue
                size = rng.uniform(1.1, 2.6)
                d = {0: 5.5, 1: 5.5, 2: 5.0, 3: 6.5, 4: 2.0, 5: 11.0, LAKE: 8.0, VERGE: 28.0}[kind] + rng.uniform(0, 5) * (kind != 4)
                d = max(d, self.drive[side][s] + size + .8)
                if d + 2 > land.reach[side][s]:
                    continue
                put(s, boulder(land.ground(side, s, d) - UP * .25 * size, size if kind != 4 else size * .55, int(rng.integers(1 << 30)),
                               blocks, .35 + .65 * lum(side, s, d), self.own["ice" if self.fall[side][s] and rng.random() < .6 else "rock_b" if self.cold[side][s] == 2 else "rock_a"]))
        self.signs(put)
        self.covers(put)

    def lit(self, side, s, d):
        q = self.land.profile[side][s][:, 0] - self.road.wall[s]
        return .35 + .65 * float(self.shade[side][s][int(np.clip(np.searchsorted(q, d), 0, NODES - 1))])

    def water(self, put):
        """Each lake: quads of water on one grid, the ice that has grown in from its shore, and floes broken off it."""
        rd, land, T, blocks = self.road, self.land, Tuning, self.texblocks
        rng = np.random.default_rng(self.spec["seed"] + 5)
        for lake in land.lakes:
            near = lambda x, z: int(np.argmin(np.hypot(rd.pos[:, 0] - x, rd.pos[:, 2] - z)))
            by_block = {}
            def thing(x, z):
                b = near(x, z) // PER_BLOCK
                return by_block.setdefault(b, Thing(np.array([x, lake.level, z])))
            most = max(lake.size) * 1.3
            cell = T.lake_cell
            i0, i1 = (int(math.floor((lake.at[0] + k * most) / cell)) for k in (-1, 1))
            j0, j1 = (int(math.floor((lake.at[1] + k * most) / cell)) for k in (-1, 1))
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    x, z = i * cell, j * cell
                    g = np.linspace(0, cell, 5)
                    gx, gz = np.meshgrid(x + g, z + g)
                    if (lake.outside(gx, gz) > 1.0).all():
                        continue
                    P = lambda a, b: np.array([x + a * cell, lake.level, z + b * cell])
                    thing(x + cell / 2, z + cell / 2).quad([P(0, 1), P(1, 1), P(1, 0), P(0, 0)], blocks(self.own["water"], WHOLE), .8, True)
            angles = np.linspace(0, 2 * math.pi, 361)[:-1]
            shore = np.stack([lake.at[0] + np.cos(angles) * lake.radius(angles), lake.at[1] + np.sin(angles) * lake.radius(angles)], 1)
            run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(shore, -1, 0) - shore, axis=1))])
            count = max(10, round(run[-1] / T.ice_segment))
            at = np.interp(np.arange(count) / count * run[-1], run, np.arange(361)) / 360 * 2 * math.pi
            deep = lake.ice(at)
            point = lambda k, into, y: np.array([lake.at[0] + math.cos(at[k]) * (lake.radius(at[k:k + 1])[0] - into), y,
                                                 lake.at[1] + math.sin(at[k]) * (lake.radius(at[k:k + 1])[0] - into)])
            for k in range(count):
                e, y = (k + 1) % count, lake.level + T.ice_lift
                q = [point(k, deep[k], y), point(e, deep[e], y), point(e, -8.0, y), point(k, -8.0, y)]
                mid = sum(q) / 4
                uv = (0, INSET, 1, INSET, 1, 1 - INSET, 0, 1 - INSET)
                thing(mid[0], mid[2]).quad(q, blocks(self.own["lake_ice"], uv, 4), .92, True)
            for k in range(count):                           # floes, off the ice's edge
                if rng.random() > .42:
                    continue
                c = point(k, deep[k] + rng.uniform(2.5, 9), lake.level + T.ice_lift * .7)
                if lake.outside(c[0], c[2]) > -deep[k]:
                    continue
                a, w = rng.uniform(0, 6.28), rng.uniform(3.0, 5.0)
                u, f = np.array([math.cos(a), 0, math.sin(a)]) * w, np.array([-math.sin(a), 0, math.cos(a)]) * w
                thing(c[0], c[2]).quad([c - u + f, c + u + f, c + u - f, c - u - f], blocks(self.own["floes"], WHOLE, 4), .92, True)
            for b, t in by_block.items():
                put(b * PER_BLOCK, t)

    # -- the village ------------------------------------------------------

    def village(self, put):
        """Lodges down both sides of the start, the start's gantry and the village's name boards."""
        rd, land, T = self.road, self.land, Tuning
        n = rd.n
        spots = []
        if "village" not in self.spec:
            return spots
        rng = np.random.default_rng(self.spec["seed"] + 77)
        self.lodges = lodge_sizes()
        # slice, side (0 left), house, metres its front stands back from the wall line
        for s, side, name, back in ((-33, 0, "lodge_tower", 6.5), (-28, 1, "lodge_hall", 6.0), (-28, 0, "lodge_long", 5.5), (-23, 1, "lodge_inn", 7.5),
                                    (-22, 0, "lodge_hall", 7.0), (-17, 1, "lodge_tower", 5.5), (-16, 0, "lodge_inn", 6.0), (-12, 1, "lodge_long", 6.5),
                                    (-9, 0, "lodge_long", 7.0), (-5, 1, "lodge_hall", 5.5), (6, 0, "lodge_hall", 6.0), (7, 1, "lodge_tower", 9.5),
                                    (12, 0, "lodge_tower", 5.5), (13, 1, "lodge_inn", 6.5), (17, 0, "lodge_long", 6.0), (19, 1, "lodge_long", 6.5), (23, 0, "lodge_inn", 8.0)):
            q = s % n
            if land.kind[side][q] != VILLAGE or land.limit[side][q] < back + self.lodges[name][2] + 3:
                continue
            wide, _, deep = self.lodges[name]
            sign, turn = 1 if side else -1, rng.uniform(-.09, .09)
            f = unit(np.array([rd.fwd[q][0], 0, rd.fwd[q][2]]))
            along = f * sign * math.cos(turn) + rd.flat[q] * math.sin(turn)      # from its left to its right, seen from the road
            along = -along
            out = np.cross(UP, along)
            at = rd.pos[q] + sign * rd.flat[q] * (rd.wall[q] + back + deep / 2)
            foot = [self.ground_at(at + along * a * wide / 2 + out * b * deep / 2) for a in (-1, 0, 1) for b in (-1, 0, 1)]
            at[1] = min(foot) - .08
            if any(np.linalg.norm((at - p)[[0, 2]]) < (wide + w) / 2 + 1.5 for p, w in spots):
                raise SystemExit(f"two houses in one place, at slice {s}")
            put(q, self.lodge(name, at, along, self.lit(side, q, back)))
            spots.append((at, wide))
            self.boxes.append((at, along, out, wide / 2 - .15, deep / 2 - .15, 5.0))
        spots = [(p, w / 2 + 6.0) for p, w in spots]
        self.gantry(put)
        for s in self.spec["village"]["signs"]:
            at = self.name_board(put, s % n)
            spots.append((at, 7.0))
        return spots

    def ground_at(self, p):
        """The land's height at a place near the road."""
        rd, land = self.road, self.land
        s = int(np.argmin(np.hypot(rd.pos[:, 0] - p[0], rd.pos[:, 2] - p[2])))
        lat = (np.asarray(p) - rd.pos[s]) @ rd.flat[s]
        side = 1 if lat > 0 else 0
        return float(np.interp(abs(lat), land.profile[side][s][:, 0], land.nodes[side][s][:, 1]))

    def lodge(self, name, at, across, light):
        """A house: the card the game draws; the renderer puts its model there (models.txt, "row ... set")."""
        wide, high, _ = self.lodges[name]
        t = Thing(at)
        r = across * wide / 2
        t.quad([at - r + UP * high, at + r + UP * high, at + r, at - r], self.texblocks(self.own[name], WHOLE, 4), light, True)
        return t

    def timber(self, t, a, b, w, light=.8):
        """A beam of w metres from a to b."""
        d = unit(b - a)
        side = unit(np.cross(d, UP if abs(d[1]) < .9 else np.array([1.0, 0, 0])))
        up = np.cross(side, d)
        ring = [side * i * w / 2 + up * j * w / 2 for i, j in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
        long = max(1, round(np.linalg.norm(b - a) / 3))
        for k in range(4):
            p, q = ring[k], ring[(k + 1) % 4]
            t.quad([a + p, b + p, b + q, a + q], self.texblocks(self.own["beam"], (0, 0, long, 0, long, .25, 0, .25)), light * (1.1, .8, .5, .7)[k], True)

    def snow_cap(self, t, a, b, w, high, light=1.0):
        """A ridge of snow lying along a beam from a to b."""
        side = unit(np.cross(b - a, UP)) * w / 2
        blk = self.texblocks(SNOW, (0, 0, 1, 0, 1, .25, 0, .25))
        t.quad([a + UP * high, b + UP * high, b + side, a + side], blk, light, True)
        t.quad([a + UP * high, b + UP * high, b - side, a - side], blk, light * .85, True)

    def gantry(self, put):
        """The start: two timber towers over the road's edges, a truss between them and the board on it."""
        rd, own, blocks = self.road, self.own, self.texblocks
        s = 1
        p, r, f = rd.pos[s], rd.flat[s], unit(np.array([rd.fwd[s][0], 0, rd.fwd[s][2]]))
        t = Thing(p + UP * 6)
        reach, low, high = rd.wall[s] + 1.0, 6.0, 8.2
        Q = lambda a, y, b: p + r * a + UP * y + f * b
        for e in (-1, 1):
            a = e * reach
            g = self.ground_at(Q(a + e, 0, 0)) - p[1] - 1.2
            for da in (0, 1.5):
                for b in (-.7, .7):
                    self.timber(t, Q(a + e * da, g, b), Q(a + e * da, high + .5, b), .34)
            for y0, y1 in ((.4, 2.9), (3.1, 5.6)):           # its braces
                self.timber(t, Q(a, y0, -.7), Q(a + e * 1.5, y1, -.7), .16, .7)
                self.timber(t, Q(a + e * 1.5, y0, .7), Q(a, y1, .7), .16, .7)
            t.box(Q(a + e * .75, g, 0), r, f, 2.5, 1.0 - g, 2.4, blocks(own["stone"], (0, 0, 1, 0, 1, .5, 0, .5)), .9, blocks(SNOW, WHOLE))
            self.snow_cap(t, Q(a - e * .5, high + .5, 0), Q(a + e * 2.0, high + .5, 0), 2.4, .9)
        for y in (low, high):
            for b in (-.55, .55):
                self.timber(t, Q(-reach, y, b), Q(reach, y, b), .30)
        m = 6
        for k in range(m):
            x0, x1 = (-reach + 2 * reach * j / m for j in (k, k + 1))
            self.timber(t, Q(x0, low if k % 2 else high, .0), Q(x1, high if k % 2 else low, .0), .18, .65)
        self.snow_cap(t, Q(-reach, high + .15, 0), Q(reach, high + .15, 0), 1.7, .5)
        wide = 5.2
        for face, z in ((-1, -.78), (1, .78)):               # the board, the right way round from either side
            a = -face
            t.quad([Q(-a * wide, high - .1, z), Q(a * wide, high - .1, z), Q(a * wide, low + .05, z), Q(-a * wide, low + .05, z)], blocks(own["start"], WHOLE), 1.0, True)
        put(s, t)
        for e in (-1, 1):
            c = Q(e * (reach + .8), 0, 0)
            self.boxes.append((c, r, f, 1.25, 1.2, 5.0))

    def name_board(self, put, s):
        """The village's name on two upright boards hung from a beam, one word down each."""
        rd, own, blocks = self.road, self.own, self.texblocks
        r, f = rd.flat[s], unit(np.array([rd.fwd[s][0], 0, rd.fwd[s][2]]))
        at = rd.pos[s] + r * (rd.wall[s] + 3.4)
        g = min(self.ground_at(at + r * a) for a in (-2.2, 0, 2.2))
        t = Thing(np.array([at[0], g + 3, at[2]]))
        turn = .16                                           # a little towards the road
        x, z = unit(r * math.cos(turn) + f * math.sin(turn)), unit(f * math.cos(turn) - r * math.sin(turn))
        Q = lambda a, y, b: np.array([at[0], g, at[2]]) + x * a + UP * y + z * b
        top, tall, wide = 7.5, 5.9, 1.3
        for a in (-2.0, 2.0):
            self.timber(t, Q(a, -1.2, 0), Q(a, top + .35, 0), .36)
            self.timber(t, Q(a, top - 1.3, 0), Q(a * .45, top - .05, 0), .15, .7)
        self.timber(t, Q(-2.7, top, 0), Q(2.7, top, 0), .34)
        self.snow_cap(t, Q(-2.8, top + .16, 0), Q(2.8, top + .16, 0), .75, .38)
        for k, word in enumerate(("name_a", "name_b")):
            c = (-.82, .82)[k]
            for face in (-1, 1):                             # both faces read left to right
                cc = c if face < 0 else -c
                a = wide / 2 * -face
                y1 = top - .35
                b = .11 * face
                t.quad([Q(cc - a, y1, b), Q(cc + a, y1, b), Q(cc + a, y1 - tall, b), Q(cc - a, y1 - tall, b)], blocks(own[word], WHOLE), 1.0, True)
            for e in (-1, 1):
                p, q = Q(c + e * wide / 2, top - .35, 0), Q(c + e * wide / 2, top - .35 - tall, 0)
                t.quad([p - z * .11, p + z * .11, q + z * .11, q - z * .11], blocks(own["beam"], (0, 0, 1, 0, 1, .25, 0, .25)), .7, True)
        t.solid = 3
        t.at = np.array([at[0], g, at[2]])
        put(s, t)
        return at

    def signs(self, put):
        """Chevrons round the outside of each hairpin, and a sign before it."""
        rd, land, blocks = self.road, self.land, self.texblocks
        n = rd.n
        tight = np.abs(rd.curve) > 1 / 78.0
        s = 0
        self.hairpins = []
        while s < n:
            if not tight[s]:
                s += 1
                continue
            e = s
            while e < n and tight[e]:
                e += 1
            turned = abs(rd.curve[s:e].sum() * rd.step)
            if turned > .85:
                self.hairpins.append((s, e, turned))
                right = rd.curve[s:e].mean() > 0
                side, sign = (0, -1) if right else (1, 1)
                for q in range(s + 1, e, 3):
                    if rd.in_tunnel[q]:
                        continue
                    at = rd.pos[q] + sign * rd.right[q] * (rd.wall[q] + (.12 if land.limit[side][q] > 3 else max(.12, land.limit[side][q] - .15)))
                    f, r = unit(np.array([rd.fwd[q][0], 0, rd.fwd[q][2]])), rd.flat[q]
                    face = unit(-f * .45 - sign * r * .9)             # to the driver coming in
                    across = unit(np.cross(UP, -face))
                    t = Thing(at)
                    p = [at + across * a + UP * y for a, y in ((-.95, 3.0), (.95, 3.0), (.95, 1.1), (-.95, 1.1))]
                    t.quad(p, blocks(CHEVRON, FLIP if right else WHOLE), 1.0, True)
                    t.box(at + face * -.12 - UP * .4, across, face, .14, 3.2, .14, blocks(POST, WHOLE), .8)
                    t.solid = 2
                    put(q, t)
                q = (s - 14) % n
                if not rd.in_tunnel[q]:
                    self.sign(put, q, SIGN_HAIRPIN if turned > 1.9 else SIGN_BEND, mirror=not right)
            s = e
        for b in range(self.count):
            if self.cover(b) == 1 and self.cover(b - 1) != 1:
                self.sign(put, b * 8 - 16, SIGN_TUNNEL)

    def sign(self, put, s, picture, mirror=False):
        rd, blocks = self.road, self.texblocks
        s %= rd.n
        at = rd.pos[s] + rd.right[s] * (rd.wall[s] + .5)
        f, r = unit(np.array([rd.fwd[s][0], 0, rd.fwd[s][2]])), rd.flat[s]
        t = Thing(at)
        c = at + UP * 3.4 - f * .1
        d = 1.15
        t.quad([c + UP * d, c + r * d, c - UP * d, c - r * d], blocks(picture, FLIP if mirror else WHOLE), 1.0, True)
        t.box(at - UP * .4, r, f, .16, 4.0, .16, blocks(POST, WHOLE), .8)
        t.solid = 2
        put(s, t)

    def covers(self, put):
        rd, land, T, blocks = self.road, self.land, Tuning, self.texblocks
        n = rd.n
        for b in range(self.count):
            if self.cover(b) == 1:
                for r in range(1, 8, 3):                     # the tunnel's lamps
                    s = b * 8 + r
                    t = Thing(rd.pos[s] + rd.normal[s] * (T.tunnel_high - .2))
                    t.box(t.at, rd.flat[s], unit(np.array([rd.fwd[s][0], 0, rd.fwd[s][2]])), 1.5, .18, .6, blocks(LAMP, WHOLE), 1.0)
                    put(s, t)
                if self.cover(b - 1) != 1:
                    self.portal(put, b * 8, 1)
                if self.cover(b + 1) != 1:
                    self.portal(put, b * 8 + 8, -1)
            if self.cover(b) == 2:
                self.gallery(put, b)

    def portal(self, put, s, way):
        """The rock face a tunnel goes into: from the opening's edge out over the canyon's own walls."""
        rd, land, T, blocks = self.road, self.land, Tuning, self.texblocks
        n = rd.n
        s %= n
        p, r, f = rd.pos[s], rd.flat[s], unit(np.array([rd.fwd[s][0], 0, rd.fwd[s][2]])) * way   # f: into the hill
        w, h = T.tunnel_half + .7, T.tunnel_high + .1
        xs = [-46, -36, -28, -21, -15.5, -w, -w / 2, 0, w / 2, w, 15.5, 21, 28, 36, 46]
        def floor(x):
            side = 0 if x < 0 else 1
            prof = land.profile[side][s]
            return float(np.interp(abs(x), prof[:, 0], prof[:, 1])) - 2.0
        top = lambda x: T.portal_height + 3.0 * math.cos(x / 17.0) + 2.2 * noise(np.array([[x, s, 0.0]]), 11.0, 8)[0]
        grid = []
        for x in xs:
            low = h if abs(x) <= w + .01 else -1.5
            high = max(top(x), floor(x) + 3.0)
            col = []
            for k, t in enumerate((0, .3, .62, .86, 1.0)):
                y = low + (high - low) * t
                q = p + r * x + UP * y + f * (0.4 + 1.0 * t + 4.5 * t ** 3)
                bulge = noise(q[None], 7.0, 12)[0] * 1.3 * (0 if k == 0 else 1)
                col.append(q - f * bulge)
            grid.append((col, x))
        t = Thing(p + UP * h)
        for (a, xa), (z, xz) in zip(grid, grid[1:]):
            for k in range(4):
                cu = [round(x / art.ROCK_TILE * 8) / 8 + 4 for x in (xa, xz)]
                cv = [round(float(col[j][1] - p[1]) / art.ROCK_TILE * 8) / 8 for col in (a, z) for j in (k + 1, k)]
                cv = [6 - x for x in cv]
                lit = float(np.clip((-f) @ SUN * .8 + .45, .15, 1))
                t.quad([a[k + 1], z[k + 1], z[k], a[k]], blocks(self.own["rock_a"], (cu[0], cv[0], cu[1], cv[2], cu[1], cv[3], cu[0], cv[1])), lit, True)
            back = lambda q: q + f * 22 - UP * 1.5
            t.quad([back(a[4]), back(z[4]), z[4], a[4]], blocks(SNOW, (0, 0, 1, 0, 1, 2, 0, 2)), .95, True)
        put(s if way > 0 else s - 1, t)
        # The concrete round the opening.
        c = Thing(p + UP * h)
        frame = [(-w, -.3), (-w, h), (w, h), (w, -.3)]
        out = [(-w - 1.5, -.3), (-w - 1.5, h + 1.5), (w + 1.5, h + 1.5), (w + 1.5, -.3)]
        P = lambda q, d: p + r * q[0] + UP * q[1] - f * d
        for i in range(3):
            c.quad([P(out[i], 1.6), P(out[i + 1], 1.6), P(frame[i + 1], 1.6), P(frame[i], 1.6)], blocks(CONCRETE, WHOLE), .8, True)
            c.quad([P(frame[i], 1.6), P(frame[i + 1], 1.6), P(frame[i + 1], -1.2), P(frame[i], -1.2)], blocks(CONCRETE, WHOLE), .3, True)
            c.quad([P(out[i], 1.6), P(out[i + 1], 1.6), P(out[i + 1], -3), P(out[i], -3)], blocks(SNOW if i == 1 else CONCRETE, WHOLE), .9 if i == 1 else .55, True)
        put(s if way > 0 else s - 1, c)

    def gallery(self, put, b):
        """A snow shed: a roof from the cliff over the road, open to the drop between its pillars."""
        rd, land, T, blocks = self.road, self.land, Tuning, self.texblocks
        n = rd.n
        drop = 1 if land.weight[1][4][(b * 8 + 4) % n] > land.weight[0][4][(b * 8 + 4) % n] else 0
        o = 1 if drop else -1                                # the open side's sign
        t = Thing(rd.pos[b * 8 + 4] + UP * 6)
        at = lambda s, a, y: rd.pos[s % n] + o * rd.flat[s % n] * a + UP * y
        h = T.gallery_height
        first, last = self.run_of(b)
        for k in range(b * 8, b * 8 + 8):
            W0, W1 = rd.wall[k % n], rd.wall[(k + 1) % n]
            end = min(k - first, last - k)
            g = .25 + .35 * math.exp(-end / 2.0)
            across = lambda y, a: [at(k + 1, a[0](W1), y[0]), at(k + 1, a[1](W1), y[1]), at(k, a[1](W0), y[1]), at(k, a[0](W0), y[0])]
            out, inn = (lambda w: w + 1.3), (lambda w: -w - .35)
            deep = lambda w: -w - 9.0
            mid = lambda w: 0.0
            t.quad(across((h, h + .4), (out, mid)), blocks(GALLERY_CEIL, (0, 0, 1, 0, 1, 1, 0, 1)), g + .15, True)
            t.quad(across((h + .4, h + .8), (mid, inn)), blocks(TUNNEL_CEIL, (0, 0, 1, 0, 1, 1, 0, 1)), g, True)
            t.quad(across((h + .8, -.2), (inn, inn)), blocks(GALLERY_WALL, (1, 0, 0, 0, 0, 1, 1, 1)), g + .1, True)
            t.quad(across((h + 1.3, h), (out, out)), blocks(CONCRETE, (0, 0, 0, 1, 1, 1, 1, 0)), .95, True)
            t.quad(across((h + 1.3, h + 4.6), (out, deep)), blocks(SNOW, (0, 0, 2, 0, 2, 1, 0, 1)), .95, True)
            f, r = unit(np.array([rd.fwd[k % n][0], 0, rd.fwd[k % n][2]])), rd.flat[k % n]
            if (k - first) % 2 == 0:
                t.box(at(k, W0 + .85, -1.2), r, f, .9, h + 1.2, 1.1, blocks(CONCRETE, WHOLE), .7)
            t.quad(across((1.0, -1.0), (lambda w: w + .3, lambda w: w + .3)), blocks(CONCRETE, (0, 0, 0, 1, 1, 1, 1, 0)), .5, True)
            t.quad(across((1.0, 1.0), (lambda w: w + .3, lambda w: w + 1.3)), blocks(CONCRETE, WHOLE), .8, True)
            t.quad(across((1.0, -2.0), (lambda w: w + 1.3, lambda w: w + 1.3)), blocks(CONCRETE, (0, 0, 0, 1, 1, 1, 1, 0)), .9, True)
        for k, on in ((first, b * 8 == first), (last, b * 8 + 8 == last)):
            if on:
                W = rd.wall[k % n]
                t.quad([at(k, W + 1.3, h + 1.3), at(k, -W - 9, h + 4.6), at(k, -W - .35, h + .8), at(k, W + 1.3, h)], blocks(CONCRETE, (0, 0, 2, 0, 2, 1, 0, 1)), .85, True)
                t.quad([at(k, -W - .35, h + .8), at(k, -W - 9, h + 4.6), at(k, -W - 9, -.3), at(k, -W - .35, -.3)], blocks(CONCRETE, WHOLE), .85, True)
        put(b * 8, t)

    # -- what is seen -----------------------------------------------------

    def triangles(self):
        """Everything solid, for looking at: each block's triangles (land, tunnels, portals; not the woods' see-through cards)."""
        out, land = [], []
        for b, part in enumerate(self.parts):
            q = np.frombuffer(part["levels"][2], "<u2").reshape(-1, 7)[:, :4]
            t = [part["v"][q[:, [0, 1, 2]]], part["v"][q[:, [0, 2, 3]]]]
            for th in self.things[b]:
                if len(th.q) > 10 and len(th.v) > 30:
                    v = np.array(th.v)
                    qq = np.array([x[:4] for x in th.q])
                    t += [v[qq[:, [0, 1, 2]]], v[qq[:, [0, 2, 3]]]]
            out.append(np.concatenate(t).astype(np.float32))
            land.append(2 * len(q))
        return out, land

    def look(self, eyes, size=112):
        """For each eye (slice, across, height): how much of the view all round each block fills, and whether sky shows below level."""
        lib = looker()
        tris, land = self.triangles()
        first = np.concatenate([[0], np.cumsum([len(t) for t in tris])]).astype(np.int32)
        both = np.ascontiguousarray(first[:-1] + np.array(land), np.int32)
        backs = np.zeros((len(eyes), self.count), np.float32)
        T = np.ascontiguousarray(np.concatenate(tris), np.float32)
        centre = np.array([p["v"][:p["main"]].mean(0) for p in self.parts], np.float32)
        out = np.zeros((len(eyes), self.count), np.float32)
        ptr = lambda a: a.ctypes.data_as(ctypes.c_void_p)
        holes = np.zeros(len(eyes), np.float32)
        E = np.array([a if isinstance(a, np.ndarray) else self.road.pos[s] + self.road.right[s] * a + self.road.normal[s] * h for s, a, h in eyes], np.float32)      # (a place of its own: off the road)
        lib.look(ptr(T), ptr(first), ptr(both), self.count, ptr(np.ascontiguousarray(centre)), ptr(E), len(eyes), size, ptr(out), ptr(holes), ptr(backs))
        self.backs = backs
        return out, holes

    def more_eyes(self):
        """Where else than along the road a track is looked at from."""
        return []

    def open_view(self, s):
        """Which slices may see as far as they do: something else stands there for the land the game leaves out."""
        return np.zeros(len(s), bool)

    def middle(self, b):
        return self.road.pos[(b * PER_BLOCK + 4) % self.road.n]

    def told_middle(self, b):
        """A block's middle as the game has it: one behind the view's plane is not drawn."""
        return self.middle(b)

    def settle(self, say=print):
        """Raise the ridges until nothing past the sight distance shows; then each block's list."""
        rd, land, T = self.road, self.land, Tuning
        n = rd.n
        mids = np.array([self.middle(b) for b in range(self.count)])
        apart = np.linalg.norm((mids[:, None] - mids[None])[..., [0, 2]], axis=2)
        for turn in range(T.raise_rounds + 1):
            self.strips()
            self.scenery()
            step = 2
            eyes = [(s, a, h) for s in range(0, n, step) for a, h in ((-.6 * rd.half[s], 1.3), (.6 * rd.half[s], 3.4))]
            eyes = sorted(eyes + self.more_eyes(), key=lambda e: e[0] // PER_BLOCK)
            eyes += [((lip + k) % n, 0.0, 7.5) for lip in rd.lips for k in range(0, T.jump_air, 2)]   # a car in the air
            seen, holes = self.look(eyes)
            at = np.array([s // PER_BLOCK for s, _, _ in eyes])
            far = (apart[at] > T.sight) & (apart[at] < T.sight + T.beyond)
            leak = np.where(far, seen, 0)
            leak[self.open_view(np.array([s for s, _, _ in eyes]))] = 0
            total = leak.sum(1)
            say(f"[LOOK] pass {turn}: {(total > T.leak).sum()} of {len(eyes)} views see land {T.sight:.0f} to {T.sight + T.beyond:.0f} m off "
                f"(worst {100 * total.max():.2f}% of the view); sky below level in {(holes > .002).sum()}, the back of a ridge in {(self.backs.sum(1) > .002).sum()}")
            if turn == T.raise_rounds or not (total > T.leak).any():
                break
            for i in np.nonzero(total > T.leak)[0]:          # raise the land the sight line goes over
                e = rd.pos[eyes[i][0]] + UP * eyes[i][2]
                for b in np.nonzero(leak[i] > T.leak / 6)[0]:
                    g = mids[b] - e
                    L = np.hypot(g[0], g[2])
                    for side, sign in ((0, -1), (1, 1)):
                        q = land.nodes[side][:, 7] - e
                        t = (q[:, 0] * g[0] + q[:, 2] * g[2]) / L
                        off = np.abs(q[:, 0] * g[2] - q[:, 2] * g[0]) / L
                        hit = np.nonzero((t > 5) & (t < L - 25) & (off < 14 + .05 * t))[0]
                        self.mark[side][hit] = 1
            for side in (0, 1):
                land.raised[side] = np.minimum(land.raised[side] + blur(np.minimum(self.mark[side], 1), 2.5) * T.raise_step, 26)
                self.mark[side][:] = 0
            land.shape()
        lists, hollow = [], np.zeros((self.count, self.count), bool)
        for b in range(self.count):
            share = np.maximum.reduceat(seen, np.nonzero(np.diff(at, prepend=-1))[0], axis=0)[b]
            near = [(b + d) % self.count for d in (0, 1, -1, 2, -2)]
            # A ridge's back is not drawn, so a block that shows more of it than of its face would hang in the sky.
            about = np.isin(at, [(b + d) % self.count for d in (-1, 0, 1)])
            along = np.minimum((np.arange(self.count) - b) % self.count, (b - np.arange(self.count)) % self.count)
            hollow[b] = (self.backs[about].sum(0) > seen[about].sum(0)) & (seen[about].max(0) < T.sliver) & (along > 4)
            rest = [q for q in np.argsort(apart[b]) if share[q] > T.listed and apart[b][q] <= T.sight and q not in near and not hollow[b][q]]
            lists.append(near + [int(q) for q in rest])
        # From a block's edge the next block's view must already be there: a list has its neighbours' too.
        full = []
        for b in range(self.count):
            more = [q for d in (1, -1) for q in lists[(b + d) % self.count] if apart[b][q] <= T.sight and not hollow[b][q]]
            whole = lists[b] + [q for q in dict.fromkeys(more) if q not in lists[b]]
            full.append(whole[:5] + sorted(whole[5:], key=lambda q: apart[b][q]))
        self.lists, self.seen, self.eyes, self.apart = full, seen, eyes, apart
        listed = np.zeros((self.count, self.count), bool)
        for b in range(self.count):
            listed[b, full[b]] = True
        # What pops: from one block of road to the next, land in one's list and not the other's, by how much of it shows there.
        pops = []
        for b in range(self.count):
            z = (b + 1) % self.count
            edge = np.nonzero((at == b) | (at == z))[0]
            view = seen[edge].max(0)
            pops.append(np.where(listed[b] != listed[z], view, 0).sum())
        self.pops = np.array(pops)
        say(f"[LOOK] lists: {np.mean([len(x) for x in full]):.1f} blocks on average, {max(len(x) for x in full)} at most; "
            f"furthest {max(apart[b][q] for b in range(self.count) for q in full[b]):.0f} m; "
f"popping where one list becomes the next: worst {100 * self.pops.max():.3f}% of the view, {(self.pops > .001).sum()} places over 0.1%")

    # -- writing ----------------------------------------------------------

    square_ways = False      # whether every quad's way along the road is made square to its own normal (Raceway #5: its second roads are not level with the first)

    def as_road(self, s, surf, normal):
        """Whether a quad is told to the game as leaning as the road does, or as itself."""
        return surf not in (SNOW_GROUND, SCENERY)

    def lean(self, s, surf, normal, tall):
        """The normal the game is told of a quad that is told as leaning as itself; tall: from its lowest corner to its highest."""
        return normal

    def write_frd(self):
        rd = self.road
        track = {"header": port_track.NFS3_HEADER_OPENING + b"\0" * 24, "blocks": [], "objects": [[]], "lights": []}
        self.solids, self.smash = 0, []
        for b, part in enumerate(self.parts):
            v, c = part["v"], np.clip(np.round(part["c"]), 0, 255).astype(np.uint8)
            hold = [v]
            objects, refs = [], bytearray()
            for th in self.things[b]:
                tv = np.array(th.v)
                hold.append(tv)
                tc = np.clip(np.round(np.array(th.c)), 0, 255).astype(np.uint8)
                kind, number = (4, len(refs) // 20) if th.solid else (1, 0)
                if th.solid:                         # a record the game's touch finds it by; its corners are from its foot
                    tv = tv - th.at
                    refs += struct.pack("<3iHH4B", *(bt.to_fixed16(float(x)) for x in th.at), SOLID_ROUND[th.solid], self.solids, *SOLID_KIND[th.solid])
                    if th.solid > 1:                 # native_ground.cpp: the signs that break
                        self.smash.append((self.solids, th.solid))
                    self.solids += 1
                objects.append({
                    "cross_type": kind, "cross_no": number, "unknown": 0, "head": struct.pack("<3f", *th.at), "extra": b"",
                    "vertices": len(tv), "vertex_data": tv.astype("<f4").tobytes(),
                    "shading": np.hstack([tc, np.full((len(tc), 1), 255, np.uint8)]).tobytes(),
                    "polygons": len(th.q),
                    "poly_data": b"".join(polygon((q[1], q[0], q[3], q[2]), q[4], q[5]) for q in th.q)})
            whole = np.vstack(hold)
            lo, hi = whole.min(0) - [6, 2, 6], whole.max(0) + [6, 3, 6]
            vectors, index, poly_road = [], {}, bytearray()
            for s, col, surf, i0, i1, i2 in part["meta"]:
                nrm = unit(np.cross(v[i1] - v[i0], v[i2] - v[i0]))
                nrm = -nrm if nrm[1] < 0 else nrm
                if self.as_road(s, surf, nrm):
                    nrm = rd.normal[s]
                elif getattr(surf, "lean", None) is not None:      # (port_city_lanes.py)
                    nrm = surf.lean
                else:
                    nrm = self.lean(s, surf, nrm, float(np.ptp(v[[i0, i1, i2], 1])))
                fwd = unit(rd.fwd[s] - nrm * (rd.fwd[s] @ nrm)) if col < 0 or self.square_ways else rd.fwd[s]      # (a lane's own: port_city_lanes.py)
                key = tuple(bt.clamp_i16(x) for x in (*nrm, *fwd))
                if key not in index:
                    index[key] = len(vectors)
                    vectors.append(key)
                poly_road += bytes([index[key], surf, 0, 0, 0, 0, 0, 0])
            per = part.get("per_slice") or [part["width"] - 1] * PER_BLOCK
            w = part["width"]
            nb = [(q, -1) for q in self.lists[b]] + [(-1, -1)] * (300 - len(self.lists[b]))
            chunk = lambda data: {"room": len(data) // 14, "data": data} if data else None
            lo_, med, hi_ = part["levels"]
            track["blocks"].append({
                "centre": tuple(float(x) for x in self.told_middle(b)),
                "bounding": [(lo[0], lo[1], hi[2]), (hi[0], hi[1], hi[2]), (hi[0], lo[1], lo[2]), (lo[0], hi[1], lo[2])],
                "vertices": len(v), "hires": len(v), "lores": 3 * w, "medres": 5 * w, "dup": len(v), "object_vertices": 0,
                "vertex_data": v.astype("<f4").tobytes(),
                "shading": np.hstack([c, np.full((len(c), 1), 255, np.uint8)]).tobytes(),
                "neighbours": b"".join(struct.pack("<hh", *x) for x in nb),
                "start_positions": b * PER_BLOCK, "positions": PER_BLOCK, "polygons": len(part["meta"]), "road_vectors": len(vectors),
                "xobj": len(refs) // 20, "polyobj": 0, "sounds": 0, "lights": 0,
                "position_data": b"".join(struct.pack("<4H", sum(per[:k]), per[k], 0xFFFF, 0xFFFF) for k in range(PER_BLOCK)),
                "polygon_road": bytes(poly_road), "road_data": b"".join(struct.pack("<6h", *x) for x in vectors),
                "xobj_data": bytes(refs), "polyobj_data": b"", "sound_data": b"", "light_data": b"",
                # Each level's rails go with it: every one of a block's drawn levels has the same (few) quads.
                "chunks": [chunk(lo_), chunk(part["rails"]), chunk(med), chunk(part["rails"]), chunk(hi_), chunk(part["rails"] + part["edges"]), chunk(part["lanes"])],
                "polyobj_chunks": [None] * 4, "object_chunks": [objects, [], [], []]})
        if self.solids > Tuning.solid_most:
            raise SystemExit(f"{self.solids} things to hit, the game keeps {Tuning.solid_most}")
        track["lights"] = self.texblocks.rows
        port_track.check(track)
        data = port_track.write_nfs3(track)
        if port_track.loader_reads(data) != len(data):
            raise SystemExit("the game would not read this road whole")
        # port_track's count leaves out the polygons' ground (8 bytes each) and the texture blocks (47).
        ground = sum(len(b["polygon_road"]) for b in track["blocks"])
        self.arena = (port_track.arena(track) + ground + sum(map(len, track["lights"]))) / port_track.ARENA
        if self.arena > Tuning.arena_share:
            raise SystemExit(f"the road takes {self.arena:.0%} of the game's track memory (most {Tuning.arena_share:.0%})")
        port_track.read_nfs3(data)
        return data

    def slices(self):
        """The road as build_track's own writers take it."""
        rd = self.road
        return [dict(pos=tuple(rd.pos[s]), normal=tuple(rd.normal[s]), forward=tuple(rd.fwd[s]), right=tuple(rd.right[s]),
                     left_wall=float(rd.wall[s] + self.land.edge[0][s]), right_wall=float(rd.wall[s] + self.land.edge[1][s]), road_half=float(rd.half[s]),
                     curvature=float(rd.curve[s]), spacing=float(rd.step)) for s in range(rd.n)]

    def build(self, say=print):
        self.mark = [np.zeros(self.road.n), np.zeros(self.road.n)]
        self.settle(say)
        self.frd = self.write_frd()

    def write(self, out, name, label):
        base = self.spec["base"]
        bn = f"{base:02x}"
        src = TRACKS_DIR / f"trk{base:03d}"
        out.mkdir(parents=True, exist_ok=True)
        rd = self.road
        (out / f"tr{bn}.frd").write_bytes(self.frd)
        sl = self.slices()
        (out / f"tr{bn}.col").write_bytes(bt.build_col(sl))
        far = int(np.argmax(np.abs(rd.pos[:, 0])))   # for native_ground.cpp, which has each line's meaning
        lines = ["walls surface", f"node {far} {rd.pos[far][0]:.2f}"]
        ring = np.linspace(0, 2 * math.pi, 73)[:-1]
        for k in self.land.lakes:
            reach = k.radius(ring)
            shore = np.stack([k.at[0] + np.cos(ring) * reach, k.at[1] + np.sin(ring) * reach], 1)
            lines.append(f"lake {k.level:.2f} " + " ".join(f"{v:.1f}" for v in shore.ravel()))
        for at, a, b, wide, deep, tall in self.boxes:
            lines.append("box " + " ".join(f"{v:.3f}" for v in (*at, a[0], a[2], b[0], b[2], wide, deep, tall)))
        lines += [f"smash {number} {'board' if what == 3 else 'sign'}" for number, what in self.smash]
        (out / "ground.txt").write_text("\n".join(lines) + "\n")
        cover = np.repeat(self.road.cover, PER_BLOCK)
        high = np.where(cover == 1, Tuning.tunnel_height, np.where(cover == 2, Tuning.gallery_height, Tuning.open_height))
        (out / "simhts.dat").write_bytes(high.astype("<f4").tobytes())
        (out / "speedsf.bin").write_bytes(bt.build_speeds(sl))
        (out / "speedsr.bin").write_bytes(bt.build_speeds(sl, reverse=True))
        qfs = self.pictures.container()
        for tail in ("0.qfs", "1.qfs", "0_8.qfs", "1_8.qfs"):
            (out / f"tr{bn}{tail}").write_bytes(qfs)
        for kind in ("", "n", "w", "nw"):
            hrz = f"3tr{bn}{kind}.hrz"
            (out / hrz).write_text(bt.apply_hrz_preset(src / hrz, None, kind), encoding="latin-1", newline="")
        shutil.copyfile(src / "sky.fsh", out / "sky.fsh")
        for can in src.glob(f"tr{bn}*.can"):
            shutil.copyfile(can, out / can.name)
        ini = configparser.ConfigParser(interpolation=None)
        ini["track"] = {"name": name, "base": str(base), "source": label, "road": hashlib.sha1(self.frd).hexdigest()}
        with open(out / "track.ini", "w", encoding="utf-8") as f:
            ini.write(f)

    def write_textures(self, folder):
        """The port's own pictures at four times the size, for the texture pack."""
        folder.mkdir(parents=True, exist_ok=True)
        names = {}
        for i, (raw, make, side, small) in self.pictures.own.items():
            names[i] = f"{small}_{fnv(raw):08x}.png"
            make(side).save(folder / names[i], compress_level=6)
        # What the renderer has to know of them: open water, and the houses' models.
        path = folder / "water.txt"
        kept = path.read_text().split() if path.exists() else []
        path.write_text("\n".join(dict.fromkeys(kept + [names[self.own[k]] for k in art.WATER])) + "\n")
        mark = f"# {self.spec['name']}'s"
        lines = [x for x in MODELS.read_text(encoding="utf-8").splitlines() if mark not in x]
        for name in art.LODGES if self.spec.get("village") else ():
            wide, high, _ = self.lodges[name]
            lines.append(f"{names[self.own[name]]} {name}.mesh {name}.png row t1 1.0 {wide:.2f} {high:.2f} {high * 1.4:.2f} set   {mark} {name} (make_snow_lodges.py)")
        MODELS.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def preview(self, path):
        rd = self.road
        W, H = 1300, 1150
        img = Image.new("RGB", (W, H), (20, 24, 30))
        d = ImageDraw.Draw(img)
        P = rd.pos[:, [0, 2]]
        k = min((W - 80) / np.ptp(P[:, 0]), (H - 330) / np.ptp(P[:, 1]))
        at = lambda q: (40 + (q[0] - P[:, 0].min()) * k, 40 + (P[:, 1].max() - q[1]) * k)
        hue = {0: (150, 118, 96), 1: (120, 132, 140), 2: (214, 224, 236), 3: (190, 206, 226), 4: (70, 110, 170), 5: (236, 240, 246), LAKE: (90, 170, 190), VILLAGE: (220, 180, 120), VERGE: (150, 220, 150)}
        for side in (0, 1):
            for s in range(rd.n):
                e = (s + 1) % rd.n
                N = self.land.nodes[side]
                d.polygon([at(N[s][0][[0, 2]]), at(N[e][0][[0, 2]]), at(N[e][7][[0, 2]]), at(N[s][7][[0, 2]])], fill=hue[int(self.land.kind[side][s])])
        for side, sign in ((0, -1), (1, 1)):                 # how far it can be driven on
            edge = rd.pos + sign * rd.flat * (rd.wall + self.drive[side])[:, None]
            d.line([at(p) for p in edge[:, [0, 2]]], fill=(250, 90, 60), width=2)
        for s in range(rd.n):
            c = {0: (40, 42, 48), 1: (230, 120, 40), 2: (240, 200, 60)}[int(self.cover(s // 8))]
            d.line([at(P[s]), at(P[(s + 1) % rd.n])], fill=c, width=5)
            if s % 2 == 0 and max(rd.snow[0][s // 2], rd.snow[1][s // 2]) >= 4:
                d.line([at(P[s]), at(P[(s + 2) % rd.n])], fill=(255, 255, 255), width=5)
            if s in rd.lips:
                q = at(P[s])
                d.ellipse([q[0] - 9, q[1] - 9, q[0] + 9, q[1] + 9], outline=(255, 40, 200), width=3)
            if s % 100 == 0:
                d.text(at(P[s] + 14), str(s), fill=(255, 60, 60))
        y = rd.pos[:, 1]
        pts = [(40 + s / rd.n * (W - 80), H - 30 - (y[s] - y.min()) / np.ptp(y) * 200) for s in range(rd.n)]
        d.line(pts, fill=(120, 200, 255), width=2)
        d.text((40, H - 262), f"height {y.min():.0f} to {y.max():.0f} m, lap {rd.length:.0f} m", fill=(255, 255, 255))
        img.save(path)


LOOK_C = r"""
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
/* Four depth pictures round each eye; every texel says which block it shows.  A block's land (its triangles
 * before both[b]) shows only its upper face, as in the game; from behind it still hides what is past it. */
void look(const float *t, const int *first, const int *both, int blocks, const float *centre, const float *eyes, int count, int S, float *share, float *holes, float *backs)
{
    float *z = malloc(4 * S * S); int *id = malloc(4 * S * S);
    static const float R[5][9] = {{1,0,0, 0,1,0, 0,0,1},{0,0,-1, 0,1,0, 1,0,0},{-1,0,0, 0,1,0, 0,0,-1},{0,0,1, 0,1,0, -1,0,0},{1,0,0, 0,0,1, 0,-1,0}};
    for (int e = 0; e < count; e++) for (int face = 0; face < 4; face++) {
        const float *E = eyes + 3 * e, *M = R[face];
        for (int i = 0; i < S * S; i++) { z[i] = 1e9f; id[i] = -1; }
        for (int b = 0; b < blocks; b++) {
            float cx = centre[3*b] - E[0], cz = centre[3*b+2] - E[2];
            if (cx*cx + cz*cz > 1500.f*1500.f) continue;
            for (int i = first[b]; i < first[b+1]; i++) {
                float p[4][3]; int n = 0; float q[3][3];
                const float *c0 = t + 9*i, u[3] = {c0[3]-c0[0], c0[4]-c0[1], c0[5]-c0[2]}, w[3] = {c0[6]-c0[0], c0[7]-c0[1], c0[8]-c0[2]};
                const float out = (u[1]*w[2]-u[2]*w[1])*(E[0]-c0[0]) + (u[2]*w[0]-u[0]*w[2])*(E[1]-c0[1]) + (u[0]*w[1]-u[1]*w[0])*(E[2]-c0[2]);
                for (int k = 0; k < 3; k++) { const float *v = t + 9*i + 3*k; float d[3] = {v[0]-E[0], v[1]-E[1], v[2]-E[2]};
                    for (int j = 0; j < 3; j++) q[k][j] = M[3*j]*d[0] + M[3*j+1]*d[1] + M[3*j+2]*d[2]; }
                const float N = .25f;
                for (int k = 0; k < 3; k++) { float *a = q[k], *c = q[(k+1)%3];
                    if (a[2] >= N) { memcpy(p[n++], a, 12); }
                    if ((a[2] >= N) != (c[2] >= N)) { float f = (N - a[2]) / (c[2] - a[2]); for (int j = 0; j < 3; j++) p[n][j] = a[j] + f*(c[j]-a[j]); n++; } }
                for (int k = 2; k < n; k++) {
                    float *v[3] = {p[0], p[k-1], p[k]}, X[3], Y[3], I[3];
                    for (int j = 0; j < 3; j++) { I[j] = 1/v[j][2]; X[j] = S*.5f*(1 + v[j][0]*I[j]); Y[j] = S*.5f*(1 - v[j][1]*I[j]); }
                    float A = (X[1]-X[0])*(Y[2]-Y[0]) - (X[2]-X[0])*(Y[1]-Y[0]); if (fabsf(A) < 1e-7f) continue; A = 1/A;
                    const int shows = i >= both[b] || out > 0 ? b : -2 - b;
                    int x0 = fmaxf(0, floorf(fminf(X[0], fminf(X[1], X[2])))), x1 = fminf(S, ceilf(fmaxf(X[0], fmaxf(X[1], X[2]))));
                    int y0 = fmaxf(0, floorf(fminf(Y[0], fminf(Y[1], Y[2])))), y1 = fminf(S, ceilf(fmaxf(Y[0], fmaxf(Y[1], Y[2]))));
                    for (int y = y0; y < y1; y++) for (int x = x0; x < x1; x++) {
                        float px = x+.5f, py = y+.5f;
                        float a = ((X[1]-px)*(Y[2]-py)-(X[2]-px)*(Y[1]-py))*A, c = ((X[2]-px)*(Y[0]-py)-(X[0]-px)*(Y[2]-py))*A, d = 1-a-c;
                        if (a < 0 || c < 0 || d < 0) continue;
                        float w = 1/(a*I[0]+c*I[1]+d*I[2]); int o = y*S+x; if (w < z[o]) { z[o] = w; id[o] = shows; } } } } }
        for (int i = 0; i < S * S; i++) { if (id[i] >= 0) share[e*blocks+id[i]] += .25f/(S*S); else if (id[i] <= -2) backs[e*blocks-id[i]-2] += .25f/(S*S); else if (i / S > S/2 + 1) holes[e] += .25f/(S*S); }
    }
    free(z); free(id);
}
"""


def looker(_kept=[]):
    if not _kept:
        d = Path(tempfile.mkdtemp())
        (d / "look.c").write_text(LOOK_C)
        subprocess.run(["cc", "-O3", "-march=native", "-ffast-math", "-shared", "-fPIC", str(d / "look.c"), "-o", str(d / "look.so"), "-lm"], check=True)
        _kept.append(ctypes.CDLL(str(d / "look.so")))
    return _kept[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("spec", type=Path)
    ap.add_argument("--slot", help="the track's folder, trk009 on")
    ap.add_argument("--out", type=Path, help="write the folder's files here instead")
    ap.add_argument("--preview", type=Path, help="a map of it")
    ap.add_argument("--no-texturepack", action="store_true")
    a = ap.parse_args()
    if not (a.slot or a.out):
        ap.error("--slot or --out")
    spec = json.loads(a.spec.read_text(encoding="utf-8"))
    c = Canyon(spec)
    c.build()
    out = a.out or bt.pick_slot(a.slot)
    c.write(out, spec["name"], f"build_canyon_track.py:{a.spec.name}")
    if not a.no_texturepack:
        c.write_textures(TEXPACK_DIR)
    if a.preview:
        c.preview(a.preview)
    rd = c.road
    y = rd.pos[:, 1]
    grade = np.abs(rd.fwd[:, 1] / np.hypot(rd.fwd[:, 0], rd.fwd[:, 2]))
    print(f"[BUILD] {spec['name']}: {rd.length:.0f} m, {c.count} blocks, {rd.n} slices; height {y.min():.0f} to {y.max():.0f} m, "
          f"steepest {grade.max():.0%}; least radius {1 / np.abs(rd.curve).max():.0f} m; {len(c.hairpins)} hairpins")
    print(f"[BUILD] texture blocks, most by picture: {c.texblocks.most_used()}")
    wide = np.array(c.drive)
    print(f"[BUILD] open snow to drive on: {(wide > 5).any(0).mean():.0%} of the lap, {wide[wide > 5].mean():.0f} m wide on average; {c.solids} trees and signs to hit")
    print(f"[BUILD] track memory {c.arena:.0%}, texture blocks {len(c.texblocks.rows)}, objects {sum(map(len, c.things))}; written to {out}")


if __name__ == "__main__":
    raise SystemExit(main())
