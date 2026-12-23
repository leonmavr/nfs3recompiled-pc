#!/usr/bin/env python3
"""Live 3D WebGL Track Studio & Editor for NFS III: Hot Pursuit (v4 — Brush Studio).

    python3 tools/edit_track.py tools/tracks/alpine_circuit.json --slot trk012
    python3 tools/edit_track.py my_track.json --slot trk013 --no-open --port 8765

What it gives you:
  - Interactive 3D & 2D Brushes with live contoured outlines & live previews BEFORE clicking:
      * Paint Brush (2): hover Road/Verge/Wall/Outer Cliff in 3D or 2D for live texture/theme/
        style/marker preview + glowing outline; Left-drag to paint, Right-drag 3D to orbit.
      * Sculpt Brush (3): Raise, Lower, Smooth, Flatten, Tilt L/R, Widen, Narrow, Jump Stamp,
        and Reset brushes with smooth bell-curve falloff, live 3D ghost ribbon preview, vertical
        delta struts, and dashed Elevation/Banking strip preview.
      * Object Brush (4): live textured 3D ghost preview of the selected prop + ground footprint
        ring & yaw arrow; Q/E rotate yaw, [/] scale, Left-click in 3D or 2D to stamp!
  - Split-screen workspace: interactive 2D map + real-time 60 fps WebGL 1.0 textured 3D viewport
    (switchable Split / 3D Focus / 2D Focus) + live Elevation & Road-Tilt sculpting strip.
  - One-click Save & Build Track directly into gamedata/tracks/trkNNN (with compiled FRD preview).
"""

import argparse
import http.server
import io
import json
import math
import struct
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_track  # noqa: E402
import place_objects  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TRACKS_SPEC_DIR = ROOT / "tools" / "tracks"

STARTER_PRESETS = {
    "oval": {
        "name": "Speed Oval", "blocks": 48, "base": 0, "horizon": 0, "atmosphere": "clear_alpine",
        "collision_markers": True, "materials": {}, "paint": [], "sculpt": [], "jumps": [],
        "auto_objects": {"trees": True, "tree_step": 14, "tree_offset": 4.5,
                         "corner_signs": True, "sign_step": 8, "sign_curvature": 0.011,
                         "lamps": True, "lamp_step": 10, "lamp_slices": [356, 416]},
        "objects": [{"type": "arch", "slice": 0, "across": 0.0, "scale": 1.0}],
        "control_points": [
            {"x": 0, "z": 0, "y": 0, "bank_deg": 0, "road_half": 10.0, "verge_left": 4.0, "verge_right": 4.0, "wall_height": 2.4, "theme": "alpine", "style": "canyon"},
            {"x": 0, "z": 240, "y": 0, "bank_deg": 0, "road_half": 10.0, "verge_left": 4.0, "verge_right": 4.0, "wall_height": 2.4, "theme": "alpine", "style": "canyon"},
            {"x": 120, "z": 360, "y": 2, "bank_deg": 10, "road_half": 10.0, "verge_left": 3.0, "verge_right": 3.0, "wall_height": 2.6, "marker": True, "theme": "alpine", "style": "canyon"},
            {"x": 240, "z": 240, "y": 0, "bank_deg": 0, "road_half": 10.0, "verge_left": 4.0, "verge_right": 4.0, "wall_height": 2.4, "theme": "alpine", "style": "canyon"},
            {"x": 240, "z": 0, "y": 0, "bank_deg": 0, "road_half": 10.0, "verge_left": 4.0, "verge_right": 4.0, "wall_height": 2.4, "theme": "alpine", "style": "canyon"},
            {"x": 120, "z": -120, "y": 2, "bank_deg": 10, "road_half": 10.0, "verge_left": 3.0, "verge_right": 3.0, "wall_height": 2.6, "marker": True, "theme": "alpine", "style": "canyon"},
        ],
    },
    "hill_run": {
        "name": "Ridge Jump Run", "blocks": 60, "base": 7, "horizon": 7, "atmosphere": "snowy_peaks",
        "collision_markers": True, "materials": {}, "paint": [], "sculpt": [],
        "jumps": [{"slice": 16, "length": 18, "height": 4.8, "launch_ratio": 0.65, "marker": True}],
        "auto_objects": {"trees": True, "tree_step": 14, "tree_offset": 4.5,
                         "corner_signs": True, "sign_step": 8, "sign_curvature": 0.011,
                         "lamps": True, "lamp_step": 10, "lamp_slices": [454, 512]},
        "objects": [
            {"type": "arch", "slice": 0, "across": 0.0, "scale": 1.0},
            {"type": "haystack", "slice": 10, "across": -11.5, "scale": 1.0},
            {"type": "cow", "slice": 12, "across": 11.5, "yaw": 120.0, "scale": 1.0},
        ],
        "control_points": [
            {"x": 0, "z": 0, "y": 0, "bank_deg": 0, "road_half": 9.5, "verge_left": 4.5, "verge_right": 4.5, "wall_height": 2.4, "theme": "alpine", "style": "canyon"},
            {"x": 0, "z": 260, "y": 4, "bank_deg": 0, "road_half": 9.5, "verge_left": 4.0, "verge_right": 4.0, "wall_height": 2.4, "theme": "alpine", "style": "canyon"},
            {"x": 110, "z": 450, "y": 24, "bank_deg": 6, "road_half": 9.0, "verge_left": 3.0, "verge_right": 3.0, "wall_height": 1.2, "marker": True, "theme": "snow", "style": "vista"},
            {"x": 310, "z": 480, "y": 34, "bank_deg": 4, "road_half": 9.0, "verge_left": 3.0, "verge_right": 3.0, "wall_height": 1.2, "theme": "snow", "style": "vista"},
            {"x": 450, "z": 310, "y": 18, "bank_deg": 8, "road_half": 9.0, "verge_left": 3.0, "verge_right": 3.0, "wall_height": 2.6, "marker": True, "theme": "dirt", "style": "canyon"},
            {"x": 390, "z": 40, "y": 6, "bank_deg": 4, "road_half": 9.2, "verge_left": 3.5, "verge_right": 3.5, "wall_height": 2.5, "theme": "dirt", "style": "canyon"},
            {"x": 210, "z": -140, "y": 1, "bank_deg": 7, "road_half": 9.5, "verge_left": 3.5, "verge_right": 3.5, "wall_height": 2.5, "marker": True, "theme": "city", "style": "canyon"},
            {"x": 40, "z": -120, "y": 0, "bank_deg": 0, "road_half": 9.5, "verge_left": 4.5, "verge_right": 4.5, "wall_height": 2.4, "theme": "alpine", "style": "canyon"},
        ],
    },
}


def scan_assets() -> dict:
    textures = []
    for folder in (build_track.ASSETS_TEX_DIR, build_track.IMPORT_TEX_DIR):
        if folder.is_dir():
            for p in sorted(folder.iterdir()):
                if p.suffix.lower() in (".png", ".jpg", ".jpeg"):
                    textures.append(str(p.relative_to(ROOT)))
    for extra in (ROOT / "assets" / "objects", ROOT / "assets" / "trees"):
        if extra.is_dir():
            for p in sorted(extra.iterdir()):
                if p.suffix.lower() == ".png":
                    textures.append(str(p.relative_to(ROOT)))

    models = []
    for folder in (ROOT / "assets" / "objects", ROOT / "assets" / "trees"):
        if folder.is_dir():
            for p in sorted(folder.iterdir()):
                if p.suffix.lower() in (".mesh", ".obj"):
                    models.append(str(p.relative_to(ROOT)))

    atmo_colors = {}
    for k, v in build_track.ATMOSPHERE_PRESETS.items():
        atmo_colors[k] = {
            "skyTop": list(v["sky_top"]),
            "skyBot": list(v["sky_sun"]),
            "fog": list(v["fog_rgb"]),
            "fogDens": float(v["fog_density"]),
        }

    return {
        "textures": textures,
        "models": models,
        "skyboxes": [{"id": i, "name": n} for i, n in enumerate(build_track.SKYBOX_NAMES)],
        "atmospheres": list(build_track.ATMOSPHERE_PRESETS.keys()),
        "atmoColors": atmo_colors,
        "themes": list(build_track.THEMES.keys()),
        "themeMap": build_track.THEMES,
        "styles": list(build_track.CROSS_STYLES),
        "themeColors": {k: f"rgb({v['preview_road'][0]},{v['preview_road'][1]},{v['preview_road'][2]})"
                        for k, v in build_track.THEMES.items()},
        "objectTypes": [
            "fachwerk_a", "fachwerk_b", "fachwerk_inn",
            "german_mod_1", "german_mod_2", "german_mod_3", "german_mod_4",
            "oak_tall", "oak_spread", "birch", "beech", "spruce", "forest_strip", "tree",
            "lamp", "lamp_block", "grandstand", "tunnel_section", "arch",
            "sign", "barrier", "crate", "pillar", "building", "billboard",
            "zeppelin", "haystack", "cow", "corn", "mesh", "obj",
        ],
        "materialSlots": ["asphalt", "grass", "rock", "wall", "wood", "concrete",
                          "snow", "dirt", "desert_rock", "tree", "sign"],
    }


def list_specs_and_slots() -> dict:
    specs = []
    if TRACKS_SPEC_DIR.is_dir():
        for p in sorted(TRACKS_SPEC_DIR.glob("*.json")):
            specs.append(str(p.relative_to(ROOT)))
    return {"specs": specs, "slots": [f"trk{i:03d}" for i in range(9, 25)]}


_MESH_BIN_CACHE: dict[str, bytes] = {}


def load_mesh_bin(rel_path: str) -> bytes | None:
    """Parse an nfs3-model 1 .mesh strictly inside assets/ into packed little-endian float32
    triangle vertices (8 floats = 32 bytes/vert: x, y, z, u, v, nx, ny, nz)."""
    target = (ROOT / rel_path).resolve()
    allowed = (ROOT / "assets").resolve()
    if not target.is_relative_to(allowed) or not target.is_file() or target.suffix.lower() != ".mesh":
        return None
    key = str(target)
    if key in _MESH_BIN_CACHE:
        return _MESH_BIN_CACHE[key]
    raw_v, raw_t = [], []
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines or lines[0].split()[:2] != ["nfs3-model", "1"]:
        return None
    for line in lines[1:]:
        w = line.split()
        if not w:
            continue
        if w[0] == "v" and len(w) >= 6:
            raw_v.append((float(w[1]), float(w[2]), float(w[3]), float(w[4]), float(w[5])))
        elif w[0] == "t" and len(w) >= 5:
            raw_t.append((int(w[1]), int(w[2]), int(w[3]), int(w[4])))
    lod0 = [t for t in raw_t if t[3] == 0]
    tris = lod0 if lod0 else raw_t
    out = bytearray(len(tris) * 3 * 32)
    off = 0
    nv = len(raw_v)
    for a, b, c, _ in tris:
        if a >= nv or b >= nv or c >= nv:
            continue
        va, vb, vc = raw_v[a], raw_v[b], raw_v[c]
        e1x, e1y, e1z = vb[0] - va[0], vb[1] - va[1], vb[2] - va[2]
        e2x, e2y, e2z = vc[0] - va[0], vc[1] - va[1], vc[2] - va[2]
        nx = e1y * e2z - e1z * e2y
        ny = e1z * e2x - e1x * e2z
        nz = e1x * e2y - e1y * e2x
        nl = math.sqrt(nx * nx + ny * ny + nz * nz)
        if nl > 1e-6:
            inv = 1.0 / nl
            nx, ny, nz = nx * inv, ny * inv, nz * inv
        else:
            nx, ny, nz = 0.0, 1.0, 0.0
        for vv in (va, vb, vc):
            struct.pack_into("<8f", out, off, vv[0], vv[1], vv[2], vv[3], vv[4], nx, ny, nz)
            off += 32
    data = bytes(out[:off])
    _MESH_BIN_CACHE[key] = data
    return data


def load_asset_image(rel_path: str, size: int = 64) -> bytes | None:
    """Serve PNG thumbnail (64) or square power-of-two WebGL texture (up to 1024) strictly from assets/ or import/."""
    target = (ROOT / rel_path).resolve()
    allowed = ((ROOT / "assets").resolve(), (ROOT / "import").resolve())
    if not any(target.is_relative_to(base) for base in allowed) or not target.is_file():
        return None
    size = max(32, min(1024, int(size)))
    img = Image.open(target).convert("RGBA")
    if size >= 128:
        # Exact square power-of-two for WebGL 1.0 gl.REPEAT + mipmaps (skip resize when already exact).
        if img.size != (size, size):
            img = img.resize((size, size), Image.Resampling.LANCZOS)
    else:
        img.thumbnail((size, size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


HTML_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>NFS3 Live 3D Track Studio</title>
<style>
  :root {
    --bg: #0f141b; --panel: #171f29; --panel2: #1f2a37; --border: #2c3a4b;
    --text: #e8eef5; --muted: #8fa2b8; --accent: #4aa8ff; --accent2: #f5b942; --danger: #f05d5d; --ok: #46c882;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; height: 100%; background: var(--bg); color: var(--text); font: 12px/1.35 system-ui, -apple-system, sans-serif; overflow: hidden; }
  #app { display: grid; grid-template-rows: 46px 1fr; grid-template-columns: 1fr 370px; height: 100vh; }
  header { grid-column: 1 / 3; display: flex; align-items: center; gap: 6px; padding: 0 10px; background: var(--panel); border-bottom: 1px solid var(--border); overflow-x: auto; }
  header h1 { font-size: 13px; margin: 0 4px 0 0; color: #fff; white-space: nowrap; }
  .grp { display: flex; gap: 2px; background: var(--bg); padding: 3px; border-radius: 6px; border: 1px solid var(--border); }
  button, select, input {
    background: var(--panel2); color: var(--text); border: 1px solid var(--border); border-radius: 5px;
    padding: 4px 7px; font: inherit; outline: none;
  }
  button { cursor: pointer; white-space: nowrap; }
  button:hover { border-color: var(--accent); }
  button.active { background: var(--accent); color: #08121d; border-color: var(--accent); font-weight: 600; }
  button.primary { background: var(--ok); color: #062113; border-color: var(--ok); font-weight: 600; }
  button.danger { border-color: #6f3333; color: #ff8e8e; }
  button.danger:hover { background: #4a1e1e; }
  .spacer { flex: 1; }
  #diagBadge { font-size: 11px; padding: 3px 6px; border-radius: 4px; background: var(--bg); border: 1px solid var(--border); color: var(--muted); white-space: nowrap; }
  #diagBadge.warn { color: #ffcc66; border-color: #886622; }
  #status { font-size: 11px; color: var(--muted); max-width: 210px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  #status.ok { color: var(--ok); }
  #status.err { color: var(--danger); }

  #left { display: grid; grid-template-rows: 1fr 170px; min-width: 0; min-height: 0; }
  #viewSplit { display: grid; grid-template-columns: 1fr 1.15fr; min-width: 0; min-height: 0; }
  #viewSplit.mode-3d { grid-template-columns: 0px 1fr; }
  #viewSplit.mode-2d { grid-template-columns: 1fr 0px; }
  #mapWrap { position: relative; overflow: hidden; background: #0d1218; border-right: 1px solid var(--border); }
  #glWrap { position: relative; overflow: hidden; background: #0c121b; }
  #elevWrap { position: relative; border-top: 1px solid var(--border); background: #10161e; }
  canvas { display: block; width: 100%; height: 100%; }
  .hud { position: absolute; left: 8px; top: 8px; font-size: 10.5px; color: var(--text); background: rgba(12,17,24,.78); padding: 3px 7px; border-radius: 5px; border: 1px solid rgba(255,255,255,.09); display: flex; align-items: center; gap: 6px; }
  .hud.pe { pointer-events: none; color: var(--muted); }
  .hud.bot { top: auto; bottom: 8px; left: 8px; right: 8px; justify-content: space-between; }

  aside { background: var(--panel); border-left: 1px solid var(--border); display: flex; flex-direction: column; min-height: 0; }
  .tabs { display: grid; grid-template-columns: repeat(4, 1fr); gap: 3px; padding: 6px; border-bottom: 1px solid var(--border); background: var(--bg); }
  .tabs button { padding: 6px 2px; font-size: 11.5px; font-weight: 600; }
  .tabBody { flex: 1; overflow-y: auto; padding: 10px 11px; display: none; }
  .tabBody.active { display: block; }
  .sec { font-size: 10.5px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); margin: 8px 0 5px; font-weight: 700; }
  .field { margin-bottom: 7px; }
  .field label { display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); margin-bottom: 2px; }
  .field label b { color: var(--text); font-weight: 600; }
  .field input[type="text"], .field input[type="number"], .field select { width: 100%; }
  .field input[type="range"] { width: 100%; padding: 0; accent-color: var(--accent); cursor: pointer; }
  .row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
  .row3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 5px; }
  .row5 { display: grid; grid-template-columns: repeat(5, 1fr); gap: 3px; margin-bottom: 6px; }
  .row5 button { padding: 4px 2px; font-size: 10px; }
  .check { display: flex; align-items: center; gap: 6px; margin: 4px 0; cursor: pointer; font-size: 11.5px; }
  .card { background: var(--panel2); border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; margin-bottom: 5px; }
  .card.sel { border-color: var(--accent); }
  .card-head { display: flex; align-items: center; justify-content: space-between; gap: 5px; font-size: 11.5px; font-weight: 600; cursor: pointer; }
  .hint { font-size: 10.5px; color: var(--muted); margin: 4px 0 6px; line-height: 1.35; }
  .sep { border: 0; border-top: 1px solid var(--border); margin: 9px 0; }

  .swatchGrid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px; margin-bottom: 7px; }
  .swatchGrid.c2 { grid-template-columns: repeat(2, 1fr); }
  .swatchGrid.c5 { grid-template-columns: repeat(5, 1fr); gap: 3px; }
  .swatch { display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 5px 4px; border-radius: 6px; background: var(--panel2); border: 1px solid var(--border); cursor: pointer; font-size: 11px; }
  .swatch.compact { padding: 5px 2px; font-size: 10px; }
  .swatch:hover, .swatch.active { border-color: var(--accent); background: #22354a; }
  .swatch .bar { width: 100%; height: 14px; border-radius: 3px; border: 1px solid rgba(255,255,255,.15); }
  .swatch.compact .bar { height: 8px; }
  .texGrid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px; max-height: 210px; overflow-y: auto; padding: 3px; background: var(--bg); border: 1px solid var(--border); border-radius: 6px; }
  .texCell { padding: 2px; border-radius: 4px; border: 2px solid transparent; cursor: pointer; background: var(--panel2); }
  .texCell.active { border-color: var(--accent); }
  .texCell img { display: block; width: 100%; aspect-ratio: 1/1; object-fit: cover; border-radius: 2px; }
  .texCell span { display: block; font-size: 9px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: center; margin-top: 2px; }
  .objGrid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 4px; margin-bottom: 7px; }
  .objCard { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 5px 3px; background: var(--panel2); border: 1px solid var(--border); border-radius: 5px; cursor: pointer; font-size: 10.5px; }
  .objCard.active { border-color: var(--accent); background: #22354a; }
  .objDot { width: 18px; height: 18px; border-radius: 4px; border: 1px solid rgba(255,255,255,.2); }
  .texRow { display: grid; grid-template-columns: 40px 1fr; gap: 7px; align-items: center; margin-bottom: 6px; }
  .thumb { width: 40px; height: 40px; border-radius: 4px; border: 1px solid var(--border); background: #0c1016; object-fit: cover; }
  #frdShot { width: 100%; aspect-ratio: 1/1; object-fit: contain; background: #0c1016; border: 1px solid var(--border); border-radius: 6px; margin-top: 6px; }
</style>
</head>
<body>
<div id="app">
  <header>
    <h1>NFS3 Track Studio</h1>
    <div class="grp" id="tools">
      <button data-tool="move" class="active" title="Drag CPs, objects &amp; jumps (1)">Move</button>
      <button data-tool="paint" title="Paint themes, styles &amp; PNG textures along road (2)">Paint</button>
      <button data-tool="sculpt" title="Sculpt hills &amp; road tilt (3)">Sculpt</button>
      <button data-tool="obj" title="Place objects on map (4)">+Obj</button>
      <button data-tool="addcp" title="Insert control point (5)">+CP</button>
    </div>
    <div class="grp" id="layouts">
      <button data-layout="split" class="active">Split</button>
      <button data-layout="3d">3D</button>
      <button data-layout="2d">2D</button>
    </div>
    <select id="overlaySel" title="2D map overlay">
      <option value="themes">Map: Themes</option>
      <option value="speeds">Map: AI Speeds</option>
      <option value="warnings">Map: Warnings</option>
    </select>
    <button id="btnFit" title="Fit 2D map">Fit</button>
    <button id="btnUndo" title="Undo (Ctrl+Z)">Undo</button>
    <button id="btnRedo" title="Redo (Ctrl+Y)">Redo</button>
    <span id="diagBadge">OK</span>
    <div class="spacer"></div>
    <span id="status">Ready</span>
    <button id="btnSave">Save</button>
    <button id="btnBuild" class="primary">Build</button>
  </header>

  <div id="left">
    <div id="viewSplit">
      <div id="mapWrap">
        <canvas id="map"></canvas>
        <div class="hud pe" id="mapHud">Move/Paint/Place &bull; Right-drag: pan &bull; Wheel: zoom &bull; Right-click obj/jump: del</div>
      </div>
      <div id="glWrap">
        <canvas id="glCanvas"></canvas>
        <div class="hud">
          <button id="btnCruise" style="padding:2px 7px;font-size:10.5px;">&#9654; Cruise</button>
          <span id="glSliceLbl">Slice 0</span>
          <label style="display:flex;align-items:center;gap:4px;cursor:pointer;"><input id="chkFollow" type="checkbox" checked> Follow</label>
        </div>
        <div class="hud bot">
          <span id="glHudHint" style="color:var(--muted);font-size:10px;">Move &bull; Drag: orbit &bull; Wheel: zoom &bull; W/S: drive</span>
          <input id="glSliceRange" type="range" min="0" max="543" value="0" style="width:150px;padding:0;accent-color:var(--accent);">
        </div>
      </div>
    </div>
    <div id="elevWrap">
      <canvas id="elev"></canvas>
      <div class="hud">
        <span>Elevation (blue), Tilt/Bank (gold), Jump Arc (orange)</span>
        <button id="btnElevMode" style="padding:2px 6px;font-size:10.5px;">Drag: Altitude</button>
      </div>
    </div>
  </div>

  <aside>
    <div class="tabs" id="tabs">
      <button data-tab="paint">Paint</button>
      <button data-tab="sculpt" class="active">Sculpt</button>
      <button data-tab="objects">Objects</button>
      <button data-tab="track">Track</button>
    </div>
    <div class="tabBody" id="tab-paint"></div>
    <div class="tabBody active" id="tab-sculpt"></div>
    <div class="tabBody" id="tab-objects"></div>
    <div class="tabBody" id="tab-track"></div>
  </aside>
</div>

<script>
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));

const OBJ_COLORS = {
  fachwerk_a:"#e0865c", fachwerk_b:"#9aa7b8", fachwerk_inn:"#c96a48",
  german_mod_1:"#b87a64", german_mod_2:"#8e9aa8", german_mod_3:"#a64d5c", german_mod_4:"#c46d4e",
  oak_tall:"#3b9e4b", oak_spread:"#52b858", birch:"#b8d97c", beech:"#4a9968", spruce:"#246b42", forest_strip:"#2f7d42",
  arch:"#f8f8f8", lamp:"#f2ec96", lamp_block:"#ffd86b", grandstand:"#54a8ff", tunnel_section:"#9aa4b2",
  tree:"#48c86a", sign:"#f5cc38", barrier:"#ff7d3b",
  crate:"#c9904c", pillar:"#72b2ff", building:"#9cb4ec", billboard:"#ff7fb4", zeppelin:"#7ad6ff",
  haystack:"#e6b83e", cow:"#eef2f8", corn:"#a2cf48", mesh:"#d886ff", obj:"#ff74b4",
};

const SCULPT_BRUSHES = [
  { id: "raise",   label: "Raise",   col: "#38f2b8" },
  { id: "lower",   label: "Lower",   col: "#ff7347" },
  { id: "smooth",  label: "Smooth",  col: "#f5c842" },
  { id: "flatten", label: "Flatten", col: "#ffd966" },
  { id: "tilt_l",  label: "Tilt L",  col: "#f2a93b" },
  { id: "tilt_r",  label: "Tilt R",  col: "#f2a93b" },
  { id: "widen",   label: "Widen",   col: "#4ad8ff" },
  { id: "narrow",  label: "Narrow",  col: "#ff8c66" },
  { id: "jump",    label: "Jump",    col: "#ffae2e" },
  { id: "reset",   label: "Reset",   col: "#c8d8ee" },
];

const SURF_LABELS = { road_tex: "Road", verge_tex: "Verge", wall_tex: "Wall", outer_tex: "Outer Cliff" };

let state = {
  spec: null, assets: null, tracksInfo: null, slot: "trk012", specPath: "",
  tool: "move", layout: "split", overlay: "themes", elevMode: "alt", showAutoObjs: true,
  selCp: 0, selObj: -1, selJump: -1,
  brushMode: "theme", brushTheme: "snow", brushStyle: "vista", brushMarker: true,
  brushTarget: "auto", brushTex: "assets/textures/wood_planks_diff_2k.jpg", brushSize: 16,
  sculptMode: "raise", sculptRadius: 18, sculptStrength: 1.0,
  jumpHeight: 4.5, jumpLength: 18, jumpRatio: 0.65,
  placeType: "fachwerk_a", placeFile: "", placeTex: "", placeScale: 1.0, placeYaw: 0,
  placeAlt: 0, placeAltMode: "rel",
  camSlice: 0, camYaw: 0, camPitch: 0.24, camDist: 20, cruise: false, followSel: true,
  undoStack: [], redoStack: [], cam2d: { x: 250, z: 160, scale: 0.7 },
  spline: [], speeds: [], cpSlices: [], crossCache: [], sliceBounds: [],
  diag: { selfHits: [], steep: [], tight: [] },
  hoverSlice: -1, hoverAcross: 0, hoverUp: 0, hoverSurface: "road_tex", hoverSource: "",
  gizmoMode: null, gizmoHover: null, gizmoData: null,
};

function sliceDelta(a, b, ns) {
  let d = ((b - a) % ns + ns) % ns;
  if (d > ns * 0.5) d -= ns;
  return d;
}
function surfaceFromAcross(sl, across) {
  const aa = Math.abs(across);
  if (aa <= sl.road_half) return "road_tex";
  const wall = across < 0 ? sl.lw : sl.rw;
  if (aa <= wall) return "verge_tex";
  if (aa <= wall + 2.5) return "wall_tex";
  return "outer_tex";
}
function dot3(a, b) { return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]; }
function sub3(a, b) { return [a[0]-b[0], a[1]-b[1], a[2]-b[2]]; }
function add3(a, b) { return [a[0]+b[0], a[1]+b[1], a[2]+b[2]]; }
function scale3(a, k) { return [a[0]*k, a[1]*k, a[2]*k]; }

function sculptMap() {
  const m = new Map();
  for (const sc of (state.spec?.sculpt || [])) {
    const idx = Math.round(Number(sc.s || 0));
    m.set(idx, {
      s: idx,
      dy: Number(sc.dy || 0),
      dbank: Number(sc.dbank || 0),
      droad: Number(sc.droad || 0),
      dwall: Number(sc.dwall || 0),
    });
  }
  return m;
}
function saveSculptMap(m) {
  const out = [];
  const keys = Array.from(m.keys()).sort((a, b) => a - b);
  for (const k of keys) {
    const v = m.get(k);
    const rec = { s: k };
    let any = false;
    for (const f of ["dy", "dbank", "droad", "dwall"]) {
      const val = Math.round((v[f] || 0) * 100) / 100;
      if (Math.abs(val) >= 0.02) { rec[f] = val; any = true; }
    }
    if (any) out.push(rec);
  }
  state.spec.sculpt = out;
}

function objWorldY(o, s) {
  const acr = Number(o.across || 0), upOff = Number(o.up || 0);
  let y = s.y + acr * s.right[1] + upOff * s.normal[1];
  if (o.altitude !== undefined && o.altitude !== null) {
    const alt = Number(o.altitude || 0);
    y = o.alt_mode === "abs" ? alt : y + alt;
  }
  return y;
}
function formatAltBadge(o) {
  if (o.altitude === undefined || o.altitude === null) return "";
  const a = Math.round(Number(o.altitude) * 10) / 10;
  if (o.alt_mode === "abs") return `Y=${a}m`;
  if (Math.abs(a) < 0.05) return "";
  return `${a >= 0 ? "+" : ""}${a}m`;
}
function buildPlaceObjectSpec(slice, across, upOverride = null) {
  const ns = state.spline.length;
  const sIdx = ((Math.round(slice) % ns) + ns) % ns;
  const s = state.spline[sIdx];
  const isCentered = state.placeType === "arch" || state.placeType === "tunnel_section" || state.placeType === "lamp_block";
  const acr = isCentered ? 0 : Math.round(across * 10) / 10;
  const up = isCentered ? 0 : (upOverride !== null ? Math.round(upOverride * 10) / 10 : autoUpForAcross(s, acr));
  const entry = {
    type: state.placeType,
    slice: sIdx,
    across: acr,
    up,
    yaw: Math.round(((state.placeYaw % 360) + 360) % 360),
    scale: Math.round(state.placeScale * 100) / 100,
  };
  if (state.placeType === "lamp_block") {
    entry.span_slices = 8;
    entry.lamp_step = 4;
    entry.kind = 0;
  } else if (state.placeType === "tunnel_section") {
    entry.span_slices = 8;
    entry.kind = 0;
  } else if (state.placeType === "grandstand") {
    entry.side = acr < 0 ? "left" : "right";
    entry.length = 64.0;
    entry.tiers = 6;
    entry.kind = 0;
  } else if (state.placeType === "arch" || state.placeType === "forest_strip" || state.placeType.startsWith("fachwerk_") || state.placeType.startsWith("german_mod_")) {
    entry.kind = 0;
  }
  if (state.placeAltMode === "abs" || Math.abs(state.placeAlt) >= 0.05) {
    entry.altitude = Math.round(state.placeAlt * 10) / 10;
    if (state.placeAltMode === "abs") entry.alt_mode = "abs";
  }
  if ((state.placeType === "mesh" || state.placeType === "obj") && state.placeFile) {
    entry.file = state.placeFile;
    if (state.placeTex) entry.texture = state.placeTex;
  }
  return entry;
}

function updateHudHints() {
  const glHint = $("#glHudHint");
  const mapHint = $("#mapHud");
  if (!glHint || !mapHint) return;
  if (state.tool === "paint") {
    const tgt = state.brushTarget === "auto" ? `Auto (${SURF_LABELS[state.hoverSurface] || "Road"})` : (SURF_LABELS[state.brushTarget] || "Road");
    const desc = state.brushMode === "theme" ? `Theme:${state.brushTheme}`
      : state.brushMode === "style" ? `Style:${state.brushStyle}`
      : state.brushMode === "marker" ? `Marker:${state.brushMarker ? "ON" : "OFF"}`
      : `Tex [${tgt}]`;
    glHint.textContent = `Paint ${desc} (w=${state.brushSize}) • Left-drag: paint • Right-drag: orbit • [/]: size • W/S: drive`;
    mapHint.textContent = `Paint ${desc} (w=${state.brushSize}) • Drag: paint • Right-drag: pan • [/]: size`;
  } else if (state.tool === "sculpt") {
    const sb = SCULPT_BRUSHES.find(b => b.id === state.sculptMode) || SCULPT_BRUSHES[0];
    if (state.sculptMode === "jump") {
      glHint.textContent = `Sculpt: Jump (+${state.jumpHeight}m, len=${state.jumpLength}) • Left-click: stamp • Right-drag: orbit`;
      mapHint.textContent = `Sculpt: Jump (+${state.jumpHeight}m, len=${state.jumpLength}) • Click road to stamp jump`;
    } else {
      glHint.textContent = `Sculpt: ${sb.label} (r=${state.sculptRadius}, str=${state.sculptStrength.toFixed(1)}) • Left-hold/drag: sculpt • Right-drag: orbit • [/]: radius`;
      mapHint.textContent = `Sculpt: ${sb.label} (r=${state.sculptRadius}) • Hold/drag to sculpt • [/]: radius`;
    }
  } else if (state.tool === "obj") {
    const altLbl = state.placeAltMode === "abs" ? `Y=${state.placeAlt}m` : (Math.abs(state.placeAlt) >= 0.05 ? `${state.placeAlt>=0?"+":""}${state.placeAlt}m` : "ground");
    glHint.textContent = `+Obj: ${state.placeType} (alt=${altLbl}, yaw=${Math.round(state.placeYaw)}°, scale=${state.placeScale.toFixed(1)}) • Click: stamp • R/F: alt • Q/E: yaw • [/]: scale • Right-drag: orbit • Esc: Move/Deselect`;
    mapHint.textContent = `+Obj: ${state.placeType} (alt=${altLbl}, yaw=${Math.round(state.placeYaw)}°) • Click: stamp • R/F: alt • Q/E: yaw • [/]: scale • Esc: Move/Deselect`;
  } else if (state.gizmoMode === "pan") {
    glHint.textContent = `Panning object • Move mouse to pan • Click to place • Esc: stop panning`;
    mapHint.textContent = `Panning object • Move mouse to pan • Click to place • Esc: stop panning`;
  } else if (state.gizmoMode === "rotate") {
    const o = state.spec?.objects?.[state.selObj];
    const yLbl = o ? `${Math.round(Number(o.yaw || 0))}°` : "";
    glHint.textContent = `Rotating object (${yLbl}) • Move mouse around ring (Shift: 15°) • Click to finish • Esc: stop rotating`;
    mapHint.textContent = `Rotating object (${yLbl}) • Move mouse around ring (Shift: 15°) • Click to finish • Esc: stop rotating`;
  } else if (state.tool === "addcp") {
    glHint.textContent = `+CP • Left-click track: insert control point • Right-drag: orbit • W/S: drive`;
    mapHint.textContent = `+CP • Click track to insert control point • Right-drag: pan`;
  } else if (state.selObj >= 0) {
    glHint.textContent = `Object selected • Click 4-way arrow: pan • Drag/click ring: rotate • Esc: deselect • Drag bg: orbit`;
    mapHint.textContent = `Object selected • Click 4-way arrow: pan • Drag/click ring: rotate • Esc: deselect`;
  } else {
    glHint.textContent = `Move • Click obj: select • Drag: orbit • Wheel: zoom • W/S: drive • A/D: yaw`;
    mapHint.textContent = `Move CPs/obj/jumps • Right-drag: pan • Wheel: zoom • Right-click obj/jump: del`;
  }
}

function setStatus(msg, cls = "") { const el = $("#status"); el.textContent = msg; el.className = cls; }
function pushUndo() { state.undoStack.push(JSON.stringify(state.spec)); if (state.undoStack.length > 50) state.undoStack.shift(); state.redoStack = []; }
function undo() {
  if (!state.undoStack.length) return;
  state.redoStack.push(JSON.stringify(state.spec));
  state.spec = JSON.parse(state.undoStack.pop());
  recomputeSpline(); rebuild3D(); renderAll(); setStatus("Undo");
}
function redo() {
  if (!state.redoStack.length) return;
  state.undoStack.push(JSON.stringify(state.spec));
  state.spec = JSON.parse(state.redoStack.pop());
  recomputeSpline(); rebuild3D(); renderAll(); setStatus("Redo");
}

function catmull(p0, p1, p2, p3, t) {
  const t2 = t * t, t3 = t2 * t;
  return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3);
}
const HOUSE_FOOTPRINTS = {
  fachwerk_a:   [16.02, 11.29],
  fachwerk_b:   [17.26, 11.58],
  fachwerk_inn: [18.55, 9.60],
  german_mod_1: [18.47, 12.28],
  german_mod_2: [14.40, 13.82],
  german_mod_3: [14.81, 10.75],
  german_mod_4: [14.03, 12.90],
  building:     [8.50,  6.50],
};
function isHillMode(sl = state.spline) {
  return sl.some(s => s.theme === "raceway");
}
function skirtHeightDelta(style, wh) {
  if (style === "vista") return -8.0;
  if (style === "bridge") return -12.0;
  if (style === "flat_concrete") return wh + 0.6;
  if (style === "canyon_fence") return wh + 8.5;
  if (style === "canyon_stone") return wh + 9.5;
  if (style === "tunnel") return wh + 3.2;
  if (style === "grandstand") return 0.0;
  return wh + 2.5;
}
function hillHeightAt(sl, sign, extraM) {
  const wh = sl.wall_height;
  if (sl.theme !== "raceway") {
    const skirtW = sign < 0 ? (sl.skirt_l || 35.0) : (sl.skirt_r || 35.0);
    const oy = skirtHeightDelta(sl.style || "canyon", wh);
    const t = Math.max(0, Math.min(1, extraM / Math.max(1.0, skirtW)));
    return wh + (oy - wh) * t;
  }
  const skirtW = sign < 0 ? (sl.skirt_l || 56.0) : (sl.skirt_r || 56.0);
  const H = sign < 0 ? (sl.hill_h_left ?? 6.0) : (sl.hill_h_right ?? 6.0);
  const u = Math.max(0, Math.min(1, extraM / Math.max(1.0, skirtW)));
  const pts = [[0.0, 0.0], [0.28, 0.50], [0.62, 0.96], [1.0, 0.72]];
  for (let i = 0; i < pts.length - 1; i++) {
    const [u0, f0] = pts[i], [u1, f1] = pts[i + 1];
    if (u <= u1) {
      const t = (u - u0) / Math.max(1e-6, u1 - u0);
      return wh + H * (f0 + (f1 - f0) * t);
    }
  }
  return wh + H * 0.72;
}
function autoUpForAcross(sl, across) {
  const wall = across < 0 ? sl.lw : sl.rw;
  const dist = Math.abs(across) - wall;
  if (dist <= 0.05) return 0;
  return Math.round(hillHeightAt(sl, across < 0 ? -1 : 1, dist) * 10) / 10;
}
function collectHousePads(objects, sl) {
  const ns = sl.length;
  if (!ns || !objects || !objects.length) return [];
  const pads = [];
  for (const o of objects) {
    const t = String(o.type || "").toLowerCase();
    const fp = HOUSE_FOOTPRINTS[t];
    if (!fp || o.auto_pad === false) continue;
    const s = sl[((parseInt(o.slice || 0) % ns) + ns) % ns];
    const acr = Number(o.across || 0), upOff = Number(o.up || 0), sc = Number(o.scale || 1);
    const ox = s.x + acr * s.right[0] + upOff * s.normal[0];
    let oy = s.y + acr * s.right[1] + upOff * s.normal[1];
    const oz = s.z + acr * s.right[2] + upOff * s.normal[2];
    const baseGroundY = s.y + upOff * s.normal[1];
    if (o.altitude !== undefined && o.altitude !== null) {
      const alt = Number(o.altitude || 0);
      oy = o.alt_mode === "abs" ? alt : oy + alt;
    }
    if (oy > baseGroundY + 5.0) continue;
    const yaw = (Number(o.yaw || 0) * Math.PI) / 180, cy = Math.cos(yaw), sy = Math.sin(yaw);
    const oright = norm3(s.right[0]*cy + s.fwd[0]*sy, 0, s.right[2]*cy + s.fwd[2]*sy);
    const ofwd = norm3(-s.right[0]*sy + s.fwd[0]*cy, 0, -s.right[2]*sy + s.fwd[2]*cy);
    pads.push({
      ox, oy, oz, targetY: oy + 0.55, oright, ofwd,
      hx: 0.5 * fp[0] * sc + 3.2, hz: 0.5 * fp[1] * sc + 3.2,
      rBlend: 26.0, side: acr < 0 ? -1 : 1,
    });
  }
  return pads;
}
function liftTerrainPoint(pt, side, isWallTop, pads) {
  const px = pt[0], py = pt[1], pz = pt[2];
  let bestY = py;
  for (const pad of pads) {
    if (pad.side !== side) continue;
    const limit = Math.max(pad.hx, pad.hz) + pad.rBlend + 2.0;
    const dx = px - pad.ox, dz = pz - pad.oz;
    if (Math.abs(dx) > limit || Math.abs(dz) > limit) continue;
    const lx = dx * pad.oright[0] + dz * pad.oright[2];
    const lz = dx * pad.ofwd[0] + dz * pad.ofwd[2];
    const qx = Math.max(0, Math.abs(lx) - pad.hx);
    const qz = Math.max(0, Math.abs(lz) - pad.hz);
    const distOut = Math.hypot(qx, qz);
    if (distOut >= pad.rBlend || pad.targetY <= py) continue;
    const w = distOut <= 0 ? 1.0 : 0.5 * (1.0 + Math.cos(Math.PI * distOut / pad.rBlend));
    const candY = py + w * (pad.targetY - py);
    if (candY > bestY) bestY = candY;
  }
  return bestY > py ? [px, bestY, pz] : pt;
}
function applyHouseTerrainPads(cpCache, sl, objects) {
  const pads = collectHousePads(objects, sl);
  if (!pads.length) return;
  for (let i = 0; i < cpCache.length; i++) {
    const pts = cpCache[i], nCols = pts.length;
    if (nCols === 15) {
      for (const c of [0, 1, 2]) pts[c] = liftTerrainPoint(pts[c], -1, false, pads);
      pts[3] = liftTerrainPoint(pts[3], -1, true, pads);
      pts[11] = liftTerrainPoint(pts[11], 1, true, pads);
      for (const c of [12, 13, 14]) pts[c] = liftTerrainPoint(pts[c], 1, false, pads);
    } else if (nCols === 11) {
      pts[0] = liftTerrainPoint(pts[0], -1, false, pads);
      pts[1] = liftTerrainPoint(pts[1], -1, true, pads);
      pts[9] = liftTerrainPoint(pts[9], 1, true, pads);
      pts[10] = liftTerrainPoint(pts[10], 1, false, pads);
    }
  }
}
function refreshSliceBounds(cpCache) {
  const ns = cpCache.length;
  state.sliceBounds = new Array(ns);
  for (let i = 0; i < ns; i++) {
    const p0 = cpCache[i], p1 = cpCache[(i + 1) % ns];
    const nCols = p0.length;
    let cx = 0, cy = 0, cz = 0;
    for (let c = 0; c < nCols; c++) {
      cx += p0[c][0] + p1[c][0]; cy += p0[c][1] + p1[c][1]; cz += p0[c][2] + p1[c][2];
    }
    cx /= (2 * nCols); cy /= (2 * nCols); cz /= (2 * nCols);
    let r2 = 0;
    for (let c = 0; c < nCols; c++) {
      const d0 = (p0[c][0]-cx)**2 + (p0[c][1]-cy)**2 + (p0[c][2]-cz)**2;
      const d1 = (p1[c][0]-cx)**2 + (p1[c][1]-cy)**2 + (p1[c][2]-cz)**2;
      if (d0 > r2) r2 = d0;
      if (d1 > r2) r2 = d1;
    }
    state.sliceBounds[i] = { cx, cy, cz, r2 };
  }
}
function segIntersect(a, b, c, d) {
  const ccw = (p, q, r) => (r.z - p.z) * (q.x - p.x) > (q.z - p.z) * (r.x - p.x);
  return ccw(a, c, d) !== ccw(b, c, d) && ccw(a, b, c) !== ccw(a, b, d);
}
function norm3(a, b, c) { const l = Math.hypot(a, b, c) || 1; return [a / l, b / l, c / l]; }
function cross3(a, b) { return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]; }

