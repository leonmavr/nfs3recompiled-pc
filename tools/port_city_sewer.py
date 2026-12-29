"""Raceway #5's sewer (raceway_5.json, "sewer"): the road goes down through a cut, over the floor of an open concrete channel with
sloped sides, as Los Angeles' river has, and on under the city, a sloped side to drive on to its left and right; and comes up again.

  - Road: `lead` (a road led round corners, its steps short in the bends), `heights` (its height by places), `where` (which
    slices are under the city, how deep the others lie below the ground beside them, and the holes in the land over them);
  - what is seen: the walls and the roof, the mouths, the open channel with its water and its fall down the cliff;
  - the lines of water on the floor, slippery (ground.txt's "stream")."""
import math

import numpy as np
from scipy.interpolate import PchipInterpolator
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from build_canyon_track import UP, Thing, blur, unit
from desert_backdrop import smooth
from track_model import write_model

HIGH = 6.8                                 # m: the roof over the floor
EXIT = 3                                   # slices beside the way out whose walls are made here
SKIN = .45                                 # m: the walls beside the road stand so far past what is driven on


def spec(rd):
    return rd.spec.get("sewer")


def lead(P, a, z, corners):
    """The road from slice a to z round corners (x, z, radius): shorter steps in the bends, as many as there were."""
    from port_city_lanes import rounded
    q = rounded([(*P[a][[0, 2]], 0), *corners, (*P[z][[0, 2]], 0)], .25)
    n = len(q)
    f = np.gradient(q, axis=0)
    turn = np.abs(np.gradient(np.unwrap(np.arctan2(f[:, 1], f[:, 0])))) / .25      # 1/m
    dense = 1 + .75 * np.clip(blur(turn, 24) * 26, 0, 1)             # slices to a metre, of what a straight has
    own = np.linalg.norm(P[a] - P[a - 1])
    ends = np.minimum(np.arange(n), np.arange(n)[::-1]) * .25
    much = np.concatenate([[0], np.cumsum((dense[1:] + dense[:-1]) / 2)])
    for _ in range(12):                                              # and near its ends as the road's own
        k = (z - a) / much[-1]
        want = 1 / own * .25 / k
        t = smooth(ends / 45)
        much = np.concatenate([[0], np.cumsum(((want * (1 - t) + dense * t)[1:]))])
    at = np.interp(np.arange(z - a + 1) / (z - a) * much[-1], much, np.arange(n))
    out = np.zeros((z - a + 1, 3))
    out[:, 0], out[:, 2] = (np.interp(at, np.arange(n), q[:, k]) for k in (0, 1))
    out[:, 1] = np.linspace(P[a, 1], P[z, 1], z - a + 1)
    return out


def nearest(rd, p, a, z):
    return a + int(np.hypot(rd.pos[a:z + 1, 0] - p[0], rd.pos[a:z + 1, 2] - p[1]).argmin())


def heights(rd):
    """The road's height by places it goes through (x, z, height), between two slices; soft at both ends."""
    for h in rd.spec.get("heights", []):
        a, z = h["from"], h["to"]
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(rd.pos[a - 8:z + 9, [0, 2]], axis=0).T))])
        at = {k: float(rd.pos[k, 1]) for k in (*range(a - 8, a + 1, 2), *range(z, z + 9, 2))}
        at |= {nearest(rd, p, a, z): p[2] for p in h["at"]}
        k = np.array(sorted(at))
        y = PchipInterpolator(s[k - a + 8], [at[q] for q in k])(s)
        d = np.interp(np.arange(0, s[-1], 2.0), s, y)
        y2 = np.interp(s, np.arange(0, s[-1], 2.0), blur(d, 6))      # no kink in it
        i = np.arange(len(s))
        t = smooth(np.minimum(i, i[::-1]) / 10)
        rd.pos[a - 8:z + 9, 1] = y * (1 - t) + y2 * t


