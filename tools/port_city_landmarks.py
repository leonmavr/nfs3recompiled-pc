#!/usr/bin/env python3
"""Raceway #5's landmarks: the casino by the sea with its square, its fountain and its turning sign, the church over the bridge, the
lighthouse on its headland.  The models are assets/objects/{casino,church,lighthouse,portvale_sign} (tools/export_*_nfm.py) and are
left as they are; what the track draws of the casino is made of it here: its picture at half the size (the 4096 one is 85 MB on the
card), and its windows' light at night (casino_lamps)."""
import math

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

import port_city_details as details
import port_city_extras as extras
import port_city_props as props
from build_canyon_track import ROOT, UP, unit
from port_city_details import dress
from track_model import write_model

OBJECTS = ROOT / "assets" / "objects"
SQUARE = (160.0, 243.0, 212.5, 299.0)      # the casino's square: x, z, x, z (to the road's edge)
SIGN = (203.5, 288.5)                      # where its sign stands
SIGN_SCALE, SIGN_FOOT, SIGN_TURN = 1.75, 3.0, 20.0           # of the model's 6.4 m; m under it; seconds a turn
BASIN = (203.0, 267.5, 5.4)                # the small fountain: x, z, radius


def spec(track):
    return track.spec.get("landmarks", {})


def keep_clear(track, ras):
    """No house and no tree on them."""
    lm = spec(track)
    rect = lambda x0, z0, x1, z1: ras.take([(x0, z0), (x1, z0), (x1, z1), (x0, z1)])
    if "casino" in lm:
        rect(SQUARE[0] - 4, SQUARE[1], SQUARE[2] + 6, SQUARE[3])
    if "church" in lm:
        x, z = lm["church"]["at"]
        rect(x - 34, z - 20, x + 34, z + 8)
        rect(x - 12, z + 6, x + 12, z + 18)
    if "radio_tower" in lm:
        x, z = lm["radio_tower"]["at"]
        rect(x - 11, z - 34, x + 11, z + 10)                   # and the look at it from the road
        ras.take([(x - 95, z - 58), (x + 8, z - 34), (x + 8, z), (x - 11, z + 4)])      # and coming up the road
    for r in lm.get("factory", {}).get("yard", []):
        rect(*r)
    if "lighthouse" in lm:
        x, z = lm["lighthouse"]["at"]
        rect(x - 60, z - 60, x + 80, z + 60)


def read(name):
    d = (OBJECTS / f"{name}.nfm").read_bytes()
    nv, nt = np.frombuffer(d, "<u4", 2, 8)
    return np.frombuffer(d, "<f4", nv * 6, 128).reshape(-1, 6).astype(float), np.frombuffer(d, "<u4", nt * 3, 128 + nv * 24).reshape(-1, 3)


def casino_model(folder):
    """The casino as the track draws it: turned to its place its own light is wrong, so it is lit again; its picture halved and lifted."""
    v, t = read("casino/casino")
    im = Image.open(OBJECTS / "casino" / "casino.png").convert("RGB").resize((2048, 2048), Image.Resampling.LANCZOS).filter(ImageFilter.UnsharpMask(1.2, 70, 2))
    a = np.asarray(ImageEnhance.Color(im).enhance(1.12), np.float32) / 255
    a = np.clip(a, 0, 1) ** .74 * 1.06                        # (as it came it was a black shape against the sky)
    Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(folder / "casino.png", compress_level=6)
    P = v[t][:, :, :3]
    n = unit(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]))
    yaw = math.radians(spec_yaw)
    c, s = math.cos(yaw), math.sin(yaw)
    world = lambda q: np.stack([q[..., 0] * c - q[..., 2] * s, q[..., 1], q[..., 0] * s + q[..., 2] * c], -1)
    return v, t, P, n, world


spec_yaw = 90.0


