#!/usr/bin/env python3
"""Raceway #5's lanes: short cuts of concrete that do not go beside the road, so no slice of it can hold them (a split's second
road is "so far to the right of slice s"; on the inside of a bend, or right across a loop, there is no such place).

A lane is a line in the world (raceway_5.json, "lanes"), .8 times as wide as the road, a pavement on both sides.  It is cut into
quads of its own; each is given to one slice of the road, and is one more polygon of that slice's.  The game looks for the ground
under a car in the slices about it only, so ground.txt names every such quad (`cell <slice> <its number in it> <its four corners>`)
and native_ground.cpp (groundLane) finds it by its place where the game does not.

Its walls: where a lane meets the road the road's own wall is off (`open <from> <to> <side>`), and all that is not driven on between
and beside the roads is an `island`, whose edge stops a car.  Needs shapely."""
import math

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial import cKDTree
from shapely import constrained_delaunay_triangles
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union

from build_canyon_track import PER_BLOCK, UP, unit
from build_desert_track import DIRT, PAVED, smooth  # noqa: F401

NARROW = .8                      # of the road's width
WALK, KERB, KERB_WIDE = 2.4, .13, .22
STEP = 6.0                       # m between two rungs
FLARE = 7.0                      # m: the round of the corners where it meets a road
LAP = .12                        # m: how far its quads go under what they meet
SOFT = 9.0                       # m: over which its height becomes the road's


def pieces(g, least=.05):
    if g.is_empty:
        return []
    return [q for q in (g.geoms if hasattr(g, "geoms") else [g]) if isinstance(q, Polygon) and q.area > least]


class Lane:
    def __init__(self, rd, spec):
        self.spec, self.name = spec, spec["name"]
        if "road" in spec:                                   # where the first road was before it was led round
            a, z = spec["road"]
            q = rd.before[a:z + 1]
        else:
            p = np.array(spec["line"], float)
            t = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1) ** .5)])
            q = CubicSpline(t, p)(np.linspace(0, t[-1], 400))
            q = np.stack([q[:, 0], 0 * q[:, 0], q[:, 1]], 1)
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q[:, [0, 2]], axis=0), axis=1))])
        n = max(4, round(s[-1] / STEP))
        self.at = np.linspace(0, s[-1], n + 1)
        self.mid = np.stack([np.interp(self.at, s, q[:, k]) for k in (0, 2)], 1)
        f = np.gradient(self.mid, axis=0)
        self.f = f / np.linalg.norm(f, axis=1)[:, None]
        self.r = np.stack([self.f[:, 1], -self.f[:, 0]], 1)
        self.old_y = np.interp(self.at, s, q[:, 1]) if "road" in spec else None
        w = self.w = float(spec.get("width", NARROW)) * (spec_wall(rd))
        self.cols = np.array([-(w + WALK), -(w + KERB_WIDE), -w, 0, w, w + KERB_WIDE, w + WALK])
        self.up = np.array([.02, 0, 0, 0, 0, 0, .02]) + KERB * np.array([1, 1, 0, 0, 0, 1, 1])
        self.band = Polygon([*(self.mid + self.r * self.cols[0]), *(self.mid + self.r * self.cols[-1])[::-1]]).buffer(0)
        k = np.array(spec["nodes"], float)                   # whose its quads are: [how far along it, slice]
        self.owner = lambda t: int(round(float(np.interp(t, k[:, 0], k[:, 1]))))

    def grid(self, i, j):
        return self.mid[i] + self.r[i] * self.cols[j]


def spec_wall(rd):
    r = rd.spec["road"]
    return float(r["half"] + r["shoulder"]) - .2


