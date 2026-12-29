"""What Raceway #5 has beside its streets for a driver to go by: fences, barriers, the walls between two roads, the warehouse's
steel cases to steer round, the yards behind the barriers, the fountain's square, the villas on the hill.

port_city_props.build() makes them with its own Bins and Paints; the warehouse's cases stop a car, and go to ground.txt too, by
which the opponents know of them (native_ground.cpp, "case").
"""
import math

import numpy as np

import make_port_city_textures as art
import port_city_props as props
from build_canyon_track import PER_BLOCK, UP, noise, unit
from desert_backdrop import inside
from port_city_props import AVENUE, BARS, DECK, HILL, PARK, QUAY, SHED, STREET, YARD, Paint, lit, up3
from track_model import write_model

# The barriers of the yards: m long, high, and the gaps between them (one or the other, by chance).
BLOCK, BLOCK_HIGH, BLOCK_GAPS = 2.9, 1.72, (.03, .725)
FENCE_HIGH, WOOD_HIGH, WALL_HIGH = 1.2, 1.25, 1.05
# The corners' arrow boards: m wide, high, its lower edge over the ground, s for its lights to change over and back.
BOARD, BOARD_UP, BLINK = (7.2, 2.7), .45, 1.0
# The warehouse's way through: m between two rows of cases, the first one's from the door, the gap's width, and where each
# gap's middle is, m to the right of the road's (the opponents drive no further than 7.4 m to its left).
ROWS_EVERY, ROW_FIRST, WAY_WIDE, WAYS = 34.0, 18.0, 9.0, (-1.0, 5.0, -5.0, 5.0, -5.0, 4.0)
CASE = 2.4


class Dressed(Paint):
    """A Paint whose colours may have a picture: tone to (Bin of a land's kind, how bright); the others as they are."""

    def __init__(self, plain, skins):
        self.plain, self.skins, self.b = plain, skins, plain.b

    def quad(self, p, tone, shade=None, n=None):
        if tone not in self.skins:
            return self.plain.quad(p, tone, shade, n)
        b, dim = self.skins[tone]
        p = np.asarray(p, float)
        g = np.cross(p[2] - p[0], p[3] - p[1])
        g = g / max(np.linalg.norm(g), 1e-9)
        if n is not None and g @ n < 0:
            g = -g
        if shade is None:
            shade = lit(g if n is None else n)
        b.quad(p, ((g[0], g[2]),) * 4, np.asarray(shade, float) * dim)


def dress(track, plain):
    B = track.bins
    return Dressed(plain, {"stone": (B["stonework"], .82), "red": (B["ironwork"], .66), "rust": (B["ironwork"], .48)})


def sheet(b, A, D, C, E, shade, wide, tall, tile, cell=(0, 0, 1, 1)):
    """A flat piece A D C E (its foot, then its top) under a picture `tile` metres a side, or a cell of one."""
    m, k = max(1, round(wide / tile)), max(1, round(tall / tile))
    e = .004
    u0, v0, u1, v1 = cell[0] + e, cell[1] + e, cell[0] + cell[2] - e, cell[1] + cell[3] - e
    q = lambda s, t: A * (1 - s) * (1 - t) + D * s * (1 - t) + C * s * t + E * (1 - s) * t
    for i in range(m):
        for j in range(k):
            b.quad([q(i / m, j / k), q((i + 1) / m, j / k), q((i + 1) / m, (j + 1) / k), q(i / m, (j + 1) / k)], ((u0, v1), (u1, v1), (u1, v0), (u0, v0)), shade)


# ---------------------------------------------------------------------------
# Fences and barriers
# ---------------------------------------------------------------------------
def fence(track, a, b, wood=False):
    """One bay of it, from a to b."""
    p, f = track.bins["dark_paint"], unit(b - a)
    o = np.array([f[2], 0, -f[0]])
    high = WOOD_HIGH if wood else FENCE_HIGH
    track.bins["fence_wood" if wood else "fence_steel"].quad([a, b, b + UP * high, a + UP * high], ((.002, .996), (.998, .996), (.998, .004), (.002, .004)), .95)
    for q in (a, (a + b) / 2):
        p.box(q, unit(f * [1, 0, 1]), o, (.075, .065) if wood else (.04, .04), "wood" if wood else "dark", -.25, high + (.10 if wood else .06))


def barrier(p, a, b, tone):
    """A concrete block from a to b, painted."""
    f = unit(b - a)
    o = unit(np.array([f[2], 0, -f[0]]))
    h = BLOCK_HIGH
    rows = ((.42, 0), (.38, h * .20), (.17, h * .50), (.14, h))
    for (w0, y0), (w1, y1) in zip(rows, rows[1:]):
        for sd in (-1, 1):
            p.quad([a + o * sd * w0 + UP * y0, b + o * sd * w0 + UP * y0, b + o * sd * w1 + UP * y1, a + o * sd * w1 + UP * y1], tone, n=unit(o * sd + UP * .3))
    p.quad([a - o * .14 + UP * h, b - o * .14 + UP * h, b + o * .14 + UP * h, a + o * .14 + UP * h], tone, n=UP)
    for q, w in ((a, -1), (b, 1)):
        p.quad([q + o * x + UP * y for x, y in ((-.40, 0), (.40, 0), (.14, h), (-.14, h))], "stone", n=f * w)


def chain(track, line, rng):
    """Barriers along a line, one after the other: tight, or a quarter of one apart."""
    line = np.array(line)
    at = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    on = lambda d: np.array([np.interp(d, at, line[:, k]) for k in range(3)])
    d, n = .1, 0
    while d + BLOCK < at[-1]:
        barrier(track.bins["dark_paint"], on(d), on(d + BLOCK), ("red", "white")[n % 2])
        d += BLOCK + BLOCK_GAPS[int(rng.random() < .5)]
        n += 1
    return n


def wall(track, a, b, high=WALL_HIGH):
    """A piece of a concrete wall with a coping."""
    p, f = dress(track, track.bins["dark_paint"]), unit(b - a)
    o = np.array([f[2], 0, -f[0]])
    half = np.linalg.norm(b - a) / 2 + .02
    c = (a + b) / 2
    lean = (b[1] - a[1]) / 2
    for w, y0, y1 in ((.16, -.4, high - .12), (.21, high - .12, high)):
        for sd in (-1, 1):
            q = o * sd * w
            p.quad([a + q + UP * y0, b + q + UP * y0, b + q + UP * y1, a + q + UP * y1], "stone", n=o * sd)
        p.quad([a - o * w + UP * y1, b - o * w + UP * y1, b + o * w + UP * y1, a + o * w + UP * y1], "stone", n=UP)
    return c, half, lean


def narrow(track, k, s):
    """Whether the road has no pavement to drive on there (raceway_5.json's "narrow")."""
    return any((nr["side"] == "right") == bool(k) and nr["from"] <= s <= nr["to"] for nr in track.spec.get("narrow", []))


NARROW_WALK = 6.6                # m: how wide the pavement is behind the fence there


def pavement_edge(track, k, s):
    """The outer edge of the pavement at a slice, driven on or not."""
    sg = 1 if k else -1
    p = track.land.nodes[k][s][1]
    return p + sg * track.road.flat[s] * NARROW_WALK if narrow(track, k, s) else p


def narrow_walks(track):
    """The pavement behind the fence, where the road is narrow: a slab with its kerb."""
    rd, land = track.road, track.land
    p = dress(track, track.bins["paint"])
    for nr in track.spec.get("narrow", []):
        k = 1 if nr["side"] == "right" else 0
        sg = 1 if k else -1
        for s in range(nr["from"], nr["to"]):
            e = s + 1
            a, b = (land.nodes[k][q][1] + sg * rd.flat[q] * .12 for q in (s, e))
            c, d = (pavement_edge(track, k, q) for q in (e, s))
            u = UP * .12
            p.quad([a + u, b + u, c + u, d + u], "stone", n=UP, shade=.9)
            p.quad([a - UP * .3, b - UP * .3, b + u, a + u], "stone", n=-sg * rd.flat[s])


def runs(slices):
    """Lists of slices that follow one another."""
    out = []
    for s in slices:
        if out and s == out[-1][-1] + 1:
            out[-1].append(s)
        else:
            out.append([s])
    return out


