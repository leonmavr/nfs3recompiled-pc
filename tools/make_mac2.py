#!/usr/bin/env python3
"""The Mustang Mach-2 (mac2): an added car of our own, on the Eleanor's (gt5e) proportions.

    python3 tools/make_mac2.py OUT [--badge emblem.png]

OUT gets car.fce, car00.tga (512, what the game reads), car00-hd.png (2048) and exhausts.json.
The body is the Eleanor's, 1.12 times as wide, 1.05 as long and 0.92 as high: its sections were
measured and are the tables below (BODY, CABIN), so every surface here is a function of two
coordinates that can be cut anywhere.  Nose, tail, engine, wing and wheels are made from the
reference pictures.  tools/make_mac2_skin.py draws the texture; the charts are ours too.

Metres.  x from the car's middle, y up FROM THE GROUND here (GROUND is taken off at the end),
z ahead.  Needs numpy, scipy, shapely, Pillow, opencv-python, pycairo and bpy (its triangulation).
TECHNICAL.md, "The Mustang Mach-2".
"""
import argparse, collections, json, math, struct, sys
from pathlib import Path
import numpy as np, shapely
from scipy.interpolate import PchipInterpolator
from shapely.geometry import Point, Polygon
import bpy  # noqa: F401  (brings mathutils)
from mathutils import Vector
from mathutils.geometry import delaunay_2d_cdt
sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_model as m
import make_mac2_skin as skin
from detail_corv import T, entries, k3, unit, orient

HEIGHT = 1.145; GROUND = HEIGHT / 2; MID = -.0935                     # the model is centred on its height and its length, as the game's are
AXLE = {'front': 1.375, 'rear': -1.343}; TYRE_R = .332; ARCH_R = .352; ARCH_Y = .338
FLARE_X = 1.092; FLARE_W = .080; TRACK = {'front': (.930, .150), 'rear': (.912, .172)}     # wheel's middle, half width
PAINT, MATTE, GLASS, BOTH = 0, 1, 2, 5
def cut(z):
    """the hood made shorter: the tables below are of a car 22 cm longer, 12 taken out behind the front wheel, 10 ahead of it"""
    return z + np.interp(z, (.80, 1.12, 1.90, 2.25), (0, -.12, -.12, -.22))
def curve(*t):
    a = np.array(sorted(t), float); a[:, 0] = cut(a[:, 0]); f = [PchipInterpolator(a[:, 0], a[:, i]) for i in range(1, a.shape[1])]
    lo, hi = a[0, 0], a[-1, 0]
    return (lambda z: f[0](np.clip(z, lo, hi))) if len(f) == 1 else (lambda z: np.array([g(np.clip(z, lo, hi)) for g in f]))
# ---- the body's lines along the car: z and a value
WIDEST = curve((2.42, .975), (2.30, .992), (2.05, 1.016), (1.5, 1.022), (1.0, 1.020), (0, 1.018), (-.7, 1.020), (-1.35, 1.034), (-2.0, 1.0), (-2.3, .958), (-2.42, .94))
CREST = curve((2.42, .672), (2.30, .688), (2.0, .728), (1.5, .764), (1.0, .770), (.5, .768), (0, .768), (-.5, .776), (-1.0, .802), (-1.4, .812), (-1.8, .803), (-2.2, .790), (-2.42, .792))
MIDDLE = curve((2.42, .690), (2.30, .706), (2.0, .750), (1.5, .790), (1.0, .806), (.80, .812), (.4, .81), (-1.7, .82), (-1.95, .818), (-2.2, .803), (-2.42, .806))
ROOF = curve((.95, .775), (.80, .815), (.60, .908), (.40, 1.008), (.25, 1.082), (.17, 1.112), (.05, 1.130), (-.25, 1.145), (-.5, 1.143), (-.8, 1.119), (-1.05, 1.075), (-1.4, .984), (-1.7, .896), (-1.93, .824), (-2.05, .79))
DRIP = curve((.95, .872, .745), (.70, .872, .778), (.5, .802, .888), (.30, .730, .998), (.17, .698, 1.046), (0, .684, 1.066), (-.35, .678, 1.076), (-.7, .684, 1.058), (-1.0, .694, 1.018), (-1.4, .728, .928), (-1.7, .770, .848), (-1.93, .806, .800), (-2.05, .82, .775))   # z: x, y of the roof's edge
ease = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1))
def flare(z, y, x):
    for a in AXLE.values():
        r = np.hypot(z - a, (y - ARCH_Y)); t = np.clip((r - ARCH_R - .042) / (FLARE_W - .042), 0, 1); w = np.where(r < ARCH_R - .02, 0, (1 - t * t * (3 - 2 * t))) * ease((CREST(z) - .004 - y) / .072); low = np.clip((y - .13) / .16, .35, 1)
        x = np.maximum(x, x + (FLARE_X - x) * w * low)
    return x
SIDE_T = PchipInterpolator((0, .10, .35, .70, 1.0, 1.45, 1.80, 2.0), (-.052, -.022, -.018, -.007, 0, -.012, -.030, -.056))
def side(z, y):
    """the flank: how far out at z, y"""
    c = CREST(z); t = np.where(y < .585, (y - .15) / .435, 1 + (y - .585) / np.maximum(c - .585, .02)); return flare(z, y, WIDEST(z) + SIDE_T(np.clip(t, 0, 2)))
def bulge(x, z):
    """the hood's tongue, ahead of the engine's opening"""
    w = np.interp(z, (1.37, 1.47, 1.76, 1.90), (.20, .165, .085, .0)); t = np.clip(np.abs(x) / np.maximum(w, 1e-3), 0, 1)
    return .034 * np.interp(z, (.80, .92, 1.45, 1.80, 1.90), (0, 1, 1, .55, 0)) * (1 - t * t) ** 1.2
def top(x, z):
    """hood, shoulders and rear deck: how high at x, z"""
    c, o = CREST(z), WIDEST(z) - .056; d = np.maximum(o - np.abs(x), 0); s = .017 * (1 - np.exp(-d / .035)); k = np.clip(np.abs(x) / o, 0, 1); return c + s + (MIDDLE(z) - c - .017) * (1 - k ** 2.2) + bulge(x, z)
def roof(x, z):
    d = DRIP(z); c = ROOF(z); return c - (c - d[1]) * np.clip(np.abs(x) / d[0], 0, 1.1) ** 2.7
def belt(z): return np.array([WIDEST(z) - .118, CREST(z) - .004])
def pillar(z, y):
    b, d = belt(z), DRIP(z); t = np.clip((y - b[1]) / np.maximum(d[1] - b[1], .012), 0, 1); return b[0] + (d[0] - b[0]) * t + .016 * np.sin(np.pi * t) * np.clip((d[1] - b[1]) / .2, 0, 1)
def nose(x, y):
    """the front face without its bumper: how far ahead"""
    x = np.abs(x); lean = np.interp(y, (.10, .16, .30, .43, .47, .66, .72), (-.02, .0, -.015, -.035, -.062, -.010, -.012)); return 2.205 - .055 * (x / .85) ** 2 - .17 * np.clip((x - .70) / .235, 0, 1) ** 2.4 + lean
def tail(x, y):
    x = np.abs(x); lean = np.interp(y, (.17, .30, .40, .47, .50, .70, .765, .80), (-.105, -.040, -.018, -.022, -.030, -.004, .012, .010)); return -(2.425 - .028 * (x / .85) ** 2 - .15 * np.clip((x - .74) / .20, 0, 1) ** 2.4 + lean)

FRONT_Z, REAR_Z = 2.005, -2.255                          # where the flank hands over to the nose and the tail
def nose_at(x, y): e = float(side(FRONT_Z, min(max(y, .15), CREST(FRONT_Z)))); t = np.clip((x - .74) / max(e - .74, .05), 0, 1) ** 2.2; return np.array([x, y, float(nose(min(x, .74), y)) * (1 - t) + FRONT_Z * t])
def tail_at(x, y): e = float(side(REAR_Z, min(max(y, .22), CREST(REAR_Z)))); t = np.clip((x - .72) / max(e - .72, .05), 0, 1) ** 2.2; return np.array([x, y, float(tail(min(x, .72), y)) * (1 - t) + REAR_Z * t])
def rim(at, z, y0):
    """the edge the hood shares with the nose (the deck with the tail), from the middle to the flank: (x, y, z)"""
    o = []
    for x in (0, .12, .25, .38, .50, .62, .72, .79, .85):
        y = y0
        for _ in range(4): q = at(x, y); y = float(top(x, q[2]))
        o.append((x, y, float(at(x, y)[2])))
    return o