function recomputeSpline() {
  const cps = state.spec.control_points, n = cps.length;
  if (n < 4) { state.spline = []; return; }
  const keys = ["x", "z", "y", "bank_deg", "road_half", "verge_left", "verge_right", "wall_height"];
  const defs = { y: 0, bank_deg: 0, road_half: 9, verge_left: 3.5, verge_right: 3.5, wall_height: 2.4 };
  const normCp = cps.map(c => {
    const o = { marker: !!c.marker, theme: c.theme || "alpine", style: c.style || "canyon" };
    for (const k of keys) o[k] = Number(c[k] ?? defs[k] ?? 0);
    return o;
  });
  const sub = 32, dense = [];
  for (let i = 0; i < n; i++) {
    const c0 = normCp[(i - 1 + n) % n], c1 = normCp[i], c2 = normCp[(i + 1) % n], c3 = normCp[(i + 2) % n];
    for (let j = 0; j < sub; j++) {
      const t = j / sub;
      const row = { marker: t < 0.5 ? c1.marker : c2.marker, theme: t < 0.5 ? c1.theme : c2.theme, style: t < 0.5 ? c1.style : c2.style };
      for (const k of keys) row[k] = catmull(c0[k], c1[k], c2[k], c3[k], t);
      dense.push(row);
    }
  }
  const arc = [0];
  for (let i = 0; i < dense.length; i++) {
    const a = dense[i], b = dense[(i + 1) % dense.length];
    arc.push(arc[arc.length - 1] + Math.hypot(b.x - a.x, b.y - a.y, b.z - a.z));
  }
  const total = arc[arc.length - 1];
  const blocks = Math.max(8, parseInt(state.spec.blocks || 68));
  const ns = blocks * 8, spacing = total / ns, out = [];
  let di = 0;
  for (let s = 0; s < ns; s++) {
    const tgt = (s / ns) * total;
    while (di + 1 < dense.length && arc[di + 1] < tgt) di++;
    const a = dense[di], b = dense[(di + 1) % dense.length];
    const f = Math.max(0, Math.min(1, (tgt - arc[di]) / Math.max(1e-6, arc[di + 1] - arc[di])));
    const rec = { s, theme: f < 0.5 ? a.theme : b.theme, style: f < 0.5 ? a.style : b.style,
                  marker_hint: a.marker || b.marker, marker_override: null, jump_marker: false,
                  road_tex: null, verge_tex: null, wall_tex: null, outer_tex: null, surface_preset: null,
                  arc: tgt, total, spacing };
    for (const k of keys) rec[k] = a[k] + (b[k] - a[k]) * f;
    out.push(rec);
  }
  // Apply slice-level paint strokes (matches build_track.py).
  for (const st of (state.spec.paint || [])) {
    const s0 = ((parseInt(st.start || 0) % ns) + ns) % ns;
    const s1 = ((parseInt(st.end ?? s0) % ns) + ns) % ns;
    const count = s0 <= s1 ? (s1 - s0 + 1) : (ns - s0 + s1 + 1);
    for (let k = 0; k < count; k++) {
      const sl = out[(s0 + k) % ns];
      if (st.theme) sl.theme = st.theme;
      if (st.style) sl.style = st.style;
      if (st.marker !== undefined && st.marker !== null) sl.marker_override = !!st.marker;
      if (st.surface_preset) sl.surface_preset = st.surface_preset;
      for (const tk of ["road_tex", "verge_tex", "wall_tex", "outer_tex"]) {
        if (tk in st) sl[tk] = st[tk] || null;
      }
    }
  }
  // Apply slice-level sculpt deltas (matches build_track.py).
  for (let s = 0; s < ns; s++) out[s].baseY = out[s].y;
  for (const sc of (state.spec.sculpt || [])) {
    const idx = ((parseInt(sc.s || 0) % ns) + ns) % ns;
    const sl = out[idx];
    if (sc.dy !== undefined) sl.y += Number(sc.dy || 0);
    if (sc.dbank !== undefined) sl.bank_deg = Math.max(-18, Math.min(18, sl.bank_deg + Number(sc.dbank || 0)));
    if (sc.droad !== undefined) sl.road_half = Math.max(5, Math.min(16, sl.road_half + Number(sc.droad || 0)));
    if (sc.dwall !== undefined) sl.wall_height = Math.max(1.1, Math.min(6, sl.wall_height + Number(sc.dwall || 0)));
  }
  // Apply jumps before normals & curvature.
  for (const jmp of (state.spec.jumps || [])) {
    const js = ((parseInt(jmp.slice || 0) % ns) + ns) % ns;
    const jl = Math.max(6, parseInt(jmp.length || 16));
    const jh = Number(jmp.height || 4);
    const ratio = Math.max(0.25, Math.min(0.85, Number(jmp.launch_ratio ?? 0.65)));
    for (let k = 0; k <= jl; k++) {
      const u = k / jl;
      const dy = u <= ratio ? jh * Math.pow(Math.sin(0.5 * Math.PI * (u / ratio)), 2) : jh * Math.pow(Math.cos(0.5 * Math.PI * ((u - ratio) / (1 - ratio))), 2);
      const idx = (js + k) % ns;
      out[idx].y += dy;
      if (jmp.marker !== false) out[idx].jump_marker = true;
    }
  }
  // Orthonormal banked frames.
  for (let s = 0; s < ns; s++) {
    const pm = out[(s - 1 + ns) % ns], pp = out[(s + 1) % ns];
    const fwd = norm3(pp.x - pm.x, pp.y - pm.y, pp.z - pm.z);
    const fr = cross3([0, 1, 0], fwd);
    const flatR = norm3(fr[0], fr[1], fr[2]);
    const u0 = cross3(fwd, flatR);
    const up0 = norm3(u0[0], u0[1], u0[2]);
    const bank = (out[s].bank_deg * Math.PI) / 180;
    const cb = Math.cos(bank), sb = Math.sin(bank);
    out[s].fwd = fwd;
    out[s].right = norm3(cb*flatR[0]+sb*up0[0], cb*flatR[1]+sb*up0[1], cb*flatR[2]+sb*up0[2]);
    out[s].normal = norm3(-sb*flatR[0]+cb*up0[0], -sb*flatR[1]+cb*up0[1], -sb*flatR[2]+cb*up0[2]);
    out[s].fx = fwd[0]; out[s].fz = fwd[2];
    out[s].rx = out[s].right[0]; out[s].rz = out[s].right[2];
    out[s].lw = Math.max(5, out[s].road_half) + Math.max(1, out[s].verge_left);
    out[s].rw = Math.max(5, out[s].road_half) + Math.max(1, out[s].verge_right);
    if (out[s].style === "vista") out[s].wall_height = Math.min(out[s].wall_height, 1.25);
    if (out[s].style === "bridge") out[s].wall_height = Math.min(out[s].wall_height, 1.35);
    out[s].wall_height = Math.max(1.1, out[s].wall_height);
  }
  const spds = [], tight = [], steep = [];
  for (let s = 0; s < ns; s++) {
    const f0 = out[(s - 2 + ns) % ns], f1 = out[(s + 2) % ns];
    const da = ((Math.atan2(f1.fx, f1.fz) - Math.atan2(f0.fx, f0.fz) + Math.PI) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) - Math.PI;
    const curv = da / Math.max(4 * spacing, 1e-6);
    out[s].curv = curv;
    if (out[s].marker_override !== null) {
      out[s].marker_l = out[s].marker_r = out[s].marker_override;
    } else {
      out[s].marker_l = out[s].marker_hint || out[s].jump_marker || curv > 0.008;
      out[s].marker_r = out[s].marker_hint || out[s].jump_marker || curv < -0.008;
    }
    const isRw = out[s].theme === "raceway";
    const baseSkirt = isRw ? 56.0 : 35.0;
    let slw = baseSkirt, srw = baseSkirt;
    if (Math.abs(curv) > 1e-4) {
      const rad = 1 / Math.abs(curv);
      if (curv > 0) srw = Math.min(baseSkirt, Math.max(isRw ? 6.0 : 4.5, 0.78 * rad - out[s].rw));
      else slw = Math.min(baseSkirt, Math.max(isRw ? 6.0 : 4.5, 0.78 * rad - out[s].lw));
    }
    out[s].skirt_l = slw; out[s].skirt_r = srw;
    if (Math.abs(curv) > 1e-4 && (1 / Math.abs(curv)) < 22) tight.push(s);
    if (Math.abs(out[(s + 1) % ns].y - out[s].y) / Math.max(spacing, 1e-6) > 0.18) steep.push(s);
    spds.push(Math.abs(curv) < 1e-4 ? 88 : Math.max(20, Math.min(88, Math.sqrt(17.5 / Math.abs(curv)))));
  }
  // Smooth longitudinal rolling hill heights (matches build_track.py).
  const rawHL = new Array(ns), rawHR = new Array(ns);
  for (let s = 0; s < ns; s++) {
    const sl = out[s], st = sl.style || "canyon", arcS = sl.arc;
    const rollL = 3.2 * Math.sin(arcS / 145.0 + 0.4) + 1.8 * Math.cos(arcS / 82.0);
    const rollR = 3.2 * Math.cos(arcS / 138.0 + 0.9) + 1.8 * Math.sin(arcS / 79.0);
    let hl = 2.5, hr = 2.5;
    if (st === "canyon_stone" || st === "canyon_fence") { hl = 11.5 + Math.max(-1.5, rollL); hr = 11.5 + Math.max(-1.5, rollR); }
    else if (st === "tunnel") { hl = 5.5 + 0.5 * rollL; hr = 5.5 + 0.5 * rollR; }
    else if (st === "grandstand") { hl = 0.0; hr = 0.0; }
    else if (st === "flat_concrete") { hl = 3.6 + 0.65 * Math.max(-2.0, rollL); hr = 3.6 + 0.65 * Math.max(-2.0, rollR); }
    rawHL[s] = hl; rawHR[s] = hr;
  }
  const hWin = 14, hWeights = [];
  let hWSum = 0;
  for (let k = -hWin; k <= hWin; k++) { const w = Math.exp(-0.5 * (k / 6.5) ** 2); hWeights.push(w); hWSum += w; }
  for (let s = 0; s < ns; s++) {
    let slH = 0, srH = 0;
    for (let k = -hWin; k <= hWin; k++) {
      const idx = ((s + k) % ns + ns) % ns, w = hWeights[k + hWin];
      slH += w * rawHL[idx]; srH += w * rawHR[idx];
    }
    slH /= hWSum; srH /= hWSum;
    if (out[s].style === "grandstand") { slH *= 0.25; srH *= 0.25; }
    out[s].hill_h_left = Math.max(0, slH);
    out[s].hill_h_right = Math.max(0, srH);
  }
  for (let p = 0; p < 2; p++) for (let i = ns - 1; i >= 0; i--) spds[i] = Math.min(spds[i], Math.sqrt(spds[(i + 1) % ns] ** 2 + 24 * spacing));
  for (let p = 0; p < 2; p++) for (let i = 0; i < ns; i++) spds[i] = Math.min(spds[i], Math.sqrt(spds[(i - 1 + ns) % ns] ** 2 + 17 * spacing));

  const selfHits = [], stride = Math.max(1, Math.floor(ns / 96));
  for (let i = 0; i < ns; i += stride) for (let j = i + stride * 4; j < ns; j += stride) {
    if ((j + stride) % ns !== i && segIntersect(out[i], out[(i + stride) % ns], out[j], out[(j + stride) % ns])) selfHits.push(i);
  }
  state.speeds = spds;
  state.diag = { selfHits, steep, tight };
  const nObj = (state.spec.objects || []).length, issues = [];
  if (selfHits.length) issues.push(`X:${selfHits.length}`);
  if (tight.length) issues.push(`tight:${tight.length}`);
  if (steep.length) issues.push(`steep:${steep.length}`);
  if (nObj > 490) issues.push(`obj:${nObj}/490`);
  const badge = $("#diagBadge");
  badge.textContent = issues.length ? issues.join(" ") : `OK (${nObj} obj)`;
  badge.className = issues.length ? "warn" : "";

  state.cpSlices = normCp.map(c => {
    let best = 0, bd = 1e18;
    for (let s = 0; s < ns; s++) { const d = (out[s].x - c.x) ** 2 + (out[s].z - c.z) ** 2; if (d < bd) { bd = d; best = s; } }
    return best;
  });
  state.spline = out;
  state.crossCache = out.map(crossPts);
  applyHouseTerrainPads(state.crossCache, out, state.spec.objects || []);
  refreshSliceBounds(state.crossCache);
  const rng = $("#glSliceRange"); rng.max = Math.max(0, ns - 1);
  if (state.camSlice >= ns) state.camSlice = 0;
  rng.value = state.camSlice;
}

// =====================================================================
// WebGL 1.0 Live 3D Textured Viewport (zero external dependencies)
// =====================================================================
let gl = null, glProg = null, glLoc = null, glTexCache = {}, glBatches = [], glOverlayBuf = null;
let glDummyTex = null;

function initGL() {
  const canvas = $("#glCanvas");
  gl = canvas.getContext("webgl", { antialias: true }) || canvas.getContext("experimental-webgl");
  if (!gl) return;
  const vsSrc = `
    attribute vec3 aPos; attribute vec2 aUv; attribute vec3 aNrm;
    uniform mat4 uMVP;
    varying vec2 vUv; varying vec3 vNrm; varying float vDist;
    void main() {
      vec4 p = uMVP * vec4(aPos, 1.0);
      gl_Position = p;
      vUv = aUv; vNrm = aNrm; vDist = p.w;
    }`;
  const fsSrc = `
    precision mediump float;
    uniform sampler2D uTex; uniform vec3 uFogCol; uniform float uFogStart; uniform float uFogEnd;
    uniform vec3 uTint; uniform float uUseTex; uniform float uCutout;
    uniform float uAlpha; uniform float uUnlit;
    varying vec2 vUv; varying vec3 vNrm; varying float vDist;
    void main() {
      vec4 base = uUseTex > 0.5 ? texture2D(uTex, vUv) : vec4(1.0);
      if (uCutout > 0.5 && base.a < 0.45) discard;
      vec3 sun = normalize(vec3(0.38, 0.78, 0.49));
      float d = abs(dot(normalize(vNrm), sun));
      float lit = mix(0.56 + 0.52 * d, 1.0, uUnlit);
      vec3 col = base.rgb * uTint * lit;
      float f = clamp((vDist - uFogStart) / max(1.0, uFogEnd - uFogStart), 0.0, 1.0);
      col = mix(col, uFogCol, f * 0.75 * (1.0 - uUnlit * 0.85));
      gl_FragColor = vec4(col, uAlpha * (uUseTex > 0.5 ? base.a : 1.0));
    }`;
  const comp = (t, s) => { const sh = gl.createShader(t); gl.shaderSource(sh, s); gl.compileShader(sh); return sh; };
  glProg = gl.createProgram();
  gl.attachShader(glProg, comp(gl.VERTEX_SHADER, vsSrc));
  gl.attachShader(glProg, comp(gl.FRAGMENT_SHADER, fsSrc));
  gl.linkProgram(glProg);
  gl.useProgram(glProg);
  glLoc = {
    aPos: gl.getAttribLocation(glProg, "aPos"),
    aUv: gl.getAttribLocation(glProg, "aUv"),
    aNrm: gl.getAttribLocation(glProg, "aNrm"),
    uMVP: gl.getUniformLocation(glProg, "uMVP"),
    uTex: gl.getUniformLocation(glProg, "uTex"),
    uFogCol: gl.getUniformLocation(glProg, "uFogCol"),
    uFogStart: gl.getUniformLocation(glProg, "uFogStart"),
    uFogEnd: gl.getUniformLocation(glProg, "uFogEnd"),
    uTint: gl.getUniformLocation(glProg, "uTint"),
    uUseTex: gl.getUniformLocation(glProg, "uUseTex"),
    uCutout: gl.getUniformLocation(glProg, "uCutout"),
    uAlpha: gl.getUniformLocation(glProg, "uAlpha"),
    uUnlit: gl.getUniformLocation(glProg, "uUnlit"),
  };
  glDummyTex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, glDummyTex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([140,148,158,255]));
  gl.disable(gl.CULL_FACE);
  gl.enable(gl.DEPTH_TEST);
}

function getGLTex(url, cutout = false) {
  if (!gl) return null;
  if (glTexCache[url]) return glTexCache[url];
  const rec = { tex: glDummyTex, ready: false, cutout };
  glTexCache[url] = rec;
  const img = new Image();
  img.onload = () => {
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.generateMipmap(gl.TEXTURE_2D);
    rec.tex = tex; rec.ready = true;
    draw3D();
  };
  img.src = url;
  return rec;
}

function matUrl(key) { return `/api/mat?key=${encodeURIComponent(key)}`; }
function assetTexUrl(rel, size = 256) { return `/api/asset?path=${encodeURIComponent(rel)}&size=${size}`; }

const mesh3DCache = {};
function getMesh3D(relPath) {
  if (!relPath) return null;
  if (mesh3DCache[relPath] !== undefined) return mesh3DCache[relPath];
  mesh3DCache[relPath] = null;
  fetch(`/api/mesh?path=${encodeURIComponent(relPath)}`)
    .then(r => (r.ok ? r.arrayBuffer() : null))
    .then(buf => {
      if (!buf || !buf.byteLength) return;
      mesh3DCache[relPath] = new Float32Array(buf);
      rebuild3D();
    })
    .catch(() => {});
  return null;
}