def open_behind(track, k, s):
    """Whether no house stands close behind a pavement."""
    ras, sg = track.raster, 1 if k else -1
    for d in (1.5, 4.0, 7.0):
        q = track.land.nodes[k][s][1] + sg * track.road.flat[s] * d
        i, j = int((q[0] - ras.x0) / props.RASTER + .5), int((q[2] - ras.z0) / props.RASTER + .5)
        if 0 <= i < ras.nx and 0 <= j < ras.nz and ras.top[j, i] > -90:
            return False
    return True


def shortcut(track, k, s):
    """Whether the ground beside the road is there to be driven over (raceway_5.json's aprons)."""
    return any((ap["side"] == "right") == bool(k) and np.interp(s, ap["at"], ap["wide"], left=0, right=0) >= 6 for ap in track.spec.get("aprons", []))


def edges(track, say):
    """What shows where the driven ground ends: a white railing by the water, bollards by the avenues and the bars, barriers by the
    yards, a steel fence wherever a street's pavement has nothing behind it, a wooden one up the hill."""
    rd, land = track.road, track.land
    p = track.bins["dark_paint"]
    rng = np.random.default_rng(track.spec["seed"] + 31)
    many = dict(steel=0, wood=0, blocks=0)
    for k, sg in ((0, -1), (1, 1)):
        yards = []
        for s in range(rd.n):
            e = (s + 1) % rd.n
            kind = int(land.kind[k][s])
            second = rd.off[s] > 0 and rd.split_side[s] == k
            if rd.gap[s] or rd.gap[e] or second and (rd.gap2[s] or rd.gap2[e]):
                continue
            a, b = (land.nodes[k][q][1] + sg * rd.flat[q] * .16 for q in (s, e))
            f = unit(b - a)
            o = sg * rd.flat[s]
            if kind in (QUAY, PARK) or kind == DECK and not track.suspended(s):
                if kind == DECK and rd.raise_[s] > .2:         # the overpass: a parapet
                    p.box((a + b) / 2, f, o, (np.linalg.norm(b - a) / 2 + .02, .14), "stone", -.3, .92, "white")
                    continue
                for q in (a, (a + b) / 2):
                    p.tube([q, q + UP * 1.05], [.045, .035], "white", 6)
                p.tube([a + UP * 1.06, b + UP * 1.06], [.05, .05], "white", 6)
                for h in (.40, .73):
                    p.beam(a + UP * h, b + UP * h, .035, "white")
            elif kind == YARD:
                if narrow(track, k, s) and narrow(track, k, e):
                    fence(track, a + UP * .1, b + UP * .1)
                    many["steel"] += 1
                else:
                    yards.append(s)
            elif kind == HILL:
                if not (track.railed(k, s) and track.railed(k, e)) and not shortcut(track, k, s):
                    fence(track, a, b, True)
                    many["wood"] += 1
            elif rd.lanes.on(*((a + b) / 2 + o * .8)[[0, 2]], np.linalg.norm(b - a) / 2):      # a lane goes off here: what is left of it
                for i in range(4):
                    q0, q1 = a + (b - a) * i / 4, a + (b - a) * (i + 1) / 4
                    if not any(rd.lanes.on(*(q + o * .8)[[0, 2]], .3) for q in (q0, q1)):
                        fence(track, q0, q1)
            elif kind in (STREET, AVENUE, BARS):
                if open_behind(track, k, s):
                    fence(track, a, b)
                    many["steel"] += 1
                elif kind != STREET:
                    for q in (a, (a + b) / 2):
                        p.turned(q, ((.12, 0), (.12, .72), (.15, .76), (.15, .84), (.06, .95), (0, .96)), "dark", 8)
        for run in runs(yards):
            many["blocks"] += chain(track, [land.nodes[k][q][1] + sg * rd.flat[q] * .46 for q in (*run, (run[-1] + 1) % rd.n)], rng)
    for a, b, o, deck in rd.lanes.borders():                         # a lane's: a fence all along, before the houses too, where a car is stopped
        if deck:                                               # a bridge's: its parapet
            wall(track, a + o * .2 - UP * .1, b + o * .2 - UP * .1, 1.15)
            continue
        fence(track, a + o * .16, b + o * .16)
        many["steel"] += 1
    say(f"[CITY] {many['steel']} bays of steel fence, {many['wood']} of wood, {many['blocks']} barriers")


def drums(track, c, x, wide, face):
    """Where two roads part: a row of striped drums, and a board that points both ways. x: across, face: to who comes."""
    p = track.bins["dark_paint"]
    n = max(2, int((wide - .4) / 1.15))
    for i in range(n):
        g = c + x * ((i + .5) / n - .5) * (wide - .3) - face * .55
        p.turned(g, ((.42, 0), (.42, .30), (.42, .55), (.42, .80), (.42, 1.05), (.30, 1.10), (0, 1.12)), "black", 12, tones=["black", "yellow", "black", "yellow", "black", "black"])
    w, h = min(wide - .3, 3.6), 1.15
    mid = c - face * 1.25 + UP * 2.05
    left = np.cross(UP, face)                                  # to the left of who looks at it
    if left @ x > 0:
        x = -x
    for sd, row in ((-1, 0), (1, 1)):                         # x is now to his right
        A, D = mid + x * min(0, sd) * w / 2 - UP * h / 2, mid + x * max(0, sd) * w / 2 - UP * h / 2
        track.bins["boards"].quad([A + face * .06, D + face * .06, D + UP * h + face * .06, A + UP * h + face * .06],
                                  ((.002, (row + 1) / 2 - .002), (.5, (row + 1) / 2 - .002), (.5, row / 2 + .002), (.002, row / 2 + .002)), 1.0)
        arrows(track, A + face * .09, D + face * .09, UP * h, (-1, 1)[row], 2)
    p.box(mid - UP * h / 2, x, face, (w / 2, .05), "black", 0, h)
    for e in (-.36, .36):
        p.tube([mid + x * e * w - UP * 2.05, mid + x * e * w], [.05, .05], "steel", 6)


def separators(track, folder, lines, say):
    """The edges of what lies between two roads: each split's own ("edge" in raceway_5.json), and its two ends."""
    rd = track.road
    rng = np.random.default_rng(track.spec["seed"] + 32)
    a_, z_ = hall_of(track)
    for b, m, side in rd.splits:
        sp, sg = rd.style[b], 1 if side else -1
        solid = [s for s in range(b * PER_BLOCK, (b + m) * PER_BLOCK + 1) if rd.solid[s]]
        near = lambda s, d=0.0: rd.pos[s] + rd.flat[s] * sg * (rd.across(s)[1] + d)
        far = lambda s, d=0.0: rd.pos[s] + rd.flat[s] * sg * (rd.inner[s] - d) + UP * rd.lift[s]
        for first in (True, False):
            line, off = near if first else far, .28
            some = []
            for s in solid[:-1]:
                e = s + 1
                if first and (rd.raise_[s] > .05 or rd.raise_[e] > .05 or rd.gap[s] or rd.gap[e] or a_ - 1 <= s <= z_):
                    continue                                   # the overpass has its parapet, the warehouse its wall
                if not first and (rd.gap2[s] or rd.gap2[e]):
                    continue
                some.append(s)
            how = sp["edge"][0 if first else 1]
            for run in runs(some):
                pts = [line(s, .46 if how == "blocks" else off) for s in (*run, run[-1] + 1)]
                if how == "blocks":
                    chain(track, pts, rng)
                    continue
                for q0, q1 in zip(pts, pts[1:]):
                    fence(track, q0, q1) if how == "fence" else wall(track, q0, q1)
        for s, way in ((solid[0], -1), (solid[-1], 1)):
            f = unit(rd.fwd[s] * [1, 0, 1]) * way
            A, D = near(s), far(s)
            drums(track, (A + D) / 2, unit((D - A) * [1, 0, 1]), float(np.linalg.norm(D - A)), f)
    for _, _, sp, (c, r) in rd.rounds:
        say(f"[CITY] {sp['name']}: driven on all round, its island {2 * r:.0f} m across")


