"""What stands in Raceway #5, as models of the renderer's own: the houses with their lit windows, the bars and their neon, the
lamps, the trees, the port, the bridges, the fountain.

The houses are made of assets/textures/port_city_facades' faces: a tile is 16 m (four bays by its storeys), so a house is a foot,
as many middles as it is high, and a top, on every side; its windows' light at night is found in the same pictures
(make_port_city_textures.py).  plan() puts the houses beside the street and over the rest of the city, before anything is built:
the street's light has their shadows, and what they hide the game does not list.
"""
import json
import math

import numpy as np
from PIL import Image

import build_canyon_track as base
import make_port_city_textures as art
from build_canyon_track import PER_BLOCK, UP, noise, unit
from desert_backdrop import inside, smooth
from track_model import write_model

STREET, AVENUE, BARS, PARK, QUAY, YARD, SHED, HILL, DECK = range(9)      # build_port_city_track.KINDS
RASTER = 2.0
SUN = base.SUN
FACE, PAD = 1024, 16


# ---------------------------------------------------------------------------
# Where the houses are
# ---------------------------------------------------------------------------
def per(style):
    """How many storeys one tile of a kind's face has."""
    return art.STOREYS.get(PAINTED.get(style, (style,))[0], 4)


class House:
    def __init__(self, at, along, wide, deep, y, low, storeys, style, seed, face=(1, 1, 1, 1)):
        self.at, self.u = np.asarray(at, float), np.asarray(along, float)        # its middle (x, z), its front's way
        self.o = np.array([self.u[1], -self.u[0]])                                # out of its front, to the street
        self.wide, self.deep, self.y, self.low, self.storeys, self.style, self.seed, self.face = wide, deep, y, low, storeys, style, seed, face
        self.bar = None

    @property
    def tall(self):
        return self.storeys * 16 / per(self.style)

    def corners(self, more=0.0):
        """Front left, front right, back right, back left (x, z), seen from the street."""
        a, b = self.u * (self.wide / 2 + more), self.o * (self.deep / 2 + more)
        return [self.at + b - a, self.at + b + a, self.at - b + a, self.at - b - a]


class Raster:
    """The city from above in cells of 2 m: what is taken, and how high the houses' roofs are."""

    def __init__(self, coast):
        self.x0, self.z0 = coast.x0, coast.z0
        self.nx, self.nz = int((coast.X.max() - coast.x0) / RASTER) + 1, int((coast.Z.max() - coast.z0) / RASTER) + 1
        self.taken = np.zeros((self.nz, self.nx), bool)
        self.top = np.full((self.nz, self.nx), -99.0, np.float32)

    def cells(self, ring):
        r = np.array(ring)
        i0, j0 = ((r.min(0) - (self.x0, self.z0)) / RASTER).astype(int)
        i1, j1 = ((r.max(0) - (self.x0, self.z0)) / RASTER).astype(int) + 2
        i0, j0, i1, j1 = max(i0, 0), max(j0, 0), min(i1, self.nx), min(j1, self.nz)
        X, Z = np.meshgrid(self.x0 + RASTER * np.arange(i0, i1), self.z0 + RASTER * np.arange(j0, j1))
        a, b, d = r[0], r[1] - r[0], r[3] - r[0]
        k = b[0] * d[1] - b[1] * d[0] or 1e-9
        s, t = ((X - a[0]) * d[1] - (Z - a[1]) * d[0]) / k, (b[0] * (Z - a[1]) - b[1] * (X - a[0])) / k
        return np.s_[j0:j1, i0:i1], (s >= 0) & (s <= 1) & (t >= 0) & (t <= 1)

    def free(self, ring):
        w, m = self.cells(ring)
        return not (self.taken[w] & m).any()

    def take(self, ring, top=None):
        w, m = self.cells(ring)
        self.taken[w] |= m
        if top is not None:
            self.top[w] = np.where(m, np.maximum(self.top[w], top), self.top[w])


def styles(px, py, rng, storeys):
    """What a house is, by where it is and how high."""
    pick = lambda **share: str(rng.choice(list(share), p=np.array(list(share.values())) / sum(share.values())))
    if py > 596 or px < 460 and py > 580:
        return ("port_terminal", "dock_loft")[int(rng.random() < .3)] if storeys < 7 else "tower_sand"
    if storeys > 22:
        return pick(glass_tower=.50, steel_port_hq=.28, concrete_tower=.10, tower_sand=.12)
    if storeys > 12:
        return pick(glass_tower=.24, steel_port_hq=.24, concrete_tower=.12, tower_sand=.14, harbor_condo=.10, condo_sand=.10, condo_coral=.06)
    if px < 420:
        return pick(dock_loft=.36, concrete_tower=.08, tower_sand=.12, harbor_condo=.12, condo_coral=.13, condo_sand=.12, steel_port_hq=.07)
    return pick(harbor_condo=.14, condo_coral=.15, condo_sand=.15, tower_sand=.14, concrete_tower=.08, dock_loft=.22, steel_port_hq=.12)


def high(px, py, rng):
    """How many storeys a house has there: three hearts of the city, low by the water and up the hill."""
    g = lambda x, y, r: math.exp(-((px - x) ** 2 + (py - y) ** 2) / (2 * r * r))
    n = 5 + 24 * g(790, 400, 60) + 36 * g(655, 430, 62) + 15 * g(325, 460, 60) + 9 * g(860, 340, 50)
    n *= float(np.exp(rng.normal(0, .34)))
    if py > 560:
        n = min(n, 9)
    return int(np.clip(round(n), 3, 52))


