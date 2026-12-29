#!/usr/bin/env python3
"""Raceway #5's small places: grass with palms and ponds, the row of palms by the casino, the searchlights before its fountain, the
yacht that goes out and back under the pier's bridge, the clock tower on its square, the signs over the road where the city ends,
the lanterns.  Where they are: raceway_5.json's "extras"."""
import math

import numpy as np
from PIL import Image
from scipy.interpolate import CubicSpline, PchipInterpolator
from shapely import constrained_delaunay_triangles
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

import port_city_props as props
from build_canyon_track import ROOT, UP, PER_BLOCK, unit
from port_city_details import dress
from port_city_lanes import pieces
from track_model import write_model

OBJECTS = ROOT / "assets" / "objects"
KERB_WIDE, KERB_OVER = .20, .10            # a kerb round grass: m wide, over the grass
CELL = 4.0
AMBER = (255, 206, 140)


def spec(track):
    return track.spec.get("extras", {})


def keep_clear(track, ras):
    """No house on them, and no tree but their own."""
    ex = spec(track)
    for pk in ex.get("parks", []):
        g = Polygon(pk["outline"]).buffer(2.0)
        fill(ras, g)
    for g in ex.get("views", []):
        fill(ras, Polygon(g))
    for name in ("tower",):
        if name in ex:
            fill(ras, Point(ex[name]["at"]).buffer(ex[name]["square"] + 1.5))


def fill(ras, g):
    x0, z0, x1, z1 = g.bounds
    n = props.RASTER
    for j in range(int((z0 - ras.z0) / n), int((z1 - ras.z0) / n) + 2):
        for i in range(int((x0 - ras.x0) / n), int((x1 - ras.x0) / n) + 2):
            if g.contains(Point(ras.x0 + i * n, ras.z0 + j * n)):
                ras.taken[j, i] = True


def round_way(line, step=1.5):
    """An open line through places, its bends soft."""
    p = np.array(line, float)
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    t = np.linspace(0, s[-1], max(2, round(s[-1] / step)))
    return p if len(p) < 3 else PchipInterpolator(s, p)(t)


def round_line(ring, soft=0.0, step=2.0):
    """A closed line through the places of a drawing, soft: its corners rounded by so many metres."""
    g = Polygon(ring)
    if soft:
        g = g.buffer(-soft).buffer(soft * 2, 8).buffer(-soft)
    line = g.exterior
    n = max(8, round(line.length / step))
    p = np.array([line.interpolate(k / n, normalized=True).coords[0] for k in range(n)])
    return p if Polygon(p).exterior.is_ccw else p[::-1]


def patch(B, c, r, tone, strong):
    u, v, w, h = props.art_cell(tone)
    B["pools"].quad([(c[0] - r, c[1], c[2] - r), (c[0] + r, c[1], c[2] - r), (c[0] + r, c[1], c[2] + r), (c[0] - r, c[1], c[2] + r)],
                    ((u, v + h), (u + w, v + h), (u + w, v), (u, v)), strong)


# ---------------------------------------------------------------------------
# Lanterns
# ---------------------------------------------------------------------------
GLASS = (2.98, 3.44)                       # m up: a lantern's panes, from and to


def lantern(p, b):
    """An old cast-iron lantern: a stepped foot, a vase, a fluted post with rings and a ladder's bar, scrolls, a six-sided glass
    under a hat with a finial."""
    p.turned((0, 0, 0), ((.27, -.2), (.27, .10), (.23, .13), (.23, .22), (.17, .26)), "black", 8)
    p.turned((0, 0, 0), ((.17, .26), (.19, .34), (.185, .46), (.13, .62), (.085, .72), (.12, .75), (.12, .80), (.075, .84)), "black", 12)
    for k in range(8):                                        # the post: ribs round a core
        a = k * math.pi / 4
        o = np.array([math.cos(a), 0, math.sin(a)])
        p.beam(o * .058 + UP * .84, o * .043 + UP * 2.50, .030, "black")
    p.turned((0, 0, 0), ((.045, .84), (.034, 2.52)), "dark", 8)
    for y, r in ((1.32, .085), (2.22, .085), (2.50, .10)):
        p.turned((0, y, 0), ((.05, 0), (r, .02), (r, .055), (.05, .075)), "black", 12)
    p.tube([(-.30, 2.38, 0), (.30, 2.38, 0)], [.016, .016], "black", 6)
    for e in (-.32, .32):
        p.turned((e, 2.345, 0), ((0, 0), (.030, .015), (.036, .035), (.030, .055), (0, .07)), "black", 8)
    for k in range(4):                                        # scrolls from the post out to the lantern's cup
        a = k * math.pi / 2 + math.pi / 4
        o = np.array([math.cos(a), 0, math.sin(a)])
        t = np.linspace(0, 1.55 * math.pi, 12)
        curl = [o * (.115 + .060 * (1 - s / 9) * math.cos(s + math.pi)) + UP * (2.68 + .085 * (1 - s / 9) * math.sin(s + math.pi)) for s in t]
        p.tube([o * .04 + UP * 2.57, *curl], [.013] * (len(curl) + 1), "black", 5)
    p.turned((0, 0, 0), ((.05, 2.56), (.055, 2.80), (.13, 2.90), (.165, 2.95), (.165, GLASS[0]), (.12, GLASS[0])), "black", 6)
    ring = lambda r, y, k: np.array([r * math.cos(k * math.pi / 3), y, r * math.sin(k * math.pi / 3)])
    for k in range(6):
        p.quad([ring(.135, GLASS[0], k), ring(.135, GLASS[0], k + 1), ring(.205, GLASS[1], k + 1), ring(.205, GLASS[1], k)], "lamp", shade=.80)
        p.beam(ring(.142, GLASS[0], k), ring(.212, GLASS[1], k), .020, "black")
    p.turned((0, 0, 0), ((.205, GLASS[1] - .02), (.262, GLASS[1]), (.262, GLASS[1] + .03), (.17, GLASS[1] + .10), (.115, GLASS[1] + .20), (.075, GLASS[1] + .23), (.085, GLASS[1] + .28), (.04, GLASS[1] + .32)), "black", 6)
    p.turned((0, GLASS[1] + .31, 0), ((.018, 0), (.040, .03), (.040, .06), (.016, .09), (.012, .15), (0, .21)), "black", 8)
    for k in range(6):                                        # small leaves standing round the hat's edge
        q = ring(.255, GLASS[1] + .02, k)
        p.turned(q, ((.012, 0), (.020, .035), (0, .085)), "black", 5)


