"""Raceway #5's land: the coast, the harbour's inlet and dock, the city's ground and the hill, as the renderer draws them.

The game's own track is only the street and its pavements; everything past them is here.  One function says how far a place is
from the water (Coast.shore, over 0 on land), another how high the land is there (Coast.height, from the roads round it).  A grid
of both is cut along the shore's own line, and a quay's wall or a cliff's foot stands along the cut, down to the sea.  The sea is
the game's own (ground.txt's "sea"), drawn under everything: no land may lie below it.
"""
import math

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import cKDTree

import build_canyon_track as base
from build_canyon_track import UP, noise, unit
from desert_backdrop import inside, smooth
from track_model import write_model

CELL, COARSE = 8.0, 48.0
ROUND, OUT = 430.0, 2700.0
CHUNK = 24
MEET = 22.0                      # m the hill's grass creeps over the city's concrete
BELOW = .30                      # m the land stays under what is driven on
QUAY = 5.0                       # the port's level over the sea


class Coast:
    def __init__(self, track):
        self.track, rd = track, track.road
        self.rd = rd
        lo, hi = rd.pos.min(0), rd.pos.max(0)
        self.x0, self.z0 = (float(np.floor((lo[k] - ROUND) / CELL) * CELL) for k in (0, 2))
        nx, nz = (int((hi[k] + ROUND - q) / CELL) + 2 for k, q in ((0, self.x0), (2, self.z0)))
        spec = rd.spec["coast"]
        self.land = [[rd.place(p) for p in ring] for ring in spec["land"]]
        self.water = [[rd.place(p) for p in ring] for ring in spec["water"]]
        # What is not of the drawing: a headland, and level ground for a landmark (places of the world, metres).
        marks = rd.spec.get("landmarks", {})
        self.head = [tuple(p) for p in marks.get("headland", [])]
        if self.head:
            self.land.append(self.head)
        self.pads = marks.get("pads", [])
        # Every road where it lies on the ground: place, height, half its width with its pavements.
        rows = []
        for s in range(rd.n):
            if not rd.on_bridge[s] and not rd.gap[s] and rd.raise_[s] < .05:
                rows.append((rd.pos[s][0], rd.pos[s][1] + rd.sunk[s], rd.pos[s][2], rd.wall[s] + rd.strip_most(s), 7.5))
            if rd.off[s] > 4 and not rd.gap2[s] and not (rd.gap[s] and not rd.dock[s]):
                p = rd.second(s)
                rows.append((p[0], p[1] - rd.lift2[s], p[2], rd.wall[s] * rd.slant[s] + 4.0, 1.2 if rd.dock[s] and rd.off[s] > 40 else 7.5))
        rows += [(x, y, z, w, 7.5) for x, y, z, w in rd.lanes.points(ground=True)]
        self.on = np.array(rows)
        # ... between two slices as well, for a height that does not go in steps.
        self.tree = cKDTree(self.on[:, [0, 2]])
        self.X, self.Z = np.meshgrid(self.x0 + CELL * np.arange(nx), self.z0 + CELL * np.arange(nz))
        self.cell = CELL
        self.f = self.shore(self.X, self.Z)
        self.h = self.height(self.X, self.Z, self.shore(self.X, self.Z, False) if rd.holes else self.f)
        self.under(track.land)

    def under(self, land):
        """The land kept below the roads and all beside them that is driven on: on a bank, or on the inside of a steep bend, it
        came up through them between the grid's corners."""
        rd, p = self.rd, []
        for s in range(rd.n):
            e = (s + 1) % rd.n
            if rd.on_bridge[s] or rd.on_bridge[e] or rd.gap[s] or rd.gap[e] or rd.sunk[s] > .4 and rd.sunk[e] > .4:
                continue
            lines = []
            if max(rd.raise_[s], rd.raise_[e]) < .05:
                lines.append([(land.nodes[0][q][1], land.nodes[0][q][0], rd.pos[q] - rd.right[q] * rd.wall[q], rd.pos[q] + rd.right[q] * rd.wall[q], land.nodes[1][q][0], land.nodes[1][q][1]) if rd.off[q] == 0
                              else (rd.pos[q] - rd.right[q] * rd.wall[q], rd.pos[q] + rd.right[q] * rd.wall[q]) for q in (s, e)])
            if rd.off[s] > 0 and rd.off[e] > 0 and not (rd.gap2[s] or rd.gap2[e]):
                sg = 1 if rd.split_side[s] else -1
                lines.append([(rd.pos[q] + rd.flat[q] * sg * rd.inner[q] + UP * (rd.lift[q] - rd.lift2[q]), rd.second(q) + rd.flat[q] * sg * rd.wall[q] - UP * rd.lift2[q]) for q in (s, e)])
            for A, B in lines:
                if len(A) != len(B):
                    continue
                for a0, a1, b0, b1 in zip(A, A[1:], B, B[1:]):
                    m = max(1, int(np.linalg.norm(a1 - a0) / 2.0))
                    for u in np.arange(m + 1) / m:
                        q0, q1 = a0 + (a1 - a0) * u, b0 + (b1 - b0) * u
                        p += [q0 + (q1 - q0) * t for t in (0, .33, .67)]
        for cell in rd.lanes.cells:
            if cell[2] == "void":
                continue
            q = [np.array([a, y, b]) for a, b, y in cell[3]]
            p += [q[0] * (1 - u - v) + q[1] * u + q[2] * v for u in (0, .33, .67, 1) for v in (0, .33, .67, 1) if u + v <= 1] if len(q) == 3 else \
                 [(q[0] * (1 - u) + q[1] * u) * (1 - v) + (q[3] * (1 - u) + q[2] * u) * v for u in (0, .33, .67, 1) for v in (0, .33, .67, 1)]
        p = np.array(p)
        i, j = (p[:, 0] - self.x0) / CELL, (p[:, 2] - self.z0) / CELL
        i0, j0 = i.astype(int), j.astype(int)
        u, v = i - i0, j - j0
        n = self.h.shape[1]
        at = np.stack([j0 * n + i0, j0 * n + i0 + 1, (j0 + 1) * n + i0, (j0 + 1) * n + i0 + 1], 1)
        w = np.stack([(1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v], 1)
        way, h = w / (w * w).sum(1, keepdims=True), self.h.ravel()
        for _ in range(60):                                    # each corner down by what the worst place near it asks for
            over = (h[at] * w).sum(1) - (p[:, 1] - BELOW)
            bad = over > .005
            if not bad.any():
                break
            down = np.zeros(h.shape)
            np.maximum.at(down, at[bad].ravel(), (way[bad] * over[bad, None]).ravel() * .8)
            h = h - down
        self.h = h.reshape(self.h.shape)

    # -- where the water is ------------------------------------------------

    def shore(self, X, Z, holes=True):
        """How far on land a place is; under 0 on the water, or in a sunken street."""
        x, z = X.ravel(), Z.ravel()
        f = np.full(x.shape, -1e9)
        for ring in self.land:
            f = np.maximum(f, inside(x, z, ring))
        for ring in self.water:
            f = np.minimum(f, -inside(x, z, ring))
        d, i = self.tree.query(np.stack([x, z], 1), k=1)
        f = np.maximum(f, self.on[i, 3] + self.on[i, 4] - d)           # a quay round every road
        for ring in self.trenches() + self.channels():
            f = np.minimum(f, -inside(x, z, ring))
        if holes:                                              # the open sewer, and where the road goes down to it
            for ring, _ in self.rd.holes:
                f = np.minimum(f, -inside(x, z, ring))
        return f.reshape(X.shape)

    def channels(self):
        """The water a pier's bridge goes over, quay walls at both its ends: outlines along the road."""
        rd, out = self.rd, []
        for name, a, z in rd.bridges:
            if name == "pier":
                edge = lambda x: [(rd.pos[s] + rd.flat[s] * x)[[0, 2]] for s in range(a + 1, z)]
                out.append(edge(-34) + edge(34)[::-1])
        return out

    def trenches(self):
        """The sunken street a jump goes over: its outline."""
        rd, out = self.rd, []
        for a, z, g in rd.gaps:
            lo, hi = (rd.pos[q] for q in (a, z))
            side = g.get("trench", [70, 70])
            r = unit(rd.flat[a] + rd.flat[z])
            out.append([(p + r * x)[[0, 2]] for p, x in ((lo, -side[0]), (hi, -side[0]), (hi, side[1]), (lo, side[1]))])
        for a, z, _ in rd.jumps2:                            # the dock between two lips
            r = unit(rd.flat[a] + rd.flat[z])
            out.append([(rd.second(q) + r * x)[[0, 2]] for q, x in ((a, -26), (z, -26), (z, 26), (a, 26))])
        return out

    # -- how high the land is ----------------------------------------------

    def height(self, X, Z, f):
        F = np.stack([X.ravel(), Z.ravel()], 1)
        at = lambda scale, seed: noise(np.stack([X, np.zeros(X.shape), Z], -1), scale, seed)
        far, near_i = self.tree.query(F, k=48)
        w = (far ** 2 + 30.0 ** 2) ** -1.8
        h = ((w * self.on[near_i, 1]).sum(1) / w.sum(1)).reshape(X.shape)
        d, half = far[:, 0].reshape(X.shape), self.on[near_i[:, 0], 3].reshape(X.shape)
        # The road's own height beside it: on the line between two slices, not in steps.
        two = 1 / (far[:, :3] + .05) ** 3
        own = ((two * self.on[near_i[:, :3], 1]).sum(1) / two.sum(1)).reshape(X.shape)
        past = d - half
        px, py = self.rd.pixel(X, Z)
        wild = self.wild(px, py)
        hill = (13 * at(170, 4) + 6 * at(60, 5) + 2.2 * at(21, 6)) * wild * smooth((past - 6) / 60)
        # The high land behind: north of it all.
        north = smooth((130 - py + 40 * at(420, 7)) / 260) * smooth((past - 90) / 300)
        h = h + hill + north * (90 + 95 * at(330, 8) + 40 * at(120, 9))
        h = np.maximum(h, 4.0)
        # Down to the shore: a cliff where the hill stands over the inlet, a quay by the city.
        steep = 1.05 + .9 * smooth((230 - py) / 60)
        ledge = 6 * at(28, 11) * smooth(h / 40)
        low = QUAY + np.maximum(f - 9 + ledge, 0) * steep
        low = np.where(wild > .5, np.maximum(low - 2.5, 2.0), low)
        h = np.minimum(h, low + smooth((14 - past) / 14) * 400)
        if self.head:                                         # a low rock, grass on it
            into = inside(X.ravel(), Z.ravel(), self.head).reshape(X.shape)
            h = np.where(into > 0, 1.9 + 6.4 * smooth(into / 24) + (.9 * at(19, 41) + .5 * at(9, 42)) * smooth(into / 8) * smooth((40 - into) / 22), h)
        for x, z, y, r, soft in self.pads:
            h = y + (h - y) * smooth((np.hypot(X - x, Z - z) - r) / soft)
        t = smooth((past + 1) / 15)
        h = own + (h - own) * t
        sunk = np.where(past < 7, .42, .42 - .30 * smooth((past - 7) / 10))
        return h - sunk

    def wild(self, px, py):
        """1 on the hill and out in the country, 0 in the city."""
        out = np.ones(np.shape(px))
        for ring in self.rd.spec["coast"]["city"]:
            out = np.minimum(out, 1 - smooth((inside(px, py, ring) + 8) / 16))
        if self.head:
            ring = [self.rd.pixel(*p) for p in self.head]
            out = np.where(inside(np.ravel(px), np.ravel(py), ring).reshape(np.shape(px)) > -1, 1.0, out)
        return out

    def ground(self, x, z):
        return ndimage.map_coordinates(self.h, [(np.atleast_1d(z) - self.z0) / CELL, (np.atleast_1d(x) - self.x0) / CELL], order=1, mode="nearest")

    def dry(self, x, z):
        return ndimage.map_coordinates(self.f, [(np.atleast_1d(z) - self.z0) / CELL, (np.atleast_1d(x) - self.x0) / CELL], order=1, mode="nearest")

    def road_gap(self, x, z):
        """How far a place is past the nearest road's pavement."""
        d, i = self.tree.query(np.stack([np.atleast_1d(x), np.atleast_1d(z)], 1), k=6)
        return (d - self.on[i, 3]).min(1)

    # -- the models --------------------------------------------------------

    def cut(self, X, Z, h, f, keep):
        """The grid's triangles on land, cut along the shore: corners (x, y, z), triangles, and the shore's pieces."""
        n = X.shape[1]
        P = np.stack([X, h, Z], -1).reshape(-1, 3)
        F = f.ravel()
        j, i = np.nonzero(keep)
        q = np.stack([j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i], 1)
        flip = np.abs(P[q[:, 0], 1] - P[q[:, 2], 1]) > np.abs(P[q[:, 1], 1] - P[q[:, 3], 1])
        t = np.where(flip[:, None], q[:, [0, 1, 3, 1, 2, 3]], q[:, [0, 1, 2, 0, 2, 3]]).reshape(-1, 3)
        dry = F[t] > 0
        whole = t[dry.all(1)]
        extra, tris, edges = [], [], []
        for tri, on in zip(t[dry.any(1) & ~dry.all(1)], dry[dry.any(1) & ~dry.all(1)]):
            ring, cut = [], []
            for a, b, oa, ob in zip(tri, np.roll(tri, -1), on, np.roll(on, -1)):
                if oa:
                    ring.append(P[a])
                if oa != ob:
                    k = F[a] / (F[a] - F[b])
                    c = P[a] + (P[b] - P[a]) * k
                    c[1] = P[a if oa else b][1]              # the quay's edge as high as the land behind it
                    ring.append(c)
                    cut.append(c)
            k = len(P) + len(extra)
            extra += ring
            tris += [(k, k + m, k + m + 1) for m in range(1, len(ring) - 1)]
            if len(cut) == 2:
                edges.append(cut)
        if extra:
            P = np.vstack([P, np.array(extra)])
            whole = np.vstack([whole, np.array(tris)])
        return P, whole, edges

    def light(self, h, cell):
        dz, dx = np.gradient(ndimage.gaussian_filter(h, .5), cell)
        n = unit(np.stack([-dx, np.ones_like(dx), -dz], -1))
        return n, np.clip(n @ base.SUN * 1.05 + .14, .12, 1)

    def write(self, folder, pictures, city, say=print):
        lines, total = [], 0
        coarse = np.meshgrid(np.arange(self.x0 - OUT, self.X.max() + OUT, COARSE), np.arange(self.z0 - OUT, self.Z.max() + OUT, COARSE))
        cf = self.shore(*coarse)
        ch = self.height(*coarse, cf)
        inner = (coarse[0] > self.x0) & (coarse[0] < self.X.max() - COARSE) & (coarse[1] > self.z0) & (coarse[1] < self.Z.max() - COARSE)
        edge = (coarse[0] > self.x0 - COARSE) & (coarse[0] < self.X.max() + COARSE) & (coarse[1] > self.z0 - COARSE) & (coarse[1] < self.Z.max() + COARSE)
        ch = np.where(edge, np.maximum(ch - 6, 1.5), ch)
        self.walls = []
        for name, (X, Z), h, f, cell, drawn, keep in (
                ("land", (self.X, self.Z), self.h, self.f, CELL, "2600 .62", np.ones(self.X.shape, bool)),
                ("beyond", coarse, ch, cf, COARSE, "6000 .70", ~inner)):
            n, shade = self.light(h, cell)
            px, py = self.rd.pixel(X, Z)
            wild = self.wild(px, py)
            if name == "land":                                 # a steep slope in the city is rock and grass, not concrete
                gz, gx = np.gradient(ndimage.gaussian_filter(h, 1.0), cell)
                steep = ndimage.gaussian_filter((np.hypot(gx, gz) > .42).astype(float), 1.2) > .45
                wild = np.where(steep & (h > 14) & (self.road_gap(X.ravel(), Z.ravel()).reshape(X.shape) > 26), 1.0, wild)
                for ring in self.rd.spec.get("extras", {}).get("groves", []):      # under a wood, grass
                    ring = [self.rd.pixel(*p) for p in ring]
                    wild = np.where(inside(np.ravel(px), np.ravel(py), ring).reshape(wild.shape) > -.5, 1.0, wild)
            keep = keep[:-1, :-1] & keep[1:, 1:]
            # The concrete and the grass do not end at a line: a strip of the city's cells is drawn with both (the renderer's
            # land shader), 1 at the hill and 0 MEET metres off; beside it neither has its steep picture, for both sides to match.
            grassy = wild[:-1, :-1] > .5
            near, flat = np.zeros(X.shape), np.ones(X.shape)
            if name == "land" and grassy.any() and not grassy.all():
                corner = lambda c: np.pad(c, ((0, 1), (0, 1))) | np.pad(c, ((1, 0), (0, 1))) | np.pad(c, ((0, 1), (1, 0))) | np.pad(c, ((1, 0), (1, 0)))
                to_hill = ndimage.distance_transform_edt(~corner(grassy)) * cell
                near = np.clip(1 - to_hill / MEET, 0, 1)
                to_city = ndimage.distance_transform_edt(~corner(~grassy)) * cell
                flat = np.where(corner(grassy), smooth(to_city / 8), smooth((to_hill - MEET) / 18))
            if name == "land":                                 # ... and from a road's grass verge
                rd = self.rd
                on = [s for s in range(rd.n) if rd.wild[s] > .5 and not rd.on_bridge[s] and not rd.gap[s] and rd.raise_[s] < .05]
                if on:
                    d, i = cKDTree(rd.pos[on][:, [0, 2]]).query(np.stack([X.ravel(), Z.ravel()], 1), distance_upper_bound=90)
                    wide = np.append([rd.wall[s] + rd.strip_most(s) for s in on], 0.0)
                    near = np.maximum(near, np.clip(1 - (d - wide[i] - 5).reshape(X.shape) / MEET, 0, 1))
            meets = ~grassy & (np.maximum.reduce([near[:-1, :-1], near[1:, :-1], near[:-1, 1:], near[1:, 1:]]) > 0)
            for j0 in range(0, keep.shape[0], CHUNK):
                for i0 in range(0, keep.shape[1], CHUNK):
                    sl = np.s_[j0:j0 + CHUNK + 1, i0:i0 + CHUNK + 1]
                    here, both = grassy[sl][:CHUNK, :CHUNK], meets[sl][:CHUNK, :CHUNK]
                    for kind, part in (("hill", here), ("city", ~here & ~both), ("meet", both)):
                        want = part & keep[j0:j0 + CHUNK, i0:i0 + CHUNK]
                        if not want.any() or f[sl].max() <= 0:
                            continue
                        P, t, edges = self.cut(X[sl], Z[sl], h[sl], f[sl], want)
                        if not len(t):
                            continue
                        self.walls += [(a, b, "city" if kind == "meet" else kind) for a, b in edges]
                        used, t = np.unique(t, return_inverse=True)
                        i, j = (P[:, 0] - X[0, 0]) / cell, (P[:, 2] - Z[0, 0]) / cell
                        look = lambda a: ndimage.map_coordinates(a, [j, i], order=1, mode="nearest")
                        nn = np.stack([look(n[..., 0]), look(n[..., 2])], 1) * look(flat)[:, None]
                        lit = look(shade)
                        if kind == "meet":                     # under 0: how near the grass is, in the red; green 31 says so
                            lit = -(np.round(np.clip(look(near), 0, 1) * 31) * 1024 + 31 * 32 + np.clip(lit, 0, 1) / 2)
                        p = P[used]
                        foot = np.round((p.min(0) + p.max(0)) / 24) * 12.0
                        v = np.concatenate([p - foot, nn[used], lit[used][:, None]], 1)
                        file = f"{name}_{kind}_{len(lines)}"
                        write_model(folder / f"{file}.nfm", v, t.reshape(-1, 3), pictures[kind], land=1)
                        lines.append(f"object {folder.name}/{file} {foot[0]:.1f} {foot[1]:.1f} {foot[2]:.1f} 0 1 {drawn}")
                        total += len(t.reshape(-1, 3))
        say(f"[LAND] {len(lines)} models of land, {total} triangles, {len(self.walls)} pieces of shore; heights {self.h[self.f > 0].min():.1f} to {self.h[self.f > 0].max():.0f} m")
        return lines

    def lumps(self):
        """It as things in the way of a look, in pieces: each one's middle and its triangles."""
        k = 3
        h = np.where(self.f > 0, self.h, -1.0)
        h = ndimage.minimum_filter(h, k)[::k, ::k] - .6
        P = np.stack([self.X[::k, ::k], h, self.Z[::k, ::k]], -1)
        out, size = [], 22
        for j in range(0, P.shape[0] - 1, size):
            for i in range(0, P.shape[1] - 1, size):
                q = P[j:j + size + 1, i:i + size + 1]
                a, b, c, d = (x.reshape(-1, 3) for x in (q[:-1, :-1], q[:-1, 1:], q[1:, 1:], q[1:, :-1]))
                out.append((q.reshape(-1, 3).mean(0), np.concatenate([np.stack([a, c, b], 1), np.stack([a, d, c], 1)]).astype(np.float32)))
        return out

    def picture(self, path, houses=()):
        """A map from above: the sea, the land by its height, the houses, the road."""
        k = 3
        n, shade = self.light(self.h, CELL)
        t = np.clip(self.h / 260, 0, 1)[..., None]
        px, py = self.rd.pixel(self.X, self.Z)
        w = self.wild(px, py)[..., None]
        rgb = ((np.array([176, 170, 160]) * (1 - w) + np.array([96, 124, 66]) * w) * (1 - t) + np.array([186, 170, 130]) * t) * (.40 + .72 * shade)[..., None]
        rgb = np.where(self.f[..., None] > 0, rgb, np.array([28, 92, 128]))
        im = Image.fromarray(np.clip(rgb[::-1], 0, 255).astype(np.uint8)).resize((self.h.shape[1] * k, self.h.shape[0] * k), Image.Resampling.BICUBIC)
        d, rd = ImageDraw.Draw(im), self.rd
        at = lambda p: ((p[0] - self.x0) / CELL * k, (self.h.shape[0] - 1 - (p[-1] - self.z0) / CELL) * k)
        for h in houses:
            c = {"bar": (240, 60, 170), "shed": (90, 120, 150)}.get(h.style, (int(min(255, 90 + h.storeys * 4)), 100, 70))
            d.polygon([at(p) for p in h.corners()], fill=c)
        for s in range(rd.n):
            e = (s + 1) % rd.n
            if rd.off[s] > 0 or rd.off[e] > 0:
                d.line([at(rd.second(s)), at(rd.second(e))], fill=(250, 60, 200) if rd.gap2[s] else (90, 90, 100), width=6)
            col = (250, 60, 200) if rd.gap[s] else (255, 255, 255) if rd.on_bridge[s] or rd.raise_[s] > .5 else (30, 30, 36)
            d.line([at(rd.pos[s]), at(rd.pos[e])], fill=col, width=7)
        for s in range(0, rd.n, 40):
            d.text(at(rd.pos[s] + rd.flat[s] * 40), f"{s} {rd.pos[s, 1]:.0f}", fill=(255, 255, 120))
        im.save(path)