def dock_walls(track):
    """The jumps' ramps stand on concrete: both their sides, and their ends over the water."""
    rd, land, coast = track.road, track.land, track.coast
    p = dress(track, track.bins["paint"])
    for a, z, sp in rd.jumps2:
        k = 1 if sp["side"] == "right" else 0
        sg = 1 if k else -1
        sides = lambda s: (rd.second(s) - rd.flat[s] * sg * (rd.off[s] - rd.across(s)[2]), pavement_edge(track, k, s))

        def foot(q):
            return min(float(coast.ground(q[0], q[2])[0]) - .4, q[1] - .1) if coast.dry(q[0], q[2])[0] > 0 else -.6
        for lip, way in ((a, -1), (z, 1)):
            s = lip
            while rd.lift[s] > .03 and not rd.gap2[s]:
                e = s + way
                for q0, q1, o in zip(sides(s), sides(e), (-sg, sg)):
                    n = rd.flat[s] * o
                    q0, q1 = q0 + n * .04, q1 + n * .04
                    p.quad([up3(q0[[0, 2]], foot(q0)), up3(q1[[0, 2]], foot(q1)), q1 + UP * .05, q0 + UP * .05], "stone", n=n)
                s = e
            l, r = sides(lip)
            f = -way * unit(rd.fwd[lip] * [1, 0, 1])
            p.quad([up3((l + f * .05)[[0, 2]], -.6), up3((r + f * .05)[[0, 2]], -.6), r + f * .05, l + f * .05], "stone", n=f, shade=.72)


# ---------------------------------------------------------------------------
# The corners' arrows
# ---------------------------------------------------------------------------
def arrows(track, A, D, up, way, many):
    """The lit arrows over a board from A to D: the first, third ... light up, then the others (art.blink runs under them)."""
    b = track.bins["arrows"]
    out = art.arrow(way)
    for k in range(many):
        P = lambda q: A + (D - A) * (k + q[0]) / many + up * (1 - q[1])
        a0, a1, tip, b1, b0, notch = (P(q) for q in out)
        uv = ((.25 + .5 * (k % 2), .25),) * 4
        b.quad([a0, a1, tip, notch], uv, 1.6)
        b.quad([notch, tip, b1, b0], uv, 1.6)


def chevrons(track, say):
    """Big boards of arrows on the outside of the sharp corners, bolted to the ground just before what stops a car there."""
    rd, land, B = track.road, track.land, track.bins
    p = B["dark_paint"]
    n, s = 0, 0
    (w, h), low = BOARD, BOARD_UP
    while s < rd.n:
        c = rd.curve[s]
        if abs(c) < 1 / 46:
            s += 1
            continue
        k = 0 if c > 0 else 1                                   # a bend to the right has its boards on the left
        sg = 1 if k else -1
        if rd.gap[s] or rd.on_bridge[s] or land.kind[k][s] in (SHED,) or rd.off[s] > 0 and rd.split_side[s] == k:
            s += 1
            continue
        look = -sg * rd.flat[s]
        x = np.cross(look, UP)                                   # its right hand, seen from the road
        g = land.nodes[k][s][1] + look * .62
        if any(rd.lanes.on(*(g - look * 1.5 + x * e)[[0, 2]], 1.0) for e in (-4, 0, 4)):      # a lane goes off there
            s += 1
            continue
        row = 1 if c > 0 else 0
        A, D = g - x * w / 2 + UP * low, g + x * w / 2 + UP * low
        for e in (0, 1):                                       # two halves of four arrows
            q0, q1 = A + (D - A) * e / 2, A + (D - A) * (e + 1) / 2
            uv = ((.002, (row + 1) / 2 - .002), (.998, (row + 1) / 2 - .002), (.998, row / 2 + .002), (.002, row / 2 + .002))
            B["boards"].quad([q + look * .08 for q in (q0, q1, q1 + UP * h, q0 + UP * h)], uv, .95)
        arrows(track, A + look * .11, D + look * .11, UP * h, (-1, 1)[row], 8)
        p.box(g + UP * low, x, look, (w / 2, .05), "black", 0, h)
        for e in (-.40, 0, .40):                               # three posts, a plate and four bolts under each
            q = g + x * e * w - look * .13
            p.box(q, x, look, (.07, .06), "steel", -.05, low + h - .1)
            p.box(q, x, look, (.24, .18), "steel", -.02, .035)
            p.beam(q + UP * (low + .5) - look * .02, q - look * .34 + UP * .02, .06, "steel")
            for i in (-.17, .17):
                for j in (-.12, .12):
                    p.box(q + x * i + look * j, x, look, (.028, .028), "dark", .03, .075)
        n += 1
        s += 2 if abs(c) > 1 / 34 else 3
    say(f"[CITY] {n} arrow boards")


# ---------------------------------------------------------------------------
# The warehouse's way through
# ---------------------------------------------------------------------------
def hall_of(track):
    on = np.nonzero(track.land.kind[0] == SHED)[0]
    return int(on[0]), int(on[-1]) + 1


def hall_frame(track):
    """Its corner, its way along and across, its length, and its two walls in metres across."""
    rd, land = track.road, track.land
    a, z = hall_of(track)
    P0, P1 = rd.pos[a], rd.pos[z]
    f = unit((P1 - P0) * [1, 0, 1])
    x = unit(np.cross(UP, f))
    left = min(float((land.nodes[0][s][1] - P0) @ x) for s in range(a, z + 1)) - .7
    right = max(float((props.deck_edges(track, s)[1] - P0) @ x) for s in range(a, z + 1)) + .7
    return P0, f, x, float((P1 - P0) @ f), left, right


def maze(track):
    """The steel cases and containers across the warehouse: (what, metres across, along, turned, how many on top of one another)."""
    P0, f, x, long, left, right = hall_frame(track)
    rng = np.random.default_rng(track.spec["seed"] + 41)
    out = []
    for i, way in enumerate(WAYS):
        d = ROW_FIRST + i * ROWS_EVERY
        for sg, end in ((-1, left + .9), (1, right - .9)):
            u = way + sg * WAY_WIDE / 2
            first = True
            while abs(end - u) > CASE and (end - u) * sg > 0:
                if not first and abs(end - u) > 12.3 and rng.random() < .75:
                    out.append(("container", u + sg * 6.15, d + rng.uniform(-.6, .6), rng.uniform(-3, 3), int(rng.integers(1, 3))))
                    u += sg * 12.45
                else:
                    out.append(("case", u + sg * CASE / 2, d + rng.uniform(-1.3, 1.3), 0 if first else rng.uniform(-9, 9), int(rng.integers(1, 3))))
                    u += sg * (CASE + rng.uniform(.10, .5))
                first = False
    return out


def cases(track, say):
    """The maze's models; the boxes that stop a car."""
    P0, f, x, long, left, right = hall_frame(track)
    B, boxes, rd = track.bins, [], track.road
    rng = np.random.default_rng(9)
    a, _ = hall_of(track)
    for what, u, d, turn, many in maze(track):
        c, sn = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        X, Z = x * c + f * sn, f * c - x * sn
        at = P0 + x * u + f * d
        at[1] = float(np.interp(d, [(rd.pos[s] - P0) @ f for s in range(a, a + 40)], [rd.pos[s, 1] for s in range(a, a + 40)])) + .02
        if what == "container":
            for h in range(many):
                props.container(B["containers"], at + X * rng.uniform(-.1, .1), X, Z, int(rng.integers(8)), h * 2.6)
            half, high = (6.1, 1.22), many * 2.6
        else:
            for h in range(many):
                case(B["steel_case"], at + UP * h * (CASE + .04), X, Z)
            half, high = (CASE / 2, CASE / 2), many * (CASE + .04)
        boxes.append((*at, X[0], X[2], Z[0], Z[2], *half, high))
    say(f"[CITY] the warehouse's way: {len(WAYS)} rows, {len(boxes)} cases and containers that stop a car")
    return boxes


def case(b, at, x, z, size=CASE):
    h = size / 2
    P = lambda i, j, y: at + x * i * h + z * j * h + UP * y
    for (a, q), n in ((((-1, -1), (1, -1)), -z), (((1, 1), (-1, 1)), z), (((1, -1), (1, 1)), x), (((-1, 1), (-1, -1)), -x)):
        b.quad([P(*a, 0), P(*q, 0), P(*q, size), P(*a, size)], ((.002, .998), (.998, .998), (.998, .002), (.002, .002)), lit(n))
    b.quad([P(-1, -1, size), P(1, -1, size), P(1, 1, size), P(-1, 1, size)], ((.002, .7), (.998, .7), (.998, .002), (.002, .002)), 1.0)


