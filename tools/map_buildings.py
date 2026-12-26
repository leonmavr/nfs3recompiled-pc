#!/usr/bin/env python3
"""Where an imported track's buildings and tunnels are, for its 3D map on the Location screen.

    python3 tools/map_buildings.py                    # every imported track named in WALLS
    python3 tools/map_buildings.py trk011 --plot DIR  # one, and a picture of it from above

The game makes the added tracks' maps itself (src/nfs3hp/native_track_map.cpp).  Houses it finds
in ground.txt and props.txt, which the desert and canyon builders write, and tunnels in simhts.dat.
An imported track has none of those that say so: its houses are polygons like any other, and are
known here by their pictures (WALLS), its tunnels by the polygons over the road.  Written to the
track's buildings.txt, metres:

    building <x y z> <ax az> <half a> <half b> <high>   a box on the ground, a its one side's direction
    covered <node> <node>                               the road from node to node is in a tunnel

Raceway #1's is written by its builder (build_track.py, write_buildings).  Needs numpy.
"""
import argparse
import configparser
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import port_track  # noqa: E402

TRACKS = ROOT / "gamedata" / "tracks"
# The pictures (numbers in the track's .qfs) that are a building's walls, by the track's name.
WALLS = {
    "Proving Grounds": {102, 104, 106, 108, 110, 111, 119, 120, 234, 241, 242, 252, 253, 254, 255, *range(186, 194)},
    "Autumn Valley Speedway": {12, 13, 14, 15, 33, 34, 35, 36, 42, 43, 82, 83, 84, 85},   # its stands and pits too
    "Mystic Peaks": {131, 132, 133, 134, 161, 169, 181, 182, 186, 187, *range(189, 203)},
}
APART = 1.5                       # metres: walls this near each other are one building's
SMALL, LOW = 5.0, 2.5             # nothing narrower than this both ways, nor lower
LONGEST = 60.0                    # a row along the road is cut in pieces of about this
ROOF = 3.0, 22.0                  # a polygon this far over the road covers it
TUNNEL, GAP = 12, 10              # nodes: a tunnel is at least so long, gaps up to this are in it


def polygons(track):
    """(its picture, its four corners) of every polygon at its finest."""
    pictures = [struct.unpack_from("<H", row, 45)[0] for row in track["lights"]]
    found = []

    def take(data, vertices):
        rows = np.frombuffer(data, np.uint8).reshape(-1, 14)
        corners = rows[:, :8].copy().view("<u2")
        for ids, block in zip(corners, rows[:, 8:10].copy().view("<u2").ravel()):
            block = int(block) & 2047
            if ids.max() < len(vertices) and block < len(pictures):
                found.append((pictures[block], vertices[ids]))

    for block in track["blocks"]:
        vertices = np.frombuffer(block["vertex_data"], "<f4").reshape(-1, 3)
        for chunk in block["chunks"][4:6]:
            if chunk:
                take(chunk["data"], vertices)
        for chunk in block["polyobj_chunks"]:
            for _, data in chunk["objects"] if chunk else ():
                if data:
                    take(data, vertices)
    return found


def road_of(col):
    data = col.read_bytes()
    for t in range(struct.unpack_from("<I", data, 12)[0]):
        at = 16 + struct.unpack_from("<I", data, 16 + 4 * t)[0]
        kind, count = struct.unpack_from("<2H", data, at + 4)
        if kind == 15:
            return np.array([struct.unpack_from("<3i", data, at + 8 + 36 * i) for i in range(count)]) / 65536
    raise SystemExit(f"{col}: no road in it")


def tightest(points):
    """The smallest rectangle round points on the ground: middle, direction, half sizes."""
    best = None
    for turn in np.radians(np.arange(0, 90, 1.5)):
        a, b = np.array([np.cos(turn), np.sin(turn)]), np.array([-np.sin(turn), np.cos(turn)])
        u, v = points @ a, points @ b
        size = np.ptp(u) * np.ptp(v) + 0.5 * (np.ptp(u) + np.ptp(v))
        if best is None or size < best[0]:
            best = size, a * (u.min() + u.max()) / 2 + b * (v.min() + v.max()) / 2, a, np.ptp(u) / 2, np.ptp(v) / 2
    return best[1:]


