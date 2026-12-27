"""Export the Blender white Nordic church to NFS III Recompiled NFM2 format + square atlas PNGs.

Generates:
  assets/objects/church/church.png      (2048x2048 RGBA, 4x3 grid of 512x512 material tiles)
  assets/objects/church/church_lit.png  (256x256 RGBA warm amber lit Gothic window glow)
  assets/objects/church/church.nfm      (NFM2 solid church mesh in Y-up meters, front = +Z)
  assets/objects/church/church_lit.nfm  (NFM2 land=2 night window glow mesh)

Usage:
  1. Generate textures standalone:
       python3 tools/export_church_nfm.py --textures-only
  2. Export meshes + textures inside Blender (with church.blend loaded or live scene):
       blender --background church.blend --python tools/export_church_nfm.py
     or call export_from_blender() via MCP execute_blender_code.
"""

from __future__ import annotations

import math
import os
import shutil
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "church"
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from track_model import write_model  # noqa: E402

# Placement parameters on Raceway #5 (trk016)
CHURCH_X = -193.9
CHURCH_Y = 6.00
CHURCH_Z = 388.8
CHURCH_YAW_DEG = 158.0

# Raceway #5 world sun vector (build_canyon_track.py:151)
SUN_WORLD = np.array([0.46, 0.62, -0.64], dtype=np.float64)
SUN_WORLD /= np.linalg.norm(SUN_WORLD)

# Atlas layout: 4 columns x 3 rows of 512x512 tiles in a 2048x2048 square PNG
ATLAS_SIZE = 2048
COLS, ROWS = 4, 4  # 4x4 grid of 512x512 tiles (square power-of-2; rows 0..2 used)
TILE = ATLAS_SIZE // COLS  # 512 px
PAD_PX = 20  # generous inset so clamped/mipmapped sampling never bleeds across tiles

# Map Blender object name -> (col, row, uv_world_scale_meters)
# Note: in PNG/NFM2, v=0 is top row (row=0) and v=1 is bottom row.
TILE_MAP = {
    "Church_Siding":       (0, 0, 2.2),
    "Church_Trim":         (1, 0, 2.0),
    "Church_SpireRoof":    (2, 0, 2.8),
    "Church_Cross":        (3, 0, 1.0),
    "Church_Foundation":   (0, 1, 2.2),
    "Church_Doors":        (1, 1, 1.4),
    "Church_WindowGlass":  (2, 1, 1.4),
    "Church_StepsLanding": (3, 1, 2.0),
    "Church_DoorHardware": (0, 2, 0.6),
    "Church_InteriorDark": (1, 2, 1.0),
    "Church_WindowBack":   (2, 2, 1.0),
}


def tile_uv_bounds(col: int, row: int, pad_px: int = PAD_PX):
    """Return (u0, v0, u1, v1) strictly inside tile (col, row)."""
    u0 = (col * TILE + pad_px) / ATLAS_SIZE
    u1 = ((col + 1) * TILE - pad_px) / ATLAS_SIZE
    v0 = (row * TILE + pad_px) / ATLAS_SIZE
    v1 = ((row + 1) * TILE - pad_px) / ATLAS_SIZE
    return u0, v0, u1, v1


# ==============================================================================
# Fast procedural noise helpers for the 2048x2048 texture atlas
# ==============================================================================
def _fbm(h: int, w: int, scales=(4, 8, 16, 32), weights=(0.45, 0.28, 0.17, 0.10), seed=0) -> np.ndarray:
    """Smooth tile-friendly value noise in [0, 1]."""
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w), dtype=np.float32)
    yy, xx = np.meshgrid(np.linspace(0, 1, h, endpoint=False), np.linspace(0, 1, w, endpoint=False), indexing="ij")
    for s, wt in zip(scales, weights):
        grid = rng.random((s, s), dtype=np.float32)
        gy = yy * s
        gx = xx * s
        y0 = np.floor(gy).astype(int) % s
        x0 = np.floor(gx).astype(int) % s
        y1 = (y0 + 1) % s
        x1 = (x0 + 1) % s
        fy = gy - np.floor(gy)
        fx = gx - np.floor(gx)
        # Smoothstep interpolation
        fy = fy * fy * (3.0 - 2.0 * fy)
        fx = fx * fx * (3.0 - 2.0 * fx)
        v = (
            grid[y0, x0] * (1 - fx) * (1 - fy)
            + grid[y0, x1] * fx * (1 - fy)
            + grid[y1, x0] * (1 - fx) * fy
            + grid[y1, x1] * fx * fy
        )
        out += v * wt
    mn, mx = out.min(), out.max()
    if mx > mn:
        out = (out - mn) / (mx - mn)
    return out