def where(rd):
    n, sp = rd.n, spec(rd)
    rd.covered, rd.sunk, rd.bank_up, rd.sewer_thin, rd.holes = np.zeros(n, bool), np.zeros(n), np.zeros(n), np.ones(n), []
    if not sp:
        return
    lo, hi = sp["slices"]
    a, z = (nearest(rd, p, lo, hi) for p in sp["mouths"])
    c0, c1 = (nearest(rd, p, lo, hi) for p in sp["cut"])
    rd.sewer = a, z
    rd.covered[a:z + 1] = True
    s = np.arange(n)
    k = sorted((nearest(rd, p, lo, hi), p[2]) for p in sp["ground"])
    ground = np.interp(s, [q[0] for q in k], [q[1] for q in k])
    rd.sunk[c0:c1 + 1] = np.maximum(ground - rd.pos[:, 1], 0)[c0:c1 + 1]
    rd.bank_up = smooth((s - a) / 4) * smooth((z - s) / 4)           # the sloped sides begin with the roof
    rd.sewer_thin = 1 - (1 - sp["wide"] / 2 / (rd.spec["road"]["half"] + rd.spec["road"]["shoulder"])) * smooth((s - a + 9) / 9) * smooth((z + 9 - s) / 9)
    print(f"[SEWER] under the city from slice {a} to {z}, {np.hypot(*np.diff(rd.pos[a:z + 1, [0, 2]], axis=0).T).sum():.0f} m; the cut from {c0} to {c1}; deepest {rd.sunk.max():.1f} m, "
          f"at its mouths {rd.sunk[a]:.1f} and {rd.sunk[z]:.1f} m")


def outline(rd, land):
    """The holes in the land, once the pavements are known: outline, and how low the walls go there."""
    sp = spec(rd)
    if not sp:
        return
    a, z = rd.sewer
    deep = [s for s in range(sp["slices"][0], sp["slices"][1]) if rd.sunk[s] > .8]
    parts = []
    for lo, hi in ((min(deep), a), (z, max(deep))):
        edge = [[(land.nodes[k][s][1] + (1 if k else -1) * rd.flat[s] * SKIN)[[0, 2]] for s in range(lo, hi + 1)] for k in (0, 1)]
        parts.append(Polygon(edge[0] + edge[1][::-1]).buffer(0))
    ch = sp["channel"]
    parts.append(Polygon([(ch["x"][0], ch["z"][0]), (ch["x"][1], ch["z"][0]), (ch["x"][1], ch["z"][1]), (ch["x"][0], ch["z"][1])]))
    whole = unary_union(parts)
    near = np.arange(sp["slices"][0], sp["slices"][1])

    def low(p):
        d = np.hypot(rd.pos[near, 0] - p[0], rd.pos[near, 2] - p[2])
        inside = ch["x"][0] - 1 < p[0] < ch["x"][1] + 1 and ch["z"][0] - 1 < p[2] < ch["z"][1] + 1
        return min(floor_at(rd, p[0]) - .5 if inside else 1e9, float(rd.pos[near[d.argmin()], 1]) - 1.0 if d.min() < 24 else 1e9, 1e8) if inside or d.min() < 60 else 0.0
    for g in (whole.geoms if hasattr(whole, "geoms") else [whole]):
        rd.holes.append(([tuple(q) for q in np.array(g.simplify(.05).exterior.coords)[:-1]], low))


def floor_at(rd, x):
    """The open channel's floor: it falls towards the sea."""
    ch = spec(rd)["channel"]
    return float(np.interp(x, ch["x"], ch["floor"]))


def dark(rd):
    """How dark it is by day on each slice: 0 in the open, 1 inside."""
    if not spec(rd):
        return np.zeros(rd.n)
    a, z = rd.sewer
    s = np.arange(rd.n)
    d = np.minimum(s - a, z - s)
    return np.where(d >= 0, .55 + .45 * smooth(d / 6), .0)