# ---------------------------------------------------------------------------
# The yards
# ---------------------------------------------------------------------------
def gantry(track, at, u, y):
    """A yard's crane on wheels, astride its containers. u: the way it runs."""
    p, glow = track.bins["paint"], track.bins["lights"]
    x, z = np.array([u[0], 0, u[1]]), np.array([-u[1], 0, u[0]])
    P = lambda a, h, c: up3(at, y) + x * a + UP * h + z * c
    for c in (-7.0, 7.0):
        p.box(P(0, 0, c), x, z, (4.6, .38), "yellow", 1.3, 2.1)
        for a in (-3.9, -2.5, 2.5, 3.9):
            p.tube([P(a, .65, c - .28), P(a, .65, c + .28)], [.65, .65], "black", 10)
        for a in (-3.4, 3.4):
            p.beam(P(a, 2.0, c), P(a, 13.4, c), .62, "yellow", .5)
        p.beam(P(-3.4, 2.4, c), P(3.4, 9.0, c), .22, "yellow")
        p.beam(P(-3.4, 13.0, c), P(3.4, 13.0, c), .5, "yellow")
    for a in (-1.7, 1.7):
        p.beam(P(a, 13.7, -8.0), P(a, 13.7, 8.0), .55, "yellow", 1.1)
    p.box(P(0, 14.2, 1.6), x, z, (2.3, 1.5), "white", 0, 1.3, "steel")
    p.box(P(1.0, 11.0, 3.9), x, z, (.9, .8), "glass", 0, 1.9, "white")
    for a in (-1.2, 1.2):
        p.beam(P(a, 13.4, 1.6), P(a, 9.0, 1.6), .07, "black")
    p.box(P(0, 8.6, 1.6), x, z, (3.0, 1.2), "orange", 0, .45)
    for a in (-3.4, 3.4):
        props.spark(glow, P(a, 13.2, 6.6), 1.4, (255, 244, 224), .8)