# ---- a surface over a flat outline, cut and pushed in where its details are
class Cut:
    def __init__(s, poly, depth, push=None, uv=None, flag=MATTE, wall=None, wflag=MATTE, hole=False, inner=0): s.p = Polygon(poly); s.d = depth if callable(depth) else (lambda q: depth); s.push = push; s.uv = uv; s.f = flag; s.wall = wall; s.wf = wflag; s.hole = hole; s.inner = inner
def dense(p, step):
    o = []; n = len(p)
    for i in range(n):
        a, b = np.array(p[i], float), np.array(p[(i + 1) % n], float); k = max(1, int(math.ceil(np.linalg.norm(b - a) / step))); o += [a + (b - a) * j / k for j in range(k)]
    return o
def line(p, step): return dense(list(p) + [p[-1]], step)[:-1] + [np.array(p[-1], float)]
def patch(outline, at, uv, out, pts=(), lines=(), cuts=(), step=.25, cstep=.12, flag=PAINT, clear=.022, uvflip=None):
    """triangles of the surface `at`(a, b) -> point inside `outline`; `out` the way it faces; pts: more points of the net"""
    P = Polygon(outline); V = []; E = []; idx = {}
    def add(q):
        k = (round(q[0], 5), round(q[1], 5))
        if k not in idx: idx[k] = len(V); V.append(Vector(k))
        return idx[k]
    def loop(q, closed=True):
        i = [add(v) for v in q]
        E.extend((a, b) for a, b in zip(i, i[1:] + (i[:1] if closed else [])) if a != b)
    loop(dense(outline, step)); rings = [P.exterior]
    for c in cuts: loop(dense(list(c.p.exterior.coords)[:-1], cstep)); rings.append(c.p.exterior)
    for l in lines: loop(line(l, step), False)
    LS = [shapely.LineString(l) for l in lines]
    for q in pts:
        g = Point(q)
        if P.contains(g) and all(r.distance(g) > clear for r in rings) and all(l.distance(g) > clear for l in LS): add(q)
    v, _, f, *_ = delaunay_2d_cdt(V, E, [], 0, 1e-6); v = np.array([tuple(q) for q in v]); L = []; reg = []; tr = []
    for t in f:
        c = v[list(t)].mean(0); g = Point(c); a = np.linalg.det(np.array([v[t[1]] - v[t[0]], v[t[2]] - v[t[0]]]))
        if abs(a) < 2e-7 or not P.contains(g): continue
        r = -1
        for i, q in enumerate(cuts):
            if q.p.contains(g): r = i
        tr.append(t); reg.append(r)
    base = np.array([at(*q) for q in v]); h = 2e-3; out = np.array(out, float)
    def normal(q):
        n = np.cross(np.array(at(q[0] + h, q[1])) - at(q[0] - h, q[1]), np.array(at(q[0], q[1] + h)) - at(q[0], q[1] - h)); n = unit(n); return n if n @ out > 0 else -n
    N = np.array([normal(q) for q in v])
    def place(i, r):
        if r < 0: return base[i]
        c = cuts[r]; return base[i] + (np.array(c.push, float) if c.push is not None else -N[i]) * c.d(v[i])
    ed = collections.defaultdict(list)
    for t, r in zip(tr, reg):
        for i in range(3): ed[frozenset((t[i], t[(i + 1) % 3]))].append((r, t))
        if r >= 0 and cuts[r].hole: continue
        c = cuts[r] if r >= 0 else None; Q = [place(i, r) for i in t]
        if c is None: n = [N[i] for i in t]
        else:
            fn = unit(np.cross(Q[1] - Q[0], Q[2] - Q[0])); fn = fn if fn @ out > 0 else -fn; n = [fn] * 3 if c.push is None or abs(c.d(v[t[0]]) - c.d(v[t[1]])) + abs(c.d(v[t[0]]) - c.d(v[t[2]])) > 1e-4 else [N[i] for i in t]
        u = (c.uv if c and c.uv is not None else uv); L.append(T(Q, n, [u(*v[i]) if callable(u) else u for i in t], c.f if c else flag))
    for e, l in ed.items():
        if len(l) != 2 or l[0][0] == l[1][0] or len(e) < 2: continue
        (r0, t0), (r1, t1) = sorted(l, key=lambda q: q[0]); a, b = tuple(e); c = cuts[r1]
        if c.hole and not c.inner: continue
        A, B = place(a, r0), place(b, r0); C, D_ = ((A + -N[a] * c.inner, B + -N[b] * c.inner) if c.hole else (place(a, r1), place(b, r1)))
        if max(np.linalg.norm(C - A), np.linalg.norm(D_ - B)) < 6e-4: continue
        w = v[list(t1)].mean(0); g = (base[list(t1)].mean(0)) - (base[a] + base[b]) / 2; n = np.cross(B - A, (C - A) + (D_ - B)); n = unit(n); n = n if n @ g > 0 else -n; proud = (C + D_ - A - B) @ (N[a] + N[b]) > 0; n = -n if proud and not c.hole else n
        W = c.wall if c.wall is not None else uv; W = W(a, b, v) if getattr(W, 'edge', False) else W
        ua, ub = (W(*v[a]), W(*v[b])) if callable(W) else (W, W)
        for q in (((A, ua), (B, ub), (D_, ub)), ((A, ua), (D_, ub), (C, ua))):
            if np.linalg.norm(np.cross(q[1][0] - q[0][0], q[2][0] - q[0][0])) > 1e-8: L.append(T([x[0] for x in q], [n] * 3, [x[1] for x in q], c.wf))
    return L
def mirror(L):
    F = np.array([-1, 1, 1.]); return [T([p * F for p in t.P], [n * F for n in t.N], t.U, t.f) for t in L]
def both(L): return L + mirror(L)
def smooth(L, deg=62):
    """one normal where two surfaces meet in a rounded edge"""
    g = collections.defaultdict(list); c = math.cos(math.radians(deg)); new = []
    for t in L:
        for i in range(3): g[k3(t.P[i])].append((t, i))
    for v in g.values():
        for t, i in v:
            s = {k3(q.N[j]): q.N[j] for q, j in v if q.f == t.f and q.N[j] @ t.N[i] > c}; new.append((t, i, unit(sum(s.values()))))
    for t, i, n in new: t.N[i] = n
    return L
S = skin.sw                                              # a swatch's place
def grid(R, uv, f=MATTE, close=False, ref=None):
    """rows of points -> triangles with smooth normals"""
    R = np.array(R, float); a, b = R.shape[:2]; L = []; acc = np.zeros_like(R); q = []
    for i in range(a - 1):
        for j in range(b if close else b - 1): q.append(((i, j), (i + 1, j), (i + 1, (j + 1) % b), (i, (j + 1) % b)))
    for k in q:
        n = np.cross(R[k[2]] - R[k[0]], R[k[3]] - R[k[1]])
        for c in k: acc[c] += n
    if ref is not None:
        c0 = R.reshape(-1, 3).mean(0) if ref == 'out' else None
        s = np.sum((R - c0) * acc) if ref == 'out' else np.sum(acc @ np.array(ref, float))
        if s < 0: acc = -acc
    for n_, k in enumerate(q):
        us = [uv(i, j if not (close and w in (2, 3) and j == 0) else b) if callable(uv) else uv for w, (i, j) in enumerate(k)]
        for t in ((0, 1, 2), (0, 2, 3)):
            P = [R[k[x]] for x in t]
            if np.linalg.norm(np.cross(P[1] - P[0], P[2] - P[0])) > 1e-9: L.append(T(P, [acc[k[x]] for x in t], [us[x] for x in t], f))
    return L
