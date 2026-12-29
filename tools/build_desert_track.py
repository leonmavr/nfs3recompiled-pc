#!/usr/bin/env python3
"""Build the desert track (Raceway #3) from a drawn route: tools/tracks/raceway_3.json.

    python3 tools/build_desert_track.py tools/tracks/raceway_3.json --slot trk014
    python3 tools/build_desert_track.py tools/tracks/raceway_3.json --out /tmp/try --preview /tmp/map.png

It works as Raceway #2's builder does (build_canyon_track.py, whose land, looking and
writing it uses): one land round the road, ridges that hide what is far, every block's
list what can really be seen from it.  What is its own:

  - two climates, either side of the deep canyon the road jumps twice: dry (red strata,
    cacti) and Mediterranean (ochre rock, fallen needles, pines);
  - gaps: the road's own columns go down to the canyon's floor between two lips, each a
    ramp whichever way it is driven.  The .col's nodes stay up at the lips' height, and
    ground.txt's "pit" has a car that fell put back before the jump (native_ground.cpp);
  - splits: a second road beside the first, inside the same slices.  Its offset grows from
    nothing, an island of rock stands up between the two, and both go through the cliff in
    tunnels of bare rock.  ground.txt's "island" is that rock's outline;
  - streams over the road, from falls in a cove of the cliff: ground.txt's "stream";
  - a bridge: past the deck's edge there is no ground at all down to the canyon's floor,
    and its arches are a model a block long (make_arch_bridge.py), drawn on a card.
"""
import argparse
import json
import math
import re
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_canyon_track as base  # noqa: E402
import build_track as bt  # noqa: E402
import desert_backdrop  # noqa: E402
import desert_props  # noqa: E402
import make_desert_textures as art  # noqa: E402
from build_canyon_track import (  # noqa: E402
    FLIP, INSET, NODES, PER_BLOCK, ROW_AT, ROWS, TEXPACK_DIR, TRACKS_DIR, UP, WHOLE, Blocks, Canyon, Land, Pictures, Thing,
    blur, noise, polygon, tree, unit)
from export_textures import fsh as read_fsh  # noqa: E402

T = base.Tuning                  # the land's numbers it shares with Raceway #2; these are its own
T.crest_free, T.trees_block, T.high = 24.0, 3.2, 1e9
SHADE, SUNLIT = np.array([140.0, 132.0, 138.0]), np.array([226.0, 246.0, 255.0])     # B G R: warm sun, a violet shade
base.SHADE, base.SUNLIT = SHADE, SUNLIT


class Own:
    """The numbers only this track has (metres unless said)."""
    ramp = 54.0                  # a jump's ramp
    level = 170.0                # road held level and straight this far each side of a jump
    gap = 5                      # slices from lip to lip
    split_turn = 32              # slices over which the second road leaves the first
    split_open = 3               # blocks at each end of a split under the sky
    tube = 9.0                   # half a tunnel, wall to wall
    tube_high = 8.2
    vault = ((0.0, 8.2), (.5, 7.6), (.98, 5.7), (1.10, 2.7), (1.0, 0.0))    # half of it, from the crown: share of `tube`, height
    portal = 27.0
    haze = {"": (165, 146, 128, 76, 80), "w": (181, 173, 154, 72, 70)}   # by day, dry and wet: the far land fades, the near does not
    clears = 36.5                # m/s: an opponent's speed at a lip, clear over with some to spare
    walk = 1.5                   # past a bridge's deck
    stream_half = 9.0            # half its width along the road
    stream_deep = 0.16           # over the road's lowest
    fall_high = {1: (17.0,), 2: (9.0, 13.0)}
    fall_wide = 12.0
    view_deep = 38.0             # a valley beside the road, under it
    wide_turn = 3.0              # a wide strip's edge moves by this from slice to slice (T.drive_turn elsewhere)
    tail = (14.0, .05)           # a stream past the road: level so far from its edge, then down so much a metre


KINDS = ("cliff", "mesa", "slope", "bank", "ledge", "open", "verge", "cove", "cascade", "gorge", "bridge", "vista", "runoff", "terrace", "town", "gully")
CLIFF, MESA, SLOPE, BANK, LEDGE, OPEN, VERGE, COVE, CASCADE, GORGE, BRIDGE, VISTA, RUNOFF, TERRACE, TOWN, GULLY = range(len(KINDS))
STRIP = (1.0, 5.0, 1.6, 1.2, .3, 14.0, 26.0, 20.0, 16.0, 1.6, Own.walk, 4.0, 34.0, 17.0, 58.0, 1.6)      # level ground from the wall line, driven on
REACH = {LEDGE: 118.0, GORGE: 150.0, BRIDGE: 170.0, OPEN: 90.0, VERGE: 92.0, COVE: 88.0, CASCADE: 96.0,
         VISTA: 72.0, RUNOFF: 92.0, TERRACE: 84.0, TOWN: 112.0, GULLY: 84.0}

# Lost Canyons' pictures by their place in tr050.qfs.
RAIL, CHEVRON, BEND_LEFT = 78, 116, 105
SAGE, CACTUS, CACTUS_BACK, DESERT_TREES = 219, 220, 221, (222, 223, 224)
STREAM = 226
FALL_NAME = "64_c850361a.png"        # the falls' picture (fall_texels), as the renderer knows it: water::WholeFall
LAMP = 204
SPANS = np.array([.25, .5, 1, 2, 3, 4, 6])           # how much of a rock's picture a quad may show, up it
DIRT, SCENERY, SHOULDER_GROUND, PAVED = 13, 14, 138, 1
PINES = ("pine_umbrella", "pine_aleppo", "pine_young")


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * t * (t * (6 * t - 15) + 10)


def set_haze(hrz, haze):
    """A sky file's fog: its colour (r, g, b), how dense and how much of it on the pictures, %."""
    text = hrz.read_bytes().decode("latin-1")
    text, n = re.subn(r"(/\*\s*Fog Color[^\n]*\n)[^\n]*", lambda m: m[1] + ",".join(map(str, haze)) + ",\r", text, count=1)
    assert n == 1, hrz
    hrz.write_bytes(text.encode("latin-1"))