def casino_lamps(folder, v, t, P, n):
    """Its windows with the light on: the curtains behind the glass (their tile of the picture), and the great arched window."""
    uv = v[t][:, :, 3:5].mean(1)
    tile = (uv[:, 0] * 4).astype(int) + 4 * (uv[:, 1] * 4).astype(int)
    area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1) / 2
    mid = P.mean(1)
    pane = (tile == 7) & (np.abs(n[:, 1]) < .3) & (mid[:, 1] > .5) & (area > .01)
    # Of the tile's things only the curtains stand in a window: the deck's boards and the doors do not.
    pane &= (uv[:, 0] % .25 * 4 < .32) | (mid[:, 1] > 1.0)
    out, tris = [], []
    rng = np.random.default_rng(12)
    rooms = {}
    for q, m, d in zip(P[pane], mid[pane], n[pane]):
        key = (round(m[0] / 1.07), round(m[2] / 1.07), m[1] > 4.6)
        k = rooms.setdefault(key, float(rng.uniform(.62, 1.0)) if rng.random() < .9 else .22)
        o = d * (.02 if d @ (m * [1, 0, 1]) > 0 else -.02)
        i = len(out)
        for c in q:
            low = 4.75 if m[1] > 4.6 else .75
            out.append((*(c + o), .06 + .88 * ((c[0] + c[2]) % 1.07) / 1.07, .97 - .94 * float(np.clip((c[1] - low) / 3.4, 0, 1)), k))
        tris.append((i, i + 1, i + 2))
    x = v[:, 0].min() + 1.15                                  # the arched one, by its measures: its middle, its sill, its spring, its round
    X = lambda z, y: (x, y, z)
    ring = [X(-1.42, .22), X(1.42, .22)] + [X(1.42 * math.cos(q), 2.55 + 1.42 * math.sin(q)) for q in np.linspace(0, math.pi, 13)]
    i = len(out)
    out.append((*X(0, 1.9), .5, .5, 1.0))
    out += [(*q, .5 + q[2] * .3, .95 - q[1] * .22, .95) for q in ring]
    tris += [(i, i + 1 + k, i + 1 + (k + 1) % len(ring)) for k in range(len(ring))]
    S = 256
    yy, xx = np.mgrid[0:S, 0:S] / S
    fold = .80 + .20 * np.sin(xx * 2 * math.pi * 9) * np.sin(xx * 2 * math.pi * 2.3 + 1)
    glow = np.clip(.50 + .55 * np.exp(-((yy - .38) / .42) ** 2), 0, 1) * fold
    tone = np.array([255, 196, 112]) * (1 - yy[..., None]) + np.array([255, 158, 74]) * yy[..., None]
    Image.fromarray(np.dstack([tone, glow * 235]).astype(np.uint8), "RGBA").save(folder / "casino_lit.png", compress_level=6)
    write_model(folder / "casino_lit.nfm", out, tris, ("casino_lit.png",), land=2)
    return int(pane.sum())


def turning(folder, name, seconds, frames=48):
    """A way of moving: once round in so many seconds (native_world_objects.cpp, "move")."""
    rows = []
    for k in range(frames):
        a = 2 * math.pi * k / frames
        c, s = math.cos(a), math.sin(a)
        rows.append(f"{c:.5f} 0 {-s:.5f} 0 1 0 {s:.5f} 0 {c:.5f} 0 0 0")
    (folder / f"{name}.move").write_text(f"seconds {seconds}\n" + "\n".join(rows) + "\n")