def fan(ring, uv, n, f=MATTE):
    ring = [np.array(p, float) for p in ring]; return [T([ring[0], ring[i], ring[i + 1]], [n] * 3, [uv(p) if callable(uv) else uv for p in (ring[0], ring[i], ring[i + 1])], f) for i in range(1, len(ring) - 1)]
def box(lo, hi, u, f=MATTE, skip=''):
    lo, hi = np.array(lo, float), np.array(hi, float); L = []
    for ax in range(3):
        for s in (0, 1):
            if 'xyz'[ax] + '-+'[s] in skip: continue
            a, b = [(1, 2), (0, 2), (0, 1)][ax]; c = []
            for p, q in ((0, 0), (1, 0), (1, 1), (0, 1)): v = lo.copy(); v[ax] = (lo, hi)[s][ax]; v[a] = (lo, hi)[p][a]; v[b] = (lo, hi)[q][b]; c.append(v)
            n = np.zeros(3); n[ax] = 2 * s - 1; w = [u(p) if callable(u) else u for p in c]; L += [T([c[i] for i in t], [n] * 3, [w[i] for i in t], f) for t in ((0, 1, 2), (0, 2, 3))]
    return L
def tube(c, r, z0, z1, seg, u, f=MATTE, axis=2, inside=False, r1=None, start=0.):
    """a round side; u(k, along) for k from 0 to 1 round it"""
    c = np.array(c, float); r1 = r if r1 is None else r1; L = []; e = np.eye(3)[axis]; a, b = np.eye(3)[(axis + 1) % 3], np.eye(3)[(axis + 2) % 3]
    p = lambda t, rr, z: c + e * z + (a * math.cos(t) + b * math.sin(t)) * rr
    for i in range(seg):
        t0, t1 = [start + 2 * math.pi * k / seg for k in (i, i + 1)]; sl = (r - r1) / max(abs(z1 - z0), 1e-6) * np.sign(z1 - z0); n0, n1 = [unit(a * math.cos(t) + b * math.sin(t) + e * sl) * (-1 if inside else 1) for t in (t0, t1)]
        q = [(p(t0, r, z0), n0, (i / seg, 0)), (p(t1, r, z0), n1, ((i + 1) / seg, 0)), (p(t1, r1, z1), n1, ((i + 1) / seg, 1)), (p(t0, r1, z1), n0, (i / seg, 1))]
        for t in ((0, 1, 2), (0, 2, 3)): L.append(T([q[k][0] for k in t], [q[k][1] for k in t], [u(*q[k][2]) if callable(u) else u for k in t], f))
    return L
def disc(c, r, seg, u, n, f=MATTE, r0=0.):
    """a flat round face (or a ring from r0) towards n; u(right, up) in shares of r"""
    c = np.array(c, float); n = unit(np.array(n, float)); a = unit(np.cross([0, 1, 0], n)) if abs(n[1]) < .9 else np.array([1., 0, 0]); b = np.cross(n, a); q = []
    pt = lambda t, k: (c + (a * math.cos(t) + b * math.sin(t)) * r * k, (u(math.cos(t) * k, math.sin(t) * k) if callable(u) else u)); L = []
    for i in range(seg):
        t0, t1 = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg; k = r0 / r
        if k: A = [pt(t0, k), pt(t0, 1), pt(t1, 1), pt(t1, k)]; Q = [(A[0], A[1], A[2]), (A[0], A[2], A[3])]
        elif i in (0, seg - 1): continue
        else: Q = [(pt(0, 1), pt(t0, 1), pt(t1, 1))]
        L += [T([x[0] for x in w], [n] * 3, [x[1] for x in w], f) for w in Q]
    return L
def turned(L, f): return [T([f(p) for p in t.P], t.N, t.U, t.f) for t in L]

# ---- the skin
def mesh(xs, ys): return [(x, y) for x in xs for y in ys]
def arch(a, n=16, r=ARCH_R, y0=.15):
    s = math.asin((y0 - ARCH_Y) / r); return [(a + r * math.cos(t), ARCH_Y + r * math.sin(t)) for t in np.linspace(math.pi - s, s, n)]      # from its rear foot over the top to the front one
ARCH_N = 17; ARCH_T = np.linspace(math.pi - math.asin((.15 - ARCH_Y) / ARCH_R), math.asin((.15 - ARCH_Y) / ARCH_R), ARCH_N); CROWN = [t for t in ARCH_T if math.sin(t) > .6]
def rows():
    """the z's all the skins share, so that their triangles meet in even strips; over the wheels the arches' own"""
    f, b = [np.array([a + ARCH_R * math.cos(t) for t in CROWN]) for a in (AXLE['front'], AXLE['rear'])]; return np.r_[REAR_Z, -2.13, -1.99, -1.86, -1.74, b, -.95, np.linspace(-.80, .72, 7), .84, .96, f, 1.77, 1.85, 1.93, FRONT_Z]
FRONT_Y, REAR_Y = [[float(v) for v in np.linspace(y, float(CREST(z)), 6)] for y, z in ((.15, FRONT_Z), (.22, REAR_Z))]
def flank():
    zs = rows(); crest = [(z, float(CREST(z))) for z in zs]; r, f = arch(AXLE['rear'], ARCH_N), arch(AXLE['front'], ARCH_N); out = [(FRONT_Z, y) for y in FRONT_Y[-2:0:-1]] + [(FRONT_Z, .15), *f[::-1], *r[::-1]] + [(REAR_Z, y) for y in REAR_Y[:-1]] + crest; pts = []
    for a in AXLE.values():
        for d in (.042, FLARE_W, .135): pts += [(a + (ARCH_R + d) * math.cos(t), ARCH_Y + (ARCH_R + d) * math.sin(t)) for t in ARCH_T[1:-1] if math.sin(t) <= .6 and ARCH_Y + (ARCH_R + d) * math.sin(t) > .165]
        for t in CROWN: z, y = a + ARCH_R * math.cos(t), ARCH_Y + ARCH_R * math.sin(t); h = float(CREST(z)) - .024 - y; pts += [(z, y + e) for e in ((h * .5,) if h < .08 else (.042, FLARE_W) if h > .1 else (.045,))]
    out_of = lambda q: all(math.hypot(q[0] - a, q[1] - ARCH_Y) > ARCH_R + .165 for a in AXLE.values())
    far = [q for q in mesh(zs[1:-1], (.182, .33, .47, .585, .68)) if out_of(q)] + [(z, float(CREST(z)) - .024) for z in zs[1:-1]]
    dark = S('dark'); ramp = lambda q: .058 * np.clip((skin.VENT_Z[1] - q[0]) / (skin.VENT_Z[1] - skin.VENT_Z[0]), 0, 1) ** 1.1
    cuts = [Cut(skin.VENT, ramp, push=(-1, 0, 0), uv=skin.side_uv, flag=PAINT, wall=S('shade'), wflag=PAINT), Cut(skin.MARK_FRAME, -.005, uv=dark, flag=MATTE, wall=dark), Cut(skin.SIDE_MARK, .002, uv=skin.uv_box(skin.SIDE_MARK, skin.AMBER), flag=MATTE, wall=dark)]
    L = patch(out, lambda z, y: np.array([float(side(z, y)), y, z]), skin.side_uv, (1, 0, 0), pts + far, cuts=cuts, step=.40, cstep=.2, clear=.014)
    for name, a in AXLE.items():                         # the lip turned in, and the dark well
        A = arch(a, ARCH_N); X = [float(side(z, y)) for z, y in A]
        L += [q for q in grid([[(x, y, z) for (z, y), x in zip(A, X)], [(x - .05, ARCH_Y + (y - ARCH_Y) * .985, a + (z - a) * .985) for (z, y), x in zip(A, X)]], S('dark'), BOTH, ref=None)]
        L += grid([[(x - .05, y, z) for (z, y), x in zip(A, X)], [(.60, y, z) for z, y in A]], S('dark'), BOTH); L += fan([(.60, y, z) for z, y in A], S('dark'), np.array([1., 0, 0]), BOTH)
    return L
