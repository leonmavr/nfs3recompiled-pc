"""Raceway #4's mountain: everything past the strip of land the game's own track has beside its road.

One height for every place (Mountain.height), taken from the roads round it: between two legs of the road it goes from
the one's height to the other's in steps of rock, past the last one down to the desert in the south and west and on as
high land in the north and east.  Round the road it is a fine grid (what no eye on the road sees is left out), beyond
that a coarse one out to the horizon.  desert_backdrop.py has the grid, its light and its models.
"""
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import cKDTree

import build_canyon_track as base
from build_canyon_track import NODES, noise
from desert_backdrop import Backdrop, fill, smooth, to_line

CELL, COARSE = 5.0, 34.0
ROUND, OUT = 330.0, 2600.0       # how far past the road each grid goes
STRATA = 30.0                    # a step of the rock
DESERT, PLATEAU = 12.0, 520.0


class Mountain(Backdrop):
    far, drawn = 2300, "2600 .52"
    games = 50                       # from one loop of the spiral the game leaves out others that are near: the mountain has their land too

    def __init__(self, track):
        rd = track.road
        lo, hi = rd.pos.min(0), rd.pos.max(0)
        self.rd = rd
        super().__init__(track, {"name": "near", "cell": CELL, "climate": "red",
                                 "from": [float(np.floor((lo[k] - ROUND) / CELL) * CELL) for k in (0, 2)],
                                 "to": [float(np.ceil((hi[k] + ROUND) / CELL) * CELL) for k in (0, 2)]})

    def road_land(self):
        rd, land = self.track.road, self.track.land
        g, m = np.zeros(self.X.shape), np.zeros(self.X.shape, bool)
        for s in range(rd.n):
            e = (s + 1) % rd.n
            if rd.on_bridge[s] or rd.on_bridge[e]:
                continue
            a, b = ([*land.nodes[0][q][::-1], *land.nodes[1][q]] for q in (s, e))
            for k in range(len(a) - 1):
                fill(g, m, (a[k], a[k + 1], b[k + 1]), self.x0, self.z0, self.cell)
                fill(g, m, (a[k], b[k + 1], b[k]), self.x0, self.z0, self.cell)
        self.game, self.known, self.over = g, m, []

    def height(self, X, Z):
        """The land where no road's is."""
        rd = self.rd
        at = lambda scale, seed, y=0.0: noise(np.stack([X, np.full(X.shape, y), Z], -1), scale, seed)
        q = np.nonzero(~rd.on_bridge)[0][::3]
        P, y = rd.pos[q][:, [0, 2]], rd.pos[q, 1]
        F = np.stack([X.ravel(), Z.ravel()], 1)
        near = cKDTree(rd.pos[~rd.on_bridge][:, [0, 2]]).query(F)[0].reshape(X.shape)
        self.near = near
        h = np.empty(len(F))
        for i in range(0, len(F), 20000):
            d2 = ((F[i:i + 20000, None] - P[None]) ** 2).sum(-1)
            w = (d2 + 45.0 ** 2) ** -1.9
            h[i:i + 20000] = (w * y).sum(1) / w.sum(1)
        h = h.reshape(X.shape)
        warp = 190 * at(620, 2) + 60 * at(210, 3)
        north = smooth((Z + warp - 760) / 760) * smooth((X + .6 * warp + 1050) / 560)
        out = DESERT + (PLATEAU - DESERT) * north
        gone = smooth((near + 26 * at(120, 12) - 80) / 330)
        gone = ndimage.gaussian_filter(gone, 60 / abs(X[0, 1] - X[0, 0]))      # no crease halfway between two roads
        h = h + (out - h) * gone * smooth((near - 40) / 60)
        h = h + (7 * at(150, 4) + 4 * at(52, 5)) * smooth((near - 40) / 60)
        # Tables of rock: in the desert far apart, on the high land its horizon.
        low = 1 - smooth((h - 90) / 120)
        butte = at(230, 7) + .35 * at(80, 8)
        tall = low * (62 + 46 * at(310, 9)) * (.62 * smooth((butte - .46) / .07) + .38 * smooth((butte - .60) / .05)) * smooth((near - 105) / 40)
        rim = smooth((Z - 1500 + .5 * warp) / 160) * smooth((near - 130) / 110) * north
        tall = np.maximum(tall, rim * (46 + 50 * smooth((butte + .15) / .1) + 34 * smooth((at(140, 10) - .1) / .12)))
        h = h + tall
        # The rock lies in steps, wherever it is steep.
        wander = .45 * at(90, 17) + .2 * at(31, 18)
        q = h / STRATA + wander
        step = STRATA * (np.floor(q) + smooth((q - np.floor(q) - .30) / .42) - wander)
        rocky = np.clip(np.hypot(*np.gradient(h, abs(X[0, 1] - X[0, 0]))) * 2.2 - .35, 0, 1)
        h = h + (step - h) * ndimage.gaussian_filter(rocky, 2) * .72 + 1.8 * at(14, 19) * rocky
        # The gorge the road comes in through, under its own two bridges.
        lows = [low_ for _, _, low_ in rd.decks]
        a, z = min(lows) - 14, max(lows) + 12
        line = [(rd.pos[s, 0], rd.pos[s, 2], rd.pos[s, 1]) for s in range(a - 10, z + 14, 3)]
        d, floor = to_line(X, Z, line)
        ends = np.minimum(1, np.minimum(np.hypot(X - line[0][0], Z - line[0][1]), np.hypot(X - line[-1][0], Z - line[-1][1])) / 90)
        d = np.maximum(d + (9 * at(47, 21) + 5 * at(19, 22)) * np.clip(d / 40, 0, 1) - 24, 0)
        t = d / 7.5
        wall = floor + 20 + STRATA * 1.25 * (np.floor(t) + smooth((t - np.floor(t)) / .55))
        h = np.minimum(h, wall + (1 - ends) * 400)
        for a, z, g in rd.gaps:                              # a jump's canyon goes on, to either side
            c = (a + z) // 2
            line = [(*(rd.pos[c] + rd.flat[c] * x)[[0, 2]], rd.pos[a, 1] - g["deep"] - (max(-x, 0) * .10 + max(x, 0) * .10)) for x in np.linspace(-260, 260, 9)]
            d, floor = to_line(X, Z, line)
            d = np.maximum(d + 6 * at(33, 23) - 13, 0)
            h = np.minimum(h, floor + 2 + d * 3.2)
        lk = self.track.land.lake
        if lk is not None:
            off = lk.outside(X, Z)
            h = np.where(off < 0, np.minimum(h, lk.level - np.minimum(-off * .22, 3.2)), np.where(off < 30, np.minimum(h, lk.level + .3 + off * .10 + np.maximum(off - 6, 0) ** 1.6 * .12), h))
            h = np.where((off >= 0) & (off < 22), np.maximum(h, lk.level + .4), h)
        return h

    def heights(self):
        X, Z, known, game, c = self.X, self.Z, self.known, self.game, self.cell
        away = ndimage.distance_transform_edt(~known) * c
        in_by = ndimage.distance_transform_edt(known) * c
        rim = known & (in_by <= c * 1.01)
        want = ~known & (away < 60)
        d, i = cKDTree(np.stack([X[rim], Z[rim]], 1)).query(np.stack([X[want], Z[want]], 1), k=12)
        w = 1 / (d + 1.5) ** 2.6
        h = self.height(X, Z)
        edge = h.copy()
        edge[want] = (w * game[rim][i]).sum(1) / w.sum(1)
        h = edge + (h - edge) * smooth(away / 26)
        for a, z, _ in self.rd.decks:                        # well under each bridge
            for s in range(a + 3, z - 2):
                p = self.rd.pos[s]
                h = np.where(np.hypot(X - p[0], Z - p[2]) < 15, np.minimum(h, p[1] - 6 - 4 * min(s - a - 2, z - s - 2)), h)
        under = ndimage.minimum_filter(np.where(known, game, 1e9), 3)
        flat = np.abs(ndimage.maximum_filter(np.where(known, game, -1e9), 3) - under) < 5
        sunk = np.where(flat & (in_by < 10), .35 + .12 * in_by, 1.6)
        sunk = np.where(self.near < 10.5, 2.8, sunk)         # clear under the far road (mexican_props.py), steep and leaning as it is
        self.h = np.where(known, np.minimum(under, game) - sunk, h)
        self.bare = np.zeros(X.shape, bool)
        self.away, self.tall = away, np.zeros(X.shape)

    def lumps(self):
        """It as things in the way of a look, in pieces: each one's middle, and its triangles."""
        k = 3
        h = ndimage.minimum_filter(self.h, k)[::k, ::k] - 1.5
        P = np.stack([self.X[::k, ::k], h, self.Z[::k, ::k]], -1)
        out, size = [], 26
        for j in range(0, P.shape[0] - 1, size):
            for i in range(0, P.shape[1] - 1, size):
                q = P[j:j + size + 1, i:i + size + 1]
                a, b, c, d = (x.reshape(-1, 3) for x in (q[:-1, :-1], q[:-1, 1:], q[1:, 1:], q[1:, :-1]))
                out.append((q.reshape(-1, 3).mean(0), np.concatenate([np.stack([a, c, b], 1), np.stack([a, d, c], 1)]).astype(np.float32)))
        return out

    def write(self, folder, name, pictures, say=print):
        lines = super().write(folder, name, pictures, say)
        return lines + Beyond(self).write(folder, "beyond", pictures, say)

    def picture(self, path):
        """A map of it from above, lit, the road on it."""
        n, shade = self.light()
        t = np.clip(self.h / 560, 0, 1)[..., None]
        rgb = (np.array([120, 62, 40]) * (1 - t) + np.array([236, 172, 128]) * t) * (.40 + .75 * shade)[..., None]
        im = Image.fromarray(np.clip(rgb[::-1], 0, 255).astype(np.uint8)).resize((self.h.shape[1] * 3, self.h.shape[0] * 3), Image.Resampling.BICUBIC)
        d, rd = ImageDraw.Draw(im), self.rd
        at = lambda p: ((p[0] - self.x0) / self.cell * 3, (self.h.shape[0] - 1 - (p[2] - self.z0) / self.cell) * 3)
        lk = self.track.land.lake
        if lk is not None:
            a = np.linspace(0, 6.28, 60)
            r = lk.radius(a)
            d.polygon([at((lk.at[0] + np.cos(x) * k, 0, lk.at[1] + np.sin(x) * k)) for x, k in zip(a, r)], fill=(60, 140, 190))
        for s in sorted(range(rd.n), key=lambda s: rd.pos[s, 1]):
            e = (s + 1) % rd.n
            col = (250, 60, 200) if rd.gap[s] else (255, 255, 255) if rd.on_bridge[s] else (35, 35, 40)
            d.line([at(rd.pos[s]), at(rd.pos[e])], fill=col, width=9)
            if rd.off[s] > 0 or rd.off[e] > 0:
                d.line([at(rd.second(s)), at(rd.second(e))], fill=(70, 70, 76), width=8)
        for s in range(0, rd.n, 50):
            d.text(at(rd.pos[s] + rd.flat[s] * 26), f"{s}\n{rd.pos[s, 1]:.0f} m", fill=(20, 20, 160))
        im.save(path)


class Beyond(Backdrop):
    """The same land out to the horizon, coarse, round the fine grid."""
    drawn = "5200 .52"

    def __init__(self, near):
        self.near, self.track = near, near.track
        self.cell = c = COARSE
        self.x0, self.z0 = near.x0 - OUT, near.z0 - OUT
        x1, z1 = near.X.max() + OUT, near.Z.max() + OUT
        self.X, self.Z = np.meshgrid(np.arange(self.x0, x1, c), np.arange(self.z0, z1, c))
        self.h = near.height(self.X, self.Z)
        inner = (self.X > near.x0 + c) & (self.X < near.X.max() - c) & (self.Z > near.z0 + c) & (self.Z < near.Z.max() - c)
        within = (self.X > near.x0 - c) & (self.X < near.X.max() + c) & (self.Z > near.z0 - c) & (self.Z < near.Z.max() + c)
        self.h[within] -= 9
        self.known, self.bare = np.zeros(self.X.shape, bool), np.zeros(self.X.shape, bool)
        self.game, self.away, self.show = self.h, np.zeros(self.X.shape), ~inner

    def seen(self):
        return self.show