def casino(track, folder, lines, say):
    global spec_yaw
    lm, B, rd = spec(track)["casino"], track.bins, track.road
    spec_yaw = lm["yaw"]
    (cx, cz), k = lm["at"], lm["scale"]
    p, st, glow = B["dark_paint"], dress(track, B["dark_paint"]), B["lights"]
    x0, z0, x1, z1 = SQUARE
    y = 5.12
    # The square: setts from the houses' side to the road's pavement, a border of stone.
    edge = np.array([track.land.nodes[0][s][1] - rd.flat[s] * .34 for s in range(1815, 1845)])
    order = np.argsort(edge[:, 2])
    side = lambda z: float(np.interp(z, edge[order, 2], edge[order, 0]))
    high = lambda z: float(np.interp(z, edge[order, 2], edge[order, 1])) + .02
    Z = np.linspace(z0, z1, 26)
    for a, b in zip(Z, Z[1:]):
        for t0, t1 in zip(np.linspace(0, 1, 6), np.linspace(0, 1, 6)[1:]):
            q = lambda z, t: np.array([x0 + (side(z) - x0) * t, y + (high(z) - y) * max(0.0, t * 4 - 3), z])
            c = [q(a, t0), q(b, t0), q(b, t1), q(a, t1)]
            B["plaza"].quad(c, ((0, 0),) * 4, .92)
    for a, b in (((x0, z0), (side(z0), z0)), ((x0, z1), (side(z1), z1)), ((x0, z0), (x0, z1))):
        a, b = np.array([a[0], y, a[1]]), np.array([b[0], y, b[1]])
        f = unit(b - a)
        st.box((a + b) / 2, f, np.cross(UP, f), (np.linalg.norm(b - a) / 2 + .2, .2), "stone", -1.2, .12)
    # The building.
    v, t, P, n, world = casino_model(folder)
    wn = world(n)
    lit = np.clip(.66 + .46 * np.maximum(0, wn @ props.SUN) + .06 * wn[:, 1], .4, 1.1)
    old = np.clip(v[t][:, :, 5], .55, 1.1)                    # (what the exporter shaded is kept a little: it has the corners' dirt)
    flat = np.concatenate([P.reshape(-1, 3), v[t][:, :, 3:5].reshape(-1, 2), (lit[:, None] * (.75 + .25 * old)).reshape(-1, 1)], 1)
    u, at = np.unique(np.round(flat, 5), axis=0, return_inverse=True)
    write_model(folder / "casino.nfm", u, at.reshape(-1, 3), ("casino.png",))
    many = casino_lamps(folder, v, t, P, n)
    foot = y + .02
    lines.append(f"object {folder.name}/casino {cx} {foot:.2f} {cz} {lm['yaw']} {k} 1500 .85")
    lines.append(f"glow {folder.name}/casino_lit {cx} {foot:.2f} {cz} {lm['yaw']} {k} 1500 .7")
    put = lambda q: np.array([cx, foot, cz]) + world(np.asarray(q, float)) * k
    # Bulbs along its cornice and round the arch, and what they throw on the square.
    bulbs = [(a, 9.72, s * 4.18) for s in (1, -1) for a in np.arange(-8.6, 4.4, 1.05)] + [(-10.32, 9.72, b) for b in np.arange(-3.2, 3.3, .8)]
    bulbs += [(-10.42, 2.55 + 1.95 * math.sin(q), 1.95 * math.cos(q)) for q in np.linspace(0, math.pi, 11)]
    for q in bulbs:
        props.spark(glow, put(q), .42, (255, 206, 140), 1.0)

    def patch(c, r, tone, strong, h=y + .05):
        u, v_, w, h_ = props.art_cell(tone)
        B["pools"].quad([(c[0] - r, h, c[1] - r), (c[0] + r, h, c[1] - r), (c[0] + r, h, c[1] + r), (c[0] - r, h, c[1] + r)], ((u, v_ + h_), (u + w, v_ + h_), (u + w, v_), (u, v_)), strong)
    for z in (cz - 14, cz, cz + 14):
        patch((cx + 7.4 * k, z), 9.0, (255, 206, 140), .50)
    # The fountain, as high as the one in the town and half as wide.
    fx, fz, r = BASIN
    props.fountain(track, folder, np.array([fx, fz]), r, y, lines, "fountain_small")
    # The sign on its pillar: it turns.
    sx, sz = SIGN
    g = np.array([sx, y, sz])
    st.turned(g, ((1.35, -.2), (1.35, .32), (1.15, .42), (.80, .46), (.80, .50)), "stone", 24)
    p.turned(g, ((.62, .46), (.62, .62), (.30, .80), (.22, 1.1), (.20, SIGN_FOOT - .5), (.34, SIGN_FOOT - .30), (.34, SIGN_FOOT - .06), (0, SIGN_FOOT - .05)), "dark", 18)
    turning(folder, "sign_turn", SIGN_TURN)
    sv, sf = read("portvale_sign/portvale_sign_lit")
    sv[:, 5] *= .55                                           # (its tubes are drawn full by day; at night it only glows)
    for name in ("portvale_sign.png", "portvale_sign_lit.png"):
        (folder / name).write_bytes((OBJECTS / "portvale_sign" / name).read_bytes())
    sv[:, 0] *= -1                                            # (the game's x goes the other way than the exporter's: it read from right to left)
    write_model(folder / "portvale_sign_lit.nfm", sv, sf[:, ::-1], ("portvale_sign_lit.png",), land=2)
    sv, sf = read("portvale_sign/portvale_sign")
    sv[:, 0] *= -1
    write_model(folder / "portvale_sign.nfm", sv, sf[:, ::-1], ("portvale_sign.png",))
    for kind, name, far in (("object", "portvale_sign", "900 .9"), ("glow", "portvale_sign_lit", "1400 .7")):
        lines.append(f"{kind} {folder.name}/{name} {sx} {y + SIGN_FOOT:.2f} {sz} 0 {SIGN_SCALE} {far} {folder.name}/sign_turn .1")
    patch((sx, sz), 7.0, (40, 226, 255), .30)
    # Palms in a row behind it and round the square's far corner: nothing stands between the road and the casino.
    rng = np.random.default_rng(15)
    for z, xs in [(z1 - 2.6, (163.5, 171.5, 179.5))] + [(z, (163.5,)) for z in np.arange(z0 + 11.3, z1 - 9, 7.9)]:
        for x in xs:
            q = np.array([x, y, z])
            st.turned(q, ((1.15, -.1), (1.15, .34), (.95, .34), (.93, .24)), "stone", 16)
            p.turned(q, ((.93, .24), (0, .30)), "earth", 14)
            lines.append(f"object {folder.name}/palm {x:.1f} {y + .1:.2f} {z:.1f} {rng.integers(360)} {rng.uniform(.80, .90):.2f} 900 1")
            aim = (x, y + .5, z + 1.5 * (1 if z < cz else -1))
            props.spark(glow, np.array(aim), .7, (255, 206, 140), .9)
    say(f"[CITY] the casino: {len(t)} triangles, {many} of its panes lit; its sign once round in {SIGN_TURN:.0f} s")