UNDER_Y = lambda z: np.interp(z, (-2.45, -2.255, -1.640, 1.672, 2.005, 2.25), (.205, .2180, .1485, .1485, .1475, .126)); WELL_X = .60; FOOT = math.sqrt(ARCH_R ** 2 - (.15 - ARCH_Y) ** 2)
def under():
    """the floor, from the nose to the tail and round the wheel wells, with what hangs below it: a half"""
    a, b = AXLE['front'], AXLE['rear']; sill = lambda zs: [(float(side(z, .152)) + .005, z) for z in zs]
    nose_ = [(x, float(nose_at(x, .127)[2])) for x in (0, .3, .55, .74, .85, .93)]; tail_ = [(x, float(tail_at(x, .19)[2])) for x in (.86, .72, .4, 0)]
    out = nose_ + sill((FRONT_Z, 1.85, a + FOOT)) + [(WELL_X, a + FOOT), (WELL_X, a - FOOT)] + sill((a - FOOT, .6, .1, -.4, b + FOOT)) + [(WELL_X, b + FOOT), (WELL_X, b - FOOT)] + sill((b - FOOT, -1.95, REAR_Z)) + tail_
    uv = lambda x, z: skin.uv_box([(0, -2.45), (1.1, 2.25)], skin.UNDER)(x, z)
    L = patch(out, lambda x, z: np.array([x, float(UNDER_Y(z)), z]), uv, (0, -1, 0), mesh((.2, .42), np.linspace(-2.05, 1.95, 9)), step=.6, clear=.05, flag=MATTE)
    rod = lambda c, r, z0, z1, n=6: tube((c[0], c[1], 0), r, z0, z1, n, S('steel'))
    L += rod((.24, .150), .036, .55, -1.45) + rod((.569, .205), .040, -1.98, -2.30); L += box((.16, .118, -1.30), (.33, .17, -.80), S('steel'), skip='y+')       # the exhaust, its silencer
    L += box((.40, .150, -2.10), (.74, .245, -1.80), S('steel'), skip='y+')                                                     # the rear box
    L += box((0, .108, 1.02), (.15, .17, 1.50), S('edge'), skip='y+x-') + box((0, .120, .30), (.10, .17, .98), S('edge'), skip='y+x-')       # sump and gearbox
    L += box((0, .125, b - .13), (.13, .20, b + .13), S('edge'), skip='y+x-') + tube((0, .165, b), .030, 0, WELL_X, 6, S('steel'), axis=0)          # the rear axle
    return L
def upper():
    zs = rows()[::-1]; edge = [(float(WIDEST(z)) - .056, z) for z in zs]
    front = [(x, z) for x, y, z in rim(nose_at, FRONT_Z, .70)]; back = [(x, z) for x, y, z in rim(tail_at, REAR_Z, .79)][::-1]
    hole = [(0, .60), (.80, .55), (.845, .3), (.84, -1.05), (.66, -1.45), (0, -1.55)]
    pts = [(x, z) for z in [*zs[(zs > .8) | (zs < -1.82)], 2.10, -2.34] for x in (.0, .10, .24, .48, .68)] + [(float(WIDEST(z)) - .056 - d, z) for z in zs[1:-1] for d in (.034, .10)]
    L = patch(front + edge + back, lambda x, z: np.array([x, float(top(x, z)), z]), skin.top_uv, (0, 1, 0), pts, cuts=[Cut(hole, 0, hole=True), Cut(skin.BAY, .085, push=(0, -1, 0), uv=S('dark'), wall=S('dark'))], step=.30, cstep=.14, clear=.02)
    return L
def cabin():
    zs = np.r_[.70, .60, .50, .40, .30, .17, .05, -.12, -.35, -.60, -.80, -1.0, -1.2, -1.4, -1.6, -1.78, -1.98]; ps = np.r_[zs[:-1], -1.87]; D = [(z, float(DRIP(z)[1])) for z in ps]; base = [(z, float(belt(z)[1])) for z in ps[::-1]]       # the pillar ends where it dips under the deck
    trim = S('trim'); glass = [Cut(p, .010, uv=skin.side_uv, flag=GLASS, wall=trim) for p in skin.SIDE_GLASS]
    L = patch(D + base[:-1], lambda z, y: np.array([float(pillar(z, y)), y, z]), skin.side_uv, (1, .3, 0), [(z, float(belt(z)[1]) * (1 - k) + float(DRIP(z)[1]) * k) for z in zs[1:-1] for k in (.33, .67)], cuts=glass, step=.40, cstep=.24, clear=.014)
    wb = [(x, .80 - .115 * (x / .86) ** 2.2) for x in np.linspace(0, .86, 8)]; edge = [(float(DRIP(z)[0]), z) for z in zs]; pts = [(x * float(DRIP(z)[0]), z) for z in zs[1:-1] for x in (0, .30, .60, .84, .945)]
    L += patch(wb + edge + [(0, -1.98)], lambda x, z: np.array([x, float(roof(x, z)), z]), skin.top_uv, (0, 1, 0), pts, cuts=[Cut(p, .008, uv=skin.top_uv, flag=GLASS, wall=trim) for p in (skin.WINDSCREEN, skin.REAR_GLASS)], step=.40, cstep=.20, clear=.014)
    return L
def front():
    edge = [(x, y) for x, y, z in rim(nose_at, FRONT_Z, .70)][::-1]; at = G = nose_at
    corner = [(float(side(FRONT_Z, y)), y) for y in FRONT_Y]
    out = [(0, .125), (.955, .125)] + corner + edge
    into = (0, 0, -1)
    cuts = [Cut(skin.GRILLE, .085, push=into, uv=skin.front_uv, flag=MATTE, wall=S('black')), Cut(skin.HOUSING, .032, push=into, uv=skin.front_uv, flag=MATTE, wall=S('black')),
            Cut(skin.MOUTH, lambda q: .066 * float(np.clip((q[1] - .195) / .047, 0, 1)), push=into, uv=skin.front_uv, flag=PAINT, wall=skin.front_uv, wflag=PAINT), Cut(skin.NET, .082, push=into, uv=skin.front_uv, flag=MATTE, wall=S('black')),
            Cut(skin.DUCT, lambda q: .060 * float(np.clip((q[0] - .500) / .115, 0, 1)), push=into, uv=skin.front_uv, flag=PAINT, wall=skin.front_uv, wflag=PAINT), Cut(skin.FOG, .078, push=into, uv=S('deep'), flag=MATTE, wall=S('black')),
            Cut(skin.CHIN, lambda q: -.044 * float(np.clip((q[0] - .455) / .12, .30, 1)), push=into, uv=skin.front_uv, flag=PAINT, wall=skin.front_uv, wflag=PAINT)]
    L = patch(out, at, skin.front_uv, (0, 0, 1), mesh((0, .19, .38, .57, .74, .83, .90, .955), (.16, .32, .42, .47, .69)), cuts=cuts, step=.30, cstep=.22, clear=.022)
    # the slats before the lamps
    xs = np.r_[0, .26, .53, .74, .83, .903]
    for i in range(skin.SLATS):
        y = .492 + (.652 - .492) * i / (skin.SLATS - 1); pt = lambda x, dy, dz: np.array([x, y + dy, G(x, y)[2] - .010 + dz])
        x1 = [min(x, .901 - .012 * (skin.SLATS - 1 - i) / 8 + .006 * (i > 5)) for x in xs]; L += grid([[pt(x, .003, -.012) for x in x1], [pt(x, .0034, 0) for x in x1], [pt(x, -.0034, 0) for x in x1]], lambda r, c: S('slat' if r else 'slattop'), BOTH, ref=(0, .3, 1))
    x, y, r = skin.FOGL; z = G(x, y)[2]; L += disc((x, y, z - .030), r, 14, skin.round_uv(skin.FOGP), (0, 0, 1)); L += tube((x, y, z - .078), r * 1.18, 0, .050, 14, S('black')); L += disc((x, y, z - .028), r * 1.18, 14, S('steel'), (0, 0, 1), r0=r * .96)
    # the bumper's bar, round the corner and along the flank
    prof = [(.478, -.012), (.474, .022), (.458, .040), (.436, .040), (.420, .024), (.414, -.012)]
    path = [(x, 0) for x in (0, .2, .4, .60, .74)]; R = [[np.array([x, y, G(x, .445)[2] + d]) for y, d in prof] for x, _ in path]; U = [[skin.front_uv(x, y) for y, d in prof] for x, _ in path]
    for x in (.85, .93): t = np.clip((x - .74) / .25, 0, 1) * .9; n = np.array([math.sin(t), 0, math.cos(t)]); q = G(x, .445); R.append([np.array([q[0], y, q[2]]) + n * d for y, d in prof]); U.append([skin.front_uv(x, y) for y, d in prof])
    for z, k in ((2.012, .85), (1.94, .62), (1.86, .34), (1.78, 0)): n = unit(np.array([1., 0, .5 if z > 2 else 0.])); R.append([np.array([float(side(z, y)), y, z]) + n * (d * k if d > 0 else d) for y, d in prof])      # it melts into the fender
    L += grid(R, S('body'), PAINT)
    # the splitter: a black blade under it all, its corners turned up
    X = (0, .32, .42, .485, .66, .85, .955, 1.005, 1.010); e0 = [G(min(x, .955), .15)[2] for x in X]; e0[-2:] = [1.91, 1.76]; fwd = (.050, .050, .056, .080, .084, .076, .060, .02, -.01); Y = [.108, .108, .106, .094, .094, .098, .106, .118, .128]
    rows_ = [[(x, y + .020, z - .10) for x, y, z in zip(X, Y, e0)], [(x * (1 + .025 * (x > .8)), y + .018, z + d) for x, y, z, d in zip(X, Y, e0, fwd)], [(x * (1 + .025 * (x > .8)), y, z + d) for x, y, z, d in zip(X, Y, e0, fwd)], [(x * .96, y, z - .22) for x, y, z in zip(X, Y, e0)]]
    for k in range(3): L += grid(rows_[k:k + 2], S(('carbon', 'edge', 'dark')[k]), BOTH, ref=((0, 1, 0), (0, 0, 1), (0, -1, 0))[k])
    return L