def lantern_light(b):
    u, v, w, h = props.art_cell(AMBER)
    mid = (u + w * .5, v + h * .5)
    ring = lambda r, y, k: np.array([r * math.cos(k * math.pi / 3), y, r * math.sin(k * math.pi / 3)])
    for k in range(6):
        b.quad([ring(.147, GLASS[0] + .02, k), ring(.147, GLASS[0] + .02, k + 1), ring(.212, GLASS[1] - .02, k + 1), ring(.212, GLASS[1] - .02, k)], (mid,) * 4, .75)
    props.spark(b, np.array([0, (GLASS[0] + GLASS[1]) / 2, 0]), .95, AMBER, .85)


def put_lantern(track, folder, lines, x, y, z, yaw=0, scale=1.0):
    lines.append(f"object {folder.name}/lantern {x:.2f} {y:.2f} {z:.2f} {yaw} {scale} 420 1")
    lines.append(f"glow {folder.name}/lantern_lit {x:.2f} {y:.2f} {z:.2f} {yaw} {scale} 900 .8")
    patch(track.bins, (x, y + .06, z), 5.0, AMBER, .40)


# ---------------------------------------------------------------------------
# Grass, kerbs, ponds
# ---------------------------------------------------------------------------
def park(track, folder, lines, pk, rng):
    """A piece of grass with a kerb round it, a little over the pavement; palms, bushes, rocks; a pond, of its own shape."""
    B, coast = track.bins, track.coast
    p, st = B["dark_paint"], dress(track, B["dark_paint"])
    ring = round_line(pk["outline"], pk.get("soft", 0))
    g = Polygon(ring)
    rise = pk.get("rise", .28)
    base = pk.get("level")
    low = lambda q: base if base is not None else float(coast.ground(q[0], q[1])[0])
    pond = pk.get("pond")
    if pond:
        shore = round_line(pond["outline"], pond.get("soft", 0), 1.2)
        water = Polygon(shore)
        level = pond.get("level") or min(low(q) for q in shore) + rise - .12

    def high(q):
        y = low(q) + rise + pk.get("hump", 0) * float(np.clip(g.exterior.distance(Point(*q)) / 9, 0, 1))
        if pond:                                              # level ground round the water, its bank
            d = water.exterior.distance(Point(*q))
            t = float(np.clip((d - 1.0) / 9, 0, 1))
            t = t * t * (3 - 2 * t)
            y = (level + .16) * (1 - t) + y * t
        return y
    land = g.buffer(-KERB_WIDE)
    if pond:
        land = land.difference(water)
    ways = [Point(w["round"][:2]).buffer(w["round"][2], 16) if "round" in w else LineString(round_way(w["line"])).buffer(w["wide"] / 2, cap_style="flat") for w in pk.get("paths", [])]
    paved = unary_union(ways) if ways else None
    if ways:
        land = land.difference(paved)
    n_of = lambda q: unit(np.array([high(q - (1, 0)) - high(q + (1, 0)), 2.0, high(q - (0, 1)) - high(q + (0, 1))]))
    x0, z0, x1, z1 = land.bounds
    seen = {}

    def corner(q):
        k = (round(q[0], 3), round(q[1], 3))
        if k not in seen:
            q = np.array(k)
            n = n_of(q)
            seen[k] = np.array([q[0], high(q), q[1]]), (n[0], n[2]), .84 + .10 * math.sin(q[0] * .31) * math.sin(q[1] * .27)
        return seen[k]
    for i in range(int((x1 - x0) / CELL) + 1):
        for j in range(int((z1 - z0) / CELL) + 1):
            piece = land.intersection(box(x0 + i * CELL, z0 + j * CELL, x0 + (i + 1) * CELL, z0 + (j + 1) * CELL))
            for q in pieces(piece, .01):
                for tri in constrained_delaunay_triangles(q).geoms:
                    c = [corner(v) for v in tri.exterior.coords[:3]]
                    if np.cross(c[1][0] - c[0][0], c[2][0] - c[0][0])[1] < 0:
                        c = c[::-1]
                    c.append(c[2])
                    B["turf"].quad([v[0] for v in c], [v[1] for v in c], [v[2] for v in c], c[0][0])
    if ways:                                                  # its paths: paved, level with the grass
        for i in range(int((x1 - x0) / 2.5) + 2):
            for j in range(int((z1 - z0) / 2.5) + 2):
                piece = paved.intersection(g).intersection(box(x0 - 1 + i * 2.5, z0 - 1 + j * 2.5, x0 + 1.5 + i * 2.5, z0 + 1.5 + j * 2.5))
                for q in pieces(piece, .01):
                    for tri in constrained_delaunay_triangles(q).geoms:
                        c = [np.array(v) for v in tri.exterior.coords[:3]]
                        if (c[1] - c[0])[0] * (c[2] - c[0])[1] - (c[1] - c[0])[1] * (c[2] - c[0])[0] > 0:
                            c = c[::-1]
                        c.append(c[2])
                        B["plaza"].quad([np.array([v[0], high(v) + .03, v[1]]) for v in c], [(v[0] / 4, v[1] / 4) for v in c], 1.0)
    kerb(st, ring, lambda q: high(q) + KERB_OVER, lambda q: low(q) - .5)
    if pond:
        basin(track, folder, lines, pond, shore, level, rng)
    many = 0
    for kind, x, z, size in pk.get("plants", []):
        q = np.array([x, z], float)
        if ways and paved.distance(Point(x, z)) < .8:
            continue
        lines.append(f"object {folder.name}/{kind} {x:.1f} {high(q) - .12:.2f} {z:.1f} {rng.integers(360)} {size:.2f} 900 1")
        many += 1
    for x, z, size in pk.get("rocks", []):
        q = np.array([x, z], float)
        lines.append(f"object {folder.name}/stone_{rng.integers(3)} {x:.1f} {high(q) + size * .12:.2f} {z:.1f} {rng.integers(360)} {size:.2f} 700 .9")
    for x, z in pk.get("lanterns", []):
        put_lantern(track, folder, lines, x, high(np.array([x, z], float)), z)
    for x, z, a in pk.get("benches", []):
        bench(p, props.up3((x, z), high(np.array([x, z], float))), a)
    return many