def slabs(track, line, wide, up=.07, skin="plaza"):
    """A path of setts over the ground along a line of places (x, z)."""
    B, ground = track.bins, lambda q: float(track.coast.ground(q[0], q[1])[0]) + up
    p = np.array(line, float)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    at = np.linspace(0, s[-1], max(2, int(s[-1] / 1.6)))
    m = np.stack([np.interp(at, s, p[:, k]) for k in (0, 1)], 1)
    f = unit(np.gradient(m, axis=0))
    r = np.stack([f[:, 1], -f[:, 0]], 1) * wide / 2
    e = [[np.array([q[0], ground(q), q[1]]) for q in m + r * j] for j in (-1, 0, 1)]
    for i in range(len(m) - 1):
        for a, b in ((0, 1), (1, 2)):
            B[skin].quad([e[a][i], e[a][i + 1], e[b][i + 1], e[b][i]], ((0, 0),) * 4, .86)
    return m


def church(track, folder, lines, say):
    lm, B = spec(track)["church"], track.bins
    (x, z), coast = lm["at"], track.coast
    y = max(float(coast.ground(x + a, z + b)[0]) for a in (-6, 0, 6) for b in (-5, 0, 6, 12)) + .04
    lines.append(f"object church/church {x} {y:.2f} {z} {lm['yaw']} 1 1500 .85")
    lines.append(f"glow church/church_lit {x} {y:.2f} {z} {lm['yaw']} 1 1500 .7")
    road = float(track.land.nodes[0][820][1][2])
    slabs(track, [(x, z - 5.6), (x, z - 11), (x + 1.0, road + .5)], 2.4)
    rng = np.random.default_rng(8)
    st, p = dress(track, B["dark_paint"]), B["dark_paint"]
    for sx in (-1, 1):                                        # a low wall in front with an opening for the path, two young trees, two lanterns
        a, b = np.array([x + sx * 1.9, 0, z - 13.0]), np.array([x + sx * 12.5, 0, z - 13.0])
        for i in range(5):
            q0, q1 = a + (b - a) * i / 5, a + (b - a) * (i + 1) / 5
            h = min(float(coast.ground(q[0], q[2])[0]) for q in (q0, q1))
            st.box((q0 + q1) / 2 + UP * h, (1, 0, 0), (0, 0, 1), (abs(q1[0] - q0[0]) / 2 + .02, .20), "stone", -.5, .85)
        lines.append(f"object {folder.name}/young {x + sx * 9.5:.1f} {float(coast.ground(x + sx * 9.5, z - 8)[0]) - .1:.2f} {z - 8:.1f} {rng.integers(360)} 1.15 900 1")
        g = x + sx * 2.1, float(coast.ground(x + sx * 2.1, z - 8.0)[0]), z - 8.0
        extras.put_lantern(track, folder, lines, *g)
    say(f"[CITY] the church, {y - float(coast.ground(x, z - 10)[0]):.2f} m over the ground before it")