def _make_siding_tile(s: int) -> np.ndarray:
    """Crisp off-white painted vertical wood siding with subtle plank seams and grain."""
    n_big = _fbm(s, s, (4, 8, 16), (0.5, 0.3, 0.2), seed=1)
    n_grain = _fbm(s, s, (64, 128), (0.6, 0.4), seed=2)
    # Vertical plank grooves (~14 planks across tile)
    xs = np.linspace(0, 14, s, endpoint=False)
    frac = xs - np.floor(xs)
    # Slight batten raised highlight & seam shadow
    seam = np.exp(-((np.minimum(frac, 1.0 - frac)) / 0.045) ** 2)
    batten = np.where((frac > 0.36) & (frac < 0.64), 1.0, 0.0)
    batten_edge = np.exp(-((frac - 0.36) / 0.025) ** 2) + np.exp(-((frac - 0.64) / 0.025) ** 2)

    # Vertical wood grain modulation
    grain_v = np.mean(n_grain, axis=0, keepdims=True) * 0.6 + n_grain * 0.4

    base = 236.0 - 18.0 * seam[None, :] + 6.0 * batten[None, :] - 12.0 * batten_edge[None, :]
    base = base + (n_big - 0.5) * 14.0 + (grain_v - 0.5) * 8.0
    # Slight vertical weathering darker toward bottom
    vy = np.linspace(0.0, 1.0, s)[:, None]
    base = base - 5.0 * (vy ** 2)
    r = np.clip(base, 175, 250)
    g = np.clip(base + 1.0, 176, 251)
    b = np.clip(base + 4.0, 180, 253)
    return np.dstack([r, g, b]).astype(np.uint8)


def _make_trim_tile(s: int) -> np.ndarray:
    """Clean satin white architectural trim with subtle brush variation."""
    n = _fbm(s, s, (6, 16, 32), (0.5, 0.3, 0.2), seed=3)
    base = 242.0 + (n - 0.5) * 10.0
    return np.dstack([
        np.clip(base, 224, 252),
        np.clip(base + 0.5, 225, 252),
        np.clip(base + 2.0, 227, 254),
    ]).astype(np.uint8)


def _make_spire_roof_tile(s: int) -> np.ndarray:
    """Weathered dark charcoal standing-seam zinc/slate metal roof."""
    n_big = _fbm(s, s, (4, 8, 16, 32), (0.4, 0.3, 0.2, 0.1), seed=4)
    n_streak = _fbm(s, s, (32, 64), (0.6, 0.4), seed=5)
    # Vertical standing seams (6 seams per tile)
    xs = np.linspace(0, 6, s, endpoint=False)
    frac = xs - np.floor(xs)
    seam_hi = np.exp(-((frac - 0.03) / 0.022) ** 2)
    seam_lo = np.exp(-((frac - 0.97) / 0.022) ** 2)
    # Stretch weathering vertically
    ys = np.linspace(0, 1, s)[:, None]
    streak = 0.55 * np.repeat(n_streak[::4, :], 4, axis=0)[:s, :s] + 0.45 * n_big
    base = 56.0 + (streak - 0.5) * 34.0 + 18.0 * seam_hi[None, :] - 18.0 * seam_lo[None, :]
    base -= 6.0 * (ys ** 1.5)
    r = np.clip(base, 26, 108)
    g = np.clip(base + 1.5, 27, 110)
    b = np.clip(base + 5.0, 30, 118)
    return np.dstack([r, g, b]).astype(np.uint8)


