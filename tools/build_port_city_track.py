#!/usr/bin/env python3
"""Build Raceway #5, the port city, from a drawn route: tools/tracks/raceway_5.json.

    python3 tools/build_port_city_track.py tools/tracks/raceway_5.json --slot trk016
    python3 tools/build_port_city_track.py tools/tracks/raceway_5.json --out build/r5/try --preview build/r5/map.png

It is Raceway #4's builder (build_mexican_track.py) for a city.  What is its own:

  - the game's track is the street alone: its asphalt, its pavements, and a skirt down past them.  The ground beyond, the coast,
    the houses, all of it is the renderer's (port_city_land.py, port_city_props.py), and the houses hide what is far;
  - the sea is the game's own deep water (ground.txt's "sea"), as Atlantica's;
  - a split's second road can lie higher or lower than the first (Road.lift): one goes over an old dock by two jumps and an
    island between them, another passes under the first road's bridge;
  - the houses' shadows lie on the streets.
"""
import argparse
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np
from scipy.interpolate import LinearNDInterpolator

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_canyon_track as base  # noqa: E402
import build_desert_track as desert  # noqa: E402
import build_mexican_track as mexican  # noqa: E402
import build_track as bt  # noqa: E402
import make_port_city_textures as art  # noqa: E402
import port_city_land  # noqa: E402
import port_city_lanes  # noqa: E402
import port_city_props  # noqa: E402
import port_city_bridge  # noqa: E402
import port_city_sewer  # noqa: E402
from build_canyon_track import INSET, NODES, PER_BLOCK, ROW_AT, ROWS, TEXPACK_DIR, UP, WHOLE, Blocks, Thing, blur, polygon, unit  # noqa: E402
from build_desert_track import DIRT, PAVED, SCENERY, Own, smooth  # noqa: E402

KINDS = ("street", "avenue", "bars", "park", "quay", "yard", "shed", "hill", "bridge", "sewer", "cut")
STREET, AVENUE, BARS, PARK, QUAY, YARD, SHED, HILL, DECK, SEWER, CUT = range(len(KINDS))
WALK = (3.7, 3.7, 3.7, 3.7, 4.6, 7.0, 8.0, 2.8, 1.0, 5.2, 2.4)         # pavement, driven on, past the parking lane: by kind
SIDES = ("left", "right")
desert.SHADE[:], desert.SUNLIT[:] = (138, 126, 118), (232, 246, 255)      # B G R: the shade has the sky's blue, the sun is warm
base.Tuning.grade_smooth = 7.0
Own.haze = {"": (178, 200, 214, 60, 62), "w": (166, 176, 184, 72, 70)}
BANK_HIGH = 1.4                   # m: the sewer's sloped sides, over its floor where they end (WALK: how wide they are)
SEA_BED = -2.6                    # what a car falls to in the dock: the sea is drawn over it