def yards(track, say):
    """Containers, cases and cranes behind the yards' barriers, and between the dock's two roads: so that there is something to
    steer by."""
    rd, land, coast, ras = track.road, track.land, track.coast, track.raster
    rng = np.random.default_rng(track.spec["seed"] + 51)
    many = dict(cranes=0, stacks=0, cases=0)

    def fits(at, u, long, deep, clear):
        w = np.array([-u[1], u[0]])
        ring = [at + u * i * long / 2 + w * j * deep / 2 for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        q = np.array(ring + [at])
        if (coast.dry(q[:, 0], q[:, 1]) < 1.5).any() or (track.gap_of(q) < clear).any() or not ras.free(ring):
            return None
        return ring

    def put(at, u, clear):
        r = rng.random()
        long, deep, what = (12.2, 5.2, "two") if r < .40 else (12.2, 2.5, "one") if r < .72 else (5.4, 5.4, "cases")
        ring = fits(at, u, long, deep, clear)
        if ring is None:
            return
        ras.take(ring)
        y = float(coast.ground(*at)[0]) + .02
        if what == "cases":
            X, Z = np.array([u[0], 0, u[1]]), np.array([-u[1], 0, u[0]])
            for i, j in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                for h in range(int(rng.integers(0, 3))):
                    case(track.bins["steel_case"], up3(at, y) + X * i * 1.3 + Z * j * 1.3 + UP * h * (CASE + .04), X, Z)
            many["cases"] += 1
        else:
            props.stack(track, at, u, 1, 2 if what == "two" else 1, rng, 3, y)
            many["stacks"] += 1
    done = -99
    for s in range(rd.n):                                      # the cranes first: they want the room
        for k, sg in ((0, -1), (1, 1)):
            if land.kind[k][s] == YARD and s - done > 16 and abs(rd.curve[s]) < 1 / 90:
                for d in (12, 17, 23):
                    at = (land.nodes[k][s][1] + sg * rd.flat[s] * d)[[0, 2]]
                    u = unit(rd.fwd[s] * [1, 0, 1])[[0, 2]]
                    ring = fits(at, u, 10.5, 16.5, 1.2)
                    if ring:
                        ras.take(ring)
                        y = float(coast.ground(*at)[0])
                        gantry(track, at, u, y)
                        props.stack(track, at, u, 1, 3, rng, 3, y + .02)
                        done, many["cranes"] = s, many["cranes"] + 1
                        break
    for k, sg in ((0, -1), (1, 1)):
        for s in range(0, rd.n, 2):
            if land.kind[k][s] != YARD or narrow(track, k, s):
                continue
            u = unit(rd.fwd[s] * [1, 0, 1])[[0, 2]]
            for d in (3.8, 10.5, 17.5, 25.0):
                if rng.random() < .82:
                    put((land.nodes[k][s][1] + sg * rd.flat[s] * (d + rng.uniform(-.8, .8)))[[0, 2]], u, .9)
    for b, m, side in rd.splits:
        if rd.style[b]["between"] != "dock":
            continue
        sg = 1 if side else -1
        for s in range(b * PER_BLOCK, (b + m) * PER_BLOCK, 2):
            a2, b2 = rd.across(s)[1:3]
            u = unit(rd.fwd[s] * [1, 0, 1])[[0, 2]]
            for d in np.arange(a2 + 3.6, b2 - 3.0, 6.4):
                if rng.random() < .85:
                    put((rd.pos[s] + rd.flat[s] * sg * d)[[0, 2]], u, -99 if d - a2 > 2 and b2 - d > 2 else .5)
    say(f"[CITY] the yards: {many['cranes']} cranes on wheels, {many['stacks']} more stacks of containers, {many['cases']} heaps of steel cases")


# ---------------------------------------------------------------------------
# The fountain's square
# ---------------------------------------------------------------------------
def square(track, folder, lines, c, r):
    """The ground round the fountain: granite setts, a kerb, benches, planters, bollards."""
    rd = track.road
    p, B = track.bins["dark_paint"], track.bins
    st = dress(track, p)
    rng = np.random.default_rng(6)
    for b, m, side in rd.splits:
        if rd.style[b]["between"] != "fountain":
            continue
        sg = 1 if side else -1
        solid = [s for s in range(b * PER_BLOCK, (b + m) * PER_BLOCK + 1) if rd.solid[s]]
        near = [rd.pos[s] + rd.flat[s] * sg * rd.across(s)[1] for s in solid]
        far = [rd.second(s) - rd.flat[s] * sg * (rd.off[s] - rd.across(s)[2]) for s in solid]
        up = UP * .14
        for i in range(len(solid) - 1):
            for j in range(4):
                P = lambda k, t: near[k] + (far[k] - near[k]) * t + up
                B["plaza"].quad([P(i, j / 4), P(i, (j + 1) / 4), P(i + 1, (j + 1) / 4), P(i + 1, j / 4)], ((0, 0),) * 4, .86)
            for line, o in ((near, -1), (far, 1)):
                n = rd.flat[solid[i]] * sg * o
                st.quad([line[i] - UP * .3 + n * .01, line[i + 1] - UP * .3 + n * .01, line[i + 1] + up + n * .01, line[i] + up + n * .01], "stone", n=n)
        for i, w in ((0, -1), (-1, 1)):
            f = unit(rd.fwd[solid[i]] * [1, 0, 1]) * w
            st.quad([near[i] - UP * .3, far[i] - UP * .3, far[i] + up, near[i] + up], "stone", n=f)
        ring = [tuple(q[[0, 2]]) for q in near + far[::-1]]
        deep = lambda q: float(inside(np.array([q[0]]), np.array([q[1]]), ring)[0])

        def high(q):
            d = [np.hypot(*(v[[0, 2]] - q)) for v in near + far]
            i = np.argsort(d)[:4]
            w = 1 / (np.array(d)[i] + .5)
            return float((w * np.array([(near + far)[k][1] for k in i])).sum() / w.sum()) + .14
        for i in range(12):                                    # benches looking at the water, a planter between two
            a = (i + .5) * 2 * math.pi / 12
            d, t = np.array([math.cos(a), 0, math.sin(a)]), np.array([-math.sin(a), 0, math.cos(a)])
            q = np.asarray(c) + d[[0, 2]] * (r + 3.4)
            if deep(q) < 1.6:
                continue
            g = up3(q, high(q))
            if i % 2:
                for y0, y1, z0, z1 in ((.40, .47, -.24, .24), (.62, .90, .20, .26)):
                    p.box(g + d * (z0 + z1) / 2, t, d, (.95, (z1 - z0) / 2), "wood", y0, y1)
                for e in (-.75, .75):
                    p.box(g + t * e, t, d, (.05, .24), "dark", 0, .62)
            else:
                st.turned(g, ((.72, 0), (.82, .55), (.70, .55), (.68, .45)), "stone", 14)
                p.turned(g, ((.68, .45), (0, .50)), "earth", 14)
                lines.append(f"object {folder.name}/fan {q[0]:.1f} {g[1] + .42:.2f} {q[1]:.1f} {rng.integers(360)} .42 420 1")
        for q in [near[k] * (1 - t) + far[k] * t for k in (1, 2, -3, -2) for t in (.3, .7)]:      # trees in round grates at the ends
            if deep(q[[0, 2]]) > 2 and np.hypot(*(q[[0, 2]] - c)) > r + 5:
                st.turned(q + up, ((1.25, 0), (1.25, .22), (1.05, .22)), "stone", 14)
                p.turned(q + up, ((1.05, .18), (0, .20)), "earth", 14)
                lines.append(f"object {folder.name}/oak_wide {q[0]:.1f} {q[1] + .2:.2f} {q[2]:.1f} {rng.integers(360)} {rng.uniform(.55, .7):.2f} 900 1")


def ground_round(track, b):
    """How high the ground is round a roundabout, by its place: level across each slice of the second road, and down with it."""
    rd = track.road
    m = next(m for b0, m, _ in rd.splits if b0 == b)
    at = range(b * PER_BLOCK, (b + m) * PER_BLOCK)

    def high(q):
        best = None
        for s in at:
            f = rd.fwd[s][[0, 2]] / np.hypot(*rd.fwd[s][[0, 2]])
            t = float((q - rd.pos[s][[0, 2]]) @ f) / rd.step
            if -.02 <= t <= 1.02 and (best is None or abs(t - .5) < abs(best[1] - .5)):
                best = s, min(max(t, 0), 1)
        s, t = best
        return float(rd.second(s)[1] * (1 - t) + rd.second(s + 1)[1] * t)
    return high


def island(track, b, c, r, lines, rng, folder):
    """A roundabout's island on ground that is not level: a closed kerb of concrete, a ring of setts, a rise of grass, palms."""
    p, B = dress(track, track.bins["dark_paint"]), track.bins
    high = ground_round(track, b)
    ring = np.linspace(0, 2 * math.pi, 49)
    at = lambda a, d: np.asarray(c) + np.array([math.cos(a), math.sin(a)]) * d
    foot = [high(at(a, r)) for a in ring[:-1]]
    foot.append(foot[0])
    middle = float(np.mean(foot[:-1]))
    P = lambda i, d, up, level=0.0: up3(at(ring[i], d), foot[i] * (1 - level) + middle * level + up)
    land_quad = lambda q, name, shade: (lambda n: B[name].quad(q, ((n[0], n[2]),) * 4, shade))(unit(np.cross(q[2] - q[0], q[1] - q[3])) * 1.0)
    for i in range(48):
        j, out = i + 1, np.array([math.cos(ring[i]), 0, math.sin(ring[i])])
        p.quad([P(i, r + .25, -.6), P(j, r + .25, -.6), P(j, r + .25, .30), P(i, r + .25, .30)], "stone", n=out)
        p.quad([P(i, r + .25, .30), P(j, r + .25, .30), P(j, r - .15, .33), P(i, r - .15, .33)], "stone", n=UP)
        land_quad([P(i, r - .15, .33), P(j, r - .15, .33), P(j, r - 1.9, .38), P(i, r - 1.9, .38)], "plaza", .80)
        rows = [(r - 1.9, .42, 0), (r * .66, .85, .35), (r * .34, 1.25, .8), (.02, 1.40, 1)]      # the grass
        for (d0, h0, l0), (d1, h1, l1) in zip(rows, rows[1:]):
            land_quad([P(i, d0, h0, l0), P(j, d0, h0, l0), P(j, d1, h1, l1), P(i, d1, h1, l1)], "turf", .82)
    rise = lambda q: (lambda d: high(q) + float(np.interp(d, [.02, r * .34, r * .66, r - 1.9], [1.40, 1.25, .85, .42])))(float(np.hypot(*(q - c))))
    for i in range(7):
        a = i * 2 * math.pi / 7 + .3
        if i % 2 == 0:
            q = at(a, r * .62)
            lines.append(f"object {folder.name}/palm {q[0]:.1f} {rise(q) - .25:.2f} {q[1]:.1f} {rng.integers(360)} {rng.uniform(.6, .8):.2f} 900 1")
        q = at(a + .45, r * .74)
        lines.append(f"object {folder.name}/fan {q[0]:.1f} {rise(q) - .2:.2f} {q[1]:.1f} {rng.integers(360)} {rng.uniform(.5, .7):.2f} 500 1")
    # The mast in its middle, and its light: on the grass, and on the road all round.
    props.one_model(folder, "mast", mast)
    props.one_model(folder, "mast_lit", lambda p, b: mast_light(b), "lights.png", 2)
    foot_ = up3(np.asarray(c), middle + 1.35)
    lines.append(f"object {folder.name}/mast {foot_[0]:.2f} {foot_[1]:.2f} {foot_[2]:.2f} 0 1 900 1")
    lines.append(f"glow {folder.name}/mast_lit {foot_[0]:.2f} {foot_[1]:.2f} {foot_[2]:.2f} 0 1 1500 .7")
    u, v, w, h = props.art_cell(MAST_LIGHT)
    wide = r + 24
    rows = [.02, r * .34, r * .66, r - 1.9, r - .15, r + .25, r + .27, r + 7, r + 15, wide]
    over = [1.40, 1.25, .85, .42, .38, .33, 0, 0, 0, 0]
    level = [1, .8, .35, 0, 0, 0, 0, 0, 0, 0]
    ground = lambda i, k: (lambda q: up3(q, (high(q) if rows[k] > r + .26 else foot[i] * (1 - level[k]) + middle * level[k]) + over[k] + .08))(at(ring[i], rows[k]))
    spot = lambda i, k: (u + w * (.5 + .5 * math.cos(ring[i]) * rows[k] / wide), v + h * (.5 + .5 * math.sin(ring[i]) * rows[k] / wide))
    for i in range(48):
        for k in range(len(rows) - 1):
            if k != 5:                                       # (the kerb's own side)
                B["pools"].quad([ground(i, k), ground(i + 1, k), ground(i + 1, k + 1), ground(i, k + 1)], [spot(i, k), spot(i + 1, k), spot(i + 1, k + 1), spot(i, k + 1)], .42 if k < 5 else 1.0, up3(np.asarray(c), middle))


MAST, MAST_ARMS, MAST_LIGHT = 13.0, 6, (255, 206, 140)       # m high; its heads, all round; their light


def mast_arms():
    return [np.array([math.cos(a), 0, math.sin(a)]) for a in 2 * math.pi * np.arange(MAST_ARMS) / MAST_ARMS]


def mast(p, b):
    """A tall lamp for the middle of a roundabout: a round post, a ring on top, a flat round head at the end of each arm."""
    p.turned((0, 0, 0), ((.62, -.4), (.62, .22), (.50, .30), (.24, .30), (.24, 1.5), (.19, 1.6)), "stone", 16)
    p.tube([(0, 1.4, 0), (0, MAST * .5, 0), (0, MAST, 0)], [.19, .15, .10], "dark", 14)
    p.turned((0, MAST - .5, 0), ((.10, 0), (.24, .08), (.24, .42), (.10, .56), (.03, 1.1), (0, 1.2)), "dark", 14)
    for d in mast_arms():
        a = np.linspace(0, math.pi / 2, 6)
        p.tube([d * (.2 + 1.5 * math.sin(q)) + UP * (MAST - .5 + .55 * (1 - math.cos(q))) for q in a], np.linspace(.055, .045, 6), "dark", 8)
        p.turned(d * 1.95 + UP * (MAST - .08), ((.30, 0), (.36, .04), (.34, .12), (.16, .20), (0, .22)), "dark", 14)
        p.turned(d * 1.95 + UP * (MAST - .08), ((0, -.01), (.30, 0)), "lamp", 14)


def mast_light(b):
    u, v, w, h = props.art_cell(MAST_LIGHT)
    for d in mast_arms():
        c = d * 1.95 + UP * (MAST - .12)
        b.quad([c + (-.7, 0, -.7), c + (.7, 0, -.7), c + (.7, 0, .7), c + (-.7, 0, .7)], ((u, v), (u + w, v), (u + w, v + h), (u, v + h)), 1.3)
        props.spark(b, c - UP * .05, .95, MAST_LIGHT, .8)


# ---------------------------------------------------------------------------
# The pier's bridge
# ---------------------------------------------------------------------------
def pier_bridge(track, a, z):
    """A flat bridge on round concrete pillars over the water, small lights that flash along its outer walls, a boat under it."""
    rd, B = track.road, track.bins
    props.deck(track, a, z, 1.4)
    for s in range(a + 1, z, 3):
        props.pier(track, s, 0.0, 1.4, 1.9)
    for i, s in enumerate(range(a, z + 1)):
        for q, sg in zip(props.deck_edges(track, s), (-1, 1)):
            o, f = sg * rd.flat[s], unit(rd.fwd[s] * [1, 0, 1])
            for at, x, n in ((q + o * .10 - UP * .30, f, o), (q + o * .16 + UP * 1.22, f, o), (q + o * .16 + UP * 1.22, o, f)):
                h, w = .13, .13 if n is f or at[1] > q[1] else .30
                B["arrows"].quad([at - x * w - UP * h, at + x * w - UP * h, at + x * w + UP * h, at - x * w + UP * h], ((.25 + .5 * (i % 2), .25),) * 4, 1.6)
            props.spark(B["lights"], q + o * .2 + UP * 1.22, .55, (255, 40, 30), .55)
    mid = (a + z) // 2
    rng = np.random.default_rng(4)
    for d, off, kind in ((-20, -36, "fishing"), (-34, 34, "sail")):      # (the yacht that passes under it: port_city_extras.py)
        q = rd.pos[mid] + rd.flat[mid] * d + unit(rd.fwd[mid]) * off
        props.boat(track, q[[0, 2]], rd.flat[mid][[0, 2]] * (1 if d < 0 else -1), kind, rng)


# ---------------------------------------------------------------------------
# What moves: a port's crane
# ---------------------------------------------------------------------------
# Its turns, one after another: seconds, degrees to its right, degrees its jib goes up, both from where it starts; then around.
CRANE_TURNS = ((5, 30, -10), (3, 30, -10), (7, -15, 5), (4, -15, 5), (3, 0, 0), (2, 0, 0))
CRANE_FRAMES = 120
JIB_FOOT, JIB_TIP, APEX = (1.6, 35.4), (44.1, 49.5), 50.4       # m out and up: what the jib turns about, where its rope hangs from


def crane_clip(folder):
    """The crane's turns as keyframes of its parts (native_world_objects.cpp, "move"): turret, jib, cables, hook."""
    ends = np.cumsum([0] + [t for t, _, _ in CRANE_TURNS])
    long = float(ends[-1])
    soft = lambda t: t * t * (3 - 2 * t)                      # slowly off and slowly to a stop

    def pose(t):
        i = min(int(np.searchsorted(ends, t, "right")) - 1, len(CRANE_TURNS) - 1)
        (_, y0, p0), (n, y1, p1) = CRANE_TURNS[i - 1], CRANE_TURNS[i]
        u = soft((t - ends[i]) / n)
        return math.radians(y0 + (y1 - y0) * u), math.radians(p0 + (p1 - p0) * u)
    clips = {"turret": [], "jib": [], "cables": [], "hook": []}
    for k in range(CRANE_FRAMES):
        yaw, pitch = pose(k / CRANE_FRAMES * long)
        c, s = math.cos(yaw), math.sin(yaw)
        turn = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])      # x (out along the jib) towards -z, its right; columns: where x, y, z go
        cp, sp = math.cos(pitch), math.sin(pitch)
        lift = np.array([[cp, -sp, 0], [sp, cp, 0], [0, 0, 1]])
        foot, tip = np.array([*JIB_FOOT, 0]), np.array([*JIB_TIP, 0])
        moved = foot + lift @ (tip - foot)
        clips["turret"].append((turn, np.zeros(3)))
        clips["jib"].append((turn @ lift, turn @ (foot - lift @ foot)))
        # The cables from the apex to the tip: their one end stays, the other goes with the jib, and all between in proportion.
        top = np.array([0, APEX, 0])
        d0, d1 = tip - top, moved - top
        pull = np.eye(3)
        pull[:, 0] += (d1 - d0) / d0[0]
        clips["cables"].append((turn @ pull, turn @ (top - pull @ top)))
        clips["hook"].append((turn, turn @ (moved - tip)))
    for name, frames in clips.items():
        rows = [" ".join(f"{v:.5f}" for v in (*m[:, 0], *m[:, 1], *m[:, 2], *t)) for m, t in frames]
        (folder / f"crane_{name}.move").write_text(f"seconds {long}\n" + "\n".join(rows) + "\n")