function pushMesh3D(arr, mf, ox, oy, oz, reach, height, r, u, f) {
  const rx = r[0], ry = r[1], rz = r[2];
  const ux = u[0], uy = u[1], uz = u[2];
  const fx = f[0], fy = f[1], fz = f[2];
  for (let i = 0; i < mf.length; i += 8) {
    const lx = mf[i] * reach, ly = mf[i + 1] * height, lz = mf[i + 2] * reach;
    const nx = mf[i + 5], ny = mf[i + 6], nz = mf[i + 7];
    arr.push(
      ox + lx*rx + ly*ux + lz*fx,
      oy + lx*ry + ly*uy + lz*fy,
      oz + lx*rz + ly*uz + lz*fz,
      mf[i + 3], mf[i + 4],
      nx*rx + ny*ux + nz*fx,
      nx*ry + ny*uy + nz*fy,
      nx*rz + ny*uz + nz*fz,
    );
  }
}

function pushTri(arr, p0, p1, p2, u0, v0, u1, v1, u2, v2, n) {
  arr.push(p0[0], p0[1], p0[2], u0, v0, n[0], n[1], n[2],
           p1[0], p1[1], p1[2], u1, v1, n[0], n[1], n[2],
           p2[0], p2[1], p2[2], u2, v2, n[0], n[1], n[2]);
}
function pushQuad(arr, p0, p1, p2, p3, u0, v0, u1, v1, u2, v2, u3, v3, n) {
  pushTri(arr, p0, p1, p2, u0, v0, u1, v1, u2, v2, n);
  pushTri(arr, p0, p2, p3, u0, v0, u2, v2, u3, v3, n);
}
function pushBox(arr, cx, cy, cz, sx, sy, sz, right, up, fwd) {
  const hx = sx * 0.5, hz = sz * 0.5;
  const pt = (lx, ly, lz) => [cx + lx*right[0] + ly*up[0] + lz*fwd[0], cy + lx*right[1] + ly*up[1] + lz*fwd[1], cz + lx*right[2] + ly*up[2] + lz*fwd[2]];
  const c000 = pt(-hx,0,-hz), c100 = pt(hx,0,-hz), c101 = pt(hx,0,hz), c001 = pt(-hx,0,hz);
  const c010 = pt(-hx,sy,-hz), c110 = pt(hx,sy,-hz), c111 = pt(hx,sy,hz), c011 = pt(-hx,sy,hz);
  pushQuad(arr, c010, c110, c100, c000, 0,0, 1,0, 1,1, 0,1, [-fwd[0],-fwd[1],-fwd[2]]);
  pushQuad(arr, c111, c011, c001, c101, 0,0, 1,0, 1,1, 0,1, fwd);
  pushQuad(arr, c011, c010, c000, c001, 0,0, 1,0, 1,1, 0,1, [-right[0],-right[1],-right[2]]);
  pushQuad(arr, c110, c111, c101, c100, 0,0, 1,0, 1,1, 0,1, right);
  pushQuad(arr, c011, c111, c110, c010, 0,0, 1,0, 1,1, 0,1, up);
}

function pushRibbonStrip(arr, p0, p1, halfW, upVec) {
  const seg = sub3(p1, p0);
  const sideV = cross3(upVec, seg);
  const side = norm3(sideV[0], sideV[1], sideV[2]);
  const off = scale3(side, halfW);
  const q0 = sub3(p0, off), q1 = add3(p0, off), q2 = add3(p1, off), q3 = sub3(p1, off);
  pushQuad(arr, q0, q1, q2, q3, 0,0, 1,0, 1,1, 0,1, upVec);
}

function pushRing3D(arr, cx, cy, cz, rad, right, up, fwd, halfW) {
  const segs = 20;
  const center = [cx, cy, cz];
  const pts = [];
  for (let i = 0; i < segs; i++) {
    const a = (i / segs) * Math.PI * 2;
    const ca = Math.cos(a) * rad, sa = Math.sin(a) * rad;
    pts.push([cx + ca*right[0] + sa*fwd[0], cy + ca*right[1] + sa*fwd[1], cz + ca*right[2] + sa*fwd[2]]);
  }
  for (let i = 0; i < segs; i++) pushRibbonStrip(arr, pts[i], pts[(i + 1) % segs], halfW, up);
  // Forward yaw arrow
  const tip = add3(center, scale3(fwd, rad + 2.2));
  const wingL = add3(add3(center, scale3(fwd, rad + 1.0)), scale3(right, -0.85));
  const wingR = add3(add3(center, scale3(fwd, rad + 1.0)), scale3(right, 0.85));
  pushRibbonStrip(arr, center, tip, halfW * 0.9, up);
  pushRibbonStrip(arr, tip, wingL, halfW * 0.85, up);
  pushRibbonStrip(arr, tip, wingR, halfW * 0.85, up);
}

function crossPtsWithStyle(s, styleOverride) {
  const st = styleOverride || s.style;
  const p = [s.x, s.y, s.z], r = s.right, n = s.normal;
  const rh = s.road_half, lw = s.lw, rw = s.rw;
  let wh = s.wall_height;
  if (st === "vista") wh = Math.min(wh, 1.25);
  else if (st === "bridge") wh = Math.min(wh, 1.35);
  else if (st === "flat_concrete") wh = Math.max(1.5, Math.min(wh, 1.85));
  else if (st === "canyon_fence") wh = Math.max(1.5, Math.min(wh, 1.85));
  else if (st === "canyon_stone") wh = Math.max(1.55, Math.min(wh, 1.95));
  else if (st === "tunnel") wh = Math.max(1.3, Math.min(wh, 1.55));
  else if (st === "grandstand") wh = Math.max(1.4, Math.min(wh, 1.65));
  wh = Math.max(1.1, wh);
  let prof;
  if (isHillMode()) {
    const hl = s.hill_h_left ?? 6.0, hr = s.hill_h_right ?? 6.0, wo = 0.18;
    const slL = s.skirt_l || 56.0, slR = s.skirt_r || 56.0;
    prof = [
      [-lw - wo - slL,        wh + hl * 0.72],
      [-lw - wo - slL * 0.62, wh + hl * 0.96],
      [-lw - wo - slL * 0.28, wh + hl * 0.50],
      [-lw - wo,              wh],
      [-lw, 0], [-rh, 0], [-rh*0.5, 0], [0, 0], [rh*0.5, 0], [rh, 0], [rw, 0],
      [rw + wo,               wh],
      [rw + wo + slR * 0.28,  wh + hr * 0.50],
      [rw + wo + slR * 0.62,  wh + hr * 0.96],
      [rw + wo + slR,         wh + hr * 0.72],
    ];
  } else {
    const oy = skirtHeightDelta(st, wh);
    prof = [[-lw-s.skirt_l,oy],[-lw-0.15,wh],[-lw,0],[-rh,0],[-rh*0.5,0],[0,0],[rh*0.5,0],[rh,0],[rw,0],[rw+0.15,wh],[rw+s.skirt_r,oy]];
  }
  return prof.map(([lat, h]) => [p[0]+lat*r[0]+h*n[0], p[1]+lat*r[1]+h*n[1], p[2]+lat*r[2]+h*n[2]]);
}
function crossPts(s) { return crossPtsWithStyle(s, s.style); }

function objRadiusForType(o) {
  const sc = Number(o.scale || 1);
  const map = {
    fachwerk_a: 8.5, fachwerk_b: 9.0, fachwerk_inn: 10.0,
    german_mod_1: 10.0, german_mod_2: 8.5, german_mod_3: 8.5, german_mod_4: 8.0,
    oak_tall: 5.0, oak_spread: 5.4, birch: 4.0, beech: 4.8, spruce: 4.0, forest_strip: 11.0,
    lamp_block: 8.0, grandstand: 14.0, tunnel_section: 14.0,
    arch: 5.5, lamp: 1.4, tree: 3.4, sign: 2.0, barrier: 2.5, crate: 1.5, pillar: 1.6,
    building: 5.8, billboard: 3.6, zeppelin: 6.5, haystack: 1.5, cow: 1.4, corn: 2.0,
  };
  return (map[o.type] || 1.8) * sc;
}

function emitObject3D(bucketFn, o, sl, ns) {
  const s = sl[((parseInt(o.slice || 0) % ns) + ns) % ns];
  const acr = Number(o.across || 0), upOff = Number(o.up || 0), sc = Number(o.scale || 1);
  const gx = s.x + acr*s.right[0] + upOff*s.normal[0], gy = s.y + acr*s.right[1] + upOff*s.normal[1], gz = s.z + acr*s.right[2] + upOff*s.normal[2];
  let ox = gx, oy = gy, oz = gz;
  if (o.altitude !== undefined && o.altitude !== null) {
    const alt = Number(o.altitude || 0);
    if (o.alt_mode === "abs") oy = alt;
    else oy += alt;
  }
  const yaw = (Number(o.yaw || 0) * Math.PI) / 180, cy = Math.cos(yaw), sy = Math.sin(yaw);
  const r = norm3(s.right[0]*cy + s.fwd[0]*sy, 0, s.right[2]*cy + s.fwd[2]*sy);
  const f = norm3(-s.right[0]*sy + s.fwd[0]*cy, 0, -s.right[2]*sy + s.fwd[2]*cy);
  const u = [0, 1, 0];
  const t = o.type;
  if (t === "tree") {
    const hw = 4.4*sc, ht = 8.8*sc, d = bucketFn(matUrl("tree"), true);
    pushQuad(d, [ox-hw*r[0],oy+ht,oz-hw*r[2]], [ox+hw*r[0],oy+ht,oz+hw*r[2]], [ox+hw*r[0],oy,oz+hw*r[2]], [ox-hw*r[0],oy,oz-hw*r[2]], 0,0,1,0,1,1,0,1, f);
    pushQuad(d, [ox-hw*f[0],oy+ht,oz-hw*f[2]], [ox+hw*f[0],oy+ht,oz+hw*f[2]], [ox+hw*f[0],oy,oz+hw*f[2]], [ox-hw*f[0],oy,oz-hw*f[2]], 0,0,1,0,1,1,0,1, r);
  } else if (t === "oak_tall" || t === "oak_spread" || t === "birch" || t === "beech" || t === "spruce") {
    const dims = { oak_tall:[6.4,15.8], oak_spread:[6.8,14.0], birch:[4.8,15.2], beech:[6.0,13.0], spruce:[4.8,20.0] };
    const [hw0, ht0] = dims[t], hw = hw0*sc, ht = ht0*sc, d = bucketFn(matUrl(t), true);
    pushQuad(d, [ox-hw*r[0],oy+ht,oz-hw*r[2]], [ox+hw*r[0],oy+ht,oz+hw*r[2]], [ox+hw*r[0],oy,oz+hw*r[2]], [ox-hw*r[0],oy,oz-hw*r[2]], 0,0,1,0,1,1,0,1, f);
    pushQuad(d, [ox-hw*f[0],oy+ht,oz-hw*f[2]], [ox+hw*f[0],oy+ht,oz+hw*f[2]], [ox+hw*f[0],oy,oz+hw*f[2]], [ox-hw*f[0],oy,oz-hw*f[2]], 0,0,1,0,1,1,0,1, r);
  } else if (t === "forest_strip") {
    const hw = 14.0*sc, ht = 16.5*sc, d = bucketFn(matUrl("forest_strip"), true);
    pushQuad(d, [ox-hw*r[0],oy+ht,oz-hw*r[2]], [ox+hw*r[0],oy+ht,oz+hw*r[2]], [ox+hw*r[0],oy,oz+hw*r[2]], [ox-hw*r[0],oy,oz-hw*r[2]], 0,0,1,0,1,1,0,1, f);
  } else if (t === "fachwerk_a" || t === "fachwerk_b" || t === "fachwerk_inn" ||
             t === "german_mod_1" || t === "german_mod_2" || t === "german_mod_3" || t === "german_mod_4") {
    const hmap = {
      fachwerk_a:   { w: 16.02, h: 10.50, d: 11.29, mat: "house_fachwerk_a",   mesh: "assets/trees/fachwerk_house_a.mesh", tex: "assets/trees/fachwerk_house_a.png" },
      fachwerk_b:   { w: 17.26, h: 11.20, d: 11.58, mat: "house_fachwerk_b",   mesh: "assets/trees/fachwerk_house_b.mesh", tex: "assets/trees/fachwerk_house_b.png" },
      fachwerk_inn: { w: 18.55, h: 13.80, d: 9.60,  mat: "house_fachwerk_inn", mesh: "assets/trees/fachwerk_inn.mesh",     tex: "assets/trees/fachwerk_inn.png" },
      german_mod_1: { w: 18.47, h: 8.40,  d: 12.28, mat: "house_german_mod_1", mesh: "assets/trees/german_mod_1.mesh",     tex: "assets/trees/german_mod_1.png" },
      german_mod_2: { w: 14.40, h: 10.40, d: 13.82, mat: "house_german_mod_2", mesh: "assets/trees/german_mod_2.mesh",     tex: "assets/trees/german_mod_2.png" },
      german_mod_3: { w: 14.81, h: 8.60,  d: 10.75, mat: "house_german_mod_3", mesh: "assets/trees/german_mod_3.mesh",     tex: "assets/trees/german_mod_3.png" },
      german_mod_4: { w: 14.03, h: 9.80,  d: 12.90, mat: "house_german_mod_4", mesh: "assets/trees/german_mod_4.mesh",     tex: "assets/trees/german_mod_4.png" },
    };
    const hm = hmap[t], hw = 0.5*hm.w*sc, ht = hm.h*sc;
    const mf = getMesh3D(hm.mesh);
    if (mf) {
      // Actual full-detail 3D mesh with pre-baked Cycles AO shadows & 1024x1024 photographic atlas!
      pushMesh3D(bucketFn(assetTexUrl(hm.tex, 1024), false), mf, ox, oy, oz, hw, ht, r, u, f);
    } else {
      const dCard = bucketFn(matUrl(hm.mat), true);
      pushQuad(dCard, [ox-hw*r[0],oy+ht,oz-hw*r[2]], [ox+hw*r[0],oy+ht,oz+hw*r[2]], [ox+hw*r[0],oy,oz+hw*r[2]], [ox-hw*r[0],oy,oz-hw*r[2]], 0,0,1,0,1,1,0,1, f);
      pushBox(bucketFn(matUrl("concrete")), ox, oy, oz, hm.w*0.85*sc, hm.h*0.55*sc, hm.d*0.85*sc, r, u, f);
    }
  } else if (t === "lamp_block") {
    const spanS = Math.max(1, parseInt(o.span_slices || 8)), stepS = Math.max(1, parseInt(o.lamp_step || 4));
    const baseIdx = ((parseInt(o.slice || 0) % ns) + ns) % ns;
    const bMetal = bucketFn(matUrl("metal")), bHead = bucketFn(matUrl("lamp_head"));
    for (let k = 0; k < spanS; k += stepS) {
      const ss = sl[(baseIdx + k) % ns];
      for (const sideSign of [-1, 1]) {
        const edge = (sideSign < 0 ? ss.lw : ss.rw) + 0.55;
        const lx = ss.x + sideSign*edge*ss.right[0], ly = ss.y, lz = ss.z + sideSign*edge*ss.right[2];
        const ad = -sideSign;
        pushBox(bMetal, lx, ly, lz, 0.24*sc, 6.6*sc, 0.24*sc, ss.right, u, ss.fwd);
        pushBox(bMetal, lx+ad*0.95*sc*ss.right[0], ly+6.35*sc, lz+ad*0.95*sc*ss.right[2], 1.9*sc, 0.16*sc, 0.16*sc, ss.right, u, ss.fwd);
        pushBox(bHead,  lx+ad*1.75*sc*ss.right[0], ly+6.12*sc, lz+ad*1.75*sc*ss.right[2], 0.85*sc, 0.22*sc, 0.45*sc, ss.right, u, ss.fwd);
      }
    }
  } else if (t === "grandstand") {
    const side = String(o.side || (acr < 0 ? "left" : "right")).toLowerCase();
    const awaySign = side === "left" ? -1 : 1;
    const len = Number(o.length || 60)*sc, tiers = Math.max(3, parseInt(o.tiers || 6));
    const parapetH = 1.55, stepH = 0.78, stepD = 1.25, totalD = tiers*stepD + 1.2, totalH = parapetH + tiers*stepH + 0.8;
    const gAway = [r[0]*awaySign, r[1]*awaySign, r[2]*awaySign];
    const gFwd  = [f[0]*awaySign, f[1]*awaySign, f[2]*awaySign];
    const seatUrl = matUrl("seats_blue_white");
    const wallUrl = matUrl("grandstand_wall");
    const concUrl = matUrl("tunnel_concrete");
    pushBox(bucketFn(wallUrl), ox + 0.35*gAway[0], oy, oz + 0.35*gAway[2], 0.70, parapetH, len, gAway, u, gFwd);
    for (let ti = 0; ti < tiers; ti++) {
      const ax = 0.70 + (ti + 0.5)*stepD, topY = parapetH + (ti + 1)*stepH;
      pushBox(bucketFn(concUrl), ox + ax*gAway[0], oy, oz + ax*gAway[2], stepD + 0.05, topY - 0.14, len, gAway, u, gFwd);
      pushBox(bucketFn(seatUrl), ox + ax*gAway[0], oy + topY - 0.14, oz + ax*gAway[2], stepD*0.75, 0.36, len, gAway, u, gFwd);
    }
    pushBox(bucketFn(concUrl), ox + (0.70 + tiers*stepD + 0.6)*gAway[0], oy, oz + (0.70 + tiers*stepD + 0.6)*gAway[2], 1.2, totalH, len, gAway, u, gFwd);
    pushBox(bucketFn(concUrl), ox + 0.52*totalD*gAway[0], oy + totalH + 2.4, oz + 0.52*totalD*gAway[2], totalD*0.96, 0.45, len + 0.6, gAway, u, gFwd);
    pushBox(bucketFn(wallUrl), ox + 0.06*totalD*gAway[0], oy + totalH + 2.15, oz + 0.06*totalD*gAway[2], 0.55, 0.75, len + 0.6, gAway, u, gFwd);
  } else if (t === "tunnel_section") {
    const spanS = Math.max(1, parseInt(o.span_slices || 8));
    const baseIdx = ((parseInt(o.slice || 0) % ns) + ns) % ns;
    const bConc = bucketFn(matUrl("tunnel_concrete"));
    for (let k = 0; k < spanS; k += 2) {
      const ss = sl[(baseIdx + k) % ns];
      const roofY = 6.6*sc;
      pushBox(bConc, ss.x - (ss.lw + 0.7)*ss.right[0], ss.y, ss.z - (ss.lw + 0.7)*ss.right[2], 1.1, roofY + 0.8, 1.1, ss.right, u, ss.fwd);
      pushBox(bConc, ss.x + (ss.rw + 0.7)*ss.right[0], ss.y, ss.z + (ss.rw + 0.7)*ss.right[2], 1.1, roofY + 0.8, 1.1, ss.right, u, ss.fwd);
      const span = ss.lw + ss.rw + 2.6, mid = (ss.rw - ss.lw)*0.5;
      pushBox(bConc, ss.x + mid*ss.right[0], ss.y + roofY, ss.z + mid*ss.right[2], span, 0.9, Math.max(6.0, ss.spacing*2.15), ss.right, u, ss.fwd);
    }
  } else if (t === "sign") {
    const hw = 1.8*sc, ht = 3.4*sc;
    pushQuad(bucketFn(matUrl("sign"), true), [ox-hw*r[0],oy+ht,oz-hw*r[2]], [ox+hw*r[0],oy+ht,oz+hw*r[2]], [ox+hw*r[0],oy,oz+hw*r[2]], [ox-hw*r[0],oy,oz-hw*r[2]], 0,0,1,0,1,1,0,1, f);
  } else if (t === "lamp") {
    const ad = acr < 0 ? 1 : -1;
    pushBox(bucketFn(matUrl("metal")), ox, oy, oz, 0.24*sc, 6.2*sc, 0.24*sc, r, u, f);
    pushBox(bucketFn(matUrl("metal")), ox+ad*0.85*sc*r[0], oy+5.95*sc, oz+ad*0.85*sc*r[2], 1.7*sc, 0.16*sc, 0.16*sc, r, u, f);
    pushBox(bucketFn(matUrl("lamp_head")), ox+ad*1.55*sc*r[0], oy+5.75*sc, oz+ad*1.55*sc*r[2], 0.75*sc, 0.22*sc, 0.42*sc, r, u, f);
  } else if (t === "arch") {
    const span = s.lw + s.rw + 2, mid = (s.rw - s.lw) * 0.5;
    pushBox(bucketFn(matUrl("metal")), ox-(s.lw+0.8)*s.right[0], oy-(s.lw+0.8)*s.right[1], oz-(s.lw+0.8)*s.right[2], 1.1, 9.2*sc, 1.1, s.right, u, s.fwd);
    pushBox(bucketFn(matUrl("metal")), ox+(s.rw+0.8)*s.right[0], oy+(s.rw+0.8)*s.right[1], oz+(s.rw+0.8)*s.right[2], 1.1, 9.2*sc, 1.1, s.right, u, s.fwd);
    pushBox(bucketFn(matUrl("banner")), ox+mid*s.right[0], oy+7.4*sc+mid*s.right[1], oz+mid*s.right[2], span, 1.8*sc, 1.0, s.right, u, s.fwd);
  } else if (t === "barrier") pushBox(bucketFn(matUrl("wall_marker")), ox, oy, oz, 4.2*sc, 1.35*sc, 0.9*sc, r, u, f);
  else if (t === "pillar") pushBox(bucketFn(matUrl("pillar")), ox, oy, oz, 1.8*sc, 5.0*sc, 1.8*sc, r, u, f);
  else if (t === "crate") pushBox(bucketFn(matUrl("crate")), ox, oy, oz, 1.8*sc, 1.8*sc, 1.8*sc, r, u, f);
  else if (t === "building") pushBox(bucketFn(matUrl("building")), ox, oy, oz, 8.5*sc, 11.0*sc, 6.5*sc, r, u, f);
  else if (t === "billboard") {
    pushBox(bucketFn(matUrl("metal")), ox-2.4*sc*r[0], oy, oz-2.4*sc*r[2], 0.35*sc, 4.5*sc, 0.35*sc, r, u, f);
    pushBox(bucketFn(matUrl("metal")), ox+2.4*sc*r[0], oy, oz+2.4*sc*r[2], 0.35*sc, 4.5*sc, 0.35*sc, r, u, f);
    pushBox(bucketFn(matUrl("billboard")), ox, oy+3.6*sc, oz, 6.4*sc, 2.6*sc, 0.35*sc, r, u, f);
  } else if (t === "zeppelin") {
    const zseg = (lz, cy, sx, sy, sz, url) => pushBox(bucketFn(url), ox + lz*f[0], oy + cy, oz + lz*f[2], sx, sy, sz, r, u, f);
    zseg(0.0,      -3.2*sc, 6.4*sc, 6.4*sc, 10.0*sc, matUrl("billboard"));
    zseg(6.8*sc,   -2.5*sc, 5.0*sc, 5.0*sc,  3.8*sc, matUrl("pillar"));
    zseg(-6.8*sc,  -2.5*sc, 5.0*sc, 5.0*sc,  3.8*sc, matUrl("pillar"));
    zseg(9.8*sc,   -1.4*sc, 2.8*sc, 2.8*sc,  2.4*sc, matUrl("pillar"));
    zseg(-9.8*sc,  -1.4*sc, 2.8*sc, 2.8*sc,  2.4*sc, matUrl("pillar"));
    zseg(-8.4*sc,   2.2*sc, 0.35*sc, 2.6*sc, 3.4*sc, matUrl("wall_marker"));
    zseg(-8.4*sc,  -4.8*sc, 0.35*sc, 2.6*sc, 3.4*sc, matUrl("wall_marker"));
    for (const sf of [-3.6*sc, 3.6*sc]) {
      pushBox(bucketFn(matUrl("wall_marker")), ox + sf*r[0] - 8.4*sc*f[0], oy - 0.2*sc, oz + sf*r[2] - 8.4*sc*f[2], 2.6*sc, 0.35*sc, 3.4*sc, r, u, f);
    }
    zseg(0.5*sc,   -4.9*sc, 2.2*sc, 1.7*sc,  5.2*sc, matUrl("metal"));
  } else if (t === "haystack") pushBox(bucketFn(assetTexUrl("assets/objects/haystack.png")), ox, oy, oz, 1.7*sc, 1.2*sc, 1.7*sc, r, u, f);
  else if (t === "cow") pushBox(bucketFn(assetTexUrl("assets/objects/cow.png")), ox, oy, oz, 1.5*sc, 1.1*sc, 0.8*sc, r, u, f);
  else if (t === "corn") pushBox(bucketFn(assetTexUrl("assets/trees/corn.png"), true), ox, oy, oz, 3.0*sc, 2.2*sc, 1.0*sc, r, u, f);
  else {
    const url = o.texture ? assetTexUrl(o.texture) : matUrl("pillar");
    pushBox(bucketFn(url, !!o.cutout), ox, oy, oz, 2.0*sc, 2.0*sc, 2.0*sc, r, u, f);
  }
  return { ox, oy, oz, gx, gy, gz, r, u, f };
}

function rebuild3D() {
  if (!gl || !state.spline.length || !state.assets) return;
  const sl = state.spline, ns = sl.length, tmap = state.assets.themeMap;
  const useMarkers = state.spec.collision_markers !== false;
  const buckets = {};
  const bucket = (url, cutout = false, tint = [1,1,1]) => {
    const k = url + (cutout ? "|c" : "");
    if (!buckets[k]) buckets[k] = { url, cutout, tint, data: [] };
    return buckets[k].data;
  };
  const cpCache = sl.map(crossPts);
  applyHouseTerrainPads(cpCache, sl, state.spec.objects || []);
  state.crossCache = cpCache;
  refreshSliceBounds(cpCache);
  const nCols = cpCache.length ? cpCache[0].length : 11;
  const nQuads = nCols - 1, cOff = (nCols === 15) ? 2 : 0;

  for (let i = 0; i < ns; i++) {
    const s = sl[i], p0 = cpCache[i], p1 = cpCache[(i + 1) % ns];
    const th = tmap[s.theme] || tmap.alpine;
    const isStart = i === 0;
    for (let c = 0; c < nQuads; c++) {
      const mc = c - cOff;
      let url, u0=0,v0=1,u1=1,v1=1,u2=1,v2=0,u3=0,v3=0, nrm = s.normal;
      if (mc >= 3 && mc <= 6 && !isStart && !s.road_tex && s.surface_preset) {
        url = matUrl(s.surface_preset);
      } else if (mc === 3) url = isStart ? matUrl("start_l") : (s.road_tex ? assetTexUrl(s.road_tex) : matUrl(th.road_l));
      else if (mc === 4) url = isStart ? matUrl("start_c") : (s.road_tex ? assetTexUrl(s.road_tex) : matUrl(th.road_cl));
      else if (mc === 5) url = isStart ? matUrl("start_c") : (s.road_tex ? assetTexUrl(s.road_tex) : matUrl(th.road_cr));
      else if (mc === 6) url = isStart ? matUrl("start_r") : (s.road_tex ? assetTexUrl(s.road_tex) : matUrl(th.road_r));
      else if (mc === 2 || mc === 7) url = s.verge_tex ? assetTexUrl(s.verge_tex) : matUrl(th.verge);
      else if (mc === 1) {
        url = (useMarkers && s.marker_l) ? matUrl("wall_marker") : (s.wall_tex ? assetTexUrl(s.wall_tex) : (s.style === "canyon_stone" ? matUrl("wall_mossy_stone") : matUrl(th.wall)));
        u0=0;v0=0; u1=0;v1=1; u2=1;v2=1; u3=1;v3=0; nrm = s.right;
      } else if (mc === 8) {
        url = (useMarkers && s.marker_r) ? matUrl("wall_marker") : (s.wall_tex ? assetTexUrl(s.wall_tex) : (s.style === "canyon_stone" ? matUrl("wall_mossy_stone") : matUrl(th.wall)));
        u0=0;v0=1; u1=0;v1=0; u2=1;v2=0; u3=1;v3=1; nrm = [-s.right[0],-s.right[1],-s.right[2]];
      } else {
        url = s.outer_tex ? assetTexUrl(s.outer_tex) : matUrl(th.outer);
        u1=3; u2=3;
      }
      pushQuad(bucket(url), p1[c], p1[c+1], p0[c+1], p0[c], u0,v0, u1,v1, u2,v2, u3,v3, nrm);
    }
  }

  // Placed objects in 3D
  for (const o of (state.spec.objects || [])) emitObject3D(bucket, o, sl, ns);

  for (const b of glBatches) gl.deleteBuffer(b.buf);
  glBatches = [];
  for (const k of Object.keys(buckets)) {
    const bk = buckets[k];
    if (!bk.data.length) continue;
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(bk.data), gl.STATIC_DRAW);
    glBatches.push({ buf, count: bk.data.length / 8, rec: getGLTex(bk.url, bk.cutout), tint: bk.tint });
  }
  draw3D();
}

// Matrix math (left-handed Y-up: +X right, +Y up, +Z forward)
function mulM4(a, b) {
  const o = new Float32Array(16);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) {
    o[c*4+r] = a[0*4+r]*b[c*4+0] + a[1*4+r]*b[c*4+1] + a[2*4+r]*b[c*4+2] + a[3*4+r]*b[c*4+3];
  }
  return o;
}
function perspLH(fovY, aspect, zn, zf) {
  const f = 1 / Math.tan(fovY * 0.5), nf = 1 / (zf - zn);
  return new Float32Array([f/aspect,0,0,0, 0,f,0,0, 0,0,zf*nf,1, 0,0,-zn*zf*nf,0]);
}
function lookAtLH(eye, tgt) {
  const z = norm3(tgt[0]-eye[0], tgt[1]-eye[1], tgt[2]-eye[2]);
  const xv = cross3([0, 1, 0], z);
  const x = norm3(xv[0], xv[1], xv[2]);
  const y = cross3(z, x);
  return new Float32Array([
    x[0], y[0], z[0], 0,
    x[1], y[1], z[1], 0,
    x[2], y[2], z[2], 0,
    -(x[0]*eye[0]+x[1]*eye[1]+x[2]*eye[2]),
    -(y[0]*eye[0]+y[1]*eye[1]+y[2]*eye[2]),
    -(z[0]*eye[0]+z[1]*eye[1]+z[2]*eye[2]),
    1,
  ]);
}

