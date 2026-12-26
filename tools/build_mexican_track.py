#!/usr/bin/env python3
"""Build Raceway #4, the Mexican desert, from a drawn route: tools/tracks/raceway_4.json.

    python3 tools/build_mexican_track.py tools/tracks/raceway_4.json --slot trk015
    python3 tools/build_mexican_track.py tools/tracks/raceway_4.json --out build/r4/try --preview build/r4/map.png

It is Raceway #3's builder (build_desert_track.py) for a mountain: some 520 m up in a widening
spiral and down again.  What is its own:

  - the road goes over itself (Road.decks): on those slices there is no land at all, only the
    deck, and a bridge of the renderer's stands under it (mexican_props.py).  Two passes far
    over each other are no neighbours to each other (Land.elsewhere);
  - no ridge hides what is far.  The game's own land is a narrow strip, and everything past it,
    the whole mountain down to the desert, is the renderer's (mexican_land.py), drawn however far;
  - splits under the open sky, with rock, houses or pools between their roads, and one whose
    second road runs straight on and turns by a right angle (its slices are then crossed at a
    slant: Road.slant);
  - a lake at the end of that road, with nothing before it;
  - a rock to fly over behind the canyon jump, and one in a short cut's way: solid, and told to
    the opponents by the nodes' masks (split_masks).
"""
import argparse
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_canyon_track as base  # noqa: E402
import build_desert_track as desert  # noqa: E402
import build_track as bt  # noqa: E402
import mexican_land  # noqa: E402
import mexican_props  # noqa: E402
from build_canyon_track import NODES, PER_BLOCK, TEXPACK_DIR, UP, WHOLE, Thing, blur, noise, tree, unit  # noqa: E402
from build_desert_track import (  # noqa: E402
    BANK, BRIDGE, CACTUS, CACTUS_BACK, CLIFF, COVE, KINDS, LEDGE, MESA, OPEN, RUNOFF, SLOPE, STREAM, TOWN, VERGE, VISTA, Own, smooth)

T = base.Tuning
T.leak = 1.0                     # nothing is raised to hide what is far: the mountain is drawn there
SIDES = ("left", "right")
Own.fall_high[1] = (23.0,)
Own.wide_turn = 11.0              # the lake lies open right after the corner
# How far each kind of side runs out before the renderer's land takes over, metres.
desert.STRIP = tuple({VISTA: 1.4, COVE: 5.0, RUNOFF: 62.0}.get(k, w) for k, w in enumerate(desert.STRIP))      # the rail by the road: a look down past it
REACH = {CLIFF: 40.0, MESA: 44.0, SLOPE: 44.0, BANK: 40.0, OPEN: 48.0, VERGE: 58.0, VISTA: 44.0, TOWN: 78.0, RUNOFF: 140.0, BRIDGE: 30.0, COVE: 104.0}
LAKE_BED = 3.2                   # under its level
WATERS = {"sand": 1, "clear": 2}   # the river's picture, a bit of it changed: the renderer knows each by its hash (kWaterPictures)
POOL = .45                       # the pools' and the brook's water, under the road beside them
BED = 1.0                        # the pools' sand, the same way: a car can drive through
FORD = .14                       # ... and over the road where they cross it