# ---------------------------------------------------------------------------
# What a car slips on
# ---------------------------------------------------------------------------
def streams(track, put):
    """Lines of water along the floor: ground.txt's "stream", a level for every two slices."""
    rd = track.road
    if not spec(rd):
        return
    a, z = rd.sewer
    blocks = track.texblocks
    for t0, t1, across, wide in spec(rd)["water"]:
        s0, s1 = (int(round(a + (z - a) * t)) for t in (t0, t1))
        for s in range(s0, s1):
            w = [wide / 2 * float(np.clip(min(k - s0, s1 - k) / 1.5, .12, 1)) for k in (s, s + 1)]
            line = lambda k, x: rd.pos[k] + rd.right[k] * x + rd.normal[k] * .035
            l0, r0, l1, r1 = line(s, across - w[0]), line(s, across + w[0]), line(s + 1, across - w[1]), line(s + 1, across + w[1])
            t = Thing(rd.pos[s])
            t.quad([l1, r1, r0, l0], blocks(track.own["puddle"], (0, 0, 1, 0, 1, 1, 0, 1), 4), .75, True)
            put(s, t)
            track.wet.append((float((l0[1] + r1[1]) / 2), [l0, l1, r1, r0]))


# ---------------------------------------------------------------------------
# What is seen
# ---------------------------------------------------------------------------
def build(track, folder, lines, say):
    rd = track.road
    if not spec(rd):
        return
    import port_city_details as details
    import port_city_props as props
    B = track.bins
    st = details.dress(track, B["paint"])
    near = details.dress(track, B["dark_paint"])
    tunnel(track, st, near, props)
    for s, way in zip(rd.sewer, (1, -1)):
        mouth(track, st, near, s, way)
    exit_walls(track, st)
    channel(track, folder, lines, st, near, details, props)
    say(f"[SEWER] {len(rd.holes)} holes in the land, {len(spec(rd)['water'])} lines of water")


def section(track, s, side):
    """A side's wall at a slice: where the sloped ground ends, the wall's top, the roof's edge."""
    rd = track.road
    sg = 1 if side else -1
    foot = track.land.nodes[side][s][1]
    y = float(rd.pos[s][1])
    o = sg * rd.flat[s]
    top = foot * [1, 0, 1] + o * .06 + UP * (y + HIGH - 1.0)
    return [foot - UP * .3 + o * .06, top, top - o * 1.3 + UP * 1.0]


