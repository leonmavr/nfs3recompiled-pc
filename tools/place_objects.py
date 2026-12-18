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
import http.server
import json
import re
import shutil
import webbrowser
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_track                       # noqa: E402  (the FRD reader)

ROOT = Path(__file__).resolve().parent.parent
TRACKS = ROOT / "gamedata" / "tracks"
PLACEMENTS = ROOT / "assets" / "objects" / "placements.txt"
BUILT = ROOT / "build" / "assets" / "objects" / "placements.txt"   # beside the built game, when there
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
#bar input { width: 70px; background: #15171a; color: #eee; border: 1px solid #444; padding: 2px 4px; }
#bar button { background: #3b4250; color: #eee; border: 1px solid #555; padding: 3px 10px; cursor: pointer; }
#out { position: fixed; right: 0; top: 36px; bottom: 0; width: 420px; background: #15171ae8; padding: 8px; box-sizing: border-box; display: flex; flex-direction: column; gap: 6px; }
#lines { flex: 1; width: 100%; background: #0e0f11; color: #cfe; font: 12px monospace; border: 1px solid #333; }
#info { font: 12px monospace; color: #9ab; white-space: pre; }
canvas { position: fixed; top: 36px; left: 0; }
</style></head><body>
<div id="bar"><b>trk__TRK__</b> &nbsp; name <input id="name" value="__NAME__"> scale <input id="scale" value="1.0">
<label><input type="checkbox" id="ground" checked> stand on the ground</label>
<button id="undo">Undo</button><button id="clear">Clear all</button><button id="copy">Copy</button>
<span style="color:#889">drag: move &middot; wheel: zoom &middot; click: place &middot; Shift + drag: place, pointing its nose &middot; right click: delete</span></div>
<canvas id="c"></canvas>
<div id="out"><div id="info">-</div><div id="saved" style="font: 12px monospace; color: #8c8">-</div><textarea id="lines" spellcheck="false"></textarea></div>
<script>
const TRACK = __TRACK__, NODES = __NODES__, POLYS = __POLYS__, PLACED = __PLACED__, CARDS = __CARDS__;
const cv = document.getElementById('c'), cx = cv.getContext('2d');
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
          +(parseFloat(document.getElementById('scale').value) || 1).toFixed(2), document.getElementById('name').value || 'cow'];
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
  const mark = (p, colour) => {
    const [x, z, , yaw] = where(p), n = node(p[0]);
    const nose = [n.rx * Math.cos(yaw) + n.ox * Math.sin(yaw), n.rz * Math.cos(yaw) + n.oz * Math.sin(yaw)];
    const s = toScreen(x, z), e = toScreen(x + nose[0] * 2.5, z + nose[1] * 2.5);
    const r = Math.max(3, 1.2 * scale);
    cx.fillStyle = colour; cx.beginPath(); cx.arc(s[0], s[1], r, 0, 7); cx.fill();
    cx.strokeStyle = colour; cx.lineWidth = 2; cx.beginPath(); cx.moveTo(s[0], s[1]); cx.lineTo(e[0], e[1]); cx.stroke();
  };
  mine.forEach((p, k) => mark(p, k < before ? '#7aa7ff' : '#ff7a5c'));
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
  press = { sx: e.offsetX, sy: e.offsetY, x, z, aiming: e.shiftKey, moved: false, mx: e.offsetX, my: e.offsetY };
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


def serve(page, track, open_it):
    class Handler(http.server.BaseHTTPRequestHandler):
        def reply(self, code, kind, body):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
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
    page = PAGE
    for key, value in (("__TRK__", "%03d" % args.track), ("__TRACK__", str(args.track)), ("__NAME__", args.name),
                       ("__NODES__", json.dumps(nodes(folder, args.track), separators=(",", ":"))),
                       ("__POLYS__", json.dumps(polygons(frd), separators=(",", ":"))),
                       ("__PLACED__", json.dumps(placed(args.track), separators=(",", ":"))),
                       ("__CARDS__", json.dumps(billboards(frd, folder, args.track), separators=(",", ":")))):
        page = page.replace(key, value)
    out = Path(args.out) if args.out else ROOT / "Claude outputs" / ("place_trk%03d.html" % args.track)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    print("written %s (%d nodes, %d polygons)" % (out, len(nodes(folder, args.track)), len(polygons(frd))))
    if args.no_serve:
        if not args.no_open:
            webbrowser.open(out.resolve().as_uri())
        return
    serve(page, args.track, not args.no_open)


if __name__ == "__main__":
    main()