def rear():
    edge = [(x, y) for x, y, z in rim(tail_at, REAR_Z, .79)][::-1]; at = tail_at
    corner = [(float(side(REAR_Z, y)), y) for y in REAR_Y]; D = S('dark'); up = (0, 0, 1)
    cuts = [Cut(skin.PANEL, skin.PANEL_DEPTH, push=up, uv=skin.rear_uv, flag=MATTE, wall=skin.rear_uv, wflag=PAINT)] + [Cut(p, .036, push=up, uv=S('black'), flag=MATTE, wall=S('black')) for p in skin.BEZELS] + [Cut(p, .044, push=up, uv=skin.uv_box(p, skin.LENS), flag=GLASS, wall=S('dark')) for p in skin.LAMPS] + [Cut(skin.PLATE, .020, push=up, uv=skin.rear_uv, flag=PAINT, wall=S('shade'), wflag=PAINT), Cut(skin.TUNNEL, .05, push=up, uv=D, flag=MATTE, wall=S('black'))]
    L = patch([(0, .18), (.86, .18)] + corner + edge, at, skin.rear_uv, (0, 0, -1), mesh((0, .2, .4, .6, .72, .80, .87), (.30, .42, .478, .752)), cuts=cuts, step=.30, cstep=.30, clear=.02)
    z = at(0, skin.CAP[1])[2]; r = skin.CAP[2]; c = (0, skin.CAP[1], z); half = lambda q: q
    P = [t for t in disc((0, skin.CAP[1], z - .022), r, 20, skin.round_uv(skin.CAPP), (0, 0, -1))] + tube((0, skin.CAP[1], z + .060), r, 0, -.082, 18, S('black'))
    x, y, r = skin.REVERSE; q = at(x, y); L += disc((x, y, q[2] - .008), r, 16, skin.round_uv(skin.FOGP), (.12, 0, -1)); L += tube((x, y, q[2] + .02), r * 1.14, 0, -.030, 16, S('black')); L += disc((x, y, q[2] - .010), r * 1.14, 16, S('steel'), (.12, 0, -1), r0=r * .95)
    # slats across the panel, from the cap to the lamps
    for i in range(5):
        y0 = .533 + .034 * i; xs = (.075, .22, .37, .508); f = lambda x, y, d: np.array([x, y, at(x, y)[2] + d]); w = [[f(x, y0 + .008, skin.PANEL_DEPTH) for x in xs], [f(x, y0 + .005, .034) for x in xs], [f(x, y0 - .005, .034) for x in xs], [f(x, y0 - .009, skin.PANEL_DEPTH) for x in xs]]
        for k in range(3): L += grid(w[k:k + 2], S(('edge', 'slat', 'dark')[k]), BOTH, ref=((0, 1, 0), (0, 0, -1), (0, -1, 0))[k])
        L += fan([q[-1] for q in w], S('black'), np.array([1., 0, 0]), BOTH)
    # the bumper: a flat face under a shelf, with a blunt lower edge that steps up over the plate
    low = lambda x: .416 if x < .21 else .368; prof = lambda x: [(.490, -.045), (.486, .034), (.476, .046), (low(x) + .014, .040), (low(x), .030), (low(x) - .002, -.014)]; R = []
    for x in (0, .195, .2099, .245, .42, .60, .72): x_ = x if x != .245 else .235; R.append([np.array([x_, y, at(x_, .44)[2] - d]) for y, d in prof(x)])
    for x in (.81, .885): t = np.clip((x - .72) / .24, 0, 1) * .9; n = np.array([math.sin(t), 0, -math.cos(t)]); q = at(x, .44); R.append([np.array([q[0], y, q[2]]) + n * d for y, d in prof(x)])
    for z, k in ((-2.262, .60), (-2.20, .24), (-2.13, .0)): n = unit(np.array([1., 0, -.5 if z < -2.2 else 0.])); R.append([np.array([float(side(z, y)), y, z]) + n * (d * k if d > 0 else max(d, -.014)) for y, d in prof(1)])
    R = [list(q) for q in zip(*R)]
    for k in range(5): L += grid(R[k:k + 2], S('body'), PAINT, ref=((0, 1, 0), (0, 1, -1), (.2, 0, -1), (0, -1, -1), (0, -1, 0))[k])
    # the diffuser: a black shelf with fins, and the four pipes
    zf = at(0, .22)[2]; L += grid([[(x, .262, at(min(x, .8), .26)[2] - .010) for x in (0, .36, .39)], [(x, .185, at(min(x, .8), .2)[2] - .045) for x in (0, .36, .39)], [(x, .150, -2.02) for x in (0, .36, .39)]], S('carbon'), BOTH, ref=(0, 0, -1))
    L += grid([[(x, .236, at(x, .24)[2] - .012) for x in (.73, .80, .88)], [(x, .185, at(x, .2)[2] - .035) for x in (.73, .80, .88)], [(x, .185, -2.20) for x in (.73, .80, .88)]], S('carbon'), BOTH, ref=(0, 0, -1))
    for x in (.115, .245, .375, .728): z = at(x, .22)[2]; L += box((x - .005, .128, z - .055), (x + .005, .255, z + .10), S('edge'), skip='z+')
    for x in skin.PIPES:
        c = (x, skin.PIPE_Y, -2.30); r = skin.PIPE_R; L += tube(c, r, .10, -.125, 12, skin.chrome_uv('dark')); L += disc((x, skin.PIPE_Y, -2.425), r, 12, S('steel'), (0, 0, -1), r0=r * .86); L += tube(c, r * .86, -.125, -.05, 12, S('deep'), inside=True); L += disc((x, skin.PIPE_Y, -2.35), r * .86, 12, S('deep'), (0, 0, -1))
    return L, P