def kerb(st, ring, top, foot):
    """A low stone kerb along a closed line, inside of it."""
    n = len(ring)
    f = unit(np.roll(ring, -1, 0) - np.roll(ring, 1, 0))
    inward = np.stack([-f[:, 1], f[:, 0]], 1)
    a = ring
    b = ring + inward * KERB_WIDE
    for i in range(n):
        j = (i + 1) % n
        y = [top(a[i]), top(a[j])]
        P = lambda q, h: np.array([q[0], h, q[1]])
        out = np.array([-inward[i][0], 0, -inward[i][1]])
        st.quad([P(a[i], foot(a[i])), P(a[j], foot(a[j])), P(a[j], y[1]), P(a[i], y[0])], "stone", n=out)
        st.quad([P(a[i], y[0]), P(a[j], y[1]), P(b[j], y[1]), P(b[i], y[0])], "stone", n=UP)
        st.quad([P(b[i], y[0]), P(b[j], y[1]), P(b[j], y[1] - .3), P(b[i], y[0] - .3)], "stone", n=-out)


def basin(track, folder, lines, pond, shore, level, rng):
    """A pond's water and its edge: rocks and reeds, or a rim of cut stone with a jet in the middle."""
    B = track.bins
    p, st = B["dark_paint"], dress(track, B["dark_paint"])
    n = len(shore)
    c = shore.mean(0)
    P = lambda q, y: np.array([q[0], y, q[1]])
    rows = [1.0, .80, .52, .22, 0]
    shades = [1.02, .86, .66, .54, .50]
    for r0, r1, s0, s1 in zip(rows, rows[1:], shades, shades[1:]):      # darker where it is deep
        for i in range(n):
            j = (i + 1) % n
            q = [c + (shore[i] - c) * r0, c + (shore[j] - c) * r0, c + (shore[j] - c) * r1, c + (shore[i] - c) * r1]
            p.quad([P(v, level) for v in q], "water", shade=(s0, s0, s1, s1))
    f = unit(np.roll(shore, -1, 0) - np.roll(shore, 1, 0))
    out = np.stack([f[:, 1], -f[:, 0]], 1)
    if pond["edge"] == "stone":
        for i in range(n):
            j = (i + 1) % n
            a0, a1, b0, b1 = shore[i] - out[i] * .12, shore[j] - out[j] * .12, shore[i] + out[i] * .42, shore[j] + out[j] * .42
            y = level + .30
            o = np.array([out[i][0], 0, out[i][1]])
            st.quad([P(a0, level - .3), P(a1, level - .3), P(a1, y), P(a0, y)], "stone", n=-o)
            st.quad([P(a0, y), P(a1, y), P(b1, y), P(b0, y)], "stone", n=UP)
            st.quad([P(b0, level - .3), P(b1, level - .3), P(b1, y), P(b0, y)], "stone", n=o)
        st.turned(P(c, level - .2), ((.9, 0), (.9, .35), (.55, .50), (.40, .95), (1.10, 1.22), (1.16, 1.32), (1.02, 1.32), (.9, 1.24)), "stone", 24)
        p.turned(P(c, level), ((.95, 1.06), (0, 1.08)), "water", 24)
        jet(folder, lines, P(c, level + 1.05))
        return
    for i in range(0, n, 1):                                   # the bank: earth under the grass, rocks along it
        j = (i + 1) % n
        p.quad([P(shore[i], level - .25), P(shore[j], level - .25), P(shore[j] + out[j] * .25, level + .19), P(shore[i] + out[i] * .25, level + .19)], "earth", n=UP)
        if rng.random() < .42:
            size = float(rng.uniform(.30, .85))
            q = shore[i] + out[i] * rng.uniform(-.1, .5)
            lines.append(f"object {folder.name}/stone_{rng.integers(3)} {q[0]:.2f} {level + size * .22:.2f} {q[1]:.2f} {rng.integers(360)} {size:.2f} 420 1")
        elif rng.random() < .30:
            q = shore[i] + out[i] * .8
            lines.append(f"object {folder.name}/fan {q[0]:.2f} {level + .1:.2f} {q[1]:.2f} {rng.integers(360)} {rng.uniform(.35, .6):.2f} 420 1")
    for x, z, size in pond.get("rocks", []):                   # some stand in it
        lines.append(f"object {folder.name}/stone_{rng.integers(3)} {x:.2f} {level + size * .10:.2f} {z:.2f} {rng.integers(360)} {size:.2f} 700 1")
    for _ in range(16):                                        # lily pads, by one side
        a = rng.uniform(0, 2 * math.pi)
        q = c + (shore[int(a / 2 / math.pi * n) % n] - c) * rng.uniform(.62, .88)
        if (q - c) @ (shore[0] - c) < 0:
            continue
        r = rng.uniform(.22, .42)
        p.turned(P(q, level + .015), ((r, 0), (0, .006)), "green", 9)