function getCamera3D() {
  const sl = state.spline, ns = sl.length;
  if (!ns) return { eye: [0,10,-20], tgt: [0,0,0], yaw: 0 };
  const s = sl[((Math.round(state.camSlice) % ns) + ns) % ns];
  const baseAng = Math.atan2(s.fx, s.fz);
  const ang = baseAng + state.camYaw;
  const cd = Math.cos(state.camPitch) * state.camDist;
  let tgt = [s.x, s.y + 1.8, s.z];
  let eye;
  if (state.camPitch < 0) {
    // Allow looking upward into the sky (for zeppelins / aerial props) without clipping under the road.
    eye = [tgt[0] - Math.sin(ang) * cd, s.y + 3.6, tgt[2] - Math.cos(ang) * cd];
    tgt = [s.x, eye[1] - Math.sin(state.camPitch) * state.camDist, s.z];
  } else {
    eye = [tgt[0] - Math.sin(ang) * cd, tgt[1] + Math.sin(state.camPitch) * state.camDist + 1.8, tgt[2] - Math.cos(ang) * cd];
  }
  return { eye, tgt, ang };
}

function getCameraFrame3D() {
  const { eye, tgt } = getCamera3D();
  const canvas = $("#glCanvas");
  const aspect = Math.max(0.1, canvas.width / Math.max(1, canvas.height));
  const fovY = 60 * Math.PI / 180;
  const z = norm3(tgt[0]-eye[0], tgt[1]-eye[1], tgt[2]-eye[2]);
  const xv = cross3([0, 1, 0], z);
  const x = norm3(xv[0], xv[1], xv[2]);
  const y = cross3(z, x);
  return { eye, tgt, x, y, z, aspect, fovY };
}

function getMvp3D(canvas) {
  const { eye, tgt } = getCamera3D();
  return mulM4(perspLH(60 * Math.PI / 180, Math.max(0.1, canvas.width / Math.max(1, canvas.height)), 0.5, 650), lookAtLH(eye, tgt));
}

function project3D(pt, mvp, w, h) {
  const x = pt[0], y = pt[1], z = pt[2];
  const cx = mvp[0]*x + mvp[4]*y + mvp[8]*z + mvp[12];
  const cy = mvp[1]*x + mvp[5]*y + mvp[9]*z + mvp[13];
  const cw = mvp[3]*x + mvp[7]*y + mvp[11]*z + mvp[15];
  if (cw <= 0.1) return null;
  return { x: (cx / cw * 0.5 + 0.5) * w, y: (0.5 - cy / cw * 0.5) * h, w: cw };
}

function rayFromClient3D(clientX, clientY) {
  const canvas = $("#glCanvas"), rect = canvas.getBoundingClientRect();
  if (rect.width < 10 || rect.height < 10) return null;
  const ndcX = ((clientX - rect.left) / rect.width) * 2 - 1;
  const ndcY = 1 - ((clientY - rect.top) / rect.height) * 2;
  const fr = getCameraFrame3D();
  const tanHalf = Math.tan(fr.fovY * 0.5);
  const vx = ndcX * fr.aspect * tanHalf, vy = ndcY * tanHalf;
  const dir = norm3(
    fr.x[0]*vx + fr.y[0]*vy + fr.z[0],
    fr.x[1]*vx + fr.y[1]*vy + fr.z[1],
    fr.x[2]*vx + fr.y[2]*vy + fr.z[2]
  );
  return { eye: fr.eye, dir, rect };
}

function rayGroundXZ(clientX, clientY, planeY) {
  const ray = rayFromClient3D(clientX, clientY);
  if (!ray || Math.abs(ray.dir[1]) < 1e-4) return null;
  const t = (planeY - ray.eye[1]) / ray.dir[1];
  if (t <= 0.2 || t > 800) return null;
  return [ray.eye[0] + ray.dir[0]*t, ray.eye[2] + ray.dir[2]*t];
}

function distPtSeg2D(px, py, ax, ay, bx, by) {
  const dx = bx - ax, dy = by - ay, len2 = dx*dx + dy*dy;
  if (len2 < 1e-6) return Math.hypot(px - ax, py - ay);
  const t = Math.max(0, Math.min(1, ((px - ax)*dx + (py - ay)*dy) / len2));
  return Math.hypot(px - (ax + t*dx), py - (ay + t*dy));
}

function getSelectedObjPose() {
  const objs = state.spec?.objects, sl = state.spline, ns = sl.length;
  if (!objs || !ns || state.selObj < 0 || state.selObj >= objs.length) return null;
  const o = objs[state.selObj];
  const s = sl[((parseInt(o.slice || 0) % ns) + ns) % ns];
  const acr = Number(o.across || 0), upOff = Number(o.up || 0);
  const ox = s.x + acr*s.right[0] + upOff*s.normal[0];
  const gy = s.y + acr*s.right[1] + upOff*s.normal[1];
  const oz = s.z + acr*s.right[2] + upOff*s.normal[2];
  let oy = gy;
  if (o.altitude !== undefined && o.altitude !== null) {
    const alt = Number(o.altitude || 0);
    oy = o.alt_mode === "abs" ? alt : oy + alt;
  }
  const yaw = (Number(o.yaw || 0) * Math.PI) / 180, cy = Math.cos(yaw), sy = Math.sin(yaw);
  const srFlat = norm3(s.right[0], 0, s.right[2]);
  const sfFlat = norm3(s.fwd[0], 0, s.fwd[2]);
  const r = norm3(srFlat[0]*cy + sfFlat[0]*sy, 0, srFlat[2]*cy + sfFlat[2]*sy);
  const f = norm3(-srFlat[0]*sy + sfFlat[0]*cy, 0, -srFlat[2]*sy + sfFlat[2]*cy);
  const ringR = Math.max(5.5, objRadiusForType(o) * 1.05);
  const arrowL = Math.max(4.0, ringR * 0.62);
  return { o, s, ox, oy, oz, gy, sr: srFlat, sf: sfFlat, r, f, ringR, arrowL };
}

function pickGizmo3D(clientX, clientY) {
  const pose = getSelectedObjPose();
  if (!pose) return null;
  const canvas = $("#glCanvas"), rect = canvas.getBoundingClientRect();
  if (rect.width < 10 || rect.height < 10) return null;
  const mx = clientX - rect.left, my = clientY - rect.top;
  const mvp = getMvp3D(canvas);
  const gy = pose.gy + 0.28;
  const c2 = project3D([pose.ox, gy, pose.oz], mvp, rect.width, rect.height);
  if (!c2) return null;
  if (Math.hypot(mx - c2.x, my - c2.y) <= 16) return "pan";
  const dirs = [pose.sr, [-pose.sr[0],0,-pose.sr[2]], pose.sf, [-pose.sf[0],0,-pose.sf[2]]];
  for (const d of dirs) {
    const tip = project3D([pose.ox + d[0]*pose.arrowL, gy, pose.oz + d[2]*pose.arrowL], mvp, rect.width, rect.height);
    if (tip && (Math.hypot(mx - tip.x, my - tip.y) <= 16 || distPtSeg2D(mx, my, c2.x, c2.y, tip.x, tip.y) <= 12)) {
      return "pan";
    }
  }
  const knob = project3D([pose.ox + pose.f[0]*pose.ringR, gy, pose.oz + pose.f[2]*pose.ringR], mvp, rect.width, rect.height);
  if (knob && Math.hypot(mx - knob.x, my - knob.y) <= 16) return "rotate";
  const segs = 32;
  let prev = null;
  for (let i = 0; i <= segs; i++) {
    const a = (i / segs) * Math.PI * 2;
    const pt = project3D([pose.ox + Math.cos(a)*pose.ringR, gy - 0.04, pose.oz + Math.sin(a)*pose.ringR], mvp, rect.width, rect.height);
    if (prev && pt && distPtSeg2D(mx, my, prev.x, prev.y, pt.x, pt.y) <= 11) return "rotate";
    prev = pt;
  }
  return null;
}

function objBoundsForType(o) {
  const sc = Number(o.scale || 1);
  const t = o.type;
  if (t === "fachwerk_a") return { w: 16.02*sc, h: 10.50*sc, d: 11.29*sc };
  if (t === "fachwerk_b") return { w: 17.26*sc, h: 11.20*sc, d: 11.58*sc };
  if (t === "fachwerk_inn") return { w: 18.55*sc, h: 13.80*sc, d: 9.60*sc };
  if (t === "german_mod_1") return { w: 18.47*sc, h: 8.40*sc,  d: 12.28*sc };
  if (t === "german_mod_2") return { w: 14.40*sc, h: 10.40*sc, d: 13.82*sc };
  if (t === "german_mod_3") return { w: 14.81*sc, h: 8.60*sc,  d: 10.75*sc };
  if (t === "german_mod_4") return { w: 14.03*sc, h: 9.80*sc,  d: 12.90*sc };
  if (t === "oak_tall") return { w: 12.8*sc, h: 15.8*sc, d: 12.8*sc };
  if (t === "oak_spread") return { w: 13.6*sc, h: 14.0*sc, d: 13.6*sc };
  if (t === "birch") return { w: 9.6*sc, h: 15.2*sc, d: 9.6*sc };
  if (t === "beech") return { w: 12.0*sc, h: 13.0*sc, d: 12.0*sc };
  if (t === "spruce") return { w: 9.6*sc, h: 20.0*sc, d: 9.6*sc };
  if (t === "forest_strip") return { w: 28.0*sc, h: 16.5*sc, d: 4.0*sc };
  if (t === "tree") return { w: 8.8*sc, h: 8.8*sc, d: 8.8*sc };
  if (t === "grandstand") return { w: 12.0*sc, h: 10.0*sc, d: Number(o.length || 60)*sc };
  if (t === "tunnel_section") return { w: 32.0*sc, h: 8.0*sc, d: 48.0*sc };
  if (t === "arch") return { w: 32.0*sc, h: 9.5*sc, d: 3.0*sc };
  if (t === "lamp" || t === "lamp_block") return { w: 3.0*sc, h: 6.8*sc, d: 3.0*sc };
  const rad = objRadiusForType(o);
  return { w: rad*2, h: Math.max(3.5, rad*2.2), d: rad*2 };
}

function rayObbHit(eye, dir, cx, cy, cz, hx, hy, hz, r, u, f) {
  const rel = [eye[0] - cx, eye[1] - cy, eye[2] - cz];
  const axes = [r, u, f], half = [hx, hy, hz];
  let tMin = -1e18, tMax = 1e18;
  for (let i = 0; i < 3; i++) {
    const oA = dot3(rel, axes[i]);
    const dA = dot3(dir, axes[i]);
    if (Math.abs(dA) < 1e-6) {
      if (oA < -half[i] || oA > half[i]) return -1;
    } else {
      let t1 = (-half[i] - oA) / dA;
      let t2 = (half[i] - oA) / dA;
      if (t1 > t2) { const tmp = t1; t1 = t2; t2 = tmp; }
      if (t1 > tMin) tMin = t1;
      if (t2 < tMax) tMax = t2;
      if (tMin > tMax) return -1;
    }
  }
  const tEnter = tMin > 0.2 ? tMin : tMax;
  return tEnter > 0.2 ? tEnter : -1;
}

function pickObject3D(clientX, clientY) {
  const objs = state.spec?.objects || [], sl = state.spline, ns = sl.length;
  if (!ns || !objs.length) return -1;
  const ray = rayFromClient3D(clientX, clientY);
  if (!ray) return -1;
  let best = -1, bestT = 450;
  for (let i = 0; i < objs.length; i++) {
    const o = objs[i], s = sl[((parseInt(o.slice || 0) % ns) + ns) % ns];
    const acr = Number(o.across || 0), upOff = Number(o.up || 0);
    const ox = s.x + acr*s.right[0] + upOff*s.normal[0];
    let oy = s.y + acr*s.right[1] + upOff*s.normal[1];
    const oz = s.z + acr*s.right[2] + upOff*s.normal[2];
    if (o.altitude !== undefined && o.altitude !== null) {
      const alt = Number(o.altitude || 0);
      oy = o.alt_mode === "abs" ? alt : oy + alt;
    }
    const yaw = (Number(o.yaw || 0) * Math.PI) / 180, cy = Math.cos(yaw), sy = Math.sin(yaw);
    const r = norm3(s.right[0]*cy + s.fwd[0]*sy, 0, s.right[2]*cy + s.fwd[2]*sy);
    const f = norm3(-s.right[0]*sy + s.fwd[0]*cy, 0, -s.right[2]*sy + s.fwd[2]*cy);
    const b = objBoundsForType(o);
    const t = rayObbHit(ray.eye, ray.dir, ox, oy + 0.5*b.h, oz, 0.5*b.w, 0.5*b.h, 0.5*b.d, r, [0, 1, 0], f);
    if (t > 0 && t < bestT) { bestT = t; best = i; }
  }
  if (best >= 0) return best;
  // Fallback: screen-space dot check for very distant or thin objects (poles)
  const canvas = $("#glCanvas"), rect = ray.rect;
  const mx = clientX - rect.left, my = clientY - rect.top;
  const mvp = getMvp3D(canvas);
  let bestD = 24;
  for (let i = 0; i < objs.length; i++) {
    const o = objs[i], s = sl[((parseInt(o.slice || 0) % ns) + ns) % ns];
    const acr = Number(o.across || 0), upOff = Number(o.up || 0);
    const ox = s.x + acr*s.right[0] + upOff*s.normal[0];
    const gy = s.y + acr*s.right[1] + upOff*s.normal[1];
    const oz = s.z + acr*s.right[2] + upOff*s.normal[2];
    const p = project3D([ox, gy + 2.0, oz], mvp, rect.width, rect.height);
    if (!p) continue;
    const d = Math.hypot(mx - p.x, my - p.y);
    if (d < bestD) { bestD = d; best = i; }
  }
  return best;
}

function pickGizmo2D(sx, sy, mapCanvas) {
  const pose = getSelectedObjPose();
  if (!pose) return null;
  const [px, py] = w2s(pose.ox, pose.oz, mapCanvas);
  const ringPx = Math.max(22, pose.ringR * state.cam2d.scale);
  const arrowPx = Math.max(16, ringPx * 0.62);
  if (Math.hypot(sx - px, sy - py) <= 13) return "pan";
  const dirs2 = [[pose.sr[0], -pose.sr[2]], [-pose.sr[0], pose.sr[2]], [pose.sf[0], -pose.sf[2]], [-pose.sf[0], pose.sf[2]]];
  for (const [dx, dy] of dirs2) {
    const l = Math.hypot(dx, dy) || 1;
    const tx = px + (dx / l) * arrowPx, ty = py + (dy / l) * arrowPx;
    if (Math.hypot(sx - tx, sy - ty) <= 12 || distPtSeg2D(sx, sy, px, py, tx, ty) <= 9) return "pan";
  }
  const fLen = Math.hypot(pose.f[0], pose.f[2]) || 1;
  const kx = px + (pose.f[0] / fLen) * ringPx, ky = py - (pose.f[2] / fLen) * ringPx;
  if (Math.hypot(sx - kx, sy - ky) <= 13) return "rotate";
  if (Math.abs(Math.hypot(sx - px, sy - py) - ringPx) <= 8) return "rotate";
  return null;
}

function startGizmoTransform(mode, src, clientX, clientY) {
  const pose = getSelectedObjPose();
  if (!pose) return;
  let gx = pose.ox, gz = pose.oz;
  if (src === "3d") {
    const hit = rayGroundXZ(clientX, clientY, pose.gy);
    if (hit) [gx, gz] = hit;
  } else {
    const rect = mapEl.getBoundingClientRect();
    [gx, gz] = s2w(clientX - rect.left, clientY - rect.top, mapEl);
  }
  const dx = gx - pose.ox, dz = gz - pose.oz;
  const compF = dx * pose.sf[0] + dz * pose.sf[2];
  const compR = dx * pose.sr[0] + dz * pose.sr[2];
  state.gizmoMode = mode;
  state.gizmoData = {
    src, startClientX: clientX, startClientY: clientY,
    startGX: gx, startGZ: gz, objX: pose.ox, objZ: pose.oz,
    planeY: pose.gy, startYaw: Number(pose.o.yaw || 0),
    startCursorYawRad: Math.atan2(-compR, compF),
    sf: pose.sf, sr: pose.sr,
    moved: false, dragged: false, snap: JSON.stringify(state.spec),
  };
  updateHudHints(); draw3D(); drawMap();
}

function applyGizmoMove(src, clientX, clientY, shiftKey) {
  const d = state.gizmoData, mode = state.gizmoMode;
  const o = state.spec?.objects?.[state.selObj];
  if (!d || !mode || !o || d.src !== src) return;
  if (Math.hypot(clientX - d.startClientX, clientY - d.startClientY) > 10) d.dragged = true;
  let gx, gz;
  if (src === "3d") {
    const hit = rayGroundXZ(clientX, clientY, d.planeY);
    if (!hit) return;
    [gx, gz] = hit;
  } else {
    const rect = mapEl.getBoundingClientRect();
    [gx, gz] = s2w(clientX - rect.left, clientY - rect.top, mapEl);
  }
  if (!d.moved) {
    state.undoStack.push(d.snap); state.redoStack = []; d.moved = true;
  }
  if (mode === "pan") {
    const nx = d.objX + (gx - d.startGX), nz = d.objZ + (gz - d.startGZ);
    const h = nearestSlice(nx, nz), s = state.spline[h.slice];
    o.slice = h.slice; o.across = h.across; o.up = autoUpForAcross(s, h.across);
  } else if (mode === "rotate") {
    const dx = gx - d.objX, dz = gz - d.objZ;
    if (Math.hypot(dx, dz) > 0.25) {
      const compF = dx * d.sf[0] + dz * d.sf[2];
      const compR = dx * d.sr[0] + dz * d.sr[2];
      const curYawRad = Math.atan2(-compR, compF);
      let deg = d.startYaw + ((curYawRad - d.startCursorYawRad) * 180) / Math.PI;
      deg = ((deg % 360) + 360) % 360;
      o.yaw = shiftKey ? Math.round(deg / 15) * 15 % 360 : Math.round(deg);
    }
  }
  rebuild3D(); drawMap(); drawElev(); updateHudHints();
}

function stopGizmoTransform() {
  const had = !!state.gizmoMode;
  state.gizmoMode = null;
  state.gizmoData = null;
  if (had) { renderSidebar(); updateHudHints(); draw3D(); drawMap(); }
}

function rayTriHit(orig, dir, v0, v1, v2) {
  const e1 = sub3(v1, v0), e2 = sub3(v2, v0);
  const h = cross3(dir, e2);
  const a = dot3(e1, h);
  if (Math.abs(a) < 1e-6) return -1;
  const f = 1.0 / a;
  const s = sub3(orig, v0);
  const u = f * dot3(s, h);
  if (u < -1e-4 || u > 1.0001) return -1;
  const q = cross3(s, e1);
  const v = f * dot3(dir, q);
  if (v < -1e-4 || u + v > 1.0001) return -1;
  const t = f * dot3(e2, q);
  return t > 0.2 ? t : -1;
}

function pick3D(clientX, clientY) {
  const sl = state.spline, ns = sl.length;
  if (!ns || !state.crossCache.length) return null;
  const canvas = $("#glCanvas"), rect = canvas.getBoundingClientRect();
  if (rect.width < 10 || rect.height < 10) return null;
  const ndcX = ((clientX - rect.left) / rect.width) * 2 - 1;
  const ndcY = 1 - ((clientY - rect.top) / rect.height) * 2;
  const fr = getCameraFrame3D();
  const tanHalf = Math.tan(fr.fovY * 0.5);
  const vx = ndcX * fr.aspect * tanHalf, vy = ndcY * tanHalf;
  const dir = norm3(
    fr.x[0]*vx + fr.y[0]*vy + fr.z[0],
    fr.x[1]*vx + fr.y[1]*vy + fr.z[1],
    fr.x[2]*vx + fr.y[2]*vy + fr.z[2]
  );
  const eye = fr.eye;
  let bestT = 1e18, bestSlice = -1, bestCol = -1;
  for (let i = 0; i < ns; i++) {
    const bd = state.sliceBounds[i];
    const ox = bd.cx - eye[0], oy = bd.cy - eye[1], oz = bd.cz - eye[2];
    const proj = ox*dir[0] + oy*dir[1] + oz*dir[2];
    if (proj < -20 || proj > bestT + 60) continue;
    const perp2 = ox*ox + oy*oy + oz*oz - proj*proj;
    if (perp2 > bd.r2 + 9.0) continue;
    const p0 = state.crossCache[i], p1 = state.crossCache[(i + 1) % ns];
    const nCols = p0.length, nQuads = nCols - 1, cOff = (nCols === 15) ? 2 : 0;
    for (let c = 0; c < nQuads; c++) {
      const t1 = rayTriHit(eye, dir, p1[c], p1[c+1], p0[c+1]);
      if (t1 > 0 && t1 < bestT) { bestT = t1; bestSlice = i; bestCol = c; }
      const t2 = rayTriHit(eye, dir, p1[c], p0[c+1], p0[c]);
      if (t2 > 0 && t2 < bestT) { bestT = t2; bestSlice = i; bestCol = c; }
    }
  }
  if (bestSlice < 0) return null;
  const pos = add3(eye, scale3(dir, bestT));
  const s = sl[bestSlice];
  const rel = [pos[0]-s.x, pos[1]-s.y, pos[2]-s.z];
  const across = Math.round(dot3(rel, s.right) * 10) / 10;
  const up = Math.round(dot3(rel, s.normal) * 10) / 10;
  const cOff = (state.crossCache[bestSlice].length === 15) ? 2 : 0;
  const mc = bestCol - cOff;
  const surface = (mc >= 3 && mc <= 6) ? "road_tex"
    : (mc === 2 || mc === 7) ? "verge_tex"
    : (mc === 1 || mc === 8) ? "wall_tex" : "outer_tex";
  return { slice: bestSlice, col: bestCol, t: bestT, pos, across, up, surface };
}

function sculptModeColor(mode) {
  if (mode === "raise" || mode === "widen") return [0.22, 0.95, 0.72];
  if (mode === "lower" || mode === "narrow") return [1.0, 0.45, 0.28];
  if (mode === "jump") return [1.0, 0.68, 0.18];
  if (mode === "reset") return [0.78, 0.88, 1.0];
  return [1.0, 0.80, 0.24];
}

function computeSculptPreview(centerSlice) {
  const sl = state.spline, ns = sl.length;
  if (!ns || centerSlice < 0) return [];
  const mode = state.sculptMode;
  const str = Number(state.sculptStrength || 1.0);
  const out = [];
  if (mode === "jump") {
    const jl = Math.max(6, parseInt(state.jumpLength || 18));
    const jh = Number(state.jumpHeight || 4.5);
    const ratio = Math.max(0.25, Math.min(0.85, Number(state.jumpRatio || 0.65)));
    for (let k = 0; k <= jl; k++) {
      const idx = (centerSlice + k) % ns;
      const o = sl[idx];
      const u = k / jl;
      const dy = u <= ratio
        ? jh * Math.pow(Math.sin(0.5 * Math.PI * (u / ratio)), 2)
        : jh * Math.pow(Math.cos(0.5 * Math.PI * ((u - ratio) / (1 - ratio))), 2);
      const nextSl = { ...o, y: o.y + dy };
      out.push({ idx, origSl: o, nextSl, origPts: state.crossCache[idx], nextPts: crossPts(nextSl) });
    }
    return out;
  }
  const r = Math.max(4, parseInt(state.sculptRadius || 18));
  const targetY = sl[((centerSlice % ns) + ns) % ns].y;
  const sm = mode === "reset" ? sculptMap() : null;
  for (let k = -r; k <= r; k++) {
    const idx = ((centerSlice + k) % ns + ns) % ns;
    const o = sl[idx];
    const w = 0.5 * (1 + Math.cos(Math.PI * Math.abs(k) / Math.max(1, r)));
    let ny = o.y, nb = o.bank_deg, nrh = o.road_half, nwh = o.wall_height;
    if (mode === "raise") ny += 2.5 * str * w;
    else if (mode === "lower") ny -= 2.5 * str * w;
    else if (mode === "tilt_l") nb = Math.max(-18, Math.min(18, nb - 4.5 * str * w));
    else if (mode === "tilt_r") nb = Math.max(-18, Math.min(18, nb + 4.5 * str * w));
    else if (mode === "widen") nrh = Math.max(5, Math.min(16, nrh + 1.8 * str * w));
    else if (mode === "narrow") nrh = Math.max(5, Math.min(16, nrh - 1.8 * str * w));
    else if (mode === "flatten") ny = o.y + (targetY - o.y) * Math.min(1, 0.85 * w * str);
    else if (mode === "smooth") {
      let sum = 0, cnt = 0;
      for (let j = -4; j <= 4; j++) { sum += sl[((idx + j) % ns + ns) % ns].y; cnt++; }
      ny = o.y + ((sum / cnt) - o.y) * Math.min(1, 0.9 * w * str);
    } else if (mode === "reset") {
      const rec = sm.get(idx);
      if (rec) {
        ny -= rec.dy * w;
        nb -= rec.dbank * w;
        nrh -= rec.droad * w;
        nwh -= rec.dwall * w;
      }
    }
    const bank = (nb * Math.PI) / 180;
    const fr = cross3([0, 1, 0], o.fwd);
    const flatR = norm3(fr[0], fr[1], fr[2]);
    const u0 = cross3(o.fwd, flatR);
    const up0 = norm3(u0[0], u0[1], u0[2]);
    const cb = Math.cos(bank), sb = Math.sin(bank);
    const right = norm3(cb*flatR[0]+sb*up0[0], cb*flatR[1]+sb*up0[1], cb*flatR[2]+sb*up0[2]);
    const normal = norm3(-sb*flatR[0]+cb*up0[0], -sb*flatR[1]+cb*up0[1], -sb*flatR[2]+cb*up0[2]);
    const nextSl = {
      ...o, y: ny, bank_deg: nb, road_half: nrh, wall_height: Math.max(1.1, nwh),
      lw: nrh + Math.max(1, o.verge_left), rw: nrh + Math.max(1, o.verge_right),
      right, normal,
    };
    out.push({ idx, origSl: o, nextSl, origPts: state.crossCache[idx], nextPts: crossPts(nextSl) });
  }
  return out;
}

function drawOverlayArray(arr, opts = {}) {
  if (!arr || !arr.length) return;
  if (!glOverlayBuf) glOverlayBuf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, glOverlayBuf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.DYNAMIC_DRAW);
  gl.vertexAttribPointer(glLoc.aPos, 3, gl.FLOAT, false, 32, 0);
  gl.vertexAttribPointer(glLoc.aUv, 2, gl.FLOAT, false, 32, 12);
  gl.vertexAttribPointer(glLoc.aNrm, 3, gl.FLOAT, false, 32, 20);
  const rec = opts.rec || null;
  if (rec && rec.ready) {
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, rec.tex);
    gl.uniform1f(glLoc.uUseTex, 1.0);
    gl.uniform1f(glLoc.uCutout, rec.cutout ? 1.0 : 0.0);
  } else {
    gl.uniform1f(glLoc.uUseTex, 0.0);
    gl.uniform1f(glLoc.uCutout, 0.0);
  }
  const t = opts.tint || [1, 1, 1];
  gl.uniform3f(glLoc.uTint, t[0], t[1], t[2]);
  gl.uniform1f(glLoc.uAlpha, opts.alpha ?? 1.0);
  gl.uniform1f(glLoc.uUnlit, opts.unlit ?? 0.0);
  gl.drawArrays(gl.TRIANGLES, 0, arr.length / 8);
}