class Road:
    def __init__(self, spec):
        self.spec = spec
        self.pos, self.slice_of, _ = base.route({**spec, "jumps": []})
        n = self.n = len(self.pos)
        self.spacing = spec["length_m"] / n
        away = lambda s: (np.arange(n) - s + n // 2) % n - n // 2
        block = lambda p: round(self.slice_of(p) / PER_BLOCK)
        self.gaps = []
        flat = np.zeros(n)                                   # 1 where the road may not lean
        for g in spec["gaps"]:
            a = round((self.slice_of(g["at"]) - Own.gap / 2) / PER_BLOCK) * PER_BLOCK
            self.gaps.append((a, a + Own.gap, g))
            self.straighten(a - round(Own.level / self.spacing), a + Own.gap + round(Own.level / self.spacing), self.pos[a + 3, 1], 22)
            flat[np.abs(away(a + 3)) < 16] = 1
        br = spec.get("bridge")
        self.bridge = None
        if br:
            a, z = block(br["from"]) * PER_BLOCK, block(br["to"]) * PER_BLOCK
            self.bridge = a, z
            self.straighten(a - 3, z + 3, self.pos[(a + z) // 2, 1], 16)
            flat[a - 6:z + 7] = 1
        self.streams = []
        for st in spec["streams"]:
            s = self.slice_of(st["at"])
            self.streams.append((s, st))
            d = np.abs(away(s))
            w = 1 - smooth((d - 7) / 14)
            self.pos[:, 1] += (self.pos[s, 1] - self.pos[:, 1]) * w
            flat[d < 9] = 1
        for a, z, g in self.gaps:                            # the ramps
            for lip, way in ((a, -1), (z, 1)):
                d = way * away(lip) * self.spacing           # over 0: away from the canyon
                self.pos[:, 1] += np.where(d >= 0, g["height"] * np.clip(1 - d / Own.ramp, 0, 1) ** 2, 0)
            self.pos[a:z + 1, 1] = np.linspace(self.pos[a, 1], self.pos[z, 1], z - a + 1)
        for s, st in self.streams:
            d = np.abs(away(s)) * self.spacing
            self.pos[:, 1] -= .55 * np.exp(-(d / 15.0) ** 2)
        d = np.roll(self.pos, -1, 0) - np.roll(self.pos, 1, 0)
        self.fwd = unit(d)
        self.flat = unit(np.cross(UP, self.fwd))
        step = np.linalg.norm(np.roll(self.pos, -1, 0) - self.pos, axis=1)
        self.length, self.step = step.sum(), step.mean()
        a = np.arctan2(self.fwd[:, 0], self.fwd[:, 2])
        turn = (np.roll(a, -2) - np.roll(a, 2) + math.pi) % (2 * math.pi) - math.pi
        self.curve = blur(turn / (4 * self.step), 1.5)
        # The second roads: how far to a side of the first each slice's is.
        self.off, self.split_side = np.zeros(n), np.zeros(n, int)
        self.split = np.zeros(n // PER_BLOCK, bool)
        self.cover = np.zeros(n // PER_BLOCK, int)
        self.splits = []
        for sp in spec["splits"]:
            b, m = block(sp["from"]), sp["blocks"]
            s = np.arange(m * PER_BLOCK + 1)
            o = sp["offset"] * smooth(s / Own.split_turn) * smooth((s[-1] - s) / Own.split_turn)
            self.off[b * PER_BLOCK + s] = o
            self.split_side[b * PER_BLOCK + s] = side = ("left", "right").index(sp["side"])
            self.split[b:b + m] = True
            self.cover[b + Own.split_open:b + m - Own.split_open] = 1
            self.splits.append((b, m, side))
            flat[b * PER_BLOCK - 4:(b + m) * PER_BLOCK + 5] = 1
        level = 1 - np.clip(blur(flat, 3) * 1.6 - .3, 0, 1)
        self.bank = np.radians(blur(np.clip(-self.curve * 300, -5.0, 5.0), 3)) * level
        u0 = np.cross(self.fwd, self.flat)
        c, s = np.cos(self.bank)[:, None], np.sin(self.bank)[:, None]
        self.right, self.normal = c * self.flat + s * u0, -s * self.flat + c * u0
        r = spec["road"]
        self.half = blur(np.full(n, float(r["half"])) + .8 * np.clip(np.abs(self.curve) * 60, 0, 1), 4)
        self.wall = self.half + r["shoulder"]
        near = np.repeat(self.cover == 1, PER_BLOCK).astype(float)
        near = np.maximum(near, np.roll(near, 1))
        t = np.clip(blur(near, 4) * 2, 0, 1)
        self.wall = np.where(near > 0, Own.tube, self.wall + (Own.tube - self.wall) * t)
        self.half = np.minimum(self.half, self.wall - 3.2)
        self.in_tunnel = near > 0
        self.slant = np.ones(n)                              # how much wider the second road is over a slice than square across it
        self.lips = [x for a, z, _ in self.gaps for x in (a, z)]
        self.gap = np.zeros(n, bool)                          # between the lips
        for a, z, _ in self.gaps:
            self.gap[a + 1:z] = True
        self.on_bridge = np.zeros(n, bool)
        if br:
            self.on_bridge[self.bridge[0]:self.bridge[1] + 1] = True
        # The climate: from the jump before the start to the other one, the wetter side.
        first, last = sorted(a for a, _, _ in self.gaps)
        self.med = np.ones(n, bool)
        self.med[first + Own.gap // 2:last + Own.gap // 2] = False
        self.out = [self.wall + np.where(self.split_side == k, self.off, 0) for k in (0, 1)]
        self.pebbles = self.pebble_steps()
        self.snow = self.sand_depth()

    def straighten(self, a, z, height, soft):
        """The road from slice a to z on one line at one height, eased into over `soft` slices."""
        n = self.n
        i = np.arange(a, z + 1) % n
        p = self.pos[i][:, [0, 2]]
        mid = p.mean(0)
        way = np.linalg.svd(p - mid)[2][0]
        d = np.maximum(0, np.abs((np.arange(n) - (a + z) / 2 + n / 2) % n - n / 2) - (z - a) / 2)
        w = 1 - smooth(d / soft)
        q = self.pos[:, [0, 2]]
        on = mid + ((q - mid) @ way)[:, None] * way
        self.pos[:, [0, 2]] = q + (on - q) * w[:, None]
        self.pos[:, 1] += (height - self.pos[:, 1]) * w

    def pebble_steps(self):
        """How far the asphalt has gone over to pebbles (0 none to art.PEBBLES all of it) at every second slice: all of it in and
        beside a stream, and a step less every second slice from there -- some 80 m each way."""
        at, out = np.arange(0, self.n, 2), np.zeros(self.n // 2, int)
        for s, _ in self.streams:
            away = np.abs((at - s + self.n // 2) % self.n - self.n // 2)
            out = np.maximum(out, np.clip(art.PEBBLES - np.ceil((away - 3) / 2), 0, art.PEBBLES).astype(int))
        return out

    def sand_depth(self):
        """How deep sand lies on each half of the road (0 none to 5 all of it) at every second slice, a step at a time."""
        n = self.n
        at = np.arange(0, n, 2)
        arc = np.stack([at * self.step, np.zeros(len(at)), np.zeros(len(at))], 1)
        lean = np.where(self.med[at], .35, 1.15)
        want = [np.clip(np.round(lean + noise(arc + np.array([0, 700.0 * k, 0]), 58.0, 97) * 1.5), 0, 3) for k in (0, 1)]
        most = np.full(len(at), 5)
        clean = np.zeros(n, bool)
        clean |= self.off > 0
        clean |= self.in_tunnel | self.on_bridge
        for s, _ in self.streams:
            clean[s - 5:s + 6] = True
        clean |= np.repeat(self.pebbles, 2) > 0
        clean[:8] = clean[-8:] = True
        clean = np.convolve(np.concatenate([clean[-3:], clean, clean[:3]]), np.ones(7), "valid") > 0
        most[clean[at]] = 0
        for a, z, _ in self.gaps:
            most[(np.abs(at - a - 3) < 22)] = np.minimum(most[np.abs(at - a - 3) < 22], 1)
        for st in self.spec["sanded"]:
            a, b = self.slice_of(st["from"]) // 2, self.slice_of(st["to"]) // 2
            for w in want:
                w[a:b + 1] = st["depth"]
        for _ in range(6):                                   # a step at a time; deep sand comes over both halves alike
            most = np.minimum(most, np.minimum(np.roll(most, 1), np.roll(most, -1)) + 1)
        both = np.minimum(np.maximum(*want), most)
        for _ in range(6):
            both = np.maximum(both, np.where(np.maximum(np.roll(both, 1), np.roll(both, -1)) >= 4, np.maximum(np.roll(both, 1), np.roll(both, -1)) - 1, 0))
            both = np.minimum(both, most)
        out = []
        for w in want:
            w = np.minimum(np.where(both >= 3, both, np.minimum(w, 2)), most)
            for _ in range(6):
                w = np.minimum(w, np.minimum(np.roll(w, 1), np.roll(w, -1)) + 1)
            out.append(w.astype(int))
        return out

    def second(self, s):
        """The other road's middle at slice s."""
        return self.pos[s] + self.flat[s] * self.off[s] * (1 if self.split_side[s] else -1)

    def across(self, s):
        """The lines over a split's slice, from the first road's middle out: its paving's edge, its verge's, and the other's verge, paving, middle, paving, verge."""
        o, h, w = self.off[s], self.half[s], self.wall[s]
        a1, a2 = min(h, o / 2), min(w, o / 2)
        b1, b2 = max(o - h, o / 2), max(o - w, o / 2)
        return a1, a2, b2, b1, (b1 + o + h) / 2, o + h


class DesertLand(Land):
    def __init__(self, road, seed):
        self.road, self.seed, self.lakes = road, seed, []
        n = road.n
        self.kind = [np.zeros(n, int), np.zeros(n, int)]
        self.own_reach, self.rise = np.zeros((2, n)), [np.zeros(n), np.zeros(n)]
        for st in road.spec["stretches"]:
            a, b = road.slice_of(st["from"]), road.slice_of(st["to"])
            idx = np.arange(a, b if b > a else b + n) % n
            for side, name in enumerate(("left", "right")):
                if name in st:
                    self.kind[side][idx] = KINDS.index(st[name])
            for side, metres in st.get("reach", {}).items():
                self.own_reach[("left", "right").index(side)][idx] = metres
        for a, b, side, name in road.spec.get("places", []):  # by slices, as the finished lap has them
            self.kind[("left", "right").index(side)][np.arange(a, b)] = KINDS.index(name)
        for a, z, _ in road.gaps:
            for k in (0, 1):
                self.kind[k][np.arange(a - 9, z + 10) % n] = GORGE
        if road.bridge:
            for k in (0, 1):
                self.kind[k][road.bridge[0]:road.bridge[1] + 1] = BRIDGE
        for s, st in road.streams:
            side = ("left", "right").index(st["side"])
            self.kind[side][s - 4:s + 5] = CASCADE if st["falls"] == 2 else COVE
            self.kind[1 - side][s - 6:s + 7] = GULLY
        self.raised = [np.zeros(n), np.zeros(n)]
        self.room()
        self.shape()

    def room(self):
        rd = self.road
        n = rd.n
        F = rd.flat[:, [0, 2]]
        two = np.nonzero(rd.off > 12)[0]
        P = np.vstack([rd.pos[:, [0, 2]], np.array([rd.second(s)[[0, 2]] for s in two])])
        of = np.concatenate([np.arange(n), two])
        self.reach, self.other, self.shared = [], [], []
        for side, sign in ((0, -1), (1, 1)):
            want = np.full(n, T.reach)
            for k, metres in REACH.items():
                want[self.kind[side] == k] = metres
            want = blur(np.where(self.own_reach[side] > 0, self.own_reach[side], want), 4)
            reach, other, shared = want.copy(), rd.pos[:, 1].copy(), np.zeros(n)
            for i in range(n):
                d = np.arange(4.0, want[i] + 4, 2.0)
                q = rd.pos[i, [0, 2]] + sign * F[i] * (rd.out[side][i] + d)[:, None]
                away = np.linalg.norm(q[:, None] - P[None], axis=2) + self.elsewhere(i, of)
                j = away.argmin(1)
                over = away[np.arange(len(d)), j] < (rd.wall[i] + d) * .985 - .4
                if over.any():
                    k = over.argmax()
                    reach[i] = max(5.0, d[k] - 1.0)
                    other[i] = max(rd.pos[i, 1], rd.pos[of[j[k]], 1])
                    shared[i] = 1
            low = np.minimum.reduce([np.roll(reach, k) + 4.0 * abs(k) for k in range(-12, 13)])
            self.reach.append(np.minimum(low, np.maximum(blur(low, 1.5), 5)))
            self.other.append(blur(np.maximum.reduce([np.roll(other, k) for k in (-2, -1, 0, 1, 2)]), 2))
            self.shared.append(blur(shared, 2))

    def elsewhere(self, i, of):
        """Added to how far each slice of the road is from slice i's land: a leg that is no neighbour of it, far over or under it."""
        return 0.0

    def shape(self):
        rd = self.road
        n = rd.n
        arc = np.arange(n) * rd.step
        self.nodes, self.profile = np.zeros((2, n, NODES, 3)), np.zeros((2, n, NODES, 2))
        self.driven = np.ones((2, n), int)
        self.limit, self.strip, self.weight, self.edge = np.zeros((2, n)), [None, None], [None, None], [None, None]
        self.deep = np.zeros(n)                               # the canyon under the bridge
        if rd.bridge:
            a, z = rd.bridge
            i = np.arange(a, z + 1)
            self.deep[a:z + 1] = rd.spec["bridge"]["deep"] * smooth(np.clip(np.minimum(i - a, z - i) / 7.0, 0, 1) * .5) * 2
        for side, sign in ((0, -1), (1, 1)):
            E, y = self.reach[side], rd.pos[:, 1]
            along = np.stack([arc, np.zeros(n) + 900 * side, np.zeros(n)], 1)
            big, small = noise(along, 95, self.seed + side), noise(along, 31, self.seed + 7 + side)
            free = 1 - self.shared[side]
            R = np.maximum(self.other[side] - y, 0) + T.crest + free * (T.crest_free - T.crest)
            R = np.maximum(R + 3.5 * big + 1.5 * small + self.raised[side], 4.5)
            H = np.clip(R * .62 + 3 * small, 4.5, 25.0) * np.clip(E / 14, .55, 1)
            H = np.minimum(H, R - .8)
            deep = 34 + 7 * big
            low = Own.view_deep + 4 * big
            D = self.deep
            # Where the bridge's canyon runs on into a valley, no ridge ends it: at the side's open end not even at the bridge's foot.
            on, foot = np.zeros(n), np.zeros(n)
            if rd.bridge:
                a, z = rd.bridge
                i = np.arange(a - 6, z + 7)
                on[i] = 1 if rd.spec["bridge"].get("open") else 0
                closed = rd.spec["bridge"].get("closed", {}).get(("left", "right")[side])
                if closed:
                    on[i] *= smooth((i - a - 4) / 9.0) if closed == "from" else smooth((z - 4 - i) / 9.0)
                foot = np.maximum(D, on * rd.spec["bridge"]["deep"] * np.clip((np.arange(n) - a + 6) / 6 + .9, 0, 1))
            Df = np.where(on > 0, np.maximum(D, foot), D)
            one = lambda *x: np.stack([np.broadcast_to(k, n) for k in x], 1).astype(float)
            F1, F2 = Own.fall_high[1][0], Own.fall_high[2]
            # Each kind: nodes 2 to 4 past the strip's edge, 5 to 7 as shares of the way from there to the ridge, the heights of 1 to 7.
            table = [
                (one(.7, 1.7 + .5 * big, 3.7), (.36, .47, 1), one(.05, .36 * H, .74 * H, H, H + 1 + .12 * (R - H), H + .86 * (R - H), R)),
                (one(3.2, 9.5, 11.6), (.12, .5, 1), one(.08, 1.5, 4.2 + .8 * small, 4.4 + .78 * H, 5 + .82 * H, np.maximum(R - 2, 5.2 + .84 * H), np.maximum(R, 5.6 + .86 * H))),
                (one(.9, 4.5, 10), (.30, .62, 1), one(.05, 1.4, .22 * R + 1.2, .46 * R + .4, .66 * R, .90 * R, R)),
                (one(1.0, 3.4, 8), (.33, .66, 1), one(.05, 1.5, 3.2 + .7 * small, 3.7 + .05 * R, .5 * R, .82 * R, R)),
                (one(.8, 3.4, 9), (.46, .62, 1), one(.10, -.45 * deep, -.88 * deep, -deep, -deep * .98, -.05 * deep, R + 3)),
                (one(1.0, 6, 9), (.25, .58, 1), one(.12, 1.4, 3.0, 3.0 + .45 * H, 3.6 + .50 * H, .82 * R + 1, R + 1)),
                (one(1.0, 7, 10), (.28, .56, 1), one(.16, 1.5, 3.0, 3.2 + .42 * H, 4 + .46 * H, .84 * R + 1, R + 1)),
                (one(.6, 1.5, 3.2), (.25, .6, 1), one(-.35, .40 * F1, .80 * F1, F1, F1 + .8, F1 + .6 * np.maximum(R - F1, 6), F1 + np.maximum(R - F1, 6))),
                (one(.6, 1.4, 2.6), (.30, .345, 1), one(-.35, .42 * F2[0], .82 * F2[0], F2[0], F2[0] + .1, sum(F2), np.maximum(R, sum(F2) + 5))),
                (one(9, 30, 62), (.40, .80, 1), one(.05, .5 + .4 * small, 1.0 + .6 * small, 1.8 + big, 4 + big, .62 * R + 4, R + 8)),
                (one(1.5, 13, 44), (.52, .78, 1), one(0, -D, -Df - 1.0, -Df + 1.5, -.93 * Df, (-.25 * D + 6) * (1 - on) - (.97 * Df) * on, (R + 8) * (1 - on) - Df * on)),
                (one(1.1, 8, 23), (.35, .7, 1), one(.10, -2.0, -.36 * low, -.72 * low, -.90 * low, -.98 * low, -low)),
                (one(1.2, 7, 11), (.28, .56, 1), one(.35, 1.7, 3.0, 3.2 + .42 * H, 4 + .46 * H, .84 * R + 1, R + 1)),
                (one(.7, 1.7 + .5 * big, 3.7), (.36, .47, 1), one(.12, .34 * H, .72 * H, H, H + 1 + .12 * (R - H), H + .86 * (R - H), R)),
                (one(1.2, 7, 11), (.28, .56, 1), one(.35, 1.6, 3.0, 3.2 + .42 * H, 4 + .46 * H, .84 * R + 1, R + 1)),
                (one(.9, 4.5, 10), (.30, .62, 1), one(.05, 1.4, .30 * R + 1.2, .56 * R + .4, .76 * R, .94 * R, R)),
            ]
            kind = self.kind[side].copy()
            for k, least, instead in ((LEDGE, 84, CLIFF), (TOWN, STRIP[TOWN] + 18, VERGE), (RUNOFF, STRIP[RUNOFF] + 16, VERGE), (TERRACE, 40, CLIFF), (VERGE, STRIP[VERGE] + 14, SLOPE), (OPEN, STRIP[OPEN] + 16, SLOPE), (MESA, 24, CLIFF), (SLOPE, 30, BANK)):
                kind = np.where((kind == k) & (E < least), instead, kind)
            self.kind[side] = kind
            weight = np.stack([blur((kind == k).astype(float), 2.4) for k in range(len(KINDS))])
            weight /= weight.sum(0)
            covered = np.repeat(rd.cover > 0, PER_BLOCK)
            W = np.maximum(np.minimum(np.array(STRIP)[kind], .45 * E - 1), .3)
            W = np.where(covered | np.roll(covered, 1) | np.roll(covered, -1), T.strip_covered, W)
            turn = np.where(blur(np.isin(kind, (TOWN, RUNOFF)).astype(float), 8) > .02, Own.wide_turn, T.drive_turn)

            def hem(w):
                for _ in range(40):
                    w = np.minimum(w, np.minimum(np.roll(w, 1), np.roll(w, -1)) + turn)
                return w
            keep = kind == BRIDGE
            W = np.where(keep, Own.walk, np.minimum(blur(hem(W), 1.5), hem(W) + .2))
            self.strip[side] = W
            d, h = np.zeros((n, NODES)), np.zeros((n, NODES))
            d[:, 1] = W
            for w, (near, far, high) in zip(weight, table):
                h[:, 1:] += w[:, None] * high
                d[:, 2:5] += w[:, None] * (W[:, None] + near)
                rest = np.maximum(E - W - near[:, 2], 3)
                d[:, 5:] += w[:, None] * ((W + near[:, 2])[:, None] + rest[:, None] * np.array(far))
            squeeze = np.minimum(1, (E - W) / (d[:, -1] - W))[:, None]
            d[:, 2:] = W[:, None] + (d[:, 2:] - W[:, None]) * squeeze
            d = np.maximum.accumulate(d, axis=1)
            edge = rd.pos + sign * (rd.right * rd.wall[:, None] + rd.flat * (rd.out[side] - rd.wall)[:, None])
            p = edge[:, None] + sign * rd.flat[:, None] * d[..., None]
            p[..., 1] = edge[:, None, 1] + h
            steep = np.clip(weight[CLIFF] + weight[MESA] + weight[LEDGE] + weight[COVE] + weight[CASCADE] + weight[BRIDGE] + weight[VISTA] + weight[TERRACE] + .6 * weight[GULLY], 0, 1)[:, None]
            depth = np.array([0, 0, .4, 1.3, 1.2, 2.4, 2.6, 0])[None] * (.35 + .65 * steep) * np.clip(E / 22, .3, 1)[:, None]
            out = noise(p, 9.0, self.seed + 40) * .75 + noise(p, 21.0, self.seed + 41) * .9
            p += sign * rd.flat[:, None] * (np.maximum(out, -1.0) * depth)[..., None]
            rough = np.array([0, .04, .25, .9, .9, 1.6, 2.0, 1.2])[None] * (1 - .8 * np.clip(weight[COVE] + weight[CASCADE], 0, 1))[:, None]
            rough = np.where(keep[:, None], rough * np.array([0, 0, 1, 1, 1, 1, 1, 1]), rough)
            p[..., 1] += noise(p, 17.0, self.seed + 42) * rough * np.clip(E / 22, .3, 1)[:, None]
            self.streams(side, sign, edge, p)
            self.canyons(side, p)
            now = sign * ((p - edge[:, None]) * rd.flat[:, None]).sum(-1)
            least = W[:, None] + np.array([-99, -99, .45, .7, 1, 2, 2, 2])[None]
            p += sign * rd.flat[:, None] * np.maximum(0, least - now)[..., None]
            self.nodes[side] = p
            self.profile[side] = np.stack([sign * ((p - rd.pos[:, None]) * rd.flat[:, None]).sum(-1), p[..., 1] - y[:, None]], -1)
            self.weight[side] = weight
            at = self.profile[side][:, 1, 0] - rd.out[side]
            at = np.where(keep, 0.0, at)                     # on the bridge the deck's own edge
            self.edge[side] = np.where(rd.in_tunnel, 0, at)
            self.limit[side] = np.minimum.reduce([np.roll(self.edge[side], k) for k in (-1, 0, 1)])

    def streams(self, side, sign, edge, p):
        """A stream's bed over the ground, from its falls to where it runs off."""
        rd = self.road
        self.water = getattr(self, "water", {})
        for q, (s, st) in enumerate(rd.streams):
            level = rd.pos[s, 1] + Own.stream_deep
            self.water[q] = level
            for k in range(s - 6, s + 7):
                away = abs(k - s) * rd.step
                bank = level - .32 + max(0, away - 5.0) ** 1.5 * .055
                p[k, 1, 1] = min(p[k, 1, 1], bank)
                p[k, 0, 1] = min(p[k, 0, 1], bank + .12)
            if side != ("left", "right").index(st["side"]):               # it goes on down its gorge
                for k in range(s - 12, s + 13):
                    away = abs(k - s) * rd.step
                    for node in range(2, NODES):
                        d = float(sign * (p[k, node] - edge[k]) @ rd.flat[k])
                        d2 = max(0, away - 9.0 - (1.5 if k % 3 else 0))
                        p[k, node, 1] = min(p[k, node, 1], level - .42 - self.tail_fall(d) + .5 * max(0, away - 5) ** .5 * (away < 9.5) + d2 * (.35 if d < 12 else 1.55))

    @staticmethod
    def tail_fall(d):
        """How far a stream has come down so many metres past the road's edge."""
        return max(0.0, d - Own.tail[0]) * Own.tail[1]

    def canyons(self, side, p):
        """The deep canyon under each jump: between the lips, and wider and more ragged the further from the road."""
        rd = self.road
        n = rd.n
        for a, z, g in rd.gaps:
            floor = rd.pos[a, 1] - g["deep"]
            for node in range(NODES):
                if node == 7:
                    continue
                for end, way in ((a, -1), (z, 1)):
                    more = 0
                    if node >= 2:
                        v = noise(np.array([[end * 3.1, node * 40.0 + side * 500, 0]]), 47.0, 61)[0]
                        more = int(np.clip(round((node - 1) * .55 + 1.6 * v), 0, 3))
                        more = 0 if node == 6 else min(more, 1) if node == 5 else more      # the ridge's own foot stands
                    for k in range(1, more + 1):
                        s = (end + way * (k - 1)) % n
                        p[s, node, 1] = floor + 2 + 3 * noise(p[s, node][None], 15.0, 62)[0]
                for s in range(a + 1, z):
                    p[s, node, 1] = floor + 1.0 * noise(p[s, node][None], 15.0, 62)[0] + (0 if abs(s - a - 3) < 2 else 1.6)
                if node == 6:
                    p[a:z + 1, node, 1] = floor + g["deep"] * .35

    def ground(self, side, s, d):
        p = self.nodes[side][s]
        lat = self.profile[side][s][:, 0] - self.road.out[side][s]
        k = int(np.clip(np.searchsorted(lat, d) - 1, 0, NODES - 2))
        t = np.clip((d - lat[k]) / max(lat[k + 1] - lat[k], .01), 0, 1)
        return p[k] + (p[k + 1] - p[k]) * t


class OwnPictures(dict):
    """The port's pictures, each put into the track's container when it is first asked for."""

    def __init__(self, pictures):
        super().__init__()
        self.pictures, self.makers = pictures, art.all_pictures()

    def __missing__(self, name):
        make, side, small = self.makers[name]
        self[name] = self.pictures.add(f"R3{len(self):02d}", make, side, small)
        return self[name]


def card(name):
    return lambda side: Image.open(base.ROOT / "assets" / "textures" / f"{name}_card.png").convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)


def fall_texels():
    """64 x 64 of falling water, as 1555: what the mirror shows of a fall; elsewhere the renderer draws it."""
    y, x = np.mgrid[0:64, 0:64] * (2 * math.pi / 64)
    streak = sum(np.sin(x * k + p + .5 * np.sin(y * m + p)) / (1 + k / 9) for k, m, p in ((3, 1, .4), (7, 1, 2.1), (13, 2, 4.0), (19, 3, 1.2)))
    t = np.clip(.5 + streak / 5, 0, 1)[..., None]
    rgb = np.round(np.array([96, 118, 124]) * (1 - t) + np.array([224, 234, 238]) * t).astype(np.uint8)
    return bt.rgba_to_argb1555_bytes(Image.fromarray(rgb).convert("RGBA"))


class Desert(Canyon):
    def __init__(self, spec):
        self.spec = spec
        self.road = Road(spec)
        self.land = DesertLand(self.road, spec["seed"])
        self.pictures = Pictures(bt.resolve_base_slot(spec["base"]))
        raw = fall_texels()
        assert f"64_{base.fnv(raw):08x}.png" == FALL_NAME, "the falls' picture changed: tell kWaterPictures (thrashrenderer.cpp)"
        self.fall_picture = len(self.pictures.entries)
        self.pictures.entries.append(("FALL", 64, 64, raw))
        self.own = OwnPictures(self.pictures)
        for name in PINES:
            self.own.makers[name] = (card(name), 512, 128)
        self.count = spec["blocks"]
        self.boxes = []

    def climate(self, s):
        return "med" if self.road.med[s % self.road.n] else "dry"

    def more_eyes(self):
        """From the second roads, and from the air over the jumps."""
        rd = self.road
        out = [(int(s), float(rd.off[s] * (1 if rd.split_side[s] else -1)), h) for s in np.nonzero(rd.off > 6)[0] if s % 2 == 0 for h in (1.3, 3.4)]
        return out + [(s, 0.0, 7.5) for a, z, _ in rd.gaps for s in range(a - 8, z + 9)]

    def open_view(self, s):
        vista = sum(blur(self.land.weight[k][VISTA] + self.land.weight[k][BRIDGE], 4) for k in (0, 1))
        return vista[s] > .02

    # -- the strip --------------------------------------------------------

    def faces(self):
        """Which of the land's quads are rock, and how far up and out each node is on the pictures."""
        rd, land = self.road, self.land
        n = rd.n
        self.steep, self.up_rock, self.drop = [], [], []
        for side in (0, 1):
            p = land.nodes[side]
            q = np.roll(p, -1, 0)
            nrm = unit(np.cross(q[:, :-1] - p[:, 1:], q[:, 1:] - p[:, :-1]))
            steep = np.abs(nrm[..., 1]) < .70
            along = np.abs(q[:, :-1, 1] - p[:, :-1, 1]) + np.abs(q[:, 1:, 1] - p[:, 1:, 1])
            over = np.abs(p[:, 1:, 1] - p[:, :-1, 1]) + np.abs(q[:, 1:, 1] - q[:, :-1, 1])
            drop = steep & (along > over) & (along > 14)
            around = np.roll(steep, 1, 0).astype(int) + np.roll(steep, -1, 0)
            steep = np.where(drop, True, np.where(around == 2, True, np.where(around == 0, False, steep)))
            steep[:, 0] &= drop[:, 0]
            self.steep.append(steep)
            self.drop.append(drop)
            run = np.hypot(np.diff(p[..., 1], axis=1), np.diff(land.profile[side][..., 0], axis=1))
            # Each quad's share of its picture, in steps that hold as long as they can: the texture blocks are few.
            span = np.zeros((n, NODES))
            for k, raw in enumerate(blur(run / art.TILE, 2.0).T):
                now = None
                for s in range(n):
                    if now is None or (s % 2 == 0 and not now * .52 - .1 < raw[s] < now * 1.95 + .1):
                        now = SPANS[np.abs(SPANS - raw[s]).argmin()]
                    span[s, k + 1] = now
            self.up_rock.append(np.cumsum(span, 1))

    def drop_uv(self, s, e, near, far):
        """A canyon's face across the road: along it by the metre, down it by its height.  near, far: its corners' (across, height) pairs."""
        q = lambda x: round(x / art.TILE * 2) / 2
        u, v = [[q(a) for a, _ in pair] for pair in (near, far)], [[-q(y) for _, y in pair] for pair in (near, far)]
        lu, lv = math.floor(min(map(min, u))), math.floor(min(map(min, v)))
        return (u[0][0] - lu, v[0][0] - lv, u[1][0] - lu, v[1][0] - lv, u[1][1] - lu, v[1][1] - lv, u[0][1] - lu, v[0][1] - lv)

    def land_quad(self, side, k):
        """The maker of the land's quad k (from the road out): picture, u v (near left, far left, far right, near right), surface; or None, no ground."""
        rd, land = self.road, self.land
        n = rd.n

        def make(s, length):
            e = (s + length) % n
            if k == 1 and rd.on_bridge[s] and rd.on_bridge[e] and min(land.nodes[side][x][1][1] - land.nodes[side][x][2][1] for x in (s, e)) > 1.2:
                return None
            c = self.climate(s if not rd.gap[s] else s - 3 if s < rd.gaps[0][0] + 3 else s)
            if self.drop[side][s][k]:
                pair = lambda x: [(land.profile[side][x][j][0], land.nodes[side][x][j][1]) for j in (k, k + 1)]
                a, b = pair(s), pair(e)
                bn, tn, bf, tf = a[0], a[1], b[0], b[1]
                uv = self.drop_uv(s, e, (bn, tn), (bf, tf))
                uv = (*uv[0:2], *uv[2:4], *uv[4:6], *uv[6:8])
                pic = self.own[f"rock_{c}"]
            else:
                pic = self.own[f"rock_{c}" if self.steep[side][s][k] else f"ground_{c}"]
                if rd.on_bridge[s] and rd.on_bridge[e] and k == 0:
                    pic = self.own["concrete"]
                uv = self.rock_uv(side, s, k, int(length))
                if length == 1 and k >= 4 and land.kind[side][s] in (BRIDGE, LEDGE, GORGE):      # far over a canyon: twice as big
                    u, v = (s % 4) / 4, [round(x * 4) / 8 for x in uv[1::2]]
                    uv = (u, v[0], u + .25, v[1], u + .25, v[2], u, v[3])
            bn, bf, tf, tn = (uv[2 * i:2 * i + 2] for i in range(4))
            surf = DIRT if k < land.driven[side][s] and not (rd.on_bridge[s] and rd.on_bridge[e]) else SCENERY
            if rd.gap[s] or rd.gap[e]:
                surf = DIRT if k < 3 else SCENERY                 # what a car falls past is no wall
            return (pic, (*tn, *tf, *bf, *bn), surf) if side == 0 else (pic, (*bn, *bf, *tf, *tn), surf)
        return make

    def road_quad(self, k):
        """Shoulder, road, road, shoulder (k) of a road by itself."""
        rd = self.road
        n = rd.n

        def make(s, length):
            e = (s + length) % n
            c = self.climate(s)
            if rd.gap[s] or rd.gap[e]:                            # the canyon under a jump
                x = [(-rd.wall, -rd.half), (-rd.half, 0 * rd.half), (0 * rd.half, rd.half), (rd.half, rd.wall)][k]
                y = lambda q: self.road_height(q)
                pic = self.own[f"rock_{c}" if rd.gap[s] != rd.gap[e] else f"ground_{c}"]
                uv = self.drop_uv(s, e, [(x[0][s], y(s)), (x[1][s], y(s))], [(x[0][e], y(e)), (x[1][e], y(e))]) if rd.gap[s] != rd.gap[e] else self.rock_uv(1, s, 4, length)
                nl, fl, fr, nr = (uv[2 * i:2 * i + 2] for i in range(4))
                return pic, (*nl, *fl, *fr, *nr), DIRT
            snow = rd.snow[0 if k < 2 else 1]
            a, b = snow[s // 2], snow[(s // 2 + 1) % len(snow)]
            p, q = rd.pebbles[s // 2], rd.pebbles[(s // 2 + 1) % len(rd.pebbles)]
            near = 1 - (s % 2) / 2
            far = near - length / 2
            lift = max(0, math.ceil(-far))
            near, far = near + lift, far + lift
            o, i = INSET, 1 - INSET
            uv = (o, near, o, far, i, far, i, near) if k < 2 else (i, near, i, far, o, far, o, near)
            if max(p, q) > 0 and (k in (1, 2) or min(p, q) >= 3):       # the shoulder in half the steps: texture blocks
                if length > 2:                                    # far off: one step's picture over both, so that it still only grows
                    near, far = 1, 0
                if p > q:                                         # going away from the water: the way there, turned round
                    p, q, near, far = q, p, 1 - near, 1 - far
                uv = (o, near, o, far, i, far, i, near) if k < 2 else (i, near, i, far, o, far, o, near)
                wet = any(abs((s - at + n // 2) % n - n // 2) <= 3 for at, _ in rd.streams)
                loose = p >= art.PEBBLES - 2 and not wet          # in the water it is the stream that is slippery (ground.txt)
                return self.own[f"{'road' if k in (1, 2) else 'shoulder'}_{c}_pebbles_{p}{q}"], uv, DIRT if loose else PAVED if k in (1, 2) else SHOULDER_GROUND
            if k in (1, 2):
                return self.own[f"road_{c}_{a}{b}"], uv, DIRT if max(a, b) >= 4 else PAVED
            if rd.on_bridge[s] and rd.on_bridge[e]:
                return self.own["shoulder_bare"], uv, PAVED
            a, b = min(a, 1), min(b, 1)
            return self.own[f"shoulder_{c}_{a}{b}"], uv, DIRT if a and b else SHOULDER_GROUND
        return make

    def road_height(self, s):
        """The road's middle, or the canyon's floor between two lips."""
        rd = self.road
        for a, z, g in rd.gaps:
            if a < s < z:
                return rd.pos[a, 1] - g["deep"] + (0 if abs(s - a - 3) < 2 else 1.6)
        return rd.pos[s, 1]

    def plain(self, line0, line1, surface):
        """Bare asphalt between two lines (slice -> metres from the first road's middle, to the right)."""
        def make(s, length):
            e = (s + length) % self.road.n
            # Its grain has no lines to keep to, so its width is told in rough steps only.
            wide = max(.125, round(abs(line1(s) - line0(s) + line1(e) - line0(e)) / 2 / art.ROAD[0] * 4) / 4)
            u, low = [0, 0, wide, wide], 0
            near = 1 - (s % 2) / 2
            far = near - length / 2
            lift = max(0, math.ceil(-far))
            return self.own["road_bare"], (u[0] - low, near + lift, u[1] - low, far + lift, u[2] - low, far + lift, u[3] - low, near + lift), surface
        return make

    def rock_quad(self, v0, v1, turned=False):
        """Rock from v0 to v1 of its picture across."""
        def make(s, length):
            u = (s % 2) / 2
            z = u + length / 2
            return self.own[f"rock_{self.climate(s)}"], (u, v0, z, v0, z, v1, u, v1), SCENERY
        return make

    def section(self, b):
        """A block's columns (slice -> place, light) from left to right, and the quads between them (column, maker)."""
        rd, land = self.road, self.land
        cols, quads = [], []
        two, tunnel = rd.split[b], self.cover(b) == 1
        dark = lambda s: .20 + .55 * math.exp(-max(min(s % rd.n - self.run_of(b)[0], self.run_of(b)[1] - s % rd.n), 0) / 2.6)

        def line(x, lum):                                     # a line on the road's own plane, metres to the right
            cols.append(lambda s: (rd.pos[s] + rd.right[s] * x(s), lum(s)))

        def side_land(side):
            ks = range(NODES - 1, -1, -1) if side == 0 else range(NODES)
            for k in ks:
                cols.append(lambda s, k=k: (land.nodes[side][s][k], self.shade[side][s][k]))
                last = 0 if side == 0 else NODES - 1
                if k != last:
                    quads.append((len(cols) - 1, self.land_quad(side, k - 1 if side == 0 else k)))

        def tube(middle, which):
            """A tunnel's vault and floor round a line."""
            along = [0.0]
            pts = [(-w * Own.tube, y) for w, y in Own.vault] + [(w * Own.tube, y) for w, y in Own.vault[::-1]]
            v = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(np.array(pts), axis=0).T))]) / art.TILE
            v = np.round(v * 8) / 8
            edge = [lambda s: middle(s) - rd.half[s], middle, lambda s: middle(s) + rd.half[s]]
            wall = [lambda s: middle(s) - Own.tube, lambda s: middle(s) + Own.tube]

            def vault(x, y):
                def at(s):
                    first, last = self.run_of(b)
                    q = rd.pos[s] + rd.flat[s] * (middle(s) + x) + UP * y
                    mouth = s in (first % rd.n, last % rd.n)
                    if y > .1 and not mouth:                  # hewn: it goes in and out, never into the road's space
                        out = .9 * max(0.0, noise(q[None], 7.0, 71)[0] + .35) + .35 * noise(q[None], 2.9, 72)[0]
                        q = q + unit(rd.flat[s] * x * 1.0 + UP * max(y - 3.0, 0)) * max(out, 0.0)
                    return q, dark(s) * (.85 if y > 5 else 1.0)
                return at
            for k in range(5):
                cols.append(vault(*pts[k]))
                if k < 4:
                    quads.append((len(cols) - 1, self.rock_quad(v[k], v[k + 1])))
            quads.append((len(cols) - 1, self.plain(wall[0], edge[0], PAVED)))
            for i, x in enumerate(edge):
                line(x, dark)
                quads.append((len(cols) - 1, self.plain(x, edge[i + 1] if i < 2 else wall[1], PAVED)))
            for k in range(5, 10):
                cols.append(vault(*pts[k]))
                if k < 9:
                    quads.append((len(cols) - 1, self.rock_quad(v[k], v[k + 1])))

        sun = lambda s: self.road_sun[s]
        if tunnel:
            other = lambda s: rd.off[s] * (1 if rd.split_side[s] else -1)
            first = lambda s: 0.0
            order = [first] if not two else [first, other] if rd.split_side[b * PER_BLOCK + 4] else [other, first]
            for i, m in enumerate(order):
                tube(m, i)
        elif two:
            side = rd.split_side[b * PER_BLOCK + 4]
            sg = 1 if side else -1
            X = lambda i: (lambda s: sg * rd.across(s)[i])
            mid = lambda s: 0.0
            a1, a2, b2, b1, b0, b3 = (X(i) for i in range(6))
            far, near = (lambda s: sg * (rd.off[s] + rd.wall[s])), (lambda s: -sg * rd.half[s])
            island = [self.island(sg, t, up) for t, up in ((.16, .62), (.5, 1.0), (.84, .66))]
            # From the first road's own side over to the second's far edge.
            steps = [(near, None), (mid, self.plain), (a1, self.plain), (a2, self.plain), *((i, "rock") for i in island), (b2, "rock"), (b1, self.plain), (b0, self.plain), (b3, self.plain)]
            if sg > 0:
                side_land(0)
                quads.append((len(cols) - 1, self.road_quad(0)))
            else:
                side_land(0)
                quads.append((len(cols) - 1, self.road_quad(0)))
                steps = steps[::-1]
            v = 0.0
            for i, (x, how) in enumerate(steps):
                if x in island:
                    cols.append(x)
                else:
                    line(x, sun)
                if i + 1 == len(steps):
                    break
                nxt, kind = steps[i + 1][0], steps[i + 1][1] if sg > 0 else how
                if kind == "rock":
                    quads.append((len(cols) - 1, self.rock_quad(v, v + .5)))
                    v += .5
                else:
                    edge = {a1, a2} == {x, nxt} or {b1, b2} == {x, nxt}
                    quads.append((len(cols) - 1, self.plain(x, nxt, SHOULDER_GROUND if edge else PAVED)))
            quads.append((len(cols) - 1, self.road_quad(3)))
            side_land(1)
        else:
            side_land(0)
            quads.append((len(cols) - 1, self.road_quad(0)))
            for k, sg in enumerate((-1, 0, 1)):
                def at(s, sg=sg):
                    q = rd.pos[s] + rd.right[s] * sg * rd.half[s]
                    if rd.gap[s]:
                        q = q * [1, 0, 1] + UP * self.road_height(s)
                        return q, .25
                    return q, sun(s)
                cols.append(at)
                quads.append((len(cols) - 1, self.road_quad(k + 1)))
            side_land(1)
        return cols, quads

    def island(self, sg, t, up):
        """A line along the rock between two roads: t of the way over it, `up` of its height."""
        rd = self.road

        def at(s):
            _, a2, b2 = rd.across(s)[:3]
            wide = max(0.0, b2 - a2)
            run = min(t * wide, 1.0 + .10 * wide) if t < .5 else max(t * wide, wide - 1.0 - .10 * wide) if t > .5 else wide / 2
            q = rd.pos[s] + rd.flat[s] * sg * (a2 + run)
            high = min(1.15 * wide, 23.0) * up
            q = q + UP * (high * (1 + .16 * noise(q[None], 11.0, 81)[0]))
            return q, float(np.clip(self.road_sun[s] * (.95 if up == 1 else .7), .1, 1))
        return at

    line_lift = 0.0                  # the painted lines over the asphalt, metres

    def strips(self):
        rd, land = self.road, self.land
        n = rd.n
        self.light()
        self.faces()
        blocks = self.texblocks = Blocks(self.pictures)
        self.parts = []
        for b in range(self.count):
            tunnel = self.cover(b) == 1
            cols, quads = self.section(b)
            width = len(cols)
            grid = [[c((b * PER_BLOCK + r) % n) for c in cols] for r in ROWS]
            v = np.array([p for row in grid for p, _ in row])
            colour = SHADE + (SUNLIT - SHADE) * np.array([l for row in grid for _, l in row])[:, None]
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
                        data += polygon((z + c, z + c + 1, a + c + 1, a + c), blocks(pic, (*fl, *fr, *nr, *nl)))
                        if r1 - r0 == 1:
                            meta.append((s, c, surf, z + c, z + c + 1, a + c + 1))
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
                if rd.gap[s] or rd.gap[e]:
                    continue
                g = .5 if tunnel else float((self.road_sun[s] + self.road_sun[e]) / 2)
                deep = [max(rd.snow[k][s // 2], rd.snow[k][(s // 2 + 1) % (n // 2)]) for k in (0, 1)]
                if max(rd.pebbles[s // 2], rd.pebbles[(s // 2 + 1) % (n // 2)]) > 2:
                    deep = [5, 5]                                 # the paint gone with the asphalt
                lines = []
                hs, he, os_, oe = rd.half[s], rd.half[e], rd.off[s], rd.off[e]
                fs, fe = hs * rd.slant[s], he * rd.slant[e]           # the second road's, over a slice it goes across at a slant
                sg = 1 if rd.split_side[s] else -1
                two = rd.split[b]
                if deep[0] == 0 and not (two and sg < 0):
                    lines.append((-hs, -he, base.LANE_EDGE))
                if deep[1] == 0 and not (two and sg > 0):
                    lines.append((hs - .5, he - .5, base.LANE_EDGE))
                if max(deep) <= 3:
                    lines.append((-.25, -.25, base.LANE_MIDDLE))
                if two:
                    far = lambda o, h: sg * (o + h) - (.5 if sg > 0 else 0)
                    lines.append((far(os_, fs), far(oe, fe), base.LANE_EDGE))
                    if min(os_, oe) > 2 * max(hs, he) + 1:            # the two roads apart: each its own lines
                        lines.append((sg * os_ - .25, sg * oe - .25, base.LANE_MIDDLE))
                        for o0, o1, w in ((hs, he, -1), (os_ - fs, oe - fe, 1)):
                            lines.append((sg * o0 - (.5 if w * sg < 0 else 0), sg * o1 - (.5 if w * sg < 0 else 0), base.LANE_EDGE))
                for a0, a1, tb in lines:
                    i = [add(q + rd.normal[s if k < 2 else e] * self.line_lift, g) for k, q in enumerate((rd.pos[s] + rd.right[s] * a0, rd.pos[s] + rd.right[s] * (a0 + .5),
                                             rd.pos[e] + rd.right[e] * a1, rd.pos[e] + rd.right[e] * (a1 + .5)))]
                    lanes += polygon((i[2], i[3], i[1], i[0]), blocks.raw(tb))
                if tunnel or s == 0:
                    continue
                for side, sign in ((0, -1), (1, 1)):
                    near_gap = any(0 < a - s <= 9 or 0 <= s - z < 9 for a, z, _ in rd.gaps)
                    if not near_gap and any(land.weight[side][LEDGE][x] + land.weight[side][VISTA][x] < .3 for x in (s, e)):
                        continue
                    q = [land.nodes[side][x][0] + sign * rd.right[x] * .25 for x in (s, e)]
                    i = [add(q[0] + UP * 1.15, .9), add(q[1] + UP * 1.15, .9), add(q[1] - UP * .15, .6), add(q[0] - UP * .15, .6)]
                    rails += polygon(i, blocks(RAIL, WHOLE, 4), True)
            edges = self.dress(b, add)
            if extra_v:
                v, colour = np.vstack([v, np.array(extra_v)]), np.vstack([colour, np.array(extra_c)])
            self.parts.append(dict(v=v, c=colour, levels=levels, meta=meta, lanes=bytes(lanes), rails=bytes(rails), edges=bytes(edges),
                                   width=width, main=9 * width, per_slice=per_slice))

    def dress(self, b, add):
        """Sand and stones run up against each rock's foot."""
        rd, land, blocks = self.road, self.land, self.texblocks
        n = rd.n
        out = bytearray()
        if self.cover(b) == 1:
            return out
        for side, sign in ((0, -1), (1, 1)):
            P, steep, shade = land.nodes[side], self.steep[side], self.shade[side]
            for r in range(PER_BLOCK):
                s = (b * PER_BLOCK + r) % n
                e, half = (s + 1) % n, (s % 2) / 2
                for k in range(1, NODES - 1):
                    if not steep[s][k] or self.drop[side][s][k] or steep[s][k - 1] or P[s][k + 1][1] <= P[s][k][1] + 1 or P[e][k + 1][1] <= P[e][k][1] + 1:
                        continue
                    if k == 1 and rd.on_bridge[s]:
                        continue
                    i = []
                    for x, t, off in ((s, 0, .5), (e, 0, .5), (e, 1, 0), (s, 1, 0)):
                        way = P[x][k + 1] - P[x][k]
                        long = np.linalg.norm(way)
                        o = unit(np.cross(rd.fwd[x], way))
                        o = o if o @ (UP * .3 - sign * rd.flat[x]) > 0 else -o
                        i.append(add(P[x][k] + way * (min(.92, art.FRINGE[1] / long) if t else -.3 / long) + o * (.16 + off), min(1, shade[x][k] * 1.05)))
                    out += polygon(i, blocks(self.own[f"fringe_{self.climate(s)}"], (half, 1 - INSET, half + .5, 1 - INSET, half + .5, INSET, half, INSET), 4), True)
        return out

    # -- what stands on it ------------------------------------------------

    def scenery(self):
        rd, land, blocks = self.road, self.land, self.texblocks
        n = rd.n
        rng = np.random.default_rng(self.spec["seed"])
        self.things = [[] for _ in range(self.count)]
        put = lambda s, t: self.things[(s % n) // PER_BLOCK].append(t)
        self.boxes = []
        self.drive = land.limit
        self.gantry(put)
        self.waters(put)
        self.arches(put)
        self.growth(put, rng)
        self.rocks(put, rng)
        self.signs(put)
        self.covers(put)
        self.lip_boards(put)

    def lit(self, side, s, d):
        q = self.land.profile[side][s][:, 0] - self.road.out[side][s]
        return .35 + .65 * float(self.shade[side][s][int(np.clip(np.searchsorted(q, d), 0, NODES - 1))])

    def growth(self, put, rng):
        """Pines and scrub on the wetter side, cacti and sagebrush on the dry one, in clumps."""
        rd, land, blocks = self.road, self.land, self.texblocks
        n = rd.n
        bare = np.zeros(n, bool)                              # nothing by a stream, a jump, or the tunnels' mouths
        for s, _ in rd.streams:
            bare[s - 2:s + 3] = True
        for a, z, _ in rd.gaps:
            bare[a - 2:z + 3] = True
        for b in range(self.count):
            if self.cover(b) == 1:
                continue
            med = rd.med[b * PER_BLOCK + 4]
            wide = max(land.strip[k][b * PER_BLOCK + 4] for k in (0, 1)) > 9
            trees = rng.poisson((6.2 if med else 2.0) + 1.3 * wide + 2.5 * (land.kind[0][b * PER_BLOCK + 4] == RUNOFF))
            scrub = rng.poisson((3.0 if med else 2.8) + 1.2 * wide)
            tries = 0
            while trees + scrub > 0 and tries < 90:
                tries += 1
                big = trees > 0
                s, side = b * PER_BLOCK + int(rng.integers(8)), int(rng.integers(2))
                E, W, kind = land.reach[side][s], self.drive[side][s], land.kind[side][s]
                if bare[s] or kind in (BRIDGE, VISTA, TOWN, TERRACE, GULLY) or (kind == GORGE and s % 3):
                    continue
                first = {CLIFF: 6.5, LEDGE: 60.0, COVE: 27.0, CASCADE: 24.0}.get(kind, W + 2.0)
                if kind in (OPEN, VERGE, RUNOFF) and rng.random() < .55:      # on the open ground too
                    first = 5.0 if big else 3.0
                most = min(E - 2, 66)
                if first + 1 > most:
                    continue
                d = first + (most - first) * rng.random() ** (2.1 if med else 1.5)
                if -1.8 < d - W < 1.8:
                    d = W + 1.8 + rng.uniform(0, 2)
                at = land.ground(side, s, d)
                if noise(at[None], 34.0, 555)[0] < -.15 + .4 * rng.random() - .2:
                    continue
                a, z = land.ground(side, s, d - 1.5), land.ground(side, s, d + 1.5)
                if abs(z[1] - a[1]) > (2.8 if big else 3.4):
                    continue
                light = self.lit(side, s, d)
                driven = d < W
                turn = rng.uniform(0, 6.28)
                if big:
                    trees -= 1
                    r = rng.random()
                    if med and r < .92 and not (kind == RUNOFF and driven):
                        name = PINES[0] if r < .36 else PINES[1] if r < .72 else PINES[2]
                        h = {PINES[0]: rng.uniform(10, 14.5), PINES[1]: rng.uniform(9, 14), PINES[2]: rng.uniform(4.5, 7)}[name]
                        t = tree(at - UP * .35, self.own[name], h, h * {PINES[0]: .52, PINES[1]: .40, PINES[2]: .36}[name], turn, blocks, light)
                    elif r < .72 or med and kind != RUNOFF:
                        h = rng.uniform(3.8, 6.4)
                        t = tree(at - UP * .2, CACTUS if rng.random() < .5 else CACTUS_BACK, h, h * .5, turn, blocks, light)
                    else:
                        h = rng.uniform(3.6, 6.0)
                        t = tree(at - UP * .2, DESERT_TREES[int(rng.integers(3))], h, h * .62, turn, blocks, light)
                    t.solid = int(driven)
                else:
                    scrub -= 1
                    if med and rng.random() < .55:
                        h = rng.uniform(1.6, 3.0)
                        t = tree(at - UP * .25, DESERT_TREES[int(rng.integers(3))], h, h * .85, turn, blocks, light)
                    else:
                        t = Thing(at)
                        h, w = rng.uniform(.8, 1.5), rng.uniform(.8, 1.4)
                        for k in (0, 1):
                            r_ = np.array([math.cos(turn + k * math.pi / 2), 0, math.sin(turn + k * math.pi / 2)]) * w
                            f = at - UP * .12
                            t.quad([f - r_ + UP * h, f + r_ + UP * h, f + r_, f - r_], blocks(SAGE, WHOLE, 4), light, True)
                put(s, t)

    def rocks(self, put, rng):
        rd, land = self.road, self.land
        for b in range(self.count):
            if self.cover(b) == 1:
                continue
            for _ in range(rng.poisson(.55)):
                s, side = b * PER_BLOCK + int(rng.integers(8)), int(rng.integers(2))
                kind, W = land.kind[side][s], self.drive[side][s]
                if kind in (BRIDGE, LEDGE, VISTA, GULLY, TOWN, TERRACE) or rd.gap[s]:
                    continue
                size = rng.uniform(.7, 2.4)
                d = W + size + .9 + rng.uniform(0, 4)
                if d + 2 > land.reach[side][s] or abs(land.ground(side, s, d + 1)[1] - land.ground(side, s, d - 1)[1]) > 2.4:
                    continue
                put(s, self.boulder(land.ground(side, s, d) - UP * .3 * size, size, int(rng.integers(1 << 30)), self.lit(side, s, d), self.climate(s)))
        for s, st in rd.streams:                              # stones in and beside the water, clear of the road
            side, sign = (("left", "right").index(st["side"]), -1 if st["side"] == "left" else 1)
            for _ in range(11):
                k, d = int(rng.integers(-1, 3)), rng.uniform(5, 19)
                q = land.ground(side, s + k, d)
                q = q + rd.fwd[s] * (rng.uniform(4.5, 7.5) * (1 if k > 0 else -1) - (k * rd.step))
                q[1] = self.land.water[rd.streams.index((s, st))] - .1
                size = rng.uniform(.35, 1.0)
                put(s, self.boulder(q, size, int(rng.integers(1 << 30)), .8, self.climate(s)))
                if d < self.drive[side][s]:
                    self.boxes.append((q, np.array([1.0, 0, 0]), np.array([0, 0, 1.0]), size * .7, size * .7, 1.5)) if size > .6 else None

    def boulder(self, at, size, seed, light, climate):
        t = base.boulder(at, size, seed, self.texblocks, light, self.own[f"rock_{climate}"])
        sand = self.texblocks(self.own[f"rock_{climate}"], (0, .5, .25, .25, .5, .5, .5, .5))
        snow = {i for key, i in self.texblocks.at.items() if isinstance(key, tuple) and key[0] == base.SNOW}
        t.q = [(*q[:4], sand if q[4] in snow else q[4], q[5]) for q in t.q]
        return t

    def snow_cap(self, *a, **k):
        """No snow here."""

    def gantry(self, put):
        """The start's timber gantry (Raceway #2's), on feet of stone."""
        rd, own, blocks = self.road, self.own, self.texblocks
        s = 1
        p, r, f = rd.pos[s], rd.flat[s], unit(np.array([rd.fwd[s][0], 0, rd.fwd[s][2]]))
        t = Thing(p + UP * 6)
        reach, low, high = rd.wall[s] + 1.0, 6.0, 8.2
        Q = lambda a, y, b: p + r * a + UP * y + f * b
        for e in (-1, 1):
            a = e * reach
            for da in (0, 1.5):
                for b in (-.7, .7):
                    self.timber(t, Q(a + e * da, -1.0, b), Q(a + e * da, high + .5, b), .34)
            for y0, y1 in ((.4, 2.9), (3.1, 5.6)):
                self.timber(t, Q(a, y0, -.7), Q(a + e * 1.5, y1, -.7), .16, .7)
                self.timber(t, Q(a + e * 1.5, y0, .7), Q(a, y1, .7), .16, .7)
            stone = blocks(own["stone"], (0, 0, 1, 0, 1, .5, 0, .5))
            t.box(Q(a + e * .75, -1.0, 0), r, f, 2.5, 2.0, 2.4, stone, .9)
            self.boxes.append((Q(e * (reach + .8), 0, 0), r, f, 1.25, 1.2, 5.0))
        for y in (low, high):
            for b in (-.55, .55):
                self.timber(t, Q(-reach, y, b), Q(reach, y, b), .30)
        for face, z in ((-1, -.78), (1, .78)):
            a = -face
            t.quad([Q(-a * 5.2, high - .1, z), Q(a * 5.2, high - .1, z), Q(a * 5.2, low + .05, z), Q(-a * 5.2, low + .05, z)], blocks(own["start"], WHOLE), 1.0, True)
        put(s, t)

    def waters(self, put):
        """The streams over the road and their falls, and the river at the bottom of each jump's canyon."""
        rd, land, blocks = self.road, self.land, self.texblocks
        n = rd.n
        self.wet = []
        water = lambda a, z: blocks(STREAM, (0, 0, 1, 0, 1, 1, 0, 1))
        for q, (s, st) in enumerate(rd.streams):
            up = ("left", "right").index(st["side"])
            sign = 1 if up else -1
            level = land.water[q]
            f = unit(rd.fwd[s] * [1, 0, 1])
            foot = lambda x: rd.pos[s] + rd.flat[s] * x
            head = rd.out[up][s] + land.strip[up][s] + .8
            t = Thing(foot(0) * [1, 0, 1] + UP * level)
            edges = list(np.arange(-7, 1)) + [1]
            xs = [sign * head] + [sign * (head - (head + 74) * i / 9) for i in range(1, 10)]
            ring = []
            for i, x in enumerate(xs):
                bend = 0 if abs(x) < 16 else 5.0 * math.sin((abs(x) - 16) / 17.0) * (1 if x * sign > 0 else -1)
                if x * sign > 0:
                    bend *= .35
                half = Own.stream_half * (1 + .18 * math.sin(i * 1.9))
                fall = -land.tail_fall(-x * sign - rd.out[1 - up][s])
                ring.append([foot(x) * [1, 0, 1] + f * (bend + k * half) + UP * (level + fall) for k in (-1, 0, 1)])
            for a, z in zip(ring, ring[1:]):
                for k in (0, 1):
                    t.quad([a[k], z[k], z[k + 1], a[k + 1]], water(0, 0), .95, True)
            put(s, t)
            for t in self.tail(ring[-3:], -sign * rd.flat[s], water(0, 0)):
                put(s, t)
            near = [p for p in ring if abs((p[1] - rd.pos[s]) @ rd.flat[s]) < 44]
            self.wet.append((level, [p[0] for p in near] + [p[2] for p in near[::-1]]))
            # The falls: over the cove's own rock, a step in front of it.
            heights = Own.fall_high[st["falls"]]
            tiers = [(1, 4)] if st["falls"] == 1 else [(1, 4), (5, 6)]
            for (k0, k1) in tiers:
                face = Thing(land.nodes[up][s][k0])
                half = Own.fall_wide / 2
                out = []
                for m in (-1, 0, 1):                          # three uprights, from its lip down
                    at = [(land.nodes[up][s][k] * (1 - abs(m) * half / rd.step) + land.nodes[up][(s + m) % n][k] * (abs(m) * half / rd.step)) for k in range(k0, k1 + 1)]
                    back = max((p - rd.pos[s]) @ rd.flat[s] * -sign for p in at)          # the furthest out of its face
                    line = []
                    for i, p in enumerate(at):
                        x = (p - rd.pos[s]) @ rd.flat[s] * sign
                        share = i / (len(at) - 1)
                        x = min(x, -back + 2.4 * share ** 2) - .55
                        line.append(foot(sign * x) * [1, 0, 1] + f * ((p - rd.pos[s]) @ f) + UP * (p[1] + (.25 if i == len(at) - 1 else -.4 if i == 0 else 0)))
                    out.append(line[::-1])
                rows = len(out[0])
                # v by how far the water has come; u once over the whole fall, whose sides the renderer frays.
                came = np.concatenate([[0], np.cumsum([np.linalg.norm(out[1][i + 1] - out[1][i]) for i in range(rows - 1)])])
                came = np.round(came / came[-1] * 8) / 8
                for m in (0, 1):
                    for i in range(rows - 1):
                        v0, v1 = came[i], came[i + 1]
                        face.quad([out[m][i], out[m + 1][i], out[m + 1][i + 1], out[m][i + 1]], blocks(self.fall_picture, (m / 2, v0, .5 + m / 2, v0, .5 + m / 2, v1, m / 2, v1)), 1.0, True)
                put(s, face)
                if k1 == 4:                                    # the water over the terrace to the next fall, or out of the rock
                    top = [o[0] for o in out]
                    end = 5
                    back = [land.nodes[up][(s + m) % n][end] * (half / rd.step) + land.nodes[up][s][end] * (1 - half / rd.step) for m in (-1, 0, 1)]
                    for m in (0, 1):
                        face.quad([back[m] + UP * .3, back[m + 1] + UP * .3, top[m + 1], top[m]], water(0, 0), .95, True)
        for a, z, g in rd.gaps:
            if not g.get("river"):
                continue
            c = a + Own.gap // 2
            level = rd.pos[a, 1] - g["deep"] + 1.3
            t = Thing(rd.pos[c] * [1, 0, 1] + UP * level)
            xs = np.linspace(-rd.wall[c] - 104, rd.wall[c] + 104, 11)
            line = [rd.pos[c] * [1, 0, 1] + rd.flat[c] * x + UP * level for x in xs]
            f = unit(rd.fwd[c] * [1, 0, 1]) * 7.0
            for p, q in zip(line, line[1:]):
                t.quad([p - f, q - f, q + f, p + f], water(0, 0), .7, True)
            put(c, t)

    def drops(self):
        if not hasattr(self, "_drops"):
            self._drops = [desert_backdrop.Backdrop(self, sp) for sp in self.spec["backdrops"]]
        return self._drops

    def tail(self, ring, way, block, far=330.0, step=15.0):
        """A stream's water past the road's own land, down the gorge the backdrop has for it."""
        end = ring[-1][1]
        flat = lambda p: p * [1, 0, 1]
        for drop in self.drops():
            for v in drop.spec.get("valleys", []):
                line = [np.array([x, 0, z], float) for x, z, _ in v["line"]]
                line = [p for p in line if (p - flat(end)) @ way > 12 or np.linalg.norm(p - flat(end)) > 60]
                if np.linalg.norm(flat(end) - np.array([v["line"][0][0], 0, v["line"][0][1]])) > 90:
                    continue
                path = [flat(end)] + line
                came = np.concatenate([[0], np.cumsum([np.linalg.norm(b - a) for a, b in zip(path, path[1:])])])
                at = np.arange(0, min(far, came[-1]) + 1, step)
                fine = np.stack([np.interp(at, came, [p[k] for p in path]) for k in range(3)], 1)
                for _ in range(3):                            # no corners in a stream
                    fine[1:-1] = (fine[:-2] + 2 * fine[1:-1] + fine[2:]) / 4
                rows, level = [ring[-1]], end[1]
                for i in range(1, len(fine)):
                    go = unit(fine[min(i + 1, len(fine) - 1)] - fine[i - 1])
                    out = np.array([go[2], 0, -go[0]])
                    half = Own.stream_half * (.82 + .16 * math.sin(i * 1.3))
                    out = out * (1 if out @ (ring[-1][2] - ring[-1][0]) > 0 else -1)
                    bed = max(drop.ground(*(fine[i] + out * k * half * .7)[[0, 2]]) for k in (-1, 0, 1))
                    level = min(level - .1, bed + .35)
                    rows.append([fine[i] + out * k * half + UP * level for k in (-1, 0, 1)])
                things = []
                for i in range(0, len(rows) - 1, 6):
                    t = Thing(rows[i][1])
                    for a, z in zip(rows[i:i + 7], rows[i + 1:i + 7]):
                        for k in (0, 1):
                            t.quad([a[k], z[k], z[k + 1], a[k + 1]], block, .95, True)
                    things.append(t)
                return things
        return []

    def arches(self, put):
        """The bridge: the canyon's floor under it, a parapet's rail to see from the road, and a span of arches a block."""
        rd, land, blocks = self.road, self.land, self.texblocks
        if not rd.bridge:
            return
        a, z = rd.bridge
        self.bridge_high, self.spans = 48.0, []
        for b in range(a // PER_BLOCK, z // PER_BLOCK):
            t = Thing(rd.pos[b * PER_BLOCK + 4] - UP * 20)
            for s in range(b * PER_BLOCK, b * PER_BLOCK + PER_BLOCK):
                L, R = land.nodes[0], land.nodes[1]
                low = lambda p, s: p * [1, 0, 1] + UP * min(p[1], rd.pos[s, 1] - .6)
                mid = lambda s: (low(L[s][2], s) + low(R[s][2], s)) / 2 - UP * .6
                q = [(low(L[x][2], x), mid(x), low(R[x][2], x)) for x in (s, s + 1)]
                u = (s % 2) / 2
                steep = abs(q[0][1][1] - q[1][1][1]) > 5.0
                pic = self.own[f"{'rock' if steep else 'ground'}_{self.climate(s)}"]
                for k in (0, 1):
                    t.quad([q[1][k], q[1][k + 1], q[0][k + 1], q[0][k]], blocks(pic, (u + .5, k, u + .5, k + 1, u, k + 1, u, k)), .34, True)
            put(b * PER_BLOCK, t)
            s0, s1 = b * PER_BLOCK, b * PER_BLOCK + PER_BLOCK
            p, q = rd.pos[s0], rd.pos[s1]
            along = unit((q - p) * [1, 0, 1])
            wide = float(np.linalg.norm((q - p) * [1, 0, 1]))
            self.span = wide
            # A model of the renderer's, so that it is there from the valleys as well (props.txt).
            self.spans.append(((p + q) / 2 + UP * (1.35 - self.bridge_high), along, wide))

    def signs(self, put):
        """Chevrons round hairpins, a bend's sign before them, and a jump's sign before each canyon, from both ways."""
        rd, land, blocks = self.road, self.land, self.texblocks
        n = rd.n
        tight = (np.abs(rd.curve) > 1 / 78.0) & ~rd.in_tunnel & (rd.off < 1)
        s, self.hairpins = 0, []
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
                    f, r = unit(np.array([rd.fwd[q][0], 0, rd.fwd[q][2]])), rd.flat[q]
                    at = land.nodes[side][q][0] + sign * rd.right[q] * (.12 if land.limit[side][q] > 3 else max(.12, land.limit[side][q] - .15))
                    face = unit(-f * .45 - sign * r * .9)
                    across = unit(np.cross(UP, -face))
                    t = Thing(at)
                    p = [at + across * a + UP * y for a, y in ((-.95, 3.0), (.95, 3.0), (.95, 1.1), (-.95, 1.1))]
                    t.quad(p, blocks(CHEVRON, FLIP if right else WHOLE), 1.0, True)
                    t.box(at + face * -.12 - UP * .4, across, face, .14, 3.2, .14, blocks(self.own["beam"], (0, 0, .25, 0, .25, 1, 0, 1)), .8)
                    t.solid = 2
                    put(q, t)
                self.sign(put, s - 14, BEND_LEFT, mirror=right)
            s = e
        for a, z, _ in rd.gaps:
            for lip, way in ((a, -1), (z, 1)):
                for k in (9, 24):
                    for side in (-1, 1):
                        self.sign(put, lip + way * k, self.own["jump"], side=side, big=1.5)

    def sign(self, put, s, picture, mirror=False, side=1, big=1.0):
        rd, blocks = self.road, self.texblocks
        s %= rd.n
        at = self.land.nodes[1 if side > 0 else 0][s][0] + side * rd.right[s] * (.5 + .4 * (big - 1))
        f, r = unit(np.array([rd.fwd[s][0], 0, rd.fwd[s][2]])), rd.flat[s]
        t = Thing(at)
        d = 1.0 * big
        c = at + UP * (2.2 + d)
        if big > 1:                                          # its picture is upright once it stands on its point
            corners = [c + UP * d, c + r * d, c - UP * d, c - r * d]
        else:
            corners = [c + (UP - r) * d * .8, c + (UP + r) * d * .8, c + (r - UP) * d * .8, c - (UP + r) * d * .8]
        t.quad([q - f * .1 for q in corners], blocks(picture, FLIP if mirror else WHOLE), 1.0)
        t.quad([q + f * .1 for q in (corners[1], corners[0], corners[3], corners[2])] if big == 1 else [q + f * .1 for q in (corners[0], corners[3], corners[2], corners[1])],
               blocks(picture, WHOLE if mirror or big > 1 else FLIP), 1.0)
        t.box(at - UP * .4, r, f, .16, 2.6 + d, .16, blocks(self.own["beam"], (0, 0, .25, 0, .25, 1, 0, 1)), .8)
        t.solid = 2
        put(s, t)

    def lip_boards(self, put):
        """Each lip's edge: a beam of black and yellow over the drop."""
        rd, blocks = self.road, self.texblocks
        for a, z, _ in rd.gaps:
            for lip, way in ((a, 1), (z, -1)):
                p, r, f = rd.pos[lip], rd.right[lip], unit(rd.fwd[lip] * [1, 0, 1]) * way
                t = Thing(p - UP * 1.0 + f * .3)
                w = rd.wall[lip]
                blk = blocks(self.own["hazard"], (0, 0, 4, 0, 4, 1, 0, 1))
                A, B = p - r * w - UP * .02, p + r * w - UP * .02
                t.quad([A + f * .35, B + f * .35, B + f * .35 - UP * .9, A + f * .35 - UP * .9], blk, .9, True)
                t.quad([A, B, B + f * .35, A + f * .35], blocks(self.own["concrete"], (0, 0, 3, 0, 3, .25, 0, .25)), 1.0, True)
                put(lip if way > 0 else lip - 1, t)

    def covers(self, put):
        """The tunnels' mouths; their lamps are desert_props.py's (tunnel_lamps)."""
        for b in range(self.count):
            if self.cover(b) != 1:
                continue
            if self.cover(b - 1) != 1:
                self.portal(put, b * PER_BLOCK, 1)
            if self.cover(b + 1) != 1:
                self.portal(put, b * PER_BLOCK + PER_BLOCK, -1)

    def portal(self, put, s, way):
        """The cliff the two tunnels go into: rock from their mouths' edges up and out over the land on either side."""
        rd, land, blocks = self.road, self.land, self.texblocks
        s %= rd.n
        p, r, f = rd.pos[s], rd.flat[s], unit(np.array([rd.fwd[s][0], 0, rd.fwd[s][2]])) * way
        o = rd.off[s] * (1 if rd.split_side[s] else -1)
        mouths = sorted([0.0, o]) if rd.off[s] > 1 else [0.0]
        cols = []                                             # (x, where the face starts there)
        half = [(-w * Own.tube, y) for w, y in sorted(Own.vault, key=lambda q: -q[0]) if y > 0]
        arch = half + [(-x, y) for x, y in half[::-1][1:]]
        first, last = mouths[0] - 1.10 * Own.tube, mouths[-1] + 1.10 * Own.tube
        for x in (-38, -28, -19, -12, -6):
            cols.append((first + x, -2.0))
        for i, m in enumerate(mouths):
            cols.append((m - 1.10 * Own.tube, -2.0))
            cols += [(m + x, y) for x, y in arch]
            cols.append((m + 1.10 * Own.tube, -2.0))
            if i + 1 < len(mouths):
                a, z = m + 1.10 * Own.tube, mouths[i + 1] - 1.10 * Own.tube
                cols += [(a + (z - a) * t, -2.0) for t in (.33, .67)]
        for x in (6, 12, 19, 28, 38):
            cols.append((last + x, -2.0))

        def floor(x):
            side = 0 if x < 0 else 1
            prof = land.profile[side][s]
            return float(np.interp(abs(x), prof[:, 0], prof[:, 1])) - 2.0
        top = lambda x: Own.portal + 3.0 * math.cos(x / 17.0) + 2.2 * noise(np.array([[x, s, 0.0]]), 11.0, 8)[0]
        grid = []
        for x, low in cols:
            high = max(top(x), floor(x) + 3.0)
            col = []
            for k, t in enumerate((0, .22, .5, .78, 1.0)):
                y = low + (high - low) * t
                q = p + r * x + UP * y + f * (.3 + 1.0 * t + 4.5 * t ** 3)
                col.append(q - f * (noise(q[None], 7.0, 12)[0] * 1.5 * (0 if k == 0 and low > 0 else 1)))
            grid.append((col, x, low))
        t = Thing(p + UP * 9)
        rock = self.own[f"rock_{self.climate(s)}"]
        lit = float(np.clip((-f) @ base.SUN * .8 + .45, .2, 1))
        for (a, xa, la), (z, xz, lz) in zip(grid, grid[1:]):
            if abs(xz - xa) < .01 and la == lz:               # (at a mouth's edge two columns stand over each other: their strip shuts the slit)
                continue
            for k in range(4):
                u = [round((x + 60) / art.TILE * 4) / 4 for x in (xa, xz)]
                u = [u[0] - math.floor(u[0]), max(u[1], u[0] + .125) - math.floor(u[0])]
                v = [(3 - k) % 2 / 2, (3 - k) % 2 / 2 + .5] * 2
                t.quad([a[k + 1], z[k + 1], z[k], a[k]], blocks(rock, (u[0], v[0], u[1], v[2], u[1], v[3], u[0], v[1])), lit, True)
            back = lambda q: q + f * 22 - UP * 1.5
            t.quad([back(a[4]), back(z[4]), z[4], a[4]], blocks(self.own[f"ground_{self.climate(s)}"], (0, 0, 1, 0, 1, 2, 0, 2)), .95, True)
        put(s if way > 0 else s - 1, t)

    # -- writing ----------------------------------------------------------

    def told_middle(self, b):
        """A jump's block has its middle halfway down the canyon, for a view that looks after a falling car."""
        deep = sum(g["deep"] for a, _, g in self.road.gaps if a // PER_BLOCK == b)
        return self.middle(b) - UP * deep * 1.2

    def as_road(self, s, surf, normal):
        return surf in (PAVED, SHOULDER_GROUND) or surf == DIRT and normal @ self.road.normal[s] > .99

    def slices(self):
        rd = self.road
        return [dict(pos=tuple(rd.pos[s]), normal=tuple(rd.normal[s]), forward=tuple(rd.fwd[s]), right=tuple(rd.right[s]),
                     left_wall=float(rd.out[0][s] + self.land.edge[0][s]), right_wall=float(rd.out[1][s] + self.land.edge[1][s]), road_half=float(rd.half[s]),
                     curvature=float(rd.curve[s]), spacing=float(rd.step)) for s in range(rd.n)]

    def islands_stop(self, b):
        """Whether what stands between the two roads of the split at block b stops a car."""
        return True

    def split_masks(self, data):
        """A split's nodes: which sixteenths of the way over, left to right, can be driven on."""
        rd = self.road
        out = bytearray(data)
        at0 = len(out) - 36 * rd.n
        self.masks = {}
        for s in np.nonzero(rd.off > 0)[0]:
            left, right = (rd.out[k][s] + self.land.edge[k][s] for k in (0, 1))
            sg = 1 if rd.split_side[s] else -1
            _, a2, b2 = rd.across(s)[:3]
            i0, i1 = sorted((sg * a2, sg * b2))
            mask = 0
            for bit in range(16):
                x0, x1 = (-left + (15 - bit + e) / 16 * (left + right) for e in (0, 1))
                inside = max(0, min(x1, i1) - max(x0, i0))
                if inside < .5 * (x1 - x0):
                    mask |= 1 << bit
            struct.pack_into("<H", out, at0 + 36 * s + 12, mask)
            wide = min(127, int(round(rd.off[s] + rd.half[s])))
            out[at0 + 36 * s + (27 if sg > 0 else 23)] = wide
            self.masks[int(s)] = mask
        return bytes(out)

    def write(self, out, name, label):
        super().write(out, name, label)
        rd = self.road
        col = out / f"tr{self.spec['base']:02x}.col"
        col.write_bytes(self.split_masks(col.read_bytes()))
        for tail, way in (("f", 1), ("r", -1)):               # the opponents' speeds: fast enough at each jump, whichever way
            speeds = bytearray((out / f"speeds{tail}.bin").read_bytes())
            for a, z, g in rd.gaps:
                lip = a if way > 0 else z
                for k in range(-4, 30):
                    i = ((lip - way * k) % rd.n) // 2
                    speeds[i] = max(speeds[i], math.ceil(g.get("clears", Own.clears) * 1.12))
            (out / f"speeds{tail}.bin").write_bytes(speeds)
        for kind, haze in Own.haze.items():                   # the far land in haze (the nights are the game's own)
            hrz = out / f"3tr{self.spec['base']:02d}{kind}.hrz"
            set_haze(hrz, haze)
        flat = lambda pts: " ".join(f"{v:.1f}" for p in pts for v in (p[0], p[2]))
        lines = [(out / "ground.txt").read_text().rstrip("\n")]
        for b, m, side in rd.splits:                          # the rock between two roads
            if not self.islands_stop(b):
                continue
            sg = 1 if side else -1
            near, far = [], []
            for s in range(b * PER_BLOCK, (b + m) * PER_BLOCK + 1):
                _, a2, b2 = rd.across(s)[:3]
                if b2 - a2 > .6:
                    near.append(rd.pos[s] + rd.flat[s] * sg * a2)
                    far.append(rd.pos[s] + rd.flat[s] * sg * b2)
            lines.append("island " + flat(near + far[::-1]))
        for a, z, g in rd.gaps:
            lines.append(f"pit {min(rd.pos[a, 1], rd.pos[z, 1]):.2f} {a} {z} {rd.wall[a] + g.get('beside', 30):.1f} {g['deep']} {g.get('clears', Own.clears)}")
        for level, ring in self.wet:
            lines.append(f"stream {level:.2f} " + flat(ring))
        lines += ["box " + " ".join(f"{v:.3f}" for v in box) for box in self.beyond(out)]
        (out / "ground.txt").write_text("\n".join(lines) + "\n")

    def beyond(self, out):
        """What the renderer draws by itself: the land past the road's, the bridge, the arch, the town, the ruins (props.txt)."""
        spec = self.spec
        folder = base.ROOT / "assets" / "objects" / spec["props"]["folder"]
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.nfm"):
            old.unlink()
        # The road's baked light, in the corners the game takes its hour's light from (native_world_objects.cpp, hourLight).
        made = np.concatenate([np.clip(np.round(p["c"]), 0, 255)[::3] for p in self.parts[:40:4]]).mean(0)
        lines = [f"# {spec['name']}: tools/build_desert_track.py's", "made " + " ".join(f"{v:.2f}" for v in made)]
        for drop in self.drops():
            sp = drop.spec
            for kind in ("rock", "ground"):
                make, side, _ = self.own.makers[f"{kind}_{sp['climate']}"]
                make(side).convert("RGB").save(folder / f"{kind}_{sp['climate']}.png", compress_level=6)
            lines += drop.write(folder, sp["name"], (f"rock_{sp['climate']}.png", f"ground_{sp['climate']}.png"))
        lines += ["mist " + " ".join(map(str, m)) for m in spec["mists"]]
        more, boxes = desert_props.build(self, folder)
        (out / "props.txt").write_text("\n".join(lines + more) + "\n")
        return boxes

    def write_textures(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        names = {}
        for i, (raw, make, side, small) in self.pictures.own.items():
            names[i] = f"{small}_{base.fnv(raw):08x}.png"
            make(side).save(folder / names[i], compress_level=6)
        mark = f"# {self.spec['name']}'s"
        lines = [x for x in base.MODELS.read_text(encoding="utf-8").splitlines() if mark not in x]
        for name in PINES:
            lines.append(f"{names[self.own[name]]} {name}.mesh {name}.png   {mark} {name.replace('_', ' ')} (make_pines.py)")
        base.MODELS.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def preview(self, path):
        rd, land = self.road, self.land
        W, H = 1500, 1300
        img = Image.new("RGB", (W, H), (20, 24, 30))
        d = ImageDraw.Draw(img)
        P = rd.pos[:, [0, 2]]
        k = min((W - 160) / np.ptp(P[:, 0]), (H - 400) / np.ptp(P[:, 1]))
        at = lambda q: (80 + (q[0] - P[:, 0].min()) * k, 80 + (P[:, 1].max() - q[1]) * k)
        tone = {"med": (.86, 1.0, .72), "dry": (1.0, .80, .58)}
        for side in (0, 1):
            N = land.nodes[side]
            for s in range(rd.n):
                if rd.in_tunnel[s]:
                    continue
                e = (s + 1) % rd.n
                for j in range(NODES - 1):
                    lum = 70 + 150 * float(self.shade[side][s][j]) if hasattr(self, "shade") else 150
                    if N[s][j][1] < rd.pos[s, 1] - 6:
                        lum *= .45
                    d.polygon([at(N[s][j][[0, 2]]), at(N[e][j][[0, 2]]), at(N[e][j + 1][[0, 2]]), at(N[s][j + 1][[0, 2]])], fill=tuple(int(lum * c) for c in tone[self.climate(s)]))
        for level, ring in getattr(self, "wet", []):
            d.polygon([at(p[[0, 2]]) for p in ring], fill=(70, 150, 200))
        for s in range(rd.n):
            e = (s + 1) % rd.n
            c = (232, 120, 40) if self.cover(s // 8) else (250, 60, 200) if rd.gap[s] else (240, 240, 240) if rd.on_bridge[s] and rd.on_bridge[e] else (40, 40, 44)
            d.line([at(P[s]), at(P[e])], fill=c, width=5)
            if rd.off[s] > 0 or rd.off[e] > 0:
                d.line([at(rd.second(s)[[0, 2]]), at(rd.second(e)[[0, 2]])], fill=c, width=5)
            if s % 100 == 0:
                d.text(at(P[s] + 14), str(s), fill=(20, 20, 200))
        y = rd.pos[:, 1]
        d.line([(80 + s / rd.n * (W - 160), H - 30 - (y[s] - y.min()) / np.ptp(y) * 200) for s in range(rd.n)], fill=(120, 200, 255), width=2)
        d.text((80, H - 262), f"height {y.min():.0f} to {y.max():.0f} m, lap {rd.length:.0f} m", fill=(255, 255, 255))
        img.save(path)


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
    c = Desert(spec)
    rd = c.road
    y = rd.pos[:, 1]
    grade = np.abs(rd.fwd[:, 1] / np.hypot(rd.fwd[:, 0], rd.fwd[:, 2]))
    print(f"[BUILD] {spec['name']}: {rd.length:.0f} m, {c.count} blocks, {rd.n} slices; height {y.min():.0f} to {y.max():.0f} m, "
          f"steepest {grade.max():.0%}; least radius {1 / np.abs(rd.curve).max():.0f} m")
    print(f"[BUILD] gaps {[(g[0], g[1]) for g in rd.gaps]}, bridge {rd.bridge}, splits {[(b * 8, (b + m) * 8) for b, m, _ in rd.splits]}, streams {[s for s, _ in rd.streams]}")
    if a.map_only:
        c.light()
        c.preview(a.preview)
        return
    if not (a.slot or a.out):
        ap.error("--slot or --out")
    c.build()
    out = a.out or bt.pick_slot(a.slot)
    c.write(out, spec["name"], f"build_desert_track.py:{a.spec.name}")
    if not a.no_texturepack:
        c.write_textures(TEXPACK_DIR)
    if a.preview:
        c.preview(a.preview)
    print(f"[BUILD] texture blocks, most by picture: {c.texblocks.most_used()}")
    print(f"[BUILD] track memory {c.arena:.0%}, texture blocks {len(c.texblocks.rows)}, objects {sum(map(len, c.things))}, to hit {c.solids}; written to {out}")


if __name__ == "__main__":
    raise SystemExit(main())