def jet(folder, lines, at):
    """A small column of falling water."""
    ring = np.linspace(0, 2 * math.pi, 25)
    v, t = [], []
    for rows in ([(.02, 2.0), (.10, 1.95), (.16, 1.5), (.24, .8), (.38, .0)], [(.42, .08), (1.12, .22), (1.22, .05), (1.25, -1.0)]):
        base, down = len(v), 0.0
        for i, (r, h) in enumerate(rows):
            if i:
                down += math.hypot(r - rows[i - 1][0], h - rows[i - 1][1]) / 4
            v += [(r * math.cos(a), h, r * math.sin(a), k / 24 * 2, down, 1.0) for k, a in enumerate(ring)]
        for i in range(len(rows) - 1):
            for k in range(24):
                q = base + i * 25 + k
                t += [(q, q + 1, q + 26), (q, q + 26, q + 25)]
    write_model(folder / "jet.nfm", v, t, ("waterfall.png",), land=3, seconds=1.1)
    lines.append(f"object {folder.name}/jet {at[0]:.2f} {at[1]:.2f} {at[2]:.2f} 0 1 700 .9")


def bench(p, g, a):
    d = np.array([math.cos(math.radians(a)), 0, math.sin(math.radians(a))])      # the way it looks
    t = np.array([-d[2], 0, d[0]])
    for e in (-.09, .05, .19):
        p.box(g + d * e, t, d, (.95, .055), "wood", .43, .47)
    for y in (.60, .74):
        p.box(g - d * .24, t, d, (.95, .02), "wood", y, y + .10)
    for e in (-.8, .8):
        p.box(g + t * e, t, d, (.03, .24), "black", 0, .43)
        p.beam(g + t * e - d * .20 + UP * .43, g + t * e - d * .27 + UP * .88, .05, "black")


# ---------------------------------------------------------------------------
# The searchlights
# ---------------------------------------------------------------------------
BEAM = (.16, 5.2, 150.0)                   # m: half as wide where it starts, at its end, how long
SWING, SWING_SECONDS = (6.0, 24.0), 11.0   # degrees: about this lean, so much to both sides (under 0 the two cross)