def tunnel(track, st, near, props):
    """Upright walls over the slopes, a flat roof with bevelled edges and beams under it; pipes, and lamps in cages."""
    rd, B = track.road, track.bins
    a, z = rd.sewer
    shade = lambda s: .62 - .27 * float(smooth(min(s - a, z - s) / 5))
    for s in range(a, z):
        L0, L1, R0, R1 = section(track, s, 0), section(track, s + 1, 0), section(track, s, 1), section(track, s + 1, 1)
        h0, h1 = shade(s), shade(s + 1)
        for q0, q1, o in ((L0, L1, 1), (R0, R1, -1)):
            for i, dim in ((0, 1.0), (1, .8)):
                st.quad([q0[i], q1[i], q1[i + 1], q0[i + 1]], "stone", shade=(h0 * dim, h1 * dim, h1 * dim, h0 * dim), n=o * rd.flat[s])
        st.quad([L0[2], L1[2], R1[2], R0[2]], "stone", shade=(h0 * .72, h1 * .72, h1 * .72, h0 * .72), n=-UP)
        if s % 2 == 0 and s > a:                               # a beam, a column at each of its ends
            f = unit(rd.fwd[s] * [1, 0, 1])
            for i in range(2):
                for Q, o in ((L0, rd.flat[s]), (R0, -rd.flat[s])):
                    p, q = Q[i] + o * .22, Q[i + 1] + o * .22 - UP * (.3 if i else 0)
                    st.quad([p - f * .42, p + f * .42, q + f * .42, q - f * .42], "stone", shade=h0 * (1.12 if i == 0 else .9), n=o)
                    for e in (-1, 1):
                        st.quad([p + f * e * .42, p + f * e * .42 - o * .3, q + f * e * .42 - o * .3, q + f * e * .42], "stone", shade=h0 * .7, n=f * e)
            l, r = L0[2] - UP * .42, R0[2] - UP * .42
            st.quad([l - f * .42, l + f * .42, r + f * .42, r - f * .42], "stone", shade=h0 * .62, n=-UP)
            for e in (-1, 1):
                st.quad([l + f * e * .42, r + f * e * .42, r + f * e * .42 + UP * .5, l + f * e * .42 + UP * .5], "stone", shade=h0 * .8, n=f * e)
        for q0, q1, o, tone, h, r in ((L0, L1, rd.flat, "rust", .75, .17), (L0, L1, rd.flat, "steel", 1.2, .10), (R0, R1, -rd.flat, "steel", .85, .14)):
            b0, b1 = q0[1] + o[s] * .5 - UP * h, q1[1] + o[s + 1] * .5 - UP * h
            B["dark_paint"].tube([b0, b1], [r, r], tone, 8)
        if s % 4 == 2:                                         # lamps, by turns
            Q, o = (L0, rd.flat[s]) if s % 8 == 2 else (R0, -rd.flat[s])
            f = unit(rd.fwd[s] * [1, 0, 1])
            c = Q[1] + o * .55 - UP * .15 + f * 1.4
            p = B["dark_paint"]
            p.box(c - o * .12, f, o, (.34, .09), "dark", -.16, .16)
            c = c + o * .10
            a0, d0 = c - f * .30 - UP * .11, c + f * .30 - UP * .11
            p.quad([a0, d0, d0 + UP * .22, a0 + UP * .22], "lamp", shade=1.25)
            for e in (-.15, 0, .15):
                p.beam(c + f * e - UP * .16 + o * .05, c + f * e + UP * .16 + o * .05, .03, "black")
            tone = (255, 206, 140) if s % 16 < 8 else (170, 232, 150)      # some of them old and green
            props.spark(B["sewer_lights"], c + o * .12, 1.5, tone, 1.1)
            wall = Q[1] + o * .10 - UP * 1.3 + f * 1.4
            u, v, w, h = props.art_cell(tone)
            r = 2.4
            B["sewer_lights"].quad([wall - f * r - UP * r, wall + f * r - UP * r, wall + f * r + UP * r, wall - f * r + UP * r], ((u, v + h), (u + w, v + h), (u + w, v), (u, v)), .5)
            x = (1 if o @ rd.flat[s] < 0 else -1) * (rd.wall[s] - 2.0)
            props.pool(B["sewer_lights"], rd, s, x, 8.5, tone, .55, 1.2)
    print(f"[SEWER] {z - a} slices of tunnel, {2 * float(rd.wall[(a + z) // 2]):.1f} m of floor")


def at_mouth(rd, a, b):
    """Whether a piece of the land's edge runs across the way in or out."""
    p, way = (a + b) / 2, unit((b - a) * [1, 0, 1])
    for s in rd.sewer:
        d = (p - rd.pos[s]) * [1, 0, 1]
        if abs(d @ unit(rd.fwd[s] * [1, 0, 1])) < 3.5 and abs(d @ rd.flat[s]) < rd.wall[s] + rd.W[:, s].max() + .3 and abs(way @ rd.flat[s]) > .7:
            return True
    s = rd.sewer[1]                                            # beside the way out: exit_walls has its own there
    d = (p - rd.pos[s]) * [1, 0, 1]
    near = min(range(s, s + EXIT + 1), key=lambda k: abs((p - rd.pos[k]) @ rd.fwd[k]))
    far = (rd.pos[s + EXIT] - rd.pos[s]) @ unit(rd.fwd[s] * [1, 0, 1])
    across = abs((p - rd.pos[near]) @ rd.flat[near])
    return bool(-3.5 < d @ unit(rd.fwd[s] * [1, 0, 1]) < far and across < rd.wall[near] + rd.W[:, near].max() + 3)


