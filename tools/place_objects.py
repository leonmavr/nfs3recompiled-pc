#!/usr/bin/env python3
"""A top-down map of a track, to place the world's objects on (assets/objects/placements.txt).

    python3 tools/place_objects.py [--track 0] [--name cow] [--out FILE.html] [--no-open] [--no-serve]

Writes one self-contained HTML page (default: Claude outputs/place_trkNNN.html),
serves it on this machine (127.0.0.1, a free port) and opens it in the default
browser; the script runs until Ctrl+C.  Every change made on the page -- an object
placed, deleted or taken back -- is saved at once: the track's lines of
assets/objects/placements.txt written again (the other tracks' and the comments kept
as they are), and the file copied beside the built game (build/assets/objects/), so
the next race has them.  --no-open: serve, open nothing; --no-serve: only write the
page (no saving: copy its lines by hand).  On it:

  - the track from above: its high-detail polygons (the FRD's chunk 4; the road
    darker, flat ground lighter, what stands up darkest), its road's nodes (the
    .col's road vectors, the ones native_world_objects.cpp places by) as a line,
    its collision walls (each node's left and right wall, the .col's) in red,
    its flat cards (trees, bushes, the corn's and the forests' walls: billboards) in
    orange,
    every tenth numbered, node 0 (the start and finish) marked, and the objects
    already in placements.txt for this track;
  - drag to move, the wheel to zoom;
  - click to place an object (only on the track's polygons, the green: past
    them there is no ground, and it asks first): the nearest node, metres across (to the road's
    right) and along it, and the ground's height there over the node's (from the
    polygon under the point: the object stands on the ground, not at the road's
    height); at a random yaw, or hold Shift and drag from where it stands to
    point its nose (its yaw from the road's right towards the road's way on);
  - a right click deletes the object under the mouse (placed before or now);
    Clear all deletes every one on the track (it asks first);
  - the list on the right is the track's whole list of placements.txt lines --
    the ones there before, less those deleted, and the new ones -- saved at once
    (and Copy copies it); Undo takes the last new one back.  The
    model's name and its scale are set at the top (--name, 1).
  - each node has a short tick the way the road runs on (its "along").

The line: <track> <node> <across> <along> <up> <yaw> <scale> <name>.
"""
import argparse
import html
import http.server
import io
import json
import math
import re
import shutil
import urllib.parse
import webbrowser
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_track                       # noqa: E402  (the FRD reader)

try:
    import numpy as np
    from PIL import Image, ImageDraw
    HAVE_PREVIEW = True
except ImportError:
    HAVE_PREVIEW = False

ROOT = Path(__file__).resolve().parent.parent
TRACKS = ROOT / "gamedata" / "tracks"
PLACEMENTS = ROOT / "assets" / "objects" / "placements.txt"
OBJECTS = ROOT / "assets" / "objects" / "objects.txt"
BUILT = ROOT / "build" / "assets" / "objects" / "placements.txt"   # beside the built game, when there


def object_catalog():
    """The available objects from assets/objects/objects.txt: [{name, desc}, ...]."""
    out, seen = [], set()
    if OBJECTS.exists():
        for line in OBJECTS.read_text().splitlines():
            body, sep, comment = line.partition("#")
            w = body.split()
            if len(w) >= 3 and w[0] not in seen:
                seen.add(w[0])
                out.append({"name": w[0], "desc": comment.strip() if sep else ""})
    return out or [{"name": "cow", "desc": ""}, {"name": "haystack", "desc": ""}]
LINE = re.compile(r"^\d+ \d+ -?[\d.]+ -?[\d.]+ -?[\d.]+ -?[\d.]+ [\d.]+ [A-Za-z0-9_\-]+$")
COL_ROAD_BLOCK, COL_RECORD, FIXED = 15, 36, 65536.0


def nodes(folder, number):
    """The .col's road vectors: [x, y, z, right x, right z, left wall, right wall] (the
    walls' distances, m, to the left and right of the middle: where a car is stopped)."""
    data = (folder / ("tr%02x.col" % number)).read_bytes()
    tag, version, size, blocks = struct.unpack_from("<4sIII", data, 0)
    if tag != b"COLL":
        sys.exit("%s: not a COLL file" % folder.name)
    for offset in struct.unpack_from("<%dI" % blocks, data, 16):
        block_size, kind, count = struct.unpack_from("<IHH", data, 16 + offset)
        if kind != COL_ROAD_BLOCK:
            continue
        out = []
        for i in range(count):
            r = 16 + offset + 8 + COL_RECORD * i
            x, y, z = (v / FIXED for v in struct.unpack_from("<iii", data, r))
            right = struct.unpack_from("<4b", data, r + 24)
            length = (right[0] ** 2 + right[2] ** 2) ** 0.5 or 1.0
            left_wall, right_wall = (v / FIXED for v in struct.unpack_from("<ii", data, r + 28))
            out.append([round(x, 2), round(y, 2), round(z, 2), round(right[0] / length, 4), round(right[2] / length, 4),
                        round(left_wall, 2), round(right_wall, 2)])
        return out
    sys.exit("%s: no road vectors in the .col" % folder.name)


def polygons(frd):
    """The chunk 4 polygons: [x0, z0, y0, ..., x3, z3, y3, kind] -- kind 1 flat
    ground (the road among it), 2 standing up."""
    track = port_track.read_nfs3(frd.read_bytes())
    out = []
    for b in track["blocks"]:
        chunk = b["chunks"][4]
        if not chunk:
            continue
        v = b["vertex_data"]
        count = len(v) // 12
        for at in range(0, len(chunk["data"]), 14):
            idx = struct.unpack_from("<4H", chunk["data"], at)
            if max(idx) >= count:
                continue
            p = [struct.unpack_from("<3f", v, i * 12) for i in idx]
            ax, ay, az = (p[1][k] - p[0][k] for k in range(3))
            bx, by, bz = (p[2][k] - p[0][k] for k in range(3))
            nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
            length = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
            kind = 1 if abs(ny) / length > 0.85 else 2
            poly = []
            for x, y, z in p:
                poly += [round(x, 2), round(z, 2), round(y, 2)]
            out.append(poly + [kind])
    return out