function drawBrushOverlay3D() {
  const sl = state.spline, ns = sl.length;
  if (!ns || !state.assets) return;
  const tmap = state.assets.themeMap;
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  gl.enable(gl.POLYGON_OFFSET_FILL);
  gl.polygonOffset(-2.0, -2.0);
  gl.depthMask(false);

  // Subtle selected CP golden pillar
  if (state.cpSlices[state.selCp] !== undefined) {
    const cs = sl[state.cpSlices[state.selCp]];
    const cpArr = [];
    pushBox(cpArr, cs.x, cs.y, cs.z, 0.7, 11, 0.7, cs.right, [0,1,0], cs.fwd);
    drawOverlayArray(cpArr, { tint: [1.0, 0.78, 0.22], alpha: 0.75, unlit: 0.35 });
  }

  if (state.hoverSlice >= 0) {
    const hs = ((Math.round(state.hoverSlice) % ns) + ns) % ns;

    if (state.tool === "paint") {
      const half = Math.floor(state.brushSize / 2);
      const effTarget = state.brushTarget === "auto" ? (state.hoverSurface || "road_tex") : state.brushTarget;
      const nCols = state.crossCache.length ? state.crossCache[0].length : 11;
      const nQuads = nCols - 1, cOff = (nCols === 15) ? 2 : 0;
      let cols = Array.from({ length: nQuads }, (_, i) => i);
      let outlineCol = [0.25, 0.95, 1.0];
      if (state.brushMode === "marker") {
        cols = [1 + cOff, 8 + cOff];
        outlineCol = state.brushMarker ? [1.0, 0.35, 0.35] : [0.78, 0.84, 0.92];
      } else if (state.brushMode === "tex") {
        outlineCol = [0.95, 0.45, 1.0];
        if (effTarget === "road_tex") cols = [3+cOff,4+cOff,5+cOff,6+cOff];
        else if (effTarget === "verge_tex") cols = [2+cOff,7+cOff];
        else if (effTarget === "wall_tex") cols = [1+cOff,8+cOff];
        else cols = cols.filter(c => (c - cOff) <= 0 || (c - cOff) >= 9);
      }
      const pBuckets = {};
      const pBucket = (url, cutout = false) => {
        const k = url + (cutout ? "|c" : "");
        if (!pBuckets[k]) pBuckets[k] = { url, cutout, data: [] };
        return pBuckets[k].data;
      };
      const liftPt = (pt, nrm, amt) => [pt[0]+nrm[0]*amt, pt[1]+nrm[1]*amt, pt[2]+nrm[2]*amt];
      const outlineArr = [];
      const edgeRuns = [];
      if (state.brushMode === "theme" || state.brushMode === "style") edgeRuns.push([0, nQuads]);
      else if (state.brushMode === "marker") { edgeRuns.push([1+cOff, 2+cOff]); edgeRuns.push([8+cOff, 9+cOff]); }
      else if (effTarget === "road_tex") edgeRuns.push([3+cOff, 7+cOff]);
      else if (effTarget === "verge_tex") { edgeRuns.push([2+cOff, 3+cOff]); edgeRuns.push([7+cOff, 8+cOff]); }
      else if (effTarget === "wall_tex") { edgeRuns.push([1+cOff, 2+cOff]); edgeRuns.push([8+cOff, 9+cOff]); }
      else { edgeRuns.push([0, 1+cOff]); edgeRuns.push([9+cOff, nQuads]); }

      const styleOv = state.brushMode === "style" ? state.brushStyle : null;
      const ptsAt = idx => styleOv ? crossPtsWithStyle(sl[idx], styleOv) : state.crossCache[idx];
      for (let k = -half; k <= half; k++) {
        const i0 = ((hs + k) % ns + ns) % ns, i1 = (i0 + 1) % ns;
        const s = sl[i0], p0 = ptsAt(i0), p1 = ptsAt(i1);
        const th = tmap[state.brushMode === "theme" ? state.brushTheme : s.theme] || tmap.alpine;
        for (const c of cols) {
          const mc = c - cOff;
          let url, u0=0,v0=1,u1=1,v1=1,u2=1,v2=0,u3=0,v3=0, nrm = s.normal;
          if (state.brushMode === "tex") {
            url = assetTexUrl(state.brushTex);
            if (mc === 1) { u0=0;v0=0; u1=0;v1=1; u2=1;v2=1; u3=1;v3=0; nrm = s.right; }
            else if (mc === 8) { u0=0;v0=1; u1=0;v1=0; u2=1;v2=0; u3=1;v3=1; nrm = [-s.right[0],-s.right[1],-s.right[2]]; }
            else if (mc <= 0 || mc >= 9) { u1=3; u2=3; }
          } else if (state.brushMode === "marker") {
            url = state.brushMarker ? matUrl("wall_marker") : matUrl(th.wall);
            if (mc === 1) { u0=0;v0=0; u1=0;v1=1; u2=1;v2=1; u3=1;v3=0; nrm = s.right; }
            else { u0=0;v0=1; u1=0;v1=0; u2=1;v2=0; u3=1;v3=1; nrm = [-s.right[0],-s.right[1],-s.right[2]]; }
          } else {
            if (mc === 3) url = matUrl(th.road_l);
            else if (mc === 4) url = matUrl(th.road_cl);
            else if (mc === 5) url = matUrl(th.road_cr);
            else if (mc === 6) url = matUrl(th.road_r);
            else if (mc === 2 || mc === 7) url = matUrl(th.verge);
            else if (mc === 1) { url = matUrl(th.wall); u0=0;v0=0; u1=0;v1=1; u2=1;v2=1; u3=1;v3=0; nrm = s.right; }
            else if (mc === 8) { url = matUrl(th.wall); u0=0;v0=1; u1=0;v1=0; u2=1;v2=0; u3=1;v3=1; nrm = [-s.right[0],-s.right[1],-s.right[2]]; }
            else { url = matUrl(th.outer); u1=3; u2=3; }
          }
          const lp0a = liftPt(p0[c], nrm, 0.07), lp0b = liftPt(p0[c+1], nrm, 0.07);
          const lp1a = liftPt(p1[c], nrm, 0.07), lp1b = liftPt(p1[c+1], nrm, 0.07);
          pushQuad(pBucket(url), lp1a, lp1b, lp0b, lp0a, u0,v0, u1,v1, u2,v2, u3,v3, nrm);
        }
        // Outline border ribbons along affected edge runs
        for (const [eL, eR] of edgeRuns) {
          pushRibbonStrip(outlineArr, liftPt(p0[eL], s.normal, 0.16), liftPt(p1[eL], s.normal, 0.16), 0.24, s.normal);
          pushRibbonStrip(outlineArr, liftPt(p0[eR], s.normal, 0.16), liftPt(p1[eR], s.normal, 0.16), 0.24, s.normal);
          if (k === -half) pushRibbonStrip(outlineArr, liftPt(p0[eL], s.normal, 0.16), liftPt(p0[eR], s.normal, 0.16), 0.26, s.normal);
          if (k === half) pushRibbonStrip(outlineArr, liftPt(p1[eL], s.normal, 0.16), liftPt(p1[eR], s.normal, 0.16), 0.26, s.normal);
        }
      }
      for (const k of Object.keys(pBuckets)) {
        const bk = pBuckets[k];
        drawOverlayArray(bk.data, { rec: getGLTex(bk.url, bk.cutout), alpha: 0.92, unlit: 0.05 });
      }
      drawOverlayArray(outlineArr, { tint: outlineCol, alpha: 0.95, unlit: 1.0 });

    } else if (state.tool === "sculpt") {
      const prev = computeSculptPreview(hs);
      if (prev.length > 1) {
        const col = sculptModeColor(state.sculptMode);
        const sOff = (prev[0].nextPts.length === 15) ? 2 : 0;
        const rL = 3 + sOff, rR = 7 + sOff;
        const ghostArr = [], rimArr = [], baseArr = [], strutArr = [];
        for (let i = 0; i < prev.length - 1; i++) {
          const a = prev[i], b = prev[i + 1];
          for (let c = 2 + sOff; c <= 7 + sOff; c++) {
            pushQuad(ghostArr, b.nextPts[c], b.nextPts[c+1], a.nextPts[c+1], a.nextPts[c], 0,0, 1,0, 1,1, 0,1, a.nextSl.normal);
          }
          // Ghost rim outline
          pushRibbonStrip(rimArr, a.nextPts[rL], b.nextPts[rL], 0.24, a.nextSl.normal);
          pushRibbonStrip(rimArr, a.nextPts[rR], b.nextPts[rR], 0.24, a.nextSl.normal);
          // Ground footprint outline
          const lift = n => [n[0]+a.origSl.normal[0]*0.15, n[1]+a.origSl.normal[1]*0.15, n[2]+a.origSl.normal[2]*0.15];
          pushRibbonStrip(baseArr, lift(a.origPts[rL]), lift(b.origPts[rL]), 0.18, a.origSl.normal);
          pushRibbonStrip(baseArr, lift(a.origPts[rR]), lift(b.origPts[rR]), 0.18, a.origSl.normal);
          // Vertical delta struts every 2 slices
          if (i % 2 === 0 || i === prev.length - 2) {
            pushRibbonStrip(strutArr, a.origPts[rL], a.nextPts[rL], 0.10, a.origSl.fwd);
            pushRibbonStrip(strutArr, a.origPts[rR], a.nextPts[rR], 0.10, a.origSl.fwd);
          }
        }
        const fA = prev[0], fB = prev[prev.length - 1];
        pushRibbonStrip(rimArr, fA.nextPts[rL], fA.nextPts[rR], 0.24, fA.nextSl.normal);
        pushRibbonStrip(rimArr, fB.nextPts[rL], fB.nextPts[rR], 0.24, fB.nextSl.normal);
        const mid = prev[Math.floor(prev.length / 2)];
        pushRibbonStrip(rimArr, mid.nextPts[rL], mid.nextPts[rR], 0.30, mid.nextSl.normal);
        drawOverlayArray(ghostArr, { tint: col, alpha: 0.48, unlit: 0.25 });
        drawOverlayArray(baseArr, { tint: [1, 1, 1], alpha: 0.55, unlit: 1.0 });
        drawOverlayArray(strutArr, { tint: col, alpha: 0.78, unlit: 1.0 });
        drawOverlayArray(rimArr, { tint: col, alpha: 0.96, unlit: 1.0 });
      }

    } else if (state.tool === "obj") {
      const ghostObj = buildPlaceObjectSpec(hs, state.hoverAcross, state.hoverSource === "3d" ? state.hoverUp : null);
      const oBuckets = {};
      const oBucket = (url, cutout = false) => {
        const k = url + (cutout ? "|c" : "");
        if (!oBuckets[k]) oBuckets[k] = { url, cutout, data: [] };
        return oBuckets[k].data;
      };
      gl.depthMask(true);
      const info = emitObject3D(oBucket, ghostObj, sl, ns);
      for (const k of Object.keys(oBuckets)) {
        const bk = oBuckets[k];
        drawOverlayArray(bk.data, { rec: getGLTex(bk.url, bk.cutout), alpha: 0.75, tint: [0.88, 1.06, 1.16], unlit: 0.15 });
      }
      gl.depthMask(false);
      const ringArr = [];
      const rad = objRadiusForType(ghostObj);
      pushRing3D(ringArr, info.gx, info.gy + 0.14, info.gz, rad, info.r, [0,1,0], info.f, 0.20);
      if (Math.abs(info.oy - info.gy) > 0.5) {
        // Crossed vertical altitude tether + upper altitude ring
        pushRibbonStrip(ringArr, [info.gx, info.gy + 0.14, info.gz], [info.ox, info.oy, info.oz], 0.16, info.r);
        pushRibbonStrip(ringArr, [info.gx, info.gy + 0.14, info.gz], [info.ox, info.oy, info.oz], 0.16, info.f);
        pushRing3D(ringArr, info.ox, info.oy, info.oz, rad, info.r, [0,1,0], info.f, 0.18);
      }
      drawOverlayArray(ringArr, { tint: [0.28, 0.95, 1.0], alpha: 0.95, unlit: 1.0 });

    } else if (state.tool === "addcp") {
      const s = sl[hs];
      const aOff = (state.crossCache[hs].length === 15) ? 2 : 0;
      const cpArr = [];
      pushBox(cpArr, s.x, s.y, s.z, 0.9, 13, 0.9, s.right, [0,1,0], s.fwd);
      pushRibbonStrip(cpArr, state.crossCache[hs][3 + aOff], state.crossCache[hs][7 + aOff], 0.30, s.normal);
      drawOverlayArray(cpArr, { tint: [1.0, 0.82, 0.22], alpha: 0.92, unlit: 0.8 });
    }
  }

  gl.depthMask(true);
  gl.disable(gl.POLYGON_OFFSET_FILL);
  gl.disable(gl.BLEND);
  gl.uniform1f(glLoc.uAlpha, 1.0);
  gl.uniform1f(glLoc.uUnlit, 0.0);
}

function drawObjectGizmo3D() {
  const pose = getSelectedObjPose();
  if (!pose) return;
  const { ox, gy, oz, sr, sf, f, ringR, arrowL } = pose;
  const yRing = gy + 0.24, yArrow = gy + 0.28;
  const panActive = state.gizmoMode === "pan", panHov = state.gizmoHover === "pan";
  const rotActive = state.gizmoMode === "rotate", rotHov = state.gizmoHover === "rotate";
  const panCol = panActive ? [1.0, 0.90, 0.25] : (panHov ? [0.35, 1.0, 0.65] : [0.22, 0.92, 1.0]);
  const rotCol = rotActive ? [1.0, 0.96, 0.60] : (rotHov ? [1.0, 0.88, 0.35] : [1.0, 0.65, 0.18]);
  const up = [0, 1, 0];

  gl.disable(gl.DEPTH_TEST);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  gl.depthMask(false);

  // 2D ground rotation ring (flat circular ribbon)
  const ringArr = [], segs = 36, halfW = rotActive || rotHov ? 0.34 : 0.24;
  for (let i = 0; i < segs; i++) {
    const a0 = (i / segs) * Math.PI * 2, a1 = ((i + 1) / segs) * Math.PI * 2;
    const c0 = Math.cos(a0), s0 = Math.sin(a0), c1 = Math.cos(a1), s1 = Math.sin(a1);
    const ri = ringR - halfW, ro = ringR + halfW;
    pushQuad(ringArr,
      [ox + c0*ri, yRing, oz + s0*ri], [ox + c0*ro, yRing, oz + s0*ro],
      [ox + c1*ro, yRing, oz + s1*ro], [ox + c1*ri, yRing, oz + s1*ri],
      0,0,1,0,1,1,0,1, up);
  }
  // 8 subtle compass ticks
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2, ca = Math.cos(a), sa = Math.sin(a), pa = -sa, pb = ca;
    const ti = ringR - 0.55, to = ringR + 0.55, hw = 0.12;
    pushQuad(ringArr,
      [ox + ca*ti - pa*hw, yRing+0.01, oz + sa*ti - pb*hw], [ox + ca*ti + pa*hw, yRing+0.01, oz + sa*ti + pb*hw],
      [ox + ca*to + pa*hw, yRing+0.01, oz + sa*to + pb*hw], [ox + ca*to - pa*hw, yRing+0.01, oz + sa*to - pb*hw],
      0,0,1,0,1,1,0,1, up);
  }
  // Thin facing pointer from center to rotation knob
  const rSide = [-f[2], 0, f[0]], pw = 0.14;
  pushQuad(ringArr,
    [ox - rSide[0]*pw, yRing+0.02, oz - rSide[2]*pw], [ox + rSide[0]*pw, yRing+0.02, oz + rSide[2]*pw],
    [ox + f[0]*ringR + rSide[0]*pw, yRing+0.02, oz + f[2]*ringR + rSide[2]*pw],
    [ox + f[0]*ringR - rSide[0]*pw, yRing+0.02, oz + f[2]*ringR - rSide[2]*pw],
    0,0,1,0,1,1,0,1, up);
  drawOverlayArray(ringArr, { tint: rotCol, alpha: rotActive ? 0.98 : 0.86, unlit: 1.0 });

  // Prominent facing rotation knob on top of the ring
  const knobArr = [];
  pushBox(knobArr, ox + f[0]*ringR, yRing - 0.1, oz + f[2]*ringR, 1.45, 0.95, 1.45, rSide, up, f);
  drawOverlayArray(knobArr, { tint: rotCol, alpha: 0.98, unlit: 1.0 });

  // 4-direction pan arrows + center hub
  const panArr = [];
  const hub = 0.85;
  pushQuad(panArr,
    [ox - hub, yArrow, oz - hub], [ox + hub, yArrow, oz - hub],
    [ox + hub, yArrow, oz + hub], [ox - hub, yArrow, oz + hub],
    0,0,1,0,1,1,0,1, up);
  const dirs = [sr, [-sr[0],0,-sr[2]], sf, [-sf[0],0,-sf[2]]];
  const shaftW = panActive || panHov ? 0.44 : 0.36;
  const headW = panActive || panHov ? 1.25 : 1.08, headL = 1.45;
  const shaftEnd = Math.max(1.2, arrowL - headL);
  for (const d of dirs) {
    const p = [-d[2], 0, d[0]];
    pushQuad(panArr,
      [ox - p[0]*shaftW, yArrow, oz - p[2]*shaftW], [ox + p[0]*shaftW, yArrow, oz + p[2]*shaftW],
      [ox + d[0]*shaftEnd + p[0]*shaftW, yArrow, oz + d[2]*shaftEnd + p[2]*shaftW],
      [ox + d[0]*shaftEnd - p[0]*shaftW, yArrow, oz + d[2]*shaftEnd - p[2]*shaftW],
      0,0,1,0,1,1,0,1, up);
    // Arrowhead triangle packed as degenerate quad
    const b0 = [ox + d[0]*shaftEnd - p[0]*headW, yArrow+0.01, oz + d[2]*shaftEnd - p[2]*headW];
    const b1 = [ox + d[0]*shaftEnd + p[0]*headW, yArrow+0.01, oz + d[2]*shaftEnd + p[2]*headW];
    const tip = [ox + d[0]*arrowL, yArrow+0.01, oz + d[2]*arrowL];
    pushQuad(panArr, b0, b1, tip, tip, 0,0,1,0,1,1,0,1, up);
  }
  drawOverlayArray(panArr, { tint: panCol, alpha: panActive ? 0.98 : 0.90, unlit: 1.0 });

  gl.depthMask(true);
  gl.enable(gl.DEPTH_TEST);
  gl.disable(gl.BLEND);
  gl.uniform1f(glLoc.uAlpha, 1.0);
  gl.uniform1f(glLoc.uUnlit, 0.0);
}

function draw3D() {
  if (!gl || !glProg) return;
  const canvas = $("#glCanvas"), r = canvas.getBoundingClientRect();
  if (r.width < 10 || r.height < 10) return;
  if (canvas.width !== Math.round(r.width) || canvas.height !== Math.round(r.height)) {
    canvas.width = Math.round(r.width); canvas.height = Math.round(r.height);
  }
  gl.viewport(0, 0, canvas.width, canvas.height);

  const atmo = state.assets?.atmoColors?.[state.spec?.atmosphere] || { skyTop: [96,152,218], skyBot: [215,212,188], fog: [160,175,192], fogDens: 6 };
  gl.clearColor(atmo.skyBot[0]/255, atmo.skyBot[1]/255, atmo.skyBot[2]/255, 1);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

  const mvp = getMvp3D(canvas);
  gl.useProgram(glProg);
  gl.uniformMatrix4fv(glLoc.uMVP, false, mvp);
  gl.uniform3f(glLoc.uFogCol, atmo.fog[0]/255, atmo.fog[1]/255, atmo.fog[2]/255);
  gl.uniform1f(glLoc.uFogStart, Math.max(40, 260 - atmo.fogDens * 4));
  gl.uniform1f(glLoc.uFogEnd, Math.max(140, 560 - atmo.fogDens * 6));
  gl.uniform1f(glLoc.uAlpha, 1.0);
  gl.uniform1f(glLoc.uUnlit, 0.0);
  gl.uniform1i(glLoc.uTex, 0);
  gl.enableVertexAttribArray(glLoc.aPos);
  gl.enableVertexAttribArray(glLoc.aUv);
  gl.enableVertexAttribArray(glLoc.aNrm);

  for (const b of glBatches) {
    gl.bindBuffer(gl.ARRAY_BUFFER, b.buf);
    gl.vertexAttribPointer(glLoc.aPos, 3, gl.FLOAT, false, 32, 0);
    gl.vertexAttribPointer(glLoc.aUv, 2, gl.FLOAT, false, 32, 12);
    gl.vertexAttribPointer(glLoc.aNrm, 3, gl.FLOAT, false, 32, 20);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, b.rec.tex);
    gl.uniform1f(glLoc.uUseTex, b.rec.ready ? 1.0 : 0.0);
    gl.uniform1f(glLoc.uCutout, b.rec.cutout ? 1.0 : 0.0);
    gl.uniform3f(glLoc.uTint, b.tint[0], b.tint[1], b.tint[2]);
    gl.drawArrays(gl.TRIANGLES, 0, b.count);
  }

  drawBrushOverlay3D();
  drawObjectGizmo3D();
  $("#glSliceLbl").textContent = `Slice ${Math.round(state.camSlice)}`;
}

// 3D canvas raycasted brushes + orbit + zoom + cruise loop
let glDrag = null;
function stopSculptTimer() {
  if (glDrag && glDrag.timer) { clearInterval(glDrag.timer); glDrag.timer = null; }
  if (drag && drag.timer) { clearInterval(drag.timer); drag.timer = null; }
}
const glCanvasEl = $("#glCanvas");
glCanvasEl.addEventListener("contextmenu", e => e.preventDefault());
glCanvasEl.addEventListener("mousedown", e => {
  const ns = state.spline.length;
  if (e.button === 0 && state.gizmoMode) {
    stopGizmoTransform();
    return;
  }
  if (e.button === 0 && state.selObj >= 0 && (state.tool === "move" || state.tool === "obj")) {
    const gHit = pickGizmo3D(e.clientX, e.clientY);
    if (gHit) {
      startGizmoTransform(gHit, "3d", e.clientX, e.clientY);
      return;
    }
  }
  if (e.button === 2 || e.button === 1 || e.altKey || state.tool === "move") {
    glDrag = { kind: "orbit", x: e.clientX, y: e.clientY, yaw: state.camYaw, pitch: state.camPitch,
               clickSelect: e.button === 0 && !e.altKey && state.tool === "move" };
    return;
  }
  if (!ns || e.button !== 0) return;
  const hit = pick3D(e.clientX, e.clientY);
  if (!hit) {
    glDrag = { kind: "orbit", x: e.clientX, y: e.clientY, yaw: state.camYaw, pitch: state.camPitch };
    return;
  }
  state.hoverSlice = hit.slice; state.hoverAcross = hit.across; state.hoverUp = hit.up;
  state.hoverSurface = hit.surface; state.hoverSource = "3d";
  if (state.tool === "paint") {
    pushUndo();
    startPaintStroke();
    glDrag = { kind: "paint", moved: true };
    applyBrushAt(hit.slice, hit.surface);
    updateHudHints();
  } else if (state.tool === "sculpt") {
    pushUndo();
    if (state.sculptMode === "jump") {
      stampJumpAt(hit.slice);
    } else {
      const targetY = state.spline[hit.slice].y;
      glDrag = { kind: "sculpt", slice: hit.slice, targetY, moved: true };
      applySculptDab(hit.slice, targetY);
      glDrag.timer = setInterval(() => {
        if (!glDrag || glDrag.kind !== "sculpt") return;
        applySculptDab(glDrag.slice, glDrag.targetY);
      }, 85);
    }
  } else if (state.tool === "obj") {
    pushUndo();
    const entry = buildPlaceObjectSpec(hit.slice, hit.across, hit.up);
    (state.spec.objects || (state.spec.objects = [])).push(entry);
    state.selObj = state.spec.objects.length - 1;
    rebuild3D(); switchTab("objects"); renderAll();
    setStatus(`Stamped ${entry.type} @ s${entry.slice}`, "ok");
  } else if (state.tool === "addcp") {
    insertCpAt(hit.pos[0], hit.pos[2], hit.slice);
  }
});
glCanvasEl.addEventListener("mouseleave", () => {
  if (!glDrag) { state.hoverSlice = -1; draw3D(); drawMap(); drawElev(); }
});
window.addEventListener("mousemove", e => {
  if (state.gizmoMode && state.gizmoData && state.gizmoData.src === "3d") {
    applyGizmoMove("3d", e.clientX, e.clientY, e.shiftKey);
    return;
  }
  if (glDrag && glDrag.kind === "orbit") {
    state.camYaw = glDrag.yaw + (e.clientX - glDrag.x) * 0.008;
    state.camPitch = Math.max(-0.72, Math.min(1.25, glDrag.pitch + (e.clientY - glDrag.y) * 0.006));
    draw3D(); drawMap();
    return;
  }
  const rect = glCanvasEl.getBoundingClientRect();
  const inside = e.clientX >= rect.left && e.clientX <= rect.right && e.clientY >= rect.top && e.clientY <= rect.bottom;
  if (!inside && !glDrag) return;
  if (!state.spline.length) return;
  if (!glDrag && inside && state.selObj >= 0 && (state.tool === "move" || state.tool === "obj")) {
    const gh = pickGizmo3D(e.clientX, e.clientY);
    if (gh !== state.gizmoHover) {
      state.gizmoHover = gh;
      glCanvasEl.style.cursor = gh === "pan" ? "move" : (gh === "rotate" ? "grab" : "");
      draw3D(); drawMap();
    }
    if (gh) return;
  } else if (!glDrag && inside && state.tool === "move") {
    glCanvasEl.style.cursor = pickObject3D(e.clientX, e.clientY) >= 0 ? "pointer" : "";
  } else if (glCanvasEl.style.cursor) {
    glCanvasEl.style.cursor = "";
  }
  const hit = pick3D(e.clientX, e.clientY);
  if (hit) {
    state.hoverSlice = hit.slice; state.hoverAcross = hit.across; state.hoverUp = hit.up;
    state.hoverSurface = hit.surface; state.hoverSource = "3d";
    if (glDrag && glDrag.kind === "paint") { applyBrushAt(hit.slice, hit.surface); return; }
    if (glDrag && glDrag.kind === "sculpt") {
      if (glDrag.slice !== hit.slice) { glDrag.slice = hit.slice; applySculptDab(hit.slice, glDrag.targetY); }
      return;
    }
    if (state.tool === "paint") updateHudHints();
    draw3D(); drawMap();
    if (state.tool === "sculpt") drawElev();
  } else if (!glDrag && inside) {
    state.hoverSlice = -1;
    draw3D(); drawMap();
  }
});
window.addEventListener("mouseup", e => {
  if (state.gizmoMode && state.gizmoData && state.gizmoData.src === "3d") {
    if (state.gizmoData.dragged) stopGizmoTransform();
    return;
  }
  if (glDrag && glDrag.kind === "orbit" && glDrag.clickSelect && Math.hypot(e.clientX - glDrag.x, e.clientY - glDrag.y) < 6) {
    const idx = pickObject3D(e.clientX, e.clientY);
    if (idx >= 0) {
      state.selObj = idx;
      switchTab("objects");
      updateHudHints();
      renderAll();
    }
  }
  const hadStroke = glDrag && (glDrag.kind === "paint" || glDrag.kind === "sculpt");
  stopSculptTimer();
  endPaintStroke();
  glDrag = null;
  if (hadStroke) renderSidebar();
});
glCanvasEl.addEventListener("wheel", e => {
  e.preventDefault();
  if (e.shiftKey) {
    if (state.tool === "obj") state.placeYaw = ((state.placeYaw + (e.deltaY < 0 ? 15 : -15)) % 360 + 360) % 360;
    else if (state.tool === "paint") state.brushSize = Math.max(4, Math.min(48, state.brushSize + (e.deltaY < 0 ? 2 : -2)));
    else if (state.tool === "sculpt") state.sculptRadius = Math.max(6, Math.min(60, state.sculptRadius + (e.deltaY < 0 ? 2 : -2)));
    updateHudHints(); draw3D(); drawMap(); drawElev(); renderSidebar();
    return;
  }
  state.camDist = Math.max(6, Math.min(140, state.camDist * (e.deltaY < 0 ? 0.88 : 1.14)));
  draw3D();
});

let lastAnim = 0;
function tickCruise(ts) {
  if (state.cruise && state.spline.length) {
    const dt = lastAnim ? Math.min(0.1, (ts - lastAnim) / 1000) : 0.016;
    state.camSlice = (state.camSlice + dt * 11.0) % state.spline.length;
    $("#glSliceRange").value = Math.round(state.camSlice);
    draw3D(); drawMap();
  }
  lastAnim = ts;
  requestAnimationFrame(tickCruise);
}

// =====================================================================
// 2D Map & Elevation Strip
// =====================================================================
function fitView() {
  if (!state.spline.length) return;
  let minX = 1e9, maxX = -1e9, minZ = 1e9, maxZ = -1e9;
  for (const s of state.spline) { if (s.x < minX) minX = s.x; if (s.x > maxX) maxX = s.x; if (s.z < minZ) minZ = s.z; if (s.z > maxZ) maxZ = s.z; }
  const c = $("#map"), w = c.clientWidth || 600, h = c.clientHeight || 400;
  state.cam2d.x = 0.5 * (minX + maxX); state.cam2d.z = 0.5 * (minZ + maxZ);
  state.cam2d.scale = Math.min(w / Math.max(50, maxX - minX + 90), h / Math.max(50, maxZ - minZ + 90)) * 0.90;
  drawMap();
}
function w2s(wx, wz, c) { return [c.width*0.5 + (wx-state.cam2d.x)*state.cam2d.scale, c.height*0.5 - (wz-state.cam2d.z)*state.cam2d.scale]; }
function s2w(sx, sy, c) { return [state.cam2d.x + (sx-c.width*0.5)/state.cam2d.scale, state.cam2d.z - (sy-c.height*0.5)/state.cam2d.scale]; }
function nearestSlice(wx, wz) {
  let best = 0, bd = 1e18;
  for (let i = 0; i < state.spline.length; i++) { const s = state.spline[i], d = (s.x-wx)**2 + (s.z-wz)**2; if (d < bd) { bd = d; best = i; } }
  const s = state.spline[best];
  return { slice: best, across: Math.round(((wx-s.x)*s.rx + (wz-s.z)*s.rz)*10)/10, dist: Math.sqrt(bd) };
}