BADGE_LIFT = (.0055, .0085); BADGE_SPAN = .93            # m the snake and the word stand off the cap; the picture's circle as a share of the cap
def badge(path):
    """the emblem on the tail's cap, standing off it in metal: rounded faces, polished sides; seen from behind, x to the right"""
    k = skin.CAP[2] * BADGE_SPAN / (skin.BADGE / 2); z0 = float(tail_at(0, skin.CAP[1])[2]) - .022; at = lambda q, h: np.array([(q[0] - skin.BADGE / 2) * k, skin.CAP[1] - (q[1] - skin.BADGE / 2) * k, z0 - h]); L = []
    for g, h, uv, steep in [(skin.badge_snake(path), BADGE_LIFT[0], skin.snake_uv, .75)] + [(Polygon(w), BADGE_LIFT[1], skin.word_uv, .35) for w in skin.WORD]:
        g = shapely.geometry.polygon.orient(g, -1); c = [np.array(q) for q in list(g.exterior.coords)[:-1]]; n = len(c); O = []
        for i in range(n):                               # which way is out, at each corner
            o = np.zeros(2)
            for a, b in ((c[i - 1], c[i]), (c[i], c[(i + 1) % n])): e = np.array([b[1] - a[1], a[0] - b[0]]); m_ = (a + b) / 2; e = e / max(np.linalg.norm(e), 1e-9); o += e if not g.contains(Point(m_ + e * .3)) else -e
            O.append(o / max(np.linalg.norm(o), 1e-9))
        no = {tuple(np.round(q, 4)): unit(np.array([o[0] * steep, -o[1] * steep, -1.])) for q, o in zip(c, O)}
        for t in shapely.constrained_delaunay_triangles(g).geoms: v = list(t.exterior.coords)[:3]; L.append(T([at(q, h) for q in v], [no[tuple(np.round(q, 4))] for q in v], [uv(*q) for q in v], PAINT))
        for i in range(n):
            a, b = c[i], c[(i + 1) % n]; e = np.array([b[1] - a[1], a[0] - b[0]]); e = e if not g.contains(Point((a + b) / 2 + e / max(np.linalg.norm(e), 1e-9) * .3)) else -e; w = unit(np.array([e[0], -e[1], 0.])); q = [at(a, -.001), at(b, -.001), at(b, h), at(a, h)]
            L += [T([q[x] for x in t], [w] * 3, [S('chrome')] * 3, PAINT) for t in ((0, 1, 2), (0, 2, 3))]
    return L
def wing():
    L = []; up = skin.WING_Y; prof = [(-2.035, .000), (-2.10, .017), (-2.24, .026), (-2.37, .040), (-2.372, .035), (-2.24, .008), (-2.10, -.010)]; X = (0, .5, .915)
    L += grid([[(x, up + y, z) for z, y in prof] for x in X], lambda i, j: S('carbon'), MATTE, close=True, ref='out')
    e = [(-2.02, .022), (-2.02, -.045), (-2.10, -.085), (-2.36, -.060), (-2.385, .060), (-2.33, .062)]
    for s in (0, .010): L += fan([(.912 + s, up + y, z) for z, y in e], S('edge' if s else 'black'), np.array([1. if s else -1., 0, 0]), BOTH)
    for x in (.515, .545): pass
    g = float(top(.53, -2.13)) - .006
    for q in ([(-2.130, up), (-2.232, up), (-2.224, up - .022), (-2.136, up - .022)], [(-2.136, up - .022), (-2.158, up - .022), (-2.092, g), (-2.066, g)], [(-2.202, up - .022), (-2.224, up - .022), (-2.196, g), (-2.170, g)], [(-2.110, g + .055), (-2.186, g + .055), (-2.188, g + .040), (-2.104, g + .040)]):
        for x in (.523, .537): L += fan([(x, y, z) for z, y in q], S('edge' if x > .53 else 'black'), np.array([1. if x > .53 else -1., 0, 0]), BOTH)
    L += box((.500, float(top(.53, -2.12)) - .01, -2.205), (.560, float(top(.53, -2.12)) + .010, -2.055), S('black'), skip='y-'); return L
ENGINE_BACK = -.04
def engine():
    """the blower through the hood: covers, case, pulleys and belt, carburettors, scoop with three mouths"""
    ch, L = skin.chrome_uv, []; C = ch('bright')
    H = []                                               # a half, mirrored
    H += [T(t.P, t.N, t.U, t.f) for t in grid([[(.168, .752, z), (.182, .782, z), (.166, .806, z), (.128, .812, z), (.112, .795, z)] for z in (.985, 1.43)], lambda i, j: C(.05 + .11 * j, i), MATTE, ref='out')]
    H += fan([(.168, .752, 1.43), (.182, .782, 1.43), (.166, .806, 1.43), (.128, .812, 1.43), (.112, .795, 1.43)], S('chrome'), np.array([0, 0, 1.])); L += both(H)
    L += box((-.112, .745, .985), (.112, .822, 1.425), S('steel'), skip='y-')
    sec = [(.098, .822), (.104, .846), (.104, .905), (.088, .934), (.052, .948), (-.052, .948), (-.088, .934), (-.104, .905), (-.104, .846), (-.098, .822)]; k = [0, .10, .24, .33, .42, .58, .67, .76, .90, 1.]
    L += grid([[(x, y, z) for x, y in sec] for z in (.995, 1.405)], lambda i, j: skin.case_uv(k[j], i), MATTE, ref='out'); cap = lambda s: [(x * s, .885 + (y - .885) * s, 0) for x, y in sec]
    for z0, s0, z1, s1 in ((1.405, 1.05, 1.428, 1.05), (1.428, 1.05, 1.436, .80)): L += grid([[(x, y, z) for x, y, _ in cap(s)] for z, s in ((z0, s0), (z1, s1))], lambda i, j: C(k[j], i), MATTE, ref='out')
    L += fan([(x, y, 1.436) for x, y, _ in cap(.80)], lambda p: skin.plate_uv(p[0] / .09, (p[1] - .885) / .07), np.array([0, 0, 1.])); L += fan([(x, y, .995) for x, y in sec], S('steel'), np.array([0, 0, -1.]))
    y1, y2, r1, r2, z0, z1 = .885, .775, .052, .047, 1.475, 1.522
    L += tube((0, y1, 0), .034, 1.436, z0, 10, C); 
    for y, r in ((y1, r1), (y2, r2)): L += disc((0, y, z1 - .003), r * .96, 16, skin.round_uv(skin.PULLEY), (0, 0, 1)); L += disc((0, y, z0 + .003), r * .96, 12, S('steel'), (0, 0, -1))
    a = math.asin((r2 - r1) / (y1 - y2)); loop = [(r1 * math.cos(t), y1 + r1 * math.sin(t)) for t in np.linspace(a, math.pi - a, 9)] + [(r2 * math.cos(t), y2 + r2 * math.sin(t)) for t in np.linspace(math.pi - a, 2 * math.pi + a, 7)]
    L += grid([[(x, y, z) for x, y in loop] for z in (z0, z1)], lambda i, j: skin.belt_uv(j / 16, i), MATTE, close=True, ref='out'); inner = [(x * .90, (y1 if n < 9 else y2) + (y - (y1 if n < 9 else y2)) * .90) for n, (x, y) in enumerate(loop)]
    L += grid([[(x, y, z1) for x, y in loop], [(x, y, z1) for x, y in inner]], S('rubber'), BOTH, close=True, ref=(0, 0, 1))
    for z in (1.105, 1.295): L += box((-.078, .946, z - .062), (.078, .990, z + .062), lambda p, z=z: skin.carb_uv(p[2] - z, p[1]) if abs(abs(p[0]) - .078) < 1e-6 else skin.carb_uv(p[0], p[1]), skip='y-')
    L += both(tube((.104, .956, 0), .0045, 1.05, 1.36, 5, S('brass'))); L += box((-.074, .986, 1.03), (.074, .996, 1.37), S('steel'), skip='y-')
    # the scoop: rounded, wide at the mouths, low at the rear
    def ring(z, w, y0, h): t = np.linspace(0, 2 * math.pi, 15)[:-1] + math.pi / 14; q = lambda v, p: math.copysign(abs(v) ** p, v); return [(w * q(math.cos(a), .55), y0 + h * q(math.sin(a), .75), z) for a in t]
    R = [ring(1.360, .128, 1.040, .047), ring(1.22, .124, 1.038, .046), ring(1.08, .108, 1.030, .037), ring(1.035, .094, 1.024, .024)]; L += grid(R, lambda i, j: C(((j + .5) / 14 + .25) % 1 if j < 14 else (.5 / 14 + .25) % 1, i / 3), MATTE, close=True, ref='out'); L += fan(R[-1], S('chrome'), np.array([0, 0, -1.])); L += fan(R[0], S('steel'), np.array([0, 0, 1.]))
    for x in (-.083, 0, .083): L += tube((x, 1.040, 0), .0445, 1.352, 1.440, 14, C, r1=.0455); L += disc((x, 1.040, 1.440), .0455, 14, S('chrome'), (0, 0, 1), r0=.0395); L += tube((x, 1.040, 0), .0395, 1.440, 1.385, 14, S('deep'), inside=True); L += disc((x, 1.040, 1.385), .0395, 14, skin.round_uv(skin.FLAP), (0, 0, 1))
    return [T([p + [0, 0, ENGINE_BACK] for p in t.P], t.N, t.U, t.f) for t in L]