class Road(mexican.Road):
    def __init__(self, spec):
        self.spec = spec
        self.pos, self.vertex, _ = base.route(spec)
        n = self.n = len(self.pos)
        self.spacing = spec["length_m"] / n
        away = self.away = lambda s: (np.arange(n) - s + n // 2) % n - n // 2
        self.drawn = np.array([[p[0], -p[1]] for p in spec["path"]], float)
        self.at_vertex = np.array([self.vertex(p) for p in spec["path"]])
        # The drawing on the ground: one scale, and what the bends' opening moved each point by.
        q = self.pos[self.at_vertex][:, [0, 2]]
        a, b = self.drawn - self.drawn.mean(0), q - q.mean(0)
        self.scale = (a * b).sum() / (a * a).sum()
        self.shift = q.mean(0) - self.scale * self.drawn.mean(0)
        self.moved = q - (self.scale * self.drawn + self.shift)
        self.before = self.pos.copy()
        for led in spec.get("led_round", []):
            self.lead(led)
        # Up and down by itself only out of the city; one height by the port.
        arc = np.arange(n) * self.spacing
        roll = np.sin(arc / spec["length_m"] * 2 * math.pi * 23 + .7) * 1.9 + np.sin(arc / spec["length_m"] * 2 * math.pi * 37)
        roll *= 1 - np.exp(-(np.minimum(arc, spec["length_m"] - arc) / 160.0) ** 2)
        wild = np.zeros(n)
        for p, z in spec["roll"]:
            wild[self.slice_at(p):self.slice_at(z)] = 1
        self.wild = blur(wild, 14)
        self.pos[:, 1] -= roll * (1 - np.clip(self.wild, 0, 1))
        self.before[:, 1] -= roll * (1 - np.clip(self.wild, 0, 1))
        flat = np.zeros(n)                                   # 1 where the road may not lean
        self.on_bridge = np.zeros(n, bool)
        self.bridges = []
        for br in spec["bridges"]:
            a, z = (q if isinstance(q, int) else self.slice_at(q) for q in (br["from"], br["to"]))
            if br["name"] == "suspension":
                self.straighten(a - 6, z + 6, self.pos[(a + z) // 2, 1], 26)
            flat[a - 6:z + 7] = 1
            self.on_bridge[a:z + 1] = True
            self.bridges.append((br["name"], a, z))
        for cl in spec.get("climbs", []):                    # up to a bridge and down again, steepest beside it: a car hops there
            s, (t0, t1) = np.arange(n), cl["top"]
            up = np.where(s < t0, np.clip((s - cl["from"]) / (t0 - cl["from"]), 0, 1) ** cl["power"][0],
                          np.where(s > t1, np.clip((cl["to"] - s) / (cl["to"] - t1), 0, 1) ** cl["power"][1], 1.0))
            self.pos[:, 1] += cl["high"] * up
        port_city_sewer.heights(self)
        self.gaps = []
        for g in spec["gaps"]:
            a = self.slice_at(g["at"]) - g["slices"] // 2
            z = a + g["slices"]
            self.gaps.append((a, z, g))
            before, after = (round(x / self.spacing) for x in g["level"])
            self.straighten(a - before, z + after, self.pos[a + 2, 1], 22)
            flat[a - before:z + after] = 1
        for a, z, g in self.gaps:                            # the ramps
            for lip, way in ((a, -1), (z, 1)):
                d = way * away(lip) * self.spacing
                self.pos[:, 1] += np.where(d >= 0, g["height"] * np.clip(1 - d / Own.ramp, 0, 1) ** 2, 0)
            self.pos[a:z + 1, 1] = np.linspace(self.pos[a, 1], self.pos[z, 1], z - a + 1)
        self.streams, self.bridge, self.decks = [], None, []
        self.off, self.split_side, self.slant = np.zeros(n), np.zeros(n, int), np.ones(n)
        self.lift, self.lift2, self.raise_ = np.zeros(n), np.zeros(n), np.zeros(n)
        self.gap2, self.dock, self.jumps2 = np.zeros(n, bool), np.zeros(n, bool), []
        self.split, self.cover, self.splits, self.style = np.zeros(n // PER_BLOCK, bool), np.zeros(n // PER_BLOCK, int), [], {}
        for sp in spec["splits"]:
            b, m = round(self.slice_at(sp["from"]) / PER_BLOCK), sp["blocks"]
            s = np.arange(m * PER_BLOCK + 1)
            o = sp["offset"] * smooth(s / sp["turn"]) * smooth((s[-1] - s) / sp["turn"])
            if "bulge" in sp:                                # round an island
                u0, u1, more = sp["bulge"]
                o += more * np.sin(math.pi * np.clip((s - u0) / (u1 - u0), 0, 1)) ** 2
            at = b * PER_BLOCK + s
            if "straight" in sp:
                o = self.straight_on(at, o, sp)
            self.off[at] = o
            self.split_side[at] = side = SIDES.index(sp["side"])
            self.slant[at] = np.sqrt(1 + (np.gradient(o) / self.spacing) ** 2)
            self.split[b:b + m] = True
            self.splits.append((b, m, side))
            for k in range(b, b + m):
                self.style[k] = sp
            flat[at[0] - 4:at[-1] + 5] = 1
            if "raise" in sp:                                # the first road over the second's roundabout
                u0, u1, d0, d1 = sp["raise"]
                self.raise_[at] = sp["high"] * smooth((s - u0) / (u1 - u0)) * smooth((d1 - s) / (d1 - d0))
                self.pos[at, 1] += self.raise_[at]
                self.lift[at] = -self.raise_[at]
            if "jumps" in sp:
                self.dock[at] = True
                up = np.zeros(len(s))
                for j0, j1 in sp["jumps"]:                   # a ramp on both sides of each, so that a car goes up off either lip
                    up = np.maximum(up, ramp(np.maximum(np.maximum(j0 - s, s - j1), 0) * self.spacing, sp["high"], sp["steep"]))
                self.lift[at] = self.lift2[at] = up
                for j0, j1 in sp["jumps"]:
                    self.gap2[at[0] + j0 + 1:at[0] + j1] = True
                    self.jumps2.append((at[0] + j0, at[0] + j1, sp))
        self.fwd = unit(np.roll(self.pos, -1, 0) - np.roll(self.pos, 1, 0))
        self.flat = unit(np.cross(UP, self.fwd))
        step = np.linalg.norm(np.roll(self.pos, -1, 0) - self.pos, axis=1)
        self.length, self.step = step.sum(), step.mean()
        a = np.arctan2(self.fwd[:, 0], self.fwd[:, 2])
        turn = (np.roll(a, -2) - np.roll(a, 2) + math.pi) % (2 * math.pi) - math.pi
        far = np.full(n, 4 * self.step)                      # (its slices are longer where it is led round)
        for led in spec.get("led_round", []):
            a_, z_ = led["from"] - 2, led["to"] + 3
            far[a_:z_] = (np.roll(step, 2) + np.roll(step, 1) + step + np.roll(step, -1))[a_:z_]
        self.curve = blur(turn / far, 1.5)
        level = 1 - np.clip(blur(flat, 3) * 1.6 - .3, 0, 1)
        most = 1.6 + 4.0 * np.clip(self.wild, 0, 1)
        self.bank = np.radians(blur(np.clip(-self.curve * 330, -most, most), 3)) * level
        u0 = np.cross(self.fwd, self.flat)
        c, s = np.cos(self.bank)[:, None], np.sin(self.bank)[:, None]
        self.right, self.normal = c * self.flat + s * u0, -s * self.flat + c * u0
        r = spec["road"]
        self.half = blur(np.full(n, float(r["half"])) + 1.0 * np.clip(np.abs(self.curve) * 60, 0, 1), 4)
        thin = self.thin = np.ones(n)                        # how wide it is, of what it is elsewhere
        for wd in spec.get("widths", []):
            thin = self.thin = np.minimum(thin, np.interp(np.arange(n), wd["at"], wd["wide"], left=1, right=1))
        port_city_sewer.where(self)
        thin = self.thin = np.minimum(thin, self.sewer_thin)
        self.half = self.half * thin
        self.wall = self.half + r["shoulder"] * thin
        self.in_tunnel, self.med = np.zeros(n, bool), np.zeros(n, bool)
        # Between two roads: past `solid` the land stops a car, from the first road's edge to `inner` metres out; what is
        # past that is driven on, on the second road's level (the roundabout, beside the overpass).
        self.solid, self.inner, self.rounds = np.zeros(n, bool), np.zeros(n), []
        for b, m, _ in self.splits:
            sp, at = self.style[b], np.arange(b * PER_BLOCK, (b + m) * PER_BLOCK + 1)
            for k in at:
                a2, b2 = self.across(k)[1:3]
                self.inner[k], self.solid[k] = b2, b2 - a2 > NOSE
            if "open" in sp:
                o0, o1, taper = sp["open"]
                k = at - at[0]
                t = np.clip(np.maximum(o0 + taper - k, k - (o1 - taper)) / taper, 0, 1)      # 0: open, 1: not
                a2 = np.array([self.across(q)[1] for q in at])
                self.inner[at] = np.where(t < 1, a2 + BESIDE + (self.inner[at] - a2 - BESIDE) * t, self.inner[at])
                self.rounds.append((b, m, sp, self.round_of(b, m, sp)))
        self.gap = np.zeros(n, bool)
        for a, z, _ in self.gaps:
            self.gap[a + 1:z] = True
        self.lips = [x for a, z, _ in self.gaps for x in (a, z)]
        self.crests = []
        self.out = [self.wall + np.where(self.split_side == k, self.off + self.wall * (self.slant - 1), 0) for k in (0, 1)]
        self.pebbles, self.snow = np.zeros(n // 2, int), [np.zeros(n // 2, int)] * 2
        self.W = np.zeros((2, n))
        self.lanes = port_city_lanes.Lanes(self)

    def lead(self, led):
        """The road from slice `from` to slice `to` led another way: through these places of the world (x, z), at even steps."""
        a, z = led["from"], led["to"]
        P = self.pos
        if "corners" in led:
            self.pos[a:z + 1] = port_city_sewer.lead(P, a, z, led["corners"])
            return
        ends = [P[a - 2], P[a - 1], P[a]], [P[z], P[z + 1], P[z + 2]]
        p = np.array([q[[0, 2]] for q in ends[0]] + [list(q) for q in led["line"]] + [q[[0, 2]] for q in ends[1]], float)
        t = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1) ** .5)])
        from scipy.interpolate import CubicSpline
        q = CubicSpline(t, p)(np.linspace(t[2], t[-3], 2000))
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        m = z - a
        # The steps grow from the road's own to as long as they must be, and back.
        w = 1 + 0 * np.arange(m) + led.get("ease", 1.0) * np.sin(math.pi * (np.arange(m) + .5) / m) ** .5
        lo, hi = 0.0, 50.0
        for _ in range(60):
            k = (lo + hi) / 2
            lo, hi = (k, hi) if (self.spacing + k * (w - 1)).sum() < s[-1] else (lo, k)
        at = np.concatenate([[0], np.cumsum(self.spacing + k * (w - 1))]) * s[-1] / (self.spacing + k * (w - 1)).sum()
        y0, y1 = P[a, 1], P[z, 1]
        u = at / s[-1]
        self.pos[a:z + 1, 0], self.pos[a:z + 1, 2] = np.interp(at, s, q[:, 0]), np.interp(at, s, q[:, 1])
        self.pos[a:z + 1, 1] = y0 + (y1 - y0) * u

    def straight_on(self, at, o, sp):
        """A short cut's offsets: from slice `straight` of the split straight on, and gently into the first road at its end."""
        sg = 1 if sp["side"] == "right" else -1
        P = self.pos[:, [0, 2]]
        way = lambda s: unit(P[(s + 1) % self.n] - P[s - 1])
        right = lambda s: np.array([way(s)[1], -way(s)[0]])
        k = sp["straight"]
        A, E = P[at[k]] + right(at[k]) * sg * o[k], P[at[-1]]
        long = np.linalg.norm(E - A)
        B, C = A + way(at[k]) * long * .40, E - way(at[-1]) * long * .33
        t = np.linspace(0, 1, 4001)[:, None]
        line = A * (1 - t) ** 3 + B * 3 * t * (1 - t) ** 2 + C * 3 * t ** 2 * (1 - t) + E * t ** 3
        o = o.copy()
        for i in range(k + 1, len(at)):                       # where each slice's own line across meets it
            d = line - P[at[i]]
            near = np.abs(d @ way(at[i])) + np.where((d @ right(at[i])) * sg < -1, 1e6, 0)
            o[i] = max(0.0, float(d[near.argmin()] @ right(at[i])) * sg)
        o[-1] = 0
        return o

    def round_of(self, b, m, sp):
        """The roundabout's island: its middle (x, z) and radius, room for a car left all round it."""
        at = np.arange(b * PER_BLOCK + sp["open"][0] + sp["open"][2], b * PER_BLOCK + sp["open"][1] - sp["open"][2] + 1)
        sg = 1 if sp["side"] == "right" else -1
        mid = b * PER_BLOCK + round((sp["bulge"][0] + sp["bulge"][1]) / 2)
        line = lambda x: np.array([(self.pos[s] + self.flat[s] * sg * x(s))[[0, 2]] for s in at])
        near, far = line(lambda s: self.inner[s]), line(lambda s: self.across(s)[2])
        best = (0, None)
        for x in np.arange(self.inner[mid], self.across(mid)[2], .5):
            c = (self.pos[mid] + self.flat[mid] * sg * x)[[0, 2]]
            r = min(np.hypot(*(near - c).T).min() - ROOM, np.hypot(*(far - c).T).min() - .5)
            if r > best[0]:
                best = (r, c)
        return best[1], best[0]

    def slice_at(self, p):
        """The slice nearest a place of the drawing, between its points too."""
        q, best = np.array([p[0], -p[1]], float), (1e9, 0)
        m = len(self.drawn)
        for i in range(m):
            a, b = self.drawn[i], self.drawn[(i + 1) % m]
            t = float(np.clip((q - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1))
            d = float(np.hypot(*(a + (b - a) * t - q)))
            s0, s1 = self.at_vertex[i], self.at_vertex[(i + 1) % m]
            if s1 < s0:
                s1 += self.n
            best = min(best, (d, round(s0 + (s1 - s0) * t) % self.n))
        return int(best[1])

    def place(self, p):
        """A place of the drawing in the world: x, z."""
        q = np.array([p[0], -p[1]], float)
        w = 1 / (((self.drawn - q) ** 2).sum(1) + 40.0) ** 1.5
        near = min(1.0, 40 / (np.sqrt(((self.drawn - q) ** 2).sum(1)).min() + 1))
        return tuple(self.scale * q + self.shift + near * (w[:, None] * self.moved).sum(0) / w.sum())

    def pixel(self, X, Z):
        return (X - self.shift[0]) / self.scale, -(Z - self.shift[1]) / self.scale

    def strip_most(self, s):
        return max(self.W[0][s], self.W[1][s])

    def second(self, s):
        return super().second(s) + UP * self.lift[s]

    def ends(self, side, s):
        """The outermost road's edge on a side: its place at its wall line."""
        sg = 1 if side else -1
        up = self.lift[s] if self.off[s] > 0 and self.split_side[s] == side else 0
        return self.pos[s] + sg * (self.right[s] * self.wall[s] + self.flat[s] * (self.out[side][s] - self.wall[s])) + UP * up


def ramp(d, high, steep):
    """How high a jump's ramp is d metres from its lip: straight for the last metres before it, then rounded off to the level road."""
    foot = high * .38                                         # the height of its rounded part
    straight = (high - foot) / steep
    return np.where(d < straight, high - steep * d, foot * np.clip(1 - (d - straight) * steep / (2 * foot), 0, 1) ** 2)


class Land:
    """What of the ground is the game's own: a pavement each side, and its skirt."""

    def __init__(self, rd):
        self.road, n = rd, rd.n
        self.lakes, self.lake = [], None
        self.kind = [np.full(n, STREET), np.full(n, STREET)]
        for st in rd.spec["stretches"]:
            a, z = (q if isinstance(q, int) else rd.slice_at(q) for q in (st["from"], st["to"]))
            i = np.arange(a, z if z > a else z + n) % n
            for k, side in enumerate(SIDES):
                if side in st:
                    self.kind[k][i] = KINDS.index(st[side])
        for k in (0, 1):
            self.kind[k][rd.sunk > .8] = CUT
            self.kind[k][rd.covered] = SEWER
            self.kind[k][rd.on_bridge] = DECK
            self.kind[k] = np.where((rd.raise_ > .3) & (rd.split_side != k), DECK, self.kind[k])      # the overpass's own side
        self.raised, self.reach = [np.zeros(n), np.zeros(n)], np.zeros((2, n))
        for k in (0, 1):
            w = np.array(WALK)[self.kind[k]] * (.35 + .65 * rd.thin)
            for _ in range(30):
                w = np.minimum(w, np.minimum(np.roll(w, 1), np.roll(w, -1)) + 1.2)
            rd.W[k] = np.minimum(w, blur(w, 1.2))
            for ap in rd.spec.get("aprons", []):             # ground beside the road to cut a corner over
                if SIDES.index(ap["side"]) == k:
                    rd.W[k] = np.maximum(rd.W[k], np.interp(np.arange(n), ap["at"], ap["wide"], left=0, right=0))
            for nr in rd.spec.get("narrow", []):
                if SIDES.index(nr["side"]) == k:
                    rd.W[k][nr["from"]:nr["to"] + 1] = nr["wide"]
        self.kerb = [blur(np.where(np.isin(self.kind[k], KERBED) & ~rd.on_bridge & ~rd.gap & ~rd.lanes.mouth[k], KERB, 0.0), .8) for k in (0, 1)]
        self.strip = [rd.W[0], rd.W[1]]
        self.shape()

    def shape(self):
        rd, n = self.road, self.road.n
        self.nodes, self.profile = np.zeros((2, n, NODES, 3)), np.zeros((2, n, NODES, 2))
        self.edge, self.limit = [None, None], np.zeros((2, n))
        self.weight = [np.zeros((len(desert.KINDS), n)) for _ in (0, 1)]
        for k, sg in ((0, -1), (1, 1)):
            W = rd.W[k]
            up = np.where(np.isin(self.kind[k], (HILL,)), -.08, np.where(self.kind[k] == DECK, .05, np.where(np.isin(self.kind[k], KERBED), .02, .14)))
            for s in range(n):
                e = rd.ends(k, s)
                p = self.nodes[k][s]
                p[0] = e
                p[1] = e + sg * rd.flat[s] * W[s] + UP * (up[s] + self.kerb[k][s] + BANK_HIGH * rd.bank_up[s])
                p[2:] = p[1] + sg * rd.flat[s] * .3 - UP * 1.5
                if rd.gap[s] or rd.gap2[s] and rd.split_side[s] == k:
                    p[:, 1] = rd.floor(s, 1) if rd.split_side[s] == k and rd.off[s] > 0 else rd.floor(s, 0)
                p[3:] = p[2] + sg * rd.flat[s] * np.arange(1, 6)[:, None] * .02
            self.profile[k] = np.stack([sg * ((self.nodes[k] - rd.pos[:, None]) * rd.flat[:, None]).sum(-1), self.nodes[k][..., 1] - rd.pos[:, 1][:, None]], -1)
            self.edge[k] = W.copy()
            self.limit[k] = np.minimum.reduce([np.roll(W, j) for j in (-1, 0, 1)])
            self.reach[k] = W + .5

    def kerb_line(self, k, s):
        """The kerb stone's upper edge."""
        p, sg = self.nodes[k][s][0], 1 if k else -1
        if self.road.bank_up[s] > 0:                          # the sewer's sloped side: straight up from its foot
            q = self.nodes[k][s][1]
            return p + (q - p) * (KERB_WIDE + .28 * self.road.bank_up[s] * self.road.W[k][s]) / self.road.W[k][s]
        return p + sg * self.road.flat[s] * KERB_WIDE + UP * self.kerb[k][s]

    def ground(self, side, s, d):
        return self.nodes[side][s][0] + (self.nodes[side][s][1] - self.nodes[side][s][0]) * d / max(self.road.W[side][s], .1)


def floor(self, s, which):
    """The height a road has at slice s, down in a gap where there is one (which: 0 the first road, 1 the second)."""
    for a, z, g in self.gaps:
        if a < s < z:
            return self.pos[a, 1] - g["deep"]
    if which and self.gap2[s]:
        return SEA_BED
    return self.pos[s, 1] + (self.lift[s] if which else 0)


Road.floor = floor


# m: how high the pavements lie over the road, how wide the kerb stone's slope is, and whose pavements have one.
KERB, KERB_WIDE, KERBED = .13, .22, (STREET, AVENUE, BARS, PARK, QUAY, CUT)
KERB_QUAD = 9                    # (land_quad: the one between the road and the pavement)
NOSE = 3.0                       # m: where two roads part, what lies between them is paving to drive over until it is so wide
BESIDE, ROOM = 1.6, 9.0          # m: the strip along an overpass that stops a car; the least room between it and a roundabout's island


class Itself(int):
    """A quad's surface, the quad told to the game as leaning the way it does.  The others lean as the first road's slice (its bends
    and crests are smoother so); told that of a second road that climbs while the first is level, the game has a car's height
    wrong by the difference over a slice: it sank into the dock's ramps, and hopped down the roundabout's hill."""


def itself(make):
    def quad(s, length):
        what = make(s, length)
        return what and (*what[:2], Itself(what[2]))
    return quad


class City(mexican.Mexican):
    line_lift = .035
    square_ways = True

    def __init__(self, spec):
        self.spec = spec
        rd = self.road = Road(spec)
        self.land = Land(rd)
        port_city_sewer.outline(rd, self.land)
        rd.lanes.build(self.land)
        self.pictures = base.Pictures(bt.resolve_base_slot(spec["base"]))
        self.own = desert.OwnPictures(self.pictures)
        self.own.makers = art.track_pictures()
        self.own.makers["stone"] = self.own.makers["concrete"]
        self.count = spec["blocks"]
        self.boxes, self.wet, self.in_way = [], [], {}
        self.coast = port_city_land.Coast(self)
        self.parts = []
        self.houses = port_city_props.plan(self)

    def as_road(self, s, surf, normal):
        return not isinstance(surf, Itself) and super().as_road(s, surf, normal)

    def lean(self, s, surf, normal, tall):
        """Ground ahead of a car whose normal is under .87 is a wall to it (0x5efdd8, sub_4a1610): no kerb is told as steep as that,
        nor a strip of no width."""
        if surf != PAVED or normal[1] >= .885 or tall >= .8:
            return normal
        if normal[1] < .8 or tall < .25:
            return self.road.normal[s]
        return unit(normal * [1, 0, 1]) * math.sqrt(1 - .885 ** 2) + UP * .885

    def climate(self, s):
        return "hill"

    def drops(self):
        return [self.coast]

    def more_eyes(self):
        return super().more_eyes() + port_city_bridge.eyes(self)

    def islands_stop(self, b):
        return True

    # -- the light -------------------------------------------------------------

    def light(self):
        """The sun on the streets, and the houses' shadows over them."""
        rd, land = self.road, self.land
        n = rd.n
        lines = [("road", np.zeros(n)), ("left", None), ("right", None)]
        out = []
        for name, _ in lines:
            k = {"left": 0, "right": 1}.get(name)
            p = rd.pos + UP * .5 if k is None else land.nodes[k][:, 1] + UP * .5
            out.append(port_city_props.sunlit(self.houses, p))
        # Three to a slice line would be steps: a little soft along the road.
        soft = [np.clip(blur(q, .8), 0, 1) for q in out]
        self.road_sun = .34 + .62 * (.5 * soft[0] + .25 * soft[1] + .25 * soft[2])
        dark = port_city_sewer.dark(rd)
        self.road_sun = self.road_sun * (1 - dark) + .10 * dark
        self.shade = np.zeros((2, n, NODES))
        for k in (0, 1):
            self.shade[k][:, 0] = .34 + .62 * (.6 * soft[0] + .4 * soft[1 + k])
            self.shade[k][:, 1] = .32 + .64 * soft[1 + k]
            self.shade[k][:, 2:] = .4
            self.shade[k][:, :2] = self.shade[k][:, :2] * (1 - dark)[:, None] + .10 * dark[:, None]
        self.second_sun = .34 + .62 * np.clip(blur(port_city_props.sunlit(self.houses, np.array([rd.second(s) for s in range(n)]) + UP * .5), .8), 0, 1)

    # -- the street ------------------------------------------------------------

    def picture_of(self, s):
        """The asphalt's picture over the pair of slices s is in."""
        rd, q = self.road, s // 2
        if rd.covered[s]:
            return "lane"
        if rd.on_bridge[s] or rd.raise_[s] > .3:
            return "road_bare"
        if rd.wild[s] > .5:
            return "road_hill"
        if q in self.zebras:
            return "street_zebra"
        r = (q * 7919 + 13) % 11
        return "street_iron" if r == 3 else f"street_{r % 3}"

    @property
    def zebras(self):
        if not hasattr(self, "_zebras"):
            rd = self.road
            bend = np.abs(rd.curve) > 1 / 60
            self._zebras = set()
            last = -99
            for s in range(rd.n):                            # on the straight before a corner
                if bend[(s + 4) % rd.n] and not bend[s] and s - last > 24 and rd.wild[s] < .1 and rd.off[s] == 0 and not rd.on_bridge[s] and rd.sunk[s] < .5:
                    self._zebras.add(s // 2)
                    last = s
        return self._zebras

    def along(self, s, length):
        """v at the near and the far end of a quad: a picture is two slices long, its bottom near."""
        near = 1 - (s % 2) / 2
        far = near - length / 2
        lift = max(0, math.ceil(-far))
        return near + lift, far + lift

    def land_quad(self, side, k):
        rd, land = self.road, self.land
        n, own = rd.n, self.own

        def make(s, length):
            e = (s + length) % n
            second = rd.off[s] > 0 and rd.split_side[s] == side
            gone = [rd.gap[x] or rd.gap2[x] and second for x in (s, e)]
            near, far = self.along(s, length)
            kind = land.kind[side][s]
            if k == 1:
                if any(gone) or rd.on_bridge[s] or rd.on_bridge[e]:
                    return None
                # Nor where a lane goes off: the skirt is scenery, a wall to whoever is over it.
                if rd.lanes.lanes and any(rd.lanes.on(*(land.nodes[side][x][1] + (land.nodes[side][e][1] - land.nodes[side][s][1]) * t + (1 if side else -1) * rd.flat[x] * .2)[[0, 2]]) for x, t in ((s, 0), (s, .33), (s, .67), (e, 0))):
                    return None
                uv = (0, near, 0, far, .125, far, .125, near)
                return own["concrete"], uv, SCENERY
            if any(gone):
                pic = "void" if second and rd.dock[s] else "quay_wall" if gone[0] != gone[1] else "road_bare"
                uv = (0, 1, 0, .5, .5, .5, .5, 1)
                return own[pic], uv if side else (*uv[6:8], *uv[4:6], *uv[2:4], *uv[0:2]), DIRT
            if kind in (YARD, SHED):
                wide = 1.0 if kind == SHED else .5
                pic, u0, u1, surf = "paving", wide, 0, PAVED
            elif kind == SEWER:
                pic, u0, u1, surf = "concrete", .85, 0, PAVED
            elif kind == HILL:
                pic, u0, u1, surf = "verge", 1 - INSET, .12, DIRT
            elif kind == DECK:
                pic, u0, u1, surf = "shoulder_bare", .25, 0, PAVED
            else:
                pic, u0, u1, surf = "pavement", .912, INSET / 4, PAVED
            if rd.lanes.mouth[side][s] and rd.lanes.mouth[side][e] and kind != DECK:      # a lane goes over it: no pavement, more of the lane
                pic, u0, u1, surf = "lane", .04, .30, PAVED
            if k == KERB_QUAD:                               # the slope up to it: the kerb stone's own picture
                u0, u1 = (1.0, .85) if kind == SEWER else (1 - INSET / 4, .918) if pic == "pavement" else (.02, .04) if pic == "lane" else (u0, u0 - .02 if u0 > .5 else u0 + .02)
            # u0 by the road, u1 outside: near left, far left, far right, near right.
            a, b = (u1, u0) if side == 0 else (u0, u1)
            return own[pic], (a, near, a, far, b, far, b, near), surf
        return make

    def road_quad(self, k, second=False):
        rd, own = self.road, self.own

        def make(s, length):
            e = (s + length) % rd.n
            near, far = self.along(s, length)
            o, i = INSET / 4, 1 - INSET / 4
            uv = (o, near, o, far, i, far, i, near) if k < 2 else (i, near, i, far, o, far, o, near)
            gone = [rd.gap[x] or second and rd.gap2[x] for x in (s, e)]
            if any(gone):
                pic = "void" if second and rd.dock[s] else "quay_wall" if gone[0] != gone[1] else "road_bare"
                return own[pic], uv, DIRT
            if k in (0, 3):
                if rd.covered[s]:
                    return own["paving"], uv, PAVED
                if rd.wild[s] > .5 and rd.off[s] == 0 and not rd.on_bridge[s] and self.land.kind[k // 2][s] == HILL:      # its lane on the picture's left
                    a, z = INSET / 4, 1 - INSET / 4
                    a, z = (z, a) if k == 0 else (a, z)
                    return own["shoulder_hill"], (a, near, a, far, z, far, z, near), PAVED
                return own["shoulder_bare"], uv, PAVED
            return own[self.picture_of(s)], uv, PAVED
        return make

    def section(self, b):
        rd, land = self.road, self.land
        cols, quads = [], []
        sun = lambda s: self.road_sun[s]

        def line(x, second=False):
            def at(s):
                q = rd.pos[s] + rd.right[s] * x(s)
                y = rd.floor(s, second)
                if rd.gap[s] or second and rd.gap2[s]:
                    return q * [1, 0, 1] + UP * y, .30
                return q + UP * (rd.lift[s] if second else 0), self.second_sun[s] if second else sun(s)
            cols.append(at)

        def side_land(side):
            nodes = {k: (lambda s, k=k: (land.nodes[side][s][k], self.shade[side][s][k])) for k in (0, 1, 2)}
            nodes["kerb"] = lambda s: (land.kerb_line(side, s), self.shade[side][s][0])
            order, between = (0, "kerb", 1, 2), (KERB_QUAD, 0, 1)
            if side == 0:
                order, between = order[::-1], between[::-1]
            for i, k in enumerate(order):
                cols.append(nodes[k])
                if i < 3:
                    quad = self.land_quad(side, between[i])
                    quads.append((len(cols) - 1, itself(quad) if between[i] == 0 or rd.bank_up[(b * PER_BLOCK):(b + 1) * PER_BLOCK].any() else quad))

        side_land(0)
        if not rd.split[b]:
            quads.append((len(cols) - 1, self.road_quad(0)))
            for k, sg in enumerate((-1, 0, 1)):
                line(lambda s, sg=sg: sg * rd.half[s])
                quads.append((len(cols) - 1, self.road_quad(k + 1)))
            side_land(1)
            return cols, quads
        sg = 1 if rd.split_side[b * PER_BLOCK + 4] else -1
        X = lambda i: (lambda s: sg * rd.across(s)[i])
        # From the first road's own side over to the second's far edge: each line, and what is painted from the last one to it.
        first = [(lambda s: -sg * rd.half[s], None), (lambda s: 0.0, self.half_road(sg, 0)), (X(0), self.half_road(sg, 1)), (X(1), self.edge_quad(False))]
        second = [(lambda s: sg * rd.inner[s], self.between(b)), (X(2), self.apron(b)), (X(3), self.edge_quad(True)), (X(4), self.plain2(X(3), X(4))), (X(5), self.plain2(X(4), X(5)))]
        steps = [(x, how, False) for x, how in first] + [(x, itself(how), True) for x, how in second]
        ends = [itself(self.road_quad(k, two)) if two else self.road_quad(k) for k, two in ((0, sg < 0), (3, sg > 0))]
        quads.append((len(cols) - 1, ends[0]))
        if sg < 0:
            steps = steps[::-1]
        for i, (x, how, two) in enumerate(steps):
            line(x, two)
            if i + 1 < len(steps):
                quads.append((len(cols) - 1, steps[i + 1][1] if sg > 0 else how))
        quads.append((len(cols) - 1, ends[1]))
        side_land(1)
        return cols, quads

    def half_road(self, sg, which):
        """The first road's half: its near one, or the one the second road leaves from."""
        rd = self.road
        k = (1 if which == 0 else 2) if sg > 0 else (2 if which == 0 else 1)
        plain = self.road_quad(k)

        def make(s, length):
            e = (s + length) % rd.n
            if which and min(rd.across(s)[0], rd.across(e)[0]) < rd.half[s] - .05:      # not all of it yet: no gutter in the middle of the road
                pic, uv, surf = plain(s, length)
                return self.own["road_bare"] if not rd.gap[s] and not rd.gap[e] else pic, uv, surf
            return plain(s, length)
        return make

    def edge_quad(self, second):
        rd = self.road

        def make(s, length):
            e = (s + length) % rd.n
            near, far = self.along(s, length)
            gone = [rd.gap[x] or second and rd.gap2[x] for x in (s, e)]
            uv = (0, near, 0, far, 1, far, 1, near)
            if any(gone):
                return self.own["void" if second and rd.dock[s] else "quay_wall" if gone[0] != gone[1] else "road_bare"], uv, DIRT
            return self.own["shoulder_bare"], uv, PAVED
        return make

    def plain2(self, line0, line1):
        """The second road's asphalt."""
        rd, plain = self.road, self.plain(line0, line1, PAVED)

        def make(s, length):
            e = (s + length) % rd.n
            pic, uv, surf = plain(s, length)
            gone = [rd.gap[x] or rd.gap2[x] for x in (s, e)]
            if any(gone):
                return self.own["void" if rd.dock[s] else "quay_wall" if gone[0] != gone[1] else "road_bare"], uv, DIRT
            return pic, uv, surf
        return make

    def between(self, b):
        """Between the two roads: paving in the point where they part; further on the land, or nothing."""
        rd = self.road

        def make(s, length):
            e = (s + length) % rd.n
            wide = [max(0.0, rd.inner[x] - rd.across(x)[1]) for x in (s, e)]
            solid = rd.solid[s] and rd.solid[e]
            if max(wide) < .05 or solid and min(wide) > 9 or max(abs(rd.lift[x]) for x in (s, e)) > .25 or rd.gap[s] or rd.gap[e]:
                return None
            near, far = self.along(s, length)
            return self.own["paving"], (0, near, 0, far, .5, far, .5, near), SCENERY if solid else PAVED
        return make

    def apron(self, b):
        """The ground round a roundabout's island, on the second road's level."""
        rd = self.road

        def make(s, length):
            e = (s + length) % rd.n
            wide = [max(0.0, rd.across(x)[2] - rd.inner[x]) for x in (s, e)]
            if max(wide) < .05:
                return None
            near, far = self.along(s, length)
            u = [w / 12 for w in wide]
            return self.own["paving"], (0, near, 0, far, u[1], far, u[0], near), PAVED
        return make

    def strips(self):
        rd, n = self.road, self.road.n
        self.light()
        blocks = self.texblocks = Blocks(self.pictures)
        self.parts = []
        SHADE, SUNLIT = desert.SHADE, desert.SUNLIT
        for b in range(self.count):
            cols, quads = self.section(b)
            width = len(cols)
            grid = [[c((b * PER_BLOCK + r) % n) for c in cols] for r in ROWS]
            v = np.array([p for row in grid for p, _ in row])
            colour = SHADE + (SUNLIT - SHADE) * np.array([l for row in grid for _, l in row])[:, None]
            # The lanes' quads, whose they are; each has its own corners.
            mine = {}
            for s in range(b * PER_BLOCK, (b + 1) * PER_BLOCK):
                for ln, _, kind, corners, own in rd.lanes.per.get(s, ()):
                    p, xt = port_city_lanes.order(corners, own)
                    u0, t0 = (math.floor(min(q[k] for q in xt) / 12 + (.5 if k == 0 else 0)) for k in (0, 1))
                    uv = [(q[0] / 12 + .5 - u0, q[1] / 12 - t0) for q in xt]
                    mine.setdefault(s, []).append((len(v), None if kind == "void" else ln.lean(corners), "void" if kind == "void" else "lane" if kind in ("lane", "flare") else "paving", uv))
                    # (its shade is soft: quads and triangles of all sizes meet here, and a hard one showed their edges)
                    light = .34 + .62 * np.mean([port_city_props.sunlit(self.houses, np.array(p) + UP * .5 + [r * math.cos(q), 0, r * math.sin(q)])
                                                 for r, m in ((0, 1), (4, 5), (8, 8)) for q in np.arange(m) * 2 * math.pi / m], 0)
                    v, colour = np.vstack([v, p]), np.vstack([colour, SHADE + (SUNLIT - SHADE) * light[:, None]])
            levels, meta, per_slice = [], [], []
            for pairs in ([(0, 4), (4, 8)], [(0, 2), (2, 4), (4, 6), (6, 8)], [(r, r + 1) for r in range(8)]):
                data = bytearray()
                for r0, r1 in pairs:
                    s = (b * PER_BLOCK + r0) % n
                    a, z, count = ROW_AT[r0] * width, ROW_AT[r1] * width, 0
                    for c, make in quads:
                        what = make(s, r1 - r0)
                        if what is None:
                            continue
                        pic, uv, surf = what
                        nl, fl, fr, nr = (uv[2 * k:2 * k + 2] for k in range(4))
                        data += polygon((z + c, z + c + 1, a + c + 1, a + c), blocks(pic, (*fl, *fr, *nr, *nl), 4 if pic == self.own["void"] else 0))
                        if r1 - r0 == 1:
                            meta.append((s, c, surf, z + c, z + c + 1, a + c + 1))
                            count += 1
                    for x in range(s, s + r1 - r0):
                        for i, lean, pic, uv in mine.get(x, ()):
                            data += polygon((i, i + 1, i + 2, i + 3), blocks(self.own[pic], tuple(q for c in uv for q in c), 4 if pic == "void" else 0))
                            if r1 - r0 == 1:
                                surf = Itself(PAVED)
                                surf.lean = lean
                                meta.append((s, -1, surf, i, i + 1, i + 2))
                                count += 1
                    if r1 - r0 == 1 and s in rd.lanes.zone and s not in mine and meta[-1][0] == s and meta[-1][2] != SCENERY:
                        data += data[-len(polygon((0, 0, 0, 0), 0)):]      # (the search takes no hint of a slice's last quad: port_city_lanes.py)
                        meta.append(meta[-1])
                        count += 1
                    if r1 - r0 == 1:
                        per_slice.append(count)
                levels.append(bytes(data))
            extra_v, extra_c, lanes, rails = [], [], bytearray(), bytearray()

            def add(p, light):
                extra_v.append(p)
                extra_c.append(SHADE + (SUNLIT - SHADE) * light)
                return len(v) + len(extra_v) - 1
            for r in range(PER_BLOCK):
                s, e = (b * PER_BLOCK + r) % n, (b * PER_BLOCK + r + 1) % n
                for a0, a1, tb, two in self.painted(s, e, rd.split[b]):
                    if rd.gap[s] or rd.gap[e] or two and (rd.gap2[s] or rd.gap2[e]):
                        continue
                    g = float(self.road_sun[s] + self.road_sun[e]) / 2
                    up = [UP * (rd.lift[x] if two else 0) + rd.normal[x] * self.line_lift for x in (s, e)]
                    i = [add(q, g) for q in (rd.pos[s] + rd.right[s] * a0 + up[0], rd.pos[s] + rd.right[s] * (a0 + .5) + up[0],
                                             rd.pos[e] + rd.right[e] * a1 + up[1], rd.pos[e] + rd.right[e] * (a1 + .5) + up[1])]
                    lanes += polygon((i[2], i[3], i[1], i[0]), blocks.raw(tb))
                for quad, uv in self.crossing(s):
                    g = float(self.road_sun[s] + self.road_sun[e]) / 2
                    i = [add(q, g) for q in quad]
                    lanes += polygon(i, blocks(self.own["crossing"], uv, 4))
                for side, sg in ((0, -1), (1, 1)):
                    if not (self.railed(side, s) and self.railed(side, e)):
                        continue
                    q = [self.land.nodes[side][x][1] - UP * .1 for x in (s, e)]
                    i = [add(q[0] + UP * 1.05, .9), add(q[1] + UP * 1.05, .9), add(q[1] - UP * .25, .6), add(q[0] - UP * .25, .6)]
                    rails += polygon(i, blocks(self.own["rail"], WHOLE, 4), True)
            if extra_v:
                v, colour = np.vstack([v, np.array(extra_v)]), np.vstack([colour, np.array(extra_c)])
            self.parts.append(dict(v=v, c=colour, levels=levels, meta=meta, lanes=bytes(lanes), rails=bytes(rails), edges=b"",
                                   width=width, main=9 * width, per_slice=per_slice))

    def crossing(self, s):
        """The paint of a crossing on slice s (raceway_5.json, "crossings"), square to its own road: its quads, far left, far right, near
        right, near left, and their picture's corners."""
        rd, out = self.road, []
        for c in self.spec.get("crossings", []):
            if c["node"] != s:
                continue
            two = c.get("second", False)
            near = range(s - 4, s + 6)
            mid = np.array([rd.second(i) if two else rd.pos[i] for i in near])
            lie = [mid[k] + rd.right[i] * x for k, i in enumerate(near) for x in np.arange(-16, 16.1, 2)]
            many = len(lie) // len(mid)
            P = np.array(lie).reshape(len(mid), many, 3)
            P = np.concatenate([P[:-1] * (1 - t) + P[1:] * t for t in (0, .25, .5, .75)]).reshape(-1, 3)
            high = LinearNDInterpolator(P[:, [0, 2]], P[:, 1])
            f = unit((mid[5] - mid[4]) * [1, 0, 1])
            r, o = np.array([f[2], 0, -f[0]]), (mid[4] + mid[5]) / 2
            n = int(c.get("wide", rd.half[s] + 3.4) / 1.1)      # bars on each side of the middle
            at = lambda x, y: (lambda q: q * [1, 0, 1] + UP * (float(high(q[0], q[2])) + .05))(o + r * x * 1.1 + f * y)
            for k in range(-n, n, 2):
                u = (k % 4) / 4
                for y0, y1, v0, v1 in ((-1.8, 0, 1, .5), (0, 1.8, .5, 0)):
                    out.append(([at(k, y1), at(k + 2, y1), at(k + 2, y0), at(k, y0)], (u, v1, u + .5, v1, u + .5, v0, u, v0)))
        return out

    def painted(self, s, e, two):
        """The lines on the road from slice s to e: each one's left edge at both, its picture, whether it is the second road's."""
        rd = self.road
        hs, he, sg = rd.half[s], rd.half[e], 1 if rd.split_side[s] else -1
        edge, middle = base.LANE_EDGE, base.LANE_MIDDLE
        if rd.covered[s] or rd.covered[e]:                     # a sewer's floor
            return []
        across = {c.get("second", False) for c in self.spec.get("crossings", []) if c["node"] == s}
        lines = [(-.25, -.25, middle, False)]
        if not (two and sg < 0):
            lines.append((-hs, -he, edge, False))
        if not (two and sg > 0):
            lines.append((hs - .5, he - .5, edge, False))
        if two:
            os_, oe, fs, fe = rd.off[s], rd.off[e], hs * rd.slant[s], he * rd.slant[e]
            far = lambda o, h: sg * (o + h) - (.5 if sg > 0 else 0)
            lines.append((far(os_, fs), far(oe, fe), edge, True))
            if min(os_, oe) > 2 * max(hs, he) + 1:
                lines.append((sg * os_ - .25, sg * oe - .25, middle, True))
                for o0, o1, w, t in ((hs, he, -1, False), (os_ - fs, oe - fe, 1, True)):
                    d = .5 if w * sg < 0 else 0
                    lines.append((sg * o0 - d, sg * o1 - d, edge, t))
        return [q for q in lines if q[3] not in across]        # no lines through a crossing

    def railed(self, side, s):
        """Where a steel rail stands: on the hill, over ground that falls away."""
        rd, k = self.road, self.land.kind[side][s]
        if rd.gap[s] or k != HILL:
            return False
        if not hasattr(self, "_rails"):
            self._rails = []
            for q, sg in ((0, -1), (1, 1)):
                p = self.land.nodes[q][:, 1] + sg * rd.flat * 9.0
                low = self.land.nodes[q][:, 1, 1] - self.coast.ground(p[:, 0], p[:, 2])
                self._rails.append(blur((low > 1.9).astype(float), 2.5) > .3)
        return bool(self._rails[side][s])

    # -- what stands on it -----------------------------------------------------

    def scenery(self):
        self.things = [[] for _ in range(self.count)]
        put = lambda s, t: self.things[(s % self.road.n) // PER_BLOCK].append(t)
        self.boxes, self.wet = [], []
        self.drive = self.land.limit
        rd = self.road
        for a, z, _ in rd.gaps:
            for k in (9, 24):
                for side in (-1, 1):
                    self.sign(put, a - k, self.own["jump"], side=side, big=1.4)
        self.lip_boards(put)
        self.gantry(put)
        port_city_sewer.streams(self, put)
        port_city_bridge.boards(self, put)

    def suspended(self, s):
        return any(name == "suspension" and a <= s <= z for name, a, z in self.road.bridges)

    def sign(self, put, s, picture, mirror=False, side=1, big=1.0):
        """As the desert's, on the pavement's outer edge."""
        nodes = self.land.nodes[1 if side > 0 else 0][s]
        keep = nodes[0].copy()
        nodes[0] = nodes[1] - side * self.road.right[s] * .8
        super().sign(put, s, picture, mirror, side, big)
        nodes[0] = keep

    def lip_boards(self, put):
        rd, blocks = self.road, self.texblocks
        ends = [(lip, way, rd.pos[lip], rd.wall[lip]) for a, z, _ in rd.gaps for lip, way in ((a, 1), (z, -1))]
        ends += [(lip, way, rd.second(lip), rd.wall[lip]) for a, z, _ in rd.jumps2 for lip, way in ((a, 1), (z, -1))]
        for a, z, _ in rd.gaps:
            if rd.off[a] > 2 * rd.wall[a]:
                ends += [(lip, way, rd.second(lip), rd.wall[lip]) for lip, way in ((a, 1), (z, -1))]
        for lip, way, p, w in ends:
            r, f = rd.right[lip], unit(rd.fwd[lip] * [1, 0, 1]) * way
            t = Thing(p - UP * 1.0 + f * .3)
            blk = blocks(self.own["hazard"], (0, 0, 4, 0, 4, 1, 0, 1))
            A, B = p - r * w - UP * .02, p + r * w - UP * .02
            t.quad([A + f * .35, B + f * .35, B + f * .35 - UP * .9, A + f * .35 - UP * .9], blk, .9, True)
            t.quad([A, B, B + f * .35, A + f * .35], blocks(self.own["concrete"], (0, 0, 3, 0, 3, .25, 0, .25)), 1.0, True)
            put(lip if way > 0 else lip - 1, t)

    def look(self, eyes, size=112):
        """With the houses in the way of what is behind them."""
        city = port_city_props.lumps(self.houses)
        real = self.coast.lumps
        try:
            self.coast.lumps = lambda: real() + city
            return super().look(eyes, size)
        finally:
            del self.coast.lumps

    # -- writing -----------------------------------------------------------------

    def beyond(self, out):
        spec = self.spec
        folder = base.ROOT / "assets" / "objects" / spec["props"]["folder"]
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.nfm"):
            old.unlink()
        if self.parts:
            made = np.concatenate([np.clip(np.round(p["c"]), 0, 255)[::3] for p in self.parts[:40:4]]).mean(0)
        else:                                                # --props: as the last build's
            made = [float(v) for v in (out / "props.txt").read_text().splitlines()[1].split()[1:]]
        lines = [f"# {spec['name']}: tools/build_port_city_track.py's", "made " + " ".join(f"{v:.2f}" for v in made), "air 800 .62 450 .8"]
        more, self.cases = port_city_props.build(self, folder)
        port_city_props.occluders(self, out, print)
        (out / "props.txt").write_text("\n".join(lines + more) + "\n")
        return []

    def write(self, out, name, label):
        desert.Desert.write(self, out, name, label)
        rd = self.road
        high = np.frombuffer((out / "simhts.dat").read_bytes(), "<f4").copy()      # the ceiling over each slice
        high[rd.covered] = port_city_sewer.HIGH
        (out / "simhts.dat").write_bytes(high.tobytes())
        text = [x for x in (out / "ground.txt").read_text().splitlines() if not x.startswith("island ")]
        text += ["island " + " ".join(f"{v:.1f}" for p in ring for v in (p[0], p[2])) for ring in self.islands()]
        (out / "ground.txt").write_text("\n".join(text) + "\n")
        lines = ["sea 0"] + rd.lanes.text(self.before_lanes()) + self.road_cells() + [
            f"width {s} {k} {rd.out[k][s] + self.land.edge[k][s]:.2f}" for k in (0, 1) for s in np.nonzero(rd.lanes.open[k])[0]] + ["case " + " ".join(f"{v:.3f}" for v in case) for case in self.cases] + ["box " + " ".join(f"{v:.3f}" for v in block) for block in self.blocks]
        lines += port_city_bridge.leaps(self)
        for a, z, sp in rd.jumps2:
            sg = 1 if sp["side"] == "right" else -1
            level = min(rd.second(a)[1], rd.second(z)[1])
            off = float(rd.off[(a + z) // 2]) * sg
            lines.append(f"pit {level:.2f} {a} {z} {rd.wall[a] + 6:.1f} {level - SEA_BED:.1f} {sp['clears']} {off:.1f}")
            # The dock's water under it.
            c = (rd.second(a) + rd.second(z)) / 2
            r, f = rd.flat[a], unit(rd.fwd[a] * [1, 0, 1])
            long = (z - a) * rd.step / 2 + 3
            ring = [c + r * x + f * y for x, y in ((-16, -long), (16, -long), (16, long), (-16, long))]
            lines.append("lake 0 " + " ".join(f"{v:.1f}" for p in ring for v in (p[0], p[2])))
        with open(out / "ground.txt", "a") as f:
            f.write("\n".join(lines) + "\n")

    def road_cells(self):
        """Where lanes go off, the road's own quads by their places too (ground.txt's cells): the game's search does not get from a
        lane's quad, which is some other slice's, to the road's beside it, and a corner of a car it finds no ground under is in a wall."""
        out, zone = [], self.road.lanes.zone
        for p in self.parts:
            many = {}
            for m in p["meta"]:
                s, c, surf = m[:3]
                i = many[s] = many.get(s, -1) + 1
                if s not in zone or c < 0 or surf == SCENERY:
                    continue
                q = port_city_lanes.order([tuple(p["v"][k][[0, 2, 1]]) for k in (m[3], m[5] - 1, m[5], m[4])])
                out.append(f"cell {s} {i} " + " ".join(f"{v:.3f}" for x in q for v in (x[0], x[2])))
        return out

    def before_lanes(self):
        """How many polygons each slice has that are not a lane's."""
        many = [k for p in self.parts for k in p["per_slice"]]
        return [k - len(self.road.lanes.per.get(s, ())) for s, k in enumerate(many)]

    def split_masks(self, data):
        """The opponents keep to the first road where the second one jumps: they took it for a way round the warehouse's cases."""
        out, rd = bytearray(super().split_masks(data)), self.road
        at0 = len(out) - 36 * rd.n
        for s in np.nonzero(rd.dock)[0]:
            k = at0 + 36 * s + (27 if rd.split_side[s] else 23)      # how wide the asphalt is on that side: as it was made, the one road's
            out[k] = data[k]
        for k in (0, 1):                                     # a lane goes off: the game keeps a car within these; ground.txt's islands stop it
            for s in np.nonzero(rd.lanes.open[k])[0]:
                struct.pack_into("<i", out, at0 + 36 * int(s) + (0x20 if k else 0x1c), rd.lanes.far(int(s)) << 16)
        return bytes(out)

    def islands(self):
        """What stands between two roads and stops a car: closed lines."""
        rd, out = self.road, []
        for b, m, side in rd.splits:
            sg, near, far = 1 if side else -1, [], []
            for s in range(b * PER_BLOCK, (b + m) * PER_BLOCK + 1):
                if rd.solid[s]:
                    near.append(rd.pos[s] + rd.flat[s] * sg * rd.across(s)[1])
                    far.append(rd.pos[s] + rd.flat[s] * sg * rd.inner[s])
            out.append(near + far[::-1])
        for _, _, _, (c, r) in rd.rounds:
            out.append([np.array([c[0] + (r + .25) * math.cos(a), 0, c[1] + (r + .25) * math.sin(a)]) for a in np.linspace(0, 2 * math.pi, 41)[:-1]])
        return out

    def write_textures(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        for raw, make, side, small in self.pictures.own.values():
            make(side).save(folder / f"{small}_{base.fnv(raw):08x}.png", compress_level=6)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("spec", type=Path)
    ap.add_argument("--slot", help="the track's folder, trk009 on")
    ap.add_argument("--out", type=Path, help="write the folder's files here instead")
    ap.add_argument("--preview", type=Path, help="a map of it")
    ap.add_argument("--map-only", action="store_true", help="no looking, nothing written but the map")
    ap.add_argument("--props", action="store_true", help="only what stands beside the road, in a track already built")
    ap.add_argument("--no-texturepack", action="store_true")
    a = ap.parse_args()
    spec = json.loads(a.spec.read_text(encoding="utf-8"))
    c = City(spec)
    rd = c.road
    y = rd.pos[:, 1]
    grade = rd.fwd[:, 1] / np.hypot(rd.fwd[:, 0], rd.fwd[:, 2])
    climb = np.maximum(np.diff(np.append(y, y[0])), 0).sum()
    print(f"[BUILD] {spec['name']}: {rd.length:.0f} m, {c.count} blocks, {rd.n} slices; height {y.min():.0f} to {y.max():.0f} m, {climb:.0f} m of climbing, "
          f"up {grade.max():.0%}, down {-grade.min():.0%}; least radius {1 / np.abs(rd.curve).max():.0f} m")
    print(f"[BUILD] gaps {[(g[0], g[1]) for g in rd.gaps]}, jumps {[(g[0], g[1]) for g in rd.jumps2]}, bridges {rd.bridges}, splits {[(b * 8, (b + m) * 8) for b, m, _ in rd.splits]}")
    print(f"[BUILD] {len(c.houses)} houses")
    if a.preview:
        c.coast.picture(a.preview, c.houses)
    if a.map_only:
        return
    if not (a.slot or a.out):
        ap.error("--slot or --out")
    out = a.out or bt.pick_slot(a.slot)
    if a.props:
        c.beyond(out)
        return
    c.build()
    c.write(out, spec["name"], f"build_port_city_track.py:{a.spec.name}")
    if not a.no_texturepack:
        c.write_textures(TEXPACK_DIR)
    print(f"[BUILD] texture blocks, most by picture: {c.texblocks.most_used()}")
    print(f"[BUILD] track memory {c.arena:.0%}, texture blocks {len(c.texblocks.rows)}, objects {sum(map(len, c.things))}, to hit {c.solids}; written to {out}")


if __name__ == "__main__":
    raise SystemExit(main())