def exit_walls(track, st):
    """The cut's walls next to the way out, where the sewer's sloped sides narrow to a pavement: the land's own edge is too coarse."""
    rd, z = track.road, track.road.sewer[1]
    for k, sg in ((0, -1), (1, 1)):
        at = [track.land.nodes[k][s][1] + sg * rd.flat[s] * SKIN for s in range(z, z + EXIT + 1)]
        at[-1] = at[-1] + unit(at[-1] - at[-2]) * .8
        top = [float(track.coast.ground(*(q + sg * rd.flat[z] * 2.5)[[0, 2]])[0]) + .15 for q in at]
        for i in range(EXIT):
            o = -sg * rd.flat[z + i]
            m = 3
            for j in range(m):
                y = lambda i, e: at[i][1] - 1 + (top[i] - at[i][1] + 1) * e / m
                P = lambda i, e: np.array([at[i][0], y(i, e), at[i][2]])
                st.quad([P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1)], "stone", n=o, shade=.86)
            a, b = (np.array([at[q][0], top[q], at[q][2]]) for q in (i, i + 1))
            st.quad([a, b, b - o * 5, a - o * 5], "stone", n=UP)


def ground_top(track, s):
    rd = track.road
    return float(rd.pos[s][1] + rd.sunk[s])


def mouth(track, st, near, s, way):
    """A mouth: the wall over and beside the opening, up past the ground, a coping on it, yellow and black round the opening."""
    rd = track.road
    f = unit(rd.fwd[s] * [1, 0, 1]) * way                      # into the sewer
    r = rd.flat[s]
    L, R = section(track, s, 0), section(track, s, 1)
    top = ground_top(track, s) + 1.0
    out = -f * .35
    far = [L[0] - r * (SKIN + .8), R[0] + r * (SKIN + .8)]
    P = lambda q, y=None: np.array([q[0], q[1] if y is None else y, q[2]]) + out
    n = -f
    for q, e in ((L, far[0]), (R, far[1])):
        st.quad([P(e, q[0][1] - 1.5), P(q[0], q[0][1] - 1.5), P(q[0], top), P(e, top)], "stone", n=n)
        st.quad([P(q[0], q[1][1]), P(q[2], q[2][1]), P(q[2], top), P(q[0], top)], "stone", n=n)
        near.quad([P(q[0]), P(q[0]) - out, P(q[1]) - out, P(q[1])], "stone", shade=.6, n=r)
        near.quad([P(q[1]), P(q[1]) - out, P(q[2]) - out, P(q[2])], "stone", shade=.5, n=-UP)
    st.quad([P(L[2]), P(R[2]), P(R[2], top), P(L[2], top)], "stone", n=n)
    near.quad([P(L[2]), P(L[2]) - out, P(R[2]) - out, P(R[2])], "stone", shade=.45, n=-UP)
    c, half = (far[0] + far[1]) / 2, float(np.linalg.norm((far[1] - far[0]) * [1, 0, 1])) / 2
    st.box(np.array([c[0], top, c[2]]) + out * .6, r, f, (half + .2, .45), "stone", 0, .35)
    sheet = track.bins["arrows"]                                # small red lights along its edge
    for i in range(7):
        q = P(L[2] + (R[2] - L[2]) * i / 6) + UP * .35 - f * .05
        sheet.quad([q - r * .14 - UP * .14, q + r * .14 - UP * .14, q + r * .14 + UP * .14, q - r * .14 + UP * .14], ((.25 + .5 * (i % 2), .25),) * 4, 1.6)