class Road(desert.Road):
    def __init__(self, spec):
        self.spec = spec
        self.pos, self.slice_of, crests = base.route(spec)
        n = self.n = len(self.pos)
        self.spacing = spec["length_m"] / n
        away = self.away = lambda s: (np.arange(n) - s + n // 2) % n - n // 2
        flat = np.zeros(n)                                   # 1 where the road may not lean
        for lv in spec.get("levels", []):                    # one height from here to there
            a, z = self.slice_of(lv["from"]), self.slice_of(lv["to"])
            d = np.maximum(0, np.abs(away((a + z) // 2)) - (z - a) / 2)
            self.pos[:, 1] += (lv["height"] - self.pos[:, 1]) * (1 - smooth(d / 14))
        for q in spec.get("steady", []):                     # one even climb from here to there, nowhere a dip
            a, z = self.slice_of(q["from"]), self.slice_of(q["to"])
            y = self.pos[:, 1]
            y[a:z + 1] = np.linspace(y[a], y[z], z - a + 1)
            for s in (a, z):                                 # rounded where it begins and ends
                i = np.arange(s - 12, s + 13)
                y[i] += (blur(y, 5)[i] - y[i]) * (1 - smooth(np.abs(i - s) / 12))
            y[a:z + 30] = np.minimum(np.maximum.accumulate(y[a:z + 30]), y[z + 40])
        for q in spec.get("brows", []):
            c = self.slice_of(q["at"])
            crests = [*crests, c]
            d = away(c) * self.spacing
            y = self.pos[c, 1] + np.where(d < 0, d * q["up"], -d * q["down"])
            t = np.where(d < 0, -d / q["before"], d / q["after"])
            self.pos[:, 1] += (y - self.pos[:, 1]) * (1 - smooth(np.clip((t - .55) / .9, 0, 1)))
        self.gaps = []
        for g in spec["gaps"]:
            a = round((self.slice_of(g["at"]) - Own.gap / 2) / PER_BLOCK) * PER_BLOCK
            z = a + Own.gap
            self.gaps.append((a, z, g))
            before, after = (round(x / self.spacing) for x in g["level"])
            self.straighten(a - before, z + after, self.pos[a + 3, 1], 30)
            flat[a - before:z + after] = 1
        self.streams = []
        for st in spec["streams"]:
            s = self.slice_of(st["at"])
            self.streams.append((s, st))
            flat[np.abs(away(s)) < 9] = 1
        for a, z, g in self.gaps:                            # the ramps
            for lip, way in ((a, -1), (z, 1)):
                d = way * away(lip) * self.spacing
                self.pos[:, 1] += np.where(d >= 0, g["height"] * np.clip(1 - d / Own.ramp, 0, 1) ** 2, 0)
            self.pos[a:z + 1, 1] = np.linspace(self.pos[a, 1], self.pos[z, 1], z - a + 1)
        for s, st in self.streams:
            self.pos[:, 1] -= .55 * np.exp(-(np.abs(away(s)) * self.spacing / 15.0) ** 2)
        self.fwd = unit(np.roll(self.pos, -1, 0) - np.roll(self.pos, 1, 0))
        self.flat = unit(np.cross(UP, self.fwd))
        step = np.linalg.norm(np.roll(self.pos, -1, 0) - self.pos, axis=1)
        self.length, self.step = step.sum(), step.mean()
        a = np.arctan2(self.fwd[:, 0], self.fwd[:, 2])
        turn = (np.roll(a, -2) - np.roll(a, 2) + math.pi) % (2 * math.pi) - math.pi
        self.curve = blur(turn / (4 * self.step), 1.5)
        self.bridge, self.on_bridge, self.decks = None, np.zeros(n, bool), []
        for (low, high), over in zip(self.crossings(), spec["overpasses"]):
            a, z = high - over["half"][0], high + over["half"][1]
            self.on_bridge[a:z + 1] = True
            self.decks.append((a, z, low))
        self.off, self.split_side, self.slant = np.zeros(n), np.zeros(n, int), np.ones(n)
        self.split, self.cover, self.splits = np.zeros(n // PER_BLOCK, bool), np.zeros(n // PER_BLOCK, int), []
        self.style = {}
        for sp in spec["splits"]:
            b, m = round(self.slice_of(sp["from"]) / PER_BLOCK), sp["blocks"]
            s = np.arange(m * PER_BLOCK + 1)
            if "corner" in sp:                               # straight on, then a right angle: as far out at that slice as it goes
                c = sp["corner"]
                o = np.interp(s, (2, c, s[-1] - 2), (0, 1, 0))
                q = np.concatenate([np.zeros(12), o, np.zeros(12)])
                o = np.convolve(q, (k := np.exp(-(np.arange(-6, 7) / 1.9) ** 2)) / k.sum(), "same")[12:-12]
                o[[0, 1, -1, -2]] = 0
                o *= sp["offset"] / o.max()
            else:
                turn = sp.get("turn", 20)
                o = sp["offset"] * smooth(s / turn) * smooth((s[-1] - s) / turn)
            at = b * PER_BLOCK + s
            self.off[at] = o
            self.split_side[at] = side = SIDES.index(sp["side"])
            self.slant[at] = np.sqrt(1 + (np.gradient(o) / self.step) ** 2)
            self.split[b:b + m] = True
            self.splits.append((b, m, side))
            for k in range(b, b + m):
                self.style[k] = sp
            flat[b * PER_BLOCK - 4:(b + m) * PER_BLOCK + 5] = 1
        level = 1 - np.clip(blur(flat, 3) * 1.6 - .3, 0, 1)
        self.bank = np.radians(blur(np.clip(-self.curve * 330, -6.0, 6.0), 3)) * level
        u0 = np.cross(self.fwd, self.flat)
        c, s = np.cos(self.bank)[:, None], np.sin(self.bank)[:, None]
        self.right, self.normal = c * self.flat + s * u0, -s * self.flat + c * u0
        r = spec["road"]
        self.half = blur(np.full(n, float(r["half"])) + 1.0 * np.clip(np.abs(self.curve) * 60, 0, 1), 4)
        self.wall = self.half + r["shoulder"]
        self.in_tunnel = np.zeros(n, bool)
        self.gap = np.zeros(n, bool)
        for a, z, _ in self.gaps:
            self.gap[a + 1:z] = True
        self.lips = [x for a, z, _ in self.gaps for x in (a, z)] + list(crests)
        self.crests = list(crests)
        self.med = np.zeros(n, bool)
        self.out = [self.wall + np.where(self.split_side == k, self.off + self.wall * (self.slant - 1), 0) for k in (0, 1)]
        self.pebbles = self.pebble_steps()
        self.snow = self.sand_depth()

    def pebble_steps(self):
        """None: the asphalt goes on under the water."""
        return np.zeros(self.n // 2, int)

    def crossings(self):
        """Where the road goes over itself: the slices of the lower pass and the higher one."""
        n, P = self.n, self.pos[:, [0, 2]]
        near = np.linalg.norm(P[:, None] - P[None], axis=2)
        out = []
        for i, j in zip(*np.nonzero(near < self.spacing * .75)):
            if j - i > 60 and n - (j - i) > 60:
                k = next((q for q in out if abs(q[0] - i) < 8 and abs(q[1] - j) < 8), None)
                if k is None:
                    out.append([i, j, near[i, j]])
                elif near[i, j] < k[2]:
                    k[:] = i, j, near[i, j]
        pairs = [(int(i), int(j)) if self.pos[i, 1] < self.pos[j, 1] else (int(j), int(i)) for i, j, _ in out]
        return sorted(pairs, key=lambda q: q[1])

    def across(self, s):
        """As Raceway #3's, the second road as wide as a slice cuts it."""
        o, h, w, k = self.off[s], self.half[s], self.wall[s], self.slant[s]
        a1, a2 = min(h, o / 2), min(w, o / 2)
        b1, b2 = max(o - h * k, o / 2), max(o - w * k, o / 2)
        return a1, a2, b2, b1, (b1 + o + h * k) / 2, o + h * k

    def style_at(self, s):
        return self.style.get(s % self.n // PER_BLOCK, {}).get("between", "rock")


class Land(desert.DesertLand):
    def __init__(self, road, seed):
        rd = self.road = road
        self.seed = seed
        n = rd.n
        self.kind = [np.full(n, SLOPE), np.full(n, SLOPE)]
        self.raised, self.reach_of = [np.zeros(n), np.zeros(n)], {}
        far = [np.zeros(n), np.zeros(n)]
        for st in road.spec["stretches"]:                    # a later one goes over an earlier one, a side at a time
            a, b = road.slice_of(st["from"]), road.slice_of(st["to"])
            idx = np.arange(a, b if b > a else b + n) % n
            for side, name in enumerate(SIDES):
                if name in st:
                    self.kind[side][idx] = KINDS.index(st[name])
                    self.raised[side][idx] = st.get("raise", {}).get(name, 0)
                    far[side][idx] = st.get("reach", {}).get(name, 0)
        for a, b, side, name in road.spec["places"]:
            side = SIDES.index(side)
            self.kind[side][np.arange(a, b)] = KINDS.index(name)
            self.raised[side][np.arange(a, b)] = far[side][np.arange(a, b)] = 0
        for a, z, _ in rd.decks:
            for k in (0, 1):
                self.kind[k][a - 3:z + 4] = VISTA
                self.kind[k][a:z + 1] = BRIDGE
                far[k][a - 3:z + 4] = 24
        self.lake = None
        if "lake" in road.spec:
            lk = road.spec["lake"]
            s, d = rd.splits[lk["split"]][0] * PER_BLOCK + lk["from_split"], lk["out"]
            at = rd.pos[s] + rd.flat[s] * d
            at = at + np.array([lk.get("shift", (0, 0))[0], 0, lk.get("shift", (0, 0))[1]])      # east, north
            self.lake = base.Lake(at[[0, 2]], math.radians(lk["turn"]), dict(level=rd.pos[s, 1] - lk["under"], size=lk["size"]), seed + 9)
        self.lakes = []
        self.own_reach = np.stack([np.where(far[k] > 0, far[k], np.vectorize(lambda x: REACH.get(x, 44.0))(self.kind[k])) for k in (0, 1)])
        self.rise = [np.zeros(n), np.zeros(n)]
        self.raised = [blur(r, 3) for r in self.raised]
        self.room()
        self.shape()

    def elsewhere(self, i, of):
        rd = self.road
        out = np.where(np.abs(rd.pos[of, 1] - rd.pos[i, 1]) > 38, 1e6, 0.0)
        lk = rd.spec.get("lake")
        if lk:                                               # the short cut runs askew before the lake: it is no neighbour of its own land
            b, m, _ = rd.splits[lk["split"]]
            a = b * PER_BLOCK
            if a <= i < a + m * PER_BLOCK + 8:
                out[(np.arange(len(of)) >= rd.n) & (of >= a) & (of <= a + m * PER_BLOCK)] = 1e6
        for b, m, _ in rd.splits:                            # nor a village street, whose ends run askew
            a, z = b * PER_BLOCK, (b + m) * PER_BLOCK
            if rd.style_at(a) == "houses" and a - 4 <= i <= z + 4:
                out[(of >= a - 4) & (of <= z + 4)] = 1e6
        return out[None]

    def canyons(self, side, p):
        super().canyons(side, p)
        for a, z, g in self.road.gaps:
            p[a + 1:z, 7, 1] = self.road.pos[a, 1] - g["deep"] + 5

    def streams(self, side, sign, edge, p):
        rd = self.road
        self.water = {}
        for q, (s, st) in enumerate(rd.streams):             # the lake's outlet: level with it, off the edge on the other side
            level = self.water[q] = rd.pos[s, 1] + FORD
            for k in range(s - 6, s + 7):
                away = abs(k - s) * rd.step
                for node in range(0, 3 if side == SIDES.index(st["side"]) else NODES):
                    p[k, node, 1] = min(p[k, node, 1], level - .40 + max(0, away - 5.0) ** 1.5 * .06)

    def shape(self):
        super().shape()
        rd, n = self.road, self.road.n
        for side, sign in ((0, -1), (1, 1)):
            p = self.nodes[side]
            deck = np.nonzero(rd.on_bridge)[0]
            for s in deck:                                   # nothing beside a bridge
                for k in range(2, NODES):
                    p[s, k] = p[s, 1] + sign * rd.flat[s] * .05 * k - UP * (.5 + .1 * k)
            if self.lake is not None and side == 1:
                lk = self.lake
                near = [s for s in range(n) if np.hypot(*(rd.pos[s][[0, 2]] - lk.at)) < max(lk.size) * 1.4 + 160 and abs(rd.pos[s, 1] - lk.level) < 12 and not rd.on_bridge[s]]
                for s in near:
                    for k in range(1, NODES):
                        off = float(lk.outside(p[s, k, 0], p[s, k, 2]))
                        p[s, k, 1] = self.basin(off, p[s, k, 1])
            if side == 1 and "falls" in rd.spec:             # the brook's bed, under the falls and on to the lake
                w = rd.spec["falls"]
                b0 = rd.splits[w["split"]][0] * PER_BLOCK
                for s in range(b0 + min(w["slices"]) - 4, b0 + w["brook_to"] + 1):
                    p[s, 1, 1] = min(p[s, 1, 1], rd.pos[s, 1] - 1.0)
            self.profile[side] = np.stack([sign * ((p - rd.pos[:, None]) * rd.flat[:, None]).sum(-1), p[..., 1] - rd.pos[:, 1][:, None]], -1)

    def basin(self, off, y):
        """The land's height made a basin round the lake: a beach, and its bed."""
        lv = self.lake.level
        if off < 0:
            return lv - min(-off * .22, LAKE_BED)
        if off < 26:
            most = lv + off * .10 + max(off - 6, 0) ** 1.6 * .12
            return min(y, most) if y > lv else lv + min(off * .06, .4)
        return y


class Mexican(desert.Desert):
    line_lift = .04                  # flat on it, a road that twists shows through its own lines

    def __init__(self, spec):
        self.spec = spec
        self.road = Road(spec)
        self.land = Land(self.road, spec["seed"])
        self.pictures = base.Pictures(bt.resolve_base_slot(spec["base"]))
        self.fall_picture = len(self.pictures.entries)
        self.pictures.entries.append(("FALL", 64, 64, desert.fall_texels()))
        self.water_picture = {}
        for name, bit in WATERS.items():
            _, w, h, raw = self.pictures.entries[STREAM]
            self.water_picture[name] = len(self.pictures.entries)
            self.pictures.entries.append((name.upper()[:4], w, h, bytes([raw[0] ^ bit]) + raw[1:]))
        self.own = desert.OwnPictures(self.pictures)
        self.count = spec["blocks"]
        self.boxes = []

    def climate(self, s):
        return "red"

    def open_view(self, s):
        return np.ones(len(s), bool)

    def land_quad(self, side, k):
        make = super().land_quad(side, k)
        rd = self.road
        return lambda s, length: None if k >= 1 and rd.on_bridge[s] and rd.on_bridge[(s + length) % rd.n] else make(s, length)

    def rock_quad(self, v0, v1, turned=False):
        """What stands between two roads: rock, or bare ground where it is houses or pools."""
        make = super().rock_quad(v0, v1, turned)

        def other(s, length):
            pic, uv, surf = make(s, length)
            style = self.road.style_at(s)
            return (pic if style == "rock" else self.own["ground_red"]), uv, desert.DIRT if style != "rock" else surf      # a car drives between the houses, and into the pool
        return other

    def islands_stop(self, b):
        return self.road.style_at(b * PER_BLOCK) == "rock"

    def dress(self, b, add):
        """And sand run out over the asphalt from its edges, further at some places than at others."""
        out = super().dress(b, add)
        rd, n = self.road, self.road.n
        for s in range(b * PER_BLOCK, (b + 1) * PER_BLOCK):
            if not any(c[0] <= s < c[1] for c in self.spec.get("creep", [])):
                continue
            e = (s + 1) % n
            sg = 1 if rd.split_side[s] else -1
            # Each edge of the asphalt: where the dirt ends, which way the road lies, and how wide the road is there.
            edges = [(lambda q, k=k: (-1, 1)[k] * rd.out[k][q], 1 - 2 * k, k) for k in (0, 1)]
            if rd.split[b]:
                between = lambda q: max(0.0, rd.across(q)[2] - rd.across(q)[1])
                if between(s) + between(e) > .2:
                    edges += [(lambda q: sg * rd.across(q)[1], -sg, 2), (lambda q: sg * rd.across(q)[2], sg, 3)]
            if all(len(c) > 2 for c in self.spec["creep"] if c[0] <= s < c[1]):      # "between": only from the pool's shore
                edges = edges[2:]
            ford = self.ford_at(s)
            for edge, way, k in edges:
                if k == 3 and ford and s in (ford - 1, ford):
                    continue                                 # the brook runs there
                i = []
                for q, inner in ((s, 0), (e, 0), (e, 1), (s, 1)):
                    at = np.array([[q * rd.step, 0.0, 700.0 * k]])
                    far = 4.2 + 1.5 * noise(at, 24.0, 301)[0] + 5.5 * smooth(np.clip(noise(at, 58.0, 302)[0] * 2.2 - .35, 0, 1))
                    if k > 1:
                        far *= .35 + .65 * min(1.0, between(q) / 4)      # the island's points
                    fade = min(1.0, min(min(abs(q - c[0]), abs(c[1] - q)) for c in self.spec["creep"]) / 6)
                    if k == 3 and ford:
                        fade = min(fade, max(0, abs(q - ford) - 1) / 3)
                    x = edge(q) + way * (max(.8, far * fade) if inner else -.5 if k < 2 else -min(.5, between(q) / 2))
                    i.append(add(rd.pos[q] + rd.right[q] * x + rd.normal[q] * .07, float(np.clip(self.road_sun[q] * .97, .1, 1))))
                u = (s % 4) / 4
                out += base.polygon(i, self.texblocks(self.own["creep_red"], (u, 1 - desert.INSET, u + .25, 1 - desert.INSET, u + .25, desert.INSET, u, desert.INSET), 4), True)
        return out

    def ford_at(self, s):
        """The slice where the brook crosses this split's second road, or 0."""
        w = self.spec["falls"]
        b, m, _ = self.road.splits[w["split"]]
        return b * PER_BLOCK + w["ford"] if b * PER_BLOCK <= s <= (b + m) * PER_BLOCK else 0

    def shore(self, s, far):
        """The sand between two roads round their pool, from the first road's edge (or, far, the second's): how far it slopes,
        and how deep to, under the road."""
        rd = self.road
        _, a2, b2 = rd.across(s)[:3]
        wide = max(0.0, b2 - a2)
        at = np.array([[s * rd.step, 0.0, 900.0 + 500 * far]])
        run = 10.5 + 4.5 * noise(at, 34.0, 411)[0] + 2.0 * noise(at, 15.0, 412)[0]
        if far and self.ford_at(s) and abs(s - self.ford_at(s)) < 4:      # the brook has cut its way
            run *= .4 + .15 * abs(s - self.ford_at(s))
        return min(.32 * wide, run), BED * float(smooth(np.clip((wide - 4) / 14, 0, 1)))

    def water_line(self, s, far):
        """How far from the road's edge the pool begins, or None where it is dry."""
        run, deep = self.shore(s, far)
        return run * POOL / deep if deep > POOL + .03 else None

    def island(self, sg, t, up):
        rock = super().island(sg, t, up)
        rd = self.road

        def at(s):
            style = rd.style_at(s)
            if style == "rock":
                return rock(s)
            _, a2, b2 = rd.across(s)[:3]
            wide = max(0.0, b2 - a2)
            if style == "pools":
                run, deep = self.shore(s, t > .5) if t != .5 else (wide / 2, self.shore(s, 0)[1] * 1.06)
                return rd.pos[s] + rd.flat[s] * sg * (b2 - run if t > .5 else a2 + run) - UP * deep, float(np.clip(self.road_sun[s] * .97, .1, 1))
            run = min(t * wide, 2.2) if t < .5 else max(t * wide, wide - 2.2) if t > .5 else wide / 2
            y = min(.35, .05 * wide)
            return rd.pos[s] + rd.flat[s] * sg * (a2 + run) + UP * y, float(np.clip(self.road_sun[s] * .97, .1, 1))
        return at

    # -- what stands on it -------------------------------------------------

    def scenery(self):
        """The game's own things: what a car can hit, and the water.  The rest are the renderer's models (mexican_props.py)."""
        rng = np.random.default_rng(self.spec["seed"])
        self.things = [[] for _ in range(self.count)]
        put = lambda s, t: self.things[(s % self.road.n) // PER_BLOCK].append(t)
        self.boxes, self.wet = [], []
        self.drive = self.land.limit
        self.gantry(put)
        self.waters(put)
        self.growth(put, rng)
        self.rocks(put, rng)
        self.signs(put)
        self.lip_boards(put)

    def boulder(self, at, size, seed, light, climate):
        t = base.boulder(at, size, seed, self.texblocks, light, self.own["rock_red"])
        top = self.texblocks(self.own["rock_red"], (0, .5, .25, .25, .5, .5, .5, .5))
        snow = {i for key, i in self.texblocks.at.items() if isinstance(key, tuple) and key[0] == base.SNOW}
        t.q = [(*q[:4], top if q[4] in snow else q[4], q[5]) for q in t.q]
        return t

    def growth(self, put, rng):
        """The game's own cacti, which a car knocks down: on the ground it can drive on."""
        rd, land = self.road, self.land
        for b in range(self.count):
            for _ in range(rng.poisson(1.3 if rd.pos[b * PER_BLOCK, 1] < 260 else .4)):
                s, side = b * PER_BLOCK + int(rng.integers(8)), int(rng.integers(2))
                W = self.drive[side][s]
                if land.kind[side][s] not in (OPEN, VERGE) or W < 9 or rd.on_bridge[s]:
                    continue
                d = rng.uniform(4.5, W - 1)
                h = rng.uniform(3.2, 5.2)
                t = tree(land.ground(side, s, d) - UP * .2, CACTUS if rng.random() < .5 else CACTUS_BACK, h, h * .5, rng.uniform(0, 6.28), self.texblocks, self.lit(side, s, d))
                t.solid = 1
                put(s, t)

    def big_rock(self, put, s, x, size, seed, light=.95, long=1.0):
        """A rock in a road's way, x metres to the right of the first road's middle: its block, and what the opponents know of it.
        long: so many times as long along the road, on from the side a car comes to first, and down the road with it."""
        rd = self.road
        r, f = rd.flat[s], unit(rd.fwd[s] * [1, 0, 1])
        at = rd.pos[s] + r * x
        level = lambda d: float(np.interp(d, (np.arange(-6, 7)) * rd.step, [rd.pos[(s + k) % rd.n, 1] for k in range(-6, 7)])) - at[1]
        on = lambda d: -size + (d + size) * long
        rock = self.boulder(at + UP * size * .18, size, seed, light, "red")
        if long != 1:
            ways = [float((p - at) @ f) for p in rock.v]
            rock.v = [p + f * (on(d) - d) + UP * level(on(d)) for p, d in zip(rock.v, ways)]
        put(s, rock)
        a, z, parts = on(-size * .74), on(size * .74), max(1, round(long * 1.2))
        half = (z - a) / parts / 2
        for k in range(parts):                               # boxes end to end, each as high as the road is there
            d = a + half * (2 * k + 1)
            self.boxes.append((at + f * d + UP * (level(d) if long != 1 else 0), r, f, size * .74, half, size * .95))
        for q in range(s - max(1, math.ceil(size / rd.step)), s + max(1, math.ceil(on(size) / rd.step)) + 1):
            self.in_way.setdefault(q % rd.n, []).append((x - size - 1.0, x + size + 1.0))

    def rocks(self, put, rng):
        rd, land = self.road, self.land
        self.in_way = {}
        for b in range(self.count):
            for _ in range(rng.poisson(.45)):
                s, side = b * PER_BLOCK + int(rng.integers(8)), int(rng.integers(2))
                if land.kind[side][s] in (BRIDGE, VISTA, TOWN, RUNOFF, COVE) or rd.gap[s] or rd.on_bridge[s]:
                    continue
                size = rng.uniform(.7, 2.2)
                d = self.drive[side][s] + size + .9 + rng.uniform(0, 4)
                if d + 2 > land.reach[side][s] or abs(land.ground(side, s, d + 1)[1] - land.ground(side, s, d - 1)[1]) > 2.4:
                    continue
                put(s, self.boulder(land.ground(side, s, d) - UP * .3 * size, size, int(rng.integers(1 << 30)), self.lit(side, s, d), "red"))
        for q in self.spec["rocks"]:
            s = rd.gaps[0][1] + q["past_jump"] if "past_jump" in q else rd.splits[q["split"]][0] * PER_BLOCK + q["slice"]
            x = q.get("across", 0.0) + (rd.off[s] * (1 if rd.split_side[s] else -1) if q.get("second") else 0)
            self.big_rock(put, s, x, q["size"], q.get("seed", 5), long=q.get("long", 1.0))
        lk = self.spec["lake"]
        a = rd.splits[lk["split"]][0] * PER_BLOCK
        for s in range(a + self.spec["splits"][lk["split"]]["corner"] - 1, a + rd.splits[lk["split"]][1] * PER_BLOCK):      # the lake is no road
            self.in_way.setdefault(s, []).append((rd.out[1][s] + 1.0, rd.out[1][s] + 90))

    # -- the water ---------------------------------------------------------

    def ribbon(self, put, rows, light=.95, kind="sand"):
        """Water between two lines of points: rows of (left, right), a thing every few of them."""
        block = self.texblocks(self.water_picture[kind], (0, 0, 1, 0, 1, 1, 0, 1))
        near = lambda p: int(np.argmin(((self.road.pos - p) ** 2).sum(1)))
        for i in range(0, len(rows) - 1, 5):
            t = Thing((rows[i][0] + rows[i][1]) / 2)
            for a, z in zip(rows[i:i + 6], rows[i + 1:i + 6]):
                t.quad([a[0], z[0], z[1], a[1]], block, light, True)
            put(near(t.at), t)

    def waters(self, put):
        """The fall in its two streams; the brook under it, to the lake and over the short cut to the pools; the lake, and its way out over the road."""
        rd, land, blocks = self.road, self.land, self.texblocks
        lk = land.lake
        w = self.spec["falls"]
        b0 = rd.splits[w["split"]][0] * PER_BLOCK
        level = rd.pos[b0 + 10, 1] - POOL
        f = lambda s: unit(rd.fwd[s] * [1, 0, 1])
        out = lambda s, x: rd.pos[s] * [1, 0, 1] + rd.flat[s] * x
        for q in w["slices"]:
            self.fall(put, b0 + q)
        # Along the foot of the rock, to the lake.
        a, z = b0 + min(w["slices"]) - 3, b0 + w["brook_to"]
        rows = []
        for s in range(a, z + 1):
            t = (s - a) / (z - a)
            x0, x1 = rd.out[1][s] + 1.0, rd.out[1][s] + land.strip[1][s] + 4.0
            narrow = min(1, (s - a) / 3)
            rows.append((out(s, x1 - (x1 - x0) * max(narrow, .2)) + UP * level, out(s, x1) + UP * level))
        self.ribbon(put, rows)
        # Over the short cut, between the falls.
        s = self.ford = b0 + w["ford"]
        side = 1 if rd.split_side[s] else -1
        o, wide = rd.off[s], rd.wall[s] * rd.slant[s]
        run, deep = self.shore(s, 1)                         # down the sand into the pool
        down = [(o - wide - d, 5.5 + .5 * d, max(rd.pos[s, 1] - deep * d / run + .08, level - .05)) for d in np.linspace(0, run * .7, 5)[1:]]
        rows = [(out(s, side * x) - f(s) * h, out(s, side * x) + f(s) * h) for x, h in ((o + wide + 9, 7.0), (o + wide, 5.5), (o, 5.0), (o - wide, 5.5), *((x, h) for x, h, _ in down))]
        ys = (level, rd.pos[s, 1] + .07, rd.pos[s, 1] + .07, rd.pos[s, 1] + .07, *(y for _, _, y in down))
        rows = [(p + UP * y, q + UP * y) for (p, q), y in zip(rows, ys)]
        self.ribbon(put, rows, kind="clear")
        self.wet.append((rd.pos[s, 1] + .07, [r[0] for r in rows[1:4]] + [r[1] for r in rows[3:0:-1]]))
        # The pools.
        rows = []
        for s in range(b0 + 5, b0 + rd.splits[w["split"]][1] * PER_BLOCK - 5):
            _, a2, b2 = rd.across(s)[:3]
            if b2 - a2 > 4:
                rows.append((out(s, side * (a2 + .5)) + UP * level, out(s, side * (b2 - .5)) + UP * level))
        self.ribbon(put, rows)
        wet = [(s, self.water_line(s, 0), self.water_line(s, 1)) for s in range(b0, b0 + rd.splits[w["split"]][1] * PER_BLOCK)]
        wet = [(s, rd.across(s)[1] + p, rd.across(s)[2] - q) for s, p, q in wet if p is not None]
        self.shallows = level, [out(s, side * p) for s, p, _ in wet] + [out(s, side * q) for s, _, q in wet[::-1]]
        # The lake.
        cell, most = 16.0, max(lk.size) * 1.35
        block = blocks(self.water_picture["sand"], (0, 0, 1, 0, 1, 1, 0, 1))
        for i in range(int((lk.at[0] - most) // cell), int((lk.at[0] + most) // cell) + 1):
            for j in range(int((lk.at[1] - most) // cell), int((lk.at[1] + most) // cell) + 1):
                g = np.linspace(0, cell, 5)
                gx, gz = np.meshgrid(i * cell + g, j * cell + g)
                if (lk.outside(gx, gz) > 7).all():
                    continue
                P = lambda u, v: np.array([(i + u) * cell, lk.level, (j + v) * cell])
                t = Thing(P(.5, .5))
                t.quad([P(0, 1), P(1, 1), P(1, 0), P(0, 0)], block, .85, True)
                put(int(np.argmin(np.hypot(rd.pos[:, 0] - t.at[0], rd.pos[:, 2] - t.at[2]) + 1e3 * (np.abs(rd.pos[:, 1] - lk.level) > 20))), t)
        # Its way out: over the road, over the edge, and down the mountain.
        s, st = rd.streams[0]
        up = SIDES.index(st["side"])
        sg = 1 if up else -1
        y = land.water[0]
        ground = lambda p: max(self.drops()[0].ground(p[0], p[2]) + .5, -1e3)
        rows, now = [], y
        self.fall(put, s, .5)                                # from its own fall, in a cove by the road
        reach = np.concatenate([[land.profile[up][s][3][0]], np.arange(rd.out[up][s] + 4, -230, -6.0)])
        for i, x in enumerate(reach):
            h = Own.stream_half * (.62 + .12 * math.sin(i * 1.3))
            p = out(s, sg * x) + f(s) * (0 if x > -14 else 5 * math.sin((x + 14) / 23))
            if x < -rd.wall[s] - 2:
                d = -x - rd.wall[s]
                e = land.ground(1 - up, s, d)[1] + .35 if d < land.reach[1 - up][s] - 2 else ground(p)
                now = min(now - .05, e)
            rows.append((p - f(s) * h + UP * now, p + f(s) * h + UP * now))
        self.ribbon(put, rows, kind="clear")
        near = [r for r, x in zip(rows, reach) if abs(x) < 15]
        self.wet.append((y, [r[0] for r in near] + [r[1] for r in near[::-1]]))

    def fall(self, put, s, wide=.38):
        """One stream of the fall, over its cove's rock (as Raceway #3's)."""
        rd, land = self.road, self.land
        half, k0, k1 = Own.fall_wide * wide, 1, 5
        face, lines = Thing(land.nodes[1][s][k0]), []
        for m in (-1, 0, 1):
            t = abs(m) * half / rd.step
            at = [land.nodes[1][s][k] * (1 - t) + land.nodes[1][s + m][k] * t for k in range(k0, k1)]
            x = [(p - rd.pos[s]) @ rd.flat[s] for p in at]
            line = []
            for i, p in enumerate(at):
                lie = min(x[i], min(x[i:]) + 1.8 * (i / (len(at) - 1)) ** 2) - .6
                line.append(p + rd.flat[s] * (lie - x[i]) + UP * (.3 if i == len(at) - 1 else -.4 if i == 0 else 0))
            lines.append(line[::-1])
        came = np.concatenate([[0], np.cumsum([np.linalg.norm(b - a) for a, b in zip(lines[1], lines[1][1:])])])
        came = np.round(came / came[-1] * 8) / 8
        for m in (0, 1):
            for i in range(len(lines[0]) - 1):
                v0, v1 = came[i], came[i + 1]
                face.quad([lines[m][i], lines[m + 1][i], lines[m + 1][i + 1], lines[m][i + 1]], self.texblocks(self.fall_picture, (m / 2, v0, .5 + m / 2, v0, .5 + m / 2, v1, m / 2, v1)), 1.0, True)
        put(s, face)

    # -- the renderer's own ------------------------------------------------

    def stand(self, s, side, d):
        """Where a thing stands: `side` left or right, d metres past the wall line of the road on it; or between the roads of a
        split ("between"), d of the way over (0 to 1).  And the yaw that has its front to the road."""
        rd = self.road
        if side == "between":
            sg = 1 if rd.split_side[s] else -1
            _, a2, b2 = rd.across(s)[:3]
            return rd.pos[s] + rd.flat[s] * sg * (a2 + (b2 - a2) * d) + UP * .3, self.facing(s, sg)
        k = SIDES.index(side)
        return self.land.ground(k, s, d), self.facing(s, 1 if k else -1)

    def facing(self, s, sg):
        z = self.road.flat[s] * sg
        return math.degrees(math.atan2(-z[0], z[2]))

    def floor(self, p):
        """The land's height at a place, as near as the mountain's grid has it."""
        m = self.drops()[0]
        i, j = round((p[0] - m.x0) / m.cell), round((p[2] - m.z0) / m.cell)
        return m.game[j, i] if m.known[j, i] else m.h[j, i]

    def plants(self, rng, taken):
        """Shrubs on the high land and cacti in the low desert, some of the other among each, in clumps, off the ground a car drives on."""
        rd, land, m = self.road, self.land, self.drops()[0]
        low = (("saguaro_a", .17), ("saguaro_b", .15), ("saguaro_c", .08), ("organ_pipe", .13), ("prickly_pear", .12), ("barrels", .08), ("agave", .05), ("bush", .12), ("sage", .10))
        high = (("bush", .36), ("sage", .33), ("agave", .11), ("yucca", .07), ("prickly_pear", .05), ("saguaro_b", .04), ("barrels", .04))
        out = []
        P = rd.pos[:, [0, 2]]
        lk = land.lake
        for s in range(rd.n):
            if rd.on_bridge[s]:
                continue
            for side, sg in ((0, -1), (1, 1)):
                for near in [True] * rng.poisson(.9) + [False] * rng.poisson(1.7):
                    W = self.drive[side][s]
                    d = rng.uniform(1.4, W + 9) if near else W + 1.6 + (118 - W) * rng.random() ** 1.7
                    if land.kind[side][s] == TOWN and d < 60 and rng.random() < .6:
                        continue
                    p = rd.pos[s] + rd.flat[s] * sg * (rd.out[side][s] + d) + rd.fwd[s] * rng.uniform(-3, 3)
                    if noise(p[None] * [1, 0, 1], 31.0, 555)[0] < rng.uniform(-.9, .3):
                        continue
                    gap = np.hypot(P[:, 0] - p[0], P[:, 1] - p[2]) - rd.wall
                    j = int(gap.argmin())
                    if gap[j] < 2.5 or abs(((j - s + rd.n // 2) % rd.n) - rd.n // 2) > 40 and gap[j] < 30:
                        continue
                    if d < land.reach[side][s] - 4:
                        a, z = land.ground(side, s, d - 1), land.ground(side, s, d + 1)
                        q = land.ground(side, s, d)
                        p = q
                        steep = abs(z[1] - a[1]) / 2
                    else:
                        i, k = (p[0] - m.x0) / m.cell, (p[2] - m.z0) / m.cell
                        if not (2 < i < m.X.shape[1] - 3 and 2 < k < m.X.shape[0] - 3):
                            continue
                        near = m.h[int(k) - 1:int(k) + 3, int(i) - 1:int(i) + 3]
                        steep = np.ptp(near) / (3 * m.cell)
                        p = p * [1, 0, 1] + UP * (m.ground(p[0], p[2]) - .05)
                    if steep > .85 or any(math.hypot(p[0] - x, p[2] - z) < r + 1 for x, z, r in taken) or lk.outside(p[0], p[2]) < 9:
                        continue
                    if any(math.hypot(*(p - q)[[0, 2]]) < 1.4 for _, q, _, _ in out[-14:]):
                        continue
                    share = smooth(np.clip((p[1] - 150) / 260, 0, 1))
                    kinds = high if rng.random() < share else low
                    r, kind = rng.random() * sum(x for _, x in kinds), None
                    for kind, x in kinds:
                        r -= x
                        if r < 0:
                            break
                    if d < W + 1.2:                              # what a car may drive through
                        kind = "sage" if rng.random() < .55 else "bush"
                    if steep > .5 and kind not in ("bush", "sage", "agave", "barrels"):
                        kind = "sage"
                    out.append((kind, p, rng.uniform(0, 360), rng.uniform(.72, 1.25)))
        return out

    def beyond(self, out):
        """props.txt: the mountain, the bridges, the houses, the plants, the mist over the desert."""
        spec = self.spec
        folder = base.ROOT / "assets" / "objects" / spec["props"]["folder"]
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.nfm"):
            old.unlink()
        made = np.concatenate([np.clip(np.round(p["c"]), 0, 255)[::3] for p in self.parts[:40:4]]).mean(0)
        lines = [f"# {spec['name']}: tools/build_mexican_track.py's", "made " + " ".join(f"{v:.2f}" for v in made)]
        for kind in ("rock", "ground"):
            make, side, _ = self.own.makers[f"{kind}_red"]
            make(side).convert("RGB").save(folder / f"{kind}_red.png", compress_level=6)
        lines += self.drops()[0].write(folder, "near", ("rock_red.png", "ground_red.png"))
        lines += ["mist " + " ".join(map(str, m)) for m in spec["mists"]]
        more, boxes = mexican_props.build(self, folder)
        (out / "props.txt").write_text("\n".join(lines + more) + "\n")
        return boxes

    def split_masks(self, data):
        """A rock in the way is no road either."""
        out = bytearray(super().split_masks(data))
        rd = self.road
        at0 = len(out) - 36 * rd.n
        for s, ways in self.in_way.items():
            left, right = (rd.out[k][s] + self.land.edge[k][s] for k in (0, 1))
            mask = self.masks.get(s, 0xFFFF)
            for bit in range(16):
                x0, x1 = (-left + (15 - bit + e) / 16 * (left + right) for e in (0, 1))
                if any(max(0, min(x1, b) - max(x0, a)) > .5 * (x1 - x0) for a, b in ways):
                    mask &= ~(1 << bit)
            struct.pack_into("<H", out, at0 + 36 * s + 12, mask or 0xFFFF)
        return bytes(out)

    def write(self, out, name, label):
        super().write(out, name, label)
        lk = self.land.lake
        ring = np.linspace(0, 2 * math.pi, 73)[:-1]
        reach = lk.radius(ring) + 5.0                        # its shore, a little out: a car on the beach is over the water's level anyway
        shore = np.stack([lk.at[0] + np.cos(ring) * reach, lk.at[1] + np.sin(ring) * reach], 1)
        with open(out / "ground.txt", "a") as f:
            f.write(f"shallows {self.shallows[0]:.2f} " + " ".join(f"{v:.1f}" for p in self.shallows[1] for v in (p[0], p[2])) + "\n")
            f.write(f"lake {lk.level:.2f} " + " ".join(f"{v:.1f}" for v in shore.ravel()) + "\n")

    def write_textures(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        for raw, make, side, small in self.pictures.own.values():
            make(side).save(folder / f"{small}_{base.fnv(raw):08x}.png", compress_level=6)

    # -- the mountain ------------------------------------------------------

    def drops(self):
        if not hasattr(self, "_drops"):
            self._drops = [mexican_land.Mountain(self)]
        return self._drops

    def look(self, eyes, size=112):
        """As the canyon's, with the mountain between the road's legs in the way of what is behind it."""
        lumps = self.drops()[0].lumps()
        count, tris = self.count, self.triangles
        real, land = tris()
        parts = self.parts
        try:
            self.triangles = lambda: (real + [t for _, t in lumps], land + [2 * len(t) for _, t in lumps])
            self.parts = parts + [dict(v=np.array([c]), main=1) for c, _ in lumps]
            self.count = count + len(lumps)
            out, holes = super().look(eyes, size)
        finally:
            del self.triangles
            self.parts, self.count = parts, count
        self.backs = self.backs[:, :count]
        return out[:, :count], holes


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("spec", type=Path)
    ap.add_argument("--slot", help="the track's folder, trk009 on")
    ap.add_argument("--out", type=Path, help="write the folder's files here instead")
    ap.add_argument("--preview", type=Path, help="a map of it")
    ap.add_argument("--map-only", action="store_true", help="no looking, nothing written but the map")
    ap.add_argument("--no-texturepack", action="store_true")
    a = ap.parse_args()
    spec = json.loads(a.spec.read_text(encoding="utf-8"))
    c = Mexican(spec)
    rd = c.road
    y = rd.pos[:, 1]
    grade = rd.fwd[:, 1] / np.hypot(rd.fwd[:, 0], rd.fwd[:, 2])
    print(f"[BUILD] {spec['name']}: {rd.length:.0f} m, {c.count} blocks, {rd.n} slices; height {y.min():.0f} to {y.max():.0f} m, "
          f"up {grade.max():.0%}, down {-grade.min():.0%}; least radius {1 / np.abs(rd.curve).max():.0f} m")
    print(f"[BUILD] gaps {[(g[0], g[1]) for g in rd.gaps]}, crests {rd.crests}, bridges {rd.decks}, splits {[(b * 8, (b + m) * 8) for b, m, _ in rd.splits]}, streams {[s for s, _ in rd.streams]}")
    if a.map_only:
        c.light()
        c.drops()[0].picture(a.preview)
        return
    if not (a.slot or a.out):
        ap.error("--slot or --out")
    c.build()
    out = a.out or bt.pick_slot(a.slot)
    c.write(out, spec["name"], f"build_mexican_track.py:{a.spec.name}")
    if not a.no_texturepack:
        c.write_textures(TEXPACK_DIR)
    if a.preview:
        c.drops()[0].picture(a.preview)
    print(f"[BUILD] texture blocks, most by picture: {c.texblocks.most_used()}")
    print(f"[BUILD] track memory {c.arena:.0%}, texture blocks {len(c.texblocks.rows)}, objects {sum(map(len, c.things))}, to hit {c.solids}; written to {out}")


if __name__ == "__main__":
    raise SystemExit(main())
