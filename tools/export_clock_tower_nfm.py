"""Export the Blender Victorian Gothic clock tower to NFS III NFM2 format with hour-precision clock hands.

Generates (NOT inserted into any track props.txt and no src/ changes):
  assets/objects/clock_tower/clock_tower.png          (2048x2048 RGBA, alpha=250; 512x512 tiles + 1024x1024 clock dial)
  assets/objects/clock_tower/clock_tower_lit.png      (1024x1024 RGBA additive backlit milk-glass clock dial)
  assets/objects/clock_tower/clock_tower.nfm          (NFM2 land=0 tower without hands, 21.15 m tall, Y-up)
  assets/objects/clock_tower/clock_tower_lit.nfm      (NFM2 land=2 night backlit clock dials behind hands)
  assets/objects/clock_tower/clock_tower_hands.nfm    (NFM2 land=0, 12 animation frames for 00:00/12:00 .. 11:00/23:00)
  assets/objects/clock_tower/clock_tower_hands_00.nfm .. clock_tower_hands_11.nfm (12 static single-hour backups)

Exact hour selection in-game (thrashmodels.cpp:1254-1263):
  o.phase = -(1.0f + float(hour % 12) / 11.0f);  // hits frame (hour % 12) with zero interpolation

Usage:
  1. Generate textures (system python3 with PIL + numpy):
       python3 tools/export_clock_tower_nfm.py --textures-only
  2. Export NFM2s + render verification views (headless Blender 5.3):
       /snap/blender/7928/blender --background /home/leo/.gemini/antigravity/scratch/clock_tower_3d/clock_tower.blend \\
         --python tools/export_clock_tower_nfm.py -- --export
  3. Validate all binary NFM2 headers, byte sizes, frames, UVs & PNGs:
       python3 tools/export_clock_tower_nfm.py --validate
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "clock_tower"
SRC_DIR = Path("/home/leo/.gemini/antigravity/scratch/clock_tower_3d")
CLOCK_DIAL_SRC = SRC_DIR / "clock_dial.png"
SCRATCH_DIR = Path("/home/leo/.gemini/antigravity/brain/e0bea204-c99c-4287-80f1-a445f1096db8/scratch")
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from track_model import write_model  # noqa: E402

SUN_WORLD = np.array([0.46, 0.62, -0.64], dtype=np.float64)
SUN_WORLD /= np.linalg.norm(SUN_WORLD)

# Atlas layout: 2048x2048 RGBA
# Rows 0..1 and (0,2): 512x512 material tiles (PAD_PX=20)
# Bottom-right 1024x1024 quadrant [1024:2048, 1024:2048]: high-res clock_dial.png (DIAL_PAD=16)
ATLAS_SIZE = 2048
TILE = 512
PAD_PX = 20
DIAL_X0, DIAL_Y0, DIAL_SIZE, DIAL_PAD = 1024, 1024, 1024, 16

TILE_MAP = {
    "CT_RedBrickWall":         (0, 0, 2.0, 2.09),
    "CT_WhiteLimestoneQuoins": (1, 0, 1.8, 1.8),
    "CT_StoneTrim":            (2, 0, 2.0, 2.0),
    "CT_ShingleRoof":          (3, 0, 1.6, 1.2),
    "CT_ZincCapAndRibs":       (0, 1, 1.6, 1.6),
    "CT_ClockMetal":           (1, 1, 0.8, 0.8),
    "CT_WindowMullions":       (2, 1, 1.0, 1.0),
    "CT_WindowGlass":          (3, 1, 1.2, 1.2),
    "CT_InteriorDark":         (0, 2, 1.0, 1.0),
}

# Exact dimensions matching build_clock_tower.py
WALL_HW = 1.92
SHAFT_Z0 = 0.30
SHAFT_Z1 = 14.95
PLINTH_HW = 2.48
CLOCK_Z = 13.05
CLOCK_R = 1.07

ROOF_PROF = [
    (16.02, 2.66),
    (16.16, 2.44),
    (16.36, 2.18),
    (16.62, 1.93),
    (16.92, 1.72),
    (17.55, 1.38),
    (18.18, 1.04),
    (18.75, 0.74),
    (19.25, 0.50),
]


def tile_uv_bounds(col: int, row: int, pad_px: int = PAD_PX):
    u0 = (col * TILE + pad_px) / ATLAS_SIZE
    u1 = ((col + 1) * TILE - pad_px) / ATLAS_SIZE
    v0 = (row * TILE + pad_px) / ATLAS_SIZE
    v1 = ((row + 1) * TILE - pad_px) / ATLAS_SIZE
    return u0, v0, u1, v1


def dial_uv_from_local(lu: float, lv: float) -> tuple[float, float]:
    """Map Blender dial UV [0,1] (v_up) -> bottom-right 1024x1024 quadrant of clock_tower.png (v_down)."""
    u = (DIAL_X0 + DIAL_PAD + lu * (DIAL_SIZE - 2 * DIAL_PAD)) / ATLAS_SIZE
    v = (DIAL_Y0 + DIAL_PAD + (1.0 - lv) * (DIAL_SIZE - 2 * DIAL_PAD)) / ATLAS_SIZE
    return u, v


# ==============================================================================
# Procedural tiles for the 2048x2048 atlas + backlit clock_tower_lit.png
# ==============================================================================
def _fbm(h: int, w: int, scales=(4, 8, 16, 32), weights=(0.45, 0.28, 0.17, 0.10), seed=0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w), dtype=np.float32)
    yy, xx = np.meshgrid(np.linspace(0, 1, h, endpoint=False), np.linspace(0, 1, w, endpoint=False), indexing="ij")
    for s, wt in zip(scales, weights):
        grid = rng.random((s, s), dtype=np.float32)
        gy, gx = yy * s, xx * s
        y0, x0 = np.floor(gy).astype(int) % s, np.floor(gx).astype(int) % s
        y1, x1 = (y0 + 1) % s, (x0 + 1) % s
        fy, fx = gy - np.floor(gy), gx - np.floor(gx)
        fy = fy * fy * (3.0 - 2.0 * fy)
        fx = fx * fx * (3.0 - 2.0 * fx)
        out += (
            grid[y0, x0] * (1 - fx) * (1 - fy)
            + grid[y0, x1] * fx * (1 - fy)
            + grid[y1, x0] * (1 - fx) * fy
            + grid[y1, x1] * fx * fy
        ) * wt
    mn, mx = out.min(), out.max()
    return (out - mn) / (mx - mn) if mx > mn else out


def _make_red_brick_tile(s: int) -> np.ndarray:
    """Rich weathered red-brown / terracotta Victorian coursed brick."""
    rng = np.random.default_rng(1892)
    n_mac = _fbm(s, s, (4, 8, 16), (0.5, 0.3, 0.2), seed=201)
    n_grn = _fbm(s, s, (24, 64, 128), (0.45, 0.35, 0.20), seed=202)
    n_rows, n_cols = 12, 6
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    ry = yy * n_rows
    ri, fy = np.floor(ry).astype(np.int32) % n_rows, ry - np.floor(ry)
    cx = (xx * n_cols + (ri % 2) * 0.5) % n_cols
    ci, fx = np.floor(cx).astype(np.int32) % n_cols, cx - np.floor(cx)

    palette = np.array([
        [136, 56, 40], [156, 72, 48], [116, 50, 38], [168, 86, 58],
        [98, 46, 36],  [144, 66, 44], [126, 60, 44],
    ], dtype=np.float32)
    bc = np.zeros((n_rows, n_cols, 3), dtype=np.float32)
    for r in range(n_rows):
        for c in range(n_cols):
            bc[r, c] = np.clip(palette[rng.integers(0, len(palette))] + rng.uniform(-14, 14, 3), 48, 200)
    rgb = bc[ri, ci]
    ey, ex = np.minimum(fy, 1.0 - fy), np.minimum(fx, 1.0 - fx)
    wob = (n_grn - 0.5) * 0.014
    mortar = np.maximum(
        np.clip(1.0 - (ey + wob - 0.055) / 0.032, 0.0, 1.0),
        np.clip(1.0 - (ex + wob - 0.035) / 0.025, 0.0, 1.0),
    )
    bevel = np.minimum(np.clip((ey - 0.058) / 0.09, 0.78, 1.0), np.clip((ex - 0.038) / 0.06, 0.80, 1.0))
    rgb = rgb * bevel[:, :, None] * (0.76 + 0.38 * n_mac[:, :, None]) + (n_grn[:, :, None] - 0.5) * 22.0
    mrgb = np.array([138.0, 130.0, 118.0], dtype=np.float32) + (n_grn[:, :, None] - 0.5) * 24.0
    return np.clip(rgb * (1.0 - mortar[:, :, None]) + mrgb * mortar[:, :, None], 24, 215).astype(np.uint8)


def _make_white_limestone_tile(s: int) -> np.ndarray:
    """Bright weathered off-white / cream ornamental limestone for corner quoins & buttresses."""
    n_big = _fbm(s, s, (4, 8, 16), (0.5, 0.3, 0.2), seed=203)
    n_fine = _fbm(s, s, (24, 64, 128), (0.5, 0.3, 0.2), seed=204)
    base = 224.0 + (n_big - 0.5) * 30.0 + (n_fine - 0.5) * 16.0
    return np.dstack([
        np.clip(base, 174, 246),
        np.clip(base - 2.0, 172, 244),
        np.clip(base - 10.0, 162, 236),
    ]).astype(np.uint8)


def _make_stone_trim_tile(s: int) -> np.ndarray:
    """Cool weathered buff-grey architectural limestone (belt courses, plinth, Gothic voussoirs)."""
    n_big = _fbm(s, s, (4, 10, 24), (0.5, 0.3, 0.2), seed=205)
    n_fine = _fbm(s, s, (24, 72), (0.6, 0.4), seed=206)
    v = 152.0 + (n_big - 0.5) * 38.0 + (n_fine - 0.5) * 20.0
    return np.dstack([
        np.clip(v + 2.0, 96, 206),
        np.clip(v + 2.0, 96, 206),
        np.clip(v - 4.0, 90, 198),
    ]).astype(np.uint8)


def _make_shingle_roof_tile(s: int) -> np.ndarray:
    """Weathered warm golden-brown / aged ochre-tan overlapping wood shingles."""
    rng = np.random.default_rng(1899)
    n_mac = _fbm(s, s, (4, 8, 16), (0.5, 0.3, 0.2), seed=207)
    n_grn = _fbm(s, s, (32, 96), (0.6, 0.4), seed=208)
    n_rows, n_cols = 6, 8
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    ry = yy * n_rows
    ri, fy = np.floor(ry).astype(np.int32) % n_rows, ry - np.floor(ry)
    cx = (xx * n_cols + (ri % 2) * 0.5) % n_cols
    ci, fx = np.floor(cx).astype(np.int32) % n_cols, cx - np.floor(cx)

    tones = rng.uniform(-24.0, 24.0, size=(n_rows, n_cols, 1)).astype(np.float32)
    base = np.array([154.0, 122.0, 74.0], dtype=np.float32) + tones[ri, ci]
    # Vertical wood grain streaks per shingle
    grain_v = np.mean(n_grn, axis=0, keepdims=True) * 0.55 + n_grn * 0.45
    base = base * (0.76 + 0.38 * n_mac[:, :, None]) + (grain_v[:, :, None] - 0.5) * 32.0
    # Strong horizontal lap shadow at bottom of each shingle course (fy near 1) + narrow vertical split
    lap = np.exp(-(((1.0 - fy) / 0.11) ** 2))
    gap_y = np.where(fy > 0.92, 1.0, 0.0)
    gap_x = np.clip(1.0 - (np.minimum(fx, 1.0 - fx) - 0.015) / 0.025, 0.0, 1.0)
    shade = 1.0 - 0.48 * lap - 0.38 * gap_x
    rgb = base * shade[:, :, None] * (1.0 - 0.55 * gap_y[:, :, None])
    return np.clip(rgb, 24, 218).astype(np.uint8)


def _make_zinc_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (6, 18, 48), (0.5, 0.3, 0.2), seed=209)
    v = 132.0 + (n - 0.5) * 36.0
    return np.dstack([np.clip(v - 6, 86, 178), np.clip(v + 2, 92, 188), np.clip(v + 14, 104, 204)]).astype(np.uint8)


def _make_clock_metal_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (8, 24), (0.6, 0.4), seed=210)
    v = 26.0 + (n - 0.5) * 14.0
    return np.dstack([np.clip(v, 12, 44), np.clip(v + 1, 13, 45), np.clip(v + 3, 15, 48)]).astype(np.uint8)


def _make_mullions_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (8, 24), (0.6, 0.4), seed=211)
    v = 136.0 + (n - 0.5) * 24.0
    return np.dstack([np.clip(v, 98, 172), np.clip(v + 3, 102, 176), np.clip(v + 7, 106, 182)]).astype(np.uint8)


def _make_glass_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (3, 7, 15), (0.5, 0.3, 0.2), seed=212)
    ys = np.linspace(0.0, 1.0, s)[:, None]
    sky = (1.0 - ys) * 0.50 + n * 0.50
    return np.dstack([np.clip(24 + 28 * sky, 14, 68), np.clip(32 + 34 * sky, 20, 82), np.clip(44 + 42 * sky, 28, 98)]).astype(np.uint8)


def _make_dark_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (8, 16), (0.6, 0.4), seed=213)
    v = 12.0 + (n - 0.5) * 6.0
    return np.dstack([np.clip(v, 6, 20), np.clip(v + 1, 7, 22), np.clip(v + 3, 9, 25)]).astype(np.uint8)


def generate_textures(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    atlas[:, :, :3] = 140
    atlas[:, :, 3] = 250

    makers = {
        "CT_RedBrickWall":         _make_red_brick_tile,
        "CT_WhiteLimestoneQuoins": _make_white_limestone_tile,
        "CT_StoneTrim":            _make_stone_trim_tile,
        "CT_ShingleRoof":          _make_shingle_roof_tile,
        "CT_ZincCapAndRibs":       _make_zinc_tile,
        "CT_ClockMetal":           _make_clock_metal_tile,
        "CT_WindowMullions":       _make_mullions_tile,
        "CT_WindowGlass":          _make_glass_tile,
        "CT_InteriorDark":         _make_dark_tile,
    }
    for name, (col, row, _, _) in TILE_MAP.items():
        y0, y1 = row * TILE, (row + 1) * TILE
        x0, x1 = col * TILE, (col + 1) * TILE
        atlas[y0:y1, x0:x1, :3] = makers[name](TILE)
        atlas[y0:y1, x0:x1, 3] = 250

    # Copy high-res clock_dial.png into bottom-right 1024x1024 quadrant with 16 px edge-replicated border
    dial_im = Image.open(CLOCK_DIAL_SRC).convert("RGB")
    inner_d = DIAL_SIZE - 2 * DIAL_PAD
    dial_rs = np.asarray(dial_im.resize((inner_d, inner_d), Image.Resampling.LANCZOS), dtype=np.uint8)
    dial_pad = np.pad(dial_rs, ((DIAL_PAD, DIAL_PAD), (DIAL_PAD, DIAL_PAD), (0, 0)), mode="edge")
    atlas[DIAL_Y0:DIAL_Y0 + DIAL_SIZE, DIAL_X0:DIAL_X0 + DIAL_SIZE, :3] = dial_pad
    atlas[DIAL_Y0:DIAL_Y0 + DIAL_SIZE, DIAL_X0:DIAL_X0 + DIAL_SIZE, 3] = 250

    atlas_path = out_dir / "clock_tower.png"
    Image.fromarray(atlas, "RGBA").save(atlas_path, compress_level=6)

    # 1024x1024 additive warm backlit milk-glass clock dial (black numerals cut out!)
    S = 1024
    dial_f = np.asarray(dial_im.resize((S, S), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
    lum = dial_f.mean(axis=2)  # white milk-glass ~ 0.95, black numerals/ticks ~ 0.09
    yy, xx = np.meshgrid(np.linspace(-1, 1, S), np.linspace(-1, 1, S), indexing="ij")
    rr = np.hypot(xx, yy)
    circle_mask = np.clip((0.975 - rr) / 0.03, 0.0, 1.0)
    # Soft warmer golden glow brightest at center of milk-glass, zero on black ink numerals/ticks
    radial_warm = np.clip(1.0 - 0.24 * (rr ** 1.8), 0.55, 1.0)
    ink_cut = np.clip((lum - 0.22) / 0.55, 0.0, 1.0)
    intensity = ink_cut * radial_warm * circle_mask
    glow = np.dstack([
        intensity * 1.00,
        intensity * 0.80,
        intensity * 0.44,
    ])
    alpha = np.clip(glow.max(axis=2), 0.0, 1.0)
    tone = np.clip(glow / np.maximum(glow.max(axis=2, keepdims=True), 1e-4), 0.0, 1.0)
    lit_path = out_dir / "clock_tower_lit.png"
    Image.fromarray(np.clip(np.dstack([tone, alpha]) * 255.0, 0, 255).astype(np.uint8), "RGBA").save(lit_path, compress_level=6)
    return atlas_path, lit_path


# ==============================================================================
# Coordinate conversion, UV helpers, shading & hour-precision hands generator
# ==============================================================================
def blender_to_nfm(v):
    """Blender (bx, by, bz) [Z-up, front=-Y] -> NFM2 (mx, my, mz) [Y-up, front=+Z], det=+1."""
    return np.array([v[0], v[2], -v[1]], dtype=np.float64)


def face_basis_nfm(fi: int, hw: float = WALL_HW):
    """4 cardinal faces in NFM2 space: 0=+Z (front), 1=+X (right), 2=-Z (back), 3=-X (left).

    u points strictly to viewer's RIGHT when looking AT the clock face from outside; v is +Y (up).
    """
    ang = -math.pi * 0.5 + fi * (math.pi * 0.5)
    n_bl = np.array([math.cos(ang), math.sin(ang), 0.0])
    u_bl = np.array([-math.sin(ang), math.cos(ang), 0.0])
    v_bl = np.array([0.0, 0.0, 1.0])
    o_nfm = blender_to_nfm(n_bl * hw)
    u_nfm = blender_to_nfm(u_bl)
    v_nfm = blender_to_nfm(v_bl)
    n_nfm = blender_to_nfm(n_bl)
    return o_nfm, u_nfm, v_nfm, n_nfm


def lit_shade(n: np.ndarray, obj_name: str, pos: np.ndarray) -> float:
    d = max(0.0, float(np.dot(n, SUN_WORLD)))
    s = 0.64 + 0.40 * d + 0.06 * float(n[1])
    s = max(0.36, min(1.06, s))

    if obj_name == "CT_WhiteLimestoneQuoins":
        if pos[1] < 0.7:
            s *= 0.86 + 0.14 * max(0.0, (pos[1] - 0.3) / 0.4)
    elif obj_name == "CT_RedBrickWall":
        # Darken slightly directly under overhanging brick cornice
        if 14.95 <= pos[1] <= 15.85 and n[1] < -0.2:
            s *= 0.72
        elif pos[1] < 0.8:
            s *= 0.86
    elif obj_name == "CT_InteriorDark":
        s = 0.24
    elif obj_name == "CT_ClockDial":
        s = max(0.88, s)
    elif obj_name == "CT_ClockMetal":
        s = max(0.38, min(0.85, s))
    return float(max(0.24, min(1.06, s)))


def tangent_uv_in_tile(verts_nfm: np.ndarray, n: np.ndarray, tile_entry: tuple[int, int, float, float]) -> np.ndarray:
    col, row, scale_u, scale_v = tile_entry
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    su, sv = u1 - u0, v1 - v0

    if abs(n[1]) >= 0.85:
        pu, pv = verts_nfm[:, 0], verts_nfm[:, 2]
    else:
        u_ax = np.cross(np.array([0.0, 1.0, 0.0]), n)
        ul = np.linalg.norm(u_ax)
        u_ax = np.array([1.0, 0.0, 0.0]) if ul < 1e-6 else u_ax / ul
        v_ax = np.cross(n, u_ax)
        if v_ax[1] < 0.0:
            v_ax = -v_ax
        pu = verts_nfm @ u_ax
        pv = verts_nfm @ v_ax

    du = float(pu.max() - pu.min())
    dv = float(pv.max() - pv.min())
    if du <= scale_u:
        cu = math.floor(float(pu.min()) / scale_u) * scale_u
        if pu.max() - cu > scale_u:
            cu = float(pu.min())
    else:
        cu = float(pu.min())
    if dv <= scale_v:
        cv = math.floor(float(pv.min()) / scale_v) * scale_v
        if pv.max() - cv > scale_v:
            cv = float(pv.min())
    else:
        cv = float(pv.min())

    fu = np.clip((pu - cu) / scale_u, 0.0, 1.0)
    fv = np.clip((pv - cv) / scale_v, 0.0, 1.0)
    return np.column_stack([u0 + fu * su, v1 - fv * sv])


def emit_subdivided_brick_shaft(corners: list, tris: list) -> int:
    """Subdivide the 4 tall brick shaft walls (Z=0.30..14.95) into 7 vertical bands x 2 horizontal strips."""
    col, row, _, _ = TILE_MAP["CT_RedBrickWall"]
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    n_bands, n_strips = 7, 2
    tc = 0
    for bi in range(n_bands):
        z0 = SHAFT_Z0 + (SHAFT_Z1 - SHAFT_Z0) * (bi / n_bands)
        z1 = SHAFT_Z0 + (SHAFT_Z1 - SHAFT_Z0) * ((bi + 1) / n_bands)
        for fi in range(4):
            o, u, v, n = face_basis_nfm(fi, WALL_HW)
            for si in range(n_strips):
                xa = -WALL_HW + 2.0 * WALL_HW * (si / n_strips)
                xb = -WALL_HW + 2.0 * WALL_HW * ((si + 1) / n_strips)
                p00 = o + u * xa + v * z0
                p10 = o + u * xb + v * z0
                p11 = o + u * xb + v * z1
                p01 = o + u * xa + v * z1
                sh = lit_shade(n, "CT_RedBrickWall", 0.25 * (p00 + p10 + p11 + p01))
                b = len(corners)
                for p, uv in ((p00, (u0, v1)), (p10, (u1, v1)), (p11, (u1, v0)), (p01, (u0, v0))):
                    corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
                tris.append([b, b + 1, b + 2])
                tris.append([b, b + 2, b + 3])
                tc += 2
    return tc


def emit_subdivided_shingle_roof(corners: list, tris: list) -> int:
    """Emit bell-cast flared wood shingle roof with crisp non-wrapping tile UVs per profile band."""
    col, row, _, _ = TILE_MAP["CT_ShingleRoof"]
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    su, sv = u1 - u0, v1 - v0

    # Compute cumulative slant distance along roof profile for uniform physical shingle course height
    slants = [0.0]
    for k in range(len(ROOF_PROF) - 1):
        z0, r0 = ROOF_PROF[k]
        z1, r1 = ROOF_PROF[k + 1]
        slants.append(slants[-1] + math.hypot(r1 - r0, z1 - z0))
    band_m = 1.15  # ~6 shingle courses per tile -> ~0.19 m course exposure
    tc = 0
    for k in range(len(ROOF_PROF) - 1):
        z0, r0 = ROOF_PROF[k]
        z1, r1 = ROOF_PROF[k + 1]
        # Repeat UV v inside [0, 1] per segment without crossing tile edge
        f_v0 = (slants[k] % band_m) / band_m
        f_v1 = f_v0 + (slants[k + 1] - slants[k]) / band_m
        if f_v1 > 1.0:
            f_v0, f_v1 = 0.0, min(1.0, (slants[k + 1] - slants[k]) / band_m)
        vv0 = v1 - f_v0 * sv
        vv1 = v1 - f_v1 * sv

        ring0 = [blender_to_nfm(p) for p in ((-r0, -r0, z0), (r0, -r0, z0), (r0, r0, z0), (-r0, r0, z0))]
        ring1 = [blender_to_nfm(p) for p in ((-r1, -r1, z1), (r1, -r1, z1), (r1, r1, z1), (-r1, r1, z1))]
        n_strips = 3 if r0 > 1.5 else 2
        for fi in range(4):
            fj = (fi + 1) % 4
            a0, b0, a1, b1 = ring0[fi], ring0[fj], ring1[fi], ring1[fj]
            for si in range(n_strips):
                s0, s1 = si / n_strips, (si + 1) / n_strips
                p00 = a0 * (1 - s0) + b0 * s0
                p10 = a0 * (1 - s1) + b0 * s1
                p11 = a1 * (1 - s1) + b1 * s1
                p01 = a1 * (1 - s0) + b1 * s0
                n = np.cross(p10 - p00, p01 - p00)
                ln = np.linalg.norm(n)
                if ln < 1e-8:
                    continue
                n /= ln
                c = 0.25 * (p00 + p10 + p11 + p01)
                if float(np.dot(n, np.array([c[0], 0.0, c[2]]))) < 0.0:
                    p10, p01 = p01, p10
                    n = -n
                sh = lit_shade(n, "CT_ShingleRoof", c)
                uu0 = u0 + (0.0 if si % 2 == 0 else 0.5) * su
                uu1 = u0 + (0.5 if si % 2 == 0 else 1.0) * su
                b = len(corners)
                for p, uv in ((p00, (uu0, vv0)), (p10, (uu1, vv0)), (p11, (uu1, vv1)), (p01, (uu0, vv1))):
                    corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
                tris.append([b, b + 1, b + 2])
                tris.append([b, b + 2, b + 3])
                tc += 2
    return tc


def add_foundation_skirt(corners: list, tris: list, skirt_depth: float = 1.6):
    entry = TILE_MAP["CT_StoneTrim"]
    x0, x1, z0, z1 = -PLINTH_HW, PLINTH_HW, -PLINTH_HW, PLINTH_HW
    y0, y1 = -skirt_depth, 0.08
    for pts, n in (
        ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], np.array([0.0, 0.0, 1.0])),
        ([(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)], np.array([0.0, 0.0, -1.0])),
        ([(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)], np.array([1.0, 0.0, 0.0])),
        ([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], np.array([-1.0, 0.0, 0.0])),
    ):
        arr = np.array(pts, dtype=np.float64)
        uvs = tangent_uv_in_tile(arr, n, entry)
        sh = lit_shade(n, "CT_StoneTrim", arr.mean(axis=0)) * 0.78
        b = len(corners)
        for p, uv in zip(arr, uvs):
            corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
        tris.append([b, b + 1, b + 2])
        tris.append([b, b + 2, b + 3])


def _build_hand_prism_verts(o, u, v, n, ang_deg: float, length: float, wid: float, d_off: float) -> list[np.ndarray]:
    """Return 10 vertices (5 back + 5 front) of a sculpted clock spade hand oriented clockwise from +Y (XII)."""
    ar = math.radians(ang_deg)
    h_dir = u * math.sin(ar) + v * math.cos(ar)
    h_perp = u * math.cos(ar) - v * math.sin(ar)
    poly = [
        -h_dir * 0.14 - h_perp * (wid * 0.72),
        h_dir * (length * 0.78) - h_perp * (wid * 0.56),
        h_dir * length,
        h_dir * (length * 0.78) + h_perp * (wid * 0.56),
        -h_dir * 0.14 + h_perp * (wid * 0.72),
    ]
    c_ctr = o + v * CLOCK_Z
    back = [c_ctr + p + n * (d_off - 0.014) for p in poly]
    front = [c_ctr + p + n * (d_off + 0.018) for p in poly]
    return back + front


def export_clock_hands_nfm(out_dir: Path) -> tuple[dict, list[str]]:
    """Export 12-frame hour-precision animated clock_tower_hands.nfm + 12 static clock_tower_hands_00..11.nfm.

    Frame h (0..11) shows exact hour h:00 / (h+12):00:
      - Minute hand fixed straight up at 0 deg (XII)
      - Hour hand rotated clockwise by h * 30 deg from XII toward viewer-right
    """
    col, row, _, _ = TILE_MAP["CT_ClockMetal"]
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    um, vm = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    # Consistent prism triangle topology (16 tris per hand prism = 32 tris per face = 128 tris total)
    prism_tris = [
        (0, 2, 1), (0, 3, 2), (0, 4, 3),            # back cap
        (5, 6, 7), (5, 7, 8), (5, 8, 9),            # front cap
        (0, 1, 6), (0, 6, 5),                       # side 0
        (1, 2, 7), (1, 7, 6),                       # side 1
        (2, 3, 8), (2, 8, 7),                       # side 2
        (3, 4, 9), (3, 9, 8),                       # side 3
        (4, 0, 5), (4, 5, 9),                       # side 4
    ]

    def build_hour_vertices(hour_12: int) -> tuple[np.ndarray, list[list[int]]]:
        pts = []
        tris = []
        for fi in range(4):
            o, u, v, n = face_basis_nfm(fi, WALL_HW)
            # Hour hand (rotates clockwise 30 deg per hour from XII)
            b_h = len(pts)
            pts.extend(_build_hand_prism_verts(o, u, v, n, hour_12 * 30.0, 0.56, 0.052, 0.168))
            for t in prism_tris:
                tris.append([b_h + t[0], b_h + t[1], b_h + t[2]])
            # Minute hand (fixed straight up at XII = 0 deg)
            b_m = len(pts)
            pts.extend(_build_hand_prism_verts(o, u, v, n, 0.0, 0.81, 0.038, 0.188))
            for t in prism_tris:
                tris.append([b_m + t[0], b_m + t[1], b_m + t[2]])
        return np.asarray(pts, dtype=np.float32), tris

    # Build all 12 frames with identical vertex count & topology
    frame_positions = []
    base_pts = None
    base_tris = None
    static_files = []
    for h in range(12):
        pts, tris = build_hour_vertices(h)
        if h == 0:
            base_pts, base_tris = pts, tris
        frame_positions.append(pts.copy())

        # Also export lightweight static single-hour NFM2 file (clock_tower_hands_00..11.nfm)
        sc = np.column_stack([pts, np.full(len(pts), um), np.full(len(pts), vm), np.full(len(pts), 0.55)]).astype(np.float32)
        sp = out_dir / f"clock_tower_hands_{h:02d}.nfm"
        write_model(sp, sc, tris, ("clock_tower.png",), land=False)
        static_files.append(sp.name)

    # Export single 12-frame animated NFM2 file (frame 0 = 12:00 / 00:00, ..., frame 11 = 11:00 / 23:00)
    base_corners = np.column_stack([
        base_pts,
        np.full(len(base_pts), um),
        np.full(len(base_pts), vm),
        np.full(len(base_pts), 0.55),
    ]).astype(np.float32)
    hands_nfm = out_dir / "clock_tower_hands.nfm"
    write_model(hands_nfm, base_corners, base_tris, ("clock_tower.png",), land=False, frames=frame_positions, seconds=12.0)
    return {
        "file": str(hands_nfm),
        "bytes": hands_nfm.stat().st_size,
        "vertices": len(base_corners),
        "triangles": len(base_tris),
        "frames": len(frame_positions),
        "static_hours": static_files,
    }, static_files


def _is_clock_hand_face(pts_nfm: np.ndarray) -> bool:
    """True strictly for the 8 clock hand prisms (r in (0.12, 0.95) from any clock center)."""
    max_r = 0.0
    for fi in range(4):
        o, u, v, n = face_basis_nfm(fi, WALL_HW)
        c_ctr = o + v * CLOCK_Z
        rel = pts_nfm - c_ctr
        d_out = rel @ n
        if np.all((d_out > 0.13) & (d_out < 0.22)):
            ru = rel @ u
            rv = rel @ v
            rr = np.hypot(ru, rv)
            rm = float(rr.max())
            # Boss pin has max r <= 0.095; bezels have min r >= 1.00; hands span into (0.12, 0.95)!
            if 0.12 < rm < 0.95:
                return True
    return False


def _read_nfm_binary(nfm_path: Path):
    raw = nfm_path.read_bytes()
    land, n_v, n_t, n_f = struct.unpack_from("<4I", raw, 4)
    k_head = 128
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=k_head).reshape(-1, 6)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=k_head + n_v * 24).reshape(-1, 3)
    frames = []
    off = k_head + n_v * 24 + n_t * 13
    for _ in range(n_f):
        fp = np.frombuffer(raw, dtype="<f4", count=n_v * 3, offset=off).reshape(-1, 3)
        frames.append(fp)
        off += n_v * 12
    return verts, tris, frames


def _look_at(obj, target):
    from mathutils import Vector
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def render_nfm_verification(out_dir: Path = OUT_DIR, scratch_dir: Path = SCRATCH_DIR):
    """Load the ACTUAL exported NFM2 binaries (including frames 1/2/3/9 of clock_tower_hands.nfm) & render checks."""
    import bpy

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)

    def make_obj(name, verts, tris, png_path, override_pos=None):
        pos = verts[:, :3] if override_pos is None else override_pos
        v_bl = np.column_stack([pos[:, 0], -pos[:, 2], pos[:, 1]]).astype(np.float32)
        uv_bl = np.column_stack([verts[:, 3], 1.0 - verts[:, 4]]).astype(np.float32)
        sh = verts[:, 5].astype(np.float32)

        mesh = bpy.data.meshes.new(name)
        mesh.vertices.add(len(v_bl))
        mesh.vertices.foreach_set("co", v_bl.ravel())
        mesh.loops.add(len(tris) * 3)
        mesh.loops.foreach_set("vertex_index", tris.ravel())
        mesh.polygons.add(len(tris))
        mesh.polygons.foreach_set("loop_start", np.arange(len(tris), dtype=np.int32) * 3)
        mesh.polygons.foreach_set("loop_total", np.full(len(tris), 3, dtype=np.int32))
        uv_l = mesh.uv_layers.new(name="UVMap")
        uv_l.data.foreach_set("uv", uv_bl[tris.ravel()].ravel())
        ca = mesh.color_attributes.new(name="NFMShade", type="FLOAT_COLOR", domain="CORNER")
        sc = np.clip(sh[tris.ravel()], 0.0, 1.0)
        ca.data.foreach_set("color", np.column_stack([sc, sc, sc, np.ones_like(sc)]).astype(np.float32).ravel())
        mesh.update(calc_edges=True)

        mat = bpy.data.materials.new(f"Mat_{name}")
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emit = nt.nodes.new("ShaderNodeEmission")
        emit.inputs["Strength"].default_value = 1.0
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(str(png_path), check_existing=True)
        img.reload()
        tex.image = img
        tex.extension = "EXTEND"
        attr = nt.nodes.new("ShaderNodeAttribute")
        attr.attribute_name = "NFMShade"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(attr.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], emit.inputs["Color"])
        nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    t_v, t_t, _ = _read_nfm_binary(out_dir / "clock_tower.nfm")
    h_v, h_t, h_frames = _read_nfm_binary(out_dir / "clock_tower_hands.nfm")
    atlas_p = out_dir / "clock_tower.png"

    make_obj("CT_NFM_Tower", t_v, t_t, atlas_p)
    hands_obj = make_obj("CT_NFM_Hands", h_v, h_t, atlas_p, override_pos=h_frames[3])  # start at 15:00

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"

    def set_cam(name, loc, target, lens):
        cd = bpy.data.cameras.new(name)
        cd.lens = lens
        cd.clip_start = 0.2
        cd.clip_end = 250.0
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        _look_at(co, target)
        scene.collection.objects.link(co)
        scene.camera = co

    scratch_dir.mkdir(parents=True, exist_ok=True)
    # 1. Full 3/4 view showing 15:00 (frame 3)
    set_cam("Cam_Full", (18.0, -29.0, 9.8), (0.0, 0.0, 10.2), 48.0)
    scene.render.resolution_x = 580
    scene.render.resolution_y = 900
    scene.render.filepath = str(scratch_dir / "ct_nfm_full_1500.png")
    bpy.ops.render.render(write_still=True)

    # 2. Front dial close-ups testing exact binary frame positions 13:00 (1), 14:00 (2), 15:00 (3), 21:00 (9)
    set_cam("Cam_Dial", (0.0, -8.2, CLOCK_Z), (0.0, -1.9, CLOCK_Z), 54.0)
    scene.render.resolution_x = 460
    scene.render.resolution_y = 460
    for f_idx, label in ((1, "1300"), (2, "1400"), (3, "1500"), (9, "2100")):
        pos = h_frames[f_idx]
        v_bl = np.column_stack([pos[:, 0], -pos[:, 2], pos[:, 1]]).astype(np.float32)
        hands_obj.data.vertices.foreach_set("co", v_bl.ravel())
        hands_obj.data.update()
        scene.render.filepath = str(scratch_dir / f"ct_nfm_dial_{label}.png")
        bpy.ops.render.render(write_still=True)
    print("[CLOCK_TOWER_NFM] rendered full 15:00 + 4 binary-frame dial checks (13:00, 14:00, 15:00, 21:00)", flush=True)


def export_from_blender(out_dir: Path = OUT_DIR) -> dict:
    import bpy
    import bmesh

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas_path = out_dir / "clock_tower.png"
    lit_path = out_dir / "clock_tower_lit.png"
    if not atlas_path.exists() or not lit_path.exists():
        raise RuntimeError("Textures missing; run --textures-only with system python3 first")

    corners = []
    tris = []
    lit_corners = []
    lit_tris = []
    obj_stats = {}
    stripped_hand_tris = 0

    # 1. Subdivided brick shaft + bell-cast shingle roof
    obj_stats["CT_RedBrickWall_Shaft"] = emit_subdivided_brick_shaft(corners, tris)
    obj_stats["CT_ShingleRoof"] = emit_subdivided_shingle_roof(corners, tris)

    # 2. Export remaining objects from clock_tower.blend
    depsgraph = bpy.context.evaluated_depsgraph_get()
    export_names = list(TILE_MAP.keys()) + ["CT_ClockDial"]
    for obj_name in export_names:
        if obj_name == "CT_ShingleRoof":
            continue
        obj = bpy.data.objects.get(obj_name)
        if obj is None or obj.type != "MESH":
            continue
        eval_obj = obj.evaluated_get(depsgraph)
        mesh = eval_obj.to_mesh()
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.transform(obj.matrix_world)
        bm.loops.layers.uv.verify()
        uv_layer = bm.loops.layers.uv.active
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()

        tc = 0
        for f in bm.faces:
            if len(f.verts) != 3:
                continue
            pts_nfm = np.array([blender_to_nfm(v.co) for v in f.verts], dtype=np.float64)
            # Skip the 4 tall outer core shaft faces from CT_RedBrickWall (replaced by subdivided shaft above)
            if obj_name == "CT_RedBrickWall":
                ys = pts_nfm[:, 1]
                if float(ys.max() - ys.min()) > 10.0:
                    continue
            # Strip ONLY the 8 old 10:05 clock hands from CT_ClockMetal; preserve all 4 bezels + boss pins!
            if obj_name == "CT_ClockMetal" and _is_clock_hand_face(pts_nfm):
                stripped_hand_tris += 1
                continue

            e1, e2 = pts_nfm[1] - pts_nfm[0], pts_nfm[2] - pts_nfm[0]
            n = np.cross(e1, e2)
            ln = np.linalg.norm(n)
            if ln < 1e-8:
                continue
            n /= ln
            center = pts_nfm.mean(axis=0)
            sh = lit_shade(n, obj_name, center)

            if obj_name == "CT_ClockDial":
                uvs = np.array([dial_uv_from_local(float(lp[uv_layer].uv.x), float(lp[uv_layer].uv.y)) for lp in f.loops], dtype=np.float64)
                # Also emit backlit night glow dial offset +0.015 m outward (behind 3D hands at +0.168..0.188!)
                pts_lit = pts_nfm + n * 0.015
                lb = len(lit_corners)
                for p, lp in zip(pts_lit, f.loops):
                    lu, lv = float(lp[uv_layer].uv.x), float(lp[uv_layer].uv.y)
                    lit_corners.append([p[0], p[1], p[2], lu, 1.0 - lv, 0.96])
                lit_tris.append([lb, lb + 1, lb + 2])
            else:
                uvs = tangent_uv_in_tile(pts_nfm, n, TILE_MAP[obj_name])

            b = len(corners)
            for p, uv in zip(pts_nfm, uvs):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([b, b + 1, b + 2])
            tc += 1

        obj_stats[obj_name] = tc
        bm.free()
        eval_obj.to_mesh_clear()

    # 3. Subterranean footing skirt
    add_foundation_skirt(corners, tris, skirt_depth=1.6)

    tower_nfm = out_dir / "clock_tower.nfm"
    write_model(tower_nfm, corners, tris, ("clock_tower.png",), land=False)

    lit_nfm = out_dir / "clock_tower_lit.nfm"
    write_model(lit_nfm, lit_corners, lit_tris, ("clock_tower_lit.png",), land=2)

    # 4. Hour-precision dynamic clock hands (12 frames + 12 static backups)
    hands_info, _ = export_clock_hands_nfm(out_dir)

    res = {
        "tower_nfm": str(tower_nfm),
        "tower_bytes": tower_nfm.stat().st_size,
        "tower_tris": len(tris),
        "stripped_old_hand_tris": stripped_hand_tris,
        "lit_nfm": str(lit_nfm),
        "lit_tris": len(lit_tris),
        "hands": hands_info,
        "objects": obj_stats,
    }
    print(f"[CLOCK_TOWER_NFM] export complete: {res}", flush=True)
    render_nfm_verification(out_dir, SCRATCH_DIR)
    return res


def validate_nfm(nfm_path: Path, png_path: Path, expected_frames: int = 0) -> dict:
    from PIL import Image

    raw = nfm_path.read_bytes()
    assert raw[:4] == b"NFM2", f"Bad magic in {nfm_path}"
    land, n_v, n_t, n_f = struct.unpack_from("<4I", raw, 4)
    sec, far, tall = struct.unpack_from("<3f", raw, 20)
    pic0 = raw[32:80].split(b"\0", 1)[0].decode("ascii")
    k_head = 128
    expected = k_head + n_v * 24 + n_t * 13 + n_f * n_v * 12
    assert len(raw) == expected, f"Size mismatch in {nfm_path}: {len(raw)} != {expected}"
    assert n_f == expected_frames, f"Frame mismatch in {nfm_path}: {n_f} != {expected_frames}"
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=k_head).reshape(-1, 6)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=k_head + n_v * 24).reshape(-1, 3)
    assert n_t > 0 and int(tris.max()) < n_v, f"Bad triangle index in {nfm_path}"
    u_min, u_max = float(verts[:, 3].min()), float(verts[:, 3].max())
    v_min, v_max = float(verts[:, 4].min()), float(verts[:, 4].max())
    assert 0.0 <= u_min and u_max <= 1.0 and 0.0 <= v_min and v_max <= 1.0, f"UV out of range in {nfm_path}"
    im = Image.open(png_path)
    w, h = im.size
    assert w == h and w <= 4096 and (w & (w - 1)) == 0, f"Bad PNG size: {im.size}"
    return {
        "file": nfm_path.name,
        "bytes": len(raw),
        "land": land,
        "vertices": n_v,
        "triangles": n_t,
        "frames": n_f,
        "tall_m": round(tall, 3),
        "picture": pic0,
        "png_size": [w, h],
        "valid": True,
    }


def main():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    if "--textures-only" in argv:
        a, l = generate_textures(OUT_DIR)
        print(f"Generated {a} and {l}")
    elif "--validate" in argv:
        print(validate_nfm(OUT_DIR / "clock_tower.nfm", OUT_DIR / "clock_tower.png", expected_frames=0))
        print(validate_nfm(OUT_DIR / "clock_tower_lit.nfm", OUT_DIR / "clock_tower_lit.png", expected_frames=0))
        print(validate_nfm(OUT_DIR / "clock_tower_hands.nfm", OUT_DIR / "clock_tower.png", expected_frames=12))
        ok_static = 0
        for h in range(12):
            r = validate_nfm(OUT_DIR / f"clock_tower_hands_{h:02d}.nfm", OUT_DIR / "clock_tower.png", expected_frames=0)
            assert r["valid"]
            ok_static += 1
        print(f"Validated all {ok_static} static single-hour backups: clock_tower_hands_00..11.nfm (all valid=True)")
    elif "--export" in argv:
        export_from_blender(OUT_DIR)
    else:
        generate_textures(OUT_DIR)
        try:
            import bpy  # noqa: F401
        except ImportError:
            return
        export_from_blender(OUT_DIR)


if __name__ == "__main__":
    main()
