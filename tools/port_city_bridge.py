"""Raceway #5's highway bridge that is not finished (raceway_5.json, a lane with a "deck"): a lane of its own (port_city_lanes.py)
from where the road parts, up, straight on over the cliff's foot and the sea with a gap in the middle to jump, and down into the city.

  - `profile`: its height along it; a low ramp to each lip of the gap;
  - `leaps`: ground.txt's "leap", a jump that is not on the road's own nodes: a car that falls is put back on the road before it;
  - `boards`: a big board across it before the gap, one for each way, in panels that break ("smash");
  - what carries it: a box of concrete, round pillars down into the rock or the sea, and what builders leave about."""
import math

import numpy as np

from build_canyon_track import PER_BLOCK, UP, Thing, blur, unit

SEA_BED = -2.6                             # as build_port_city_track.SEA_BED
DEEP = 2.4                                 # m: the deck's body
PANELS, BOARD = 4, (5.3, .9, 5.6)          # of a board: how many, each one's width, its foot and top over the deck
GRAVITY = 9.81


def along(ln, p):
    """How far along a lane a place is, m."""
    return float(ln.at[int(np.hypot(*(ln.mid - np.array(p)).T).argmin())])


def profile(ln, inside, edges_):
    """edges_: of each rung how far the road's edge is, and how high.  Beside the road, where its quads are led to that edge's height
    (port_city_lanes.SOFT), it is as high as the edge already: its own slope and the leading together were a step."""
    d = ln.spec["deck"]
    out = np.nonzero(~inside)[0]
    i0, i1 = out[0] - 1, out[-1] + 1                          # the last rung on the road, the first on it again
    t0, t1 = ln.at[i0], ln.at[i1]
    mid = len(inside) // 2
    by = np.array([not a and d_ < 11 for a, (d_, _) in zip(inside, edges_)])
    ln.y = np.where(by, [h for _, h in edges_], ln.y)
    b0 = max([i0] + [i for i in np.nonzero(by)[0] if i < mid])
    b1 = min([i1] + [i for i in np.nonzero(by)[0] if i > mid])
    s0, s1 = ln.at[b0], ln.at[b1]                             # where its own slope begins and ends
    f0, f1 = (along(ln, p) for p in d["flat"])
    t = np.arange(0, ln.at[-1] + .5, .5)
    road = np.interp(t, ln.at, ln.y)
    y = np.where((t <= s0) | (t >= s1), road, np.interp(t, [s0, f0, f1, s1], [np.interp(s0, t, road), d["high"], d["high"], np.interp(s1, t, road)]))
    y = blur(np.concatenate([np.full(200, y[0]), y, np.full(200, y[-1])]), 14)[200:-200]
    lips = [ln.at[k] for k in ln.gap]
    high, long = d["kick"]
    for lip, way in zip(lips, (-1, 1)):
        run = way * (t - lip)
        y = y + np.where(run >= 0, high * np.clip(1 - run / long, 0, 1) ** 2, 0)
    ln.y = np.where(inside, ln.y, np.interp(ln.at, t, y))
    g = np.gradient(y, t)
    ln.land = (ln.at < t0 + d["land"][0]) | (ln.at > t1 - d["land"][1])
    ln.leave, ln.join, ln.lips = t0, t1, lips
    ln.rise = 2 * high / long
    on = (t > t0 + 12) & (t < lips[0] - long)
    down = (t > lips[1] + long) & (t < t1 - 12)
    print(f"[BRIDGE] {ln.at[-1]:.0f} m; on its own from {t0:.0f} to {t1:.0f}, flat {f0:.0f} to {f1:.0f}, its gap {lips[0]:.0f} to {lips[1]:.0f}; "
          f"height {ln.y[i0]:.1f}, {d['high']}, {ln.y[i1]:.1f}; steepest up {g[on].max():.1%}, down {g[down].min():.1%}; clears at {clears(ln):.1f} m/s")