def searchlights(track, folder, lines, se):
    """Two projectors side by side, their beams up into the sky: opening to a V, closing and crossing."""
    B = track.bins
    (x, z), y, apart = se["at"], se["y"], se.get("apart", .5)
    p, st = B["dark_paint"], dress(track, B["dark_paint"])
    st.box((x, y, z), (0, 0, 1), (1, 0, 0), (apart / 2 + .62, .55), "stone", -.3, .16)
    u, v, w, h = props.art_cell((255, 244, 224))
    out, tris = [], []
    for a in (np.array([1.0, 0, 0]), np.array([0, 0, 1.0])):
        i = len(out)
        for t in (0, .12, .45, 1.0):
            half = BEAM[0] + (BEAM[1] - BEAM[0]) * t
            for e in (-1, 1):
                q = a * half * e + UP * (.30 + BEAM[2] * t)
                out.append((*q, u + w * (.5 + .5 * e), v + h * .5, .50 * (1 - t) ** 1.35))
        tris += [q for k in range(3) for q in ((i + 2 * k, i + 2 * k + 1, i + 2 * k + 3), (i + 2 * k, i + 2 * k + 3, i + 2 * k + 2))]
    write_model(folder / "search_lit.nfm", out, tris, ("lights.png",), land=2)

    def drum(q, b):
        q.turned((0, 0, 0), ((.05, -.22), (.17, -.18), (.215, -.05), (.225, .22), (.25, .24), (.25, .30), (.21, .30)), "black", 18)
        q.turned((0, 0, 0), ((.21, .28), (0, .285)), "lamp", 18)
        for k in range(8):
            a = k * math.pi / 4
            q.box((.225 * math.cos(a), 0, .225 * math.sin(a)), (math.cos(a), 0, math.sin(a)), (-math.sin(a), 0, math.cos(a)), (.02, .008), "dark", -.05, .2)
    props.one_model(folder, "search_drum", drum)
    frames = 72
    for name, sg in (("a", -1), ("b", 1)):
        rows = []
        for k in range(frames):
            t = 2 * math.pi * k / frames
            a, b = math.radians(SWING[0] + SWING[1] * math.sin(t)) * sg, math.radians(7 * math.sin(2 * t + .6))
            ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
            lean = np.array([[1, 0, 0], [0, ca, -sa], [0, sa, ca]]) @ np.array([[cb, sb, 0], [-sb, cb, 0], [0, 0, 1]])
            rows.append(" ".join(f"{q:.5f}" for q in (*lean[:, 0], *lean[:, 1], *lean[:, 2], 0, 0, 0)))
        (folder / f"search_{name}.move").write_text(f"seconds {SWING_SECONDS}\n" + "\n".join(rows) + "\n")
        g = np.array([x, y + .16, z + sg * apart / 2])
        p.turned(g, ((.20, 0), (.20, .05), (.07, .08), (.06, .22)), "black", 12)
        for e in (-1, 1):                                      # its fork
            p.beam(g + np.array([e * .27, .16, 0]), g + np.array([e * .27, .52, 0]), .05, "black")
        p.beam(g + np.array([-.28, .18, 0]), g + np.array([.28, .18, 0]), .06, "black")
        lines.append(f"object {folder.name}/search_drum {g[0]:.2f} {g[1] + .50:.2f} {g[2]:.2f} 0 1 420 1 {folder.name}/search_{name} 0")
        lines.append(f"glow {folder.name}/search_lit {g[0]:.2f} {g[1] + .50:.2f} {g[2]:.2f} 0 1 2600 .4 {folder.name}/search_{name} 0")
        props.spark(B["lights"], g + UP * .85, .7, (255, 244, 224), .9)