def lighthouse(track, folder, lines, say):
    lm, B, coast = spec(track)["lighthouse"], track.bins, track.coast
    (x, z), k = lm["at"], lm["scale"]
    y = float(coast.ground(x, z)[0]) + .1
    lines.append(f"object lighthouse/lighthouse {x} {y:.2f} {z} {lm['yaw']} {k} 2600 .7")
    lines.append(f"glow lighthouse/lighthouse_lit {x} {y:.2f} {z} {lm['yaw']} {k} 2600 .4")
    # Its light goes round: two long beams, two crossed cards each, out of the lantern.
    u, v, w, h = props.art_cell((255, 244, 224))
    out, tris = [], []
    for sg in (1, -1):
        for a, b in ((UP, 1.0), (np.array([0, 0, 1.0]), 1.0)):
            i = len(out)
            for j, (r, half) in enumerate(((1.0, .5), (26.0, 2.2), (60.0, 5.0))):
                for e in (-1, 1):
                    q = np.array([sg * r, 0, 0]) + a * half * e
                    out.append((*q, u + w * (.5 + .5 * j / 2), v + h * (.5 + .5 * e), (.42, .24, 0)[j]))
            tris += [(i, i + 1, i + 3), (i, i + 3, i + 2), (i + 2, i + 3, i + 5), (i + 2, i + 5, i + 4)]
    write_model(folder / "beam_lit.nfm", out, tris, ("lights.png",), land=2)
    turning(folder, "beam_turn", 12.0)
    lines.append(f"glow {folder.name}/beam_lit {x} {y + 22.06 * k:.2f} {z} 0 1 2600 .4 {folder.name}/beam_turn 0")
    props.spark(B["lights"], np.array([x, y + 22.06 * k, z]), 5.0, (255, 244, 224), .9)
    s = 60
    q = track.land.nodes[0][s][1]
    e = q[0] - 1.6, q[2] - 1.0
    way = lambda t, a: (x + 8.0 + (e[0] - x - 8.0) * t, z + (e[1] - z) * t + a)
    m = slabs(track, [way(0, 0), way(.33, -1.5), way(.7, -1.0), e], 2.6)
    p = B["dark_paint"]
    for i in range(6, len(m) - 4, 14):                        # posts with small lamps beside the path
        f = unit(m[i + 1] - m[i])
        g = m[i] + np.array([f[1], -f[0]]) * 1.7
        g = np.array([g[0], float(coast.ground(*g)[0]), g[1]])
        p.tube([g - UP * .2, g + UP * 1.1], [.07, .06], "white", 8)
        p.turned(g, ((.10, 1.1), (.10, 1.3), (0, 1.36)), "lamp", 8)
        props.spark(B["lights"], g + UP * 1.2, .9, (255, 206, 140), .9)
    # Boulders where its rock meets the water.
    rng = np.random.default_rng(21)
    ring = np.array(coast.head)
    n = 0
    for a, b in zip(ring, np.roll(ring, -1, 0)):
        for t in np.arange(.1, 1, 6.0 / np.linalg.norm(b - a)):
            c = a + (b - a) * t + rng.uniform(-1.5, 1.5, 2)
            if track.gap_of(c)[0] < 7:
                continue
            size = rng.uniform(1.1, 3.0)
            lines.append(f"object {folder.name}/boulder_{rng.integers(3)} {c[0]:.2f} {rng.uniform(-.2, .7):.2f} {c[1]:.2f} {rng.integers(360)} {size:.2f} 1500 .8")
            n += 1
    say(f"[CITY] the lighthouse on its headland, its lantern {y + 22 * k:.0f} m over the sea, {n} boulders")