def channel(track, folder, lines, st, near, details, props):
    """The open channel: a flat floor with shallow water, two sloped sides, fences on its edges; a culvert at its landward end, the
    road over it on a low causeway with pipes through, and its water's way down the cliff."""
    rd, coast, B = track.road, track.coast, track.bins
    ch = spec(rd)["channel"]
    x0, x1 = ch["x"]
    z0, z1 = ch["z"]
    half = ch["flat"] / 2
    mid = (z0 + z1) / 2
    a, _ = rd.sewer
    on = [s for s in range(a - 14, a + 1) if z0 - 12 < rd.pos[s][2] < z1 + 14]
    edge = [np.array([(track.land.nodes[k][s][1] + (1 if k else -1) * rd.flat[s] * SKIN)[[2, 0]] for s in on]) for k in (0, 1)]
    edge = [e[e[:, 0].argsort()] for e in edge]
    side = [lambda z, e=e: float(np.interp(z, e[:, 0], e[:, 1])) for e in edge]
    west, east = (lambda z: min(side[0](z), side[1](z))), (lambda z: max(side[0](z), side[1](z)))
    over = lambda x, z: float(coast.ground(x, z)[0])
    P = lambda x, y, z: np.array([x, y, z])
    rows = [z0, mid - half, mid + half, z1]
    step = 9.0

    def spans(lo, hi):
        m = max(1, round((hi - lo) / step))
        return [(lo + (hi - lo) * i / m, lo + (hi - lo) * (i + 1) / m) for i in range(m)]
    deep = lambda q: .8 + 14 * float(smooth((q[0] - x1 + 34) / 12))      # its outer sides, where the cliff falls away beside it
    # Each part: its floor and its sides, up to the causeway's walls, whose place goes with z.
    for part, (lo, hi) in enumerate(((x0, None), (None, x1))):
        def X(t, z):
            u, v = (lo, west(z)) if part == 0 else (east(z), hi)
            return u + (v - u) * t
        m = max(1, round(((west(mid) - x0) if part == 0 else (x1 - east(mid))) / step))
        for i in range(m):
            t0, t1 = i / m, (i + 1) / m
            fl = lambda t, z: floor_at(rd, X(t, z))
            for q0, q1 in ((rows[1], mid), (mid, rows[2])):
                st.quad([P(X(t0, q0), fl(t0, q0), q0), P(X(t1, q0), fl(t1, q0), q0), P(X(t1, q1), fl(t1, q1), q1), P(X(t0, q1), fl(t0, q1), q1)], "stone", n=UP, shade=.74)
            for zf, zt, sg in ((rows[1], z0, -1), (rows[2], z1, 1)):
                out = P(0, 0, sg * 7.0)
                h = lambda t: over(X(t, zt), zt + sg * 2.5) + .12
                k = 3
                for j in range(k):
                    u0, u1 = j / k, (j + 1) / k
                    Q = lambda t, u: P(X(t, zf + (zt - zf) * u), fl(t, zf) + (h(t) - fl(t, zf)) * u, zf + (zt - zf) * u)
                    st.quad([Q(t0, u0), Q(t1, u0), Q(t1, u1), Q(t0, u1)], "stone", n=unit(P(0, 1.0, -sg * .7)), shade=.98)
                b0, b1 = P(X(t0, zt), h(t0), zt), P(X(t1, zt), h(t1), zt)
                st.quad([b0, b1, b1 + P(0, 0, sg * 1.6), b0 + P(0, 0, sg * 1.6)], "stone", n=UP)
                st.quad([b0 + P(0, 0, sg * 1.6), b1 + P(0, 0, sg * 1.6), b1 + P(0, -deep(b1), sg * 1.6), b0 + P(0, -deep(b0), sg * 1.6)], "stone", n=P(0, 0, sg))
                g = [b0 + (b1 - b0) * e + P(0, 0, sg * .8) for e in (0, .5, 1)]
                for q0, q1 in zip(g, g[1:]):
                    details.fence(track, q0, q1)
        # Its water: dark, a paler middle; the current's threads over it.
        for i in range(m):
            t0, t1 = i / m, (i + 1) / m
            for e0, e1, sh in ((-1, -.55, (.52, .40)), (-.55, .55, (.40, .40)), (.55, 1, (.40, .52))):
                wide = half * .74
                w = lambda t, e: P(X(t, mid), floor_at(rd, X(t, mid)) + .10, mid + e * wide * (1 + .10 * math.sin(X(t, mid) * .21 + e * 2)))
                near.quad([w(t0, e0), w(t1, e0), w(t1, e1), w(t0, e1)], "water", shade=(sh[0], sh[0], sh[1], sh[1]))
    flow(folder, "channel_flow", [P(x, floor_at(rd, x) + .14, mid) for x in np.linspace(x0, x1, 24)], half * .60, UP, 7.0, lines, .16)
    # The landward end: a wall with two round pipes.
    y0, y1 = floor_at(rd, x0), max(over(x0 - 3, z0), over(x0 - 3, z1), over(x0 - 3, mid)) + 1.0
    st.quad([P(x0 + .1, y0 - 1, z0), P(x0 + .1, y0 - 1, z1), P(x0 + .1, y1, z1), P(x0 + .1, y1, z0)], "stone", n=P(1, 0, 0))
    st.box(P(x0 - .3, y1, mid), P(0, 0, 1), P(1, 0, 0), ((z1 - z0) / 2, .6), "stone", 0, .3)
    for zc in (mid - half * .52, mid + half * .52):
        pipe(near, P(x0 + .12, y0 + 2.0, zc), P(1, 0, 0), 1.9)
    # The causeway: its two walls, pipes through them.
    for part, line, nx in ((0, west, -1), (1, east, 1)):
        zs = np.linspace(z0, z1, 13)
        for q0, q1 in zip(zs, zs[1:]):
            u, v = P(line(q0), 0, q0), P(line(q1), 0, q1)
            road = lambda z: float(rd.pos[on[int(np.abs([rd.pos[s][2] - z for s in on]).argmin())]][1])
            fl = min(floor_at(rd, u[0]), floor_at(rd, v[0])) - .6
            st.quad([u + UP * fl, v + UP * fl, v + UP * (road(q1) + .5), u + UP * (road(q0) + .5)], "stone", n=P(nx, 0, 0), shade=.86)
        for zc in (mid - half * .5, mid, mid + half * .5):
            pipe(near, P(line(zc) + nx * .14, floor_at(rd, line(zc)) + .75, zc), P(nx, 0, 0), .68)
    # Beside the causeway each bank ends in an upright wall down to the road.
    for sg, zt, zf in ((-1, z0, rows[1]), (1, z1, rows[2])):
        for line in (west, east):
            d = [(z, line(z)) for z in np.linspace(zf, zt, 5)]
            for (q0, u0), (q1, u1) in zip(d, d[1:]):
                hi = [floor_at(rd, u) + (over(u, zt + sg * 2.5) + .12 - floor_at(rd, u)) * abs(q - zf) / abs(zt - zf) for q, u in ((q0, u0), (q1, u1))]
                lo_ = floor_at(rd, u0) - .8
                st.quad([P(u0, lo_, q0), P(u1, lo_, q1), P(u1, hi[1], q1), P(u0, hi[0], q0)], "stone", shade=.80)
            o = P(-1 if line is west else 1, 0, 0)                 # a pier on the corner
            c = P(line(zt), 0, zt) + o * .62
            st.box(c, P(1, 0, 0), P(0, 0, 1), (.62, .8), "stone", floor_at(rd, c[0]) - 1, over(c[0] + o[0] * 1.5, zt + sg * 2.5) + .5)
    # The seaward end: a lip over the cliff, and the water's way down.
    y = floor_at(rd, x1)
    st.box(P(x1 + 1.2, y, mid), P(0, 0, 1), P(1, 0, 0), ((z1 - z0) / 2, 1.4), "stone", -16.0, 0)
    for zf, zt, sg in ((rows[1], z0, -1), (rows[2], z1, 1)):     # its banks' ends
        h, e = over(x1, zt + sg * 2.5) + .12, P(1, 0, 0)
        st.quad([P(x1, y - 16, zf), P(x1, y - 16, zt), P(x1, h, zt), P(x1, y, zf)], "stone", n=e)
        st.quad([P(x1, y - 16, zt), P(x1, y - 16, zt + sg * 1.6), P(x1, h, zt + sg * 1.6), P(x1, h, zt)], "stone", n=e)
    way = [P(x1 - .5, y + .16, mid), P(x1 + 2.6, y + .14, mid), P(x1 + 3.4, y - .6, mid)]
    x = x1 + 4.2
    v = -1.2
    while x < x1 + 140:
        g = max(over(x, mid), 0.0) + .35
        fall = way[-1][1] + v
        v -= 1.3
        if fall < g:
            fall, v = g, -1.0
        way.append(P(x, fall, mid))
        if coast.dry(x, mid)[0] < -1 and fall < 1.0 or fall <= .36:
            break
        x += .8 if v < -1.1 else 2.5
    if way[-1][1] > .2:
        way.append(P(way[-1][0] + .5, .05, mid))
    flow(folder, "channel_fall", way, half * .62, unit(P(.7, .7, 0)), 1.6, lines, 1.0, .35)