# ---------------------------------------------------------------------------
# Rocks behind a short cut
# ---------------------------------------------------------------------------
def rocks(track, folder, lines, say):
    names = []
    for k in range(3):
        rng = np.random.default_rng(60 + k)
        U, V = 14, 9
        th, ph = np.meshgrid(np.linspace(0, 2 * math.pi, U + 1), np.linspace(-.42, math.pi / 2, V + 1))
        d = np.stack([np.cos(ph) * np.cos(th), np.sin(ph), np.cos(ph) * np.sin(th)], -1)
        grow = 1 + .24 * noise(d * 2.0 + 9 * k, 1.0, 5 + k) + .11 * noise(d * 5.0, 1.0, 15 + k)
        for _ in range(7):                                     # flat faces broken off it
            n = unit(rng.normal(0, 1, 3) + UP * .4)
            grow = np.minimum(grow, .82 / np.maximum(d @ n, 1e-3))
        v = d * grow[..., None] * np.array([1.0, .80, .86])
        n = np.cross(np.gradient(v, axis=1), np.gradient(v, axis=0))
        n = unit(n + 1e-9)
        n = np.where((n * d).sum(-1, keepdims=True) < 0, -n, n)
        n[:, -1] = n[:, 0]
        shade = np.clip(n @ props.SUN * .75 + .32, .18, 1)
        q = lambda i, j: i * (U + 1) + j
        t = [x for i in range(V) for j in range(U) for x in ((q(i, j), q(i, j + 1), q(i + 1, j + 1)), (q(i, j), q(i + 1, j + 1), q(i + 1, j)))]
        for name, picture, dim in (("boulder", "rock_hill.png", 1.0), ("stone", "cast.png", .80)):      # the hill's, and grey ones for the parks
            write_model(folder / f"{name}_{k}.nfm", np.concatenate([v, n[..., :1], n[..., 2:], shade[..., None] * dim], -1).reshape(-1, 6), t, (picture, picture), land=1)
        names.append(f"boulder_{k}")
    rd, land, many = track.road, track.land, 0
    rng = np.random.default_rng(66)
    for ap in track.spec.get("aprons", []):
        k = 1 if ap["side"] == "right" else 0
        sg = 1 if k else -1
        for s in range(ap["at"][0], ap["at"][-1] + 1):
            if not shortcut(track, k, s):
                continue
            for d, size in ((rng.uniform(.4, .8), rng.uniform(.8, 1.5)), (rng.uniform(3, 6), rng.uniform(1.2, 2.6))):
                q = land.nodes[k][s][1] + sg * rd.flat[s] * (d + size) + unit(rd.fwd[s]) * rng.uniform(-2, 2)
                y = float(track.coast.ground(q[0], q[2])[0])
                lines.append(f"object {folder.name}/{names[int(rng.integers(3))]} {q[0]:.2f} {y + size * .18:.2f} {q[2]:.2f} {rng.integers(360)} {size:.2f} 700 .9")
                many += 1
    say(f"[CITY] {many} rocks by the short cuts")