def _make_cross_tile(s: int) -> np.ndarray:
    """Dark weathered wrought iron."""
    n = _fbm(s, s, (8, 24), (0.6, 0.4), seed=6)
    base = 34.0 + (n - 0.5) * 16.0
    return np.dstack([
        np.clip(base, 18, 56),
        np.clip(base + 1.0, 19, 58),
        np.clip(base + 3.0, 22, 62),
    ]).astype(np.uint8)


def _make_foundation_tile(s: int) -> np.ndarray:
    """Procedural Voronoi dark Icelandic basalt rubble stone with grey mortar joints."""
    rng = np.random.default_rng(7)
    n_pts = 56
    # Tileable jittered grid centers
    nx, ny = 8, 7
    pts_x = []
    pts_y = []
    tones = []
    for iy in range(ny):
        for ix in range(nx):
            pts_x.append((ix + 0.18 + 0.64 * rng.random()) / nx)
            pts_y.append((iy + 0.18 + 0.64 * rng.random()) / ny)
            tones.append(rng.uniform(0.0, 1.0))
    px = np.array(pts_x, dtype=np.float32)
    py = np.array(pts_y, dtype=np.float32)
    tones = np.array(tones, dtype=np.float32)

    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    d1 = np.full((s, s), 9.0, dtype=np.float32)
    d2 = np.full((s, s), 9.0, dtype=np.float32)
    idx1 = np.zeros((s, s), dtype=np.int32)
    # Periodic distance in 1x1 unit square
    for i in range(len(px)):
        dx = np.abs(xx - px[i])
        dx = np.minimum(dx, 1.0 - dx)
        dy = np.abs(yy - py[i])
        dy = np.minimum(dy, 1.0 - dy)
        # Slightly wider horizontally like coursed stone
        dist = np.sqrt((dx * 0.85) ** 2 + (dy * 1.15) ** 2)
        m1 = dist < d1
        d2 = np.where(m1, d1, np.minimum(d2, dist))
        d1 = np.where(m1, dist, d1)
        idx1 = np.where(m1, i, idx1)

    edge = d2 - d1
    mortar = np.clip(1.0 - (edge - 0.008) / 0.014, 0.0, 1.0)
    n_rock = _fbm(s, s, (12, 32, 64), (0.45, 0.35, 0.20), seed=8)
    stone_val = 22.0 + tones[idx1] * 38.0 + (n_rock - 0.5) * 24.0
    # Slight bevel darkening near mortar edge
    bevel = np.clip((edge - 0.010) / 0.025, 0.55, 1.0)
    stone_val *= bevel

    mortar_val = 92.0 + (n_rock - 0.5) * 22.0
    v = stone_val * (1.0 - mortar) + mortar_val * mortar
    r = np.clip(v * 0.98, 12, 140)
    g = np.clip(v * 1.00, 12, 142)
    b = np.clip(v * 1.04, 14, 148)
    return np.dstack([r, g, b]).astype(np.uint8)


def _make_doors_tile(s: int) -> np.ndarray:
    """Rich stained chestnut/mahogany wood with vertical grain and subtle satin sheen."""
    n_grain = _fbm(s, s, (16, 48, 96), (0.45, 0.35, 0.20), seed=9)
    n_plank = _fbm(s, s, (6, 12), (0.6, 0.4), seed=10)
    xs = np.linspace(0, 6, s, endpoint=False)
    frac = xs - np.floor(xs)
    # Wood ring waves stretched vertically
    ys = np.linspace(0, 1, s)[:, None]
    wave = np.sin((xs[None, :] * 5.0 + n_grain * 4.5 + ys * 1.2) * math.pi) * 0.5 + 0.5
    seam = np.exp(-((np.minimum(frac, 1.0 - frac)) / 0.03) ** 2)
    t = 0.55 * wave + 0.45 * n_plank
    r = 68.0 + 78.0 * t - 26.0 * seam[None, :]
    g = 28.0 + 40.0 * t - 14.0 * seam[None, :]
    b = 9.0 + 16.0 * t - 6.0 * seam[None, :]
    return np.dstack([np.clip(r, 24, 165), np.clip(g, 10, 86), np.clip(b, 4, 38)]).astype(np.uint8)