def clears(ln):
    """The speed that brings a car over the gap: lip to lip and its own length."""
    want = ln.lips[1] - ln.lips[0] + 2.5
    return math.sqrt(want * GRAVITY / (2 * ln.rise))


def leaps(track):
    out = []
    for ln in track.road.lanes.decks:
        (x0, z0), (x1, z1) = (ln.mid[k] for k in ln.gap)
        level = float(min(ln.y[k] for k in ln.gap))
        a, z = ln.spec["deck"]["again"]
        out.append(f"leap {level:.2f} {x0:.2f} {z0:.2f} {x1:.2f} {z1:.2f} {ln.cols[-1] + .5:.1f} {level - SEA_BED:.1f} {clears(ln):.1f} {ln.rise:.3f} {a} {z}")
    return out


def eyes(track):
    """Where its blocks are looked at from: along it, and in the air."""
    out = []
    for ln in track.road.lanes.decks:
        for i in range(0, len(ln.mid) - 1):
            if ln.gap[0] < i < ln.gap[1] and i % 2:
                continue
            s = ln.owner((i + .5) / (len(ln.mid) - 1))
            y = ln.y[i] if not ln.gap[0] < i < ln.gap[1] else ln.y[ln.gap[0]]
            out += [(s, np.array([ln.mid[i][0], y + h, ln.mid[i][1]]), 0.0) for h in (1.5, 4.0)]
    return out


def place(ln, t):
    """A place on it: its middle, its way, its right."""
    q = np.array([np.interp(t, ln.at, ln.mid[:, k]) for k in (0, 1)])
    f = unit(np.array([np.interp(t, ln.at, ln.f[:, k]) for k in (0, 1)]))
    return np.array([q[0], np.interp(t, ln.at, ln.y), q[1]]), np.array([f[0], 0, f[1]]), np.array([f[1], 0, -f[0]])


def boards(track, put):
    blocks = track.texblocks
    for ln in track.road.lanes.decks:
        for lip, way in zip(ln.lips, (-1, 1)):
            t = lip + way * ln.spec["deck"]["board"]
            c, f, r = place(ln, t)
            f, r = f * -way, r * -way                         # the way of who comes to it
            i = int(np.searchsorted(ln.at, t)) - 1
            s = ln.owner((i + .5) / (len(ln.mid) - 1))
            wide, foot, top = BOARD
            for k in range(PANELS):
                at = c + r * (k - (PANELS - 1) / 2) * wide
                th = Thing(at)
                a, b = at - r * (wide / 2 - .03), at + r * (wide / 2 - .03)
                pic = track.own["works"]
                u0, u1 = k / PANELS, (k + 1) / PANELS
                back0, back1 = 1 - u1, 1 - u0
                e = f * .06
                th.quad([a + UP * top - e, b + UP * top - e, b + UP * foot - e, a + UP * foot - e], blocks(pic, (u0, 0, u1, 0, u1, 1, u0, 1)), 1.0)
                th.quad([b + UP * top + e, a + UP * top + e, a + UP * foot + e, b + UP * foot + e], blocks(pic, (back0, 0, back1, 0, back1, 1, back0, 1)), 1.0)
                for x in (-.32, .32):
                    th.box(at + r * x * wide - UP * .1, r, f, .10, top + .1, .10, blocks(track.own["beam"], (0, 0, .25, 0, .25, 1, 0, 1)), .8)
                th.solid = 3
                put(s, th)
            print(f"[BRIDGE] a board on slice {s} ({s % PER_BLOCK} of its block), {abs(t - lip):.0f} m before its lip")


def edges(ln, i, more=0.0, up=0.0):
    r = np.array([ln.r[i][0], 0, ln.r[i][1]])
    c = np.array([ln.mid[i][0], ln.y[i] + up, ln.mid[i][1]])
    w = ln.cols[-1] + more
    return c - r * w, c + r * w