# ---------------------------------------------------------------------------
# The villas
# ---------------------------------------------------------------------------
class Villa:
    """A house on its terrace.  Its own places: x along its front, z out of it, y over the terrace."""

    def __init__(self, track, c, x, z, flip):
        self.B, self.c, self.x, self.z = track.bins, c, x * flip, z
        plain = track.bins["paint"]
        self.p = Dressed(plain, {"stone": (self.B["stonework"], 1.0), "wall": (self.B["plaster"], 1.0), "floor": (self.B["plaza"], .95)})

    def at(self, x, y, z):
        return self.c + self.x * x + UP * y + self.z * z

    def box(self, x, z, half, tone, y0, y1, top=None):
        self.p.box(self.at(x, 0, z), self.x, self.z, half, tone, y0, y1, top)

    def way(self, side):
        """Out of a face, and along it to the right as one looks at it."""
        out = {"front": self.z, "back": -self.z, "right": self.x, "left": -self.x}[side]
        return out, np.cross(out, UP)

    def put(self, name, x, z, side, u, y, wide, high, off=.05, light=True):
        """A window or a door of the sheet on the face of a block whose middle's face is at x, z: u along it, its foot at y."""
        out, right = self.way(side)
        q = self.at(x, y, z) + out * off + right * u
        A, D = q - right * wide / 2, q + right * wide / 2
        a, b, w, h = art.VILLA[name]
        uv = ((a + .002, b + h - .002), (a + w - .002, b + h - .002), (a + w - .002, b + .002), (a + .002, b + .002))
        self.B["villa"].quad([A, D, D + UP * high, A + UP * high], uv, lit(out))
        if light:
            self.B["villa_lit"].quad([A + out * .03, D + out * .03, D + out * .03 + UP * high, A + out * .03 + UP * high], uv, .9)

    def clad(self, name, x, z, half, y0, y1, sides, tile=2.4):
        """A block's faces under one of the sheet's walls."""
        for side in sides:
            out, right = self.way(side)
            long = half[0] if side in ("front", "back") else half[1]
            face = self.at(x, 0, z) + out * ((half[1] if side in ("front", "back") else half[0]) + .03)
            A, D = face - right * long + UP * y0, face + right * long + UP * y0
            sheet(self.B["villa"], A, D, D + UP * (y1 - y0), A + UP * (y1 - y0), lit(out), 2 * long, y1 - y0, tile, art.VILLA[name])

    def hip(self, x, z, half, y, rise, over=.7):
        """A hipped roof of clay tiles, its eaves' boards under it."""
        hx, hz = half[0] + over, half[1] + over
        ridge = max(0.0, hx - hz)
        E = [self.at(x + i * hx, y, z + j * hz) for i, j in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
        R = [self.at(x - ridge, y + rise, z), self.at(x + ridge, y + rise, z)]
        slope = math.hypot(rise, hz)
        for A, D, C, G, out, wide in ((E[0], E[1], R[1], R[0], self.z, 2 * hx), (E[2], E[3], R[0], R[1], -self.z, 2 * hx),
                                      (E[1], E[2], R[1], R[1], self.x, 2 * hz), (E[3], E[0], R[0], R[0], -self.x, 2 * hz)):
            sheet(self.B["rooftile"], A, D, C, G, lit(unit(out * rise + UP * hz)), wide, slope, 5.0)
            self.p.quad([A - UP * .18, D - UP * .18, D, A], "cream", n=out)
        self.p.quad([q - UP * .18 for q in E], "wood", shade=.5)

    def balustrade(self, a, b, y):
        A, D = self.at(a[0], y, a[1]), self.at(b[0], y, b[1])
        long = np.linalg.norm(D - A)
        n = np.cross(unit(D - A), UP)
        sheet(self.B["villa"], A, D, D + UP * .95, A + UP * .95, max(.8, lit(n)), long, .95, 1.6, art.VILLA["balustrade"])

    def column(self, x, z, y0, y1, r=.22):
        g = self.at(x, 0, z)
        self.p.turned(g, ((r * 1.5, y0), (r * 1.5, y0 + .12), (r * 1.05, y0 + .2), (r * .88, y1 - .28), (r * 1.1, y1 - .22), (r * 1.55, y1 - .1), (r * 1.55, y1)), "cream", 12)

    # -- the three of them -------------------------------------------------

    def hacienda(self):
        """White walls, clay roofs, an arcade below and shutters above, a wing with a vine on it."""
        self.box(-1.5, -6, (8.2, 4.0), "wall", 0, 6.6)
        self.hip(-1.5, -6, (8.2, 4.0), 6.6, 2.0)
        self.box(9.6, -4.2, (3.4, 5.2), "wall", 0, 3.9)
        self.hip(9.6, -4.2, (3.4, 5.2), 3.9, 1.5)
        self.box(-1.5, -.7, (8.2, 1.3), "cream", 3.25, 3.45)    # the arcade's roof is the balcony
        for i in range(5):
            u = -6.4 + i * 3.25
            if i < 4:
                self.put("door" if i == 1 else "arch", -1.5, -2, "front", u + 1.62, 0, 2.5, 2.9)
            self.box(u - 1.5, .4, (.24, .24), "wall", 0, 3.25, "cream")
        self.balustrade((-9.7, .55), (6.7, .55), 3.45)
        for u in (-6.2, -2.1, 2.1, 6.2):
            self.put("shutters", -1.5, -2, "front", u, 3.75, 2.3, 2.3)
            self.put("shutters", -1.5, -10, "back", u, 3.75, 2.3, 2.3)
        for y in (.6, 3.75):
            self.put("shutters", -9.7, -6, "left", 0, y, 2.2, 2.2)
        self.put("tall", 9.6, 1.0, "front", 0, .1, 2.6, 2.9)
        self.put("small", 13.0, -4.2, "right", -1.5, 1.0, 1.9, 1.9)
        self.put("small", 13.0, -4.2, "right", 1.8, 1.0, 1.9, 1.9)
        self.put("vine", 9.6, 1.0, "front", 0, .1, 6.4, 3.7, .12, False)
        self.box(-5.5, -7.2, (.55, .45), "wall", 6.6, 9.4, "tile")
        self.box(3.0, -4.6, (.45, .45), "wall", 6.6, 9.0, "tile")

    def pavilion(self):
        """Concrete slabs, glass between them, timber and stone: the upper floor out over the lower."""
        self.box(1.5, -6, (9.0, 4.4), "wall", 0, 3.2)
        self.clad("stonewall", 8.9, -6, (1.62, 4.45), 0, 3.2, ("front", "right", "back"))
        self.box(1.5, -5.2, (10.0, 6.4), "white", 3.2, 3.5)
        for u in (-5.4, -1.8, 1.8):
            self.put("glazing", 1.5, -1.6, "front", u, .1, 3.5, 3.0)
            self.put("slide", 1.5, -10.4, "back", u, .1, 3.0, 2.8)
        self.put("door", 1.5, -1.6, "front", 4.9, 0, 1.9, 2.6)
        self.put("garage", 10.5, -6, "right", .4, 0, 4.6, 2.6, .07, False)
        self.box(-3.0, -4.6, (6.6, 5.0), "wall", 3.5, 6.6)
        self.clad("slats", -3.0, -4.6, (6.6, 5.0), 3.5, 6.6, ("left", "right"))
        self.box(-3.0, -4.3, (7.5, 5.9), "white", 6.6, 6.88)
        for u in (-4.2, 0, 4.2):
            self.put("glazing", -3.0, .4, "front", u, 3.6, 4.0, 2.9)
            self.put("slide", -3.0, -9.6, "back", u, 3.7, 3.0, 2.6)
        for u in (-8.4, 2.4):
            self.box(u, .95, (.12, .12), "dark", 0, 3.2)
        self.box(-10.4, -4.0, (.16, 3.4), "stone", 0, 4.6)       # a wall that stands out by itself
        for i in range(8):                                     # the pergola on the terrace over the lower floor
            self.box(4.6 + i * .85, -5.4, (.06, 3.6), "wood", 5.85, 6.05)
        for u, v in ((4.5, -8.8), (10.6, -8.8), (4.5, -2.0), (10.6, -2.0)):
            self.box(u, v, (.09, .09), "wood", 3.5, 5.85)
        self.balustrade((4.0, 1.1), (11.4, 1.1), 3.5)

    def palazzo(self):
        """Three storeys, the same both sides of a porch with columns; dormers in its roof."""
        self.box(0, -5.6, (8.0, 4.8), "wall", 0, 9.4)
        for y, h in ((3.5, .22), (6.7, .22), (9.15, .3)):       # its cornices
            self.box(0, -5.6, (8.16, 4.96), "cream", y, y + h)
        for u in (-8, 8):                                      # the corners' stones
            for v in (-.8, -10.4):
                for i in range(8):
                    self.box(u, v, (.42 if i % 2 else .30, .30 if i % 2 else .42), "stone", i * 1.14 + .05, i * 1.14 + .98)
        self.hip(0, -5.6, (8.0, 4.8), 9.45, 2.7, .55)
        for u in (-4.4, 0, 4.4):
            self.box(u, -2.4, (.95, 1.7), "wall", 9.5, 11.0)
            self.put("attic", u, -.7, "front", 0, 9.55, 2.1, 2.1)
            for sd in (-1, 1):
                A, D, C, E = self.at(u + sd * 1.25, 10.7, -.45), self.at(u + sd * 1.25, 10.7, -4.4), self.at(u, 11.75, -4.4), self.at(u, 11.75, -.45)
                self.B["rooftile"].quad([A, D, C, E] if sd < 0 else [D, A, E, C], ((.01, .6), (.99, .6), (.99, .1), (.01, .1)), .9)
        for u in (-6.2, -3.6, 3.6, 6.2):
            self.put("tall", 0, -.8, "front", u, .2, 1.9, 2.9)
            self.put("shutters", 0, -.8, "front", u, 4.05, 2.1, 2.3)
            self.put("small", 0, -.8, "front", u, 7.1, 1.7, 1.7)
            self.put("shutters", 0, -10.4, "back", u, .6, 2.1, 2.3)
            self.put("shutters", 0, -10.4, "back", u, 4.05, 2.1, 2.3)
        for side, xx in (("left", -8), ("right", 8)):
            for u in (-2.4, 2.4):
                self.put("shutters", xx, -5.6, side, u, .6, 2.1, 2.3)
                self.put("shutters", xx, -5.6, side, u, 4.05, 2.1, 2.3)
                self.put("small", xx, -5.6, side, u, 7.1, 1.7, 1.7)
        self.put("door", 0, -.8, "front", 0, .2, 2.2, 3.0)
        self.put("arch", 0, -.8, "front", 0, 3.95, 2.3, 2.6)
        self.put("small", 0, -.8, "front", 0, 7.1, 1.7, 1.7)
        self.box(0, .55, (2.7, 1.5), "stone", 0, .2)
        for u in (-2.3, -.85, .85, 2.3):
            self.column(u, 1.75, .2, 3.5)
        self.box(0, .55, (2.75, 1.5), "cream", 3.5, 3.8)
        for a, b in (((-2.65, 1.95), (2.65, 1.95)), ((-2.65, -.75), (-2.65, 1.95)), ((2.65, 1.95), (2.65, -.75))):
            self.balustrade(a, b, 3.8)

    def garden(self, folder, lines, low, rng):
        """The terrace, the pool with its deck and chairs, hedges, a few trees."""
        self.box(0, 0, (15, 12), "stone", low, -.04, "floor")
        self.box(0, 0, (15.2, 12.2), "stone", -.35, -.05, "stone")
        q = lambda x, z, y: self.at(x, y, z)
        self.p.quad([q(-15, 12, 0), q(15, 12, 0), q(15, -12, 0), q(-15, -12, 0)], "floor", n=UP)
        px, pz, hx, hz = 4.5, 7.4, 6.0, 2.7
        sheet(self.B["villa"], q(px - hx - 1.6, pz + hz + 1.1, .05), q(px + hx + 1.6, pz + hz + 1.1, .05), q(px + hx + 1.6, pz - hz - 1.1, .05), q(px - hx - 1.6, pz - hz - 1.1, .05), 1.0,
              2 * hx + 3.2, 2 * hz + 2.2, 2.4, art.VILLA["deck"])
        for x, z, a, b in ((px, pz + hz + .15, hx + .3, .15), (px, pz - hz - .15, hx + .3, .15), (px - hx - .15, pz, .15, hz), (px + hx + .15, pz, .15, hz)):
            self.box(x, z, (a, b), "cream", 0, .17)
        self.p.quad([q(px + i * hx, pz + j * hz, .09) for i, j in ((-1, 1), (1, 1), (1, -1), (-1, -1))], "pool", n=UP)
        for i in range(3):                                     # its steps under the water
            self.p.quad([q(px - hx + a, pz + b, .095 - .001 * i) for a, b in ((0, hz), (.45 * (3 - i), hz), (.45 * (3 - i), -hz), (0, -hz))], ("white", "cream", "water")[i], shade=.95 - .12 * i)
        for i in range(3):                                     # chairs to lie on, an umbrella
            x = px - 3.6 + i * 3.4
            self.box(x, pz - hz - .75, (.95, .32), "white", .28, .38)
            self.box(x - .95, pz - hz - .75, (.10, .32), "white", .28, .85)
        g = q(px - 1.9, pz - hz - .8, 0)
        self.p.tube([g, g + UP * 2.4], [.04, .04], "white", 6)
        self.p.turned(g, ((1.5, 2.15), (.0, 2.65)), "teal", 10)
        for a, b in (((-15, 12), (15, 12)), ((-15, 4), (-15, 12)), ((15, 12), (15, 4))):
            self.balustrade(a, b, 0)
        for x, z, h in ((-12.8, -7.5, (1.0, 3.6)), (-7.5, 10.6, (4.2, .55))):
            self.clad("hedge", x, z, h, 0, 1.2, ("front", "back", "left", "right"), 1.6)
            self.p.quad([q(x + i * h[0], z + j * h[1], 1.2) for i, j in ((-1, 1), (1, 1), (1, -1), (-1, -1))], "leaf", n=UP)
        for x, z, kind, size in ((-12.5, 8.2, "palm", .75), (13.2, 3.4, "young", .9), (-13.4, 1.0, "young", 1.0)):
            g = q(x, z, 0)
            lines.append(f"object {folder.name}/{kind} {g[0]:.1f} {g[1]:.2f} {g[2]:.1f} {rng.integers(360)} {size} 900 1")


def villas(track, folder, lines, say):
    """The big houses on the hill, one of three kinds after another."""
    rd, coast, ras = track.road, track.coast, track.raster
    n = 0
    for place in track.spec["villas"]:
        if place is None:                                      # something else stands there; the next ones stay as they are
            n += 1
            continue
        px, py = place
        s = rd.slice_at((px, py))
        best = None
        for sg in (-1, 1):
            for d in (24, 30, 38, 46):
                for ds in (-6, 0, 6):
                    q = rd.pos[(s + ds) % rd.n] + rd.flat[s] * sg * (rd.wall[s] + d)
                    if coast.road_gap(q[0], q[2])[0] < 16 or coast.dry(q[0], q[2])[0] < 30:
                        continue
                    c = [float(coast.ground(q[0] + i, q[2] + j)[0]) for i in (-13, 0, 13) for j in (-10, 0, 10)]
                    v = np.ptp(c) + abs(c[4] - rd.pos[s, 1]) * .3
                    if best is None or v < best[0]:
                        best = (v, q, max(c), min(c), -sg * rd.flat[s], c[4])
        if best is None or best[0] > 16:
            continue
        _, q, hi, lo, o, y = best
        y = (y + hi) / 2 + .3
        z, x = o, np.cross(UP, o)
        c = up3(q[[0, 2]], y)
        ring = [(c + x * i * 16 + z * j * 13)[[0, 2]] for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        if not ras.free(ring):
            continue
        ras.take(ring)
        rng = np.random.default_rng(n)
        v = Villa(track, c, x, z, 1 if rng.random() < .5 else -1)
        (v.hacienda, v.pavilion, v.palazzo)[n % 3]()
        v.garden(folder, lines, lo - y - 2, rng)
        n += 1
    say(f"[CITY] {n} villas on the hill, of three kinds")