# ---------------------------------------------------------------------------
# The yacht
# ---------------------------------------------------------------------------
def yacht(track, folder, lines, ya, say):
    """A motor yacht that goes out under the bridge and comes back, over and over; her windows and deck lights on at night."""
    k = 1.25
    x, z, o = np.array([1.0, 0, 0]), np.array([0, 0, 1.0]), np.zeros(3)

    def draw(p, b):
        props.hull(p, o, x, z, 8.5 * k, 4.8 * k, 2.0 * k, props.STATIONS, ("white", "navy", "cream"))
        p.box(o - x * 1.4 * k, x, z, (4.2 * k, 1.75 * k), "white", 2.0 * k, 3.7 * k)
        p.box(o - x * 1.3 * k, x, z, (4.25 * k, 1.78 * k), "black", 2.7 * k, 3.35 * k, "white")
        p.box(o - x * 1.2 * k, x, z, (4.7 * k, 1.95 * k), "white", 3.66 * k, 3.78 * k)
        p.box(o - x * 2.0 * k, x, z, (2.4 * k, 1.4 * k), "white", 3.7 * k, 4.9 * k)
        p.box(o - x * 1.9 * k, x, z, (2.44 * k, 1.43 * k), "glass", 4.1 * k, 4.65 * k, "white")
        p.box(o - x * 2.1 * k, x, z, (2.7 * k, 1.6 * k), "white", 4.88 * k, 4.98 * k)
        p.tube([o - x * 2.8 * k + UP * 4.9 * k, o - x * 3.2 * k + UP * 6.2 * k], [.09, .05], "white", 6)
        p.turned(o - x * 2.0 * k + UP * 4.98 * k, ((.34, 0), (.36, .16), (.20, .32), (0, .36)), "white", 12)
        for sg in (-1, 1):                                    # her rail
            q = [o + x * a * k + z * sg * b_ * k + UP * 2.75 * k for a, b_ in ((-7.6, 1.9), (3.0, 2.0), (5.6, 1.35), (7.9, .15))]
            p.tube(q, [.03] * 4, "steel", 5)
            for a in np.linspace(0, 1, 9):
                i = min(int(a * 3), 2)
                m = q[i] + (q[i + 1] - q[i]) * (a * 3 - i)
                p.beam(m - UP * .72 * k, m, .035, "steel")

    def light(p, b):
        warm = props.art_cell(AMBER)
        mid = lambda c: ((c[0] + c[2] * .5, c[1] + c[3] * .5),) * 4
        for sg in (-1, 1):
            for c0, half, wide, y0, y1, n in ((-1.3, 4.0, 1.80, 2.78, 3.28, 7), (-1.9, 2.2, 1.45, 4.14, 4.60, 4)):
                for i in range(n):
                    a, e = c0 - half + 2 * half * (i + .10) / n, c0 - half + 2 * half * (i + .90) / n
                    b.quad([(q[0] * k, q[1] * k, sg * wide * k) for q in ((a, y0), (e, y0), (e, y1), (a, y1))], mid(warm), .55 if i % 3 else .72)
            for a in np.linspace(-6.8, 6.4, 8):                # small ones along her deck
                props.spark(b, np.array([a * k, 2.45 * k, sg * (1.95 if a < 3 else 1.95 - (a - 3) * .42) * k]), .55, AMBER, .75)
            u, v, w, h = props.art_cell((40, 226, 255))        # what shines in the water under her side
            b.quad([(-7 * k, .06, sg * 1.6 * k), (6 * k, .06, sg * 1.6 * k), (6 * k, .06, sg * 5.4 * k), (-7 * k, .06, sg * 5.4 * k)], ((u, v + h), (u + w, v + h), (u + w, v), (u, v)), .55)
            props.spark(b, np.array([4.6 * k, 2.6 * k, sg * 1.7 * k]), .6, (255, 40, 30) if sg < 0 else (70, 255, 130), .9)
        for y in (3.0, 4.35):
            b.quad([(2.98 * k if y < 4 else .56 * k, (y - .22) * k, -1.4 * k), (2.98 * k if y < 4 else .56 * k, (y - .22) * k, 1.4 * k), (2.98 * k if y < 4 else .56 * k, (y + .25) * k, 1.4 * k), (2.98 * k if y < 4 else .56 * k, (y + .25) * k, -1.4 * k)], mid(warm), .6)
        props.spark(b, np.array([-3.2 * k, 6.25 * k, 0]), 1.0, (255, 244, 224), 1.0)
        props.spark(b, np.array([-6.8 * k, 3.0 * k, 0]), 1.5, AMBER, .8)
    props.one_model(folder, "yacht", draw)
    props.one_model(folder, "yacht_lit", light, "lights.png", 2)
    # Her way: a closed line at an even speed, a little up and down on the swell.
    pts = np.array(ya["way"] + ya["way"][:1], float)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1) ** .6)])
    line = CubicSpline(s, pts, bc_type="periodic")(np.linspace(0, s[-1], 4000))
    long = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    frames, start = 160, line[0]
    at = np.linspace(0, long[-1], frames, endpoint=False)
    q = np.stack([np.interp(at, long, line[:, j]) for j in (0, 1)], 1)
    ahead = np.stack([np.interp((at + 3) % long[-1], long, line[:, j]) for j in (0, 1)], 1) - np.stack([np.interp((at - 3) % long[-1], long, line[:, j]) for j in (0, 1)], 1)
    d = unit(ahead)
    rows = []
    for i in range(frames):
        (dx, dz), roll = d[i], .02 * math.sin(i * 2 * math.pi * 23 / frames)
        side = np.array([-dz, 0, dx])
        up = unit(UP + side * roll)
        side = np.cross(np.array([dx, 0, dz]), up)
        m = q[i] - start
        rows.append(" ".join(f"{v:.5f}" for v in (dx, 0, dz, *up, *side, m[0], .07 * math.sin(i * 2 * math.pi * 19 / frames), m[1])))
    seconds = long[-1] / ya.get("speed", 6.0)
    (folder / "yacht_way.move").write_text(f"seconds {seconds:.1f}\n" + "\n".join(rows) + "\n")
    for kind, name, far in (("object", "yacht", "1800 .7"), ("glow", "yacht_lit", "2200 .5")):
        lines.append(f"{kind} {folder.name}/{name} {start[0]:.1f} 0 {start[1]:.1f} 0 1 {far} {folder.name}/yacht_way 0")
    track.yacht_line = LineString(line)
    say(f"[CITY] the yacht: {long[-1]:.0f} m round in {seconds:.0f} s")


# ---------------------------------------------------------------------------
# The signs over the road
# ---------------------------------------------------------------------------
SIGN_WIDE, SIGN_FOOT = 16.0, 6.2           # m: a sign's width, its lower edge over the road