def _make_glass_tile(s: int) -> np.ndarray:
    """Cool overcast blue-grey reflective church glass with subtle sky/cloud reflection."""
    n = _fbm(s, s, (3, 6, 14), (0.5, 0.3, 0.2), seed=11)
    ys = np.linspace(0.0, 1.0, s)[:, None]
    # Brighter cool sky reflection near upper half, deeper slate lower half
    sky = (1.0 - ys) * 0.55 + n * 0.45
    r = 46.0 + 58.0 * sky
    g = 62.0 + 68.0 * sky
    b = 78.0 + 74.0 * sky
    return np.dstack([np.clip(r, 32, 130), np.clip(g, 44, 150), np.clip(b, 58, 175)]).astype(np.uint8)


def _make_steps_tile(s: int) -> np.ndarray:
    """Weathered dark-medium grey concrete steps and porch landing."""
    n = _fbm(s, s, (6, 16, 48), (0.45, 0.35, 0.20), seed=12)
    ys = np.linspace(0, 1, s)[:, None]
    v = 96.0 + (n - 0.5) * 42.0 - 12.0 * (ys ** 2)
    return np.dstack([np.clip(v, 54, 148), np.clip(v + 1, 55, 149), np.clip(v + 4, 58, 154)]).astype(np.uint8)


def _make_brass_tile(s: int) -> np.ndarray:
    """Warm brushed brass door hardware."""
    n = _fbm(s, s, (8, 24), (0.55, 0.45), seed=13)
    return np.dstack([
        np.clip(182.0 + (n - 0.5) * 32.0, 140, 215),
        np.clip(144.0 + (n - 0.5) * 26.0, 108, 175),
        np.clip(62.0 + (n - 0.5) * 18.0, 42, 86),
    ]).astype(np.uint8)


def _make_dark_tile(s: int) -> np.ndarray:
    """Deep cavity shadow (louver slots, porch ceiling, stair riser undercuts)."""
    n = _fbm(s, s, (8, 16), (0.6, 0.4), seed=14)
    v = 14.0 + (n - 0.5) * 8.0
    return np.dstack([np.clip(v, 6, 24), np.clip(v, 6, 24), np.clip(v + 2, 8, 28)]).astype(np.uint8)


def _make_window_back_tile(s: int) -> np.ndarray:
    """Cool slate shadow behind glass panes."""
    n = _fbm(s, s, (4, 12), (0.6, 0.4), seed=15)
    return np.dstack([
        np.clip(28.0 + (n - 0.5) * 18.0, 16, 46),
        np.clip(38.0 + (n - 0.5) * 20.0, 22, 58),
        np.clip(50.0 + (n - 0.5) * 24.0, 30, 74),
    ]).astype(np.uint8)