function drawMap() {
  const c = $("#map"), r = c.getBoundingClientRect();
  if (r.width < 10 || r.height < 10) return;
  if (c.width !== Math.round(r.width) || c.height !== Math.round(r.height)) { c.width = Math.round(r.width); c.height = Math.round(r.height); }
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#0d1218"; ctx.fillRect(0, 0, c.width, c.height);

  const step = state.cam2d.scale < 0.35 ? 100 : 50;
  const [wx0, wz1] = s2w(0, 0, c), [wx1, wz0] = s2w(c.width, c.height, c);
  ctx.strokeStyle = "rgba(255,255,255,0.04)"; ctx.lineWidth = 1; ctx.beginPath();
  for (let gx = Math.floor(wx0/step)*step; gx <= wx1; gx += step) { const [px] = w2s(gx,0,c); ctx.moveTo(px,0); ctx.lineTo(px,c.height); }
  for (let gz = Math.floor(wz0/step)*step; gz <= wz1; gz += step) { const [,py] = w2s(0,gz,c); ctx.moveTo(0,py); ctx.lineTo(c.width,py); }
  ctx.stroke();

  const sl = state.spline, ns = sl.length; if (!ns) return;
  const tc = state.assets?.themeColors || {};
  const tightSet = new Set(state.diag.tight), steepSet = new Set(state.diag.steep), hitSet = new Set(state.diag.selfHits);

  for (let i = 0; i < ns; i++) {
    const a = sl[i], b = sl[(i+1)%ns];
    let fill = tc[a.theme] || "#4a8a58";
    if (a.road_tex) fill = "#c586ff";
    if (state.overlay === "speeds") {
      const t = Math.max(0, Math.min(1, ((state.speeds[i]||50)-22)/55));
      fill = `rgb(${Math.round(220*(1-t)+55*t)},${Math.round(70*(1-t)+200*t)},${Math.round(68*(1-t)+115*t)})`;
    } else if (state.overlay === "warnings") {
      fill = hitSet.has(i) ? "#ff3864" : (tightSet.has(i) ? "#ff9933" : (steepSet.has(i) ? "#ffe042" : "#384658"));
    } else if (a.jump_marker) fill = "#f2b838";
    const p0 = w2s(a.x-a.rx*a.road_half, a.z-a.rz*a.road_half, c), p1 = w2s(a.x+a.rx*a.road_half, a.z+a.rz*a.road_half, c);
    const p2 = w2s(b.x+b.rx*b.road_half, b.z+b.rz*b.road_half, c), p3 = w2s(b.x-b.rx*b.road_half, b.z-b.rz*b.road_half, c);
    ctx.fillStyle = fill; ctx.beginPath(); ctx.moveTo(p0[0],p0[1]); ctx.lineTo(p1[0],p1[1]); ctx.lineTo(p2[0],p2[1]); ctx.lineTo(p3[0],p3[1]); ctx.closePath(); ctx.fill();
  }
  for (let i = 0; i < ns; i++) {
    const a = sl[i], b = sl[(i+1)%ns];
    const mk = a.marker_l || a.marker_r;
    ctx.strokeStyle = mk ? "#ff5c5c" : (a.style === "vista" ? "#6ce5ff" : (a.style === "bridge" ? "#d0a8ff" : "rgba(210,222,238,0.6)"));
    ctx.lineWidth = mk ? 2.0 : 1.1;
    for (const side of [-1, 1]) {
      const m0 = side*(side<0?a.lw:a.rw), m1 = side*(side<0?b.lw:b.rw);
      const q0 = w2s(a.x+a.rx*m0, a.z+a.rz*m0, c), q1 = w2s(b.x+b.rx*m1, b.z+b.rz*m1, c);
      ctx.beginPath(); ctx.moveTo(q0[0],q0[1]); ctx.lineTo(q1[0],q1[1]); ctx.stroke();
    }
  }
  // Auto-trees preview
  const auto = state.spec.auto_objects || {};
  if (state.showAutoObjs && auto.trees) {
    const stepT = Math.max(2, parseInt(auto.tree_step||14)), off = Number(auto.tree_offset||4.5);
    ctx.fillStyle = "rgba(80,210,110,0.3)";
    for (let s = 6; s < ns-6; s += stepT) {
      for (const [ss, lat] of [[sl[s], -(sl[s].lw+off)], [sl[(s+Math.floor(stepT/2))%ns], sl[(s+Math.floor(stepT/2))%ns].rw+off]]) {
        const [px, py] = w2s(ss.x+ss.rx*lat, ss.z+ss.rz*lat, c);
        ctx.beginPath(); ctx.arc(px, py, 2.2, 0, Math.PI*2); ctx.fill();
      }
    }
  }
  // Live brush previews on 2D map
  if (state.hoverSlice >= 0) {
    const hs = ((Math.round(state.hoverSlice) % ns) + ns) % ns;
    const drawBand = (iStart, count, halfWFn, fillCol, strokeCol, labelTxt) => {
      const leftPts = [], rightPts = [];
      for (let k = 0; k <= count; k++) {
        const s = sl[((iStart + k) % ns + ns) % ns];
        const [wl, wr] = halfWFn(s);
        leftPts.push(w2s(s.x - s.rx * wl, s.z - s.rz * wl, c));
        rightPts.push(w2s(s.x + s.rx * wr, s.z + s.rz * wr, c));
      }
      ctx.beginPath();
      leftPts.forEach((p, idx) => idx ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]));
      for (let idx = rightPts.length - 1; idx >= 0; idx--) ctx.lineTo(rightPts[idx][0], rightPts[idx][1]);
      ctx.closePath();
      ctx.fillStyle = fillCol; ctx.fill();
      ctx.strokeStyle = strokeCol; ctx.lineWidth = 2.2; ctx.stroke();
      const mid = sl[((iStart + Math.floor(count / 2)) % ns + ns) % ns];
      const [lx, ly] = w2s(mid.x, mid.z, c);
      ctx.font = "bold 11px system-ui,sans-serif";
      const tw = ctx.measureText(labelTxt).width;
      ctx.fillStyle = "rgba(8,12,18,0.86)"; ctx.fillRect(lx - tw*0.5 - 5, ly - 24, tw + 10, 17);
      ctx.strokeStyle = strokeCol; ctx.lineWidth = 1; ctx.strokeRect(lx - tw*0.5 - 5, ly - 24, tw + 10, 17);
      ctx.fillStyle = "#fff"; ctx.fillText(labelTxt, lx - tw*0.5, ly - 12);
    };
    if (state.tool === "paint") {
      const half = Math.floor(state.brushSize / 2);
      const effT = state.brushTarget === "auto" ? (state.hoverSurface || "road_tex") : state.brushTarget;
      const strokeC = state.brushMode === "tex" ? "#f274ff" : (state.brushMode === "marker" ? (state.brushMarker ? "#ff5a5a" : "#cfd8e4") : "#48e5ff");
      const fillC = state.brushMode === "tex" ? "rgba(242,116,255,0.28)" : (state.brushMode === "marker" ? "rgba(255,90,90,0.26)" : "rgba(72,229,255,0.24)");
      const lbl = state.brushMode === "theme" ? `Theme: ${state.brushTheme} (s${((hs-half)%ns+ns)%ns}–${(hs+half)%ns})`
        : state.brushMode === "style" ? `Style: ${state.brushStyle}`
        : state.brushMode === "marker" ? `Marker ${state.brushMarker ? "ON" : "OFF"}`
        : `${SURF_LABELS[effT] || "Road"}: ${state.brushTex.split("/").pop().replace(/_diff_2k/,"")}`;
      const wFn = s => (effT === "road_tex" && state.brushMode === "tex") ? [s.road_half, s.road_half]
        : (state.brushMode === "theme" || state.brushMode === "style") ? [s.lw + 4, s.rw + 4] : [s.lw + 1.5, s.rw + 1.5];
      drawBand(hs - half, half * 2, wFn, fillC, strokeC, lbl);
    } else if (state.tool === "sculpt") {
      const sb = SCULPT_BRUSHES.find(b => b.id === state.sculptMode) || SCULPT_BRUSHES[0];
      if (state.sculptMode === "jump") {
        const jl = Math.max(6, parseInt(state.jumpLength || 18));
        drawBand(hs, jl, s => [s.road_half + 1, s.road_half + 1], "rgba(255,174,46,0.28)", "#ffae2e", `Jump (+${state.jumpHeight}m, len ${jl})`);
      } else {
        const rad = Math.max(4, parseInt(state.sculptRadius || 18));
        drawBand(hs - rad, rad * 2, s => [s.road_half + 2.5, s.road_half + 2.5], "rgba(56,242,184,0.18)", sb.col, `${sb.label} (r=${rad})`);
        const sc = sl[hs];
        const [a0x, a0y] = w2s(sc.x - sc.rx*(sc.road_half+3), sc.z - sc.rz*(sc.road_half+3), c);
        const [a1x, a1y] = w2s(sc.x + sc.rx*(sc.road_half+3), sc.z + sc.rz*(sc.road_half+3), c);
        ctx.strokeStyle = sb.col; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(a0x, a0y); ctx.lineTo(a1x, a1y); ctx.stroke();
      }
    } else if (state.tool === "obj") {
      const go = buildPlaceObjectSpec(hs, state.hoverAcross, null);
      const s = sl[hs];
      const wx = s.x + s.rx * go.across, wz = s.z + s.rz * go.across;
      const [px, py] = w2s(wx, wz, c);
      const radPx = Math.max(6, objRadiusForType(go) * state.cam2d.scale);
      const yaw = (go.yaw * Math.PI) / 180;
      const fx = -s.rx * Math.sin(yaw) + s.fx * Math.cos(yaw);
      const fz = -s.rz * Math.sin(yaw) + s.fz * Math.cos(yaw);
      ctx.fillStyle = "rgba(72,229,255,0.26)"; ctx.beginPath(); ctx.arc(px, py, radPx, 0, Math.PI*2); ctx.fill();
      ctx.strokeStyle = "#48e5ff"; ctx.lineWidth = 2; ctx.stroke();
      const [ax, ay] = w2s(wx + fx * (objRadiusForType(go) + 3.5), wz + fz * (objRadiusForType(go) + 3.5), c);
      ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(ax, ay); ctx.stroke();
      const altB = formatAltBadge(go);
      const lbl = `${go.type}${altB ? " • " + altB : ""} • yaw ${go.yaw}°`;
      ctx.font = "bold 11px system-ui,sans-serif"; const tw = ctx.measureText(lbl).width;
      ctx.fillStyle = "rgba(8,12,18,0.86)"; ctx.fillRect(px - tw*0.5 - 5, py - radPx - 22, tw + 10, 17);
      ctx.strokeStyle = "#48e5ff"; ctx.lineWidth = 1; ctx.strokeRect(px - tw*0.5 - 5, py - radPx - 22, tw + 10, 17);
      ctx.fillStyle = "#fff"; ctx.fillText(lbl, px - tw*0.5, py - radPx - 10);
    } else if (state.tool === "addcp") {
      const s = sl[hs], [px, py] = w2s(s.x, s.z, c);
      ctx.strokeStyle = "#f5c842"; ctx.lineWidth = 2.2;
      ctx.beginPath(); ctx.arc(px, py, 9, 0, Math.PI*2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(px-13, py); ctx.lineTo(px+13, py); ctx.moveTo(px, py-13); ctx.lineTo(px, py+13); ctx.stroke();
    }
  }
  // Live 3D camera frustum indicator
  const cam = getCamera3D();
  const [cpx, cpy] = w2s(cam.eye[0], cam.eye[2], c), [tpx, tpy] = w2s(cam.tgt[0], cam.tgt[2], c);
  ctx.strokeStyle = "#48e5ff"; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(cpx, cpy); ctx.lineTo(tpx, tpy); ctx.stroke();
  ctx.fillStyle = "#48e5ff"; ctx.beginPath(); ctx.arc(cpx, cpy, 4.5, 0, Math.PI*2); ctx.fill();

  // Objects
  (state.spec.objects || []).forEach((o, idx) => {
    const s = sl[((parseInt(o.slice||0)%ns)+ns)%ns], acr = Number(o.across||0);
    const [px, py] = w2s(s.x+s.rx*acr, s.z+s.rz*acr, c), sel = idx === state.selObj;
    ctx.fillStyle = OBJ_COLORS[o.type] || "#ddd";
    ctx.beginPath(); ctx.arc(px, py, sel?7:4.8, 0, Math.PI*2); ctx.fill();
    ctx.strokeStyle = sel ? "#4aa8ff" : "#111"; ctx.lineWidth = sel?2.2:1.3; ctx.stroke();
    const ab = formatAltBadge(o);
    if (ab) {
      ctx.font = "bold 9.5px system-ui,sans-serif";
      ctx.fillStyle = "rgba(8,14,22,0.82)"; ctx.fillRect(px + 7, py - 9, ctx.measureText(ab).width + 6, 13);
      ctx.fillStyle = "#8ce4ff"; ctx.fillText(ab, px + 10, py + 1);
    }
  });
  // Jumps
  (state.spec.jumps || []).forEach((j, idx) => {
    const s = sl[((parseInt(j.slice||0)%ns)+ns)%ns], [px, py] = w2s(s.x, s.z, c);
    ctx.fillStyle = idx === state.selJump ? "#fff" : "#f5b942";
    ctx.fillRect(px-5, py-5, 10, 10);
    ctx.strokeStyle = "#111"; ctx.lineWidth = 1.5; ctx.strokeRect(px-5, py-5, 10, 10);
  });
  // Control points
  state.spec.control_points.forEach((cp, idx) => {
    const [px, py] = w2s(cp.x, cp.z, c), sel = idx === state.selCp;
    ctx.fillStyle = sel ? "#4aa8ff" : "#f5b942";
    ctx.beginPath(); ctx.arc(px, py, sel?7.5:5.5, 0, Math.PI*2); ctx.fill();
    ctx.strokeStyle = "#09131e"; ctx.lineWidth = 2; ctx.stroke();
    ctx.fillStyle = "#fff"; ctx.font = "bold 10px system-ui,sans-serif"; ctx.fillText(String(idx), px+8, py+3);
  });

  // Selected object 4-direction pan arrows & 2D ground rotation ring
  const pose = getSelectedObjPose();
  if (pose) {
    const [px, py] = w2s(pose.ox, pose.oz, c);
    const ringPx = Math.max(22, pose.ringR * state.cam2d.scale);
    const arrowPx = Math.max(16, ringPx * 0.62);
    const panActive = state.gizmoMode === "pan", panHov = state.gizmoHover === "pan";
    const rotActive = state.gizmoMode === "rotate", rotHov = state.gizmoHover === "rotate";
    const panCol = panActive ? "#ffe640" : (panHov ? "#59ffa6" : "#38ebff");
    const rotCol = rotActive ? "#fff599" : (rotHov ? "#ffe059" : "#ffa62e");
    // 2D rotation circle
    ctx.strokeStyle = rotCol; ctx.lineWidth = rotActive || rotHov ? 3.0 : 2.2;
    ctx.beginPath(); ctx.arc(px, py, ringPx, 0, Math.PI * 2); ctx.stroke();
    // Facing yaw pointer + knob
    const fLen = Math.hypot(pose.f[0], pose.f[2]) || 1;
    const kx = px + (pose.f[0] / fLen) * ringPx, ky = py - (pose.f[2] / fLen) * ringPx;
    ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(kx, ky); ctx.stroke();
    ctx.fillStyle = rotCol; ctx.beginPath(); ctx.arc(kx, ky, 6.2, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "#111"; ctx.lineWidth = 1.5; ctx.stroke();
    // 4-direction pan arrows
    ctx.strokeStyle = panCol; ctx.fillStyle = panCol; ctx.lineWidth = panActive || panHov ? 3.0 : 2.3;
    const dirs2 = [[pose.sr[0], -pose.sr[2]], [-pose.sr[0], pose.sr[2]], [pose.sf[0], -pose.sf[2]], [-pose.sf[0], pose.sf[2]]];
    for (const [dx, dy] of dirs2) {
      const l = Math.hypot(dx, dy) || 1, ux = dx / l, uy = dy / l;
      const tx = px + ux * arrowPx, ty = py + uy * arrowPx;
      ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(tx, ty); ctx.stroke();
      const bx = tx - ux * 6.5, by = ty - uy * 6.5;
      ctx.beginPath(); ctx.moveTo(tx, ty);
      ctx.lineTo(bx - uy * 4.5, by + ux * 4.5);
      ctx.lineTo(bx + uy * 4.5, by - ux * 4.5);
      ctx.closePath(); ctx.fill();
    }
  }
}