def plan(track):
    rd, land, coast = track.road, track.land, track.coast
    rng = np.random.default_rng(rd.spec["seed"])
    n = rd.n
    ras = track.raster = Raster(coast)
    houses = []
    # The streets' own ground, bridges and all: nothing stands on it.
    from scipy.spatial import cKDTree
    pts, half = [], []
    for s in range(n):
        e = (s + 1) % n
        if rd.covered[s] and rd.covered[e]:                   # the sewer: the city goes on over it
            continue
        for t in (0, .5):
            pts.append(rd.pos[s] * (1 - t) + rd.pos[e] * t)
            half.append(rd.wall[s] + rd.strip_most(s))
            if rd.off[s] > 3:
                pts.append(rd.second(s) * (1 - t) + rd.second(e) * t)
                half.append(rd.wall[s] * rd.slant[s] + (rd.W[rd.split_side[s]][s]))
    for x, y, z, w in rd.lanes.points():
        pts.append(np.array([x, y, z]))
        half.append(w)
    pts, half = np.array(pts), np.array(half)
    tree = cKDTree(pts[:, [0, 2]])
    gap_of = track.gap_of = lambda q: (lambda d, i: (d - half[i]).min(1))(*tree.query(np.atleast_2d(q), k=8))
    for ring in coast.trenches():
        ras.take([ring[0], ring[1], ring[2], ring[3]])
    keep_clear(track, ras)
    for q in rd.lanes.cells:                                  # and the rounded corners where a lane meets a road
        if q[2] == "flare":
            for u, v in ((i / 4, j / 4) for i in range(5) for j in range(5 - i)):
                m = np.array(q[3][0]) * (1 - u - v) + np.array(q[3][1]) * u + np.array(q[3][2]) * v
                ras.taken[int((m[1] - ras.z0) / RASTER + .5), int((m[0] - ras.x0) / RASTER + .5)] = True
    for ring, _ in rd.holes:
        extras.fill(ras, extras.Polygon(ring).buffer(3.0))
    landmarks.keep_clear(track, ras)
    extras.keep_clear(track, ras)
    # A block of the grid beside a bend: no houses lined up along the street there, its own low ones (raceway_5.json's "block").
    block = rd.spec.get("block", {})
    in_block = lambda q, r: r[0] < q[0] < r[2] and r[1] < q[1] < r[3]

    def fits(at, u, wide, deep, clear, dry=6.0):
        o = np.array([u[1], -u[0]])
        gx, gz = np.meshgrid(np.linspace(-.5, .5, max(3, int(wide / 5) + 2)) * wide, np.linspace(-.5, .5, max(3, int(deep / 5) + 2)) * deep)
        q = at + gx.reshape(-1, 1) * u + gz.reshape(-1, 1) * o
        if (gap_of(q) < clear).any() or (coast.dry(q[:, 0], q[:, 1]) < dry).any():
            return None
        h = House(at, u, wide, deep, 0, 0, 3, "dock_loft", 0)
        if not ras.free(h.corners(-.7)):
            return None
        return None if fresh and any(apart(h, o) for o in houses if abs(o.at[0] - at[0]) + abs(o.at[1] - at[1]) < 70) else q

    def apart(h, o):
        """Whether two houses are in each other (a hand's breadth is let pass)."""
        a, b = np.array(h.corners(-.12)), np.array(o.corners(-.12))
        return all(min((a @ d).max(), (b @ d).max()) > max((a @ d).min(), (b @ d).min()) for d in (h.u, h.o, o.u, o.o))

    def build(at, u, wide, deep, front=None, storeys=None, style=None, margin=None, bar=False):
        q = coast.ground(*np.array(House(at, u, wide, deep, 0, 0, 1, "", 0).corners()).T)
        low = float(q.min())
        y = front if front is not None else float(q.max()) + .05
        px, py = rd.pixel(*at)
        storeys = storeys or high(px, py, rng)
        storeys = min(storeys, int(3.4 * min(wide, deep) / 4) + 2)
        style = style or styles(px, py, rng, storeys)
        if per(style) == 3:
            storeys = max(3, round(storeys * .75))
        h = House(at, u, wide, deep, y, low - 1.0, storeys, style, int(rng.integers(1 << 30)))
        houses.append(h)
        ras.take(h.corners(), y + h.tall)
        return h

    # Those it has already (raceway_5_houses.json), so that a change here does not move them all: all but what stands by the
    # stretches that are new, or in the way of them.
    fresh, track.fronts = rd.spec.get("fresh", {}), []
    new = np.zeros(n, bool)
    for a, z in fresh.get("slices", []):
        new[a:z + 1] = True
    file = base.ROOT / "tools" / "tracks" / fresh["houses"] if fresh else None
    known = json.loads(file.read_text()) if file else []
    neon = rd.spec.get("neon", [0, n])                       # bars and neon signs: only by the water
    for x, z, ux, uz, wide, deep, y, storeys, style, seed, bar_, kind, s in known:
        at, u = np.array([x, z]), np.array([ux, uz])
        if block and s < 0:
            if in_block(at, block["rect"]):
                continue
            if in_block(at, block["low"]):
                storeys = min(storeys, block["storeys"])
        if not neon[0] <= s <= neon[1]:
            bar_ = -1
        ring = House(at, u, wide, deep, 0, 0, 1, "", 0).corners()
        if s >= 0 and new[s] or (gap_of(np.array(ring + [(ring[i] + ring[i - 1]) / 2 for i in range(4)] + [at])) < .6).any() or not ras.free(House(at, u, wide, deep, 0, 0, 1, "", 0).corners(-.9)):
            continue
        q = coast.ground(*np.array(ring).T)
        h = House(at, u, wide, deep, y if s >= 0 else max(y, float(q.max()) + .05), min(y, float(q.min())) - 1.0, storeys, style, seed)
        if bar_ >= 0:
            h.bar = bar_
        if kind >= 0:
            h.kind = kind
        if s >= 0:
            track.fronts.append((h, s))
        houses.append(h)
        ras.take(h.corners(), h.y + h.tall)
    if known:
        rng = np.random.default_rng(rd.spec["seed"] + 100)
    # Along the streets: each side's line, how far back the houses stand from it, and what they are.
    lines = []
    for k, sg in ((0, -1), (1, 1)):
        bare = [block and (block["side"] == "right") == bool(k) and block["from"] <= s <= block["to"] for s in range(n)]
        lines.append(([land.nodes[k][s][1] for s in range(n)], [int(land.kind[k][s]) if not rd.gap[s] and not rd.lanes.mouth[k][s] and not bare[s] and (new[s] or not known) else DECK for s in range(n)], sg, [rd.flat[s] * sg for s in range(n)]))
    for b, m, side in rd.splits:
        if rd.style[b]["between"] != "houses":
            continue
        a, z = b * PER_BLOCK, (b + m) * PER_BLOCK
        sg = 1 if side else -1
        for far in (0, 1):
            pts2, kinds = [np.zeros(3)] * n, [DECK] * n
            for s in range(a, z + 1):
                _, a2, b2 = rd.across(s)[:3]
                pts2[s] = rd.pos[s] + rd.flat[s] * sg * (b2 - 3.4 if far else a2 + 3.4)
                kinds[s] = STREET if b2 - a2 > 22 and (new[s] or not known) else DECK
            lines.append((pts2, kinds, -sg if far else sg, [rd.flat[s] * sg * (-1 if far else 1) for s in range(n)]))
    for ln in rd.lanes.lanes:                                 # both sides of a lane, where it is one
        if ln.gap:
            continue
        for j, sg in ((0, -1), (6, 1)):
            pts2, kinds, outs = [np.zeros(3)] * n, [DECK] * n, [np.array([1.0, 0, 0])] * n
            for i in range(len(ln.mid)):
                q, r = ln.grid(i, j), ln.r[i] * sg
                pts2[i], outs[i] = np.array([q[0], ln.y[i] + .15, q[1]]), np.array([r[0], 0, r[1]])
                kinds[i] = STREET if rd.lanes.edge_free(q + r * .3) else DECK
            lines.append((pts2, kinds, sg, outs))
            lines[-1][0][len(ln.mid)] = pts2[len(ln.mid) - 1]
    # (track.fronts: each house by a street, the slice it stands at)
    back = {STREET: 1.1, AVENUE: 7.0, BARS: 6.5}
    for pts2, kinds, sg, outs in lines:
        P = np.array(pts2)
        step = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1)
        s = 0
        while s < n - 1:
            kind = kinds[s]
            if kind not in back:
                s += 1
                continue
            done = False
            px, py = rd.pixel(P[s][0], P[s][2])
            sizes = [16] if kind == BARS else list(rng.permutation([16, 20, 24, 28, 32])) + [12]
            for wide in sizes:
                e, long = s, 0.0
                while long < wide and e < n - 1 and kinds[e] == kind:
                    long += step[e]
                    e += 1
                if long < wide:
                    continue
                t = 1 - (long - wide) / max(step[e - 1], .01)
                p, q = P[s], P[e - 1] + (P[e] - P[e - 1]) * t
                u = unit((q - p)[[0, 2]])
                out = np.array([u[1], -u[0]])                 # from the street into the block, whichever way that is
                if out @ outs[(s + e) // 2][[0, 2]] < 0:
                    out = -out
                bulge = max(0.0, max(float((P[i] - p)[[0, 2]] @ out) for i in range(s, e)))
                if bulge > 5:
                    continue
                for deep in ([14] if kind == BARS else [28, 24, 20, 16, 12]):
                    mid = (p + q)[[0, 2]] / 2 + out * (back[kind] + bulge + deep / 2)
                    way = u if np.array([u[1], -u[0]]) @ -out > 0 else -u
                    if fits(mid, way, wide - .1, deep, .75) is None:
                        continue
                    # Its floor by the pavement's higher end.
                    y = max(p[1], q[1]) + .04
                    h = build(mid, way, wide - .1, deep, front=y, storeys=int(rng.integers(3, 7)) if kind == BARS else None, style=("dock_loft", "condo_coral", "condo_sand", "harbor_condo")[int(rng.integers(4))] if kind == BARS else None)
                    if kind == BARS and neon[0] <= s <= neon[1]:
                        h.bar = int(rng.integers(4))
                    h.kind = kind
                    if pts2 is lines[0][0] or pts2 is lines[1][0] or not known:
                        track.fronts.append((h, (s + e) // 2 % n))
                    done = True
                    break
                if done:
                    break
            s = max(s + 1, e - 1 if done else s + 1)
    for x, z, wide, deep, storeys, style in block.get("houses", []):
        at, u = np.array([x, z], float), np.array([math.cos(-.035), math.sin(-.035)]) * (1 if (x + z) % 2 else -1)
        if fits(at, u, wide, deep, 2.0) is not None:
            build(at, u, wide, deep, storeys=storeys, style=style)
        else:
            print("[CITY] no room for the block's house at", x, z)
    # The rest of the city.
    city = rd.spec["coast"]["city"]
    pitch = 46 / rd.scale
    for i, px in enumerate(np.arange(190, 935, pitch)):
        for j, py in enumerate(np.arange(236, 700, pitch * .92)):
            if j % 4 == 3 or i % 5 == 4 and py < 560:         # its own streets
                continue
            if max(float(inside(np.array([px]), np.array([py]), ring)[0]) for ring in city) < 5:
                continue
            x, z = np.array(rd.place((px, py))) + rng.uniform(-3, 3, 2)
            if known and not any(x0 < x < x1 and z0 < z < z1 for x0, z0, x1, z1 in fresh["ground"]):
                continue
            wide, deep = rng.choice([24, 28, 32, 36]), rng.choice([20, 24, 28, 32])
            a = .06 * math.sin(px / 40)
            u = np.array([math.cos(a), math.sin(a)]) * (1 if rng.random() < .5 else -1)
            for w, d in ((wide, deep), (24, 20), (20, 16)):
                if fits(np.array([x, z]), u, w, d, 5.0, 16.0) is not None:
                    c = coast.ground(*np.array(House(np.array([x, z]), u, w, d, 0, 0, 1, "", 0).corners()).T)
                    if np.ptp(c) < 14:
                        build(np.array([x, z]), u, w, d)
                    break
    sunlit.ras = ras
    return houses


def middle_of(rd, k, s):
    """The middle between a split's two roads at slice s, at the ground's height."""
    sg = 1 if rd.split_side[s] else -1
    _, a2, b2 = rd.across(s)[:3]
    return rd.pos[s] + rd.flat[s] * sg * (a2 + b2) / 2, b2 - a2


def keep_clear(track, ras):
    """What is not a house has its place too: the hall over the road, the roundabouts, the port's cranes and stacks."""
    rd = track.road
    for b, m, side in rd.splits:
        a, z = b * PER_BLOCK, (b + m) * PER_BLOCK
        if rd.style[b]["between"] == "houses":
            continue
        sg = 1 if side else -1
        for s in range(a, z):
            f = unit(rd.fwd[s] * [1, 0, 1]) * rd.step
            p, q = rd.pos[s], rd.pos[s] + rd.flat[s] * sg * rd.off[s]
            ras.take([(p)[[0, 2]], (q)[[0, 2]], (q + f)[[0, 2]], (p + f)[[0, 2]]])


def sunlit(houses, P):
    """How much of the sun a place has (0 to 1), the houses in its way."""
    if not houses:
        return np.ones(len(P))
    ras = sunlit.ras
    flat = math.hypot(SUN[0], SUN[2])
    t = np.arange(3.0, 220, 2.0)
    out = np.zeros(len(P))
    for dx, dz in ((0, 0), (1.5, 1.5), (-1.5, -1.5)):
        i = ((P[:, None, 0] + dx + SUN[0] / flat * t - ras.x0) / RASTER).astype(int).clip(0, ras.nx - 1)
        j = ((P[:, None, 2] + dz + SUN[2] / flat * t - ras.z0) / RASTER).astype(int).clip(0, ras.nz - 1)
        out += ~((ras.top[j, i] > P[:, None, 1] + SUN[1] / flat * t).any(1))
    return out / 3


def lumps(houses):
    """The houses as things in the way of a look."""
    by = {}
    for h in houses:
        by.setdefault(tuple((h.at // 180).astype(int)), []).append(h)
    out = []
    for some in by.values():
        t = []
        for h in some:
            c = h.corners(-.6)
            for k in range(4):
                a, b = c[k], c[(k + 1) % 4]
                y0, y1 = h.low, h.y + h.tall - 1
                p = [np.array([a[0], y0, a[1]]), np.array([b[0], y0, b[1]]), np.array([b[0], y1, b[1]]), np.array([a[0], y1, a[1]])]
                t += [(p[0], p[1], p[2]), (p[0], p[2], p[3])]
        t = np.array(t, np.float32)
        out.append((t.reshape(-1, 3).mean(0), t))
    return out


# ---------------------------------------------------------------------------
# Making models
# ---------------------------------------------------------------------------
class Bin:
    """Quads in the world's own places, by picture; written as one model for every so many metres."""

    def __init__(self, picture, size=170.0, land=0, seconds=0.0, burns=False):
        self.burns = burns                                    # light that is on by day too
        self.picture, self.size, self.land, self.seconds, self.parts = picture, size, land, seconds, {}

    def quad(self, p, uv, shade, key=None):
        p = np.asarray(p, float)
        c = p.mean(0) if key is None else key
        v, t = self.parts.setdefault((int(c[0] // self.size), int(c[2] // self.size)), ([], []))
        k = len(v)
        shade = shade if np.ndim(shade) else (shade,) * 4
        v.extend((*q, *w, s) for q, w, s in zip(p, uv, shade))
        t += [(k, k + 1, k + 2), (k, k + 2, k + 3)]

    def write(self, folder, name, far, fog):
        lines, count = [], 0
        for (v, t) in self.parts.values():
            v = np.array(v)
            grid = 12.0 if self.land == 1 else 4.0           # (a land's picture is 12 m: it goes on from one model to the next)
            foot = np.round((v[:, :3].min(0) + v[:, :3].max(0)) / 2 / grid) * grid
            v[:, :3] -= foot
            file = f"{name}_{len(lines)}"
            write_model(folder / f"{file}.nfm", v, t, (self.picture,) * (2 if self.land == 1 else 1), land=self.land, seconds=self.seconds)
            lines.append(f"{'burn' if self.burns else 'glow' if self.land == 2 else 'object'} {folder.name}/{file} {foot[0]:.1f} {foot[1]:.1f} {foot[2]:.1f} 0 1 {far} {fog}")
            count += len(t)
        return lines, count


def lit(n):
    return float(np.clip(.62 + .44 * max(0.0, float(np.dot(n, SUN))) + .07 * n[1], .3, 1.08))


class Paint:
    """Plain coloured things (palette.png) into a Bin: boxes, beams, round stems, strips."""

    def __init__(self, bin_):
        self.b, self.write = bin_, bin_.write

    def quad(self, p, tone, shade=None, n=None):
        p = np.asarray(p, float)
        if shade is None:
            if n is None:
                n = np.cross(p[2] - p[0], p[3] - p[1])
                n = n / max(np.linalg.norm(n), 1e-9)
            shade = lit(n)
        self.b.quad(p, (art.flat(tone),) * 4, shade)

    def box(self, c, x, z, half, tone, y0=0.0, y1=1.0, top=None):
        """A box round c: its two level ways, half its size along each, from y0 to y1 over c."""
        c, x, z = np.asarray(c, float), np.asarray(x, float), np.asarray(z, float)
        P = lambda i, j, y: c + x * i * half[0] + z * j * half[1] + UP * y
        for (a, b), n in ((((-1, -1), (1, -1)), -z), (((1, -1), (1, 1)), x), (((1, 1), (-1, 1)), z), (((-1, 1), (-1, -1)), -x)):
            self.quad([P(*a, y0), P(*b, y0), P(*b, y1), P(*a, y1)], tone, n=n)
        self.quad([P(-1, -1, y1), P(1, -1, y1), P(1, 1, y1), P(-1, 1, y1)], top or tone, n=UP)

    def beam(self, a, b, wide, tone, high=None):
        a, b = np.asarray(a, float), np.asarray(b, float)
        d = unit(b - a)
        s = unit(np.cross(d, UP if abs(d[1]) < .95 else np.array([1.0, 0, 0])))
        u = np.cross(s, d)
        w, h = wide / 2, (high or wide) / 2
        ring = [s * w + u * h, -s * w + u * h, -s * w - u * h, s * w - u * h]
        for k, n in enumerate((u, -s, -u, s)):
            p, q = ring[k], ring[(k + 1) % 4]
            self.quad([a + p, b + p, b + q, a + q], tone, n=n if n[1] >= -.5 else -n * .2)

    def tube(self, path, radii, tone, sides=8):
        path = [np.asarray(p, float) for p in path]
        rows = []
        for i, p in enumerate(path):
            d = unit(path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)])
            s = unit(np.cross(d, np.array([0, 0, 1.0]) if abs(d[2]) < .9 else np.array([1.0, 0, 0])))
            u = np.cross(s, d)
            a = 2 * np.pi * np.arange(sides + 1) / sides
            out = np.cos(a)[:, None] * s + np.sin(a)[:, None] * u
            rows.append((p + out * radii[i], out))
        for (p, a), (q, b) in zip(rows, rows[1:]):
            for k in range(sides):
                self.quad([p[k], p[k + 1], q[k + 1], q[k]], tone, shade=(lit(a[k]), lit(a[k + 1]), lit(b[k + 1]), lit(b[k])))

    def turned(self, c, rows, tone, sides=16, tones=None):
        """A round thing on an upright: rows of (radius, height)."""
        a = 2 * np.pi * np.arange(sides + 1) / sides
        out = np.stack([np.cos(a), 0 * a, np.sin(a)], 1)
        c = np.asarray(c, float)
        for i, ((r0, y0), (r1, y1)) in enumerate(zip(rows, rows[1:])):
            n = np.array([y1 - y0, r0 - r1])
            n = n / max(np.hypot(*n), 1e-9)
            for k in range(sides):
                sh = [lit(unit(out[j] * n[0] + UP * n[1])) for j in (k, k + 1, k + 1, k)]
                self.quad([c + out[k] * r0 + UP * y0, c + out[k + 1] * r0 + UP * y0, c + out[k + 1] * r1 + UP * y1, c + out[k] * r1 + UP * y1], tones[i] if tones else tone, shade=sh)


def up3(q, y):
    return np.array([q[0], y, q[1]])


# ---------------------------------------------------------------------------
# The houses
# ---------------------------------------------------------------------------
# More houses out of the same faces: whose they are, and what their walls are painted (red, green, blue).
PAINTED = {"glass_tower": ("glass_tower", (1.42, 1.40, 1.36)), "concrete_tower": ("concrete_tower", (1.22, 1.13, .98)), "steel_port_hq": ("steel_port_hq", (1.22, 1.20, 1.16)),
           "harbor_condo": ("harbor_condo", (1.24, 1.16, 1.02)), "dock_loft": ("dock_loft", (1.30, 1.18, 1.06)), "port_terminal": ("port_terminal", (1.18, 1.10, .96)),
           "condo_coral": ("harbor_condo", (1.32, 1.04, .87)), "condo_sand": ("harbor_condo", (1.30, 1.17, .95)), "tower_sand": ("concrete_tower", (1.27, 1.13, .93))}


# The city's districts: what is in each (by the drawing's x and y), its walls' colours, its lamps', its name.  The colours are one
# family, five of it, laid over the same faces (tinted): a street is of a kind and no two houses need be alike.
DISTRICTS = [
    (lambda x, y: y > 566 and x < 560, [(.86, .98, 1.06), (.74, .90, .92), (1.02, 1.08, 1.06), (.82, .88, 1.00), (.94, .96, .90)], (186, 224, 255), "the port: grey blues, white-blue lamps"),
    (lambda x, y: x < 470 and y > 235, [(.90, .76, .70), (.76, .62, .57), (1.08, .96, .88), (.98, .84, .74), (1.06, 1.00, .95)], (255, 158, 74), "the west side: brick, from dark brown to faded orange, orange lamps"),
    (lambda x, y: y > 505 and x > 560, [(1.06, .98, .95), (1.04, .90, .86), (1.12, 1.10, 1.06), (1.02, .95, .86), (.96, .86, .86)], (255, 178, 158), "the seafront: terracotta and rose, rose lamps"),
    (lambda x, y: x > 560 and 234 < y < 390, [(1.08, 1.03, .86), (1.00, .93, .76), (1.14, 1.11, 1.00), (.94, .88, .76), (1.06, .97, .80)], (255, 206, 140), "the upper town: ochre and sand, amber lamps"),
    (lambda x, y: x > 540 and y > 234, [(1.02, 1.07, 1.10), (.86, .92, 1.00), (1.10, 1.12, 1.12), (.94, .97, .97), (.80, .87, .95)], (236, 240, 232), "the centre: limestone and slate, white lamps"),
    (lambda x, y: True, [(1.0, 1.0, 1.0)], (255, 206, 140), "the hill"),
]


def district(px, py):
    return next(i for i, d in enumerate(DISTRICTS) if d[0](px, py))


def tinted(shade, tint):
    """A corner's shade with its wall's colour in it, as thrashrenderer.cpp's model shader takes it: under 0, 5 bits each of red,
    green and blue (.5 to 1.5), then half the shade."""
    code = 0
    for c in tint:
        code = code * 32 + int(np.clip(round((c - .5) * 31), 0, 31))
    return tuple(-(code + min(s, 1.45) / 2 * .999) for s in (shade if np.ndim(shade) else (shade,) * 4))


class Tinted:
    """A Bin whose quads are of one colour."""

    def __init__(self, b, tint):
        self.b, self.tint = b, tint

    def quad(self, p, uv, shade, key=None):
        self.b.quad(p, uv, tinted(shade, self.tint), key)


def facade_sheets(folder):
    """Each kind's four faces on one picture (foot, middle; top, blind wall), a margin round each that goes on as it does."""
    def pad(im, wrap_y):
        a = np.asarray(im.resize((FACE - 2 * PAD,) * 2, Image.Resampling.LANCZOS))
        a = np.pad(a, ((0, 0), (PAD, PAD), (0, 0)), mode="wrap")
        return np.pad(a, ((PAD, PAD), (0, 0), (0, 0)), mode="wrap" if wrap_y else "edge")
    for name, (h, paint) in PAINTED.items():
        parts = [pad(Image.open(art.FACADES / f"{h}_{p}.png").convert("RGB"), p in ("mid", "wall")) for p in ("base", "mid", "top", "wall")]
        im = np.concatenate([np.concatenate(parts[:2], 1), np.concatenate(parts[2:], 1)], 0).astype(np.float32)
        grey = 1 - np.clip((im[..., 2:] - im[..., :1] - 6) / 14, 0, 1)    # the walls are painted, the glass is not
        im = im * (np.array(paint) * grey + np.mean(paint) * (1 - grey))
        Image.fromarray(np.clip(im, 0, 255).astype(np.uint8)).save(folder / f"{name}.png", compress_level=5)
    for h in art.HOUSES:
        parts = [pad(art.lit_windows(h, p, v, FACE - 2 * PAD), p == "mid") for p, v in (("base", 0), ("mid", 0), ("mid", 1), ("top", 0))]
        Image.fromarray(np.concatenate([np.concatenate(parts[:2], 1), np.concatenate(parts[2:], 1)], 0)).resize((FACE, FACE), Image.Resampling.LANCZOS).save(folder / f"{h}_lit.png", compress_level=5)


def on(cell, u, v):
    """A place on the sheet of four: cell 0 to 3, u from the left, v from the face's bottom."""
    m = PAD / FACE
    return ((cell % 2) + m + (1 - 2 * m) * u) / 2, ((cell // 2) + m + (1 - 2 * m) * (1 - v)) / 2


def rows_of(storeys, style):
    """A face's bands from its foot up: which picture, from where to where of it, how high."""
    each = per(style)
    foot = min(each, max(1, storeys // 2))
    top = min(each, storeys - foot)
    out, one = [("base", 0, foot / each)], 16 / each
    rest = storeys - foot - top
    while rest > 0:
        k = min(rest, each)
        out.append(("mid", 0, k / each))
        rest -= k
    out.append(("top", 1 - top / each, 1))
    return [(name, a, b, (b - a) * each * one) for name, a, b in out]


def face(day, glow, a, b, y, low, storeys, style, seed, blind=False, shop=None):
    """One side of a house, from a to b (x, z) seen from outside, left to right."""
    long = float(np.hypot(*(b - a)))
    d = (b - a) / long
    n = np.array([d[1], 0, -d[0]])
    if n[[0, 2]] @ np.array([d[1], -d[0]]) < 0:
        n = -n
    light = lit(n)
    rng = np.random.default_rng(seed)
    x, shift = 0.0, int(rng.integers(4)) / 4
    cols = []
    while x < long - .05:
        u = (x / 16 + shift) % 1
        w = min(16 * (1 - u), long - x)
        cols.append((x, x + w, u, u + w / 16))
        x += w
    key = up3((a + b) / 2, y)
    if low < y - .05:                                         # its cellar, down to the ground
        for x0, x1, u0, u1 in cols:
            p, q = a + d * x0, a + d * x1
            deep = min(y - low, 15.9)
            day.quad([up3(p, y - deep), up3(q, y - deep), up3(q, y), up3(p, y)], [on(3, u0, 1 - deep / 16), on(3, u1, 1 - deep / 16), on(3, u1, 1), on(3, u0, 1)], light * .8, key)
    h = y
    day_, glow_ = day, glow
    for i, (name, v0, v1, tall) in enumerate(rows_of(storeys, style)):
        day, glow = shop if shop and name == "base" and not blind else (day_, glow_)      # another house's ground floor
        for x0, x1, u0, u1 in cols:
            p, q = a + d * x0, a + d * x1
            cell = 3 if blind else {"base": 0, "mid": 1, "top": 2}[name]
            foot = .80 if i == 0 else 1.0
            pts = [up3(p, h), up3(q, h), up3(q, h + tall), up3(p, h + tall)]
            day.quad(pts, [on(cell, u0, v0), on(cell, u1, v0), on(cell, u1, v1), on(cell, u0, v1)], (light * foot, light * foot, light, light), key)
            if glow is not None and not blind:
                cell = {"base": 0, "mid": 1 + int(rng.integers(2)), "top": 3}[name]
                glow.quad([r + n * .07 for r in pts], [on(cell, u0, v0), on(cell, u1, v0), on(cell, u1, v1), on(cell, u0, v1)], .92, key)
        h += tall


def roof(day, h, y, more=0.0):
    c = h.corners(more)
    m, k = max(1, math.ceil(h.wide / 16)), max(1, math.ceil(h.deep / 16))
    P = lambda i, j: c[0] + (c[1] - c[0]) * i / m + (c[3] - c[0]) * j / k
    for i in range(m):
        for j in range(k):
            w, d = h.wide / m / 16, h.deep / k / 16
            day.quad([up3(P(i, j), y), up3(P(i + 1, j), y), up3(P(i + 1, j + 1), y), up3(P(i, j + 1), y)], [on(3, 0, 0), on(3, w, 0), on(3, w, d), on(3, 0, d)], .80, up3(h.at, h.y))


def on_roof(paint, glow, h, y, rng):
    """Vents, tanks, the lift's hut, on towers a mast with its red lamp."""
    x, z = np.array([h.u[0], 0, h.u[1]]), np.array([h.o[0], 0, h.o[1]])
    at = up3(h.at, y)
    s = min(h.wide, h.deep)
    paint.box(at + x * rng.uniform(-.2, .2) * h.wide + z * rng.uniform(-.2, .2) * h.deep, x, z, (s * .13, s * .10), "stone", 0, rng.uniform(2.4, 3.4), "dark")
    for _ in range(int(rng.integers(1, 5))):
        paint.box(at + x * rng.uniform(-.38, .38) * h.wide + z * rng.uniform(-.38, .38) * h.deep, x, z, (rng.uniform(.7, 1.8), rng.uniform(.7, 1.5)), ("steel", "dark", "white")[int(rng.integers(3))], 0, rng.uniform(.9, 1.7))
    if h.storeys < 14 and rng.random() < .35:                  # a water tank on its legs
        c = at + x * rng.uniform(-.3, .3) * h.wide + z * rng.uniform(-.3, .3) * h.deep
        for i in (-1, 1):
            for j in (-1, 1):
                paint.beam(c + x * i * 1.1 + z * j * 1.1, c + x * i * .9 + z * j * .9 + UP * 2.6, .16, "dark")
        paint.turned(c, ((0, 2.6), (1.5, 2.6), (1.5, 5.2), (0, 6.2)), "wood", 12)
    if h.storeys > 18:
        long = rng.uniform(9, 20)
        paint.tube([at, at + UP * long * .6, at + UP * long], [.35, .22, .08], "steel", 6)
        spark(glow, at + UP * long, 1.6, (255, 40, 30), 1.0)


def spark(glow, c, r, tone, strong):
    """A small light seen from anywhere: three crossed cards of the soft round one in its colour's row."""
    u, v, w, h = art_cell(tone)
    for a, b in ((np.array([1.0, 0, 0]), UP), (np.array([0, 0, 1.0]), UP), (np.array([1.0, 0, 0]), np.array([0, 0, 1.0]))):
        glow.quad([c - a * r - b * r, c + a * r - b * r, c + a * r + b * r, c - a * r + b * r], ((u, v + h), (u + w, v + h), (u + w, v), (u, v)), strong)


TONES = [(255, 206, 140), (255, 58, 150), (40, 226, 255), (255, 168, 36), (255, 40, 30), (70, 255, 130), (176, 84, 255), (255, 244, 224),
         (255, 158, 74), (186, 224, 255), (255, 178, 158), (236, 240, 232)]      # (the last ones: the districts' lamps)


def art_cell(tone):
    k = min(range(len(TONES)), key=lambda i: sum((a - b) ** 2 for a, b in zip(TONES[i], tone)))
    return (k % 4) * .25 + .004, (k // 4) * .25 + .004, .242, .242


def lights_sheet():
    """Soft round lights, one of each colour: four by four."""
    S = 256
    yy, xx = np.mgrid[0:S, 0:S] / (S / 2 - .5) - 1
    r = np.clip(1 - np.hypot(xx, yy) / .96, 0, 1)
    a = .55 * r * r * (3 - 2 * r) + .45 * r ** 4
    out = np.zeros((4 * S, 4 * S, 4), np.float32)
    for k, tone in enumerate(TONES):
        out[k // 4 * S:(k // 4 + 1) * S, k % 4 * S:(k % 4 + 1) * S] = np.concatenate([np.ones((S, S, 1)) * np.array(tone), a[..., None] * 255], 2)
    return Image.fromarray(out.astype(np.uint8))


def pool(glow, rd, s, x, r, tone, strong, along=1.0, lift=None):
    """Light lying on the road round a place: s its slice (a fraction too), x metres to the right."""
    u, v, w, h = art_cell(tone)
    n = 6

    def P(ds, dx):
        q = s + ds / rd.step
        i, t = int(math.floor(q)), q - math.floor(q)
        a, b = i % rd.n, (i + 1) % rd.n
        up = rd.lift if lift else np.zeros(rd.n)
        return (rd.pos[a] + rd.right[a] * (x + dx) + UP * up[a]) * (1 - t) + (rd.pos[b] + rd.right[b] * (x + dx) + UP * up[b]) * t + UP * .06
    g = np.linspace(-1, 1, n + 1)
    pts = [[P(i * r * along, j * r) for j in g] for i in g]
    c = pts[n // 2][n // 2]
    for i in range(n):
        for j in range(n):
            uv = [(u + w * (b + 1) / 2, v + h * (a + 1) / 2) for a, b in ((g[i], g[j]), (g[i + 1], g[j]), (g[i + 1], g[j + 1]), (g[i], g[j + 1]))]
            glow.quad([pts[i][j], pts[i + 1][j], pts[i + 1][j + 1], pts[i][j + 1]], uv, strong, c)


def neon_uv(at, flip=False):
    x, y, w, h = at
    e = .0008
    x0, x1 = (x + e, x + w - e)
    return ((x0, y + h - e), (x1, y + h - e), (x1, y + e), (x0, y + e))


def sign(day, glow, paint, c, along, wide, tall, at, both=False, thick=.16, cut=False, bright=1.0):
    """A neon sign: its middle, the way it reads, its size, its place on the sheet; seen from the front, or from both sides; cut:
    of a shape of its own, no box behind it."""
    along = unit(along)
    n = np.cross(UP, along)
    for sg in ((1, -1) if both else (1,)):
        a = along * sg
        o = n * sg * thick
        p = [c + o - a * wide / 2 - UP * tall / 2, c + o + a * wide / 2 - UP * tall / 2, c + o + a * wide / 2 + UP * tall / 2, c + o - a * wide / 2 + UP * tall / 2]
        day.quad(p, neon_uv(at), .95)
        glow.quad([q + n * sg * .05 for q in p], neon_uv(at), bright)
    if not cut:
        paint.box(c - UP * tall / 2, along, n, (wide / 2, thick * .9), "black", 0, tall)


def sushi(B, c, o, tall):
    """A fish swimming over a tall SUSHI sign, out from the wall."""
    f = c + UP * (tall / 2 + 1.35) + o * .75
    sign(B["neon"], B["neon_lit"], B["dark_paint"], f, o, 4.4, 2.2, art.SPECIAL_AT["sushi"], True, .07, cut=True)
    B["dark_paint"].beam(f - UP * .2 - o * 2.6, f - UP * .2 - o * 1.2, .10, "black")


HOTEL_BRIGHT = .50                         # of the other signs' light: they are big, white and blue, and were too bright at night


def hotel_of(track):
    a, b = track.spec.get("hotel", (1790, 1905))
    known = [(h, s) for h, s in track.fronts if a <= s <= b and h.wide >= 15]
    return max(known, key=lambda q: (min(q[0].storeys, 14), q[0].wide))


def hotel(track, say):
    """The Hotel Oceanic, the highest house that looks out over the bars by the water: its name on the roof, and down its corner."""
    B, rd = track.bins, track.road
    h, s = track.hotel
    x, o = np.array([h.u[0], 0, h.u[1]]), np.array([h.o[0], 0, h.o[1]])
    base = h.y + (4.0 if h.bar is not None else 0)
    top = base + h.storeys * 16 / per(h.style)
    wide = min(24.0, h.wide * 1.0)
    p = B["paint"]
    c = up3(h.at, top) + o * (h.deep / 2 - 1.2) + UP * (1.6 + wide / 8)
    sign(B["neon"], B["neon_lit"], p, c, x, wide, wide / 4, art.SPECIAL_AT["hotel"], False, .16, cut=True, bright=HOTEL_BRIGHT)
    for e in np.linspace(-.27, .27, 5):                        # the frame that carries it (tucked behind plaque)
        q = c + x * wide * e - o * .12
        p.beam(q - UP * (wide / 8 + 1.7), q + UP * wide / 16, .14, "dark")
        p.beam(q + UP * wide / 20, q - o * 2.2 - UP * (wide / 8 + 1.6), .10, "dark")
    for y in (-.46, -.1):
        p.beam(c + x * wide * -.28 - o * .14 + UP * wide / 4 * y, c + x * wide * .28 - o * .14 + UP * wide / 4 * y, .12, "dark")
    tall = min(11.0, top - base - 1.0)
    for e in (-1, 1):
        q = up3(h.at, base) + o * (h.deep / 2 + .35 + tall * .3125 / 2) + x * e * (h.wide / 2 - .5) + UP * (1.0 + tall / 2)
        sign(B["neon"], B["neon_lit"], p, q, o, tall * .3125, tall, art.SPECIAL_AT["hotel_tall"], True, .07, cut=True, bright=HOTEL_BRIGHT)
    pool(B["pools"], rd, s, side_of(rd, h, s) * (rd.wall[s] - 1), 13, art.CYAN, .42, 1.2)
    say(f"[CITY] the Hotel Oceanic: {h.storeys} storeys, {h.style}, bar {h.bar}, {h.wide:.0f} m wide, by node {s}, side {side_of(rd, h, s)}")


def walled(track, a, b):
    """Whether a house's side stands against another house."""
    d = (b - a) / np.hypot(*(b - a))
    ras, m = track.raster, (a + b) / 2 + np.array([d[1], -d[0]]) * 2.6
    j, i = int((m[1] - ras.z0) / RASTER), int((m[0] - ras.x0) / RASTER)
    return bool(ras.top[min(max(j, 0), ras.nz - 1), min(max(i, 0), ras.nx - 1)] > -90)


def occluders(track, out, say):
    """What hides the city from a street: the houses' walls and roofs and the ground, a little inside of what is drawn
    (native_world_objects.cpp's occluders.bin; src/lib/modelview.h)."""
    quads = []
    for h in track.houses:
        for q, y0, y1 in walls_of(h):
            c = q.corners(-INSIDE)
            P = lambda k, y: (c[k % 4][0], y, c[k % 4][1])
            quads += [[P(k, y0), P(k + 1, y0), P(k + 1, y1), P(k, y1)] for k in range(4)]
            quads.append([P(k, y1) for k in range(4)])
    n = len(quads)
    for _, tris in track.coast.lumps():
        quads += [[t[0], t[1], t[2], t[2]] for t in tris if t[:, 1].min() > 0]
    np.array(quads, "<f4").tofile(out / "occluders.bin")
    say(f"[CITY] what hides: {n} pieces of houses, {len(quads) - n} of ground")


INSIDE = .30                               # m a house's hiding walls stand in from its own


def walls_of(h):
    """A house's one or two bodies: each a House for its corners, its foot and its top (houses() draws them so; the lower one has
    three storeys at least)."""
    one, y = 16 / per(h.style), h.y + (4.0 if h.bar is not None else 0)
    if h.storeys > 16 and min(h.wide, h.deep) >= 24:
        up = House(h.at, h.u, h.wide - 8, h.deep - 8, 0, 0, 0, h.style, 0)
        return [(h, h.low, y + 3 * one - 1.0), (up, y, y + h.storeys * one - 1.2)]
    return [(h, h.low, y + h.storeys * one - 1.2)]


def houses(track, folder, say):
    rng = np.random.default_rng(track.spec["seed"] + 3)
    rd = track.road
    facade_sheets(folder)
    day_im, glow_im = art.neon()
    day_im.save(folder / "neon.png", compress_level=6)
    glow_im.save(folder / "neon_lit.png", compress_level=6)
    b0, b1 = art.bars()
    b0.resize((2048, 2048)).save(folder / "bars.png", compress_level=6)
    b1.resize((2048, 2048)).save(folder / "bars_lit.png", compress_level=6)
    B = track.bins
    count = {"signs": 0, "bars": 0}
    fronts = {id(h): s for h, s in track.fronts}
    neon = rd.spec.get("neon", [0, rd.n])
    track.hotel = hotel_of(track)
    for h in track.houses:
        s = fronts.get(id(h))
        r = np.random.default_rng(h.seed)
        x, o = np.array([h.u[0], 0, h.u[1]]), np.array([h.o[0], 0, h.o[1]])
        d = DISTRICTS[district(*rd.pixel(*h.at))]
        r2 = np.random.default_rng(h.seed + 17)                # (its own, so that nothing else of the house changes)
        tint = np.array(d[1][int(r2.integers(len(d[1])))]) * r2.uniform(.95, 1.05)
        day, glow = Tinted(B[h.style], tint), B[PAINTED[h.style][0] + "_lit"]
        shop = None
        if r2.random() < .45:
            q = [k for k in PAINTED if per(k) == per(h.style) and k not in (h.style, "port_terminal", "glass_tower")]
            if q and h.style != "port_terminal":
                q = q[int(r2.integers(len(q)))]
                shop = Tinted(B[q], np.array(d[1][int(r2.integers(len(d[1])))])), B[PAINTED[q][0] + "_lit"]
        y = h.y
        if h.bar is not None:
            y = bar(track, h, s, r)
            count["bars"] += 1
        parts = [(h, y, h.storeys, h.low if h.bar is None else y)]
        if h.storeys > 16 and min(h.wide, h.deep) >= 24:       # a tower on its foot
            low = int(r.integers(4, 7)) if per(h.style) == 4 else 3
            up = House(h.at, h.u, h.wide - 8, h.deep - 8, 0, 0, h.storeys - low, h.style, h.seed)
            one = 16 / per(h.style)
            parts = [(h, y, low, h.low), (up, y + low * one, h.storeys - low, y + low * one - .5)]
        for q, y0, storeys, bottom in parts:
            c = q.corners()
            for k in range(4):
                blind = q is h and walled(track, c[k], c[(k + 1) % 4])
                face(day, glow, c[k], c[(k + 1) % 4], y0, bottom, storeys, h.style, h.seed + k, blind, shop if q is h else None)
            top = y0 + storeys * 16 / per(h.style)
            roof(day, q, top - .7)
        on_roof(B["paint"], B["lights"], parts[-1][0], top - .7, r)
        if s is None or not neon[0] <= s <= neon[1] or h.bar is not None or getattr(h, "kind", 0) not in (STREET, AVENUE):
            continue
        front = up3(h.at, y) + o * h.deep / 2
        if r.random() < .40 and h.storeys >= 4:                # a tall sign out from its corner
            k = int(r.integers(8))
            tall = min(9.5, h.tall * .55)
            e = 1 if r.random() < .5 else -1
            c = front + x * e * (h.wide / 2 - 1.0) + o * 1.45 + UP * (5.4 + tall / 2)
            sign(B["neon"], B["neon_lit"], B["dark_paint"], c, o, tall / 4, tall, art.TALL_AT[k], True)
            if art.TALL[k][0] == "SUSHI":
                sushi(B, c, o, tall)
            for q in (-.3, .3):
                B["dark_paint"].beam(c + UP * tall * q - o * 1.6, c + UP * tall * q - o * .8, .12, "dark")
            count["signs"] += 1
            pool(B["pools"], rd, s, side_of(rd, h, s) * (rd.wall[s] + 1), 7.5, art.TALL[k][1], .34)
        if r.random() < .34:                                   # and a long one over its shops
            k = int(r.integers(16))
            wide = min(9.0, h.wide * .6)
            c = front + x * r.uniform(-.15, .15) * h.wide + UP * 4.6 + o * .12
            sign(B["neon"], B["neon_lit"], B["dark_paint"], c, x, wide, wide / 4, art.LONG_AT[k])
            count["signs"] += 1
    hotel(track, say)
    say(f"[CITY] {len(track.houses)} houses, {count['bars']} of them bars, {count['signs']} neon signs on the others")


def side_of(rd, h, s):
    """On which side of the first road's middle a house stands: -1 left, 1 right."""
    return 1 if (h.at - rd.pos[s][[0, 2]]) @ rd.flat[s][[0, 2]] > 0 else -1


def bar(track, h, s, rng):
    """A bar on a house's ground floor: its front, an awning, its name in neon, tables under parasols.  Back comes the height of its ceiling."""
    B, rd = track.bins, track.road
    x, o = np.array([h.u[0], 0, h.u[1]]), np.array([h.o[0], 0, h.o[1]])
    front = up3(h.at, h.y) + o * h.deep / 2
    k, tall = h.bar, 4.0
    a, b = front - x * h.wide / 2, front + x * h.wide / 2
    v0, v1 = (k + 1) / 4 - .002, k / 4 + .002
    # Seen from the street the front runs from its left to its right.
    p = [a + o * .22, b + o * .22, b + o * .22 + UP * tall, a + o * .22 + UP * tall]
    uv = ((.002, v0), (.998, v0), (.998, v1), (.002, v1))
    B["bars"].quad(p, uv, lit(o))
    B["bars_lit"].quad([q + o * .05 for q in p], uv, 1.0)
    paint = B["dark_paint"]
    c = h.corners()
    for i in (1, 2, 3):                                        # the other sides of its ground floor
        p, q = c[i], c[(i + 1) % 4]
        paint.quad([up3(p, h.low), up3(q, h.low), up3(q, h.y + tall), up3(p, h.y + tall)], "stone")
    paint.quad([a - UP * 1.6 + o * .2, b - UP * 1.6 + o * .2, b + o * .22, a + o * .22], "stone")
    paint.quad([a + o * .22 + UP * tall, b + o * .22 + UP * tall, b + UP * tall, a + UP * tall], "stone", n=UP)
    tone = ("red", "teal", "cream", "navy")[int(rng.integers(4))]
    n = 8
    for i in range(n):                                         # a striped awning
        p, q = a + (b - a) * (.06 + .88 * i / n), a + (b - a) * (.06 + .88 * (i + 1) / n)
        t = tone if i % 2 else "white"
        paint.quad([p + o * 1.9 + UP * 2.95, q + o * 1.9 + UP * 2.95, q + o * .25 + UP * 3.45, p + o * .25 + UP * 3.45], t, n=unit(UP + o * .4))
        paint.quad([p + o * 1.9 + UP * 2.70, q + o * 1.9 + UP * 2.70, q + o * 1.9 + UP * 2.95, p + o * 1.9 + UP * 2.95], t, n=o)
    name = int(rng.integers(16))
    if h.seed % 7 == 0 and h is not track.hotel[0]:                                        # the calligrapher's, out over the pavement
        sign(B["neon"], B["neon_lit"], paint, front + UP * (tall + 1.9) + o * 2.7 - x * (h.wide / 2 - .3), o, 4.6, 2.3, art.SPECIAL_AT["quill"], True, .07, cut=True)
        paint.beam(front + UP * (tall + 3.2) - x * (h.wide / 2 - .3), front + UP * (tall + 3.2) + o * 5.0 - x * (h.wide / 2 - .3), .09, "black")
    sign(B["neon"], B["neon_lit"], paint, front + UP * (tall + 1.05) + o * .30 - x * 1.6, x, 7.6, 1.9, art.LONG_AT[name])
    fig = art.FIGURES[int(rng.choice([0, 1, 2, 3, 4, 7]))]
    if art.SIGNS[name][0].startswith("NOODLES"):
        fig = "nigiri"
    sign(B["neon"], B["neon_lit"], paint, front + UP * (tall + 1.35) + o * .30 + x * 5.2, x, 2.6, 2.6, art.FIGURE_AT.get(fig) or art.SPECIAL_AT[fig], cut=fig == "nigiri")
    if rng.random() < .6 and h is not track.hotel[0]:
        j = (1, 2, 4, 7, 6)[int(rng.integers(5))]
        e = 1 if rng.random() < .5 else -1
        sign(B["neon"], B["neon_lit"], paint, front + x * e * (h.wide / 2 - .4) + o * 1.3 + UP * 8.6, o, 1.7, 6.8, art.TALL_AT[j], True)
        if art.TALL[j][0] == "SUSHI":
            sushi(B, front + x * e * (h.wide / 2 - .4) + o * 1.3 + UP * 8.6, o, 6.8)
    fcol = art.SIGNS[name][3]
    tones = (art.SIGNS[name][1], fcol[0] if isinstance(fcol[0], tuple) else fcol)
    sg = side_of(rd, h, s)
    pool(B["pools"], rd, s - .7, sg * (rd.wall[s] + 1.5), 9.0, tones[0], .50, 1.0)
    pool(B["pools"], rd, s + .7, sg * (rd.wall[s] - 2.5), 8.0, tones[1], .34, 1.2)
    for i in range(3):                                         # tables out in front
        c = front + x * (-5.2 + 5.2 * i + rng.uniform(-.5, .5)) + o * rng.uniform(3.4, 4.4) + UP * .02
        shade = ("red", "cream", "teal", "orange", "white")[int(rng.integers(5))]
        paint.tube([c, c + UP * 2.5], [.035, .035], "steel", 5)
        paint.turned(c, ((1.55, 2.12), (.8, 2.42), (0, 2.68)), shade, 8)
        paint.turned(c, ((.52, .74), (.52, .78), (0, .78)), "white", 10)
        for q in range(4):
            g = c + (x * math.cos(q * 1.57 + .6) + o * math.sin(q * 1.57 + .6)) * .95
            paint.box(g, x, o, (.2, .2), "wood", .40, .46)
            for i1, j1 in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                paint.beam(g + x * i1 * .17 + o * j1 * .17, g + x * i1 * .17 + o * j1 * .17 + UP * .42, .035, "dark")
            paint.quad([g + x * .2 - o * .2 + UP * .46, g - x * .2 - o * .2 + UP * .46, g - x * .2 - o * .2 + UP * .9, g + x * .2 - o * .2 + UP * .9], "wood")
    for i in range(7):                                         # a string of bulbs over them
        t = i / 6
        c = front + x * (t - .5) * h.wide * .92 + o * 4.6 + UP * (3.2 - 1.6 * t * (1 - t))
        spark(B["lights"], c, .34, (255, 206, 140), 1.0)
        if i < 6:
            t1 = (i + 1) / 6
            d = front + x * (t1 - .5) * h.wide * .92 + o * 4.6 + UP * (3.2 - 1.6 * t1 * (1 - t1))
            paint.beam(c + UP * .05, d + UP * .05, .025, "black")
    for e in (-1, 1):
        g = front + x * e * h.wide * .46 + o * 4.6
        paint.tube([g, g + UP * 3.25], [.05, .04], "dark", 5)
    return h.y + tall


# ---------------------------------------------------------------------------
# The lamps
# ---------------------------------------------------------------------------
def one_model(folder, name, draw, picture="palette.png", land=0, near=None):
    """A model drawn once and put in many places."""
    b = Bin(picture, 1e6, land)
    draw(Paint(b), b)
    v, t = [], []
    for more, tris in b.parts.values():                       # (it stands across the corner of four squares of its Bin)
        t += [tuple(i + len(v) for i in q) for q in tris]
        v += more
    write_model(folder / f"{name}.nfm", v, t, (picture,), land=land)
    return len(t)


def lamp(p, b, arms=(1,), high=8.6, reach=2.9):
    """A street lamp: a round tapering post, its arm in one curve with it, a flat rounded head.  Its arm goes to -z."""
    p.box((0, 0, 0), (1, 0, 0), (0, 0, 1), (.30, .30), "stone", -.1, .09)
    p.turned((0, 0, 0), ((.25, .09), (.25, .16), (.19, .22), (.17, .34), (.155, 1.05), (.185, 1.09), (.185, 1.16), (.12, 1.24)), "dark", 12)
    for i in (-1, 1):                                         # its bolts, and the door to its fuses
        for j in (-1, 1):
            p.turned((i * .235, .09, j * .235), ((.035, 0), (.035, .05), (0, .06)), "steel", 6)
    p.box((0, 0, .165), (1, 0, 0), (0, 0, 1), (.065, .012), "steel", .45, .90)
    p.tube([(0, 1.2, 0), (0, high * .6, 0), (0, high - 1.3, 0)], [.115, .09, .075], "dark", 10)
    for y in (3.2, high - 1.42):                              # the rings where its tubes join
        p.turned((0, y, 0), ((.09, 0), (.125, .03), (.125, .10), (.09, .13)), "dark", 10)
    for sg in arms:
        a = np.linspace(0, math.pi / 2, 8)
        path = [(0, high - 1.3 + 1.25 * math.sin(q), -sg * 1.25 * (1 - math.cos(q))) for q in a] + [(0, high + .02, -sg * (reach - .4))]
        p.tube(path, np.linspace(.075, .055, len(path)), "dark", 8)
        p.tube([(0, high - 2.3, 0), (0, high - 1.35, -sg * .42), (0, high - .32, -sg * 1.02)], [.028, .028, .028], "dark", 6)      # its stay
        p.turned((0, high - .10, -sg * (reach - .62)), ((.06, 0), (.10, .03), (.10, .19), (.06, .22)), "steel", 8)                 # and the head's socket
        # The head: a long drop, round in plan, flat below.
        rows = []
        for t in np.linspace(0, 1, 9):
            w = .17 * math.sin(math.pi * (.12 + .80 * t)) ** .6
            rows.append((np.array([0, high + .02, -sg * (reach - .55 + 1.05 * t)]), w, .085 * math.sin(math.pi * (.1 + .85 * t)) ** .7))
        for (c0, w0, h0), (c1, w1, h1) in zip(rows, rows[1:]):
            q = np.linspace(0, math.pi, 7)
            for i in range(6):
                P = lambda c, w, h, u: c + np.array([math.cos(u) * w, math.sin(u) * h, 0])
                n = lambda u: lit(np.array([math.cos(u), math.sin(u), 0]))
                p.quad([P(c0, w0, h0, q[i]), P(c0, w0, h0, q[i + 1]), P(c1, w1, h1, q[i + 1]), P(c1, w1, h1, q[i])], "dark", shade=(n(q[i]), n(q[i + 1]), n(q[i + 1]), n(q[i])))
            p.quad([c0 - [w0, 0, 0], c0 + [w0, 0, 0], c1 + [w1, 0, 0], c1 - [w1, 0, 0]], "lamp", shade=.95)


def lamp_light(b, arms=(1,), high=8.6, reach=2.9, tone=(255, 206, 140)):
    for sg in arms:
        c = np.array([0, high - .03, -sg * reach])
        u, v, w, h = art_cell(tone)
        b.quad([c + (-.5, 0, -.95), c + (.5, 0, -.95), c + (.5, 0, .95), c + (-.5, 0, .95)], ((u, v), (u + w, v), (u + w, v + h), (u, v + h)), 1.3)
        spark(b, c - UP * .04, .85, tone, .8)


def yaw_to(d):
    """The yaw that turns a model's -z to the way d."""
    return math.degrees(math.atan2(d[0], -d[2]))


OLD_TOWN, OLD_LAMP, OLD_EVERY, GLOBES = 1, 1.5, 5, (255, 206, 140)      # the district with the globes; of the model's 3 m; slices from one to the next on a side; its light


def lamps(track, folder, lines, say):
    rd, land, B = track.road, track.land, track.bins
    one_model(folder, "lamp", lambda p, b: lamp(p, b))
    for i, (_, _, tone, _) in enumerate(DISTRICTS):
        one_model(folder, f"lamp_lit_{i}", lambda p, b: lamp_light(b, tone=tone), "lights.png", 2)
    count = old = 0

    def put(at, d, s, x, lift=False, strong=.52):
        nonlocal count, old
        yaw = yaw_to(d)
        i = district(*rd.pixel(at[0], at[2]))
        if i == OLD_TOWN:                                      # assets/objects/street_lamp: two globes on cast iron, its arms along the road
            lines.append(f"object street_lamp/street_lamp {at[0]:.2f} {at[1]:.2f} {at[2]:.2f} {yaw:.1f} {OLD_LAMP} 450 1")
            lines.append(f"glow street_lamp/street_lamp_lit {at[0]:.2f} {at[1]:.2f} {at[2]:.2f} {yaw:.1f} {OLD_LAMP} 900 .7")
            old += 1
            pool_at(at, d, s, x if s is None else math.copysign(abs(x) + 1.0, x), lift, .56, GLOBES, 7.5)
            return
        lines.append(f"object {folder.name}/lamp {at[0]:.2f} {at[1]:.2f} {at[2]:.2f} {yaw:.1f} 1 620 1")
        lines.append(f"glow {folder.name}/lamp_lit_{i} {at[0]:.2f} {at[1]:.2f} {at[2]:.2f} {yaw:.1f} 1 1100 .7")
        count += 1
        pool_at(at, d, s, x, lift, strong, DISTRICTS[i][2], 10.5)

    def pool_at(at, d, s, x, lift, strong, tone, r):
        """A lamp's light on the ground."""
        if s is None:                                          # by a lane: a round patch on its own ground
            u, v, w, h = art_cell(tone)
            ln, t0, c0 = x                                     # the lane, how far along it, how far across
            c0 -= math.copysign(2.6, c0)
            ups = np.linspace(-1, 1, 9)
            edge = ln.cols[-1] - .02
            across = np.unique(np.round([q for q in (*np.linspace(c0 - r, c0 + r, 9), *ln.cols) if abs(q) <= edge and abs(q - c0) <= r], 3))

            def P(a, b):                                       # on its ground, over the kerb too: a flat patch was cut off by the slope
                t = t0 + a * r * 1.25
                m, side = (np.array([np.interp(t, ln.at, g[:, k]) for k in (0, 1)]) for g in (ln.mid, ln.r))
                q = m + side * b
                return np.array([q[0], ln.high(q, b) + .06, q[1]])
            c = P(0, c0)
            for a0, a1 in zip(ups, ups[1:]):
                if t0 + a0 * r * 1.25 < 0 or t0 + a1 * r * 1.25 > ln.at[-1]:
                    continue
                for b0, b1 in zip(across, across[1:]):
                    B["pools"].quad([P(a0, b0), P(a0, b1), P(a1, b1), P(a1, b0)],
                                    [(u + w * ((b - c0) / r + 1) / 2, v + h * (a + 1) / 2) for a, b in ((a0, b0), (a0, b1), (a1, b1), (a1, b0))], strong * .8, c)
        else:
            pool(B["pools"], rd, s, x, r, tone, strong, 1.25, lift)
    every = {HILL: 9, DECK: 7}
    sewer = 9                                                  # build_port_city_track.SEWER

    def stand(s, side):
        """One by the road on a side; None: that side is over water, try the other; False: not here."""
        k = int(land.kind[side][s])
        sg = 1 if side else -1
        p = land.nodes[side][s][1] + sg * rd.flat[s] * (.42 if k != DECK else .05)
        second = rd.off[s] > 3 and rd.split_side[s] == side
        if second and rd.dock[s] and rd.off[s] > 20:
            return None
        if rd.lanes.on(*(p + sg * rd.flat[s] * .5)[[0, 2]], .8):
            return False
        reach = rd.W[side][s] + .4 - 2.9
        x = sg * (rd.wall[s] + (rd.off[s] if second else 0) + reach - 1.0)
        put(p - UP * .1, -sg * rd.flat[s], s, x, second)
        return True
    last, side = -99, 0
    west = [-99, -99]                                          # its last ones on the left and on the right
    for s in range(3, rd.n - 2):
        if rd.gap[s] or any(a - 3 < s < z + 3 for a, z, _ in rd.gaps):
            continue
        if district(*rd.pixel(rd.pos[s][0], rd.pos[s][2])) == OLD_TOWN:      # small ones: on both sides, by turns
            for q in (0, 1):
                if s - west[q] >= OLD_EVERY and s - west[1 - q] >= OLD_EVERY // 2 and land.kind[q][s] != SHED and stand(s, q):
                    west[q] = last = s
            continue
        k = int(land.kind[side][s])
        if s - last < every.get(k, 5) or k in (SHED, sewer):
            continue
        if k == HILL and rd.wild[s] > .5 and abs(rd.curve[s]) < 1 / 160 and s - last < 16:
            continue
        done = stand(s, side)
        if done is None:
            side = 1 - side
        elif done:
            last, side = s, 1 - side
    for ln in rd.lanes.lanes:
        if ln.gap:                                             # not built yet
            continue
        side = 1
        for t in np.arange(16.0, ln.at[-1] - 8, 27.0):
            m, r = (np.array([np.interp(t, ln.at, a[:, k]) for k in (0, 1)]) for a in (ln.mid, ln.r))
            q = m + r * side * (ln.cols[-1] - .5)
            if rd.lanes.edge_free(m + r * side * (ln.cols[-1] + .8)) and rd.lanes.on(*q):
                put(np.array([q[0], ln.high(q, ln.cols[-1] - .5) - .03, q[1]]), np.array([-r[0], 0, -r[1]]) * side, None, (ln, float(t), side * (ln.cols[-1] - .5)))
                side = -side
    say(f"[CITY] {count} lamps, {old} with globes on the west side")


# ---------------------------------------------------------------------------
# Trees
# ---------------------------------------------------------------------------
#        source, how high, how far out, its picture
TREES = {"pine": ("pine_umbrella", 14.0, 6.6), "aleppo": ("pine_aleppo", 12.0, 4.6), "young": ("pine_young", 6.0, 2.1), "oak": ("raceway1_oak_tall", 13.0, 5.6), "oak_wide": ("raceway1_oak_spread", 9.5, 6.0),
         "palm": ("trk002_158", 11.0, 3.5), "palm_bent": ("trk002_159", 9.5, 3.5), "fan": ("trk006_69", 2.0, 1.9)}


def tree(folder, name):
    source, high, reach = TREES[name]
    v, t, near = [], [], []
    root = base.ROOT / "assets" / "trees"
    for line in (root / f"{source}.mesh").read_text().splitlines():
        q = line.split()
        if q and q[0] == "v":
            x = [float(c) for c in q[1:7]]
            v.append((x[0] * reach, x[1] * high, x[2] * reach, *x[3:]))
        elif q and q[0] == "t":
            t.append([int(c) for c in q[1:4]])
            near.append(int(q[4]) if len(q) > 4 else 0)
    v = np.array(v)
    foot = v[v[:, 1] < high * .03]
    v[:, [0, 2]] -= foot[:, [0, 2]].mean(0)
    (folder / f"{source}.png").write_bytes((root / f"{source}.png").read_bytes())
    write_model(folder / f"{name}.nfm", v, t, (f"{source}.png",), near=near)
    return len(t)


def trees(track, folder, lines, say):
    rd, land, coast, ras = track.road, track.land, track.coast, track.raster
    rng = np.random.default_rng(track.spec["seed"] + 9)
    tris = {k: tree(folder, k) for k in TREES}
    many = dict.fromkeys(TREES, 0)
    stood = {}

    def put(kind, x, z, y=None, far=900, room=2.2):
        key = (int(x // 6), int(z // 6))
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                if any(math.hypot(x - a, z - b) < room for a, b in stood.get((key[0] + i, key[1] + j), ())):
                    return False
        stood.setdefault(key, []).append((x, z))
        y = float(coast.ground(x, z)[0]) if y is None else y
        lines.append(f"object {folder.name}/{kind} {x:.1f} {y - .12:.2f} {z:.1f} {rng.integers(360)} {rng.uniform(.82, 1.2):.2f} {far} 1")
        many[kind] += 1
        return True

    def free(x, z, r=1.2):
        q = np.array([x, z])
        return ras.free([q + (-r, -r), q + (r, -r), q + (r, r), q + (-r, r)]) and coast.dry(x, z)[0] > 1.6 and coast.road_gap(x, z)[0] > 1.0 and track.gap_of(q)[0] > 1.0
    # Between a split's two roads, in the city.
    for b, m, side in rd.splits:
        if rd.style[b]["between"] != "houses":
            continue
        run = 0
        for s in range(b * PER_BLOCK, (b + m) * PER_BLOCK):
            a2, b2 = rd.across(s)[1:3]
            if not rd.solid[s] or b2 - a2 < 8:
                continue
            for d in np.arange(a2 + 3.4, b2 - 3.0, 9.0):
                p = rd.pos[s] + rd.flat[s] * (1 if side else -1) * (d + rng.uniform(-.8, 1.6))
                if ras.free([(p[0] + i, p[2] + j) for i, j in ((-1.6, -1.6), (1.6, -1.6), (1.6, 1.6), (-1.6, 1.6))]) and rng.random() < (.55 if d < a2 + 4 or d > b2 - 13 else .30):
                    put(("oak_wide", "aleppo", "oak", "palm")[int(rng.integers(4))], p[0], p[2], room=6.0)
    # On the ground between the lanes and the road.
    rng3 = np.random.default_rng(83)
    for ring in rd.lanes.islands_:
        g = extras.Polygon(ring).buffer(-2.2)
        if g.area < 90:
            continue
        x0, z0, x1, z1 = g.bounds
        for x in np.arange(x0, x1, 6.5):
            for z in np.arange(z0, z1, 6.5):
                q = np.array([x, z]) + rng3.uniform(-2, 2, 2)
                if g.contains(extras.Point(*q)) and free(q[0], q[1], 1.6) and rng3.random() < .75:
                    put(("oak_wide", "aleppo", "oak", "young", "fan", "fan")[int(rng3.integers(6))], q[0], q[1], room=4.5)
    # Where no house may stand for the view: woods on the cliff and at its foot.
    for ring in extras.spec(track).get("groves", []):
        g = extras.Polygon(ring)
        x0, z0, x1, z1 = g.bounds
        for x in np.arange(x0, x1, 8.0):
            for z in np.arange(z0, z1, 8.0):
                q = np.array([x, z]) + rng3.uniform(-3, 3, 2)
                if g.contains(extras.Point(*q)) and coast.dry(*q)[0] > 5 and track.gap_of(q)[0] > 6 and rng3.random() < .72:
                    put(("pine", "aleppo", "aleppo", "oak", "young", "oak_wide")[int(rng3.integers(6))], q[0], q[1], far=1100, room=5.0)
    # Rows by the avenues, the park and the quays.
    for k, sg in ((0, -1), (1, 1)):
        run = 0.0
        for s in range(2, rd.n - 2):
            run += rd.step
            kind = int(land.kind[k][s])
            if rd.gap[s] or kind not in (AVENUE, PARK, QUAY, BARS, STREET):
                continue
            want = {AVENUE: 13, PARK: 12, QUAY: 19, BARS: 26, STREET: 26}[kind]
            if run < want:
                continue
            p = land.nodes[k][s][1] + sg * rd.flat[s] * (3.4 if kind in (AVENUE, PARK) else 2.4)
            if not free(p[0], p[2], .7 if kind != STREET else 3.0):
                continue
            run = 0
            which = {AVENUE: ("oak_wide", "aleppo", "palm"), PARK: ("pine", "palm", "oak"), QUAY: ("palm", "palm_bent"), BARS: ("palm", "palm_bent"), STREET: ("oak_wide", "aleppo")}[kind]
            put(which[int(rng.integers(len(which)))] if kind != AVENUE else which[(s // 220) % 3], p[0], p[2])
            if kind == PARK:
                for _ in range(2):
                    q = p + sg * rd.flat[s] * rng.uniform(6, 26) + unit(rd.fwd[s]) * rng.uniform(-6, 6)
                    if free(q[0], q[2], 2):
                        put(("pine", "oak", "oak_wide", "aleppo", "fan")[int(rng.integers(5))], q[0], q[2])
    # The hill and the country: thick in some places, open in others.
    rng2 = np.random.default_rng(77)
    step = 8.5
    X, Z = np.meshgrid(np.arange(coast.x0 + 20, coast.X.max() - 20, step), np.arange(coast.z0 + 20, coast.Z.max() - 20, step))
    x, z = (X + rng2.uniform(-3.8, 3.8, X.shape)).ravel(), (Z + rng2.uniform(-3.8, 3.8, X.shape)).ravel()
    px, py = rd.pixel(x, z)
    gap, dry = np.minimum(coast.road_gap(x, z), track.gap_of(np.stack([x, z], 1))), coast.dry(x, z)      # (no tree up through a bridge)
    wild = coast.wild(px, py)
    thick = noise(np.stack([x, 0 * x, z], -1), 70, 31) + .45 * noise(np.stack([x, 0 * x, z], -1), 24, 32)
    near = np.exp(-np.maximum(gap - 30, 0) / 95)
    chance = np.clip(.40 + .55 * thick, .04, .95) * near
    y = coast.ground(x, z)
    dx, dz = coast.ground(x + 4, z) - coast.ground(x - 4, z), coast.ground(x, z + 4) - coast.ground(x, z - 4)
    steep = np.hypot(dx, dz) / 8
    ok = (wild > .7) & (gap > 2.2) & (gap < 330) & (dry > 5) & (steep < 1.0) & (rng2.random(x.shape) < chance)
    mix = noise(np.stack([x, 0 * x, z], -1), 150, 33)
    for i in np.nonzero(ok)[0]:
        if not ras.free([(x[i] - 1, z[i] - 1), (x[i] + 1, z[i] - 1), (x[i] + 1, z[i] + 1), (x[i] - 1, z[i] + 1)]):
            continue
        r = rng2.random()
        if r < .16:
            kind = "young"
        elif r < .55 + .38 * mix[i]:
            kind = "pine" if rng2.random() < .55 else "aleppo"
        else:
            kind = "oak" if rng2.random() < .45 else "oak_wide"
        put(kind, x[i], z[i], y[i], 900 if gap[i] < 60 else 700, 4.0)
    # Bushes by the rails.
    for s in range(0, rd.n, 2):
        for k, sg in ((0, -1), (1, 1)):
            if land.kind[k][s] == HILL and rng2.random() < .4 and not details.shortcut(track, k, s):
                p = land.nodes[k][s][1] + sg * rd.flat[s] * rng2.uniform(1.8, 7)
                if free(p[0], p[2], .6):
                    put("fan", p[0], p[2], far=330, room=1.5)
    say("[CITY] trees: " + ", ".join(f"{n} {k}" for k, n in many.items()))


# ---------------------------------------------------------------------------
# The port
# ---------------------------------------------------------------------------
def container(b, c, x, z, row, y):
    """12.2 by 2.44 by 2.6 m, along x."""
    c = up3(c, y) if len(c) == 2 else np.asarray(c, float) + UP * y
    L, W, H = 6.1, 1.22, 2.6
    e = .004
    v0, v1 = (row + 1) / 8 - e, row / 8 + e
    P = lambda i, j, h: c + x * i * L + z * j * W + UP * h
    for (a, q), n, (u0, u1) in ((((-1, -1), (1, -1)), -z, (.002, .748)), (((1, 1), (-1, 1)), z, (.002, .748)), (((1, -1), (1, 1)), x, (.752, .998)), (((-1, 1), (-1, -1)), -x, (.752, .998))):
        b.quad([P(*a, 0), P(*q, 0), P(*q, H), P(*a, H)], ((u0, v0), (u1, v0), (u1, v1), (u0, v1)), lit(n))
    b.quad([P(-1, -1, H), P(1, -1, H), P(1, 1, H), P(-1, 1, H)], ((.01, v0), (.12, v0), (.12, v0 - .02), (.01, v0 - .02)), 1.0)


def stack(track, at, u, long, deep, rng, high=4, ground=None):
    """A block of containers: `long` of them end to end, `deep` side by side."""
    x = np.array([u[0], 0, u[1]])
    z = np.array([-u[1], 0, u[0]])
    y = float(track.coast.ground(*at)[0]) + .02 if ground is None else ground
    for i in range(long):
        for j in range(deep):
            c = np.array([at[0], 0, at[1]]) + x * (i - (long - 1) / 2) * 12.6 + z * (j - (deep - 1) / 2) * 2.62
            for h in range(int(rng.integers(max(1, high - 2), high + 1))):
                container(track.bins["containers"], c + x * rng.uniform(-.12, .12), x, z, int(rng.integers(8)), y + h * 2.6)


def crane(parts, u):
    """A yellow shipyard tower/luffing crane matching the reference photo: u points toward the water. Round the world's middle; its
    parts, each a Paint or a Bin of lights: foot, turret, jib, cables, hook, turret_lit, jib_lit (cranes)."""
    at, y = np.zeros(2), 0.0
    p = parts["foot"]
    x, z = np.array([u[0], 0, u[1]]), np.array([-u[1], 0, u[0]])
    o = up3(at, y)
    P = lambda a, h, c: o + x * a + UP * h + z * c
    ylw, stl, drk, blk, crm, gls, stn = "yellow", "steel", "dark", "black", "cream", "glass", "stone"

    # -- 1. Portal rail gantry base (h = 0..7.2 m, footprint ±5.0 m) --
    for a in (-5.0, 5.0):
        for c in (-5.0, 5.0):
            p.box(P(a, 0.0, c), x, z, (1.1, 0.65), blk, 0.0, 0.95, drk)
            # Heavy sloped portal leg inward to upper collar
            p.beam(P(a, 1.5, c), P(a * 0.44, 6.8, c * 0.44), 0.82, ylw)
            # Compact corner maintenance handrail posts & bar
            sa, sc = (1 if a > 0 else -1), (1 if c > 0 else -1)
            p.beam(P(a + sa * 0.35, 1.9, c + sc * 0.35), P(a + sa * 0.35, 3.25, c + sc * 0.35), 0.09, drk)
            p.beam(P(a - sa * 1.15, 1.9, c + sc * 0.35), P(a - sa * 1.15, 3.25, c + sc * 0.35), 0.09, drk)
            p.beam(P(a + sa * 0.35, 3.25, c + sc * 0.35), P(a - sa * 1.15, 3.25, c + sc * 0.35), 0.09, drk)

    # Lower perimeter truss frame (steel bottom chord, yellow top chord, Warren diagonals)
    for c in (-5.0, 5.0):
        p.beam(P(-5.0, 1.1, c), P(5.0, 1.1, c), 0.36, stl)
        p.beam(P(-5.0, 2.25, c), P(5.0, 2.25, c), 0.38, ylw)
        for k in range(4):
            a0, a1 = -5.0 + k * 2.5, -5.0 + (k + 1) * 2.5
            h0, h1 = (1.1, 2.25) if k % 2 == 0 else (2.25, 1.1)
            p.beam(P(a0, h0, c), P(a1, h1, c), 0.18, stl)
    for a in (-5.0, 5.0):
        p.beam(P(a, 1.1, -5.0), P(a, 1.1, 5.0), 0.36, stl)
        p.beam(P(a, 2.25, -5.0), P(a, 2.25, 5.0), 0.38, ylw)
        for k in range(4):
            c0, c1 = -5.0 + k * 2.5, -5.0 + (k + 1) * 2.5
            h0, h1 = (1.1, 2.25) if k % 2 == 0 else (2.25, 1.1)
            p.beam(P(a, h0, c0), P(a, h1, c1), 0.18, stl)

    # Central base machinery core & upper portal collar
    p.box(P(0, 0, 0), x, z, (2.15, 2.15), drk, 1.1, 4.6, stl)
    p.box(P(0, 0, 0), x, z, (1.65, 1.65), stl, 4.6, 5.5, ylw)
    for s in (-2.3, 2.3):
        p.beam(P(-2.3, 6.9, s), P(2.3, 6.9, s), 0.65, ylw)
        p.beam(P(s, 6.9, -2.3), P(s, 6.9, 2.3), 0.65, ylw)

    # -- 2. Slender 4-post lattice tower mast (h = 7.2..30.0 m, ±1.9 m) --
    tw = 1.9
    h_bot, h_top, bays = 7.2, 30.0, 5
    bh = (h_top - h_bot) / bays
    for sa in (-tw, tw):
        for sc in (-tw, tw):
            p.beam(P(sa, h_bot - 0.3, sc), P(sa, h_top, sc), 0.34, ylw)
    for i in range(bays):
        y0, y1 = h_bot + i * bh, h_bot + (i + 1) * bh
        for s in (-tw, tw):
            if i > 0:
                p.beam(P(-tw, y0, s), P(tw, y0, s), 0.22, ylw)
                p.beam(P(s, y0, -tw), P(s, y0, tw), 0.22, ylw)
            # Crisp 3D X-bracing on all 4 faces
            p.beam(P(-tw, y0, s), P(tw, y1, s), 0.14, ylw)
            p.beam(P(tw, y0, s), P(-tw, y1, s), 0.14, ylw)
            p.beam(P(s, y0, -tw), P(s, y1, tw), 0.14, ylw)
            p.beam(P(s, y0, tw), P(s, y1, -tw), 0.14, ylw)
    # Slim internal ladder spine
    p.beam(P(0, h_bot, 0), P(0, h_top, 0), 0.18, stl)

    p = parts["turret"]
    # -- 3. Slewing platform, guardrails & turret (h = 29.8..36.6 m) --
    p.box(P(0, 0, 0), x, z, (3.4, 3.2), stl, 29.8, 30.55, drk)
    for sa in (-1, 1):
        for sc in (-1, 1):
            p.beam(P(sa * tw, 27.9, sc * tw), P(sa * 3.1, 29.9, sc * 2.95), 0.20, drk)
    # Perimeter platform guardrails
    for sc in (-3.15, 3.15):
        p.beam(P(-3.35, 31.85, sc), P(3.35, 31.85, sc), 0.08, drk)
        p.beam(P(-3.35, 30.55, sc), P(-3.35, 31.85, sc), 0.08, drk)
        p.beam(P(3.35, 30.55, sc), P(3.35, 31.85, sc), 0.08, drk)
    for sa in (-3.35, 3.35):
        p.beam(P(sa, 31.85, -3.15), P(sa, 31.85, 3.15), 0.08, drk)
    # Slewing ring & cylindrical turret + central core
    p.turned(P(0, 0, 0), ((2.05, 30.55), (2.05, 31.35)), drk, sides=10)
    p.turned(P(0, 0, 0), ((1.82, 31.35), (1.82, 35.8)), ylw, sides=10)
    p.box(P(-0.2, 0, 0), x, z, (1.65, 1.65), ylw, 35.4, 36.5, stl)

    # -- 4. Protruding off-white sloped-front operator cabin --
    c0, c1 = -0.35, 2.95
    a0, a_bot, a_top = 1.45, 4.65, 5.45
    h0, h1 = 31.7, 36.1
    # Back, front (sloped forward), sides, top, bottom
    p.quad([P(a0, h0, c1), P(a0, h0, c0), P(a0, h1, c0), P(a0, h1, c1)], crm, n=-x)
    p.quad([P(a_bot, h0, c0), P(a_bot, h0, c1), P(a_t := a_top, h1, c1), P(a_t, h1, c0)], crm, n=unit(x - UP * 0.18))
    p.quad([P(a0, h0, c0), P(a_bot, h0, c0), P(a_t, h1, c0), P(a0, h1, c0)], crm, n=-z)
    p.quad([P(a_bot, h0, c1), P(a0, h0, c1), P(a0, h1, c1), P(a_t, h1, c1)], crm, n=z)
    p.quad([P(a0, h1, c0), P(a_t, h1, c0), P(a_t, h1, c1), P(a0, h1, c1)], stl, n=UP)
    p.quad([P(a0, h0, c1), P(a_bot, h0, c1), P(a_bot, h0, c0), P(a0, h0, c0)], drk, n=-UP)
    # Inset panoramic sloped front windshield + center mullion
    e_f = 0.06
    wt0, wt1 = 0.28, 0.88
    wa_b = a_bot + (a_top - a_bot) * wt0 + e_f
    wa_t = a_bot + (a_top - a_bot) * wt1 + e_f
    wh_b = h0 + (h1 - h0) * wt0
    wh_t = h0 + (h1 - h0) * wt1
    p.quad([P(wa_b, wh_b, c0 + 0.22), P(wa_b, wh_b, c1 - 0.22), P(wa_t, wh_t, c1 - 0.22), P(wa_t, wh_t, c0 + 0.22)], gls, n=unit(x - UP * 0.18))
    p.beam(P(wa_b + 0.03, wh_b, (c0 + c1) * 0.5), P(wa_t + 0.03, wh_t, (c0 + c1) * 0.5), 0.12, blk)
    # Side panoramic glass windows
    p.quad([P(a0 + 0.85, h0 + 1.25, c1 + 0.05), P(a0 + 2.95, h0 + 1.25, c1 + 0.05), P(a0 + 3.45, h1 - 0.55, c1 + 0.05), P(a0 + 0.85, h1 - 0.55, c1 + 0.05)], gls, n=z)
    p.quad([P(a0 + 2.95, h0 + 1.25, c0 - 0.05), P(a0 + 0.85, h0 + 1.25, c0 - 0.05), P(a0 + 0.85, h1 - 0.55, c0 - 0.05), P(a0 + 3.45, h1 - 0.55, c0 - 0.05)], gls, n=-z)
    # Cab roof beacon housing & support bracket underneath
    p.beam(P(0.9, 30.5, 1.3), P(2.8, 31.7, 1.3), 0.45, drk)

    # -- 5. Tapered lattice apex / cathead (h = 36.2..49.8 m) --
    a_b, a_t, ah0, ah1, abays = 1.55, 0.55, 36.2, 49.5, 3
    ah_step = (ah1 - ah0) / abays
    def apex_pt(sa, sc, t):
        w = a_b + (a_t - a_b) * t
        return P(sa * w, ah0 + (ah1 - ah0) * t, sc * w)
    for sa in (-1, 1):
        for sc in (-1, 1):
            p.beam(apex_pt(sa, sc, 0.0), apex_pt(sa, sc, 1.0), 0.28, ylw)
    for i in range(abays):
        t0, t1 = i / abays, (i + 1) / abays
        if i > 0:
            for s in (-1, 1):
                p.beam(apex_pt(-1, s, t0), apex_pt(1, s, t0), 0.18, ylw)
                p.beam(apex_pt(s, -1, t0), apex_pt(s, 1, t0), 0.18, ylw)
        d0, d1 = (t0, t1) if i % 2 == 0 else (t1, t0)
        p.beam(apex_pt(-1, -1, d0), apex_pt(1, -1, d1), 0.14, ylw)
        p.beam(apex_pt(1, 1, d0), apex_pt(-1, 1, d1), 0.14, ylw)
        p.beam(apex_pt(1, -1, d0), apex_pt(1, 1, d1), 0.14, ylw)
        p.beam(apex_pt(-1, 1, d0), apex_pt(-1, -1, d1), 0.14, ylw)
    # Cathead top service platform & sheave cap
    p.box(P(0, 0, 0), x, z, (1.15, 1.15), stl, 49.35, 49.65, drk)
    p.box(P(0, 0, 0), x, z, (0.68, 0.72), ylw, 49.65, 50.35, drk)

    p = parts["jib"]
    # -- 6. Upward-angled 3-chord triangular lattice jib (a = 1.6..43.0 m, h = 35.4..49.6 m) --
    ja0, ja1, jh0, jh1, jbays = 1.6, 43.0, 35.4, 49.4, 7
    def jib_bot(t, side):
        w = 1.35 + (0.85 - 1.35) * t
        return P(ja0 + (ja1 - ja0) * t, jh0 + (jh1 - jh0) * t, side * w)
    def jib_top(t):
        d = 2.6 + (1.75 - 2.6) * t
        return P(ja0 + (ja1 - ja0) * t, jh0 + (jh1 - jh0) * t + d, 0.0)
    # 3 main chords
    p.beam(jib_bot(0, -1), jib_bot(1, -1), 0.30, ylw)
    p.beam(jib_bot(0, 1), jib_bot(1, 1), 0.30, ylw)
    p.beam(jib_top(0), jib_top(1), 0.28, ylw)
    # 7 truss bays with cross-ties and alternating Warren diagonals
    for i in range(jbays + 1):
        t = i / jbays
        p.beam(jib_bot(t, -1), jib_bot(t, 1), 0.16, ylw)
    for i in range(jbays):
        t0, t1 = i / jbays, (i + 1) / jbays
        for side in (-1, 1):
            if i % 2 == 0:
                p.beam(jib_bot(t0, side), jib_top(t1), 0.15, ylw)
            else:
                p.beam(jib_top(t0), jib_bot(t1, side), 0.15, ylw)
    # Jib tip sheave head nose
    p.box(P(43.55, 49.25, 0), x, z, (0.95, 0.92), ylw, 0.0, 1.8, stl)
    p.box(P(44.2, 49.55, 0), x, z, (0.42, 0.55), drk, 0.0, 0.95, blk)

    p = parts["turret"]
    # -- 7. Counter-jib & concrete counterweight blocks (a = -1.6..-20.5 m) --
    for sc in (-1.15, 1.15):
        p.beam(P(-1.4, 35.4, sc), P(-20.4, 33.1, sc), 0.52, ylw, 1.10)
    p.box(P(-10.8, 34.4, 0), x, z, (9.4, 1.25), stl, 0.0, 0.22, drk)
    for ra in (-4.8, -9.8, -14.8):
        rh = 35.4 + (33.1 - 35.4) * ((-ra - 1.4) / 19.0)
        p.beam(P(ra, rh, -1.2), P(ra, rh, 1.2), 0.28, stl)
    # Slim counter-jib rear guardrails
    for sc in (-1.28, 1.28):
        p.beam(P(-2.2, 36.6, sc), P(-19.8, 34.4, sc), 0.08, drk)
        for ra in (-6.5, -13.0, -19.8):
            rh = 35.4 + (33.1 - 35.4) * ((-ra - 1.4) / 19.0)
            p.beam(P(ra, rh + 0.5, sc), P(ra, rh + 1.4, sc), 0.08, drk)
    # Winch machinery house near counter-jib root
    p.box(P(-4.9, 35.1, 0), x, z, (1.85, 1.35), ylw, 0.0, 2.0, stl)
    p.box(P(-4.9, 35.5, 0), x, z, (1.92, 1.1), stl, 0.0, 0.9, drk)
    # Hanging ballast counterweight blocks
    p.box(P(-18.1, 30.1, 0), x, z, (2.25, 1.45), stn, 0.0, 3.05, crm)
    p.box(P(-18.1, 33.15, 0), x, z, (1.85, 1.32), crm, 0.0, 1.35, ylw)

    p = parts["cables"]
    # -- 8. Guy cables, hoist cables & hook block --
    for sc in (-1, 1):
        # Forward luffing bridle cable with mid-span sheave/tension block
        p.beam(P(0.45, 50.0, sc * 0.52), P(43.2, 50.85, sc * 0.72), 0.11, blk)
        p.box(P(25.2, 50.2, sc * 0.62), x, z, (0.55, 0.28), drk, 0.0, 0.55, blk)
        # Rear tie-back stay cable
        parts["turret"].beam(P(-0.45, 50.0, sc * 0.52), P(-19.8, 33.9, sc * 1.08), 0.11, blk)

    # Deterministic slight hook height variation across the 4 quay cranes
    p = parts["hook"]
    hook_y = 18.5 + (abs(int(round(at[0] * 7 + at[1] * 13))) % 4) * 2.1
    for sc in (-0.30, 0.30):
        p.beam(P(44.1, 49.5, sc), P(44.1, hook_y + 1.4, sc), 0.075, blk)
    # Weighted hook block + curved J-hook
    p.box(P(44.1, hook_y, 0), x, z, (0.52, 0.44), ylw, 0.0, 1.45, drk)
    hook_pts = [
        P(44.1, hook_y + 0.05, 0.0),
        P(44.1, hook_y - 0.55, 0.0),
        P(44.55, hook_y - 1.10, 0.0),
        P(44.20, hook_y - 1.55, 0.0),
        P(43.65, hook_y - 1.38, 0.0),
        P(43.55, hook_y - 0.95, 0.0),
    ]
    p.tube(hook_pts, [0.16, 0.16, 0.15, 0.13, 0.11, 0.07], drk, sides=5)

    # -- 9. Night aviation beacons & work floodlights --
    for part, a, h, r, tone, strong in (("turret", 0.0, 50.9, 1.9, (255, 40, 30), 1.0), ("jib", 44.1, 51.3, 1.9, (255, 40, 30), 1.0), ("turret", -20.4, 34.4, 1.9, (255, 40, 30), 1.0),
                                        ("turret", 4.0, 31.3, 1.6, (255, 244, 224), .9), ("jib", 22.0, 42.1, 1.6, (255, 244, 224), .9), ("jib", 42.5, 48.6, 1.6, (255, 244, 224), .9)):
        spark(parts[part + "_lit"], P(a, h, 0), r, tone, strong)


def cranes(track, folder, lines, places):
    """The quay's cranes, all from the same parts; over their feet they turn and lift (details.CRANE_TURNS), each from another
    moment of it.  places: (x, z), its way (degrees), height."""
    details.crane_clip(folder)
    rng = np.random.default_rng(track.spec["seed"] + 71)
    way = lambda a: np.array([math.cos(math.radians(a)), math.sin(math.radians(a))])
    for a in sorted({a for _, a, _ in places}):               # (the light on them is by how they stand)
        parts = {n: Paint(Bin("palette.png", 1e5)) for n in ("foot", "turret", "jib", "cables", "hook")}
        parts |= {n + "_lit": Bin("lights.png", 1e5, 2) for n in ("turret", "jib")}
        u = way(a)
        crane(parts, u)
        for n, part in parts.items():
            b = part.b if isinstance(part, Paint) else part
            v, t = [], []
            for more, tris in b.parts.values():
                t += [tuple(i + len(v) for i in q) for q in tris]
                v += more
            v = np.array(v)
            v[:, 0], v[:, 2] = v[:, 0] * u[0] + v[:, 2] * u[1], v[:, 2] * u[0] - v[:, 0] * u[1]      # its own places: x out along the jib
            write_model(folder / f"crane_{n}_{int(a)}.nfm", v, t, (b.picture,), land=b.land)
    starts = (np.arange(len(places)) + rng.uniform(.1, .9, len(places))) / len(places)
    for (at, a, y), start in zip(places, rng.permutation(starts)):
        for n, clip in (("foot", None), ("turret", "turret"), ("jib", "jib"), ("cables", "cables"), ("hook", "hook"), ("turret_lit", "turret"), ("jib_lit", "jib")):
            kind, far = ("glow", "2200 .5") if n.endswith("_lit") else ("object", "2600 .62")
            moves = f" {folder.name}/crane_{clip} {start:.3f}" if clip else ""
            lines.append(f"{kind} {folder.name}/crane_{n}_{int(a)} {at[0]:.2f} {y:.2f} {at[1]:.2f} {a:g} 1 {far}{moves}")


def hull(p, o, x, z, half, wide, top, stations, tones, low=-.4):
    """A ship's body: stations (along -1 stern to 1 bow, its share of the width at the deck, at the water, the deck's rise)."""
    rows = []
    for a, wd, ww, rise in stations:
        flare = max(0.0, a - .7) * half * .16
        rows.append((o + x * (a * half + flare) + UP * (top + rise), o + x * a * half + UP * .9, o + x * a * half + UP * low, wd * wide / 2, ww * wide / 2))
    for r0, r1 in zip(rows, rows[1:]):
        for sg in (-1, 1):
            d0, m0, l0, w0, v0 = r0
            d1, m1, l1, w1, v1 = r1
            A, C = d0 + z * sg * w0, d1 + z * sg * w1
            a, c = m0 + z * sg * v0, m1 + z * sg * v1
            p.quad([a, c, C, A], tones[0], n=unit(z * sg + x * (w0 - w1) / max(1e-3, half * .2) * .4))
            p.quad([l0 + z * sg * v0, l1 + z * sg * v1, c, a], tones[1], n=z * sg)
            p.quad([A, C, C + UP * .9, A + UP * .9], tones[0], n=z * sg)
        p.quad([r0[0] - z * r0[3], r1[0] - z * r1[3], r1[0] + z * r1[3], r0[0] + z * r0[3]], tones[2], n=UP)
    d, m, l, w, v = rows[0]                                     # the stern
    p.quad([m - z * v, m + z * v, d + z * w, d - z * w], tones[0], n=-x)
    p.quad([l - z * v, l + z * v, m + z * v, m - z * v], tones[1], n=-x)


STATIONS = ((-1, .88, .66, .4), (-.86, .98, .88, 0), (-.6, 1, 1, 0), (.5, 1, 1, 0), (.7, .92, .80, .2), (.85, .64, .46, .9), (.95, .30, .16, 1.5), (1, .05, .02, 1.9))


def container_ship(track, at, u, tone, rng, long=150.0):
    p, glow = track.bins["paint"], track.bins["lights"]
    x, z, o = np.array([u[0], 0, u[1]]), np.array([-u[1], 0, u[0]]), up3(at, 0.0)
    wide, top = long * .16, 9.0
    hull(p, o, x, z, long / 2, wide, top, STATIONS, (tone, "rust", "deck"))
    across = int((wide - 1.5) // 2.55)
    for a in np.arange(-long * .24, long * .36, 13.0):
        room = across if a < long * .26 else across - 3
        base_h = int(rng.integers(2, 5))
        for j in range(room):
            for h in range(max(1, base_h - int(rng.integers(0, 2)))):
                container(track.bins["containers"], o + x * a + z * (j - (room - 1) / 2) * 2.55, x, z, int(rng.integers(8)), top + .5 + h * 2.6)
    b = o - x * long * .36                                     # the bridge, aft
    p.box(b, x, z, (6.0, wide * .44), "white", top, top + 14)
    p.box(b, x, z, (4.6, wide * .52), "white", top + 14, top + 17)
    p.box(b + x * .1, x, z, (4.7, wide * .523), "glass", top + 14.8, top + 16.1)
    for h in range(1, 5):
        p.box(b, x, z, (6.04, wide * .38), "glass", top + h * 2.8, top + h * 2.8 + 1.0, "white")
    p.box(b - x * 9.5, x, z, (2.2, 2.6), tone, top, top + 18, "black")
    p.tube([b + UP * (top + 17), b + UP * (top + 25)], [.25, .10], "white", 6)
    for h in (4.0, 9.5, 16):
        for j in (-.36, 0, .36):
            spark(glow, b + x * 6.4 + z * wide * j + UP * (top + h), 1.7, (255, 206, 140), .8)
    spark(glow, b + UP * (top + 25), 1.6, (255, 40, 30), 1.0)
    spark(glow, o + x * long * .47 + UP * (top + 5), 1.6, (255, 244, 224), .9)


def boat(track, at, u, kind, rng):
    """A fishing boat, a motor yacht or a sailing boat."""
    p, glow = track.bins["dark_paint"], track.bins["lights"]
    x, z, o = np.array([u[0], 0, u[1]]), np.array([-u[1], 0, u[0]]), up3(at, 0.0)
    if kind == "fishing":
        tone = ("blue", "green", "red", "teal")[int(rng.integers(4))]
        hull(p, o, x, z, 6.6, 4.2, 1.5, STATIONS, (tone, "red" if tone != "red" else "navy", "wood"))
        p.box(o - x * 1.6 + UP * 1.5, x, z, (1.6, 1.15), "white", 0, 2.4)
        p.box(o - x * 1.6 + UP * 1.5, x, z, (1.64, 1.19), "glass", 1.4, 2.0, "white")
        p.box(o - x * 1.6 + UP * 1.5, x, z, (1.95, 1.4), "white", 2.4, 2.52)
        p.tube([o + x * 1.6 + UP * 1.5, o + x * 1.6 + UP * 7.6], [.10, .05], "wood", 6)
        p.beam(o + x * 1.6 + UP * 3.2, o - x * 4.8 + UP * 6.0, .10, "wood")
        for e in (6.4, -6.2):
            p.beam(o + x * 1.6 + UP * 7.4, o + x * e + UP * 2.6, .03, "black")
        for j in range(4):
            p.box(o - x * (4.4 + .5 * (j % 2)) + z * (-.9 + .6 * j) + UP * 1.5, x, z, (.3, .24), ("orange", "yellow", "blue")[j % 3], 0, .35)
        spark(glow, o + x * 1.6 + UP * 7.6, .9, (255, 244, 224), 1.0)
    elif kind == "yacht":
        k = rng.uniform(.9, 1.4)
        hull(p, o, x, z, 8.5 * k, 4.8 * k, 2.0 * k, STATIONS, ("white", "navy", "cream"))
        p.box(o - x * 1.4 * k, x, z, (4.2 * k, 1.75 * k), "white", 2.0 * k, 3.7 * k)
        p.box(o - x * 1.3 * k, x, z, (4.25 * k, 1.78 * k), "black", 2.7 * k, 3.35 * k, "white")
        p.box(o - x * 2.0 * k, x, z, (2.4 * k, 1.4 * k), "white", 3.7 * k, 4.9 * k)
        p.box(o - x * 1.9 * k, x, z, (2.44 * k, 1.43 * k), "glass", 4.1 * k, 4.65 * k, "white")
        p.tube([o - x * 2.8 * k + UP * 4.9 * k, o - x * 3.3 * k + UP * 7.2 * k], [.09, .05], "white", 6)
        spark(glow, o - x * 1.4 * k + z * 2.2 * k + UP * 3.0 * k, 2.0, (40, 226, 255), .7)
        spark(glow, o - x * 1.4 * k - z * 2.2 * k + UP * 3.0 * k, 2.0, (255, 206, 140), .8)
    else:
        hull(p, o, x, z, 5.6, 3.2, 1.2, STATIONS, ("white" if rng.random() < .6 else "navy", "red", "wood"))
        p.box(o - x * .4, x, z, (1.9, .85), "white", 1.2, 1.75)
        p.tube([o + x * .8 + UP * 1.2, o + x * .8 + UP * 14], [.08, .05], "steel", 6)
        p.tube([o + x * .7 + UP * 2.4, o - x * 3.9 + UP * 2.5], [.16, .13], ("blue", "cream", "teal")[int(rng.integers(3))], 8)
        for e in (5.5, -5.2):
            p.beam(o + x * .8 + UP * 13.8, o + x * e + UP * 1.6, .025, "black")


def port(track, folder, lines, say):
    rd, coast, ras = track.road, track.coast, track.raster
    rng = np.random.default_rng(track.spec["seed"] + 21)
    B = track.bins
    where = track.spec["port"]
    way = lambda a: np.array([math.cos(math.radians(a)), math.sin(math.radians(a))])
    for x, y, a, tone, long in where["ships"]:
        container_ship(track, np.array(rd.place((x, y))), way(a), tone, rng, long)
    stand = []
    for x, y, a in where["cranes"]:
        at = np.array(rd.place((x, y)))
        stand.append((at, a, float(coast.ground(*at)[0]) + .02))
    cranes(track, folder, lines, stand)
    n = 0
    for x, y, a, long, deep, high in where["stacks"]:
        at = np.array(rd.place((x, y)))
        u = way(a)
        w = np.array([-u[1], u[0]])
        ring = [at - u * long * 6.3 - w * deep * 1.31, at + u * long * 6.3 - w * deep * 1.31, at + u * long * 6.3 + w * deep * 1.31, at - u * long * 6.3 + w * deep * 1.31]
        q = np.array(ring + [at])
        if (coast.dry(q[:, 0], q[:, 1]) < 1).any() or (track.gap_of(q) < .8).any() or not ras.free(ring):
            continue
        ras.take(ring)
        stack(track, at, u, long, deep, rng, high)
        n += 1
    # Boats lie side by side, their bows to the quay: rows of them.
    m = 0
    for x0, y0, x1, y1, count, a, kinds in where["boats"]:
        for t in np.linspace(0, 1, count):
            if rng.random() < .12:
                continue
            at = np.array(rd.place((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))) + rng.uniform(-.5, .5, 2)
            way_of = getattr(track, "yacht_line", None)        # (none in the yacht's way)
            if coast.dry(*at)[0] > -4 or track.gap_of(at)[0] < 9 or way_of is not None and way_of.distance(extras.Point(*at)) < 15:
                continue
            boat(track, at, way(a + rng.uniform(-4, 4)), kinds[int(rng.integers(len(kinds)))], rng)
            m += 1
    say(f"[CITY] {len(where['ships'])} ships, {len(where['cranes'])} cranes, {n} stacks of containers, {m} boats")


def quays(track, folder, lines, say):
    """The quay's wall along the shore, or the cliff's foot; its edge stones and its bollards."""
    coast, rd = track.coast, track.road
    p = track.bins["dark_paint"]
    parts = {}
    trenches = [np.array(r) for r in coast.trenches()]
    rng = np.random.default_rng(3)
    ch = []
    for a, b, kind in coast.walls:
        d = b - a
        long = math.hypot(d[0], d[2])
        if long < .02:
            continue
        n = np.array([d[2], 0, -d[0]]) / long
        mid = (a + b) / 2
        if coast.dry(mid[0] + n[0] * 3, mid[2] + n[2] * 3)[0] > coast.dry(mid[0] - n[0] * 3, mid[2] - n[2] * 3)[0]:
            n = -n
        foot, mouth = 0.0, False
        for g, ring in zip(rd.gaps, trenches):
            if inside(np.array([mid[0]]), np.array([mid[2]]), [tuple(q) for q in ring])[0] > -9:
                foot, kind = rd.pos[g[0], 1] - g[2]["deep"], "city"
        for ring, low in rd.holes:
            if inside(np.array([mid[0]]), np.array([mid[2]]), ring)[0] > -1.5:
                mouth = mouth or port_city_sewer.at_mouth(rd, a, b)
                foot, kind = low(mid), "city"
        if mouth:                                              # the way in: its own wall is over it
            continue
        parts.setdefault((kind, int(mid[0] // 200), int(mid[2] // 200)), []).append((a, b, n, foot))
        if kind == "city" and mid[1] < 12:
            r = np.array([n[0], 0, n[2]])
            q = [a - r * .55, b - r * .55, b + r * .08, a + r * .08]
            p.quad([v + UP * .16 for v in q], "stone", n=UP)
            p.quad([a + r * .08 - UP * .3, b + r * .08 - UP * .3, b + r * .08 + UP * .16, a + r * .08 + UP * .16], "stone", n=r)
            p.quad([a - r * .55, b - r * .55, b - r * .55 + UP * .16, a - r * .55 + UP * .16], "stone", n=-r)
            if long > 3 and track.gap_of(mid[[0, 2]])[0] < 40 and rng.random() < .42:
                p.turned(mid - r * 1.1, ((.36, 0), (.36, .08), (.24, .14), (.21, .42), (.40, .52), (.42, .66), (.30, .74), (0, .76)), "black", 14)
    for (kind, *_), some in parts.items():
        v, t = [], []
        for a, b, n, foot in some:
            m = max(1, int(math.ceil((max(a[1], b[1]) - foot) / 12)))
            for i in range(m):
                k = len(v)
                for q, f in ((a, i / m), (b, i / m), (b, (i + 1) / m), (a, (i + 1) / m)):
                    y = foot + (q[1] - foot) * f
                    v.append((q[0], y, q[2], n[0], n[2], lit(n) * (.62 if y < foot + .5 else .92)))
                t += [(k, k + 1, k + 2), (k, k + 2, k + 3)]
        v = np.array(v)
        at = np.round((v[:, :3].min(0) + v[:, :3].max(0)) / 24) * 12.0
        v[:, :3] -= at
        name = f"wall_{len(ch)}"
        write_model(folder / f"{name}.nfm", v, t, ("quay_wall.png" if kind == "city" else "rock_hill.png", "concrete.png"), land=1)
        lines.append(f"object {folder.name}/{name} {at[0]:.1f} {at[1]:.1f} {at[2]:.1f} 0 1 2600 .6")
        ch.append(name)
    say(f"[CITY] {len(ch)} models of quay and cliff")


def signals(track, say):
    """Traffic lights at the crossings."""
    rd, land, B = track.road, track.land, track.bins
    p, glow = B["dark_paint"], B["lights"]
    n = 0
    for z in sorted(track.zebras):
        s = 2 * z + 2
        if rd.off[s] > 0 or land.kind[1][s] in (SHED, YARD, QUAY, HILL, DECK):
            continue
        r, f = rd.flat[s], unit(rd.fwd[s] * [1, 0, 1])
        g = land.nodes[1][s][1] + r * .4
        if rd.lanes.on(g[0] + r[0], g[2] + r[2], 1.0):
            continue
        top = g + UP * 6.3
        tip = top - r * (rd.W[1][s] + 5.0) + UP * .25
        p.turned(g, ((.2, 0), (.2, .3), (.11, .4)), "dark", 10)
        p.tube([g, g + UP * 5.6, top - r * .5 + UP * .02, tip], [.11, .09, .08, .05], "dark", 8)
        tone = ((255, 40, 30), (255, 168, 36), (70, 255, 130))[n % 3]
        for q in (tip + r * .3, tip + r * 3.4):
            p.box(q - UP * 1.05, r, f, (.2, .14), "black", 0, 1.1)
            for i, name in enumerate(("red", "orange", "green")):
                c = q - UP * (.17 + .34 * i) - f * .15
                on_ = i == n % 3
                p.turned(c - UP * .11, ((0, 0), (.11, .06), (.11, .16), (0, .22)), name, 8)
                if on_:
                    spark(glow, c, .55, tone, 1.0)
        n += 1
    say(f"[CITY] {n} traffic lights")


# ---------------------------------------------------------------------------
# The bridges
# ---------------------------------------------------------------------------
def deck_edges(track, s):
    """The first road's two edges with what it carries: left, right."""
    rd, land = track.road, track.land
    out = []
    for k, sg in ((0, -1), (1, 1)):
        if rd.off[s] > 0 and rd.split_side[s] == k:
            out.append(rd.pos[s] + rd.right[s] * sg * (rd.across(s)[1] + .12))
        else:
            out.append(land.nodes[k][s][1].copy())
    return out


def deck(track, a, z, deep, tone="stone"):
    """The road's body from slice a to z: its sides and its underside."""
    p = details.dress(track, track.bins["paint"])
    rd = track.road
    for s in range(a, z):
        (l0, r0), (l1, r1) = deck_edges(track, s), deck_edges(track, s + 1)
        for q0, q1, sg in ((l0, l1, -1), (r0, r1, 1)):
            o = sg * rd.flat[s]
            p.quad([q0 + UP * .12 + o * .05, q1 + UP * .12 + o * .05, q1 - UP * deep * .45 + o * .05, q0 - UP * deep * .45 + o * .05], tone, n=o)
            p.quad([q0 - UP * deep * .45 + o * .05, q1 - UP * deep * .45 + o * .05, q1 - UP * deep - o * 2.2, q0 - UP * deep - o * 2.2], tone, shade=.5)
        p.quad([l0 - UP * deep + rd.flat[s] * 2.2, l1 - UP * deep + rd.flat[s] * 2.2, r1 - UP * deep - rd.flat[s] * 2.2, r0 - UP * deep - rd.flat[s] * 2.2], tone, shade=.42)


def pier(track, s, foot, deep, wide=2.0, tone="stone"):
    p, rd = details.dress(track, track.bins["paint"]), track.road
    l, r = deck_edges(track, s)
    x, f = unit((r - l) * [1, 0, 1]), unit(rd.fwd[s] * [1, 0, 1])
    half = np.linalg.norm(r - l) / 2
    c = (l + r) / 2
    top = min(l[1], r[1]) - deep
    if top - foot < .6:
        return
    p.box(c * [1, 0, 1], x, f, (half - 1.5, .8), tone, top - .9, top)
    for e in (-.52, .52):
        g = c * [1, 0, 1] + x * e * half
        p.turned(g, ((wide * .62, foot), (wide * .62, foot + .5), (wide * .5, foot + .6), (wide * .5, top - 1.6), (wide * .72, top - .85)), tone, 14)


def bridges(track, say):
    rd, coast, B = track.road, track.coast, track.bins
    p, dp, glow = details.dress(track, B["paint"]), details.dress(track, B["dark_paint"]), B["lights"]
    for name, a, z in rd.bridges:
        if name == "pier":
            details.pier_bridge(track, a, z)
        elif name == "harbour":
            deck(track, a, z, 1.5)
            for s in range(a + 2, z - 1, 5):
                c = rd.pos[s]
                foot = 0.0 if coast.dry(c[0], c[2])[0] < 0 else float(coast.ground(c[0], c[2])[0])
                pier(track, s, foot, 1.5, 1.7)
            for s in range(a, z + 1, 2):                       # a line of blue light under its edge
                for q, sg in zip(deck_edges(track, s), (-1, 1)):
                    spark(glow, q + sg * rd.flat[s] * .3 - UP * .5, .8, (40, 226, 255), .8)
        else:
            suspension(track, a, z)
    for b, m, side in rd.splits:                               # the overpass
        sp = rd.style[b]
        if "raise" not in sp:
            continue
        at0 = b * PER_BLOCK
        on_ = [s for s in range(at0, at0 + m * PER_BLOCK) if rd.raise_[s] > .05]
        a, z = on_[0], on_[-1]
        high = lambda s: float(rd.raise_[s])
        body = [s for s in range(a, z) if high(s) > 3.4]
        lo, hi = body[0], body[-1]
        deck(track, lo, hi + 1, 1.3)
        for s in range(lo + 3, hi - 1, 6):
            pier(track, s, rd.pos[s][1] - high(s) - .5, 1.3, 1.5)
        for s0, s1 in ((a, lo), (hi, z + 1)):                  # its ramps stand on walls
            for s in range(s0, s1):
                for q0, q1, sg in zip(deck_edges(track, s), deck_edges(track, s + 1), (-1, 1)):
                    o = sg * rd.flat[s] * .06
                    p.quad([q0 + o - UP * (high(s) + 1.6), q1 + o - UP * (high(s + 1) + 1.6), q1 + o + UP * .12, q0 + o + UP * .12], "stone", n=sg * rd.flat[s])
        for s, w in ((lo, -1), (hi, 1)):
            l, r = deck_edges(track, s)
            p.quad([l - UP * (high(s) + 1.6), r - UP * (high(s) + 1.6), r, l], "stone", shade=.6)
        sg = 1 if side else -1                                 # and a parapet on the second road's side
        for s in range(a, z):
            q0, q1 = (deck_edges(track, q)[side] - sg * rd.flat[q] * .16 for q in (s, s + 1))
            if rd.off[s] > 2 * rd.wall[s] + .4:
                dp.box((q0 + q1) / 2, unit(q1 - q0), rd.flat[s], (np.linalg.norm(q1 - q0) / 2 + .02, .14), "stone", -.3, .92, "white")
            if s % 3 == 0 and high(s) > 2:
                for q, e in zip(deck_edges(track, s), (-1, 1)):
                    spark(glow, q + e * rd.flat[s] * .3 - UP * .3, .9, (255, 58, 150), .8)
    say("[CITY] bridges: " + ", ".join(f"{n} {(z - a) * rd.step:.0f} m" for n, a, z in rd.bridges))


def suspension(track, a, z):
    """Two towers, two cables with their hangers, a truss under the deck."""
    rd, coast, B = track.road, track.coast, track.bins
    p, dp, glow = details.dress(track, B["paint"]), B["dark_paint"], B["lights"]
    red = "red"
    t0, t1 = a + round((z - a) * .19), z - round((z - a) * .19)
    high, sag = 46.0, 3.2                                      # the towers over the deck, the cable's lowest over it
    f = unit((rd.pos[z] - rd.pos[a]) * [1, 0, 1])
    x = unit(np.cross(UP, f))
    half = [float(np.abs((q - rd.pos[(t0 + t1) // 2]) @ x)) for q in deck_edges(track, (t0 + t1) // 2)]
    out = max(half) + 1.1
    # The truss: chords, posts, crosses.
    deep = 4.2
    for s in range(a, z):
        for sg, (q0, q1) in zip((-1, 1), zip(deck_edges(track, s), deck_edges(track, s + 1))):
            o = sg * x * .5
            u0, u1, d0, d1 = q0 + o - UP * .1, q1 + o - UP * .1, q0 + o - UP * deep, q1 + o - UP * deep
            p.beam(u0, u1, .55, red, .8)
            p.beam(d0, d1, .5, red)
            p.beam(u0, d0, .3, red)
            p.beam(u0 if s % 2 else d0, d1 if s % 2 else u1, .3, red)
            # The rail on it.
            for h in (.45, .80, 1.12):
                dp.beam(u0 + UP * (h + .1), u1 + UP * (h + .1), .07 if h < 1 else .12, red)
            for q in (u0, (u0 + u1) / 2):
                dp.beam(q, q + UP * 1.2, .09, red)
        (l0, r0), (l1, r1) = deck_edges(track, s), deck_edges(track, s + 1)
        p.quad([l0 - UP * .5 - x * .5, l1 - UP * .5 - x * .5, r1 - UP * .5 + x * .5, r0 - UP * .5 + x * .5], "dark", shade=.45)
        p.beam(l0 - UP * deep, r0 - UP * deep, .4, red)
        p.beam(l0 - UP * deep, r1 - UP * deep, .3, red)
    # The towers.
    tops = []
    for t in (t0, t1):
        c = rd.pos[t]
        dry = coast.dry(c[0], c[2])[0] > 0
        foot = float(coast.ground(c[0], c[2])[0]) - 3 if dry else 0.0
        y1 = c[1] + high
        for sg in (-1, 1):
            g = c * [1, 0, 1] + x * sg * out
            p.box(g, x, f, (3.2, 5.2), "stone", foot - 1, foot + 7 if not dry else foot + 5)
            steps = [(foot + 4, 1.55, 2.7), (c[1] - 6, 1.35, 2.3), (c[1] + high * .36, 1.2, 2.0), (c[1] + high * .70, 1.05, 1.7), (y1, .9, 1.45)]
            for (h0, w0, d0), (h1, w1, d1) in zip(steps, steps[1:]):
                p.box(g, x, f, (w0, d0), red, h0, h1)
            p.box(g, x, f, (1.2, 1.8), red, y1, y1 + 1.1)
            spark(glow, g + UP * (y1 + 2.6), 2.4, (255, 40, 30), 1.2)
            spark(glow, g + UP * (c[1] + 9), 3.4, (255, 168, 36), .7)
        for h, tall in ((c[1] - 7.5, 3.0), (c[1] + high * .36, 3.2), (c[1] + high * .70, 2.8), (y1 - 3.4, 3.4)):
            p.box(c * [1, 0, 1], x, f, (out - .8, 1.2), red, h, h + tall)
            for i in range(1, 6):                              # lit from within its panels
                p.box(c * [1, 0, 1] + x * (i / 3 - 1) * (out - 1.4), x, f, (.35, 1.34), "rust", h + .3, h + tall - .3)
        for h0, h1 in ((foot + 7, (foot + c[1]) / 2 - 3), ((foot + c[1]) / 2 - 3, c[1] - 7.5)):
            if h1 - h0 > 6:
                for sg in (-1, 1):
                    p.beam(up3((c + x * sg * out)[[0, 2]], h0), up3((c - x * sg * out)[[0, 2]], h1), 1.0, red)
        tops.append(y1 + .6)
    # The cables.
    def height(s):
        if s < t0:
            u = (s - (a - 5)) / (t0 - (a - 5))
            return rd.pos[a, 1] - 1 + (tops[0] - rd.pos[a, 1] + 1) * (u ** 1.35)
        if s > t1:
            u = ((z + 5) - s) / ((z + 5) - t1)
            return rd.pos[z, 1] - 1 + (tops[1] - rd.pos[z, 1] + 1) * (u ** 1.35)
        u = (s - (t0 + t1) / 2) / ((t1 - t0) / 2)
        lowest = rd.pos[(t0 + t1) // 2, 1] + sag
        return lowest + (tops[0] - lowest) * u * u
    for sg in (-1, 1):
        line = [up3((rd.pos[s] + x * sg * out)[[0, 2]], height(s)) for s in range(a - 5, z + 6)]
        for q0, q1 in zip(line, line[1:]):
            p.tube([q0, q1], [.32, .32], red, 8)
        for i, s in enumerate(range(a - 5, z + 6)):
            if s % 2 == 0 and a + 1 < s < z - 1 and s not in (t0, t1):
                d = rd.pos[s] + x * sg * (out - .35)
                p.beam(line[i], d - UP * .2, .10, "rust")
                spark(glow, line[i] + UP * .3, 1.15, (255, 206, 140), 1.0)
        for e, q in ((a - 5, line[0]), (z + 5, line[-1])):     # where they go into the ground
            g = float(coast.ground(q[0], q[2])[0])
            p.box(up3(q[[0, 2]], 0), x, f, (2.4, 4.0), "stone", g - 4, max(q[1] + 1.2, g + 1.5))
            track.blocks.append((q[0], g, q[2], x[0], x[2], f[0], f[2], 2.4, 4.0, max(q[1] + 1.2, g + 1.5) - g))
    # What carries the ends of its deck.
    for s in (a, z):
        l, r = deck_edges(track, s)
        c = (l + r) / 2
        w = 1 if s == a else -1
        g = min(float(coast.ground(*(c + f * w * d + x * e)[[0, 2]])[0]) for d in (0, 8) for e in (-12, 0, 12))
        p.box(c * [1, 0, 1] - f * w * 1.0, x, f, (out + 1.5, 3.0), "stone", min(g - 4, c[1] - 12), c[1] - .6)
    for s in (a + 5, z - 5):
        c = rd.pos[s]
        if coast.dry(c[0], c[2])[0] > 0:
            for sg in (-1, 1):
                p.box(c * [1, 0, 1] + x * sg * (out - 3), x, f, (1.3, 1.3), "stone", float(coast.ground(c[0], c[2])[0]) - 4, c[1] - deep)


# ---------------------------------------------------------------------------
# Places: the roundabouts, the hall, the sunken street, the villas
# ---------------------------------------------------------------------------
def fountain(track, folder, c, r, y, lines, name="fountain"):
    """The great fountain: a low kerb, two round steps with water falling over them, a tall column of it; blue projectors round it."""
    p, glow, B = details.dress(track, track.bins["dark_paint"]), track.bins["lights"], track.bins
    o = up3(c, y)
    k = r / 10.5
    ring = np.linspace(0, 2 * math.pi, 65)
    out = np.stack([np.cos(ring), 0 * ring, np.sin(ring)], 1)
    p.turned(o, ((r + .2, -.8), (r + .2, .34), (r + .05, .42), (r - .95, .42), (r - 1.05, .34), (r - 1.05, .10)), "stone", 64)
    p.turned(o, ((r - 1.0, .24), (0, .24)), "water", 48)
    # The stone under the water: dark, wet.
    p.skins = {**p.skins, "dark": (B["stonework"], .34), "earth": (B["stonework"], .44)}
    fall = lambda r0, y0, r1, y1, n=7: [(r0 + (r1 - r0) * t ** .5, y0 + (y1 - y0) * t ** 1.25) for t in np.linspace(0, 1, n)]
    steps = [fall(6.1 * k, 2.9, 8.0 * k, .26), fall(3.7 * k, 5.0, 5.5 * k, 2.95)]
    for rows in steps:
        inner = [(a - .34, b - .06) for a, b in rows[::-1]] + [(0, rows[0][1] - .06)]
        p.turned(o, inner, "dark", 48, tones=["earth" if i % 2 else "dark" for i in range(len(inner))])
    for tier, n in ((steps[0], 14), (steps[1], 10)):         # ribs of rock standing out through it
        for i in range(n):
            a = (i + .3 * (i % 3)) * 2 * math.pi / n
            d, s = np.array([math.cos(a), 0, math.sin(a)]), np.array([-math.sin(a), 0, math.cos(a)])
            for (r0, h0), (r1, h1) in zip(tier, tier[1:]):
                w = .20 * k
                p.quad([o + d * (r0 - .08) + UP * h0 - s * w, o + d * (r0 - .08) + UP * h0 + s * w, o + d * (r1 - .08) + UP * h1 + s * w * 1.3, o + d * (r1 - .08) + UP * h1 - s * w * 1.3], "dark", n=unit(d + UP * .5))
    # The water: turned shapes, their picture running down them.
    def water(name, picture, shade, seconds, grow=0.0):
        v, t = [], []

        def turn(rows, around, tall):
            down = 0.0
            for i, (a, h) in enumerate(rows):
                if i:
                    down += math.hypot(a - rows[i - 1][0], h - rows[i - 1][1]) / tall
                for j, d in enumerate(out):
                    q = d * (a + grow) + UP * h
                    v.append((*q, j / 64 * around, down, shade * (1 if shade > 1.5 else lit(unit(d + UP * .3)) + .12)))
            base_ = len(v) - 65 * len(rows)
            for i in range(len(rows) - 1):
                for j in range(64):
                    q = base_ + i * 65 + j
                    t.extend([(q, q + 1, q + 66), (q, q + 66, q + 65)])
        top = [(0.05, 5.1), (3.7 * k, 5.0)]
        turn([(0.3, 2.95), (6.1 * k, 2.9)], 6, 9.0)
        turn(steps[0], 8, 6.0)
        turn(top, 4, 9.0)
        turn(steps[1], 6, 5.0)
        turn([(8.0 * k, .75), (8.7 * k, .30)], 8, 5.0)         # where it strikes the pool
        turn([(5.5 * k, 3.35), (6.0 * k, 2.98)], 6, 5.0)
        high = 6.6
        turn([(.02, 5.0 + high)] + [(1.62 * k * (.30 + .70 * s ** .42) if s < .16 else (.86 + .98 * s ** 1.3) * k, 5.0 + high * (1 - s)) for s in (.012, .04, .09, .16, .3, .5, .75, 1.0)], 3, 7.0)
        turn([(.02, 4.6 + high * .97), (.6 * k, 4.5 + high * .92), (.8 * k, 4.4 + high * .6), (1.3 * k, 4.9)], 2, 5.0)      # and within
        write_model(folder / f"{name}.nfm", v, t, (picture,), land=3, seconds=seconds)
    art.waterfall(floor=.34).save(folder / "waterfall.png", compress_level=6)
    art.waterfall(tone=(44, 126, 255), floor=.16).save(folder / "waterfall_blue.png", compress_level=6)
    water(name, "waterfall.png", 1.0, 1.25)
    water(name + "_lit", "waterfall_blue.png", 1.6, 1.25, .03)
    lines.append(f"object {folder.name}/{name} {o[0]:.2f} {o[1]:.2f} {o[2]:.2f} 0 1 1200 .8")
    lines.append(f"glow {folder.name}/{name}_lit {o[0]:.2f} {o[1]:.2f} {o[2]:.2f} 0 1 1200 .6")
    # The projectors on the kerb: round, black, their glass towards the water; what they throw on it and on the street.
    blue, cyan = (58, 120, 255), (40, 226, 255)
    n = 12
    for i in range(n):
        a = i * 2 * math.pi / n
        d, s = np.array([math.cos(a), 0, math.sin(a)]), np.array([-math.sin(a), 0, math.cos(a)])
        g = o + d * (r - .45) + UP * .42
        p.box(g, s, d, (.20, .10), "black", 0, .10)
        for e in (-1, 1):
            p.beam(g + s * e * .24 + UP * .06, g + s * e * .24 + UP * .42, .05, "black")
        aim = unit(-d + UP * .75)
        m = g + UP * .42
        p.tube([m - aim * .24, m - aim * .20, m + aim * .10, m + aim * .22], [.10, .19, .22, .25], "black", 14)
        lens = [m + aim * .20 + (s * math.cos(q) + np.cross(aim, s) * math.sin(q)) * .22 for q in np.arange(8) * math.pi / 4]
        for q in range(1, 7, 2):
            p.quad([lens[0], lens[q], lens[q + 1], lens[min(q + 2, 7)]], "pool", shade=1.0)
        spark(glow, m + aim * .3, .75, blue if i % 2 else cyan, 1.3)
        # Its light on the water, a soft patch leaning on the step before it, and on the upper one.
        for r0, h0, r1, h1, wide in ((8.35 * k, .4, 6.35 * k, 3.3, 2.1 * k), (5.9 * k, 3.0, 4.0 * k, 5.4, 1.5 * k)):
            u, v, w, h = art_cell(blue)
            q0, q1 = o + d * r0 + UP * h0, o + d * r1 + UP * h1
            glow.quad([q0 - s * wide, q0 + s * wide, q1 + s * wide, q1 - s * wide], ((u, v + h), (u + w, v + h), (u + w, v), (u, v)), .85)
        q = o + d * (r + 3.2) + UP * .12
        u, v, w, h = art_cell(blue)
        B["pools"].quad([q - s * 4 - d * 3.6, q + s * 4 - d * 3.6, q + s * 4 + d * 3.6, q - s * 4 + d * 3.6], ((u, v + h), (u + w, v + h), (u + w, v), (u, v)), .42)
    spark(glow, o + UP * 9.0, 5.0, blue, .75)
    for i in range(4):                                         # and lamps with flat hats
        a = (i + .5) * math.pi / 2
        g = o + np.array([math.cos(a), 0, math.sin(a)]) * (r - .45) + UP * .42
        p.turned(g, ((.34, 0), (.34, .10), (.17, .22), (.13, .4), (.12, 3.7), (.24, 3.8), (.24, 3.88), (.05, 3.9)), "dark", 14)
        p.turned(g, ((.20, 3.88), (.26, 4.34)), "lamp", 14)
        p.turned(g, ((.72, 4.34), (.66, 4.42), (.14, 4.64), (0, 4.68)), "dark", 18)
        spark(glow, g + UP * 4.1, 1.5, (255, 206, 140), 1.1)


def places(track, folder, lines, say):
    rd, coast, B = track.road, track.coast, track.bins
    rng = np.random.default_rng(track.spec["seed"] + 5)
    p, glow = B["dark_paint"], B["lights"]
    for b, m, side in rd.splits:
        sp = rd.style[b]
        if sp["between"] not in ("fountain", "deck"):
            continue
        s = b * PER_BLOCK + (m * PER_BLOCK // 2 if sp["between"] == "fountain" else round((sp["bulge"][0] + sp["bulge"][1]) / 2))
        c, wide = middle_of(rd, 0, s)
        r = wide / 2 - 1.6
        if sp["between"] == "deck":
            c = c - UP * rd.raise_[s]
            q, r = next(v for b0, _, _, v in rd.rounds if b0 == b)
            c = up3(q, c[1])
        if r > 3:
            if sp["between"] == "fountain":
                r = min(r, 12.0)                               # room for a square round it
                fountain(track, folder, c[[0, 2]], r, float(c[1]) + .1, lines)
                details.square(track, folder, lines, c[[0, 2]], r)
            else:
                details.island(track, b, c[[0, 2]], r, lines, rng, folder)
            say(f"[CITY] {sp['name']}: an island {2 * min(r, 17):.0f} m across at slice {s}")
    hall(track, folder, lines, say)
    trench(track, folder, lines)
    details.villas(track, folder, lines, say)
    landmarks.build(track, folder, lines, say)
    extras.build(track, folder, lines, say)


def hall(track, folder, lines, say):
    """The warehouse over the road: a gabled hall on steel frames, open at both ends (the cases to steer round in it: details.cases)."""
    rd, land = track.road, track.land
    a, z = details.hall_of(track)
    sheet, p, glow = track.bins["shed"], track.bins["paint"], track.bins["lights"]
    P0, P1 = rd.pos[a], rd.pos[z]
    f = unit((P1 - P0) * [1, 0, 1])
    x = unit(np.cross(UP, f))
    long = float((P1 - P0) @ f)
    left = min(float((land.nodes[0][s][1] - P0) @ x) for s in range(a, z + 1)) - .7
    right = max(float((deck_edges(track, s)[1] - P0) @ x) for s in range(a, z + 1)) + .7
    y0, eave, top = float(P0[1]) - .3, 8.6, 13.0
    Q = lambda u, h, d: P0 * [1, 0, 1] + x * u + UP * (y0 + h) + f * d
    mid = (left + right) / 2

    def panel(A, D, C, E, shade, wide, tall):
        """A sheet of iron, 6 m tiles."""
        m, k = max(1, round(wide / 6)), max(1, round(tall / 6))
        for i in range(m):
            for j in range(k):
                q = lambda s, t: A * (1 - s) * (1 - t) + D * s * (1 - t) + C * s * t + E * (1 - s) * t
                sheet.quad([q(i / m, j / k), q((i + 1) / m, j / k), q((i + 1) / m, (j + 1) / k), q(i / m, (j + 1) / k)], ((.003, .997), (.997, .997), (.997, .003), (.003, .003)), shade)
    for u, o in ((left, -x), (right, x)):
        for off, sh in ((o * .16, lit(o)), (o * 0, .46)):
            panel(Q(u, 0, 0) + off, Q(u, 0, long) + off, Q(u, eave, long) + off, Q(u, eave, 0) + off, sh, long, eave)
        n = unit(o * (top - eave) + UP * abs(u - mid))
        for off, sh in ((UP * .16, lit(n)), (UP * 0, .42)):
            e = o * .8
            panel(Q(u, eave - .3, -1) + e + off, Q(u, eave - .3, long + 1) + e + off, Q(mid, top, long + 1) + off, Q(mid, top, -1) + off, sh, long, math.hypot(u - mid, top - eave))
    for d, w in ((0, -1), (long, 1)):                          # its gables over the open doors, its name on them
        for q0, q1 in ((left, mid), (mid, right)):
            h0, h1 = (eave, top) if q1 == mid else (top, eave)
            sheet.quad([Q(q0, 6.9, d), Q(q1, 6.9, d), Q(q1, h1, d), Q(q0, h0, d)], ((0.01, .99), (.99, .99), (.99, .1), (.01, .1)), .9)
        for u0, u1 in ((left, left + 2.0), (right - 2.0, right)):
            panel(Q(u0, 0, d), Q(u1, 0, d), Q(u1, 6.9, d), Q(u0, 6.9, d), .85, 2, 6)
        p.beam(Q(left, 6.9, d), Q(right, 6.9, d), .5, "yellow")
        n = f * w                                              # the firm's name on a sheet of steel, in a frame
        c, o = Q(mid, 9.0, d) + n * .42, np.cross(n, UP)
        A, D = c - o * 4.2 - UP * 1.58, c + o * 4.2 - UP * 1.58
        track.bins["freight"].quad([A, D, D + UP * 3.15, A + UP * 3.15], ((.002, .998), (.998, .998), (.998, .002), (.002, .002)), 1.0)
        for q0, q1 in ((A, D), (D, D + UP * 3.15), (D + UP * 3.15, A + UP * 3.15), (A + UP * 3.15, A)):
            p.beam(q0 - n * .04, q1 - n * .04, .16, "dark")
    d = 0.0
    while d <= long + .1:                                      # the frames, a lamp under each
        for u in (left + .35, right - .35):
            p.box(Q(u, 0, d), x, f, (.22, .30), "blue", 0, eave - .2)
            p.box(Q(u, 0, d), x, f, (.28, .36), "yellow", 0, 1.3)
        for u in (left, right):
            p.beam(Q(u, eave - .4, d), Q(mid, top - .4, d), .32, "blue", .5)
        p.beam(Q(left, eave - .4, d), Q(right, eave - .4, d), .24, "blue")
        for t in (.25, .5, .75):
            u = left + (right - left) * t
            h = eave - .4 + (top - eave) * (1 - abs(u - mid) / ((right - left) / 2))
            p.beam(Q(u, eave - .4, d), Q(u, h, d), .16, "blue")
            if t != .5:
                q = Q(u, eave - 1.0, d)
                p.turned(q, ((.42, 0), (.30, .28), (.10, .42), (.05, .6)), "dark", 12)
                spark(glow, q - UP * .02, 1.6, (255, 226, 178), 1.0)
        d += long / max(1, round(long / 9.5))
    for i in range(int(long // 9)):
        s = a + (i + .5) * 9 / rd.step
        pool(track.bins["pools"], rd, s, 0, 9, (255, 206, 140), .55)
    say(f"[CITY] the hall: slices {a} to {z}, {long:.0f} by {right - left:.0f} m")


def trench(track, folder, lines):
    """The sunken street under the jump: its floor, dark mouths at both ends."""
    rd, coast = track.road, track.coast
    p, glow = track.bins["paint"], track.bins["lights"]
    for (a, z, g), ring in zip(rd.gaps, coast.trenches()):
        y = rd.pos[a, 1] - g["deep"]
        r = [np.array(q) for q in ring]
        x, f = unit(r[2] - r[1]), unit(r[1] - r[0])
        long, wide = np.linalg.norm(r[3] - r[0]), np.linalg.norm(r[1] - r[0])
        n = int(long // 8)
        q = lambda u, v, h=0.0: up3(r[0] + x * u + f * v, y + h)
        for i in range(-1, n + 2):
            u0, u1 = i * long / n, (i + 1) * long / n
            p.quad([q(u0, -8), q(u1, -8), q(u1, wide + 8), q(u0, wide + 8)], "asphalt", shade=.62)
            for v0, v1 in ((-8, 3.2), (wide - 3.2, wide + 8)):
                p.quad([q(u0, v0, .16), q(u1, v0, .16), q(u1, v1, .16), q(u0, v1, .16)], "stone", shade=.66)
            if i % 2 == 0:
                p.quad([q(u0, wide / 2 - .1, .02), q(u0 + 4, wide / 2 - .1, .02), q(u0 + 4, wide / 2 + .1, .02), q(u0, wide / 2 + .1, .02)], "white", shade=.8)
            if i % 2:
                for v in (1.2, wide - 1.2):
                    spark(glow, q(u0, v, 5.5), 2.0, (255, 168, 36), .8)
        for u, w in ((1.0, 1), (long - 1.0, -1)):              # where it goes under the houses
            p.quad([q(u, 2, 0), q(u, wide - 2, 0), q(u, wide - 2, 5.6), q(u, 2, 5.6)], "black", shade=.3)
            p.beam(q(u + w * .3, 1, 5.9), q(u + w * .3, wide - 1, 5.9), .9, "stone")


# ---------------------------------------------------------------------------
# All of it
# ---------------------------------------------------------------------------
import port_city_bridge  # noqa: E402
import port_city_details as details  # noqa: E402
import port_city_sewer  # noqa: E402
import port_city_extras as extras  # noqa: E402
import port_city_landmarks as landmarks  # noqa: E402  (it is made of what is above)


def build(track, folder, say=print):
    """props.txt's lines, and the boxes to hit."""
    for old in (*folder.glob("*.png"), *folder.glob("*.move")):
        old.unlink()
    lines = []
    makers = art.track_pictures()
    for name, side in (("rock_hill", 2048), ("ground_hill", 2048), ("quay_wall", 1024), ("concrete", 512), ("lane", 1024)):
        makers[name][0](side).convert("RGB").save(folder / f"{name}.png", compress_level=6)
    art.ground_city().save(folder / "ground_city.png", compress_level=6)
    art.palette().save(folder / "palette.png", compress_level=6)
    lights_sheet().save(folder / "lights.png", compress_level=6)
    art.containers().save(folder / "containers.png", compress_level=6)
    art.shed(512).save(folder / "shed.png", compress_level=6)
    for name in ("iron", "cast", "plaster", "rooftile", "cobbles", "fence_steel", "fence_wood", "freight_sign", "steel_crate", "boards", "blink"):
        im = getattr(art, name)()
        im.resize((max(im.size),) * 2, Image.Resampling.LANCZOS).save(folder / f"{name}.png", compress_level=6)      # (the renderer's are square)
    day, glow = art.villa_sheet()
    day.save(folder / "villa.png", compress_level=6)
    glow.save(folder / "villa_lit.png", compress_level=6)
    B = track.bins = {}
    track.blocks = []                                          # what stops a car as a box: ground.txt's "box"
    for h in PAINTED:
        B[h] = Bin(f"{h}.png", 170)
    for h in art.HOUSES:
        B[h + "_lit"] = Bin(f"{h}_lit.png", 170, 2)
    B["paint"], B["dark_paint"] = Paint(Bin("palette.png", 170)), Paint(Bin("palette.png", 90))
    B["containers"], B["shed"], B["boards"] = Bin("containers.png", 150), Bin("shed.png", 400), Bin("boards.png", 150)
    B["neon"], B["bars"] = Bin("neon.png", 130), Bin("bars.png", 130)
    B["neon_lit"], B["bars_lit"], B["villa_lit"] = Bin("neon_lit.png", 130, 2), Bin("bars_lit.png", 130, 2), Bin("villa_lit.png", 170, 2)
    B["stonework"], B["ironwork"], B["plaster"], B["plaza"] = (Bin(f"{q}.png", 170, 1) for q in ("cast", "iron", "plaster", "cobbles"))
    B["villa"], B["rooftile"], B["freight"], B["steel_case"] = Bin("villa.png", 170), Bin("rooftile.png", 170), Bin("freight_sign.png", 170), Bin("steel_crate.png", 150)
    B["turf"] = Bin("ground_hill.png", 170, 1)
    B["road_signs"], B["road_signs_lit"] = Bin("road_signs.png", 170), Bin("road_signs_lit.png", 170, 2)
    B["roadbed"] = Bin("lane.png", 170)
    B["fence_steel"], B["fence_wood"], B["arrows"] = Bin("fence_steel.png", 90), Bin("fence_wood.png", 90), Bin("blink.png", 90, 3, details.BLINK)
    B["sewer_lights"] = Bin("lights.png", 60, 2, burns=True)
    B["lights"], B["pools"] = Bin("lights.png", 200, 2), Bin("lights.png", 110, 2)
    lines += track.coast.write(folder, {"hill": ("rock_hill.png", "ground_hill.png"), "city": ("concrete.png", "ground_city.png"), "meet": ("ground_hill.png", "ground_city.png")}, None, say)
    quays(track, folder, lines, say)
    houses(track, folder, say)
    places(track, folder, lines, say)
    port(track, folder, lines, say)
    details.yards(track, say)
    bridges(track, say)
    port_city_bridge.build(track, folder, lines, say)
    port_city_sewer.build(track, folder, lines, say)
    details.dock_walls(track)
    details.narrow_walks(track)
    details.edges(track, say)
    details.separators(track, folder, lines, say)
    details.chevrons(track, say)
    details.rocks(track, folder, lines, say)
    boxes = details.cases(track, say)
    signals(track, say)
    lamps(track, folder, lines, say)
    trees(track, folder, lines, say)
    far = {"paint": (2600, .62), "dark_paint": (420, 1), "containers": (1800, .7), "shed": (1500, .8), "boards": (420, 1), "neon": (700, 1), "bars": (700, 1),
           "neon_lit": (1100, .7), "bars_lit": (1000, .7), "villa_lit": (1400, .6), "stonework": (2200, .62), "plaza": (600, 1), "turf": (900, .9), "plaster": (1500, .8), "villa": (900, .9), "rooftile": (1500, .8),
           "freight": (900, .9), "road_signs": (1000, .8), "road_signs_lit": (1000, .7), "steel_case": (700, .9), "fence_steel": (330, 1), "fence_wood": (330, 1), "arrows": (600, .8),
           "lights": (2200, .5), "pools": (420, .9), "sewer_lights": (420, .6)}
    total = {}
    for name, b in B.items():
        reach, fog = far.get(name, (2600, .62) if not name.endswith("_lit") else (2200, .5))
        more, count = b.write(folder, name, reach, fog)
        lines += more
        total[name] = count
    say(f"[CITY] triangles: {total}; {sum(total.values())} in all, {len(lines)} things")
    return lines, boxes