def generate_textures(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    """Create church.png (2048x2048 RGBA) and church_lit.png (256x256 RGBA)."""
    from PIL import Image
    out_dir.mkdir(parents=True, exist_ok=True)
    atlas = np.full((ATLAS_SIZE, ATLAS_SIZE, 4), 255, dtype=np.uint8)
    # Fill unused background with clean off-white so nothing weird ever samples black
    atlas[:, :, :3] = 236

    makers = {
        "Church_Siding": _make_siding_tile,
        "Church_Trim": _make_trim_tile,
        "Church_SpireRoof": _make_spire_roof_tile,
        "Church_Cross": _make_cross_tile,
        "Church_Foundation": _make_foundation_tile,
        "Church_Doors": _make_doors_tile,
        "Church_WindowGlass": _make_glass_tile,
        "Church_StepsLanding": _make_steps_tile,
        "Church_DoorHardware": _make_brass_tile,
        "Church_InteriorDark": _make_dark_tile,
        "Church_WindowBack": _make_window_back_tile,
    }
    for name, (col, row, _) in TILE_MAP.items():
        rgb = makers[name](TILE)
        y0, y1 = row * TILE, (row + 1) * TILE
        x0, x1 = col * TILE, (col + 1) * TILE
        atlas[y0:y1, x0:x1, :3] = rgb
        # Slight alpha < 255 (252) prevents NFS3's solid-surface rust/grain overlay from dirtying white siding
        # Wait: alpha 252 passes kAlphaRef (0.5) easily and stays visually completely opaque while keeping siding clean
        atlas[y0:y1, x0:x1, 3] = 250

    atlas_path = out_dir / "church.png"
    Image.fromarray(atlas, "RGBA").save(atlas_path, compress_level=6)

    # 256x256 warm amber stained-glow texture for night windows
    S = 256
    n = _fbm(S, S, (3, 7, 15), (0.5, 0.3, 0.2), seed=21)
    ys, xs = np.meshgrid(np.linspace(-1, 1, S), np.linspace(-1, 1, S), indexing="ij")
    glow_v = np.clip(1.0 - 0.32 * (xs * xs + ys * ys) + 0.18 * (n - 0.5), 0.35, 1.0)
    lit = np.zeros((S, S, 4), dtype=np.uint8)
    lit[:, :, 0] = np.clip(255 * glow_v, 0, 255).astype(np.uint8)
    lit[:, :, 1] = np.clip(198 * glow_v, 0, 255).astype(np.uint8)
    lit[:, :, 2] = np.clip(102 * glow_v, 0, 255).astype(np.uint8)
    lit[:, :, 3] = 255
    lit_path = out_dir / "church_lit.png"
    Image.fromarray(lit, "RGBA").save(lit_path, compress_level=6)
    return atlas_path, lit_path


# ==============================================================================
# Coordinate conversion & baked shading
# ==============================================================================
def blender_to_nfm(v):
    """Blender (bx, by, bz) [Z-up, front=-Y] -> NFM2 (mx, my, mz) [Y-up, front=+Z], det=+1."""
    return np.array([v[0], v[2], -v[1]], dtype=np.float64)


def world_sun_to_model(yaw_deg: float) -> np.ndarray:
    """Rotate Raceway #5's world SUN into church local space using inverse yaw rotation."""
    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    # native_world_objects.cpp: local X -> (c, 0, s), local Z -> (-s, 0, c)
    # So dot(world_dir, local_X) = c*wx + s*wz ; dot(world_dir, local_Z) = -s*wx + c*wz
    sx, sy, sz = SUN_WORLD
    return np.array([c * sx + s * sz, sy, -s * sx + c * sz], dtype=np.float64)


def lit_shade(n: np.ndarray, sun_local: np.ndarray, obj_name: str, pos: np.ndarray) -> float:
    """Match port_city_props.py lit(n) plus subtle architectural cavity AO."""
    d = max(0.0, float(np.dot(n, sun_local)))
    s = 0.62 + 0.44 * d + 0.07 * float(n[1])
    s = max(0.32, min(1.06, s))

    # Architectural micro-contrast:
    if obj_name == "Church_Siding":
        # Slightly darken flat inner wall panels vs proud vertical siding ribs so ribs pop
        # Front nave/tower wall planes are at mz ~ 0.0 or 2.42; side planes at |mx| ~ 1.92 or 5.18
        if (abs(pos[2] - 2.42) < 0.015 or abs(pos[2]) < 0.015 or
                abs(abs(pos[0]) - 1.92) < 0.015 or abs(abs(pos[0]) - 5.18) < 0.015):
            s *= 0.90
        # Gentle vertical ground AO near stone plinth
        if pos[1] < 1.6:
            s *= 0.92 + 0.08 * max(0.0, (pos[1] - 0.9) / 0.7)
        # Shadow directly under porch overhang around front door (local front +Z)
        if pos[2] > 2.3 and abs(pos[0]) < 1.7 and pos[1] < 4.9:
            s *= 0.80
    elif obj_name == "Church_Trim":
        # Under-eave soffits darkened slightly
        if n[1] < -0.5:
            s *= 0.78
    elif obj_name == "Church_Doors":
        # Doors sit recessed under the porch roof
        s *= 0.88
    elif obj_name == "Church_StepsLanding":
        # Ground contact darkening
        s *= 0.88 + 0.12 * min(1.0, max(0.0, pos[1] / 1.0))
    elif obj_name == "Church_Foundation":
        # Slight ground-line darkening on stone foundation
        s *= 0.82 + 0.18 * min(1.0, max(0.0, (pos[1] + 0.2) / 1.0))
    elif obj_name == "Church_InteriorDark":
        s = 0.30
    elif obj_name == "Church_WindowGlass":
        s = max(0.85, s)
    elif obj_name == "Church_WindowBack":
        s = 0.45

    return float(max(0.28, min(1.08, s)))


def planar_uv_in_tile(verts_nfm: np.ndarray, n: np.ndarray, tile_entry: tuple[int, int, float]) -> np.ndarray:
    """Compute planar UVs along dominant face axis, strictly clamped inside the padded tile."""
    col, row, scale_m = tile_entry
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    span_u = u1 - u0
    span_v = v1 - v0

    an = np.abs(n)
    if an[1] >= an[0] and an[1] >= an[2]:
        # Horizontal surface (roof cap, steps, landing, ground) -> project XZ
        pu, pv = verts_nfm[:, 0], verts_nfm[:, 2]
    elif an[0] >= an[2]:
        # Left/right wall -> project ZY
        pu, pv = verts_nfm[:, 2], verts_nfm[:, 1]
    else:
        # Front/back wall -> project XY
        pu, pv = verts_nfm[:, 0], verts_nfm[:, 1]

    # Map each face's local coordinates onto the tile using modulo anchor per triangle so faces stay inside [u0, u1]
    cu = math.floor(float(pu.mean()) / scale_m) * scale_m
    cv = math.floor(float(pv.mean()) / scale_m) * scale_m
    fu = np.clip((pu - cu) / scale_m, 0.0, 1.0)
    fv = np.clip((pv - cv) / scale_m, 0.0, 1.0)

    # Note: v=0 is PNG top -> flip vertical axis so top of building maps toward smaller v
    tu = u0 + fu * span_u
    tv = v1 - fv * span_v
    return np.column_stack([tu, tv])


def add_foundation_skirt(corners_list, tris_list, sun_local: np.ndarray, skirt_depth: float = 1.6):
    """Add subterranean dark basalt stone foundation skirt from my = -skirt_depth to my = 0.05."""
    # Footprints in NFM2 (mx, mz = bx, -by): nave, tower, porch left/right
    boxes = [
        (-5.22, 5.22, -12.24, 0.04),   # nave
        (-1.96, 1.96, -0.08, 2.46),    # tower
        (-1.68, -1.10, 2.38, 3.80),    # porch left pier
        (1.10, 1.68, 2.38, 3.80),      # porch right pier
    ]
    tile_entry = TILE_MAP["Church_Foundation"]
    y0, y1 = -skirt_depth, 0.08
    for x0, x1, z0, z1 in boxes:
        quads = [
            ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], np.array([0, 0, 1.0])),   # front (+Z)
            ([(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)], np.array([0, 0, -1.0])),  # back (-Z)
            ([(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)], np.array([1.0, 0, 0])),   # right (+X)
            ([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], np.array([-1.0, 0, 0])),  # left (-X)
        ]
        for pts, n in quads:
            arr = np.array(pts, dtype=np.float64)
            uvs = planar_uv_in_tile(arr, n, tile_entry)
            sh = lit_shade(n, sun_local, "Church_Foundation", arr.mean(axis=0)) * 0.78
            base = len(corners_list)
            for p, uv in zip(arr, uvs):
                corners_list.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris_list.append([base, base + 1, base + 2])
            tris_list.append([base, base + 2, base + 3])