def road_signs(track, folder, lines, signs, say):
    """Where the city ends: a sign on a frame of steel lattice over the road, WELCOME to who comes, GOODBYE to who leaves."""
    B, rd, land = track.bins, track.road, track.land
    p, st = B["dark_paint"], dress(track, B["dark_paint"])
    ims = [Image.open(ROOT / "assets" / "textures" / "port_city_signs" / f"{n}.png").convert("RGBA") for n in ("welcome", "goodbye")]
    tall = 1024 * ims[0].height // ims[0].width
    sheet = Image.new("RGBA", (1024, 1024), (3, 92, 62, 0))
    for i, im in enumerate(ims):
        im = im.resize((1024, tall), Image.Resampling.LANCZOS)
        sheet.paste(im, (0, i * 512))
    sheet.save(folder / "road_signs.png", compress_level=6)
    sheet.save(folder / "road_signs_lit.png", compress_level=6)
    high = SIGN_WIDE * tall / 1024
    for sg_ in signs:
        s, city = sg_["at"], sg_["city"]                       # city: which way it lies, -1 back along the road, 1 on
        f = unit(rd.fwd[s] * [1, 0, 1])
        x = rd.flat[s]
        c, y = rd.pos[s], float(rd.pos[s][1])
        legs = []
        for k, sg in ((0, -1), (1, 1)):
            out = rd.wall[s] + rd.W[k][s] + 1.5
            legs.append(c * [1, 0, 1] + x * sg * out + UP * y)
        y0, y1 = SIGN_FOOT + high * .5 - .75, SIGN_FOOT + high * .5 + .75      # the frame across: its lower and upper chords
        wide, deep = .55, .55
        for g in legs:                                         # a lattice post on its foot
            low = min(float(track.coast.ground(*(g + x * i + f * j)[[0, 2]])[0]) for i in (-1, 1) for j in (-1, 1)) - y
            st.box(g, x, f, (1.0, 1.0), "stone", low - 1.0, max(low, 0) + .45)
            q = [g + x * wide * i + f * deep * j for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            for v in q:
                p.tube([v + UP * .3, v + UP * (y1 + .35)], [.085, .075], "steel", 8)
            levels = np.linspace(.6, y1 + .2, 8)
            for a, b in zip(levels, levels[1:]):
                for i in range(4):
                    j = (i + 1) % 4
                    p.beam(q[i] + UP * a, q[j] + UP * a, .07, "steel")
                    p.beam(q[i] + UP * a, q[j] + UP * b, .06, "steel") if (i + int(a * 10)) % 2 else p.beam(q[j] + UP * a, q[i] + UP * b, .06, "steel")
        A, D = legs[0] + x * wide, legs[1] - x * wide
        n = 14
        P = lambda t, j, h: A + (D - A) * t + f * deep * j + UP * h
        for j in (-1, 1):
            for h in (y0, y1):
                p.tube([P(0, j, h), P(1, j, h)], [.085, .085], "steel", 8)
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            for j in (-1, 1):
                p.beam(P(t0, j, y0), P(t0, j, y1), .07, "steel")
                p.beam(P(t0 if i % 2 else t1, j, y0), P(t1 if i % 2 else t0, j, y1), .06, "steel")
            for h in (y0, y1):
                p.beam(P(t0, -1, h), P(t0, 1, h), .06, "steel")
                p.beam(P(t0, -1 if i % 2 else 1, h), P(t1, 1 if i % 2 else -1, h), .05, "steel")
        for way in (-1, 1):                                    # the two faces: welcome to who comes from outside
            face = f * way
            row = 1 if way == city else 0
            along = np.cross(face, UP)
            m = (A + D) / 2 * [1, 0, 1] + UP * (y + SIGN_FOOT + high / 2) + face * (deep + .30)
            half, uph = along * SIGN_WIDE / 2, UP * high / 2
            q = [m - half - uph, m + half - uph, m + half + uph, m - half + uph]
            uv = ((.001, (row * 512 + tall - 1) / 1024), (.999, (row * 512 + tall - 1) / 1024), (.999, (row * 512 + 1) / 1024), (.001, (row * 512 + 1) / 1024))
            B["road_signs"].quad(q, uv, 1.0)
            B["road_signs_lit"].quad([v + face * .04 for v in q], uv, .34)
            back = m - face * .05
            p.box(back - UP * (high / 2 - .08), along, face, (SIGN_WIDE / 2 - .10, .03), "steel", 0, high - .16)
            for e in np.linspace(-.42, .42, 5):                # what holds it to the frame, and a lamp on an arm under it
                g = back + along * SIGN_WIDE * e - face * .04
                p.beam(g - UP * high * .47, g + UP * high * .47, .11, "steel")
                for h in (y0, y1):
                    v = g * [1, 0, 1] + UP * (y + h)
                    p.beam(v, v - face * .26, .10, "steel")
                if abs(e) < .3:
                    a0 = g - UP * high * .47
                    a1 = a0 + face * 1.15 - UP * .25
                    p.beam(a0, a1, .06, "steel")
                    p.box(a1, along, face, (.32, .11), "black", -.05, .09)
                    props.spark(B["lights"], a1 + UP * .15, .55, (255, 244, 224), .7)
    say(f"[CITY] {len(signs)} signs over the road, {SIGN_WIDE:.0f} by {high:.1f} m")


# ---------------------------------------------------------------------------
# The clock tower
# ---------------------------------------------------------------------------
DIAL_BRIGHT, HANDS_OUT = .75, .055         # of its exporter's light, which burnt the numerals away; m the hands stand further out


def other_way(folder, name):
    """A model of the clock tower as the track has it: the game's x goes the other way than its exporter's, and the clock read from
    right to left and ran backwards."""
    d = (OBJECTS / "clock_tower" / f"{name}.nfm").read_bytes()
    land, nv, nt, nf = np.frombuffer(d, "<u4", 4, 4)
    seconds = float(np.frombuffer(d, "<f4", 1, 20)[0])
    pictures = tuple(d[k:k + 48].rstrip(b"\0").decode() for k in (32, 80))
    v = np.frombuffer(d, "<f4", nv * 6, 128).reshape(-1, 6).copy()
    t = np.frombuffer(d, "<u4", nt * 3, 128 + nv * 24).reshape(-1, 3)
    frames = np.frombuffer(d, "<f4", nf * nv * 3, 128 + nv * 24 + nt * 13).reshape(nf, nv, 3).copy()
    for q in (v[:, :3], *frames):
        q[:, 0] *= -1
        if name.endswith("_hands"):                            # each face's own hands: out along its axis
            k = np.where(np.abs(q[:, 0]) > np.abs(q[:, 2]), 0, 2)
            i = np.arange(len(q))
            q[i, k] += np.sign(q[i, k]) * HANDS_OUT
    if name.endswith("_lit"):
        v[:, 5] *= DIAL_BRIGHT
    write_model(folder / f"{name}.nfm", v, t[:, ::-1], pictures, land=int(land), frames=frames, seconds=seconds)


def tower(track, folder, lines, tw, say):
    """The clock tower (assets/objects/clock_tower, tools/export_clock_tower_nfm.py) on a round square of setts; its hands show the
    race's hour (props.txt's "clock")."""
    B, coast = track.bins, track.coast
    p, st = B["dark_paint"], dress(track, B["dark_paint"])
    (x, z), k, r = tw["at"], tw["scale"], tw["square"]
    ring = np.linspace(0, 2 * math.pi, 49)
    at = lambda a, d: np.array([x + math.cos(a) * d, z + math.sin(a) * d])
    y = max(float(coast.ground(*at(a, r))[0]) for a in ring) + .16
    P = lambda a, d, h: props.up3(at(a, d), h)
    for a, b in zip(ring, ring[1:]):
        o = np.array([math.cos(a), 0, math.sin(a)])
        for d0, d1, h in ((r, r - 2.2, 0), (r - 2.2, 0, .17)):      # two round steps
            for i in range(3 if d1 == 0 else 1):
                e0, e1 = (d0 * (1 - i / 3), d0 * (1 - (i + 1) / 3)) if d1 == 0 else (d0 - .3, d1)
                B["plaza"].quad([P(a, e0, y + h), P(b, e0, y + h), P(b, e1, y + h), P(a, e1, y + h)], ((0, 0),) * 4, .90)
            st.quad([P(a, d0, y - 1.5 if h == 0 else y), P(b, d0, y - 1.5 if h == 0 else y), P(b, d0, y + h + .02), P(a, d0, y + h + .02)], "stone", n=o)
            st.quad([P(a, d0, y + h + .02), P(b, d0, y + h + .02), P(b, d0 - .35, y + h + .02), P(a, d0 - .35, y + h + .02)], "stone", n=UP)
    foot = y + .17
    for picture in ("clock_tower.png", "clock_tower_lit.png"):
        (folder / picture).write_bytes((OBJECTS / "clock_tower" / picture).read_bytes())
    for kind, name, far in (("object", "clock_tower", "1800 .8"), ("clock", "clock_tower_hands", "900 .8"), ("glow", "clock_tower_lit", "2200 .5")):
        other_way(folder, name)
        lines.append(f"{kind} {folder.name}/{name} {x} {foot:.2f} {z} {tw['yaw']} {k} {far}")
    rng = np.random.default_rng(31)
    for i in range(8):
        a = (i + .5) * math.pi / 4
        q = at(a, r - 1.2)
        if i % 2:
            put_lantern(track, folder, lines, q[0], y, q[1])
        else:
            st.turned(P(a, r - 1.4, y), ((.70, 0), (.82, .55), (.70, .55), (.68, .45)), "stone", 14)
            p.turned(P(a, r - 1.4, y), ((.68, .45), (0, .50)), "earth", 14)
            lines.append(f"object {folder.name}/fan {q[0]:.1f} {y + .42:.2f} {q[1]:.1f} {rng.integers(360)} .45 420 1")
    for i in range(4):
        a = i * math.pi / 2 + math.pi / 4
        q = at(a, r - 3.3)
        bench(p, props.up3(q, foot), math.degrees(a))
    for a in np.arange(4) * math.pi / 2 + math.radians(tw["yaw"]):      # light on its foot
        q = at(a, 3.6 * k * .7)
        patch(B, (q[0], foot + .05, q[1]), 5.5, AMBER, .42)
    say(f"[CITY] the clock tower: {21.15 * k:.0f} m high at {x}, {z}")


def build(track, folder, lines, say):
    ex = spec(track)
    if not ex:
        return
    props.one_model(folder, "lantern", lantern)
    props.one_model(folder, "lantern_lit", lambda p, b: lantern_light(b), "lights.png", 2)
    rng = np.random.default_rng(41)
    n = sum(park(track, folder, lines, pk, rng) for pk in ex.get("parks", []))
    say(f"[CITY] {len(ex.get('parks', []))} pieces of grass, {n} palms and trees on them")
    if "searchlights" in ex:
        searchlights(track, folder, lines, ex["searchlights"])
    if "yacht" in ex:
        yacht(track, folder, lines, ex["yacht"], say)
    if "road_signs" in ex:
        road_signs(track, folder, lines, ex["road_signs"], say)
    if "tower" in ex:
        tower(track, folder, lines, ex["tower"], say)
    for x, z in ex.get("lanterns", []):
        put_lantern(track, folder, lines, x, float(track.coast.ground(x, z)[0]), z)