def billboards(frd, folder, number):
    """The track's flat cards seen from above: [x0, z0, x1, z1] each -- a polygon
    standing up (its normal within 60 degrees of level) whose picture is cut out or
    blended (its texture block's flags 4 or 2), or that assets/trees/models.txt draws as a
    3D model instead (the corn's wall is opaque); of the blocks' high-detail polygons
    (chunk 4) and their objects (each at its reference point).  A segment between the
    card's two corners farthest apart."""
    track = port_track.read_nfs3(frd.read_bytes())
    blocks = track["lights"]   # the texture blocks (47 bytes): flags at 40, the .qfs index at 45
    modelled = set()
    models = ROOT / "assets" / "trees" / "models.txt"
    if models.exists():
        for line in models.read_text().splitlines():
            w = line.split()
            if w and not w[0].startswith("#"):
                modelled.add(w[0].lower())
    names = {}
    qfs = folder / ("tr%02x0.qfs" % number)
    if qfs.exists() and modelled:
        from export_textures import fsh
        from texture_pack import fnv
        data, recs = fsh(qfs.read_bytes())
        for q, (name, code, w, h, off) in enumerate(recs):
            if code == 0x7e:
                names[q] = "%d_%08x.png" % (w, fnv(data[off + 16:off + 16 + w * h * 2]))

    def flat_card(tex):
        if tex >= len(blocks):
            return False
        e = blocks[tex]
        return bool(e[40] & 6) or names.get(struct.unpack_from("<H", e, 45)[0], "") in modelled

    out = []

    def add(points, data):
        count = len(points)
        for at in range(0, len(data), 14):
            idx = struct.unpack_from("<4H", data, at)
            tex = struct.unpack_from("<H", data, at + 8)[0] & 0x7ff
            if max(idx) >= count or not flat_card(tex):
                continue
            p = [points[i] for i in idx]
            ax, ay, az = (p[1][k] - p[0][k] for k in range(3))
            bx, by, bz = (p[2][k] - p[0][k] for k in range(3))
            nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
            length = (nx * nx + ny * ny + nz * nz) ** 0.5
            if length == 0 or abs(ny) / length > 0.5:
                continue
            best = max(((i, j) for i in range(4) for j in range(i + 1, 4)),
                       key=lambda ij: (p[ij[0]][0] - p[ij[1]][0]) ** 2 + (p[ij[0]][2] - p[ij[1]][2]) ** 2)
            a, b = p[best[0]], p[best[1]]
            out.append([round(a[0], 2), round(a[2], 2), round(b[0], 2), round(b[2], 2)])

    for b in track["blocks"]:
        v = b["vertex_data"]
        points = [struct.unpack_from("<3f", v, i * 12) for i in range(len(v) // 12)]
        if b["chunks"][4]:
            add(points, b["chunks"][4]["data"])
        for objects in b["object_chunks"] or []:
            for o in objects or []:
                if o.get("cross_type") != 4 or len(o.get("head", b"")) < 12:
                    continue
                ox, oy, oz = struct.unpack_from("<3f", o["head"], 0)
                ov = o["vertex_data"]
                add([(x + ox, y + oy, z + oz) for x, y, z in
                     (struct.unpack_from("<3f", ov, i * 12) for i in range(len(ov) // 12))], o["poly_data"])
    return out


def decode_qfs_textures(qfs_path):
    """Decode QFS pictures (0x7e=1555, 0x7d=8888, 0x6d=4444) into {qfs_idx: RGBA uint8 array}."""
    from export_textures import fsh
    from texture_pack import decode1555
    textures = {}
    if not qfs_path.exists():
        return textures
    data, recs = fsh(qfs_path.read_bytes())
    for q, (_, code, w, h, off) in enumerate(recs):
        if w <= 0 or h <= 0:
            continue
        try:
            if code == 0x7e:
                textures[q] = decode1555(data, off, w, h)
            elif code == 0x7d:
                px = np.frombuffer(data, dtype=np.uint8, count=w * h * 4, offset=off + 16).reshape(h, w, 4)
                textures[q] = px[..., [2, 1, 0, 3]].copy()
            elif code == 0x6d:
                px = np.frombuffer(data, dtype="<u2", count=w * h, offset=off + 16).reshape(h, w).astype(np.uint32)
                rgba = np.empty((h, w, 4), np.uint8)
                rgba[..., 0] = ((px >> 8) & 15) * 255 // 15
                rgba[..., 1] = ((px >> 4) & 15) * 255 // 15
                rgba[..., 2] = (px & 15) * 255 // 15
                rgba[..., 3] = ((px >> 12) & 15) * 255 // 15
                textures[q] = rgba
        except Exception:
            continue
    return textures


def _obj_colour_rgb(name):
    if name == "cow":
        return (122, 167, 255)
    if name == "haystack":
        return (232, 184, 64)
    h = 2166136261
    for ch in name:
        h = ((h ^ ord(ch)) * 16777619) & 0xffffffff
    # Simple deterministic bright color
    r = 110 + (h & 0x7f)
    g = 110 + ((h >> 8) & 0x7f)
    b = 110 + ((h >> 16) & 0x7f)
    return (r, g, b)


def _clip_tri_near(pts, uvs, near=0.5):
    """Clip a camera-space triangle (z forward) against z >= near. Returns list of (pts3, uvs3)."""
    def inside(p):
        return p[2] >= near

    verts = [(pts[i], uvs[i]) for i in range(3)]
    out = []
    for i in range(3):
        a_p, a_u = verts[i]
        b_p, b_u = verts[(i + 1) % 3]
        ia, ib = inside(a_p), inside(b_p)
        if ia and ib:
            out.append((b_p, b_u))
        elif ia and not ib:
            t = (near - a_p[2]) / (b_p[2] - a_p[2] or -1e-9)
            out.append((a_p + (b_p - a_p) * t, a_u + (b_u - a_u) * t))
        elif not ia and ib:
            t = (near - a_p[2]) / (b_p[2] - a_p[2] or 1e-9)
            out.append((a_p + (b_p - a_p) * t, a_u + (b_u - a_u) * t))
            out.append((b_p, b_u))
    if len(out) < 3:
        return []
    tris = []
    p0, u0 = out[0]
    for i in range(1, len(out) - 1):
        p1, u1 = out[i]
        p2, u2 = out[i + 1]
        tris.append((np.stack([p0, p1, p2]), np.stack([u0, u1, u2])))
    return tris


class PreviewScene:
    """Lightweight textured FRD+QFS software rasterizer for top-down and 3D pin previews."""

    def __init__(self, frd_path, folder, number, node_list):
        self.nodes = node_list
        self.textures = decode_qfs_textures(folder / ("tr%02x0.qfs" % number))
        self.fallback_tex = np.full((8, 8, 4), (128, 128, 132, 255), dtype=np.uint8)
        self.blocks = []
        track = port_track.read_nfs3(frd_path.read_bytes())
        texblocks = track["lights"]
        sun = np.array([0.38, 0.78, 0.49], dtype=np.float32)
        sun /= np.linalg.norm(sun)

        def append_polys(points, poly_data, out_v, out_uv, out_tex, out_flags, out_shade):
            count = len(points)
            for at in range(0, len(poly_data), 14):
                idx = struct.unpack_from("<4H", poly_data, at)
                tex = struct.unpack_from("<H", poly_data, at + 8)[0] & 0x7ff
                if max(idx) >= count or tex >= len(texblocks):
                    continue
                tb = texblocks[tex]
                uvs = struct.unpack_from("<8f", tb, 8)
                flags = tb[40]
                qfs_idx = struct.unpack_from("<H", tb, 45)[0]
                p0, p1, p2, p3 = (points[k] for k in idx)
                quad_uv = ((uvs[0], uvs[1]), (uvs[2], uvs[3]), (uvs[4], uvs[5]), (uvs[6], uvs[7]))
                # Split quad into two triangles
                for a, b, c, ua, ub, uc in (
                    (p0, p1, p2, quad_uv[0], quad_uv[1], quad_uv[2]),
                    (p0, p2, p3, quad_uv[0], quad_uv[2], quad_uv[3]),
                ):
                    ax, ay, az = b[0] - a[0], b[1] - a[1], b[2] - a[2]
                    bx, by, bz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
                    nx = ay * bz - az * by
                    ny = az * bx - ax * bz
                    nz = ax * by - ay * bx
                    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
                    if ln < 1e-6:
                        continue
                    dot = abs((nx * sun[0] + ny * sun[1] + nz * sun[2]) / ln)
                    shade = max(0.52, min(1.08, 0.58 + 0.44 * dot))
                    out_v.append((a, b, c))
                    out_uv.append((ua, ub, uc))
                    out_tex.append(qfs_idx)
                    out_flags.append(flags)
                    out_shade.append(shade)

        for b in track["blocks"]:
            bv = b["vertex_data"]
            points = [struct.unpack_from("<3f", bv, i * 12) for i in range(len(bv) // 12)]
            out_v, out_uv, out_tex, out_flags, out_shade = [], [], [], [], []
            for ci in (4, 5, 6):
                ch = b["chunks"][ci]
                if ch and len(ch["data"]) >= 14:
                    append_polys(points, ch["data"], out_v, out_uv, out_tex, out_flags, out_shade)
            for objs in b["object_chunks"] or []:
                for o in objs or []:
                    if o.get("cross_type") != 4 or len(o.get("head", b"")) < 12 or not o.get("poly_data"):
                        continue
                    ox, oy, oz = struct.unpack_from("<3f", o["head"], 0)
                    ov = o["vertex_data"]
                    opts = [(x + ox, y + oy, z + oz) for x, y, z in
                            (struct.unpack_from("<3f", ov, i * 12) for i in range(len(ov) // 12))]
                    append_polys(opts, o["poly_data"], out_v, out_uv, out_tex, out_flags, out_shade)
            if not out_v:
                continue
            va = np.array(out_v, dtype=np.float32)
            min_x = float(va[:, :, 0].min())
            max_x = float(va[:, :, 0].max())
            min_z = float(va[:, :, 2].min())
            max_z = float(va[:, :, 2].max())
            self.blocks.append({
                "bbox": (min_x, max_x, min_z, max_z),
                "v": va,
                "uv": np.array(out_uv, dtype=np.float32),
                "tex": np.array(out_tex, dtype=np.int32),
                "flags": np.array(out_flags, dtype=np.uint8),
                "shade": np.array(out_shade, dtype=np.float32),
            })

    def _node_frame(self, node_idx):
        i = max(0, min(len(self.nodes) - 1, int(node_idx)))
        n = self.nodes[i]
        return (float(n[0]), float(n[1]), float(n[2])), (float(n[3]), float(n[4])), (-float(n[4]), float(n[3]))

    def _placement_world(self, p):
        i = max(0, min(len(self.nodes) - 1, int(p[0])))
        n = self.nodes[i]
        rx, rz = float(n[3]), float(n[4])
        ox, oz = -rz, rx
        wx = float(n[0]) + rx * float(p[1]) + ox * float(p[2])
        wy = float(n[1]) + float(p[3])
        wz = float(n[2]) + rz * float(p[1]) + oz * float(p[2])
        yaw = math.radians(float(p[4]))
        nx = rx * math.cos(yaw) + ox * math.sin(yaw)
        nz = rz * math.cos(yaw) + oz * math.sin(yaw)
        return wx, wy, wz, nx, nz, float(p[5]), str(p[6])

    def _rasterize_tri(self, color, zbuf, sx, sy, sz, u, v, tex_arr, flags, shade, ortho=True):
        h, w = zbuf.shape
        x0 = max(0, int(math.floor(min(sx[0], sx[1], sx[2]))))
        x1 = min(w - 1, int(math.ceil(max(sx[0], sx[1], sx[2]))))
        y0 = max(0, int(math.floor(min(sy[0], sy[1], sy[2]))))
        y1 = min(h - 1, int(math.ceil(max(sy[0], sy[1], sy[2]))))
        if x1 < x0 or y1 < y0:
            return
        dx01, dy01 = sx[1] - sx[0], sy[1] - sy[0]
        dx12, dy12 = sx[2] - sx[1], sy[2] - sy[1]
        dx20, dy20 = sx[0] - sx[2], sy[0] - sy[2]
        area = dx01 * (sy[2] - sy[0]) - dy01 * (sx[2] - sx[0])
        if abs(area) < 0.25:
            return
        inv_area = 1.0 / area
        xs = np.arange(x0, x1 + 1, dtype=np.float32)[None, :] + 0.5
        ys = np.arange(y0, y1 + 1, dtype=np.float32)[:, None] + 0.5
        w0 = (sx[2] - sx[1]) * (ys - sy[1]) - (sy[2] - sy[1]) * (xs - sx[1])
        w1 = (sx[0] - sx[2]) * (ys - sy[2]) - (sy[0] - sy[2]) * (xs - sx[2])
        w2 = (sx[1] - sx[0]) * (ys - sy[0]) - (sy[1] - sy[0]) * (xs - sx[0])
        if area > 0:
            mask = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        else:
            mask = (w0 <= 1e-4) & (w1 <= 1e-4) & (w2 <= 1e-4)
        if not mask.any():
            return
        b0 = w0 * inv_area
        b1 = w1 * inv_area
        b2 = w2 * inv_area
        zb_sub = zbuf[y0:y1 + 1, x0:x1 + 1]
        if ortho:
            # Top-down: larger y wins
            z = b0 * sz[0] + b1 * sz[1] + b2 * sz[2]
            vis = mask & (z >= zb_sub)
        else:
            # 3D perspective: smaller z_cam wins; interpolate 1/z linearly
            inv_z = b0 / sz[0] + b1 / sz[1] + b2 / sz[2]
            z = 1.0 / np.maximum(inv_z, 1e-6)
            vis = mask & (z < zb_sub)
        if not vis.any():
            return
        vy, vx = np.nonzero(vis)
        if ortho:
            bu = b0[vy, vx] * u[0] + b1[vy, vx] * u[1] + b2[vy, vx] * u[2]
            bv = b0[vy, vx] * v[0] + b1[vy, vx] * v[1] + b2[vy, vx] * v[2]
        else:
            iz = z[vy, vx]
            bu = (b0[vy, vx] * (u[0] / sz[0]) + b1[vy, vx] * (u[1] / sz[1]) + b2[vy, vx] * (u[2] / sz[2])) * iz
            bv = (b0[vy, vx] * (v[0] / sz[0]) + b1[vy, vx] * (v[1] / sz[1]) + b2[vy, vx] * (v[2] / sz[2])) * iz
        th, tw = tex_arr.shape[0], tex_arr.shape[1]
        tx = np.floor(np.mod(bu, 1.0) * tw).astype(np.int32)
        ty = np.floor(np.mod(bv, 1.0) * th).astype(np.int32)
        samples = tex_arr[ty, tx]
        cutout = bool(flags & 4)
        transp = bool(flags & 2)
        if cutout and not transp:
            keep = samples[:, 3] >= 128
            if not keep.any():
                return
            vy, vx, samples = vy[keep], vx[keep], samples[keep]
            zz = z[vy, vx]
        else:
            zz = z[vy, vx]
        col_sub = color[y0:y1 + 1, x0:x1 + 1]
        rgb = np.clip(samples[:, :3].astype(np.float32) * shade, 0, 255)
        if transp:
            a = np.minimum(samples[:, 3].astype(np.float32) / 255.0, 0.45)[:, None]
            if (a[:, 0] <= 0.02).all():
                return
            dst = col_sub[vy, vx].astype(np.float32)
            col_sub[vy, vx] = np.clip(dst * (1.0 - a) + rgb * a, 0, 255).astype(np.uint8)
        else:
            col_sub[vy, vx] = rgb.astype(np.uint8)
            zb_sub[vy, vx] = zz

    def render_top(self, x, z, pin_y, node_idx, span=30.0, peel_ceiling=True, placed_list=None, size=384):
        span = max(10.0, min(80.0, float(span)))
        color = np.full((size, size, 3), (30, 36, 42), dtype=np.uint8)
        zbuf = np.full((size, size), -1e9, dtype=np.float32)
        x_min, x_max = x - span, x + span
        z_min, z_max = z - span, z + span
        inv_s = size / (2.0 * span)
        y_cut = pin_y + 7.5
        transp_queue = []

        for blk in self.blocks:
            bx0, bx1, bz0, bz1 = blk["bbox"]
            if bx1 < x_min or bx0 > x_max or bz1 < z_min or bz0 > z_max:
                continue
            va = blk["v"]
            uva = blk["uv"]
            texa = blk["tex"]
            flagsa = blk["flags"]
            shadea = blk["shade"]
            # Vectorized cull
            tx0 = va[:, :, 0].min(axis=1)
            tx1 = va[:, :, 0].max(axis=1)
            tz0 = va[:, :, 2].min(axis=1)
            tz1 = va[:, :, 2].max(axis=1)
            ok = (tx1 >= x_min) & (tx0 <= x_max) & (tz1 >= z_min) & (tz0 <= z_max)
            if peel_ceiling:
                ok &= va[:, :, 1].min(axis=1) <= y_cut
            for i in np.nonzero(ok)[0]:
                tri = va[i]
                sx = (tri[:, 0] - x_min) * inv_s
                sy = (z_max - tri[:, 2]) * inv_s
                sz = tri[:, 1]
                fl = int(flagsa[i])
                tex_arr = self.textures.get(int(texa[i]), self.fallback_tex)
                if fl & 2:
                    transp_queue.append((float(sz.mean()), sx, sy, sz, uva[i, :, 0], uva[i, :, 1], tex_arr, fl,
                                         float(shadea[i])))
                else:
                    self._rasterize_tri(color, zbuf, sx, sy, sz, uva[i, :, 0], uva[i, :, 1], tex_arr, fl,
                                        float(shadea[i]), ortho=True)

        # Blend semi-transparent glass/water bottom-to-top
        transp_queue.sort(key=lambda item: item[0])
        for _, sx, sy, sz, u, v, tex_arr, fl, sh in transp_queue:
            self._rasterize_tri(color, zbuf, sx, sy, sz, u, v, tex_arr, fl, sh, ortho=True)

        img = Image.fromarray(color, mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")

        # Subtle 10 m grid
        step = 5.0 if span <= 20.0 else 10.0
        gx = math.floor(x_min / step) * step
        while gx <= x_max:
            px = (gx - x_min) * inv_s
            draw.line([(px, 0), (px, size)], fill=(255, 255, 255, 28), width=1)
            gx += step
        gz = math.floor(z_min / step) * step
        while gz <= z_max:
            py = (z_max - gz) * inv_s
            draw.line([(0, py), (size, py)], fill=(255, 255, 255, 28), width=1)
            gz += step

        # Road direction arrow at nearest node
        (nx0, _, nz0), _, (ox, oz) = self._node_frame(node_idx)
        ax0, ay0 = (nx0 - x_min) * inv_s, (z_max - nz0) * inv_s
        ax1, ay1 = ax0 + ox * 5.0 * inv_s, ay0 - oz * 5.0 * inv_s
        if -20 <= ax0 <= size + 20 and -20 <= ay0 <= size + 20:
            draw.line([(ax0, ay0), (ax1, ay1)], fill=(255, 210, 90, 210), width=2)
            draw.ellipse([ax0 - 2, ay0 - 2, ax0 + 2, ay0 + 2], fill=(255, 210, 90, 230))

        # Nearby placed objects
        for p in placed_list or []:
            wx, _, wz, dx, dz, sc, name = self._placement_world(p)
            if wx < x_min - 4 or wx > x_max + 4 or wz < z_min - 4 or wz > z_max + 4:
                continue
            px, py = (wx - x_min) * inv_s, (z_max - wz) * inv_s
            col = _obj_colour_rgb(name)
            r = max(4.0, (1.2 if name == "haystack" else 1.0) * sc * inv_s)
            draw.ellipse([px - r, py - r, px + r, py + r], fill=col + (225,), outline=(20, 20, 24, 240), width=2)
            if name != "haystack":
                draw.line([(px, py), (px + dx * 2.4 * inv_s, py - dz * 2.4 * inv_s)], fill=col + (255,), width=2)

        # Pin marker & true 1.2 m reference circle at center
        cx, cy = size * 0.5, size * 0.5
        ref_r = 1.2 * inv_s
        draw.ellipse([cx - ref_r, cy - ref_r, cx + ref_r, cy + ref_r], outline=(60, 240, 255, 220), width=2)
        draw.line([(cx - 12, cy), (cx + 12, cy)], fill=(60, 240, 255, 240), width=2)
        draw.line([(cx, cy - 12), (cx, cy + 12)], fill=(60, 240, 255, 240), width=2)

        # Scale bar & header
        bar_m = 5 if span <= 20 else 10
        bar_px = bar_m * inv_s
        draw.rectangle([10, size - 22, 10 + bar_px, size - 18], fill=(255, 255, 255, 230))
        draw.text((10, size - 36), f"{bar_m} m", fill=(255, 255, 255, 235))
        peel_tag = " [roof peeled]" if peel_ceiling else ""
        draw.rectangle([0, 0, size, 20], fill=(10, 14, 18, 175))
        draw.text((8, 4), f"TOP-DOWN  node {int(node_idx)}  +/-{int(span)}m{peel_tag}", fill=(195, 240, 255, 255))

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def render_3d(self, x, z, pin_y, node_idx, orbit_deg=0.0, placed_list=None, size=384):
        # Camera 16 m back and 5.5 m above the pin, looking at (x, pin_y + 1.5, z)
        _, _, (fwd_x, fwd_z) = self._node_frame(node_idx)
        ang = math.radians(float(orbit_deg))
        ca, sa = math.cos(ang), math.sin(ang)
        dir_x = fwd_x * ca - fwd_z * sa
        dir_z = fwd_x * sa + fwd_z * ca
        eye = np.array([x - dir_x * 16.0, pin_y + 5.5, z - dir_z * 16.0], dtype=np.float32)
        target = np.array([x, pin_y + 1.5, z], dtype=np.float32)
        fwd = target - eye
        fwd /= np.linalg.norm(fwd) or 1.0
        world_up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        right = np.cross(world_up, fwd)
        right /= np.linalg.norm(right) or 1.0
        up = np.cross(fwd, right)
        fov = math.radians(60.0)
        focal = (size * 0.5) / math.tan(fov * 0.5)
        cx_s, cy_s = size * 0.5, size * 0.5

        def project_world(pt):
            d = np.array(pt, dtype=np.float32) - eye
            cz = float(np.dot(d, fwd))
            if cz < 0.5:
                return None
            cx = float(np.dot(d, right))
            cy = float(np.dot(d, up))
            return cx_s + (cx / cz) * focal, cy_s - (cy / cz) * focal, cz

        # Sky gradient background
        ys = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]
        sky_top = np.array([42, 68, 108], dtype=np.float32)
        sky_bot = np.array([128, 152, 178], dtype=np.float32)
        bg = np.clip(sky_top * (1.0 - ys[..., None]) + sky_bot * ys[..., None], 0, 255).astype(np.uint8)
        color = np.repeat(bg, size, axis=1)
        zbuf = np.full((size, size), 1e9, dtype=np.float32)

        reach = 90.0
        x_min, x_max = x - reach, x + reach
        z_min, z_max = z - reach, z + reach
        transp_queue = []

        for blk in self.blocks:
            bx0, bx1, bz0, bz1 = blk["bbox"]
            if bx1 < x_min or bx0 > x_max or bz1 < z_min or bz0 > z_max:
                continue
            va = blk["v"]
            uva = blk["uv"]
            texa = blk["tex"]
            flagsa = blk["flags"]
            shadea = blk["shade"]
            rel = va - eye[None, None, :]
            cz = rel @ fwd
            # Reject triangles completely behind the near plane or very far
            ok = (cz.max(axis=1) >= 0.5) & (cz.min(axis=1) <= 130.0)
            if not ok.any():
                continue
            cx = rel @ right
            cy = rel @ up
            for i in np.nonzero(ok)[0]:
                pts_c = np.stack([cx[i], cy[i], cz[i]], axis=1)
                uv_t = uva[i]
                clipped = [(pts_c, uv_t)] if pts_c[:, 2].min() >= 0.5 else _clip_tri_near(pts_c, uv_t, near=0.5)
                if not clipped:
                    continue
                fl = int(flagsa[i])
                tex_arr = self.textures.get(int(texa[i]), self.fallback_tex)
                sh = float(shadea[i])
                for cp, cu in clipped:
                    iz = cp[:, 2]
                    sx = cx_s + (cp[:, 0] / iz) * focal
                    sy = cy_s - (cp[:, 1] / iz) * focal
                    if sx.max() < 0 or sx.min() >= size or sy.max() < 0 or sy.min() >= size:
                        continue
                    if fl & 2:
                        transp_queue.append((float(iz.mean()), sx, sy, iz, cu[:, 0], cu[:, 1], tex_arr, fl, sh))
                    else:
                        self._rasterize_tri(color, zbuf, sx, sy, iz, cu[:, 0], cu[:, 1], tex_arr, fl, sh, ortho=False)

        # Alpha-blended glass/water back-to-front
        transp_queue.sort(key=lambda item: -item[0])
        for _, sx, sy, sz, u, v, tex_arr, fl, sh in transp_queue:
            self._rasterize_tri(color, zbuf, sx, sy, sz, u, v, tex_arr, fl, sh, ortho=False)

        img = Image.fromarray(color, mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")

        # Draw nearby placed objects as projected marker discs
        for p in placed_list or []:
            wx, wy, wz, _, _, sc, name = self._placement_world(p)
            if math.hypot(wx - x, wz - z) > 45.0:
                continue
            pr = project_world((wx, wy + 0.6 * sc, wz))
            if pr and 0 <= pr[0] < size and 0 <= pr[1] < size:
                col = _obj_colour_rgb(name)
                r = max(3.0, min(20.0, (1.0 * sc / pr[2]) * focal))
                draw.ellipse([pr[0] - r, pr[1] - r, pr[0] + r, pr[1] + r], fill=col + (210,),
                             outline=(15, 15, 18, 230), width=2)

        # Ground reference ring (1.2 m radius) around pin base
        ring = []
        for k in range(25):
            a = k * 2.0 * math.pi / 24.0
            pr = project_world((x + math.cos(a) * 1.2, pin_y + 0.08, z + math.sin(a) * 1.2))
            if pr:
                ring.append((pr[0], pr[1]))
        if len(ring) >= 2:
            draw.line(ring, fill=(60, 240, 255, 225), width=2)

        # Vertical cyan pin beacon pole with +0m / +2m / +4m / +6m ticks
        p_bot = project_world((x, pin_y, z))
        p_top = project_world((x, pin_y + 6.0, z))
        if p_bot and p_top:
            draw.line([(p_bot[0], p_bot[1]), (p_top[0], p_top[1])], fill=(60, 240, 255, 240), width=3)
            for h_m in (0, 2, 4, 6):
                pt = project_world((x, pin_y + h_m, z))
                if pt:
                    draw.line([(pt[0] - 5, pt[1]), (pt[0] + 5, pt[1])], fill=(255, 255, 255, 240), width=2)
                    draw.text((pt[0] + 7, pt[1] - 5), f"+{h_m}m", fill=(215, 248, 255, 255))

        draw.rectangle([0, 0, size, 20], fill=(10, 14, 18, 175))
        draw.text((8, 4), f"3D VIEW  node {int(node_idx)}  orbit {int(round(orbit_deg)) % 360} deg",
                  fill=(195, 240, 255, 255))

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


def placed(number):
    out = []
    if PLACEMENTS.exists():
        for line in PLACEMENTS.read_text().splitlines():
            w = line.split("#")[0].split()
            if len(w) >= 8 and w[0] == str(number):
                out.append([int(w[1]), float(w[2]), float(w[3]), float(w[4]), float(w[5]), float(w[6]), w[7]])
    return out


PAGE = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Place objects: trk__TRK__</title>
<style>
body { margin: 0; font: 13px system-ui, sans-serif; background: #1d2024; color: #ddd; overflow: hidden; }
#bar { position: fixed; top: 0; left: 0; right: 0; padding: 6px 10px; background: #2a2e34; display: flex; gap: 10px; align-items: center; z-index: 2; }
#bar input, #bar select { width: 110px; background: #15171a; color: #eee; border: 1px solid #444; padding: 2px 4px; }
#bar input#scale { width: 58px; }
#bar button { background: #3b4250; color: #eee; border: 1px solid #555; padding: 3px 10px; cursor: pointer; }
#bar button.active { background: #1e5f74; border-color: #3cf0ff; color: #fff; }
#out { position: fixed; right: 0; top: 36px; bottom: 0; width: 420px; background: #15171ae8; padding: 8px; box-sizing: border-box; display: flex; flex-direction: column; gap: 6px; overflow-y: auto; }
#palette-wrap { border: 1px solid #333; background: #111317; padding: 6px; }
#palette-head { font: 11px monospace; color: #9ab; margin-bottom: 5px; display: flex; justify-content: space-between; }
#palette { display: flex; flex-direction: column; gap: 4px; max-height: 115px; overflow-y: auto; }
.pal-item { display: flex; align-items: center; gap: 8px; width: 100%; text-align: left; background: #1b1f25; color: #ddd; border: 1px solid #2e343d; border-radius: 4px; padding: 4px 8px; cursor: pointer; font: 12px monospace; box-sizing: border-box; }
.pal-item:hover { background: #242a33; border-color: #4b5563; }
.pal-item.active { background: #293446; border-color: #7aa7ff; color: #fff; }
.pal-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; border: 1px solid #0006; }
.pal-name { font-weight: 600; flex: 1; }
.pal-key { color: #789; font-size: 11px; }
.pal-count { color: #9ab; background: #0e1013; border-radius: 10px; padding: 1px 6px; font-size: 11px; }
#preview-wrap { border: 1px solid #333; background: #111317; padding: 6px; display: flex; flex-direction: column; gap: 5px; }
#preview-hint { font: 11px monospace; color: #89a; }
#preview-bar { display: none; flex-wrap: wrap; gap: 4px; align-items: center; font: 11px monospace; }
#preview-bar button { background: #262c35; color: #ddd; border: 1px solid #444; padding: 2px 6px; cursor: pointer; font: 11px monospace; }
#preview-bar button.active { background: #1e5f74; border-color: #3cf0ff; color: #fff; }
#preview-bar label { display: flex; align-items: center; gap: 3px; color: #bcd; }
#preview-img { display: none; width: 100%; aspect-ratio: 1; background: #181d22; border: 1px solid #2e343d; cursor: crosshair; object-fit: contain; }
#preview-status { display: none; font: 11px monospace; color: #7de8f2; white-space: pre-wrap; }
#lines { flex: 1; min-height: 90px; width: 100%; background: #0e0f11; color: #cfe; font: 12px monospace; border: 1px solid #333; }
#lines { flex: 1; width: 100%; background: #0e0f11; color: #cfe; font: 12px monospace; border: 1px solid #333; }
#info { font: 12px monospace; color: #9ab; white-space: pre; }
canvas { position: fixed; top: 36px; left: 0; }
</style></head><body>
<div id="bar"><b>trk__TRK__</b> &nbsp; name <select id="name">__OPTIONS__</select> scale <input id="scale" value="1.0">
<label><input type="checkbox" id="ground" checked> stand on the ground</label>
<button id="pin-mode" title="Click on the map to drop a preview pin (or Alt+click anytime)">Pin preview</button>
<button id="undo">Undo</button><button id="clear">Clear all</button><button id="copy">Copy</button>
<span style="color:#889"><span style="color:#7aa7ff">&#9679;</span> cow &middot; <span style="color:#e8b840">&#9679;</span> haystack (1.2m) &middot; Alt+click: pin &middot; click: place &middot; right click: delete</span></div>
<canvas id="c"></canvas>
<div id="out">
<div id="palette-wrap"><div id="palette-head"><span>OBJECTS (click or press 1-9)</span><span id="pal-total">0 placed</span></div><div id="palette"></div></div>
<div id="preview-wrap">
  <div id="preview-hint">Alt+click (or toggle Pin preview) to inspect a spot</div>
  <div id="preview-bar">
    <button id="pv-top" class="active">Top</button>
    <button id="pv-3d">3D</button>
    <label id="pv-peel-wrap"><input type="checkbox" id="pv-peel" checked>Peel roof</label>
    <button id="pv-prev" title="Zoom in (Top) or orbit left (3D)">-</button>
    <button id="pv-next" title="Zoom out (Top) or orbit right (3D)">+</button>
    <button id="pv-place" title="Place selected object at the pin">Place here</button>
    <button id="pv-clear" title="Clear pin">&times;</button>
  </div>
  <img id="preview-img" alt="Location preview">
  <div id="preview-status"></div>
</div>
<div id="info">-</div><div id="saved" style="font: 12px monospace; color: #8c8">-</div><textarea id="lines" spellcheck="false"></textarea></div>
<script>
const TRACK = __TRACK__, NODES = __NODES__, POLYS = __POLYS__, PLACED = __PLACED__, CARDS = __CARDS__, OBJECTS = __OBJECTS__;
const cv = document.getElementById('c'), cx = cv.getContext('2d');
const nameSelect = document.getElementById('name');
const paletteEl = document.getElementById('palette');
const palTotalEl = document.getElementById('pal-total');
let selectedName = nameSelect.value || (OBJECTS[0] && OBJECTS[0].name) || 'cow';
let pinMode = false, pin = null, previewView = 'top', previewSpan = 30, previewOrbit = 0, previewSeq = 0;
const pinModeBtn = document.getElementById('pin-mode');
const pvHint = document.getElementById('preview-hint');
const pvBar = document.getElementById('preview-bar');
const pvImg = document.getElementById('preview-img');
const pvStatus = document.getElementById('preview-status');
const pvTop = document.getElementById('pv-top'), pv3d = document.getElementById('pv-3d');
const pvPeel = document.getElementById('pv-peel'), pvPeelWrap = document.getElementById('pv-peel-wrap');
const pvPrev = document.getElementById('pv-prev'), pvNext = document.getElementById('pv-next');
function dropPin(x, z) {
  const i = nearest(x, z), n = node(i);
  const g = groundAt(x, z, n.y);
  const y = g !== null ? g : n.y;
  const dx = x - n.x, dz = z - n.z;
  const across = dx * n.rx + dz * n.rz, along = dx * n.ox + dz * n.oz;
  pin = { x, z, y, node: i, across: +across.toFixed(2), along: +along.toFixed(2), up: +(y - n.y).toFixed(2), hasGround: g !== null };
  updatePreview();
  draw();
}
function updatePreview() {
  if (!pin) {
    pvHint.style.display = '';
    pvBar.style.display = 'none';
    pvImg.style.display = 'none';
    pvStatus.style.display = 'none';
    return;
  }
  pvHint.style.display = 'none';
  pvBar.style.display = 'flex';
  pvStatus.style.display = '';
  pvTop.classList.toggle('active', previewView === 'top');
  pv3d.classList.toggle('active', previewView === '3d');
  pvPeelWrap.style.display = previewView === 'top' ? 'flex' : 'none';
  pvPrev.textContent = previewView === 'top' ? 'In' : '\u25c0';
  pvNext.textContent = previewView === 'top' ? 'Out' : '\u25b6';
  const baseInfo = 'pin node ' + pin.node + '  across ' + pin.across + '  along ' + pin.along + '  up ' + pin.up
    + (pin.hasGround ? '' : '  (no ground polygon)');
  if (location.protocol === 'file:') {
    pvImg.style.display = 'none';
    pvStatus.textContent = baseInfo + '\nRun python3 tools/place_objects.py to enable live previews.';
    return;
  }
  pvImg.style.display = 'block';
  pvStatus.textContent = baseInfo + '  [rendering...]';
  const seq = ++previewSeq;
  const qs = new URLSearchParams({
    x: pin.x.toFixed(2), z: pin.z.toFixed(2), y: pin.y.toFixed(2), node: String(pin.node),
    view: previewView, span: String(previewSpan), peel: pvPeel.checked ? '1' : '0',
    orbit: String(previewOrbit), t: String(Date.now())
  });
  const url = '/preview?' + qs.toString();
  const img = new Image();
  img.onload = () => {
    if (seq !== previewSeq) return;
    pvImg.src = url;
    pvStatus.textContent = baseInfo + (previewView === 'top' ? '  (click image to move pin)' : '');
  };
  img.onerror = () => {
    if (seq !== previewSeq) return;
    pvStatus.textContent = baseInfo + '\nPreview failed (is python3 tools/place_objects.py still running?)';
  };
  img.src = url;
}
pinModeBtn.onclick = () => {
  pinMode = !pinMode;
  pinModeBtn.classList.toggle('active', pinMode);
  cv.style.cursor = pinMode ? 'crosshair' : '';
};
pvTop.onclick = () => { previewView = 'top'; updatePreview(); draw(); };
pv3d.onclick = () => { previewView = '3d'; updatePreview(); draw(); };
pvPeel.onchange = () => updatePreview();
pvPrev.onclick = () => {
  if (previewView === 'top') { previewSpan = previewSpan > 30 ? 30 : 15; }
  else { previewOrbit = (previewOrbit - 45) % 360; }
  updatePreview(); draw();
};
pvNext.onclick = () => {
  if (previewView === 'top') { previewSpan = previewSpan < 30 ? 30 : 50; }
  else { previewOrbit = (previewOrbit + 45) % 360; }
  updatePreview(); draw();
};
document.getElementById('pv-place').onclick = () => {
  if (!pin) return;
  const placedNow = placement(pin.x, pin.z, Math.random() * 360);
  mine.push(placedNow);
  text(); save(); draw();
  setTimeout(updatePreview, 120);
};
document.getElementById('pv-clear').onclick = () => { pin = null; updatePreview(); draw(); };
pvImg.addEventListener('click', e => {
  if (!pin || previewView !== 'top') return;
  const rect = pvImg.getBoundingClientRect();
  const fx = (e.clientX - rect.left) / rect.width;
  const fy = (e.clientY - rect.top) / rect.height;
  dropPin(pin.x + (fx - 0.5) * 2 * previewSpan, pin.z - (fy - 0.5) * 2 * previewSpan);
});
function objColour(name, isNew) {
  if (name === 'cow') return isNew ? '#ff7a5c' : '#7aa7ff';
  if (name === 'haystack') return isNew ? '#ffe066' : '#e8b840';
  let h = 2166136261;
  for (let i = 0; i < name.length; i++) h = Math.imul(h ^ name.charCodeAt(i), 16777619);
  const hue = Math.abs(h) % 360;
  return isNew ? 'hsl(' + hue + ',90%,72%)' : 'hsl(' + hue + ',72%,58%)';
}
function selectObject(name) {
  selectedName = name;
  nameSelect.value = name;
  renderPalette();
}
function renderPalette() {
  const counts = {};
  for (const p of mine) { const k = p[6] || 'cow'; counts[k] = (counts[k] || 0) + 1; }
  palTotalEl.textContent = mine.length + ' placed';
  paletteEl.innerHTML = '';
  OBJECTS.forEach((obj, idx) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'pal-item' + (obj.name === selectedName ? ' active' : '');
    if (obj.desc) btn.title = obj.desc;
    const dot = document.createElement('span');
    dot.className = 'pal-dot';
    dot.style.background = objColour(obj.name, false);
    const label = document.createElement('span');
    label.className = 'pal-name';
    label.textContent = obj.name;
    btn.appendChild(dot);
    btn.appendChild(label);
    if (idx < 9) {
      const key = document.createElement('span');
      key.className = 'pal-key';
      key.textContent = '[' + (idx + 1) + ']';
      btn.appendChild(key);
    }
    const badge = document.createElement('span');
    badge.className = 'pal-count';
    badge.textContent = counts[obj.name] || 0;
    btn.appendChild(badge);
    btn.onclick = () => selectObject(obj.name);
    paletteEl.appendChild(btn);
  });
}
nameSelect.onchange = () => selectObject(nameSelect.value);
addEventListener('keydown', e => {
  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  const idx = e.key >= '1' && e.key <= '9' ? parseInt(e.key, 10) - 1 : -1;
  if (idx >= 0 && idx < OBJECTS.length) selectObject(OBJECTS[idx].name);
});
let W, H, scale = 1, ox = 0, oy = 0;
const lines = document.getElementById('lines'), info = document.getElementById('info');
const mine = PLACED.map(p => p.slice());   // the track's placements: there before, then new
let lastGround = null;
let before = PLACED.length;   // the first `before` of mine were there before (blue)
function size() { W = cv.width = innerWidth - 420; H = cv.height = innerHeight - 36; draw(); }
// The view: world x right, world z up the screen.
function toScreen(x, z) { return [(x - ox) * scale + W / 2, H / 2 - (z - oy) * scale]; }
function toWorld(px, py) { return [(px - W / 2) / scale + ox, oy - (py - H / 2) / scale]; }
(function fit() {
  let x0 = 1e9, x1 = -1e9, z0 = 1e9, z1 = -1e9;
  for (const n of NODES) { x0 = Math.min(x0, n[0]); x1 = Math.max(x1, n[0]); z0 = Math.min(z0, n[2]); z1 = Math.max(z1, n[2]); }
  ox = (x0 + x1) / 2; oy = (z0 + z1) / 2; scale = Math.min((innerWidth - 460) / (x1 - x0 + 100), (innerHeight - 80) / (z1 - z0 + 100));
})();
function node(i) { const n = NODES[i]; return { x: n[0], y: n[1], z: n[2], rx: n[3], rz: n[4], ox: -n[4], oz: n[3] }; }
function nearest(x, z) {
  let best = 0, d = 1e30;
  for (let i = 0; i < NODES.length; i++) { const dx = NODES[i][0] - x, dz = NODES[i][2] - z, e = dx * dx + dz * dz; if (e < d) { d = e; best = i; } }
  return best;
}
// The ground's height under a point: the flat polygons containing it, the one nearest the node's height.
function groundAt(x, z, near) {
  let best = null;
  for (const p of POLYS) {
    if (p[12] !== 1) continue;
    for (const t of [[0, 1, 2], [0, 2, 3]]) {
      const a = t.map(k => [p[k * 3], p[k * 3 + 1], p[k * 3 + 2]]);
      const d = (a[1][1] - a[2][1]) * (a[0][0] - a[2][0]) + (a[2][0] - a[1][0]) * (a[0][1] - a[2][1]);
      if (Math.abs(d) < 1e-9) continue;
      const l0 = ((a[1][1] - a[2][1]) * (x - a[2][0]) + (a[2][0] - a[1][0]) * (z - a[2][1])) / d;
      const l1 = ((a[2][1] - a[0][1]) * (x - a[2][0]) + (a[0][0] - a[2][0]) * (z - a[2][1])) / d;
      const l2 = 1 - l0 - l1;
      if (l0 < -1e-4 || l1 < -1e-4 || l2 < -1e-4) continue;
      const y = l0 * a[0][2] + l1 * a[1][2] + l2 * a[2][2];
      if (best === null || Math.abs(y - near) < Math.abs(best - near)) best = y;
    }
  }
  return best;
}
function placement(x, z, yawDeg) {
  const i = nearest(x, z), n = node(i), dx = x - n.x, dz = z - n.z;
  const across = dx * n.rx + dz * n.rz, along = dx * n.ox + dz * n.oz;
  let up = 0;
  lastGround = null;
  if (document.getElementById('ground').checked) { const g = groundAt(x, z, n.y); lastGround = g; if (g !== null) up = g - n.y; }
  return [i, +across.toFixed(2), +along.toFixed(2), +up.toFixed(2), +yawDeg.toFixed(0),
          +(parseFloat(document.getElementById('scale').value) || 1).toFixed(2), selectedName || 'cow'];
}
function where(p) {
  const n = node(p[0]);
  return [n.x + n.rx * p[1] + n.ox * p[2], n.z + n.rz * p[1] + n.oz * p[2], n, p[4] * Math.PI / 180];
}
// Saved at once to placements.txt by the script serving the page (none when opened as a file).
function save() {
  const saved = document.getElementById('saved');
  if (location.protocol === 'file:') { saved.textContent = 'opened as a file: not saved (copy the lines)'; return; }
  fetch('/save', { method: 'POST', body: JSON.stringify({ track: TRACK, lines: mine.map(p => [TRACK, ...p].join(' ')) }) })
    .then(r => r.json()).then(j => { saved.textContent = j.ok ? 'saved ' + new Date().toLocaleTimeString() + ': ' + j.count + ' on this track' : 'NOT SAVED: ' + j.error; })
    .catch(e => { saved.textContent = 'NOT SAVED: ' + e + ' (is the script still running?)'; });
}
function text() {
  lines.value = '# trk' + String(TRACK).padStart(3, '0') + ': the whole list -- in place of its lines in placements.txt\n'
    + mine.map(p => [TRACK, ...p].join(' ')).join('\n') + (mine.length ? '\n' : '');
  renderPalette();
}
function draw() {
  cx.fillStyle = '#20262a'; cx.fillRect(0, 0, W, H);
  const fills = [null, '#4a5a48', '#2a2c30'];
  for (const kind of [1, 2]) {
    cx.fillStyle = fills[kind];
    cx.beginPath();
    for (const p of POLYS) {
      if (p[12] !== kind) continue;
      const a = toScreen(p[0], p[1]);
      if (a[0] < -200 || a[0] > W + 200 || a[1] < -200 || a[1] > H + 200) continue;
      cx.moveTo(a[0], a[1]);
      for (let k = 1; k < 4; k++) { const b = toScreen(p[k * 3], p[k * 3 + 1]); cx.lineTo(b[0], b[1]); }
      cx.closePath();
    }
    cx.fill();
  }
  // The collision walls (the .col's: each node's left and right wall), red.
  cx.strokeStyle = '#e04040'; cx.lineWidth = 1.5;
  for (const side of [-1, 1]) {
    cx.beginPath();
    NODES.forEach((n, i) => {
      const d = side < 0 ? -n[5] : n[6], s = toScreen(n[0] + n[3] * d, n[2] + n[4] * d);
      i ? cx.lineTo(s[0], s[1]) : cx.moveTo(s[0], s[1]);
    });
    cx.closePath(); cx.stroke();
  }
  // The flat cards (trees, bushes, the corn's and the forests' walls), orange.
  cx.strokeStyle = '#ff9a2e'; cx.lineWidth = 1.5; cx.beginPath();
  for (const c of CARDS) { const a = toScreen(c[0], c[1]), b = toScreen(c[2], c[3]); cx.moveTo(a[0], a[1]); cx.lineTo(b[0], b[1]); }
  cx.stroke();
  // The road's nodes.
  cx.strokeStyle = '#d8c060'; cx.lineWidth = 1; cx.beginPath();
  NODES.forEach((n, i) => { const s = toScreen(n[0], n[2]); i ? cx.lineTo(s[0], s[1]) : cx.moveTo(s[0], s[1]); });
  cx.stroke();
  cx.fillStyle = '#e8d890'; cx.font = '11px monospace';
  const every = scale > 3 ? 1 : scale > 1 ? 5 : 10;
  // Each node's tick: the way the road runs on from it (its "along"), 4 m or 8 pixels.
  cx.strokeStyle = '#f0a040'; cx.lineWidth = 1; cx.beginPath();
  NODES.forEach((n, i) => {
    if (scale < 1 && i % every) return;
    const s = toScreen(n[0], n[2]), len = Math.max(4, 8 / scale);
    const e = toScreen(n[0] - n[4] * len, n[2] + n[3] * len);
    cx.moveTo(s[0], s[1]); cx.lineTo(e[0], e[1]);
  });
  cx.stroke();
  NODES.forEach((n, i) => {
    if (i % every) return;
    const s = toScreen(n[0], n[2]);
    cx.fillRect(s[0] - 1.5, s[1] - 1.5, 3, 3);
    cx.fillText(i, s[0] + 4, s[1] - 4);
  });
  { const n = node(0), a = toScreen(n.x - n.rx * 12, n.z - n.rz * 12), b = toScreen(n.x + n.rx * 12, n.z + n.rz * 12);
    cx.strokeStyle = '#fff'; cx.lineWidth = 3; cx.beginPath(); cx.moveTo(a[0], a[1]); cx.lineTo(b[0], b[1]); cx.stroke();
    cx.fillStyle = '#fff'; cx.fillText('START / FINISH (node 0)', b[0] + 6, b[1]); }
  const mark = (p, isNew) => {
    const [x, z, , yaw] = where(p), n = node(p[0]);
    const name = p[6] || 'cow', objScale = p[5] || 1;
    const s = toScreen(x, z);
    if (name === 'haystack') {
      const r = Math.max(3.5, 1.2 * objScale * scale);
      cx.fillStyle = objColour(name, isNew);
      cx.strokeStyle = '#3a2a0a'; cx.lineWidth = 1.5;
      cx.beginPath(); cx.arc(s[0], s[1], r, 0, 7); cx.fill(); cx.stroke();
      if (scale > 2.5) {
        cx.fillStyle = '#fff5d0'; cx.font = 'bold 10px monospace';
        cx.fillText('H', s[0] - 3, s[1] + 3.5);
      }
      return;
    }
    const colour = objColour(name, isNew);
    const nose = [n.rx * Math.cos(yaw) + n.ox * Math.sin(yaw), n.rz * Math.cos(yaw) + n.oz * Math.sin(yaw)];
    const e = toScreen(x + nose[0] * 2.5, z + nose[1] * 2.5);
    const r = Math.max(3, 1.2 * scale);
    cx.fillStyle = colour; cx.beginPath(); cx.arc(s[0], s[1], r, 0, 7); cx.fill();
    cx.strokeStyle = colour; cx.lineWidth = 2; cx.beginPath(); cx.moveTo(s[0], s[1]); cx.lineTo(e[0], e[1]); cx.stroke();
    if (scale > 2.5 && name !== 'cow') {
      cx.fillStyle = '#eee'; cx.font = '10px monospace';
      cx.fillText(name, s[0] + r + 3, s[1] + 3);
    }
  };
  mine.forEach((p, k) => mark(p, k >= before));
  if (pin) {
    const ps = toScreen(pin.x, pin.z);
    if (previewView === 'top') {
      const a = toScreen(pin.x - previewSpan, pin.z + previewSpan), b = toScreen(pin.x + previewSpan, pin.z - previewSpan);
      cx.save(); cx.strokeStyle = 'rgba(60,240,255,0.45)'; cx.lineWidth = 1; cx.setLineDash([4, 4]);
      cx.strokeRect(a[0], a[1], b[0] - a[0], b[1] - a[1]); cx.restore();
    }
    cx.save(); cx.strokeStyle = '#3cf0ff'; cx.lineWidth = 2;
    cx.beginPath(); cx.arc(ps[0], ps[1], 7, 0, 7); cx.stroke();
    cx.beginPath(); cx.moveTo(ps[0] - 12, ps[1]); cx.lineTo(ps[0] + 12, ps[1]);
    cx.moveTo(ps[0], ps[1] - 12); cx.lineTo(ps[0], ps[1] + 12); cx.stroke(); cx.restore();
  }
  if (press && press.aiming) { const s = toScreen(press.x, press.z); cx.strokeStyle = '#ff7a5c'; cx.beginPath(); cx.moveTo(s[0], s[1]); cx.lineTo(press.mx, press.my); cx.stroke(); }
}
let press = null;
cv.addEventListener('contextmenu', e => e.preventDefault());
cv.addEventListener('mousedown', e => {
  if (e.button === 2) {
    // A right click: the object under the mouse (within 10 pixels) deleted.
    let best = -1, d = 100;
    mine.forEach((p, k) => { const [x, z] = where(p), s = toScreen(x, z), e2 = (s[0] - e.offsetX) ** 2 + (s[1] - e.offsetY) ** 2; if (e2 < d) { d = e2; best = k; } });
    if (best >= 0) { mine.splice(best, 1); if (best < before) before--; text(); save(); draw(); }
    return;
  }
  if (e.button !== 0) return;
  const [x, z] = toWorld(e.offsetX, e.offsetY);
  press = { sx: e.offsetX, sy: e.offsetY, x, z, aiming: e.shiftKey, pinning: e.altKey || pinMode, moved: false, mx: e.offsetX, my: e.offsetY };
});
cv.addEventListener('mousemove', e => {
  const [x, z] = toWorld(e.offsetX, e.offsetY), i = nearest(x, z);
  const p = placement(x, z, 0);
  info.textContent = 'x ' + x.toFixed(1) + '  z ' + z.toFixed(1) + '\nnode ' + i + '  across ' + p[1] + '  along ' + p[2] + '  up ' + p[3]
    + (lastGround === null ? '\nNO GROUND HERE: the track has no polygons -- it would stand in the air at the road\'s height' : '');
  if (!press) return;
  if (!press.moved && Math.hypot(e.offsetX - press.sx, e.offsetY - press.sy) > 4) press.moved = true;
  if (press.moved && !press.aiming) { ox -= (e.offsetX - press.mx) / scale; oy += (e.offsetY - press.my) / scale; }
  press.mx = e.offsetX; press.my = e.offsetY;
  draw();
});
cv.addEventListener('mouseup', e => {
  if (!press) return;
  if (!press.moved && press.pinning) {
    dropPin(press.x, press.z);
    press = null; return;
  }
  if (!press.moved || press.aiming) {
    const n = node(nearest(press.x, press.z));
    let yaw = Math.random() * 360;
    if (press.moved) {
      const [x, z] = toWorld(e.offsetX, e.offsetY), dx = x - press.x, dz = z - press.z;
      yaw = Math.atan2(dx * n.ox + dz * n.oz, dx * n.rx + dz * n.rz) * 180 / Math.PI;
      if (yaw < 0) yaw += 360;
    }
    const placedNow = placement(press.x, press.z, yaw);
    if (lastGround === null && !confirm('No ground here (the track has no polygons this far out): place it anyway, at the road\'s height?'))
      { press = null; draw(); return; }
    mine.push(placedNow);
    text();
    save();
  }
  press = null; draw();
});
cv.addEventListener('wheel', e => {
  e.preventDefault();
  const [x, z] = toWorld(e.offsetX, e.offsetY), k = Math.exp(-e.deltaY * 0.0015);
  scale *= k; ox = x - (e.offsetX - W / 2) / scale; oy = z + (e.offsetY - H / 2) / scale; draw();
}, { passive: false });
document.getElementById('clear').onclick = () => {
  if (!mine.length || !confirm('Delete all ' + mine.length + ' objects on this track?')) return;
  mine.length = 0; before = 0; text(); save(); draw();
};
document.getElementById('undo').onclick = () => { if (mine.length > before) { mine.pop(); text(); save(); } draw(); };
document.getElementById('copy').onclick = () => { lines.select(); navigator.clipboard && navigator.clipboard.writeText(lines.value); };
addEventListener('resize', size);
size();
text();
</script>
</body></html>
"""


def save(track, lines):
    """The track's lines of placements.txt replaced by `lines` (where its first one
    stood, or at the end), the rest kept; copied beside the built game."""
    for line in lines:
        if not LINE.match(line) or line.split()[0] != str(track):
            raise ValueError("not a placement of track %d: %r" % (track, line))
    old = PLACEMENTS.read_text().splitlines() if PLACEMENTS.exists() else []
    out, done = [], False
    for line in old:
        w = line.split("#")[0].split()
        if len(w) >= 8 and w[0] == str(track):
            if not done:
                out += lines
                done = True
            continue
        out.append(line)
    if not done:
        out += lines
    PLACEMENTS.write_text("\n".join(out) + "\n")
    if BUILT.parent.exists():
        shutil.copyfile(PLACEMENTS, BUILT)


def serve(page, track, open_it, scene=None):
    class Handler(http.server.BaseHTTPRequestHandler):
        def reply(self, code, kind, body):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.startswith("/preview?"):
                if scene is None:
                    return self.reply(503, "text/plain", b"preview unavailable (install numpy and pillow)")
                try:
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    x = float(q.get("x", ["0"])[0])
                    z = float(q.get("z", ["0"])[0])
                    y = float(q.get("y", ["0"])[0])
                    node_idx = int(q.get("node", ["0"])[0])
                    view = q.get("view", ["top"])[0]
                    span = max(10.0, min(80.0, float(q.get("span", ["30"])[0])))
                    peel = q.get("peel", ["1"])[0] != "0"
                    orbit = float(q.get("orbit", ["0"])[0])
                    cur_placed = placed(track)
                    if view == "3d":
                        png = scene.render_3d(x, z, y, node_idx, orbit_deg=orbit, placed_list=cur_placed)
                    else:
                        png = scene.render_top(x, z, y, node_idx, span=span, peel_ceiling=peel, placed_list=cur_placed)
                    return self.reply(200, "image/png", png)
                except Exception as e:
                    return self.reply(500, "text/plain", str(e).encode())
            self.reply(200, "text/html; charset=utf-8", page.encode())

        def do_POST(self):
            if self.path != "/save":
                return self.reply(404, "text/plain", b"no")
            try:
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                save(track, [str(l) for l in data["lines"]])
                print("saved %d placements of track %d to %s" % (len(data["lines"]), track, PLACEMENTS))
                self.reply(200, "application/json", json.dumps({"ok": True, "count": len(data["lines"])}).encode())
            except Exception as e:   # a bad line: nothing written
                self.reply(200, "application/json", json.dumps({"ok": False, "error": str(e)}).encode())

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    print("serving %s -- every change saved to %s; Ctrl+C to stop" % (url, PLACEMENTS))
    if open_it:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--track", type=int, default=0, help="the game's track number (0 Hometown)")
    parser.add_argument("--name", default="cow", help="the object's name in objects.txt")
    parser.add_argument("--out", help="the page (default: Claude outputs/place_trkNNN.html)")
    parser.add_argument("--no-open", action="store_true", help="serve the page, do not open it")
    parser.add_argument("--no-serve", action="store_true", help="only write the page (its changes not saved)")
    args = parser.parse_args()
    folder = TRACKS / ("trk%03d" % args.track)
    frd = folder / ("tr%02x.frd" % args.track)
    if not frd.exists():
        sys.exit("%s: no track" % frd)
    catalog = object_catalog()
    if all(o["name"] != args.name for o in catalog):
        catalog.append({"name": args.name, "desc": ""})
    options = "".join(
        '<option value="%s"%s>%s</option>' % (html.escape(o["name"]), " selected" if o["name"] == args.name else "",
                                              html.escape(o["name"]))
        for o in catalog
    )
    node_list = nodes(folder, args.track)
    poly_list = polygons(frd)
    page = PAGE
    for key, value in (("__TRK__", "%03d" % args.track), ("__TRACK__", str(args.track)), ("__NAME__", args.name),
                       ("__OPTIONS__", options),
                       ("__OBJECTS__", json.dumps(catalog, separators=(",", ":"))),
                       ("__NODES__", json.dumps(node_list, separators=(",", ":"))),
                       ("__POLYS__", json.dumps(poly_list, separators=(",", ":"))),
                       ("__PLACED__", json.dumps(placed(args.track), separators=(",", ":"))),
                       ("__CARDS__", json.dumps(billboards(frd, folder, args.track), separators=(",", ":")))):
        page = page.replace(key, value)
    out = Path(args.out) if args.out else ROOT / "Claude outputs" / ("place_trk%03d.html" % args.track)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    print("written %s (%d nodes, %d polygons)" % (out, len(node_list), len(poly_list)))
    if args.no_serve:
        if not args.no_open:
            webbrowser.open(out.resolve().as_uri())
        return
    scene = None
    if HAVE_PREVIEW:
        print("loading FRD/QFS preview scene...")
        scene = PreviewScene(frd, folder, args.track, node_list)
        print("loaded %d blocks, %d textures" % (len(scene.blocks), len(scene.textures)))
    else:
        print("preview disabled: numpy/Pillow not installed")
    serve(page, args.track, not args.no_open, scene)


if __name__ == "__main__":
    main()