def build(track, folder, lines, say):
    rd = track.road
    if not rd.lanes.decks:
        return
    import port_city_details as details
    import port_city_props as props
    B, coast = track.bins, track.coast
    p, dp = details.dress(track, B["paint"]), details.dress(track, B["dark_paint"])
    for ln in rd.lanes.decks:
        n = len(ln.mid) - 1
        body = [i for i in range(n) if ln.leave + 4 < ln.at[i] and ln.at[i + 1] < ln.join - 4 and not ln.gap[0] <= i < ln.gap[1]]
        for i in body:
            (l0, r0), (l1, r1) = edges(ln, i, .30), edges(ln, i + 1, .30)
            for q, y in zip((l0, r0, l1, r1), (*ln.tops[i], *ln.tops[i + 1])):      # (near the road its quads are led to the road's height)
                q[1] = y
            x0, x1 = (np.array([ln.r[k][0], 0, ln.r[k][1]]) for k in (i, i + 1))
            for a, b, o0, o1 in ((l0, l1, -x0, -x1), (r0, r1, x0, x1)):
                p.quad([a + UP * .16, b + UP * .16, b - UP * .85, a - UP * .85], "stone", n=o0)
                p.quad([a - UP * .85, b - UP * .85, b - o1 * 3.4 - UP * 1.25, a - o0 * 3.4 - UP * 1.25], "stone", shade=.52)
                p.quad([a - o0 * 3.4 - UP * 1.25, b - o1 * 3.4 - UP * 1.25, b - o1 * 4.6 - UP * DEEP, a - o0 * 4.6 - UP * DEEP], "stone", shade=.62)
            p.quad([l0 + x0 * 4.6 - UP * DEEP, l1 + x1 * 4.6 - UP * DEEP, r1 - x1 * 4.6 - UP * DEEP, r0 - x0 * 4.6 - UP * DEEP], "stone", shade=.42)
            # Its road from afar, a little under the game's own; not where that is led to the road: this would stand out of it.
            if not (ln.free[i] and ln.free[i + 1]):
                continue
            v0, v1 = ln.at[i] / 12, ln.at[i + 1] / 12
            lift = math.floor(v0)
            w = ln.w
            B["roadbed"].quad([np.array([ln.mid[k][0], ln.y[k] - .07, ln.mid[k][1]]) + x * e * w for k, x, e in ((i, x0, -1), (i + 1, x1, -1), (i + 1, x1, 1), (i, x0, 1))],
                              ((.02, v0 - lift), (.02, v1 - lift), (.98, v1 - lift), (.98, v0 - lift)), .95)
        # The pillars: into the rock, or into the sea.
        many, deepest = 0, 0.0
        half = ln.cols[-1]
        for lo, hi in ((ln.leave + 30, ln.lips[0] - 5.5), (ln.lips[1] + 5.5, ln.join - 26)):
            for t in np.linspace(lo, hi, max(2, round((hi - lo) / 27) + 1)):
                c, f, r = place(ln, t)
                top = c[1] - DEEP + .05
                feet = []
                for e in (-.40, .40):
                    q = c + r * e * half
                    g = float(coast.ground(q[0], q[2])[0]) if coast.dry(q[0], q[2])[0] > 0 else SEA_BED
                    feet.append((q, g))
                if top - min(g for _, g in feet) < 1.2:
                    continue
                p.box(c * [1, 0, 1], r, f, (half * .60, 1.5), "stone", top - 1.7, top)
                for q, g in feet:
                    g = min(g, float(np.min(coast.ground(q[0] + np.array([-3, 3, 0, 0]), q[2] + np.array([0, 0, -3, 3]))))) if g > 0 else g
                    low = g - 5.0
                    o = q * [1, 0, 1]
                    p.turned(o, ((1.75, low), (1.75, top - 3.0), (2.35, top - 1.65), (2.35, top - 1.6)), "stone", 24)
                    if g > 6:                                  # a round footing set in the rock
                        p.turned(o, ((3.0, low), (3.0, g + 1.3), (2.7, g + 1.7), (1.7, g + 1.7)), "stone", 24)
                    else:                                      # a cap on piles in the water
                        p.turned(o, ((3.3, low), (3.3, 1.5), (3.0, 1.9), (1.7, 1.9)), "stone", 24)
                    deepest = max(deepest, top - g)
                    many += 1
        # The lips: raw ends, bars sticking out, a striped edge.
        for k, way in zip(ln.gap, (1, -1)):
            l, r_ = edges(ln, k, .30)
            c, f, r = place(ln, ln.at[k])
            f = f * way
            p.quad([l - UP * .85, r_ - UP * .85, r_ + UP * .10, l + UP * .10], "stone", n=f, shade=.7)
            p.quad([l + r * 4.6 - UP * DEEP, r_ - r * 4.6 - UP * DEEP, r_ - UP * .85, l - UP * .85], "stone", n=f, shade=.6)
            wide = float(np.linalg.norm(r_ - l))
            m = int(wide / .55)
            rng = np.random.default_rng(int(ln.at[k]))
            for j in range(m):
                q = l + (r_ - l) * (j + .5) / m
                for h in (.22, .66):
                    e = rng.uniform(.5, 1.9)
                    dp.tube([q - UP * h - f * .1, q - UP * h + f * e * .6, q - UP * (h + rng.uniform(-.05, .35)) + f * e], [.022, .022, .022], "rust", 5)
            for j in range(24):                                # the stripes, on its face: nothing a wheel could meet
                a, b = l + (r_ - l) * j / 24, l + (r_ - l) * (j + 1) / 24
                dp.quad([a - UP * .30 + f * .03, b - UP * .30 + f * .03, b + UP * .08 + f * .03, a + UP * .08 + f * .03], ("yellow", "black")[j % 2], n=f)
            for e in (-1, 1):                                  # a red light on each corner
                q = c + r * e * (half - .5) - f * .5
                dp.turned(q, ((.10, 0), (.05, .1), (.05, 1.5), (.13, 1.52), (.13, 1.8), (0, 1.86)), "yellow", 10)
                props.spark(B["lights"], q + UP * 1.66, 1.7, (255, 40, 30), 1.2)
                B["arrows"].quad([q + UP * 1.55 - r * .12 - f * .15, q + UP * 1.55 + r * .12 - f * .15, q + UP * 1.79 + r * .12 - f * .15, q + UP * 1.79 - r * .12 - f * .15], ((.25, .25),) * 4, 1.6)
        # Builders' lamps by its edges, beside the boards and up the ramps.
        for i, t in enumerate(np.arange(ln.leave + 22, ln.join - 18, 24.0)):
            if ln.lips[0] - 6 < t < ln.lips[1] + 6:
                continue
            c, f, r = place(ln, t)
            e = 1 if i % 2 else -1
            q = c + r * e * (half - .42) + UP * .12
            dp.turned(q, ((.16, 0), (.16, .06), (.05, .10), (.05, 5.2)), "yellow", 8)
            dp.box(q + UP * 5.0 - r * e * .2, f, r, (.55, .08), "dark", 0, .42)
            for d in (-.28, .28):
                dp.quad([q + UP * 5.04 - r * e * .29 + f * (d - .22), q + UP * 5.04 - r * e * .29 + f * (d + .22), q + UP * 5.38 - r * e * .29 + f * (d + .22), q + UP * 5.38 - r * e * .29 + f * (d - .22)], "lamp", shade=1.2)
            props.spark(B["lights"], q + UP * 5.2 - r * e * .35, 2.0, (255, 226, 178), 1.0)
            u, v, w, h = props.art_cell((255, 206, 140))
            g = lambda a, b: (lambda c2: c2[0] + c2[2] * (a * 9.0 - e * 2.0) + UP * .06)(place(ln, t + b * 9.0))
            B["pools"].quad([g(-1, -1), g(1, -1), g(1, 1), g(-1, 1)], ((u, v + h), (u + w, v + h), (u + w, v), (u, v)), .6)
        say(f"[BRIDGE] {many} pillars, the tallest {deepest:.0f} m")
