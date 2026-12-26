"""Raceway #3's land past its road: the valleys, the tall rock, the gorges its streams run off through.

The game keeps no more track than fits its memory and draws none of it past 500 m, so what lies beyond a side's
ridge is one land of the renderer's own (build_desert_track.py writes it, props.txt places it): a height for every
few metres, taken from the road's land where that is -- a little under it, so that it is what is seen where the game's
own is not drawn any more -- and running on from its edge.  What no eye on the road can see is left out.
"""
import math

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

import build_canyon_track as base
from build_canyon_track import NODES, PER_BLOCK, noise, unit
from track_model import write_model

CHUNK = 48                       # cells a model
EYE = 3.4


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def fill(grid, mask, tri, x0, z0, cell):
    """One triangle's heights into the grid, the highest where two lie over each other."""
    a, b, c = tri
    i0, i1 = (int(np.floor((f(a[0], b[0], c[0]) - x0) / cell)) + k for f, k in ((min, 0), (max, 1)))
    j0, j1 = (int(np.floor((f(a[2], b[2], c[2]) - z0) / cell)) + k for f, k in ((min, 0), (max, 1)))
    i0, j0, i1, j1 = max(i0, 0), max(j0, 0), min(i1, grid.shape[1] - 1), min(j1, grid.shape[0] - 1)
    if i0 > i1 or j0 > j1:
        return
    area = (b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])
    if abs(area) < 1e-6:
        return
    X, Z = np.meshgrid(x0 + cell * np.arange(i0, i1 + 1), z0 + cell * np.arange(j0, j1 + 1))
    w1 = ((X - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (Z - a[2])) / area
    w2 = ((b[0] - a[0]) * (Z - a[2]) - (X - a[0]) * (b[2] - a[2])) / area
    ok = (w1 >= -1e-3) & (w2 >= -1e-3) & (w1 + w2 <= 1.001)
    if not ok.any():
        return
    y = a[1] + w1 * (b[1] - a[1]) + w2 * (c[1] - a[1])
    g, m = grid[j0:j1 + 1, i0:i1 + 1], mask[j0:j1 + 1, i0:i1 + 1]
    g[ok] = np.where(m[ok], np.maximum(g[ok], y[ok]), y[ok])
    m[ok] = True


def to_line(x, z, line):
    """How far each point is from a line of points (x, z, value), and the line's value there."""
    best, value = np.full(x.shape, 1e9), np.zeros(x.shape)
    for (ax, az, av), (bx, bz, bv) in zip(line, line[1:]):
        dx, dz = bx - ax, bz - az
        t = np.clip(((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz), 0, 1)
        d = np.hypot(x - ax - t * dx, z - az - t * dz)
        value = np.where(d < best, av + t * (bv - av), value)
        best = np.minimum(best, d)
    return best, value


def inside(x, z, ring):
    """How far each point is inside a ring of points (under 0: outside)."""
    ring = [tuple(p[:2]) for p in ring]
    d = to_line(x, z, [(*p, 0) for p in ring + ring[:1]])[0]
    into = np.zeros(x.shape, bool)
    for (ax, az), (bx, bz) in zip(ring, ring[1:] + ring[:1]):
        into ^= ((az > z) != (bz > z)) & (x < (bx - ax) * (z - az) / (bz - az + 1e-12) + ax)
    return np.where(into, d, -d)


class Backdrop:
    far, drawn = 1250, "1500 .52"   # how far an eye looks for it; props.txt's: how far it is drawn, the most the haze takes of it

    games = 415                      # metres: nearer than this the game draws its own land

    def __init__(self, track, spec):
        self.track, self.spec = track, spec
        self.cell = c = spec.get("cell", 4.0)
        self.x0, self.z0 = spec["from"]
        nx, nz = (int((b - a) / c) + 1 for a, b in zip(spec["from"], spec["to"]))
        self.X, self.Z = np.meshgrid(self.x0 + c * np.arange(nx), self.z0 + c * np.arange(nz))
        self.road_land()
        self.heights()

    def at(self, scale, seed, y=0.0):
        return noise(np.stack([self.X, np.broadcast_to(y, self.X.shape), self.Z], -1), scale, seed)

    def road_land(self):
        """The game's own land as heights, and where it is."""
        tr = self.track
        rd, land = tr.road, tr.land
        g, m = np.zeros(self.X.shape), np.zeros(self.X.shape, bool)
        self.tube = np.zeros(self.X.shape, bool)
        x1, z1 = self.X.max(), self.Z.max()
        self.over = []                                        # the tunnels' ways: the land goes over them
        for s in range(rd.n):
            e = (s + 1) % rd.n
            p = rd.pos[s]
            if not (self.x0 - 200 < p[0] < x1 + 200 and self.z0 - 200 < p[2] < z1 + 200):
                continue
            if tr.cover(s // PER_BLOCK) == 1:
                first, last = tr.run_of(s // PER_BLOCK)
                if min(s - first, last - s) >= 4:
                    self.over += [rd.pos[s], rd.second(s)]
                continue
            L, R = land.nodes[0], land.nodes[1]
            row = lambda q: [*L[q][::-1], *R[q]]
            a, b = row(s), row(e)
            if rd.on_bridge[s] or rd.on_bridge[e]:            # under the deck, the canyon
                k = NODES
                for r in (a, b):
                    low, high = min(q[1] for q in r[k - 3:k]), min(q[1] for q in r[k:k + 3])
                    for i, y in ((k - 2, low), (k - 1, low), (k, high), (k + 1, high)):
                        r[i] = r[i] * [1, 0, 1] + [0, y, 0]
            for k in range(len(a) - 1):
                fill(g, m, (a[k], a[k + 1], b[k + 1]), self.x0, self.z0, self.cell)
                fill(g, m, (a[k], b[k + 1], b[k]), self.x0, self.z0, self.cell)
        self.game, self.known = g, ndimage.binary_closing(m, iterations=1) & m
        self.known = m

    def heights(self):
        spec, X, Z, known, game = self.spec, self.X, self.Z, self.known, self.game
        out_by = ndimage.distance_transform_edt(~known) * self.cell
        in_by = ndimage.distance_transform_edt(known) * self.cell
        rim = known & (in_by <= self.cell * 1.01)
        P = np.stack([X[rim], Z[rim]], 1)
        H = game[rim]
        if self.over:
            q = np.array(self.over)
            P, H = np.vstack([P, q[:, [0, 2]]]), np.concatenate([H, q[:, 1] + 27.0])
        tree = cKDTree(P)
        want = ~known
        d, i = tree.query(np.stack([X[want], Z[want]], 1), k=20)
        w = 1 / (d + 1.5) ** 2.4
        edge = np.zeros(X.shape)
        edge[want] = (w * H[i]).sum(1) / w.sum(1)
        over = np.full(X.shape, 1e9)
        if self.over:
            over = cKDTree(np.array(self.over)[:, [0, 2]]).query(np.stack([X.ravel(), Z.ravel()], 1))[0].reshape(X.shape)
        away = np.minimum(out_by, over)
        # The land runs on: as high over the roads round it as their ridges are, higher and lower by degrees.
        rd = self.track.road
        q = np.arange(0, rd.n, 6)
        near = 1 / (np.hypot(X[..., None] - rd.pos[q, 0], Z[..., None] - rd.pos[q, 2]) + 60) ** 3
        h = (near * rd.pos[q, 1]).sum(-1) / near.sum(-1) + 23 + 9 * self.at(140, 3) + 4 * self.at(47, 4) + 1.5 * self.at(17, 8)
        # The valleys' floors, their walls up to it.
        warp = 20 * self.at(104, 9) + 12 * self.at(48, 5) + 6 * self.at(21, 6)
        for v in spec.get("valleys", []):
            off, floor = to_line(X, Z, v["line"])
            half = to_line(X, Z, [(*p[:2], r) for p, r in zip(v["line"], v["half"])])[1]
            off = off - half
            if "floor" in v:
                off = np.minimum(off, -inside(X, Z, v["floor"]))
            t = off + warp * v.get("wander", 1.0) * np.clip(1 + off / 30, 0, 1)
            t = np.maximum(t, 0)
            wall = floor + .10 * np.minimum(t, 14) + .8 * self.at(26, 7) + v.get("steep", 2.0) * np.maximum(t - 14 * v.get("foot", 1.0), 0)
            h = np.minimum(h, wall)
        # The tall rock: straight up from the ridge, in steps, its top broken.
        tall = np.zeros(X.shape)
        for f in spec.get("rocks", []):
            r = inside(X, Z, f["ring"]) + 15 * self.at(47, 11) + 8 * self.at(19, 12)
            r = np.minimum(r, away * .85 + 5 * self.at(24, 13) - 1)
            top = f["high"] * (.84 + .36 * self.at(74, 15) + .22 * self.at(31, 16))
            tall = np.maximum(tall, top * (.60 * smooth(r / 13) + .28 * smooth((r - 17) / 9) + .12 * smooth((r - 32) / 8)))
        ledge = 11.0
        q = (h + tall) / ledge + .35 * self.at(60, 17)
        step = ledge * (np.floor(q) + smooth((q - np.floor(q) - .25) / .5) - .35 * self.at(60, 17))
        rocky = np.clip(tall / 14, 0, 1)
        h = h + tall
        h = h + (step - h) * rocky * .38 + rocky * (1.6 * self.at(13, 18) + 1.0 * self.at(8, 19))
        blend = smooth(away / np.where(tall > 1, 8.0, 34.0))
        h = edge + (h - edge) * blend
        for v in spec.get("valleys", []):                     # a stream's bed, from the road's own land on
            if v.get("stream"):
                (ax, az, ay), (bx, bz, by) = v["line"][:2]
                k = 30 / math.hypot(bx - ax, bz - az)
                d, bed = to_line(X, Z, [(ax - (bx - ax) * k, az - (bz - az) * k, ay + 1.0), *v["line"]])
                h = np.minimum(h, bed + .5 * np.maximum(d - 9, 0) + .15 * np.maximum(d - 9, 0) ** 1.5)
        if self.over:                                         # never into a tunnel
            road = np.array(self.over)
            y = road[cKDTree(road[:, [0, 2]]).query(np.stack([X.ravel(), Z.ravel()], 1))[1], 1].reshape(X.shape)
            h = np.where(over < 24, np.maximum(h, y + 17), h)
        under = ndimage.minimum_filter(np.where(known, game, 1e9), 3)
        flat = np.abs(ndimage.maximum_filter(np.where(known, game, -1e9), 3) - under) < 5
        sunk = np.where(flat & (in_by < 10), .2 + .10 * in_by, 1.2)
        self.h = np.where(known, np.minimum(under, game) - sunk, h)
        # No land at all where a tunnel's mouth is: its portal stands there.
        self.bare = np.zeros(X.shape, bool)
        rd, tr = self.track.road, self.track
        for b in range(tr.count):
            if tr.cover(b) == 1:
                for s in range(b * PER_BLOCK, b * PER_BLOCK + PER_BLOCK):
                    first, last = tr.run_of(b)
                    if min(s - first, last - s) < 4:
                        for m in (rd.pos[s], rd.second(s)):
                            self.bare |= np.hypot(X - m[0], Z - m[2]) < 13
        self.away, self.tall = away, tall

    def seen(self):
        """What the road's eyes see of it: rays all round from every fourth slice, over the land as it is with the game's."""
        rd, c = self.track.road, self.cell
        top = np.where(self.known, np.maximum(self.game, self.h), self.h)
        nz, nx = top.shape
        ang = np.radians(np.arange(0, 360, .45))
        dist = np.arange(c, self.far, c * .9)
        seen = np.zeros(top.shape, bool)
        s = np.arange(0, rd.n, 4)
        eyes = [(rd.pos[k], EYE) for k in s if not rd.in_tunnel[k]] + [(rd.pos[k] + sg * rd.flat[k] * (rd.out[i][k] + self.track.land.strip[i][k] - 2), 2.6)
                for k in s[::2] for i, sg in ((0, -1), (1, 1)) if not rd.in_tunnel[k] and self.track.land.strip[i][k] > 12] + [
                (rd.pos[k], 9.0) for a, z, _ in rd.gaps for k in range(a - 6, z + 10, 4)]
        for p, up in eyes:
            i = np.round((p[0] + np.outer(np.cos(ang), dist) - self.x0) / c).astype(int)
            j = np.round((p[2] + np.outer(np.sin(ang), dist) - self.z0) / c).astype(int)
            ok = (i >= 0) & (j >= 0) & (i < nx) & (j < nz)
            if not ok.any():
                continue
            y = np.where(ok, top[np.clip(j, 0, nz - 1), np.clip(i, 0, nx - 1)], -99)
            rise = (y - p[1] - up) / dist
            most = np.maximum.accumulate(rise, 1)
            hit = ok & (rise >= most - 2.5 / dist)
            hit &= ~self.known[np.clip(j, 0, nz - 1), np.clip(i, 0, nx - 1)] | (dist > self.games)[None]
            seen[j[hit], i[hit]] = True
        return ndimage.binary_dilation(seen, iterations=3)

    def light(self):
        c = self.cell
        dz, dx = np.gradient(ndimage.gaussian_filter(self.h, .6), c)
        n = unit(np.stack([-dx, np.ones_like(dx), -dz], -1))
        top = np.where(self.known, np.maximum(self.game, self.h), self.h)
        over = np.full(top.shape, -9.0)
        flat = math.hypot(base.SUN[0], base.SUN[2])
        for k in np.arange(1.5, 60, 1.5):
            q = ndimage.map_coordinates(top, [np.arange(top.shape[0])[:, None] + k * base.SUN[2] / flat + 0 * top, np.arange(top.shape[1])[None] + k * base.SUN[0] / flat + 0 * top], order=1, mode="nearest")
            over = np.maximum(over, q - top - k * c * base.SUN[1] / flat)
        open_ = 1 - np.clip(over / 5 + .5, 0, 1)
        shade = np.clip(n @ base.SUN * 1.05 + .12, .08, 1) * (.18 + .82 * open_)
        hollow = np.clip((ndimage.gaussian_filter(self.h, 3) - self.h) / 9, 0, .35)
        return n, np.clip(ndimage.gaussian_filter(shade, .6) * (1 - hollow), 0, 1)

    def write(self, folder, name, pictures, say=print):
        """The models, and props.txt's line of each."""
        c = self.cell
        n, shade = self.light()
        keep = self.seen() & ~self.bare
        P = np.stack([self.X, self.h, self.Z], -1)
        wild = np.clip(self.away / 14, 0, 1) * np.clip(1.3 * (1 - n[..., 1]) + .25, 0, 1) * ~self.known      # its cliffs go in and out
        P[..., 0] += 1.7 * wild * noise(P, 11.0, 31)
        P[..., 2] += 1.7 * wild * noise(P, 11.0, 32)
        # The normals again from the corners as they are now.
        du, dv = np.gradient(P, axis=1), np.gradient(P, axis=0)
        nn = unit(np.cross(dv, du))
        nn = np.where(nn[..., 1:2] < 0, -nn, nn)
        cells = keep[:-1, :-1] | keep[1:, :-1] | keep[:-1, 1:] | keep[1:, 1:]
        bare = self.bare
        cells &= ~(bare[:-1, :-1] | bare[1:, :-1] | bare[:-1, 1:] | bare[1:, 1:])
        lines, total = [], 0
        for j0 in range(0, cells.shape[0], CHUNK):
            for i0 in range(0, cells.shape[1], CHUNK):
                part = cells[j0:j0 + CHUNK, i0:i0 + CHUNK]
                if not part.any():
                    continue
                j, i = np.nonzero(part)
                j, i = j + j0, i + i0
                q = np.stack([j * P.shape[1] + i, j * P.shape[1] + i + 1, (j + 1) * P.shape[1] + i + 1, (j + 1) * P.shape[1] + i], 1)
                flip = np.abs(self.h[j, i] - self.h[j + 1, i + 1]) > np.abs(self.h[j, i + 1] - self.h[j + 1, i])
                t = np.where(flip[:, None], q[:, [0, 1, 3, 1, 2, 3]], q[:, [0, 1, 2, 0, 2, 3]]).reshape(-1, 3)
                used, t = np.unique(t, return_inverse=True)
                p = P.reshape(-1, 3)[used]
                foot = np.round((p.min(0) + p.max(0)) / 24) * 12.0
                v = np.concatenate([p - foot, nn.reshape(-1, 3)[used][:, [0, 2]], shade.reshape(-1, 1)[used]], 1)
                file = f"{name}_{len(lines)}"
                write_model(folder / f"{file}.nfm", v, t.reshape(-1, 3), pictures, land=True)
                lines.append(f"object {folder.name}/{file} {foot[0]:.1f} {foot[1]:.1f} {foot[2]:.1f} 0 1 {self.drawn}")
                total += len(t.reshape(-1, 3))
        say(f"[LAND] {name}: {len(lines)} models, {total} triangles; heights {self.h.min():.0f} to {self.h.max():.0f} m")
        return lines

    def ground(self, x, z):
        return float(ndimage.map_coordinates(self.h, [[(z - self.z0) / self.cell], [(x - self.x0) / self.cell]], order=1)[0])

    def picture(self, path):
        """Its heights from above, lit: to look at."""
        from PIL import Image
        n, shade = self.light()
        t = np.clip((self.h + 20) / 140, 0, 1)
        rgb = np.stack([120 + 110 * t, 105 + 90 * t, 80 + 80 * t], -1) * (.35 + .65 * shade)[..., None]
        rgb = np.where(self.known[..., None], rgb * [.8, .9, 1.15], rgb)
        rgb = np.where(self.seen()[..., None], rgb, rgb * .55)
        Image.fromarray(np.clip(rgb[::-1], 0, 255).astype(np.uint8)).resize((self.h.shape[1] * 2, self.h.shape[0] * 2)).save(path)