class Lanes:
    """All of them: where they are (from the road alone), then what they are made of (once the pavements are known)."""

    def __init__(self, rd):
        self.rd = rd
        self.lanes = [Lane(rd, sp) for sp in rd.spec.get("lanes", [])]
        self.cells, self.islands_ = [], []
        self.open = np.zeros((2, rd.n), bool)                # where a side's own wall is off
        self.mouth = np.zeros((2, rd.n), bool)               # and where a lane goes over its pavement
        for ln in self.lanes:
            far = ln.band.buffer(.5)
            for k, sg in ((0, -1), (1, 1)):
                for s in range(max(0, int(ln.spec["nodes"][0][1]) - 60), min(rd.n, int(ln.spec["nodes"][-1][1]) + 60)):
                    e = rd.ends(k, s) + sg * rd.flat[s] * 4.6
                    if far.contains(Point(e[0], e[2])):
                        self.mouth[k][s] = True
        for a, z, side in rd.spec.get("open", []):
            self.open[("left", "right").index(side)][a:z + 1] = True
        on = np.nonzero(self.open.any(0))[0]
        self.zone = range(int(on[0]) - 3, int(on[-1]) + 4) if len(on) else range(0)      # where the road's own quads are cells too
        assert not (self.mouth & ~self.open).any(), ("a lane meets a wall that is on", [(k, int(s)) for k in (0, 1) for s in np.nonzero(self.mouth[k] & ~self.open[k])[0]])

    # -- what they are made of -------------------------------------------------

    def build(self, land):
        """The quads, the islands; needs the pavements' edges."""
        if not self.lanes:
            return
        rd = self.rd
        flat = lambda p: (float(p[0]), float(p[2]))
        a, z = min(int(ln.spec["nodes"][0][1]) for ln in self.lanes) - 70, max(int(ln.spec["nodes"][-1][1]) for ln in self.lanes) + 70
        L, R = [land.nodes[0][s][1] for s in range(a, z + 1)], [land.nodes[1][s][1] for s in range(a, z + 1)]
        slabs = [Polygon([flat(L[i]), flat(L[i + 1]), flat(R[i + 1]), flat(R[i])]).buffer(1e-6) for i in range(len(L) - 1)]
        road = self.road = unary_union(slabs)
        # The edges of all that is there already, to take heights from.
        edges = np.array([(p[i], p[i + 1]) for p in (L, R) for i in range(len(p) - 1)])
        A, D = edges[:, 0], edges[:, 1] - edges[:, 0]
        D2 = (D[:, [0, 2]] ** 2).sum(1)

        def edge(q):
            t = np.clip(((q[0] - A[:, 0]) * D[:, 0] + (q[1] - A[:, 2]) * D[:, 2]) / D2, 0, 1)
            d = np.hypot(A[:, 0] + D[:, 0] * t - q[0], A[:, 2] + D[:, 2] * t - q[1])
            i = int(d.argmin())
            return float(d[i]), float(A[i, 1] + D[i, 1] * t[i])
        done = road
        wide = unary_union([road] + [ln.band for ln in self.lanes])
        round_ = wide.buffer(FLARE, 4).buffer(-FLARE, 4)
        flares = round_.difference(wide)
        self.bands = []
        for ln in self.lanes:
            inside = np.array([road.contains(Point(*p)) for p in ln.mid])
            known, high = [], []
            for i, p in enumerate(ln.mid):
                if inside[i] or i in (0, len(ln.mid) - 1):
                    known.append(ln.at[i])
                    out = [q for q in (i - 1, i + 1) if 0 <= q < len(inside) and not inside[q]]
                    high.append(edge(p)[1] if inside[i] and out else self.under(p, a, z))      # (a bend leans: its edge is not as high as its middle)
            ln.y = PchipInterpolator(known, high)(ln.at)
            line = LineString(ln.mid)

            def y_at(q, up):
                d, e = edge(q)
                t = float(np.clip(line.project(Point(*q)), 0, ln.at[-1]))
                own = float(np.interp(t, ln.at, ln.y)) + up * float(smooth(np.clip((d - 1.5) / 5, 0, 1)))
                k = float(smooth(np.clip(d / SOFT, 0, 1)))
                return e * (1 - k) + own * k - .012 * float(smooth(np.clip(1 - d / .2, 0, 1)))
            def st(q):
                """A place in the lane's own measure: metres across, metres along."""
                t = float(np.clip(line.project(Point(*q)), 0, ln.at[-1]))
                m = np.array([np.interp(t, ln.at, ln.mid[:, k]) for k in (0, 1)])
                r = np.array([np.interp(t, ln.at, ln.r[:, k]) for k in (0, 1)])
                return float((np.asarray(q) - m) @ r), t
            mine = []
            under = done.buffer(-LAP)                          # a little under what is there already: no seam a wheel could fall into
            for i in range(len(ln.mid) - 1):
                for j in range(6):
                    ring = [ln.grid(i, j), ln.grid(i + 1, j), ln.grid(i + 1, j + 1), ln.grid(i, j + 1)]
                    cell = Polygon(ring)
                    if not cell.is_valid or cell.area < .05:
                        continue
                    left = cell.difference(under)
                    kind = "lane" if j in (2, 3) else "kerb" if j in (1, 4) else "walk"
                    ups = {0: ln.up[j], 1: ln.up[j], 2: ln.up[j + 1], 3: ln.up[j + 1]}
                    if abs(left.area - cell.area) < .02:
                        mine.append((ln, i, kind, [(*q, y_at(q, ups[k])) for k, q in enumerate(ring)], [(ln.cols[j + a], ln.at[i + b]) for a, b in ((0, 0), (0, 1), (1, 1), (1, 0))]))
                        continue
                    c0, c1 = ln.cols[j], ln.cols[j + 1]
                    for piece in pieces(left, .003):
                        for tri in constrained_delaunay_triangles(piece).geoms:
                            if tri.area < .0005:
                                continue
                            q3, own = [], [st(q) for q in tri.exterior.coords[:3]]
                            for q, (x, _) in zip(tri.exterior.coords[:3], own):
                                u = float(np.clip((x - c0) / (c1 - c0), 0, 1))
                                q3.append((*q, y_at(q, ln.up[j] * (1 - u) + ln.up[j + 1] * u)))
                            mine.append((ln, i, kind, q3, own))
            for piece in pieces(flares):
                if piece.distance(ln.band) > .5 or piece.intersects(done.buffer(-.01)) and piece.difference(done).area < .1:
                    continue
                wide_ = piece.buffer(LAP * 1.5, 2).difference(under.union(ln.band.buffer(-LAP)))
                for tri in (t for g in pieces(wide_, .003) for t in constrained_delaunay_triangles(g).geoms):
                    if tri.area > .0005:
                        c = tri.centroid
                        i = int(np.clip(line.project(c) / ln.at[-1] * (len(ln.mid) - 1), 0, len(ln.mid) - 2))
                        mine.append((ln, i, "flare", [(*q, y_at(q, 0.0)) for q in tri.exterior.coords[:3]], [st(q) for q in tri.exterior.coords[:3]]))
            done = unary_union([done, ln.band] + [q for q in pieces(flares) if q.distance(ln.band) <= .5])
            self.cells += mine
            self.bands.append(ln.band)
        self.region = done
        self.whole = done.buffer(.02).buffer(-.02)
        # What lies between the roads, whole; beside them a strip.
        solid = unary_union([Polygon(q.exterior) for q in pieces(self.whole)])
        blocks = [q for q in pieces(solid.difference(self.whole)) if q.area > 1]
        near = unary_union([ln.band for ln in self.lanes] + [slabs[s - a] for k in (0, 1) for s in np.nonzero(self.open[k])[0] if a <= s < z])
        beside = pieces(near.buffer(4.0, 4).difference(solid.buffer(.0)))
        caps = unary_union([LineString([flat(L[i]), flat(R[i])]).buffer(5) for i in (0, len(L) - 1)])
        for q in blocks + [p for b in beside for p in pieces(b.difference(caps))]:
            if not any(self.open[k][s] for k, s in self.sides_by(q)) and q not in beside and not any(q.distance(b) < .3 for b in self.bands):
                continue                                     # a split's own, or one behind walls that are on
            assert not q.interiors, "a road goes all round an island's hole"
            self.islands_.append(np.array(q.simplify(.05).exterior.coords)[:-1])
        self.per = {}
        for cell in self.cells:
            ln, i = cell[0], cell[1]
            s = ln.owner((i + .5) / (len(ln.mid) - 1))
            self.per.setdefault(s, []).append(cell)
        for cells in self.per.values():                      # the last one twice: the game's search takes no hint of a slice's last quad (0x41e9d6)
            cells.append(cells[-1])

    def sides_by(self, q):
        rd, out = self.rd, []
        for k in (0, 1):
            for s in np.nonzero(self.open[k])[0]:
                e = rd.ends(k, s)
                if q.distance(Point(e[0], e[2])) < 5:
                    out.append((k, s))
        return out

    def under(self, p, a, z):
        """The first or the second road's height at a place on it."""
        rd = self.rd
        s = np.arange(a, z)
        best = (1e9, 0.0)
        for two in (False, True):
            P = np.array([rd.second(q) for q in s]) if two else rd.pos[s]
            if two:
                P = np.where((rd.off[s] > 8)[:, None], P, 1e6)
            d = np.hypot(P[:, 0] - p[0], P[:, 2] - p[1])
            i = int(d.argmin())
            w = 1 / (d[max(0, i - 1):i + 2] + .3) ** 2
            best = min(best, (float(d[i]), float((w * P[max(0, i - 1):i + 2, 1]).sum() / w.sum())))
        return best[1]

    def on(self, x, z, more=0.0):
        """Whether a place is on a lane, its pavements and its corners with it (not on the road)."""
        if not self.lanes:
            return False
        if not hasattr(self, "_own"):
            self._own = self.whole.difference(self.road.buffer(-.3))
            self._box = self._own.bounds
        b = self._box
        if not (b[0] - 9 < x < b[2] + 9 and b[1] - 9 < z < b[3] + 9):
            return False
        return self._own.distance(Point(x, z)) <= more

    def edge_free(self, q):
        """Whether nothing is driven on at a place."""
        return not self.whole.contains(Point(float(q[0]), float(q[1])))

    def borders(self):
        """Where a lane's own ground ends, in pieces: from, to, outwards (x, y, z)."""
        out, line = [], self.road.exterior if hasattr(self.road, "exterior") else unary_union([g.exterior for g in self.road.geoms])
        rings = [r for g in pieces(self.whole) for r in (g.exterior, *g.interiors)]
        V = np.array([(p[0], p[1], p[2]) for c in self.cells for p in c[3]])
        near = cKDTree(V[:, :2])
        high = lambda q: float(V[near.query(q)[1], 2])
        for ring in rings:
            c = np.array(ring.simplify(.03).coords)
            for a, b in zip(c, c[1:]):
                m = max(1, round(float(np.hypot(*(b - a))) / 3.3))
                for i in range(m):
                    p, q = a + (b - a) * i / m, a + (b - a) * (i + 1) / m
                    mid = (p + q) / 2
                    if line.distance(Point(*mid)) < .25 or near.query(mid)[0] > 6:
                        continue
                    d = unit(np.array([q[1] - p[1], p[0] - q[0]]))
                    if self.whole.contains(Point(*(mid + d * .3))):
                        d = -d
                    out.append((np.array([p[0], high(p), p[1]]), np.array([q[0], high(q), q[1]]), np.array([d[0], 0, d[1]])))
        return out

    # -- for the others ---------------------------------------------------------

    def points(self):
        """Every lane's middle, for whoever must keep off it: x, y, z, half its width."""
        out = []
        for ln in self.lanes:
            y = getattr(ln, "y", None)
            for i in range(len(ln.mid) - 1):
                for t in (0, .5):
                    q = ln.mid[i] * (1 - t) + ln.mid[i + 1] * t
                    out.append((q[0], 0.0 if y is None else float(y[i] * (1 - t) + y[i + 1] * t), q[1], float(ln.cols[-1])))
        return out

    def owner_of(self, cell):
        return cell[0].owner((cell[1] + .5) / (len(cell[0].mid) - 1))

    def text(self, count_before):
        """ground.txt's lines; count_before: how many polygons a slice has without them."""
        out = []
        for k, side in enumerate(("left", "right")):
            s = np.nonzero(self.open[k])[0]
            for run in np.split(s, np.nonzero(np.diff(s) > 1)[0] + 1):
                if len(run):
                    out.append(f"open {run[0]} {run[-1]} {k}")
        for s, cells in sorted(self.per.items()):
            for i, cell in enumerate(cells[:-1]):
                q = order(cell[3])
                out.append(f"cell {s} {count_before[s] + i} " + " ".join(f"{v:.3f}" for p in q for v in (p[0], p[2])))
        out += ["island " + " ".join(f"{v:.2f}" for p in ring for v in p) for ring in self.islands_]
        return out


def order(q, more=None):
    """A quad's corners (x, z, y) as the game's own go round, a triangle's last one twice: x, y, z; and what goes with each."""
    p = [np.array([a, y, b]) for a, b, y in q]
    more = list(more) if more is not None else [None] * len(p)
    if np.cross(p[1] - p[0], p[2] - p[0])[1] < 0:
        p, more = p[::-1], more[::-1]
    if len(p) == 3:
        p, more = [*p, p[-1]], [*more, more[-1]]
    return p if more[0] is None else (p, more)