def pipe(p, c, n, r):
    """A round pipe's mouth in a wall: its rim and the dark in it."""
    x = unit(np.cross(UP, n))
    k = 20
    ring = [x * math.cos(q) + UP * math.sin(q) for q in np.linspace(0, 2 * math.pi, k + 1)]
    for i in range(k):
        u, v = ring[i], ring[i + 1]
        p.quad([c + u * r, c + v * r, c + v * r * 1.16, c + u * r * 1.16], "stone", n=n)
        p.quad([c + n * .22 + u * r, c + n * .22 + v * r, c + n * .22 + v * r * 1.16, c + n * .22 + u * r * 1.16], "stone", n=n)
        p.quad([c + u * r * 1.16, c + v * r * 1.16, c + n * .22 + v * r * 1.16, c + n * .22 + u * r * 1.16], "stone", n=unit(u + v))
        p.quad([c + u * r, c + v * r, c + n * .22 + v * r, c + n * .22 + u * r], "stone", shade=.5)
        p.quad([c, c + u * r, c + v * r, c + v * r], "black", shade=.35, n=n)


def flow(folder, name, way, half, n, seconds, lines, strong, spread=0.0):
    """Running water along a line of places, so wide to each side (the fountain's picture runs along it)."""
    way = np.array(way)
    foot = np.round(way.mean(0))
    across = 5
    v, t, down = [], [], 0.0
    for i, q in enumerate(way):
        if i:
            down += float(np.linalg.norm(q - way[i - 1])) / 7.0
        d = unit((way[min(i + 1, len(way) - 1)] - way[max(i - 1, 0)]) * [1, 0, 1] + np.array([1e-6, 0, 0]))
        r = np.array([d[2], 0, -d[0]])
        w = half * (1 + spread * i / len(way))
        for j in range(across):
            e = j / (across - 1) * 2 - 1
            v.append((*(q + r * e * w - foot), e * w / 5, down, strong * (1.0 if abs(e) < 1 else .55)))
    for i in range(len(way) - 1):
        for j in range(across - 1):
            k = i * across + j
            t += [(k, k + 1, k + across + 1), (k, k + across + 1, k + across)]
    write_model(folder / f"{name}.nfm", v, t, ("waterfall.png",), land=3, seconds=seconds)
    lines.append(f"object {folder.name}/{name} {foot[0]:.1f} {foot[1]:.1f} {foot[2]:.1f} 0 1 1200 .8")