def small():
    """mirrors, handles, round vents, wipers, hood pins, winglets; then the antenna, on one side"""
    L = []; q = .985
    def egg(c, r, U, f): 
        R = []
        for t in np.linspace(.25, math.pi - .05, 6): R.append([np.array(c) + np.array([r[0] * math.sin(t) * math.cos(a), r[1] * math.sin(t) * math.sin(a), r[2] * math.cos(t)]) for a in np.linspace(0, 2 * math.pi, 11)[:-1]])
        return R
    R = egg((.985, .845, .455), (.078, .046, .070), 0, 0); g = [[p * [1, 1, 1] for p in r] for r in R]; g = [[np.array([p[0], p[1], max(p[2], .425)]) for p in r] for r in g]
    L += grid(g, S('body'), PAINT, close=True, ref='out'); L += disc((.985, .845, .424), .001, 6, S('glass'), (0, 0, -1)) [:0]; L += fan([(.985 + .068 * math.cos(a), .845 + .040 * math.sin(a), .4235) for a in np.linspace(0, 2 * math.pi, 13)[:-1]], S('mirror'), np.array([0, 0, -1.]), GLASS)
    L += box((.875, .775, .448), (.935, .835, .475), S('black'), skip='x+')
    z0, z1, y = -.565, -.40, .672; x = [float(side(z, y)) for z in (z0, z1)]; L += box((min(x) - .01, y - .007, z0), (max(x) + .020, y + .008, z1), S('black'), skip='x-')
    c = skin.ROUND; x = float(pillar(*c)); n = unit(np.array([1, .55, 0])); L += disc(np.array([x, c[1], c[0]]) + n * .008, .040, 16, skin.round_uv(skin.VENTP), n)
    for x in (.12,): pass
    for x, xb, zb in ((.60, .16, .70),): a, b = np.array([x, float(roof(x, .735)) + .022, .755]), np.array([xb, float(roof(xb, .69)) + .012, .69]); s = np.array([0, .003, .010]); L += [T([a, b, b + s], [(0, 1, .3)] * 3, [S('black')] * 3, BOTH), T([a, b + s, a + s], [(0, 1, .3)] * 3, [S('black')] * 3, BOTH)]
    x, z = skin.PIN; y = float(top(x, z)); L += disc((x, y + .004, z), .026, 10, S('chrome'), (0, 1, .06)); L += tube((x, 0, z), .008, y, y + .026, 6, S('steel'), axis=1); L += disc((x, y + .026, z), .008, 6, S('chrome'), (0, 1, 0))
    A = []; b = np.array([-.86, float(top(.86, .86)), .86]); A += tube(b * [1, 0, 1], .0032, b[1], 1.14, 3, S('steel'), axis=1); A += tube(b * [1, 0, 1], .014, b[1] - .005, b[1] + .018, 6, S('chrome'), axis=1, r1=.005)
    return L, A
def wheel(half):
    """x outwards, about its middle: tyre, a deep lip, ten spokes with gaps cut through, brake"""
    R, L, seg = TYRE_R, [], 22; r0 = .250; rim = half - .008; f = half - .048; hub = .058
    P = [(-half + .01, .21, 'wall'), (-half + .008, R - .020, 'wall'), (-half + .040, R, 'tread'), (half - .040, R, 'tread'), (half - .010, R - .018, 'wall'), (half, .285, 'wall'), (half - .004, r0 + .008, 'wall')]
    for (x0, a, k0), (x1, b, k1) in zip(P, P[1:]):
        t = k0 == k1 == 'tread'; n = unit(np.array([-(b - a), x1 - x0]))
        for i in range(seg):
            q = []
            for x, r, j in ((x0, a, i), (x1, b, i), (x1, b, i + 1), (x0, a, i + 1)):
                g = 2 * math.pi * j / seg; nn = np.array([(x / half) * .9 * (abs(x) > half - .03) + 0., math.sin(g), math.cos(g)]) if not (r < .30) else np.array([np.sign(x), .12 * math.sin(g), .12 * math.cos(g)]); q.append((np.array([x, r * math.sin(g), r * math.cos(g)]), unit(nn), skin.tread_uv((i % 4 + (j - i)) / 4, (x + half) / (2 * half)) if t else skin.wall_uv((j % 7 + (7 if j - i and j % 7 == 0 else 0)) / 7, np.clip((R - r) / (R - r0), 0, 1))))
            for t_ in ((0, 1, 2), (0, 2, 3)): L.append(T([q[k][0] for k in t_], [q[k][1] for k in t_], [q[k][2] for k in t_], MATTE))
    U = lambda y, z: skin.wheel_uv(z / r0, y / r0)
    def ringed(xa, ra, xb, rb, u, n, sg=seg, fl=MATTE):
        for i in range(sg):
            q = [(np.array([x, r * math.sin(g), r * math.cos(g)]), unit(np.array([n[0], n[1] * math.sin(g), n[1] * math.cos(g)]))) for x, r, g in ((xa, ra, 2 * math.pi * i / sg), (xb, rb, 2 * math.pi * i / sg), (xb, rb, 2 * math.pi * (i + 1) / sg), (xa, ra, 2 * math.pi * (i + 1) / sg))]
            for t_ in ((0, 1, 2), (0, 2, 3)): L.append(T([q[k][0] for k in t_], [q[k][1] for k in t_], [u(q[k][0][1], q[k][0][2]) if callable(u) else u for k in t_], fl))
    ringed(half - .004, r0 + .008, rim, r0 - .004, U, (1, -.2)); ringed(rim, r0 - .004, f, .213, U, (.35, -1))
    H = []
    for k in range(10):
        c = math.pi * 2 * (k + .5) / 10; H.append([(r * math.cos(c + s), r * math.sin(c + s)) for r, s in ((.205, -.225), (.205, .225), (.084, .165), (.084, -.165))])
    circ = [(.213 * math.cos(2 * math.pi * i / seg), .213 * math.sin(2 * math.pi * i / seg)) for i in range(seg)]; dish = lambda r: f + .020 * np.clip((.213 - r) / .155, 0, 1)
    L += patch(circ, lambda z, y: np.array([dish(math.hypot(z, y)), y, z]), lambda z, y: U(y, z), (1, 0, 0), [(.07 * math.cos(t), .07 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 11)[:-1]], cuts=[Cut(h, 0, hole=True, inner=.024, wall=S('rim')) for h in H], step=1, cstep=1, flag=MATTE, clear=.003)
    ringed(dish(.07), .034, dish(.07) + .016, .030, S('rim'), (.2, 1), 8); L += [t for t in turned(disc((0, 0, 0), .030, 8, skin.round_uv(skin.HUBP), (1, 0, 0)), lambda p: p + [dish(.07) + .016, 0, 0])]
    back = f - .055; ringed(back, .075, back, .186, lambda y, z: skin.brake_uv(z / .186, y / .186), (1, 0), 16); ringed(f, .213, back - .03, .220, S('rim'), (0, -1), 12); L += turned(disc((0, 0, 0), .232, 12, S('deep'), (1, 0, 0), BOTH), lambda p: p + [back - .03, 0, 0])
    return L