def radio_tower(track, folder, lines, say):
    """The radio tower with its restaurant (assets/objects/radio_tower) over the road, a path of setts from its door, lanterns by it."""
    lm, coast = spec(track)["radio_tower"], track.coast
    (x, z), k, yaw = lm["at"], lm.get("scale", 1), math.radians(lm["yaw"])
    f, r = np.array([-math.sin(yaw), math.cos(yaw)]), np.array([math.cos(yaw), math.sin(yaw)])      # out of its door, and along its front
    ground = lambda q: float(coast.ground(q[0], q[1])[0])
    c = np.array([x, z], float)
    y = max(ground(c + r * a + f * b) for a in (-4, 0, 4) for b in (-4, 0, 4)) + .04
    lines.append(f"object radio_tower/radio_tower {x} {y:.2f} {z} {lm['yaw']} {k} 2600 .7")
    lines.append(f"glow radio_tower/radio_tower_lit {x} {y:.2f} {z} {lm['yaw']} {k} 2600 .45")
    slabs(track, [c + f * 4.0 * k, c + f * 9.0, c + f * lm["path"]], 2.6)
    for a, b in ((-2.3, 7.5), (2.3, 7.5), (-2.3, lm["path"] - 2.5), (2.3, lm["path"] - 2.5)):
        q = c + r * a + f * b
        extras.put_lantern(track, folder, lines, q[0], ground(q), q[1])
    say(f"[CITY] the radio tower, {30 * k:.0f} m high at {x}, {z}, its foot {y:.0f} m over the sea")


def factory(track, folder, lines, say):
    """The brick factory (assets/objects/factory) in a yard of its own by the street: setts to its door,
    containers and cases; now and then its chimney throws fire (a torch with a time, native_particles.cpp)."""
    lm, coast = spec(track)["factory"], track.coast
    (x, z), k, yaw = lm["at"], lm.get("scale", 1), math.radians(lm["yaw"])
    ground = lambda a, b: float(coast.ground(a, b)[0])
    place = lambda a, b: np.array([x + (a * math.cos(yaw) - b * math.sin(yaw)) * k, z + (a * math.sin(yaw) + b * math.cos(yaw)) * k])
    y = max(ground(*place(a, b)) for a in (-6.4, 0, 6.4, 12.4) for b in (-5.6, 0, 5.6)) + .04
    lines.append(f"object factory/factory {x} {y:.2f} {z} {lm['yaw']} {k} 2600 .7")
    lines.append(f"glow factory/factory_lit {x} {y:.2f} {z} {lm['yaw']} {k} 2600 .5")
    top = place(.75, 1.35)
    lines.append(f"torch {top[0]:.2f} {y + 35.9 * k:.2f} {top[1]:.2f} {lm['fire'][0]} {lm['fire'][1]}")
    # (The fence along the pavement is the street's own: details.edges, wherever no house stands behind it.)
    gate = place(0, 0)[1]
    s = min(range(track.road.n), key=lambda q: math.hypot(*(track.land.nodes[0][q][1] - [x, 0, z])[[0, 2]]))
    edge = float(track.land.nodes[0][s][1][0] - .5)
    slabs(track, [place(0, 5.4), np.array([edge - .6, gate])], 7.0)
    for q in (-7.0, 7.0):
        extras.put_lantern(track, folder, lines, edge - .6, ground(edge - .6, gate + q), gate + q)
    rng = np.random.default_rng(31)
    for a, b, ux, uz, deep, high in lm.get("stacks", []):
        props.stack(track, np.array([a, b], float), np.array([ux, uz], float), 1, deep, rng, high)
    for a, b, many in lm.get("cases", []):
        for h in range(many):
            details.case(track.bins["steel_case"], np.array([a, ground(a, b) + .02 + h * (details.CASE + .04), b]), np.array([1.0, 0, 0]), np.array([0, 0, 1.0]))
    say(f"[CITY] the factory, {36 * k:.0f} m high at {x}, {z}, its foot {y:.1f} m over the sea")


def build(track, folder, lines, say):
    lm = spec(track)
    for name, make in (("casino", casino), ("church", church), ("lighthouse", lighthouse), ("radio_tower", radio_tower), ("factory", factory)):
        if name in lm:
            make(track, folder, lines, say)