def buildings(polys, walls, road, covered):
    """Boxes round the walls that touch each other.  An object of the track's may be a street, both its sides."""
    steps = np.linspace(0, 1, 5)
    groups = []
    for picture, q in polys:
        if picture in walls and np.ptp(q[:, 1]) > 1:
            groups.append(np.concatenate([q[k] + (q[(k + 1) % 4] - q[k]) * steps[:, None] for k in range(4)]))
    low = np.array([g.min(0) for g in groups]) - APART / 2
    high = np.array([g.max(0) for g in groups]) + APART / 2
    parent = list(range(len(groups)))

    def top(i):
        while parent[i] != i:
            i = parent[i]
        return i

    for i in range(len(groups)):
        for j in np.nonzero((low[i] < high[i + 1:]).all(1) & (high[i] > low[i + 1:]).all(1))[0] + i + 1:
            if not near(groups[i], groups[j]):
                continue
            parent[top(j)] = top(i)
    joined = {}
    for i, g in enumerate(groups):
        joined.setdefault(top(i), []).append(g)
    dark = [road[s:e + 1] for s, e in covered]
    out = []
    for g in joined.values():
        points = np.concatenate(g)
        middle, a, wide, deep = tightest(points[:, [0, 2]])
        if deep > wide:
            a, wide, deep = np.array([-a[1], a[0]]), deep, wide
        along = (points[:, [0, 2]] - middle) @ a
        parts = max(1, round(2 * wide / LONGEST))
        for k in range(parts):
            here = points[(along >= -wide + 2 * wide * k / parts - 1) & (along <= -wide + 2 * wide * (k + 1) / parts + 1)]
            if len(here) < 3:
                continue
            m, d, w, e = tightest(here[:, [0, 2]]) if parts > 1 else (middle, a, wide, deep)
            tall = np.ptp(here[:, 1])
            if any(np.hypot(*(r[:, [0, 2]] - m).T).min() < 30 for r in dark):
                continue                                     # in a tunnel: under its arch
            if max(w, e) * 2 >= SMALL and tall >= LOW:
                out.append((m[0], here[:, 1].min(), m[1], d[0], d[1], max(w, 1.5), max(e, 1.5), tall))
    return out


def near(a, b):
    """Whether two walls come within APART of each other."""
    return np.linalg.norm(a[:, None] - b[None], axis=2).min() < APART


def tunnels(polys, road):
    quads = np.array([q for _, q in polys])
    faces = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])
    a, b, c = faces[:, 0], faces[:, 1], faces[:, 2]
    area = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
    keep = abs(area) > 1e-3
    a, b, c, area = a[keep], b[keep], c[keep], area[keep]
    covered = []
    for i, (x, y, z) in enumerate(road):
        u = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / area
        v = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / area
        inside = (u >= 0) & (v >= 0) & (u + v <= 1)
        over = (u * a[:, 1] + v * b[:, 1] + (1 - u - v) * c[:, 1])[inside] - y
        if ((over > ROOF[0]) & (over < ROOF[1])).any():
            if covered and i - covered[-1][1] <= GAP:
                covered[-1][1] = i
            else:
                covered.append([i, i])
    return [(s, e) for s, e in covered if e - s >= TUNNEL]


def plot(path, road, houses, covered):
    from PIL import Image, ImageDraw
    low, high = road[:, [0, 2]].min(0) - 60, road[:, [0, 2]].max(0) + 60
    scale = 1500 / (high - low).max()
    at = lambda p: tuple((np.asarray(p) - low) * scale)
    picture = Image.new("RGB", tuple(int(v) for v in (high - low) * scale), (20, 20, 40))
    draw = ImageDraw.Draw(picture)
    draw.line([at(p) for p in road[:, [0, 2]]], fill=(255, 0, 0), width=3)
    for s, e in covered:
        draw.line([at(p) for p in road[s:e + 1, [0, 2]]], fill=(255, 128, 0), width=6)
    for x, _, z, ax, az, w, d, _ in houses:
        m, a, b = np.array([x, z]), np.array([ax, az]) * w, np.array([-az, ax]) * d
        draw.polygon([at(m + a + b), at(m - a + b), at(m - a - b), at(m + a - b)], fill=(90, 120, 255))
    picture.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("tracks", nargs="*", help="folders (trk011); default: every imported track in WALLS")
    parser.add_argument("--plot", type=Path, metavar="DIR", help="a picture of each from above, too")
    args = parser.parse_args()
    for folder in [TRACKS / t for t in args.tracks] or sorted(TRACKS.glob("trk0*")):
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(folder / "track.ini", encoding="utf-8")
        name = ini.get("track", "name", fallback="")
        if name not in WALLS:
            if args.tracks:
                print(f"{folder.name}: {name or 'no track.ini'}: not in WALLS")
            continue
        base = int(ini["track"]["base"])
        track = port_track.read_nfs3((folder / f"tr{base:02x}.frd").read_bytes())
        polys, road = polygons(track), road_of(folder / f"tr{base:02x}.col")
        covered = tunnels(polys, road)
        houses = buildings(polys, WALLS[name], road, covered)
        lines = ["# made by tools/map_buildings.py: what the track's 3D map in the menu shows beside the road"]
        lines += ["building " + " ".join(f"{v:.2f}" for v in h) for h in houses]
        lines += [f"covered {s} {e}" for s, e in covered]
        (folder / "buildings.txt").write_text("\n".join(lines) + "\n")
        print(f"{folder.name} {name}: {len(houses)} buildings, tunnels {covered}")
        if args.plot:
            plot(args.plot / f"{folder.name}.png", road, houses, covered)


if __name__ == "__main__":
    main()