function elevMetrics() {
  const c = $("#elev"), sl = state.spline, ns = sl.length;
  const ys = sl.map(s => s.y);
  if (ns) {
    for (const o of (state.spec?.objects || [])) {
      if (o.altitude !== undefined && o.altitude !== null) {
        ys.push(objWorldY(o, sl[((parseInt(o.slice||0)%ns)+ns)%ns]));
      }
    }
    if (state.tool === "obj" && state.hoverSlice >= 0) {
      const go = buildPlaceObjectSpec(state.hoverSlice, state.hoverAcross, null);
      if (go.altitude !== undefined) ys.push(objWorldY(go, sl[((Math.round(state.hoverSlice)%ns)+ns)%ns]));
    }
  }
  return { w: c.width, h: c.height, minY: Math.min(-4, ...ys)-2, maxY: Math.max(12, ...ys)+8, padX: 24, padTop: 32, padBot: 16 };
}
function drawElev() {
  const c = $("#elev"), r = c.getBoundingClientRect();
  if (r.width < 10 || r.height < 10) return;
  if (c.width !== Math.round(r.width) || c.height !== Math.round(r.height)) { c.width = Math.round(r.width); c.height = Math.round(r.height); }
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#10161e"; ctx.fillRect(0, 0, c.width, c.height);
  const sl = state.spline, ns = sl.length; if (!ns) return;
  const m = elevMetrics();
  const sx = i => m.padX + (i/Math.max(1,ns-1))*(m.w-m.padX*2);
  const sy = y => m.h - m.padBot - ((y-m.minY)/Math.max(1,m.maxY-m.minY))*(m.h-m.padTop-m.padBot);
  const midY = (m.padTop + m.h - m.padBot)*0.52, sb = b => midY - (b/20)*40;

  ctx.strokeStyle = "rgba(255,255,255,0.1)"; ctx.beginPath(); ctx.moveTo(m.padX, sy(0)); ctx.lineTo(m.w-m.padX, sy(0)); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(sx(0), m.h-m.padBot);
  for (let i = 0; i < ns; i++) ctx.lineTo(sx(i), sy(sl[i].y));
  ctx.lineTo(sx(ns-1), m.h-m.padBot); ctx.closePath();
  ctx.fillStyle = "rgba(74,168,255,0.16)"; ctx.fill();
  ctx.beginPath(); for (let i = 0; i < ns; i++) i ? ctx.lineTo(sx(i), sy(sl[i].y)) : ctx.moveTo(sx(i), sy(sl[i].y));
  ctx.strokeStyle = "#4aa8ff"; ctx.lineWidth = 2; ctx.stroke();
  ctx.beginPath(); for (let i = 0; i < ns; i++) i ? ctx.lineTo(sx(i), sb(sl[i].bank_deg)) : ctx.moveTo(sx(i), sb(sl[i].bank_deg));
  ctx.strokeStyle = "#f5b942"; ctx.lineWidth = 1.6; ctx.stroke();

  // Jump trajectory arcs
  const vCar = 60, g = 9.81;
  ctx.font = "10px system-ui,sans-serif";
  for (const jmp of (state.spec.jumps || [])) {
    const js = ((parseInt(jmp.slice||0)%ns)+ns)%ns, jl = Math.max(6, parseInt(jmp.length||16));
    const ratio = Math.max(0.25, Math.min(0.85, Number(jmp.launch_ratio??0.65)));
    const lip = (js + Math.round(jl*ratio)) % ns, prv = (lip - 1 + ns) % ns;
    const slope = (sl[lip].y - sl[prv].y) / Math.max(sl[lip].spacing, 1e-4);
    const vy0 = vCar * slope / Math.sqrt(1 + slope*slope), y0 = sl[lip].y;
    ctx.strokeStyle = "#ffaa33"; ctx.setLineDash([4,3]); ctx.lineWidth = 1.6; ctx.beginPath();
    let landDist = 0, airT = 0;
    for (let k = 0; k <= 40; k++) {
      const t = k * 0.08, dist = vCar * t, y = y0 + vy0*t - 0.5*g*t*t;
      const si = (lip + Math.round(dist/sl[lip].spacing)) % ns;
      k === 0 ? ctx.moveTo(sx(si), sy(y)) : ctx.lineTo(sx(si), sy(y));
      if (k > 1 && y <= sl[si].y) { landDist = dist; airT = t; break; }
    }
    ctx.stroke(); ctx.setLineDash([]);
    if (airT > 0) { ctx.fillStyle = "#ffcc66"; ctx.fillText(`~${landDist.toFixed(0)}m (${airT.toFixed(1)}s)`, sx(lip)+4, sy(y0)-8); }
  }
  // Live sculpt brush preview curve on elevation / banking strip
  if (state.tool === "sculpt" && state.hoverSlice >= 0) {
    const prev = computeSculptPreview(state.hoverSlice);
    if (prev.length > 1) {
      const isBank = state.sculptMode === "tilt_l" || state.sculptMode === "tilt_r";
      const brushDef = SCULPT_BRUSHES.find(b => b.id === state.sculptMode) || SCULPT_BRUSHES[0];
      ctx.fillStyle = "rgba(56,242,184,0.10)";
      prev.forEach(p => { ctx.fillRect(sx(p.idx) - 1, m.padTop, Math.max(2, (m.w - m.padX*2)/ns + 1), m.h - m.padTop - m.padBot); });
      ctx.strokeStyle = brushDef.col; ctx.setLineDash([5, 3]); ctx.lineWidth = 2.4; ctx.beginPath();
      prev.forEach((p, idx) => {
        const px = sx(p.idx), py = isBank ? sb(p.nextSl.bank_deg) : sy(p.nextSl.y);
        if (idx === 0 || Math.abs(p.idx - prev[idx-1].idx) > 2) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.stroke(); ctx.setLineDash([]);
      // If jump brush, draw preview launch parabola + air distance
      if (state.sculptMode === "jump") {
        const jl = Math.max(6, parseInt(state.jumpLength || 18));
        const ratio = Math.max(0.25, Math.min(0.85, Number(state.jumpRatio || 0.65)));
        const lipOff = Math.round(jl * ratio);
        const lipP = prev[Math.min(prev.length - 1, lipOff)];
        const prvP = prev[Math.max(0, lipOff - 1)];
        const slope = (lipP.nextSl.y - prvP.nextSl.y) / Math.max(sl[lipP.idx].spacing, 1e-4);
        const vy0 = vCar * slope / Math.sqrt(1 + slope*slope), y0 = lipP.nextSl.y;
        ctx.strokeStyle = "#ffae2e"; ctx.setLineDash([3, 3]); ctx.lineWidth = 2; ctx.beginPath();
        let landDist = 0, airT = 0;
        for (let k = 0; k <= 40; k++) {
          const t = k * 0.08, dist = vCar * t, y = y0 + vy0*t - 0.5*g*t*t;
          const si = (lipP.idx + Math.round(dist/sl[lipP.idx].spacing)) % ns;
          k === 0 ? ctx.moveTo(sx(si), sy(y)) : ctx.lineTo(sx(si), sy(y));
          if (k > 1 && y <= sl[si].y) { landDist = dist; airT = t; break; }
        }
        ctx.stroke(); ctx.setLineDash([]);
        if (airT > 0) { ctx.fillStyle = "#ffae2e"; ctx.fillText(`preview ~${landDist.toFixed(0)}m (${airT.toFixed(1)}s)`, sx(lipP.idx)+4, sy(y0)-10); }
      }
    }
  }
  // Aerial objects & hover altitude preview markers on elevation strip
  for (const o of (state.spec.objects || [])) {
    if (o.altitude === undefined || o.altitude === null) continue;
    const si = ((parseInt(o.slice||0)%ns)+ns)%ns;
    const gy = sl[si].y, wy = objWorldY(o, sl[si]);
    if (Math.abs(wy - gy) < 0.5 && o.alt_mode !== "abs") continue;
    const px = sx(si), py = sy(wy), pgy = sy(gy);
    ctx.strokeStyle = "rgba(122,214,255,0.5)"; ctx.setLineDash([3,3]); ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.moveTo(px, pgy); ctx.lineTo(px, py); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = "#7ad6ff";
    ctx.beginPath(); ctx.moveTo(px, py-5); ctx.lineTo(px+5, py); ctx.lineTo(px, py+5); ctx.lineTo(px-5, py); ctx.closePath(); ctx.fill();
  }
  if (state.tool === "obj" && state.hoverSlice >= 0) {
    const go = buildPlaceObjectSpec(state.hoverSlice, state.hoverAcross, null);
    const si = ((Math.round(state.hoverSlice)%ns)+ns)%ns;
    const gy = sl[si].y, wy = objWorldY(go, sl[si]);
    if (Math.abs(wy - gy) > 0.5) {
      const px = sx(si), py = sy(wy), pgy = sy(gy);
      ctx.strokeStyle = "#48e5ff"; ctx.setLineDash([4,3]); ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(px, pgy); ctx.lineTo(px, py); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = "#48e5ff";
      ctx.beginPath(); ctx.moveTo(px, py-6); ctx.lineTo(px+6, py); ctx.lineTo(px, py+6); ctx.lineTo(px-6, py); ctx.closePath(); ctx.fill();
      const ab = formatAltBadge(go) || `${wy.toFixed(0)}m`;
      ctx.font = "bold 10px system-ui,sans-serif"; ctx.fillStyle = "#8ce4ff"; ctx.fillText(`${go.type} ${ab}`, px + 8, py + 3);
    }
  }
  state.spec.control_points.forEach((cp, idx) => {
    const px = sx(state.cpSlices[idx]||0), py = state.elevMode === "bank" ? sb(Number(cp.bank_deg||0)) : sy(Number(cp.y||0));
    ctx.fillStyle = idx === state.selCp ? "#fff" : (state.elevMode === "bank" ? "#f5b942" : "#4aa8ff");
    ctx.beginPath(); ctx.arc(px, py, idx===state.selCp?6:4.5, 0, Math.PI*2); ctx.fill();
    ctx.strokeStyle = "#0a1118"; ctx.lineWidth = 1.5; ctx.stroke();
  });
}

// Paint helper with exact multi-slice stroke tracking (handles backward drags & wrap-around!)
let activePaintStroke = null;
function startPaintStroke() {
  const list = state.spec.paint || (state.spec.paint = []);
  activePaintStroke = { slices: new Set(), baseLen: list.length, payloadKey: "" };
}
function endPaintStroke() { activePaintStroke = null; }
function buildPaintPayload(surfaceOverride = null) {
  if (state.brushMode === "theme") return { theme: state.brushTheme };
  if (state.brushMode === "style") return { style: state.brushStyle };
  if (state.brushMode === "marker") return { marker: state.brushMarker };
  const tgt = state.brushTarget === "auto" ? (surfaceOverride || state.hoverSurface || "road_tex") : state.brushTarget;
  return { [tgt]: state.brushTex };
}
function packSliceRanges(sliceSet, ns) {
  const sorted = Array.from(sliceSet).sort((a, b) => a - b);
  if (!sorted.length) return [];
  const ranges = [];
  let start = sorted[0], end = sorted[0];
  for (let i = 1; i < sorted.length; i++) {
    if (sorted[i] === end + 1) end = sorted[i];
    else { ranges.push([start, end]); start = end = sorted[i]; }
  }
  ranges.push([start, end]);
  if (ranges.length > 1 && ranges[0][0] === 0 && ranges[ranges.length - 1][1] === ns - 1) {
    ranges[0][0] = ranges[ranges.length - 1][0];
    ranges.pop();
  }
  return ranges;
}
function applyBrushAt(centerSlice, surfaceOverride = null) {
  const ns = state.spline.length; if (!ns) return;
  const half = Math.floor(state.brushSize / 2);
  const payload = buildPaintPayload(surfaceOverride);
  const sig = JSON.stringify(payload);
  const list = state.spec.paint || (state.spec.paint = []);
  if (activePaintStroke && activePaintStroke.payloadKey && activePaintStroke.payloadKey !== sig) {
    startPaintStroke();
  }
  if (!activePaintStroke) startPaintStroke();
  activePaintStroke.payloadKey = sig;
  for (let k = -half; k <= half; k++) {
    activePaintStroke.slices.add(((centerSlice + k) % ns + ns) % ns);
  }
  const ranges = packSliceRanges(activePaintStroke.slices, ns);
  list.length = activePaintStroke.baseLen;
  for (const [s0, s1] of ranges) list.push({ start: s0, end: s1, ...payload });
  recomputeSpline(); rebuild3D(); drawMap(); drawElev();
}

function applySculptDab(centerSlice, targetY = null) {
  const ns = state.spline.length; if (!ns) return;
  const mode = state.sculptMode;
  if (mode === "jump") return;
  const r = Math.max(4, parseInt(state.sculptRadius || 18));
  const str = Number(state.sculptStrength || 1.0);
  const sm = sculptMap();
  const sl = state.spline;
  const tgtY = targetY !== null ? targetY : sl[((centerSlice % ns) + ns) % ns].y;
  for (let k = -r; k <= r; k++) {
    const idx = ((centerSlice + k) % ns + ns) % ns;
    const w = 0.5 * (1 + Math.cos(Math.PI * Math.abs(k) / Math.max(1, r)));
    const cur = sm.get(idx) || { s: idx, dy: 0, dbank: 0, droad: 0, dwall: 0 };
    if (mode === "raise") cur.dy += 0.85 * str * w;
    else if (mode === "lower") cur.dy -= 0.85 * str * w;
    else if (mode === "tilt_l") cur.dbank = Math.max(-18, Math.min(18, cur.dbank - 1.6 * str * w));
    else if (mode === "tilt_r") cur.dbank = Math.max(-18, Math.min(18, cur.dbank + 1.6 * str * w));
    else if (mode === "widen") cur.droad = Math.max(-6, Math.min(8, cur.droad + 0.45 * str * w));
    else if (mode === "narrow") cur.droad = Math.max(-6, Math.min(8, cur.droad - 0.45 * str * w));
    else if (mode === "flatten") cur.dy += (tgtY - sl[idx].y) * Math.min(1, 0.35 * str * w);
    else if (mode === "smooth") {
      let sum = 0, cnt = 0;
      for (let j = -4; j <= 4; j++) { sum += sl[((idx + j) % ns + ns) % ns].y; cnt++; }
      cur.dy += ((sum / cnt) - sl[idx].y) * Math.min(1, 0.42 * str * w);
    } else if (mode === "reset") {
      const keep = Math.max(0, 1 - 0.45 * str * w);
      cur.dy *= keep; cur.dbank *= keep; cur.droad *= keep; cur.dwall *= keep;
    }
    sm.set(idx, cur);
  }
  saveSculptMap(sm);
  recomputeSpline(); rebuild3D(); drawMap(); drawElev();
}

function stampJumpAt(sliceIdx) {
  const ns = state.spline.length; if (!ns) return;
  const jumps = state.spec.jumps || (state.spec.jumps = []);
  jumps.push({
    slice: ((Math.round(sliceIdx) % ns) + ns) % ns,
    length: Math.max(6, parseInt(state.jumpLength || 18)),
    height: Number(state.jumpHeight || 4.5),
    launch_ratio: Math.max(0.25, Math.min(0.85, Number(state.jumpRatio || 0.65))),
    marker: true,
  });
  state.selJump = jumps.length - 1;
  recomputeSpline(); rebuild3D(); renderAll();
  setStatus(`Stamped jump @ s${jumps[state.selJump].slice}`, "ok");
}

function insertCpAt(wx, wz, slIdx) {
  const s = state.spline[slIdx];
  let bestCp = 0;
  for (let i = 0; i < state.cpSlices.length; i++) if (state.cpSlices[i] <= slIdx) bestCp = i;
  pushUndo();
  state.spec.control_points.splice(bestCp + 1, 0, {
    x: Math.round(wx), z: Math.round(wz), y: Math.round(s.y * 2) / 2, bank_deg: Math.round(s.bank_deg),
    road_half: Math.round(s.road_half * 2) / 2, verge_left: Math.round(s.verge_left * 2) / 2, verge_right: Math.round(s.verge_right * 2) / 2,
    wall_height: Math.round(s.wall_height * 10) / 10, theme: s.theme, style: s.style,
  });
  state.selCp = bestCp + 1; recomputeSpline(); rebuild3D(); switchTab("sculpt"); renderAll();
  setStatus(`Inserted CP #${state.selCp}`, "ok");
}

function focus3DOnSlice(slIdx) {
  if (!state.followSel) return;
  state.camSlice = ((slIdx % state.spline.length) + state.spline.length) % state.spline.length;
  $("#glSliceRange").value = Math.round(state.camSlice);
  draw3D();
}

// =====================================================================
// Sidebar Menus (Paint, Sculpt, Objects, Track)
// =====================================================================
function thumbUrl(rel) { return rel ? `/api/asset?path=${encodeURIComponent(rel)}&size=64` : ""; }

function renderSidebar() {
  const sp = state.spec, a = state.assets, ti = state.tracksInfo || { specs: [], slots: [] };
  if (!sp || !a) return;

  // PAINT TAB
  const paints = sp.paint || (sp.paint = []);
  $("#tab-paint").innerHTML = `
    <div class="hint">Hover 3D or 2D track to preview outline &amp; texture &mdash; <b>Left-drag</b> to paint, <b>Right-drag</b> 3D to orbit, <b>[</b>/<b>]</b> brush size.</div>
    <div class="sec">1. Theme Brushes</div>
    <div class="swatchGrid">
      ${a.themes.map(t => `<div class="swatch ${state.brushMode==="theme"&&state.brushTheme===t?"active":""}" data-btheme="${t}"><div class="bar" style="background:${a.themeColors[t]}"></div><span>${t}</span></div>`).join("")}
    </div>
    <div class="sec">2. Roadside Style &amp; Wall Markers</div>
    <div class="swatchGrid">
      ${a.styles.map(s => `<div class="swatch ${state.brushMode==="style"&&state.brushStyle===s?"active":""}" data-bstyle="${s}"><div class="bar" style="background:${s==="vista"?"#4ac8ee":(s==="bridge"?"#a882ee":"#586878")}"></div><span>${s}</span></div>`).join("")}
      <div class="swatch ${state.brushMode==="marker"&&state.brushMarker?"active":""}" data-bmark="1"><div class="bar" style="background:repeating-linear-gradient(45deg,#d82828,#d82828 6px,#f2f2f2 6px,#f2f2f2 12px)"></div><span>Marker ON</span></div>
      <div class="swatch ${state.brushMode==="marker"&&!state.brushMarker?"active":""}" data-bmark="0"><div class="bar" style="background:#7e8896"></div><span>Marker OFF</span></div>
    </div>
    <div class="sec">3. Paint Any PNG/JPG Texture</div>
    <div class="row2" style="margin-bottom:5px;">
      <select id="fBrushTarget">
        <option value="auto" ${state.brushTarget==="auto"?"selected":""}>Target: Auto (Hovered)</option>
        <option value="road_tex" ${state.brushTarget==="road_tex"?"selected":""}>Target: Road</option>
        <option value="verge_tex" ${state.brushTarget==="verge_tex"?"selected":""}>Target: Verge</option>
        <option value="wall_tex" ${state.brushTarget==="wall_tex"?"selected":""}>Target: Wall</option>
        <option value="outer_tex" ${state.brushTarget==="outer_tex"?"selected":""}>Target: Outer Cliff</option>
      </select>
      <div class="field" style="margin:0;"><label>Width <b id="lblBSize">${state.brushSize}</b></label><input id="fBrushSize" type="range" min="4" max="48" value="${state.brushSize}"></div>
    </div>
    <div class="texGrid">
      ${a.textures.map(t => `<div class="texCell ${state.brushMode==="tex"&&state.brushTex===t?"active":""}" data-btex="${t}" title="${t}"><img loading="lazy" src="${thumbUrl(t)}"><span>${t.split("/").pop().replace(/_diff_2k/,"")}</span></div>`).join("")}
    </div>
    <button id="btnClearPaint" class="danger" style="width:100%;margin-top:8px;">Clear All Paint (${paints.length})</button>
    <div class="sec">Active Paint Strokes (${paints.length})</div>
    ${paints.slice(-8).reverse().map((p, ri) => {
      const idx = paints.length - 1 - ri;
      const lbl = p.theme ? `Theme: ${p.theme}` : (p.style ? `Style: ${p.style}` : (p.marker !== undefined ? `Marker: ${p.marker?"ON":"OFF"}` : Object.keys(p).find(k=>k.endsWith("_tex"))?.replace("_tex","") + ": " + String(Object.values(p).find(v=>typeof v==="string"&&v.includes("/"))||"").split("/").pop()));
      return `<div class="card"><div class="card-head"><span>s${p.start}&ndash;${p.end}: ${lbl}</span><button class="danger" data-delpaint="${idx}">&times;</button></div></div>`;
    }).join("")}
  `;
  $$("[data-btheme]").forEach(el => el.onclick = () => { state.brushMode="theme"; state.brushTheme=el.dataset.btheme; state.tool="paint"; syncToolBtns(); updateHudHints(); draw3D(); drawMap(); renderSidebar(); });
  $$("[data-bstyle]").forEach(el => el.onclick = () => { state.brushMode="style"; state.brushStyle=el.dataset.bstyle; state.tool="paint"; syncToolBtns(); updateHudHints(); draw3D(); drawMap(); renderSidebar(); });
  $$("[data-bmark]").forEach(el => el.onclick = () => { state.brushMode="marker"; state.brushMarker=el.dataset.bmark==="1"; state.tool="paint"; syncToolBtns(); updateHudHints(); draw3D(); drawMap(); renderSidebar(); });
  $$("[data-btex]").forEach(el => el.onclick = () => { state.brushMode="tex"; state.brushTex=el.dataset.btex; state.tool="paint"; syncToolBtns(); updateHudHints(); draw3D(); drawMap(); renderSidebar(); });
  $("#fBrushTarget").onchange = e => { state.brushTarget = e.target.value; state.brushMode = "tex"; state.tool = "paint"; syncToolBtns(); updateHudHints(); draw3D(); drawMap(); renderSidebar(); };
  $("#fBrushSize").oninput = e => { state.brushSize = parseInt(e.target.value); $("#lblBSize").textContent = state.brushSize; updateHudHints(); draw3D(); drawMap(); };
  $("#btnClearPaint").onclick = () => { pushUndo(); sp.paint = []; recomputeSpline(); rebuild3D(); renderAll(); setStatus("Cleared paint strokes"); };
  $$("[data-delpaint]").forEach(b => b.onclick = () => { pushUndo(); paints.splice(parseInt(b.dataset.delpaint), 1); recomputeSpline(); rebuild3D(); renderAll(); });

  // SCULPT TAB (Brushes + Control Point Sliders + Jump Ramps)
  const cp = sp.control_points[state.selCp];
  const jumps = sp.jumps || (sp.jumps = []);
  const sculptCount = (sp.sculpt || []).length;
  if (cp) {
    $("#tab-sculpt").innerHTML = `
      <div class="sec" style="margin-top:0;">Sculpt Brush (Hold/Drag in 3D or 2D)</div>
      <div class="swatchGrid c5">
        ${SCULPT_BRUSHES.map(b => `<div class="swatch compact ${state.tool==="sculpt"&&state.sculptMode===b.id?"active":""}" data-smode="${b.id}"><div class="bar" style="background:${b.col}"></div><span>${b.label}</span></div>`).join("")}
      </div>
      ${state.sculptMode === "jump" ? `
        <div class="row2">
          <div class="field"><label>Height <b id="lblJH">${state.jumpHeight.toFixed(1)}m</b></label><input id="slJH" type="range" min="1.5" max="9" step="0.5" value="${state.jumpHeight}"></div>
          <div class="field"><label>Length <b id="lblJL">${state.jumpLength}</b></label><input id="slJL" type="range" min="10" max="36" step="2" value="${state.jumpLength}"></div>
        </div>
        <div class="field"><label>Launch Ratio <b id="lblJR">${state.jumpRatio.toFixed(2)}</b></label><input id="slJR" type="range" min="0.35" max="0.82" step="0.05" value="${state.jumpRatio}"></div>
      ` : `
        <div class="row2">
          <div class="field"><label>Radius <b id="lblSR">${state.sculptRadius}</b></label><input id="slSR" type="range" min="6" max="60" step="2" value="${state.sculptRadius}"></div>
          <div class="field"><label>Strength <b id="lblSS">${state.sculptStrength.toFixed(1)}</b></label><input id="slSS" type="range" min="0.2" max="3.0" step="0.2" value="${state.sculptStrength}"></div>
        </div>
      `}
      <button id="btnClearSculpt" class="danger" style="width:100%;margin-bottom:6px;" ${sculptCount===0?"disabled":""}>Clear Sculpt (${sculptCount} slices)</button>
      <hr class="sep">
      <div class="card-head" style="margin-bottom:6px;">Control Point #${state.selCp} / ${sp.control_points.length}
        <div style="display:flex;gap:4px;"><button id="btnInsCp">+ After</button><button class="danger" id="btnDelCp" ${sp.control_points.length<=4?"disabled":""}>Del</button></div>
      </div>
      <div class="field"><label>Altitude Y <b id="lblY">${Number(cp.y||0).toFixed(1)} m</b></label><input id="slY" type="range" min="-20" max="80" step="0.5" value="${Number(cp.y||0)}"></div>
      <div class="row3" style="margin-bottom:7px;">
        <button id="btnYDown">-3 m</button><button id="btnYFlat">0 m</button><button id="btnYUp">+3 m</button>
      </div>
      <div class="field"><label>Road Tilt / Banking <b id="lblB">${Number(cp.bank_deg||0).toFixed(0)}&deg;</b></label><input id="slB" type="range" min="-15" max="15" step="1" value="${Number(cp.bank_deg||0)}"></div>
      <div class="field"><label>Road Half-Width <b id="lblRh">${Number(cp.road_half??9).toFixed(1)} m</b></label><input id="slRh" type="range" min="5" max="15" step="0.5" value="${Number(cp.road_half??9)}"></div>
      <div class="row2">
        <div class="field"><label>Verge L <b id="lblVl">${Number(cp.verge_left??3.5).toFixed(1)}</b></label><input id="slVl" type="range" min="1" max="10" step="0.5" value="${Number(cp.verge_left??3.5)}"></div>
        <div class="field"><label>Verge R <b id="lblVr">${Number(cp.verge_right??3.5).toFixed(1)}</b></label><input id="slVr" type="range" min="1" max="10" step="0.5" value="${Number(cp.verge_right??3.5)}"></div>
      </div>
      <div class="field"><label>Wall Height <b id="lblWh">${Number(cp.wall_height??2.4).toFixed(1)} m</b></label><input id="slWh" type="range" min="1.1" max="4.5" step="0.1" value="${Number(cp.wall_height??2.4)}"></div>
      <div class="row2">
        <div class="field"><label>Theme</label><select id="fCpTheme">${a.themes.map(t=>`<option value="${t}" ${(cp.theme||"alpine")===t?"selected":""}>${t}</option>`).join("")}</select></div>
        <div class="field"><label>Style</label><select id="fCpStyle">${a.styles.map(s=>`<option value="${s}" ${(cp.style||"canyon")===s?"selected":""}>${s}</option>`).join("")}</select></div>
      </div>
      <div class="row3" style="margin-bottom:6px;">
        <button id="btnAutoBank">Auto-Bank</button>
        <button id="btnSmoothY">Smooth Y</button>
        <button id="btnWidthAll">Width&rarr;All</button>
      </div>
      <hr class="sep">
      <div class="sec">Jump Ramps (${jumps.length})</div>
      ${jumps.map((j, i) => `
        <div class="card ${i===state.selJump?"sel":""}">
          <div class="card-head" data-seljmp="${i}">Jump @ s${j.slice} (+${j.height}m, len ${j.length})<button class="danger" data-deljmp="${i}">&times;</button></div>
          <div class="row2" style="margin-top:5px;">
            <div class="field"><label>Height <b>${j.height}m</b></label><input data-jf="${i}:height" type="range" min="1.5" max="9" step="0.5" value="${j.height??4.5}"></div>
            <div class="field"><label>Length <b>${j.length}</b></label><input data-jf="${i}:length" type="range" min="10" max="36" step="2" value="${j.length??18}"></div>
          </div>
          <div class="field"><label>Launch Ratio <b>${j.launch_ratio??0.65}</b></label><input data-jf="${i}:launch_ratio" type="range" min="0.35" max="0.82" step="0.05" value="${j.launch_ratio??0.65}"></div>
        </div>`).join("")}
    `;
    $$("[data-smode]").forEach(el => el.onclick = () => {
      state.sculptMode = el.dataset.smode; state.tool = "sculpt"; syncToolBtns(); updateHudHints(); draw3D(); drawMap(); drawElev(); renderSidebar();
    });
    if ($("#slSR")) $("#slSR").oninput = e => { state.sculptRadius = parseInt(e.target.value); $("#lblSR").textContent = state.sculptRadius; updateHudHints(); draw3D(); drawMap(); drawElev(); };
    if ($("#slSS")) $("#slSS").oninput = e => { state.sculptStrength = parseFloat(e.target.value); $("#lblSS").textContent = state.sculptStrength.toFixed(1); updateHudHints(); draw3D(); drawElev(); };
    if ($("#slJH")) $("#slJH").oninput = e => { state.jumpHeight = parseFloat(e.target.value); $("#lblJH").textContent = state.jumpHeight.toFixed(1)+"m"; updateHudHints(); draw3D(); drawMap(); drawElev(); };
    if ($("#slJL")) $("#slJL").oninput = e => { state.jumpLength = parseInt(e.target.value); $("#lblJL").textContent = state.jumpLength; updateHudHints(); draw3D(); drawMap(); drawElev(); };
    if ($("#slJR")) $("#slJR").oninput = e => { state.jumpRatio = parseFloat(e.target.value); $("#lblJR").textContent = state.jumpRatio.toFixed(2); draw3D(); drawElev(); };
    $("#btnClearSculpt").onclick = () => { pushUndo(); sp.sculpt = []; recomputeSpline(); rebuild3D(); renderAll(); setStatus("Cleared sculpt deltas"); };
    const liveCP = (id, key, lblId, suffix) => {
      const el = $(id);
      el.onmousedown = () => pushUndo();
      el.oninput = () => {
        cp[key] = parseFloat(el.value);
        $(lblId).textContent = cp[key].toFixed(key==="bank_deg"?0:1) + suffix;
        recomputeSpline(); rebuild3D(); drawMap(); drawElev();
      };
    };
    liveCP("#slY", "y", "#lblY", " m");
    liveCP("#slB", "bank_deg", "#lblB", "\u00b0");
    liveCP("#slRh", "road_half", "#lblRh", " m");
    liveCP("#slVl", "verge_left", "#lblVl", "");
    liveCP("#slVr", "verge_right", "#lblVr", "");
    liveCP("#slWh", "wall_height", "#lblWh", " m");
    $("#btnYDown").onclick = () => { pushUndo(); cp.y = (Number(cp.y||0)-3); recomputeSpline(); rebuild3D(); renderAll(); };
    $("#btnYFlat").onclick = () => { pushUndo(); cp.y = 0; recomputeSpline(); rebuild3D(); renderAll(); };
    $("#btnYUp").onclick = () => { pushUndo(); cp.y = (Number(cp.y||0)+3); recomputeSpline(); rebuild3D(); renderAll(); };
    $("#fCpTheme").onchange = e => { pushUndo(); cp.theme = e.target.value; recomputeSpline(); rebuild3D(); drawMap(); };
    $("#fCpStyle").onchange = e => { pushUndo(); cp.style = e.target.value; recomputeSpline(); rebuild3D(); drawMap(); };
    $("#btnAutoBank").onclick = () => {
      pushUndo();
      sp.control_points.forEach((p, i) => { p.bank_deg = Math.max(-10, Math.min(10, Math.round((state.spline[state.cpSlices[i]||0]?.curv||0)*520))); });
      recomputeSpline(); rebuild3D(); renderAll(); setStatus("Auto-banked corners", "ok");
    };
    $("#btnSmoothY").onclick = () => {
      pushUndo(); const cps = sp.control_points, n = cps.length;
      const ys = cps.map((c, i) => (Number(cps[(i-1+n)%n].y||0)+2*Number(c.y||0)+Number(cps[(i+1)%n].y||0))/4);
      cps.forEach((c, i) => c.y = Math.round(ys[i]*2)/2);
      recomputeSpline(); rebuild3D(); renderAll(); setStatus("Smoothed elevation", "ok");
    };
    $("#btnWidthAll").onclick = () => {
      pushUndo(); for (const p of sp.control_points) { p.road_half=cp.road_half; p.verge_left=cp.verge_left; p.verge_right=cp.verge_right; p.wall_height=cp.wall_height; }
      recomputeSpline(); rebuild3D(); renderAll(); setStatus("Applied width/walls to all CPs", "ok");
    };
    $("#btnInsCp").onclick = () => {
      pushUndo(); const nxt = sp.control_points[(state.selCp+1)%sp.control_points.length];
      sp.control_points.splice(state.selCp+1, 0, { ...cp, x:(Number(cp.x)+Number(nxt.x))*0.5, z:(Number(cp.z)+Number(nxt.z))*0.5, y:(Number(cp.y||0)+Number(nxt.y||0))*0.5 });
      state.selCp += 1; recomputeSpline(); rebuild3D(); renderAll();
    };
    $("#btnDelCp").onclick = () => {
      if (sp.control_points.length<=4) return;
      pushUndo(); sp.control_points.splice(state.selCp, 1); state.selCp = Math.max(0, state.selCp-1); recomputeSpline(); rebuild3D(); renderAll();
    };
    $$("[data-seljmp]").forEach(el => el.onclick = () => { state.selJump = parseInt(el.dataset.seljmp); focus3DOnSlice(jumps[state.selJump].slice); drawMap(); renderSidebar(); });
    $$("[data-deljmp]").forEach(el => el.onclick = e => { e.stopPropagation(); pushUndo(); jumps.splice(parseInt(el.dataset.deljmp), 1); state.selJump=-1; recomputeSpline(); rebuild3D(); renderAll(); });
    $$("[data-jf]").forEach(inp => {
      inp.onmousedown = () => pushUndo();
      inp.oninput = () => { const [i,k] = inp.dataset.jf.split(":"); jumps[parseInt(i)][k] = parseFloat(inp.value); recomputeSpline(); rebuild3D(); drawMap(); drawElev(); };
    });
  }

  // OBJECTS TAB
  const objs = sp.objects || (sp.objects = []);
  const needFile = state.placeType === "mesh" || state.placeType === "obj";
  $("#tab-objects").innerHTML = `
    <div class="hint">Hover 3D or 2D track for a live textured 3D ghost preview &mdash; <b>Left-click</b> to stamp! <b>R/F</b> altitude, <b>Q/E</b> yaw, <b>[</b>/<b>]</b> scale, <b>Esc</b> Move/Deselect.</div>
    <div class="sec">Object Brush Palette</div>
    <div class="objGrid">
      ${a.objectTypes.map(t => `<div class="objCard ${state.placeType===t?"active":""}" data-otype="${t}"><div class="objDot" style="background:${OBJ_COLORS[t]||"#ccc"}"></div><span>${t}</span></div>`).join("")}
    </div>
    <div class="row2">
      <div class="field"><label>Brush Yaw <b id="lblPYaw">${Math.round(state.placeYaw)}&deg;</b></label><input id="slPYaw" type="range" min="0" max="360" step="5" value="${Math.round(state.placeYaw)}"></div>
      <div class="field"><label>Brush Scale <b id="lblPScale">${state.placeScale.toFixed(1)}</b></label><input id="slPScale" type="range" min="0.3" max="3.0" step="0.1" value="${state.placeScale}"></div>
    </div>
    <div class="row2" style="align-items:end;margin-bottom:4px;">
      <div class="field" style="margin:0;"><label>Altitude Mode</label><select id="fPlaceAltMode"><option value="rel" ${state.placeAltMode==="rel"?"selected":""}>Above Ground (+m)</option><option value="abs" ${state.placeAltMode==="abs"?"selected":""}>Fixed World Y (m)</option></select></div>
      <div class="field" style="margin:0;"><label>Brush Alt (m)</label><input id="numPAlt" type="number" min="-20" max="200" step="1" value="${state.placeAlt}"></div>
    </div>
    <div class="field"><input id="slPAlt" type="range" min="-20" max="200" step="1" value="${state.placeAlt}"></div>
    <div class="row5" style="margin-bottom:7px;">
      <button data-palt="0">0m</button><button data-palt="10">+10m</button><button data-palt="25">+25m</button><button data-palt="50">+50m</button><button data-palt="90">+90m</button>
    </div>
    ${needFile ? `
      <div class="field"><label>.mesh / .obj File</label><select id="fObjFile"><option value="">(choose model)</option>${a.models.map(m=>`<option value="${m}" ${state.placeFile===m?"selected":""}>${m}</option>`).join("")}</select></div>
      <div class="texRow"><img class="thumb" src="${thumbUrl(state.placeTex)}" onerror="this.style.opacity=.2"><div class="field" style="margin:0;"><label>Texture PNG/JPG</label><select id="fObjTex"><option value="">(default)</option>${a.textures.map(t=>`<option value="${t}" ${state.placeTex===t?"selected":""}>${t}</option>`).join("")}</select></div></div>` : ""}
    <div class="sec">Placed Objects (${objs.length}/490)</div>
    ${objs.map((o, i) => `
      <div class="card ${i===state.selObj?"sel":""}">
        <div class="card-head" data-selobj="${i}"><span>${o.type} @ s${o.slice} (${Number(o.across||0).toFixed(1)}m${formatAltBadge(o)?", "+formatAltBadge(o):""})</span><button class="danger" data-delobj="${i}">&times;</button></div>
        ${i===state.selObj ? `
          <div class="row5" style="margin-top:5px;">
            <button data-snap="-out">L Out</button><button data-snap="-vrg">L Vrg</button>
            <button data-snap="ctr">Ctr</button><button data-snap="+vrg">R Vrg</button><button data-snap="+out">R Out</button>
          </div>
          <div class="field"><label>Across <b>${Number(o.across||0).toFixed(1)} m</b></label><input data-of="across" type="range" min="-60" max="60" step="0.5" value="${Number(o.across||0)}"></div>
          <div class="field"><label>Yaw <b>${Number(o.yaw||0).toFixed(0)}&deg;</b></label><input data-of="yaw" type="range" min="0" max="360" step="5" value="${Number(o.yaw||0)}"></div>
          <div class="row2">
            <div class="field"><label>Scale <b>${Number(o.scale??1).toFixed(1)}</b></label><input data-of="scale" type="range" min="0.3" max="3.0" step="0.1" value="${Number(o.scale??1)}"></div>
            <div class="field"><label>Up <b>${Number(o.up||0).toFixed(1)}m</b></label><input data-of="up" type="range" min="-10" max="40" step="0.2" value="${Number(o.up||0)}"></div>
          </div>
          <div class="row2" style="align-items:end;margin-bottom:4px;">
            <div class="field" style="margin:0;"><label>Alt Mode</label><select id="fObjAltMode"><option value="rel" ${(o.alt_mode||"rel")==="rel"?"selected":""}>Above Ground</option><option value="abs" ${o.alt_mode==="abs"?"selected":""}>Fixed World Y</option></select></div>
            <div class="field" style="margin:0;"><label>Altitude (m)</label><input id="numObjAlt" type="number" min="-20" max="200" step="0.5" value="${Number(o.altitude??0)}"></div>
          </div>
          <div class="field"><input id="slObjAlt" type="range" min="-20" max="200" step="0.5" value="${Number(o.altitude??0)}"></div>
          <div class="row2">
            <select id="fObjKind"><option value="0" ${(o.kind??1)==0?"selected":""}>Scenery (No Collision)</option><option value="1" ${(o.kind??1)==1?"selected":""}>Solid</option><option value="2" ${(o.kind??1)==2?"selected":""}>Knockable Sign</option></select>
            <div style="display:flex;gap:8px;align-items:center;"><label class="check"><input id="fObjCut" type="checkbox" ${o.cutout?"checked":""}>Cut</label><label class="check"><input id="fObjDS" type="checkbox" ${o.double_sided?"checked":""}>2S</label></div>
          </div>` : ""}
      </div>`).join("")}
  `;
  $$("[data-otype]").forEach(el => el.onclick = () => {
    state.placeType = el.dataset.otype;
    if (state.placeType === "zeppelin" && state.placeAlt === 0 && state.placeAltMode === "rel") state.placeAlt = 45;
    state.tool = "obj"; syncToolBtns(); updateHudHints(); draw3D(); drawMap(); drawElev(); renderSidebar();
  });
  $("#slPYaw").oninput = e => { state.placeYaw = parseFloat(e.target.value); $("#lblPYaw").textContent = Math.round(state.placeYaw) + "\u00b0"; updateHudHints(); draw3D(); drawMap(); };
  $("#slPScale").oninput = e => { state.placeScale = parseFloat(e.target.value); $("#lblPScale").textContent = state.placeScale.toFixed(1); updateHudHints(); draw3D(); drawMap(); };
  const setPlaceAlt = v => {
    state.placeAlt = Math.max(-20, Math.min(200, Number(v) || 0));
    $("#slPAlt").value = state.placeAlt; $("#numPAlt").value = state.placeAlt;
    updateHudHints(); draw3D(); drawMap(); drawElev();
  };
  $("#fPlaceAltMode").onchange = e => { state.placeAltMode = e.target.value; updateHudHints(); draw3D(); drawMap(); drawElev(); };
  $("#slPAlt").oninput = e => setPlaceAlt(e.target.value);
  $("#numPAlt").oninput = e => setPlaceAlt(e.target.value);
  $$("[data-palt]").forEach(b => b.onclick = () => setPlaceAlt(b.dataset.palt));
  if ($("#fObjFile")) $("#fObjFile").onchange = e => { state.placeFile = e.target.value; };
  if ($("#fObjTex")) $("#fObjTex").onchange = e => { state.placeTex = e.target.value; renderSidebar(); };
  $$("[data-selobj]").forEach(el => el.onclick = () => { state.selObj = parseInt(el.dataset.selobj); focus3DOnSlice(objs[state.selObj].slice); drawMap(); renderSidebar(); });
  $$("[data-delobj]").forEach(el => el.onclick = e => { e.stopPropagation(); pushUndo(); objs.splice(parseInt(el.dataset.delobj), 1); state.selObj=-1; rebuild3D(); renderAll(); });
  $$("[data-of]").forEach(inp => {
    inp.onmousedown = () => pushUndo();
    inp.oninput = () => { objs[state.selObj][inp.dataset.of] = parseFloat(inp.value); rebuild3D(); drawMap(); drawElev(); };
  });
  if ($("#fObjAltMode")) $("#fObjAltMode").onchange = e => {
    const o = objs[state.selObj]; if (!o) return;
    pushUndo();
    if (e.target.value === "abs") { o.alt_mode = "abs"; if (o.altitude === undefined) o.altitude = Number($("#numObjAlt").value || 0); }
    else { delete o.alt_mode; }
    rebuild3D(); drawMap(); drawElev(); renderSidebar();
  };
  const setObjAlt = (v, isDrag) => {
    const o = objs[state.selObj]; if (!o) return;
    const val = Math.max(-20, Math.min(200, Math.round((Number(v) || 0) * 2) / 2));
    if (Math.abs(val) < 0.05 && o.alt_mode !== "abs") delete o.altitude;
    else o.altitude = val;
    if (isDrag) { $("#numObjAlt").value = val; } else { $("#slObjAlt").value = val; }
    rebuild3D(); drawMap(); drawElev();
  };
  if ($("#slObjAlt")) { $("#slObjAlt").onmousedown = () => pushUndo(); $("#slObjAlt").oninput = e => setObjAlt(e.target.value, true); }
  if ($("#numObjAlt")) { $("#numObjAlt").onfocus = () => pushUndo(); $("#numObjAlt").oninput = e => setObjAlt(e.target.value, false); }
  if ($("#fObjKind")) $("#fObjKind").onchange = e => { pushUndo(); objs[state.selObj].kind = parseInt(e.target.value); };
  if ($("#fObjCut")) $("#fObjCut").onchange = e => { pushUndo(); objs[state.selObj].cutout = e.target.checked; rebuild3D(); };
  if ($("#fObjDS")) $("#fObjDS").onchange = e => { pushUndo(); objs[state.selObj].double_sided = e.target.checked; rebuild3D(); };
  $$("[data-snap]").forEach(btn => btn.onclick = () => {
    const o = objs[state.selObj], ns = state.spline.length; if (!o || !ns) return;
    const s = state.spline[((parseInt(o.slice||0)%ns)+ns)%ns], k = btn.dataset.snap;
    pushUndo();
    if (k === "-out") o.across = Math.round(-(s.lw + 4.5)*10)/10;
    if (k === "-vrg") o.across = Math.round(-(s.road_half + s.verge_left*0.5)*10)/10;
    if (k === "ctr") o.across = 0;
    if (k === "+vrg") o.across = Math.round((s.road_half + s.verge_right*0.5)*10)/10;
    if (k === "+out") o.across = Math.round((s.rw + 4.5)*10)/10;
    o.up = autoUpForAcross(s, o.across); rebuild3D(); renderAll();
  });

  // TRACK TAB
  const auto = sp.auto_objects || (sp.auto_objects = {});
  const mats = sp.materials || (sp.materials = {});
  $("#tab-track").innerHTML = `
    <div class="row2">
      <div class="field"><label>Open Spec</label><select id="fOpenSpec">${ti.specs.map(s=>`<option value="${s}" ${state.specPath.endsWith(s)?"selected":""}>${s.split("/").pop()}</option>`).join("")}</select></div>
      <div class="field"><label>Target Slot</label><select id="fSlot">${ti.slots.map(s=>`<option value="${s}" ${state.slot===s?"selected":""}>${s}</option>`).join("")}</select></div>
    </div>
    <div class="row2">
      <div class="field"><label>Track Name</label><input id="fName" type="text" value="${(sp.name||"").replace(/"/g,"&quot;")}" maxlength="24"></div>
      <div class="field"><label>Blocks (8 sl/blk)</label><input id="fBlocks" type="number" min="8" max="220" value="${sp.blocks||68}"></div>
    </div>
    <div class="row2">
      <div class="field"><label>Base Skybox</label><select id="fBase">${a.skyboxes.map(s=>`<option value="${s.id}" ${Number(sp.base||0)===s.id?"selected":""}>${s.id}: ${s.name}</option>`).join("")}</select></div>
      <div class="field"><label>Horizon Panorama</label><select id="fHoriz">${a.skyboxes.map(s=>`<option value="${s.id}" ${Number(sp.horizon??sp.base??0)===s.id?"selected":""}>${s.id}: ${s.name}${(s.id===2||s.id===6)?" (2x2)":""}</option>`).join("")}</select></div>
    </div>
    <div class="row2">
      <div class="field"><label>Atmosphere / Sky</label><select id="fAtmo"><option value="">(Base default)</option>${a.atmospheres.map(k=>`<option value="${k}" ${sp.atmosphere===k?"selected":""}>${k}</option>`).join("")}</select></div>
      <div class="field"><label>Weather</label><select id="fWeather">${["default","dry","rain","snow"].map(w=>`<option value="${w}" ${(sp.weather||"default")===w?"selected":""}>${w}</option>`).join("")}</select></div>
    </div>
    <label class="check"><input id="fMarkers" type="checkbox" ${sp.collision_markers!==false?"checked":""}> High-vis chevron collision marker walls</label>
    <label class="check"><input id="fShowAuto" type="checkbox" ${state.showAutoObjs?"checked":""}> Show auto-trees on 2D map</label>
    <div class="sec">Auto Roadside Objects</div>
    <label class="check"><input id="fAutoTrees" type="checkbox" ${auto.trees?"checked":""}> Pine Trees (step ${auto.tree_step??14}, off ${auto.tree_offset??4.5}m)</label>
    <label class="check"><input id="fAutoSigns" type="checkbox" ${auto.corner_signs?"checked":""}> Corner Chevron Signs</label>
    <label class="check"><input id="fAutoLamps" type="checkbox" ${auto.lamps?"checked":""}> Start/Finish Lamp Posts</label>
    <div class="sec">Starter Templates &amp; Test</div>
    <div class="row2" style="margin-bottom:5px;">
      <button id="btnPresetOval">Speed Oval</button>
      <button id="btnPresetHill">Ridge Jump Run</button>
    </div>
    <div class="row2">
      <button id="btnCopyCmd">Copy Test Cmd</button>
      <button id="btnFrdShot">Verify FRD Shot</button>
    </div>
    <img id="frdShot" style="display:none" alt="Compiled FRD Preview">
    <details style="margin-top:9px;"><summary style="cursor:pointer;color:var(--muted);font-size:11px;">Global Default Materials (${Object.keys(mats).length} set)</summary>
      <div style="margin-top:6px;">
        ${a.materialSlots.map(slot => `<div class="texRow"><img class="thumb" src="${thumbUrl(mats[slot]||"")}" onerror="this.style.opacity=.18"><div class="field" style="margin:0;"><label>${slot}</label><select data-mat="${slot}"><option value="">(default)</option>${a.textures.map(t=>`<option value="${t}" ${mats[slot]===t?"selected":""}>${t}</option>`).join("")}</select></div></div>`).join("")}
      </div>
    </details>
  `;
  $("#fOpenSpec").onchange = e => switchTrack(e.target.value, state.slot);
  $("#fSlot").onchange = e => switchTrack(state.specPath, e.target.value);
  $("#fName").onchange = e => { pushUndo(); sp.name = e.target.value; };
  $("#fBlocks").onchange = e => { pushUndo(); sp.blocks = Math.max(8, parseInt(e.target.value)||68); recomputeSpline(); rebuild3D(); renderAll(); };
  $("#fBase").onchange = e => { pushUndo(); sp.base = parseInt(e.target.value); };
  $("#fHoriz").onchange = e => { pushUndo(); sp.horizon = parseInt(e.target.value); };
  $("#fAtmo").onchange = e => { pushUndo(); sp.atmosphere = e.target.value || undefined; draw3D(); };
  $("#fWeather").onchange = e => { pushUndo(); if (e.target.value==="default") delete sp.weather; else sp.weather = e.target.value; };
  $("#fMarkers").onchange = e => { pushUndo(); sp.collision_markers = e.target.checked; recomputeSpline(); rebuild3D(); drawMap(); };
  $("#fShowAuto").onchange = e => { state.showAutoObjs = e.target.checked; drawMap(); };
  $("#fAutoTrees").onchange = e => { pushUndo(); auto.trees = e.target.checked; drawMap(); };
  $("#fAutoSigns").onchange = e => { pushUndo(); auto.corner_signs = e.target.checked; };
  $("#fAutoLamps").onchange = e => { pushUndo(); auto.lamps = e.target.checked; };
  $("#btnPresetOval").onclick = () => loadPreset("oval");
  $("#btnPresetHill").onclick = () => loadPreset("hill_run");
  $("#btnCopyCmd").onclick = () => { const c = `NFS_AUTORACE=1 NFS_AUTORACE_TRACK=${state.slot} ./build/nfs3hp ./build/game`; navigator.clipboard?.writeText(c); setStatus("Copied test cmd", "ok"); };
  $("#btnFrdShot").onclick = () => { const im = $("#frdShot"); im.style.display="block"; im.src = `/api/preview3d?slice=${Math.round(state.camSlice)}&orbit=0&mode=3d&t=${Date.now()}`; };
  $$("[data-mat]").forEach(sel => sel.onchange = () => { pushUndo(); if (sel.value) mats[sel.dataset.mat] = sel.value; else delete mats[sel.dataset.mat]; rebuild3D(); renderSidebar(); });
}

function renderAll() { drawMap(); drawElev(); draw3D(); renderSidebar(); }
function syncToolBtns() { $$("#tools button").forEach(x => x.classList.toggle("active", x.dataset.tool === state.tool)); }
function switchTab(name) {
  $$("#tabs button").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tabBody").forEach(p => p.classList.toggle("active", p.id === `tab-${name}`));
}

async function saveSpec() {
  setStatus("Saving...");
  const data = await (await fetch("/api/save", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(state.spec) })).json();
  setStatus(data.ok ? `Saved ${state.specPath.split("/").pop()}` : (data.error||"Save failed"), data.ok?"ok":"err");
}
async function buildTrackNow() {
  setStatus("Building...");
  const data = await (await fetch("/api/build", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(state.spec) })).json();
  if (data.ok) {
    const r = data.result;
    setStatus(`Built ${state.slot}: ${r.loop_m.toFixed(0)}m, ${(r.arena_share*100).toFixed(1)}%, tex ${r.texblocks}/2047`, "ok");
  } else setStatus(data.error || "Build failed", "err");
}
async function switchTrack(specPath, slot) {
  const data = await (await fetch("/api/switch", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ spec: specPath, slot }) })).json();
  if (data.ok) {
    state.spec = data.spec; state.specPath = data.specPath; state.slot = data.slot;
    state.selCp = 0; state.selObj = -1; state.selJump = -1; state.undoStack = []; state.redoStack = [];
    $("#btnBuild").textContent = `Build (${state.slot})`;
    recomputeSpline(); rebuild3D(); fitView(); renderAll(); setStatus(`Opened ${state.specPath.split("/").pop()} -> ${state.slot}`, "ok");
  } else setStatus(data.error || "Switch failed", "err");
}
async function loadPreset(kind) {
  const data = await (await fetch("/api/new-preset", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ preset: kind }) })).json();
  if (data.ok) {
    pushUndo(); state.spec = data.spec; state.selCp=0; state.selObj=-1; state.selJump=-1;
    recomputeSpline(); rebuild3D(); fitView(); renderAll(); setStatus(`Loaded ${kind}`, "ok");
  }
}

// Map mouse events
let drag = null;
const mapEl = $("#map");
mapEl.oncontextmenu = e => e.preventDefault();
mapEl.onmousemove = e => {
  const rect = mapEl.getBoundingClientRect(), sx = e.clientX-rect.left, sy = e.clientY-rect.top;
  if (state.gizmoMode && state.gizmoData && state.gizmoData.src === "2d") {
    applyGizmoMove("2d", e.clientX, e.clientY, e.shiftKey);
    return;
  }
  const [wx, wz] = s2w(sx, sy, mapEl);
  if (!drag && state.selObj >= 0 && (state.tool === "move" || state.tool === "obj")) {
    const gh = pickGizmo2D(sx, sy, mapEl);
    if (gh !== state.gizmoHover) {
      state.gizmoHover = gh;
      mapEl.style.cursor = gh === "pan" ? "move" : (gh === "rotate" ? "grab" : "");
      drawMap(); draw3D();
    }
  } else if (mapEl.style.cursor) {
    mapEl.style.cursor = "";
  }
  if (state.spline.length) {
    const h = nearestSlice(wx, wz), s = state.spline[h.slice];
    state.hoverSlice = h.slice; state.hoverAcross = h.across;
    state.hoverSurface = surfaceFromAcross(s, h.across); state.hoverSource = "2d";
    if (drag && drag.kind === "paint") { applyBrushAt(h.slice, state.hoverSurface); return; }
    if (drag && drag.kind === "sculpt") {
      if (drag.slice !== h.slice) { drag.slice = h.slice; applySculptDab(h.slice, drag.targetY); }
      return;
    }
    if (!drag && state.tool !== "move") {
      if (state.tool === "paint") updateHudHints();
      drawMap(); draw3D();
      if (state.tool === "sculpt") drawElev();
    }
  }
  if (!drag) return;
  if (drag.kind === "pan") {
    state.cam2d.x = drag.cx - (e.clientX-drag.x)/state.cam2d.scale;
    state.cam2d.z = drag.cz + (e.clientY-drag.y)/state.cam2d.scale;
    drawMap();
  } else if (drag.kind === "cp") {
    if (!drag.moved) { state.undoStack.push(drag.snap); state.redoStack = []; drag.moved = true; }
    state.spec.control_points[drag.idx].x = Math.round(wx); state.spec.control_points[drag.idx].z = Math.round(wz);
    recomputeSpline(); rebuild3D(); drawMap(); drawElev();
  } else if (drag.kind === "obj") {
    const h = nearestSlice(wx, wz), s = state.spline[h.slice];
    if (!drag.moved) { state.undoStack.push(drag.snap); state.redoStack = []; drag.moved = true; }
    const o = state.spec.objects[drag.idx]; o.slice = h.slice; o.across = h.across; o.up = autoUpForAcross(s, h.across);
    rebuild3D(); drawMap();
  } else if (drag.kind === "jump") {
    if (!drag.moved) { state.undoStack.push(drag.snap); state.redoStack = []; drag.moved = true; }
    state.spec.jumps[drag.idx].slice = nearestSlice(wx, wz).slice;
    recomputeSpline(); rebuild3D(); drawMap(); drawElev();
  }
};
mapEl.onmouseleave = () => { if (!drag) { state.hoverSlice = -1; drawMap(); draw3D(); drawElev(); } };
mapEl.onmousedown = e => {
  const rect = mapEl.getBoundingClientRect(), sx = e.clientX-rect.left, sy = e.clientY-rect.top;
  const [wx, wz] = s2w(sx, sy, mapEl), sl = state.spline, ns = sl.length;
  if (e.button === 0 && state.gizmoMode) {
    stopGizmoTransform();
    return;
  }
  if (e.button === 0 && state.selObj >= 0 && (state.tool === "move" || state.tool === "obj")) {
    const gHit = pickGizmo2D(sx, sy, mapEl);
    if (gHit) {
      startGizmoTransform(gHit, "2d", e.clientX, e.clientY);
      return;
    }
  }
  if (e.button === 1) { drag = { kind:"pan", x:e.clientX, y:e.clientY, cx:state.cam2d.x, cz:state.cam2d.z }; return; }
  if (e.button === 2) {
    if (ns) {
      let hitO = -1, bdO = 14;
      (state.spec.objects||[]).forEach((o, i) => {
        const s = sl[((parseInt(o.slice||0)%ns)+ns)%ns], [px, py] = w2s(s.x+s.rx*Number(o.across||0), s.z+s.rz*Number(o.across||0), mapEl);
        const d = Math.hypot(px-sx, py-sy); if (d < bdO) { bdO = d; hitO = i; }
      });
      if (hitO >= 0) { pushUndo(); state.spec.objects.splice(hitO, 1); state.selObj=-1; rebuild3D(); renderAll(); return; }
      let hitJ = -1, bdJ = 16;
      (state.spec.jumps||[]).forEach((j, i) => {
        const s = sl[((parseInt(j.slice||0)%ns)+ns)%ns], [px, py] = w2s(s.x, s.z, mapEl);
        const d = Math.hypot(px-sx, py-sy); if (d < bdJ) { bdJ = d; hitJ = i; }
      });
      if (hitJ >= 0) { pushUndo(); state.spec.jumps.splice(hitJ, 1); state.selJump=-1; recomputeSpline(); rebuild3D(); renderAll(); return; }
    }
    drag = { kind:"pan", x:e.clientX, y:e.clientY, cx:state.cam2d.x, cz:state.cam2d.z }; return;
  }
  if (state.tool === "paint" && ns) {
    const h = nearestSlice(wx, wz), s = sl[h.slice];
    pushUndo(); startPaintStroke(); drag = { kind: "paint", moved: true };
    applyBrushAt(h.slice, surfaceFromAcross(s, h.across)); return;
  }
  if (state.tool === "sculpt" && ns) {
    const h = nearestSlice(wx, wz);
    pushUndo();
    if (state.sculptMode === "jump") {
      stampJumpAt(h.slice);
    } else {
      const targetY = sl[h.slice].y;
      drag = { kind: "sculpt", slice: h.slice, targetY, moved: true };
      applySculptDab(h.slice, targetY);
      drag.timer = setInterval(() => {
        if (!drag || drag.kind !== "sculpt") return;
        applySculptDab(drag.slice, drag.targetY);
      }, 85);
    }
    return;
  }
  if (state.tool === "move") {
    let hit = -1, bd = 14;
    state.spec.control_points.forEach((cp, i) => { const [px, py] = w2s(cp.x, cp.z, mapEl); const d = Math.hypot(px-sx, py-sy); if (d < bd) { bd = d; hit = i; } });
    if (hit >= 0) {
      state.selCp = hit; drag = { kind:"cp", idx:hit, moved:false, snap:JSON.stringify(state.spec) };
      focus3DOnSlice(state.cpSlices[hit] || 0); switchTab("sculpt"); renderAll(); return;
    }
    if (ns) {
      let hitJ = -1, bdJ = 14;
      (state.spec.jumps||[]).forEach((j, i) => { const s = sl[((parseInt(j.slice||0)%ns)+ns)%ns], [px, py] = w2s(s.x, s.z, mapEl); const d = Math.hypot(px-sx, py-sy); if (d < bdJ) { bdJ = d; hitJ = i; } });
      if (hitJ >= 0) { state.selJump = hitJ; drag = { kind:"jump", idx:hitJ, moved:false, snap:JSON.stringify(state.spec) }; focus3DOnSlice(state.spec.jumps[hitJ].slice); switchTab("sculpt"); renderAll(); return; }
      let hitO = -1, bdO = 1e9;
      (state.spec.objects||[]).forEach((o, i) => {
        const s = sl[((parseInt(o.slice||0)%ns)+ns)%ns], [px, py] = w2s(s.x+s.rx*Number(o.across||0), s.z+s.rz*Number(o.across||0), mapEl);
        const rad = Math.max(14, objRadiusForType(o) * state.cam2d.scale);
        const d = Math.hypot(px-sx, py-sy);
        if (d <= rad && d < bdO) { bdO = d; hitO = i; }
      });
      if (hitO >= 0) { state.selObj = hitO; drag = { kind:"obj", idx:hitO, moved:false, snap:JSON.stringify(state.spec) }; focus3DOnSlice(state.spec.objects[hitO].slice); switchTab("objects"); renderAll(); return; }
    }
    drag = { kind:"pan", x:e.clientX, y:e.clientY, cx:state.cam2d.x, cz:state.cam2d.z };
  } else if (state.tool === "addcp" && ns) {
    const h = nearestSlice(wx, wz);
    insertCpAt(wx, wz, h.slice);
  } else if (state.tool === "obj" && ns) {
    const h = nearestSlice(wx, wz);
    pushUndo();
    const entry = buildPlaceObjectSpec(h.slice, h.across, null);
    (state.spec.objects || (state.spec.objects = [])).push(entry);
    state.selObj = state.spec.objects.length-1; rebuild3D(); switchTab("objects"); renderAll();
    setStatus(`Stamped ${entry.type} @ s${entry.slice}`, "ok");
  }
};
mapEl.onwheel = e => { e.preventDefault(); state.cam2d.scale = Math.max(0.08, Math.min(8, state.cam2d.scale*(e.deltaY<0?1.15:0.87))); drawMap(); };

// Elevation/Banking strip drag
const elevEl = $("#elev");
elevEl.onmousedown = e => {
  const rect = elevEl.getBoundingClientRect(), mx = e.clientX-rect.left, my = e.clientY-rect.top, m = elevMetrics(), ns = state.spline.length; if (!ns) return;
  const sx = i => m.padX + (i/Math.max(1,ns-1))*(m.w-m.padX*2);
  const sy = y => m.h - m.padBot - ((y-m.minY)/Math.max(1,m.maxY-m.minY))*(m.h-m.padTop-m.padBot);
  const sb = b => (m.padTop + m.h - m.padBot)*0.52 - (b/20)*40;
  let hit = -1, bd = 14;
  state.spec.control_points.forEach((cp, i) => {
    const py = state.elevMode === "bank" ? sb(Number(cp.bank_deg||0)) : sy(Number(cp.y||0));
    const d = Math.hypot(sx(state.cpSlices[i]||0)-mx, py-my); if (d < bd) { bd = d; hit = i; }
  });
  if (hit >= 0) { state.selCp = hit; drag = { kind:"elev", idx:hit, moved:false, snap:JSON.stringify(state.spec) }; focus3DOnSlice(state.cpSlices[hit]||0); switchTab("sculpt"); renderAll(); }
};
window.addEventListener("mousemove", e => {
  if (!drag || drag.kind !== "elev") return;
  const rect = elevEl.getBoundingClientRect(), py = e.clientY-rect.top, m = elevMetrics();
  if (!drag.moved) { state.undoStack.push(drag.snap); state.redoStack = []; drag.moved = true; }
  if (state.elevMode === "bank") {
    const midY = (m.padTop + m.h - m.padBot)*0.52;
    state.spec.control_points[drag.idx].bank_deg = Math.max(-15, Math.min(15, Math.round(((midY-py)/40)*20)));
  } else {
    const frac = 1 - (py-m.padTop)/Math.max(1, m.h-m.padTop-m.padBot);
    state.spec.control_points[drag.idx].y = Math.round((m.minY + frac*(m.maxY-m.minY))*2)/2;
  }
  recomputeSpline(); rebuild3D(); drawElev(); drawMap();
});
window.addEventListener("mouseup", () => {
  if (state.gizmoMode && state.gizmoData && state.gizmoData.src === "2d") {
    if (state.gizmoData.dragged) stopGizmoTransform();
    return;
  }
  const hadStroke = drag && drag.moved;
  stopSculptTimer();
  endPaintStroke();
  drag = null;
  if (hadStroke) renderSidebar();
});

// Wire buttons & shortcuts
$$("#tools button").forEach(b => b.onclick = () => {
  state.tool = b.dataset.tool; syncToolBtns(); updateHudHints();
  if (state.tool === "paint") switchTab("paint");
  if (state.tool === "sculpt" || state.tool === "move") switchTab("sculpt");
  if (state.tool === "obj") switchTab("objects");
  draw3D(); drawMap(); drawElev();
});
$$("#layouts button").forEach(b => b.onclick = () => {
  state.layout = b.dataset.layout;
  $$("#layouts button").forEach(x => x.classList.toggle("active", x === b));
  $("#viewSplit").className = state.layout === "split" ? "" : `mode-${state.layout}`;
  setTimeout(() => { drawMap(); drawElev(); draw3D(); }, 20);
});
$$("#tabs button").forEach(b => b.onclick = () => switchTab(b.dataset.tab));
$("#overlaySel").onchange = e => { state.overlay = e.target.value; drawMap(); };
$("#btnElevMode").onclick = e => { state.elevMode = state.elevMode==="alt"?"bank":"alt"; e.target.textContent = state.elevMode==="alt"?"Drag: Altitude":"Drag: Banking"; drawElev(); };
$("#btnCruise").onclick = e => { state.cruise = !state.cruise; e.target.innerHTML = state.cruise ? "&#10074;&#10074; Pause" : "&#9654; Cruise"; };
$("#chkFollow").onchange = e => { state.followSel = e.target.checked; };
$("#glSliceRange").oninput = e => { state.camSlice = parseInt(e.target.value); draw3D(); drawMap(); };
$("#btnFit").onclick = fitView; $("#btnUndo").onclick = undo; $("#btnRedo").onclick = redo;
$("#btnSave").onclick = saveSpec; $("#btnBuild").onclick = buildTrackNow;

window.addEventListener("keydown", e => {
  if (e.key === "Escape") {
    e.preventDefault();
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    if (state.gizmoMode) {
      stopGizmoTransform();
      return;
    }
    state.selObj = -1;
    state.selJump = -1;
    state.gizmoHover = null;
    state.tool = "move";
    syncToolBtns();
    updateHudHints();
    renderSidebar();
    draw3D();
    drawMap();
    drawElev();
    return;
  }
  if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); saveSpec(); }
  const ns = state.spline.length || 1;
  if (e.key === "w" || e.key === "W" || e.key === "ArrowUp") { state.camSlice = (state.camSlice + 3) % ns; $("#glSliceRange").value = Math.round(state.camSlice); draw3D(); drawMap(); }
  if (e.key === "s" || e.key === "S" || e.key === "ArrowDown") { state.camSlice = (state.camSlice - 3 + ns) % ns; $("#glSliceRange").value = Math.round(state.camSlice); draw3D(); drawMap(); }
  if (e.key === "a" || e.key === "A" || e.key === "ArrowLeft") { state.camYaw -= 0.08; draw3D(); drawMap(); }
  if (e.key === "d" || e.key === "D" || e.key === "ArrowRight") { state.camYaw += 0.08; draw3D(); drawMap(); }
  if (e.key === "q" || e.key === "Q") {
    if (state.tool === "obj") { state.placeYaw = ((state.placeYaw - 15) % 360 + 360) % 360; updateHudHints(); renderSidebar(); }
    else state.camYaw -= 0.1;
    draw3D(); drawMap();
  }
  if (e.key === "e" || e.key === "E") {
    if (state.tool === "obj") { state.placeYaw = ((state.placeYaw + 15) % 360 + 360) % 360; updateHudHints(); renderSidebar(); }
    else state.camYaw += 0.1;
    draw3D(); drawMap();
  }
  if ((e.key === "r" || e.key === "R" || e.key === "PageUp") && state.tool === "obj") {
    e.preventDefault();
    state.placeAlt = Math.max(-20, Math.min(200, state.placeAlt + 5));
    updateHudHints(); draw3D(); drawMap(); drawElev(); renderSidebar();
  }
  if ((e.key === "f" || e.key === "F" || e.key === "PageDown") && state.tool === "obj") {
    e.preventDefault();
    state.placeAlt = Math.max(-20, Math.min(200, state.placeAlt - 5));
    updateHudHints(); draw3D(); drawMap(); drawElev(); renderSidebar();
  }
  if (e.key === "[" || e.key === "]") {
    const dir = e.key === "]" ? 1 : -1;
    if (state.tool === "paint") state.brushSize = Math.max(4, Math.min(48, state.brushSize + dir * 2));
    else if (state.tool === "sculpt") state.sculptRadius = Math.max(6, Math.min(60, state.sculptRadius + dir * 2));
    else if (state.tool === "obj") state.placeScale = Math.max(0.3, Math.min(3.0, Math.round((state.placeScale + dir * 0.1) * 10) / 10));
    updateHudHints(); draw3D(); drawMap(); drawElev(); renderSidebar();
  }
  const tmap = { "1":"move", "2":"paint", "3":"sculpt", "4":"obj", "5":"addcp" };
  if (tmap[e.key]) $$("#tools button").find(b => b.dataset.tool === tmap[e.key])?.click();
});
window.addEventListener("resize", () => { drawMap(); drawElev(); draw3D(); });

(async function init() {
  initGL();
  const data = await (await fetch("/api/state")).json();
  state.spec = data.spec; state.assets = data.assets; state.tracksInfo = data.tracksInfo;
  state.slot = data.slot; state.specPath = data.specPath;
  $("#btnBuild").textContent = `Build (${state.slot})`;
  updateHudHints();
  recomputeSpline(); fitView(); rebuild3D(); renderAll();
  requestAnimationFrame(tickCruise);
})();
</script>
</body>
</html>
"""


class EditorState:
    def __init__(self, spec_path: Path, slot: str):
        self.spec_path = spec_path
        self.slot = slot
        self.assets = scan_assets()
        self.lock = threading.Lock()
        self._scene = None
        self._scene_key = None
        self._mat_cache_key = None
        self._mat_cache: dict[str, bytes] = {}
        self.spec = json.loads(spec_path.read_text(encoding="utf-8")) if spec_path.exists() else json.loads(json.dumps(STARTER_PRESETS["hill_run"]))

    def track_dir(self) -> Path:
        return build_track.pick_slot(self.slot)

    def invalidate_preview(self):
        with self.lock:
            self._scene = None
            self._scene_key = None

    def get_material_png(self, key: str) -> bytes | None:
        with self.lock:
            mats = self.spec.get("materials", {})
            ck = json.dumps(mats, sort_keys=True)
            if self._mat_cache_key != ck:
                imgs, mapping = build_track.build_material_library(mats, set(build_track.THEMES.keys()), [], 256)
                self._mat_cache = {}
                for name, (qfs_idx, _) in mapping.items():
                    idx = qfs_idx - build_track.HORIZON_SLOTS
                    buf = io.BytesIO()
                    imgs[idx].save(buf, format="PNG")
                    self._mat_cache[name] = buf.getvalue()
                self._mat_cache_key = ck
            return self._mat_cache.get(key)

    def get_scene(self):
        with self.lock:
            folder = self.track_dir()
            base = build_track.resolve_base_slot(self.spec.get("base", 0))
            frd, col = folder / f"tr{base:02x}.frd", folder / f"tr{base:02x}.col"
            if not frd.exists() or not col.exists():
                return None, None
            key = (str(frd), frd.stat().st_mtime_ns, base)
            if self._scene is None or self._scene_key != key:
                nodes = place_objects.nodes(folder, base)
                self._scene = place_objects.PreviewScene(frd, folder, base, nodes)
                self._scene_key = key
            return self._scene, self._scene.nodes


def make_handler(editor: EditorState):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_json(self, obj, code=200):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_png(self, png: bytes | None, cache_ctrl="max-age=60"):
            if not png:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", cache_ctrl)
            self.end_headers()
            self.wfile.write(png)

        def _read_json(self):
            ln = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(ln).decode("utf-8")) if ln else {}

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if parsed.path == "/":
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/api/state":
                self._send_json({"spec": editor.spec, "assets": editor.assets, "tracksInfo": list_specs_and_slots(),
                                 "slot": editor.slot, "specPath": str(editor.spec_path)})
                return
            if parsed.path == "/api/tracks":
                self._send_json(list_specs_and_slots())
                return
            if parsed.path == "/api/mat":
                self._send_png(editor.get_material_png(qs.get("key", [""])[0]), "no-store")
                return
            if parsed.path == "/api/asset":
                size = int(qs.get("size", ["64"])[0])
                self._send_png(load_asset_image(qs.get("path", [""])[0], size))
                return
            if parsed.path == "/api/mesh":
                data = load_mesh_bin(qs.get("path", [""])[0])
                if not data:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "max-age=300")
                self.end_headers()
                self.wfile.write(data)
                return
            if parsed.path == "/api/preview3d":
                slice_i = int(qs.get("slice", ["0"])[0])
                orbit = float(qs.get("orbit", ["0"])[0])
                mode = qs.get("mode", ["3d"])[0]
                scene, nodes = editor.get_scene()
                if scene is None or not nodes:
                    self._send_json({"ok": False, "error": "Track not built yet"}, 404)
                    return
                idx = max(0, min(len(nodes) - 1, slice_i))
                n = nodes[idx]
                png = (scene.render_top(n[0], n[2], n[1], idx, span=60.0, peel_ceiling=False, size=384)
                       if mode == "top" else scene.render_3d(n[0], n[2], n[1], idx, orbit_deg=orbit, size=384))
                self._send_png(png, "no-store")
                return
            self.send_error(404)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            try:
                payload = self._read_json()
                if parsed.path == "/api/save":
                    editor.spec = payload
                    editor.spec_path.parent.mkdir(parents=True, exist_ok=True)
                    editor.spec_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
                    self._send_json({"ok": True})
                    return
                if parsed.path == "/api/build":
                    editor.spec = payload
                    editor.spec_path.parent.mkdir(parents=True, exist_ok=True)
                    editor.spec_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
                    result = build_track.build_track_from_spec(
                        payload, slot=editor.slot, write_texturepack=True, overwrite_texturepack=True,
                        source_label=f"edit_track.py:{editor.spec_path.name}",
                    )
                    stale_rec = editor.track_dir() / "records.dat"
                    if stale_rec.exists():
                        stale_rec.unlink()
                    editor.invalidate_preview()
                    self._send_json({"ok": True, "result": {k: v for k, v in result.items() if k != "placed"}})
                    return
                if parsed.path == "/api/switch":
                    new_spec = build_track.resolve_repo_path(payload.get("spec", str(editor.spec_path))).resolve()
                    new_slot = str(payload.get("slot", editor.slot))
                    build_track.pick_slot(new_slot)
                    editor.slot, editor.spec_path = new_slot, new_spec
                    if new_spec.exists():
                        editor.spec = json.loads(new_spec.read_text(encoding="utf-8"))
                    editor.invalidate_preview()
                    self._send_json({"ok": True, "spec": editor.spec, "specPath": str(editor.spec_path), "slot": editor.slot})
                    return
                if parsed.path == "/api/new-preset":
                    name = payload.get("preset", "oval")
                    if name not in STARTER_PRESETS:
                        self._send_json({"ok": False, "error": f"Unknown preset {name}"}, 400)
                        return
                    self._send_json({"ok": True, "spec": json.loads(json.dumps(STARTER_PRESETS[name]))})
                    return
                self.send_error(404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, 500)

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Live 3D WebGL Track Studio for NFS3 (v3).")
    default_spec = TRACKS_SPEC_DIR / "raceway_1.json"
    if not default_spec.exists():
        default_spec = TRACKS_SPEC_DIR / "alpine_circuit.json"
    parser.add_argument("spec", type=Path, nargs="?", default=default_spec,
                        help="Track JSON spec file (created if missing)")
    parser.add_argument("--slot", default="trk012", help="Target track slot (e.g. trk012; must be >= 9)")
    parser.add_argument("--port", type=int, default=0, help="HTTP port (0 = auto free port)")
    parser.add_argument("--no-open", action="store_true", help="Do not open a web browser automatically")
    args = parser.parse_args()

    build_track.pick_slot(args.slot)
    editor = EditorState(args.spec.resolve(), args.slot)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(editor))
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print(f"[STUDIO] serving {args.spec} -> {args.slot} at {url}")
    print("[STUDIO] press Ctrl+C to stop")
    if not args.no_open:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[STUDIO] stopped")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