def build(emblem=None):
    A, B, C = flank(), upper(), cabin(); U = under(); F = front(); R, cap = rear(); skins = A + B + C; print('a half: flank %d, hood and deck %d, cabin %d, nose %d, tail %d; engine %d, wing %d, small %d, a wheel %d; floor %d' % (*map(len, (A, B, C, F, R, engine(), wing(), small()[0])), len(wheel(.15)), len(U))); smooth(skins + F + R); L = both(skins + F + R + U); s, a = small()
    L += cap + (badge(emblem) if emblem else []) + both(wing() + s) + a + engine(); G = np.array([0, GROUND, MID]); wheels = []
    for name, sg, ax in ((':HLFW', -1, 'front'), (':HRFW', 1, 'front'), (':HLRW', -1, 'rear'), (':HRRW', 1, 'rear')):
        c = np.array([sg * TRACK[ax][0], TYRE_R, AXLE[ax]]) - G; w = wheel(TRACK[ax][1]); w = w if sg > 0 else mirror(w); w = [T([p + c for p in t.P], t.N, t.U, t.f) for t in w]; orient(w, -1); wheels.append((name, c, w))
    for t in L: t.P = [p - G for p in t.P]
    orient(L, -1); return L, wheels
def contact(B, W, div=8, rays=48, reach=.55):
    """how much of the sky each texel of the four charts sees, for the paint: 1 open, less in corners and low down"""
    from mathutils.bvhtree import BVHTree
    import cv2
    L = B + [t for w in W for t in w[2]]; V = [tuple(p) for t in L for p in t.P]; V += [(-9, -GROUND, -9), (9, -GROUND, -9), (0, -GROUND, 14)]; tree = BVHTree.FromPolygons(V, [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(L) + 1)])
    n = skin.SIDE // div; O = np.full((n, n), np.nan, 'f4'); k = np.arange(rays) + .5; z = np.sqrt(1 - k / rays); a = math.pi * (1 + 5 ** .5) * k; D = np.c_[np.cos(a) * np.sqrt(1 - z * z), np.sin(a) * np.sqrt(1 - z * z), z]
    for t in B:
        if t.f != PAINT or min(p[0] for p in t.P) < -1e-4: continue
        q = np.array([[u[0] * n, (1 - u[1]) * n] for u in t.U]); A = np.array([q[1] - q[0], q[2] - q[0]]).T
        if abs(np.linalg.det(A)) < .02: continue
        Ai = np.linalg.inv(A); lo, hi = np.floor(q.min(0) - .6).astype(int), np.ceil(q.max(0) + .6).astype(int)
        for y in range(max(lo[1], 0), min(hi[1], n)):
            for x in range(max(lo[0], 0), min(hi[0], n)):
                s, r = Ai @ (np.array([x + .5, y + .5]) - q[0])
                if min(s, r, 1 - s - r) < -.12: continue
                s, r = np.clip([s, r], 0, 1); p = t.P[0] * (1 - s - r) + t.P[1] * s + t.P[2] * r; m_ = unit(t.N[0] * (1 - s - r) + t.N[1] * s + t.N[2] * r); u = unit(np.cross(m_, [.3, .9, .2])); w = np.cross(m_, u); p = Vector(p + m_ * .006)
                O[y, x] = np.fmax(O[y, x], np.mean([1. if h is None else min(h / reach, 1) for h in (tree.ray_cast(p, Vector(d[0] * u + d[1] * w + d[2] * m_), reach)[3] for d in D)]))        # the most open of the surfaces that share the texel
    ok = np.isfinite(O); f = np.where(ok, O, 0).astype('f4'); num, den = cv2.GaussianBlur(f, (0, 0), 1.1), cv2.GaussianBlur(ok.astype('f4'), (0, 0), 1.1); far = cv2.GaussianBlur(f, (0, 0), 5) / np.maximum(cv2.GaussianBlur(ok.astype('f4'), (0, 0), 5), 1e-6)
    o = np.where(den > .02, num / np.maximum(den, 1e-6), np.where(far > 0, far, 1)); return cv2.resize((.50 + .50 * np.clip(o, 0, 1) ** .8).astype('f4'), (skin.SIDE, skin.SIDE), interpolation=cv2.INTER_CUBIC)
PAINTS = [(1, 236, 128, 118), (150, 200, 96, 118), (0, 0, 26, 122), (28, 235, 190, 118), (0, 0, 196, 122), (108, 190, 70, 118), (16, 240, 196, 118), (160, 22, 84, 122)]   # hue, saturation, brightness, shine; candy red first
def pack(B, W):
    lamps = []; g = GROUND
    for sg, h, t in ((-1, 'HFRE', 'TRRN'), (1, 'HFLO', 'TRLN')): lamps += [(h, (sg * skin.HEAD[0], skin.HEAD[1] - g, 2.18 - MID))] + [(t, (sg * float(np.mean([p[0] for p in q])), float(np.mean([p[1] for p in q])) - g, -2.43 - MID)) for q in skin.LAMPS[::2]]
    V, N, Ts, PS, F = [], [], [], [], []
    for name, c, L in [(':HB', np.zeros(3), B)] + W:
        fv, ft, idx = len(V), len(Ts), {}
        for t in L:
            ii = []
            for q, n in zip(t.P, t.N):
                k = (k3(q), tuple(np.round(n, 2) + 0.))
                if k not in idx: idx[k] = len(V); V.append(tuple(q - c)); N.append(tuple(n))
                ii.append(idx[k])
            Ts.append((ii, [tuple(u) for u in t.U])); F.append(t.f)
        PS.append((name, tuple(c), fv, len(V) - fv, ft, len(Ts) - ft))
    b = bytearray(m._pack_fce(m.blank_header(lamps, PAINTS, PAINTS), V, N, Ts, PS)); at = m.HEADER_SIZE + struct.unpack_from('<I', b, 0x18)[0]
    for i, f in enumerate(F): struct.pack_into('<I', b, at + i * 0x38 + 0x1c, f)
    b += bytes(max(0, len(Ts) * 0x84 - (len(b) - m.HEADER_SIZE)))         # the game wants 0x84 bytes a triangle behind the header; what is added nothing reads
    print('the file holds:', len(Ts) * 0x84 <= len(b) - m.HEADER_SIZE); return bytes(b)
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('out'); ap.add_argument('--badge', help="the picture for the tail's cap: the emblem in its circle, square"); a = ap.parse_args(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    B, W = build(a.badge);  (out / 'car.fce').write_bytes(pack(B, W)); hd = skin.make(contact(B, W), a.badge); hd.save(out / 'car00-hd.png'); (out / 'car00.tga').write_bytes(skin.small_tga(hd))
    ex = [{'x': round(sg * x, 4), 'y': round(skin.PIPE_Y - GROUND, 4), 'z': round(-2.425 - MID, 4), 'radius': skin.PIPE_R} for sg in (-1, 1) for x in skin.PIPES]; ex += [{'x': x, 'y': round(1.040 - GROUND, 4), 'z': round(1.440 + ENGINE_BACK - MID, 4), 'radius': .0395, 'aim': [0, .62, .78]} for x in (-.083, 0, .083)]; (out / 'exhausts.json').write_text(json.dumps({'about': "exhaust positions in the car model's own space (car.fce), metres: x right, y up, z forward; \"aim\" the way a pipe blows, straight back where it is left out: the last three are the blower's intakes. Written by tools/make_mac2.py.", 'exhausts': ex, 'flame': '#f87200'}, indent=2) + '\n')
    P = np.array([p for t in B for p in t.P]); print('%d triangles in the body, %d with the wheels; %s .. %s' % (len(B), len(B) + sum(len(w[2]) for w in W), P.min(0).round(3), P.max(0).round(3)))
if __name__ == '__main__': main()