def export_from_blender(out_dir: Path = OUT_DIR, yaw_deg: float = CHURCH_YAW_DEG, skip_textures: bool = False) -> dict:
    """Export all church meshes from the active Blender scene into NFM2 + atlas PNGs."""
    import bpy
    import bmesh

    out_dir.mkdir(parents=True, exist_ok=True)
    if skip_textures:
        atlas_path = out_dir / "church.png"
        lit_path = out_dir / "church_lit.png"
    else:
        atlas_path, lit_path = generate_textures(out_dir)
    sun_local = world_sun_to_model(yaw_deg)

    corners = []
    tris = []
    lit_corners = []
    lit_tris = []
    obj_stats = {}

    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj_name, tile_entry in TILE_MAP.items():
        obj = bpy.data.objects.get(obj_name)
        if obj is None or obj.type != "MESH":
            continue
        eval_obj = obj.evaluated_get(depsgraph)
        mesh = eval_obj.to_mesh()
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.transform(obj.matrix_world)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()

        tri_count = 0
        for f in bm.faces:
            if len(f.verts) != 3:
                continue
            pts_nfm = np.array([blender_to_nfm(v.co) for v in f.verts], dtype=np.float64)
            # Compute outward normal in NFM2 space
            e1 = pts_nfm[1] - pts_nfm[0]
            e2 = pts_nfm[2] - pts_nfm[0]
            n = np.cross(e1, e2)
            ln = np.linalg.norm(n)
            if ln < 1e-8:
                continue
            n /= ln

            uvs = planar_uv_in_tile(pts_nfm, n, tile_entry)
            sh = lit_shade(n, sun_local, obj_name, pts_nfm.mean(axis=0))

            base = len(corners)
            for p, uv in zip(pts_nfm, uvs):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([base, base + 1, base + 2])
            tri_count += 1

            # Collect warm glowing night window panes (outward-facing glass only, offset slightly outward)
            if obj_name == "Church_WindowGlass":
                center = pts_nfm.mean(axis=0)
                if abs(n[1]) < 0.25 and ln > 0.005 and (center[0] * n[0] + center[2] * n[2]) > 0.01:
                    pts_off = pts_nfm + n * 0.016
                    lbase = len(lit_corners)
                    luvs = np.array([[0.15, 0.15], [0.85, 0.15], [0.50, 0.85]], dtype=np.float64)
                    for p, uv in zip(pts_off, luvs):
                        lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], 0.88])
                    lit_tris.append([lbase, lbase + 1, lbase + 2])

        obj_stats[obj_name] = tri_count
        bm.free()
        eval_obj.to_mesh_clear()

    # Add subterranean stone skirt so foundation sits solidly in terrain
    add_foundation_skirt(corners, tris, sun_local, skirt_depth=1.6)

    church_nfm = out_dir / "church.nfm"
    write_model(church_nfm, corners, tris, ("church.png",), land=False)

    lit_nfm = out_dir / "church_lit.nfm"
    write_model(lit_nfm, lit_corners, lit_tris, ("church_lit.png",), land=2)

    return {
        "church_nfm": str(church_nfm),
        "church_png": str(atlas_path),
        "church_lit_nfm": str(lit_nfm),
        "church_lit_png": str(lit_path),
        "vertices": len(corners),
        "triangles": len(tris),
        "lit_vertices": len(lit_corners),
        "lit_triangles": len(lit_tris),
        "objects": obj_stats,
        "bounds_min": np.asarray(corners)[:, :3].min(axis=0).round(3).tolist(),
        "bounds_max": np.asarray(corners)[:, :3].max(axis=0).round(3).tolist(),
    }


def main():
    if "--textures-only" in sys.argv:
        a, l = generate_textures(OUT_DIR)
        print(f"Generated {a} and {l}")
        return
    try:
        import bpy  # noqa: F401
    except ImportError:
        a, l = generate_textures(OUT_DIR)
        print(f"No bpy module; generated textures only: {a}, {l}")
        return
    stats = export_from_blender(OUT_DIR, CHURCH_YAW_DEG)
    print(stats)


if __name__ == "__main__":
    main()
