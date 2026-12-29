"""Export the clean Blender industrial factory to NFS III Recompiled NFM2 format + square atlas PNGs.

Generates (NOT inserted into any track props.txt):
  assets/objects/factory/factory.png      (2048x2048 RGBA, alpha=250, 4x4 grid of 512x512 tiles)
  assets/objects/factory/factory_lit.png  (256x256 RGBA additive amber windows + red stack beacons)
  assets/objects/factory/factory.nfm      (NFM2 land=0 solid factory mesh, 36.0 m tall, Y-up)
  assets/objects/factory/factory_lit.nfm  (NFM2 land=2 night window glow + 4 smokestack aviation beacons)

Usage:
  1. Generate textures standalone (system python3 with PIL + numpy):
       python3 tools/export_factory_nfm.py --textures-only
  2. Export NFM2s + render binary verification views (headless Blender 5.3):
       /snap/blender/7928/blender --background /home/leo/.gemini/antigravity/scratch/factory_3d/factory.blend \\
         --python tools/export_factory_nfm.py -- --export
  2b. Only the night glow again from factory.nfm (system python3, no Blender; DIR holds factory.nfm):
       python3 tools/export_factory_nfm.py --relight [DIR]
  3. Validate:
       python3 /home/leo/.agents/skills/nfs3-nfm2-asset/scripts/validate_nfm2.py assets/objects/factory
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "factory"
SCRATCH_DIR = Path("/home/leo/.gemini/antigravity/brain/e0bea204-c99c-4287-80f1-a445f1096db8/scratch")
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from track_model import write_model  # noqa: E402

SUN_WORLD = np.array([0.46, 0.62, -0.64], dtype=np.float64)
SUN_WORLD /= np.linalg.norm(SUN_WORLD)

ATLAS_SIZE = 2048
COLS, ROWS = 4, 4
TILE = ATLAS_SIZE // COLS  # 512 px
PAD_PX = 20

# Object name -> (col, row, uv_scale_u_m, uv_scale_v_m)
TILE_MAP = {
    "FAC_RedBrickWalls":      (0, 0, 2.13, 2.04),
    "FAC_ChimneyBrick":       (1, 0, 2.00, 2.16),
    "FAC_ShinyMetalRoof":     (2, 0, 2.20, 2.20),
    "FAC_ShinyMetalDomes":    (3, 0, 2.20, 2.20),
    "FAC_SteelFramesAndRail": (0, 1, 1.40, 1.40),
    "FAC_ConcreteTrim":       (1, 1, 2.40, 2.40),
    "FAC_WindowGlass":        (2, 1, 1.80, 1.80),
    "FAC_InteriorDark":       (3, 1, 1.00, 1.00),
    "FAC_WhiteStoneArches":   (0, 2, 1.60, 1.60),
}

# Exact factory geometry matching build_factory.py
MAIN_X0, MAIN_X1 = -6.4, 6.4
MAIN_Y0, MAIN_Y1 = -5.6, 5.6
MAIN_Z0, MAIN_Z1 = 0.45, 10.65
ANNEX_X0, ANNEX_X1 = 6.4, 12.2
ANNEX_Y0, ANNEX_Y1 = -2.0, 5.6
ANNEX_Z0, ANNEX_Z_LO = 0.45, 3.78

STACK_CX, STACK_CY = 0.75, -1.35
STACK_R0, STACK_R1 = 2.25, 1.48
STACK_Z0, STACK_Z1 = 10.6, 34.4

C2_CX, C2_CY = 4.55, 4.10
C2_R0, C2_R1 = 0.72, 0.58
C2_Z0, C2_Z1 = 10.8, 15.2


def tile_uv_bounds(col: int, row: int, pad_px: int = PAD_PX):
    u0 = (col * TILE + pad_px) / ATLAS_SIZE
    u1 = ((col + 1) * TILE - pad_px) / ATLAS_SIZE
    v0 = (row * TILE + pad_px) / ATLAS_SIZE
    v1 = ((row + 1) * TILE - pad_px) / ATLAS_SIZE
    return u0, v0, u1, v1


# ==============================================================================
# Procedural tiles for factory.png (2048x2048, alpha=250) + factory_lit.png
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


def _make_dark_brick_tile(s: int, seed_base: int = 301) -> np.ndarray:
    """Clean darker rich industrial red-brown/burnt-sienna brick (ZERO peeling plaster/decay)."""
    rng = np.random.default_rng(seed_base)
    n_mac = _fbm(s, s, (4, 8, 16), (0.5, 0.3, 0.2), seed=seed_base)
    n_grn = _fbm(s, s, (24, 64, 128), (0.45, 0.35, 0.20), seed=seed_base + 1)
    n_rows, n_cols = 12, 6
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    ry = yy * n_rows
    ri, fy = np.floor(ry).astype(np.int32) % n_rows, ry - np.floor(ry)
    cx = (xx * n_cols + (ri % 2) * 0.5) % n_cols
    ci, fx = np.floor(cx).astype(np.int32) % n_cols, cx - np.floor(cx)

    palette = np.array([
        [106, 46, 32], [122, 56, 38], [94, 42, 30], [134, 64, 42],
        [86, 40, 30],  [114, 52, 36], [102, 48, 34],
    ], dtype=np.float32)
    bc = np.zeros((n_rows, n_cols, 3), dtype=np.float32)
    for r in range(n_rows):
        for c in range(n_cols):
            bc[r, c] = np.clip(palette[rng.integers(0, len(palette))] + rng.uniform(-10, 10, 3), 42, 168)
    rgb = bc[ri, ci]
    ey, ex = np.minimum(fy, 1.0 - fy), np.minimum(fx, 1.0 - fx)
    mortar = np.maximum(
        np.clip(1.0 - (ey - 0.052) / 0.028, 0.0, 1.0),
        np.clip(1.0 - (ex - 0.032) / 0.022, 0.0, 1.0),
    )
    bevel = np.minimum(np.clip((ey - 0.054) / 0.08, 0.82, 1.0), np.clip((ex - 0.034) / 0.05, 0.84, 1.0))
    rgb = rgb * bevel[:, :, None] * (0.86 + 0.24 * n_mac[:, :, None]) + (n_grn[:, :, None] - 0.5) * 14.0
    mrgb = np.array([138.0, 132.0, 122.0], dtype=np.float32) + (n_grn[:, :, None] - 0.5) * 16.0
    return np.clip(rgb * (1.0 - mortar[:, :, None]) + mrgb * mortar[:, :, None], 28, 185).astype(np.uint8)


def _make_shiny_roof_tile(s: int) -> np.ndarray:
    """Shiny galvanized silver-steel standing-seam roof with bright specular reflection streaks."""
    n = _fbm(s, s, (6, 18, 48), (0.5, 0.3, 0.2), seed=310)
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    # Crisp standing-seam reflections (8 panels per tile)
    frac = (xx * 8.0) % 1.0
    seam_hi = np.exp(-((frac - 0.04) / 0.028) ** 2)
    seam_lo = np.exp(-((frac - 0.96) / 0.028) ** 2)
    # Broad bright diagonal sky reflection sheen baked for NFS3 vertex lighting
    sheen = np.exp(-(((xx * 0.7 + yy * 0.45) - 0.52) / 0.22) ** 2)
    base = 178.0 + 48.0 * sheen + 26.0 * seam_hi - 34.0 * seam_lo + (n - 0.5) * 18.0
    r = np.clip(base - 4.0, 118, 248)
    g = np.clip(base + 2.0, 124, 252)
    b = np.clip(base + 12.0, 136, 255)
    return np.dstack([r, g, b]).astype(np.uint8)


def _make_shiny_dome_tile(s: int) -> np.ndarray:
    """Polished brushed steel with crisp sky-reflection horizon band for domes, tanks & hoops."""
    n = _fbm(s, s, (6, 18, 48), (0.5, 0.3, 0.2), seed=312)
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    # Horizon reflection chrome-like sheen band + brushed micro-grain
    band = np.exp(-((yy - 0.36) / 0.16) ** 2)
    spec = np.exp(-((xx - 0.48) / 0.18) ** 2) * np.exp(-((yy - 0.32) / 0.14) ** 2)
    base = 166.0 + 52.0 * band + 34.0 * spec - 18.0 * (yy ** 1.4) + (n - 0.5) * 20.0
    r = np.clip(base - 5.0, 108, 248)
    g = np.clip(base + 2.0, 114, 252)
    b = np.clip(base + 14.0, 128, 255)
    return np.dstack([r, g, b]).astype(np.uint8)


def _make_steel_frame_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (8, 24), (0.6, 0.4), seed=314)
    v = 72.0 + (n - 0.5) * 22.0
    return np.dstack([np.clip(v, 42, 104), np.clip(v + 3, 45, 108), np.clip(v + 7, 48, 114)]).astype(np.uint8)


def _make_concrete_tile(s: int) -> np.ndarray:
    n_big = _fbm(s, s, (4, 10, 24), (0.5, 0.3, 0.2), seed=316)
    n_fine = _fbm(s, s, (24, 72), (0.6, 0.4), seed=317)
    v = 148.0 + (n_big - 0.5) * 32.0 + (n_fine - 0.5) * 18.0
    return np.dstack([np.clip(v, 102, 198), np.clip(v + 1, 103, 199), np.clip(v + 3, 106, 204)]).astype(np.uint8)


def _make_glass_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (3, 7, 15), (0.5, 0.3, 0.2), seed=318)
    yy, xx = np.meshgrid(np.linspace(0, 1, s), np.linspace(0, 1, s), indexing="ij")
    sky = (1.0 - yy) * 0.52 + n * 0.35 + 0.25 * np.exp(-(((xx + yy) - 0.72) / 0.14) ** 2)
    return np.dstack([np.clip(38 + 46 * sky, 24, 128), np.clip(54 + 58 * sky, 36, 152), np.clip(74 + 68 * sky, 48, 180)]).astype(np.uint8)


def _make_dark_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (8, 16), (0.6, 0.4), seed=320)
    v = 14.0 + (n - 0.5) * 8.0
    return np.dstack([np.clip(v, 6, 24), np.clip(v + 1, 7, 26), np.clip(v + 3, 9, 28)]).astype(np.uint8)


def _make_white_stone_tile(s: int) -> np.ndarray:
    """Porous off-white/cream travertine-like limestone with sedimentary strata, micro-grain & pitted vugs."""
    rng = np.random.default_rng(322)
    n_big = _fbm(s, s, (4, 8, 16), (0.50, 0.30, 0.20), seed=322)
    n_bed = _fbm(s, s, (8, 16, 32), (0.50, 0.30, 0.20), seed=324)
    n_pore = _fbm(s, s, (24, 48, 96), (0.45, 0.35, 0.20), seed=325)
    n_fine = _fbm(s, s, (64, 128, 256), (0.45, 0.35, 0.20), seed=326)

    # Subtle horizontal sedimentary bedding strata
    bed_stretch = np.repeat(n_bed[::4, :], 4, axis=0)[:s, :s]
    base_r = 228.0 + (n_big - 0.5) * 28.0 + (bed_stretch - 0.5) * 18.0 + (n_fine - 0.5) * 22.0
    base_g = 223.0 + (n_big - 0.5) * 27.0 + (bed_stretch - 0.5) * 17.0 + (n_fine - 0.5) * 21.0
    base_b = 211.0 + (n_big - 0.5) * 26.0 + (bed_stretch - 0.5) * 16.0 + (n_fine - 0.5) * 20.0

    # Broad shallow natural mineral depressions from thresholded high-freq noise
    soft_pits = np.clip((0.36 - n_pore) / 0.24, 0.0, 1.0) ** 1.35

    # Scatter ~1,400 small organic elliptical limestone pores (slightly wider horizontally like travertine)
    pit_depth = np.zeros((s, s), dtype=np.float32)
    yy, xx = np.ogrid[:s, :s]
    for _ in range(1400):
        py = int(rng.integers(0, s))
        px = int(rng.integers(0, s))
        rx = float(rng.uniform(1.4, 4.6))
        ry = float(rng.uniform(1.1, 2.8))
        strength = float(rng.uniform(0.45, 0.95))
        x0, x1 = max(0, int(px - rx - 1)), min(s, int(px + rx + 2))
        y0, y1 = max(0, int(py - ry - 1)), min(s, int(py + ry + 2))
        d2 = ((xx[0:1, x0:x1] - px) / rx) ** 2 + ((yy[y0:y1, 0:1] - py) / ry) ** 2
        m = np.clip(1.0 - d2, 0.0, 1.0) ** 0.7 * strength
        pit_depth[y0:y1, x0:x1] = np.maximum(pit_depth[y0:y1, x0:x1], m)

    # Combine micro-pores & soft depressions + subtle lower-lip bevel highlight for baked 3D relief
    pits = np.clip(pit_depth + soft_pits * 0.62, 0.0, 1.0)
    lip = np.zeros_like(pits)
    lip[1:, :] = np.clip(pits[:-1, :] - pits[1:, :], 0.0, 1.0)

    r = base_r - pits * 68.0 + lip * 18.0
    g = base_g - pits * 68.0 + lip * 17.0
    b = base_b - pits * 65.0 + lip * 15.0
    return np.dstack([np.clip(r, 118, 248), np.clip(g, 114, 246), np.clip(b, 106, 240)]).astype(np.uint8)


def generate_textures(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    atlas[:, :, :3] = 140
    atlas[:, :, 3] = 250

    makers = {
        "FAC_RedBrickWalls":      lambda s: _make_dark_brick_tile(s, 301),
        "FAC_ChimneyBrick":       lambda s: _make_dark_brick_tile(s, 305),
        "FAC_ShinyMetalRoof":     _make_shiny_roof_tile,
        "FAC_ShinyMetalDomes":    _make_shiny_dome_tile,
        "FAC_SteelFramesAndRail": _make_steel_frame_tile,
        "FAC_ConcreteTrim":       _make_concrete_tile,
        "FAC_WindowGlass":        _make_glass_tile,
        "FAC_InteriorDark":       _make_dark_tile,
        "FAC_WhiteStoneArches":   _make_white_stone_tile,
    }
    for name, (col, row, _, _) in TILE_MAP.items():
        y0, y1 = row * TILE, (row + 1) * TILE
        x0, x1 = col * TILE, (col + 1) * TILE
        atlas[y0:y1, x0:x1, :3] = makers[name](TILE)
        atlas[y0:y1, x0:x1, 3] = 250  # avoids NFS3 alpha > 0.99 solid-surface grain blotches

    atlas_path = out_dir / "factory.png"
    Image.fromarray(atlas, "RGBA").save(atlas_path, compress_level=6)

    # 256x256 additive night glow: left half = warm amber factory windows, right half = red aviation beacon
    S = 256
    glow = np.zeros((S, S, 3), dtype=np.float32)
    yy, xx = np.meshgrid(np.linspace(0, 1, S), np.linspace(0, 1, S), indexing="ij")
    n = _fbm(S, S, (3, 7, 15), (0.5, 0.3, 0.2), seed=330)

    # Left half: warm golden-amber industrial window light (x in [0, 0.5])
    dx_w = (xx - 0.25) / 0.21
    dy_w = (yy - 0.50) / 0.44
    w_mask = np.clip(1.0 - 0.25 * (dx_w * dx_w + dy_w * dy_w) + 0.14 * (n - 0.5), 0.0, 1.0)
    w_mask = np.where((xx > 0.02) & (xx < 0.48) & (yy > 0.04) & (yy < 0.96), w_mask, 0.0)
    glow[:, :, 0] += w_mask * 1.00
    glow[:, :, 1] += w_mask * 0.77
    glow[:, :, 2] += w_mask * 0.38

    # Right half: crisp crimson-red smokestack aviation warning beacon (x in [0.5, 1.0])
    rb = np.hypot((xx - 0.75) / 0.18, (yy - 0.50) / 0.36)
    b_halo = np.exp(-(rb ** 1.6) * 2.4)
    b_core = np.exp(-(rb ** 2.0) * 14.0)
    b_mask = np.where((xx > 0.52) & (xx < 0.98) & (yy > 0.04) & (yy < 0.96), np.clip(b_halo + 0.4 * b_core, 0.0, 1.0), 0.0)
    glow[:, :, 0] += b_mask * 1.00
    glow[:, :, 1] += (b_halo * 0.14 + b_core * 0.55) * (xx > 0.52) * (xx < 0.98)
    glow[:, :, 2] += (b_halo * 0.10 + b_core * 0.48) * (xx > 0.52) * (xx < 0.98)

    alpha = np.clip(glow.max(axis=2), 0.0, 1.0)
    tone = np.clip(glow / np.maximum(glow.max(axis=2, keepdims=True), 1e-4), 0.0, 1.0)
    lit_path = out_dir / "factory_lit.png"
    Image.fromarray(np.clip(np.dstack([tone, alpha]) * 255.0, 0, 255).astype(np.uint8), "RGBA").save(lit_path, compress_level=6)
    return atlas_path, lit_path


# ==============================================================================
# Coordinate conversion, UV helpers, subdivided walls & chimneys
# ==============================================================================
def blender_to_nfm(v):
    return np.array([v[0], v[2], -v[1]], dtype=np.float64)


def lit_shade(n: np.ndarray, obj_name: str, pos: np.ndarray) -> float:
    d = max(0.0, float(np.dot(n, SUN_WORLD)))
    s = 0.64 + 0.40 * d + 0.06 * float(n[1])
    if obj_name in ("FAC_ShinyMetalRoof", "FAC_ShinyMetalDomes"):
        # Boost sun-facing & upward specular brightness so shiny steel pops in-game!
        s = 0.78 + 0.30 * d + 0.08 * max(0.0, float(n[1]))
    elif obj_name == "FAC_RedBrickWalls":
        if pos[1] < 1.2:
            s *= 0.88 + 0.12 * max(0.0, (pos[1] - 0.45) / 0.75)
    elif obj_name == "FAC_ChimneyBrick":
        # Subtle soot lip only at very top of 36 m stack
        if pos[1] > 32.5:
            s *= 0.84 + 0.16 * max(0.0, (36.0 - pos[1]) / 3.5)
    elif obj_name == "FAC_InteriorDark":
        s = 0.22
    elif obj_name == "FAC_WindowGlass":
        s = max(0.84, s)
    return float(max(0.22, min(1.08, s)))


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


def _emit_subdivided_quad(corners: list, tris: list, p00, p10, p11, p01, nx: int, nz: int, tile_entry, obj_name: str) -> int:
    col, row, _, _ = tile_entry
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    p00, p10, p11, p01 = [np.asarray(p, dtype=np.float64) for p in (p00, p10, p11, p01)]
    n = np.cross(p10 - p00, p01 - p00)
    n /= max(np.linalg.norm(n), 1e-8)
    tc = 0
    for iz in range(nz):
        t0, t1 = iz / nz, (iz + 1) / nz
        for ix in range(nx):
            s0, s1 = ix / nx, (ix + 1) / nx
            a = p00 * (1 - s0) * (1 - t0) + p10 * s0 * (1 - t0) + p01 * (1 - s0) * t0 + p11 * s0 * t0
            b = p00 * (1 - s1) * (1 - t0) + p10 * s1 * (1 - t0) + p01 * (1 - s1) * t0 + p11 * s1 * t0
            c = p00 * (1 - s1) * (1 - t1) + p10 * s1 * (1 - t1) + p01 * (1 - s1) * t1 + p11 * s1 * t1
            d = p00 * (1 - s0) * (1 - t1) + p10 * s0 * (1 - t1) + p01 * (1 - s0) * t1 + p11 * s0 * t1
            sh = lit_shade(n, obj_name, 0.25 * (a + b + c + d))
            base = len(corners)
            for p, uv in ((a, (u0, v1)), (b, (u1, v1)), (c, (u1, v0)), (d, (u0, v0))):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([base, base + 1, base + 2])
            tris.append([base, base + 2, base + 3])
            tc += 2
    return tc


def emit_subdivided_brick_walls(corners: list, tris: list) -> int:
    """Re-emit the large main hall & annex vertical brick walls cleanly subdivided for crisp non-wrapping UVs."""
    te = TILE_MAP["FAC_RedBrickWalls"]
    b2n = blender_to_nfm
    tc = 0
    # Main hall: 4 sides (front/back 6x5, left/right 5x5 -> ~2.1 m x 2.04 m per tile!)
    tc += _emit_subdivided_quad(corners, tris, b2n((MAIN_X0, MAIN_Y0, MAIN_Z0)), b2n((MAIN_X1, MAIN_Y0, MAIN_Z0)),
                                b2n((MAIN_X1, MAIN_Y0, MAIN_Z1)), b2n((MAIN_X0, MAIN_Y0, MAIN_Z1)), 6, 5, te, "FAC_RedBrickWalls")
    tc += _emit_subdivided_quad(corners, tris, b2n((MAIN_X1, MAIN_Y1, MAIN_Z0)), b2n((MAIN_X0, MAIN_Y1, MAIN_Z0)),
                                b2n((MAIN_X0, MAIN_Y1, MAIN_Z1)), b2n((MAIN_X1, MAIN_Y1, MAIN_Z1)), 6, 5, te, "FAC_RedBrickWalls")
    tc += _emit_subdivided_quad(corners, tris, b2n((MAIN_X1, MAIN_Y0, MAIN_Z0)), b2n((MAIN_X1, MAIN_Y1, MAIN_Z0)),
                                b2n((MAIN_X1, MAIN_Y1, MAIN_Z1)), b2n((MAIN_X1, MAIN_Y0, MAIN_Z1)), 5, 5, te, "FAC_RedBrickWalls")
    tc += _emit_subdivided_quad(corners, tris, b2n((MAIN_X0, MAIN_Y1, MAIN_Z0)), b2n((MAIN_X0, MAIN_Y0, MAIN_Z0)),
                                b2n((MAIN_X0, MAIN_Y0, MAIN_Z1)), b2n((MAIN_X0, MAIN_Y1, MAIN_Z1)), 5, 5, te, "FAC_RedBrickWalls")
    # Annex vertical box walls (3x2 front/back, 4x2 outer +X)
    tc += _emit_subdivided_quad(corners, tris, b2n((ANNEX_X0, ANNEX_Y0, ANNEX_Z0)), b2n((ANNEX_X1, ANNEX_Y0, ANNEX_Z0)),
                                b2n((ANNEX_X1, ANNEX_Y0, ANNEX_Z_LO)), b2n((ANNEX_X0, ANNEX_Y0, ANNEX_Z_LO)), 3, 2, te, "FAC_RedBrickWalls")
    tc += _emit_subdivided_quad(corners, tris, b2n((ANNEX_X1, ANNEX_Y1, ANNEX_Z0)), b2n((ANNEX_X0, ANNEX_Y1, ANNEX_Z0)),
                                b2n((ANNEX_X0, ANNEX_Y1, ANNEX_Z_LO)), b2n((ANNEX_X1, ANNEX_Y1, ANNEX_Z_LO)), 3, 2, te, "FAC_RedBrickWalls")
    tc += _emit_subdivided_quad(corners, tris, b2n((ANNEX_X1, ANNEX_Y0, ANNEX_Z0)), b2n((ANNEX_X1, ANNEX_Y1, ANNEX_Z0)),
                                b2n((ANNEX_X1, ANNEX_Y1, ANNEX_Z_LO)), b2n((ANNEX_X1, ANNEX_Y0, ANNEX_Z_LO)), 4, 2, te, "FAC_RedBrickWalls")
    return tc


def emit_subdivided_chimney(corners: list, tris: list, cx, cy, r0, r1, z0, z1, segs, n_bands, wraps) -> int:
    col, row, _, _ = TILE_MAP["FAC_ChimneyBrick"]
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    su = u1 - u0
    segs_per_wrap = max(1, segs // wraps)
    tc = 0
    for bi in range(n_bands):
        t0, t1 = bi / n_bands, (bi + 1) / n_bands
        zb = z0 + (z1 - z0) * t0
        zt = z0 + (z1 - z0) * t1
        rb = r0 + (r1 - r0) * t0
        rt = r0 + (r1 - r0) * t1
        for i in range(segs):
            j = (i + 1) % segs
            a0, a1 = 2.0 * math.pi * i / segs, 2.0 * math.pi * j / segs
            p00 = blender_to_nfm((cx + rb * math.cos(a0), cy + rb * math.sin(a0), zb))
            p10 = blender_to_nfm((cx + rb * math.cos(a1), cy + rb * math.sin(a1), zb))
            p11 = blender_to_nfm((cx + rt * math.cos(a1), cy + rt * math.sin(a1), zt))
            p01 = blender_to_nfm((cx + rt * math.cos(a0), cy + rt * math.sin(a0), zt))
            n = np.cross(p10 - p00, p01 - p00)
            n /= max(np.linalg.norm(n), 1e-8)
            c = 0.25 * (p00 + p10 + p11 + p01)
            horiz = np.array([c[0] - cx, 0.0, c[2] + cy])
            if float(np.dot(n, horiz)) < 0.0:
                p10, p01 = p01, p10
                n = -n
            s_loc = i % segs_per_wrap
            uu0 = u0 + (s_loc / segs_per_wrap) * su
            uu1 = u0 + ((s_loc + 1) / segs_per_wrap) * su
            sh = lit_shade(n, "FAC_ChimneyBrick", c)
            base = len(corners)
            for p, uv in ((p00, (uu0, v1)), (p10, (uu1, v1)), (p11, (uu1, v0)), (p01, (uu0, v0))):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([base, base + 1, base + 2])
            tris.append([base, base + 2, base + 3])
            tc += 2
    return tc


def add_foundation_skirt(corners: list, tris: list, skirt_depth: float = 1.6):
    entry = TILE_MAP["FAC_ConcreteTrim"]
    y0, y1 = -skirt_depth, 0.08
    # Main hall + Annex footprints in NFM2 space (mz = -by)
    boxes = [
        (MAIN_X0 - 0.12, MAIN_X1 + 0.12, -MAIN_Y1 - 0.12, -MAIN_Y0 + 0.12),
        (ANNEX_X0, ANNEX_X1 + 0.10, -ANNEX_Y1 - 0.10, -ANNEX_Y0 + 0.10),
    ]
    for x0, x1, z0, z1 in boxes:
        for pts, n in (
            ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], np.array([0.0, 0.0, 1.0])),
            ([(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)], np.array([0.0, 0.0, -1.0])),
            ([(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)], np.array([1.0, 0.0, 0.0])),
            ([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], np.array([-1.0, 0.0, 0.0])),
        ):
            arr = np.array(pts, dtype=np.float64)
            uvs = tangent_uv_in_tile(arr, n, entry)
            sh = lit_shade(n, "FAC_ConcreteTrim", arr.mean(axis=0)) * 0.78
            base = len(corners)
            for p, uv in zip(arr, uvs):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([base, base + 1, base + 2])
            tris.append([base, base + 2, base + 3])


def add_stack_aviation_beacons(lit_corners: list, lit_tris: list):
    """4 crisp glowing red aviation warning beacons around the top crown of the 36 m smokestack."""
    r_beacon = STACK_R1 + 0.36
    yb = 35.82
    s = 0.22
    for ang_deg in (0.0, 90.0, 180.0, 270.0):
        ar = math.radians(ang_deg)
        nx, nz = math.cos(ar), math.sin(ar)
        tx, tz = -nz, nx
        cx = STACK_CX + nx * r_beacon
        cz = -STACK_CY + nz * r_beacon
        p0 = (cx - tx * s, yb - s, cz - tz * s)
        p1 = (cx + tx * s, yb - s, cz + tz * s)
        p2 = (cx + tx * s, yb + s, cz + tz * s)
        p3 = (cx - tx * s, yb + s, cz - tz * s)
        b = len(lit_corners)
        for p, uv in ((p0, (0.58, 0.85)), (p1, (0.92, 0.85)), (p2, (0.92, 0.15)), (p3, (0.58, 0.15))):
            lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], 1.0])
        lit_tris.append([b, b + 1, b + 2])
        lit_tris.append([b, b + 2, b + 3])


# ==============================================================================
# Night glow with the window frames in it
# ==============================================================================
GLOW_UV = ((0.10, 0.85), (0.40, 0.85), (0.25, 0.15))  # each pane's triangle in the amber half of factory_lit.png
GLOW_SHADE = 0.92
FRAME_GLOW = 0.30  # how much of a pane's light shows on the steel bars before it: faint frames, as by day


def _split_by_line(poly, a, b):
    """A convex polygon (2D) cut by the line a->b: (the part left of it, the part right of it)."""
    ex, ey = b[0] - a[0], b[1] - a[1]
    eps = 1e-10 * (ex * ex + ey * ey) ** 0.5
    side = [ex * (p[1] - a[1]) - ey * (p[0] - a[0]) for p in poly]
    side = [0.0 if abs(sd) < eps else sd for sd in side]
    left, right = [], []
    for i, p in enumerate(poly):
        q, sp, sq = poly[(i + 1) % len(poly)], side[i], side[(i + 1) % len(poly)]
        if sp >= 0:
            left.append(p)
        if sp <= 0:
            right.append(p)  # a corner on the line belongs to both sides
        if (sp > 0 > sq) or (sp < 0 < sq):
            t = sp / (sp - sq)
            x = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
            left.append(x)
            right.append(x)
    return left, right


def _area(poly):
    return 0.5 * sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1] for i in range(len(poly)))


def _minus_convex(pieces, bar):
    """Pieces outside a convex bar (2D, counter-clockwise), and the pieces under it."""
    out, under = [], []
    for piece in pieces:
        rest = piece
        for i in range(len(bar)):
            inside, outside = _split_by_line(rest, bar[i], bar[(i + 1) % len(bar)])
            if len(outside) >= 3 and abs(_area(outside)) > 1e-7:
                out.append(outside)
            rest = inside
            if len(rest) < 3 or abs(_area(rest)) <= 1e-7:
                rest = None
                break
        if rest is not None:
            under.append(rest)
    return out, under


def _merge_quads(bars):
    """The two triangles of a bar's face as one convex quad, so a pane is cut once per bar."""
    key = lambda q: (round(q[0], 4), round(q[1], 4))
    left, out = list(bars), []
    while left:
        a = left.pop()
        ka = [key(q) for q in a]
        for j, b in enumerate(left):
            kb = [key(q) for q in b]
            shared = set(ka) & set(kb)
            if len(shared) != 2:
                continue
            i = next(i for i in range(3) if ka[i] not in shared)  # a's lone corner, then a's shared edge in order
            extra = next(q for q, k in zip(b, kb) if k not in shared)
            quad = [a[i], a[(i + 1) % 3], extra, a[(i + 2) % 3]]
            turns = [(quad[(m + 1) % 4][0] - quad[m][0]) * (quad[(m + 2) % 4][1] - quad[m][1])
                     - (quad[(m + 1) % 4][1] - quad[m][1]) * (quad[(m + 2) % 4][0] - quad[m][0]) for m in range(4)]
            if all(t > 1e-12 for t in turns):
                left.pop(j)
                a = quad
                break
        out.append(a)
    return out


def frame_cut_glow(glass, frames, lit_corners, lit_tris):
    """Each outward glass triangle's glow, less the steel bars in front of it (frames: triangles, 3x3 points each).
    The bars keep FRAME_GLOW of the light, so the lit window shows the daytime panes."""
    frames = np.asarray(frames, dtype=np.float64).reshape(-1, 3, 3)
    fn = np.cross(frames[:, 1] - frames[:, 0], frames[:, 2] - frames[:, 0])
    fl = np.linalg.norm(fn, axis=1)
    keep = fl > 1e-9
    frames, fn = frames[keep], fn[keep] / fl[keep, None]
    fc = frames.mean(axis=1)
    pieces_total = 0
    for pts in glass:
        pts = np.asarray(pts, dtype=np.float64)
        n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        n /= np.linalg.norm(n)
        u_ax = np.cross(np.array([0.0, 1.0, 0.0]), n)
        u_ax /= np.linalg.norm(u_ax)
        v_ax = np.cross(n, u_ax)
        to2 = lambda q: (float(q @ u_ax), float(q @ v_ax))
        tri2 = [to2(q) for q in pts]
        if _area(tri2) < 0:
            u_ax = -u_ax
            tri2 = [to2(q) for q in pts]
        lo, hi = np.min(tri2, axis=0), np.max(tri2, axis=0)
        d = (fc - pts[0]) @ n
        near = (fn @ n > 0.7) & (d > -0.01) & (d < 0.10)
        bars = []
        for f in frames[near]:
            bar = [to2(q) for q in f]
            blo, bhi = np.min(bar, axis=0), np.max(bar, axis=0)
            if (blo >= hi).any() or (bhi <= lo).any() or abs(_area(bar)) < 1e-7:
                continue
            bars.append(bar if _area(bar) > 0 else bar[::-1])
        pieces, under = [tri2], []
        for bar in _merge_quads(bars):
            pieces, cut = _minus_convex(pieces, bar)
            under += cut
        # barycentric weights in the glass triangle give each new corner its place and its glow uv
        (x0, y0), (x1, y1), (x2, y2) = tri2
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        off = pts + n * 0.015
        for group, shade in ((pieces, GLOW_SHADE), (under, GLOW_SHADE * FRAME_GLOW)):
            for poly in group:
                b = len(lit_corners)
                for (x, y) in poly:
                    w0 = ((y1 - y2) * (x - x2) + (x2 - x1) * (y - y2)) / det
                    w1 = ((y2 - y0) * (x - x2) + (x0 - x2) * (y - y2)) / det
                    w = np.array([w0, w1, 1.0 - w0 - w1])
                    p = w @ off
                    uv = w @ np.array(GLOW_UV)
                    lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], shade])
                for i in range(1, len(poly) - 1):
                    lit_tris.append([b, b + i, b + i + 1])
                pieces_total += 1
    return pieces_total


def _read_nfm(path: Path):
    raw = path.read_bytes()
    _, n_v, n_t, _ = struct.unpack_from("<4I", raw, 4)
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=128).reshape(-1, 6).astype(np.float64)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=128 + n_v * 24).reshape(-1, 3)
    return verts, tris


def _in_tile(uv, name):
    u0, v0, u1, v1 = tile_uv_bounds(*TILE_MAP[name][:2], pad_px=0)
    return (uv[:, 0] >= u0) & (uv[:, 0] <= u1) & (uv[:, 1] >= v0) & (uv[:, 1] <= v1)


def _outward_glass(pts_nfm: np.ndarray, n: np.ndarray) -> bool:
    center = pts_nfm.mean(axis=0)
    c_ref = np.array([9.3, 0.0, -1.8]) if center[0] > 6.5 else np.array([0.0, 0.0, 0.0])
    return abs(n[1]) < 0.25 and float(np.dot(n, center - c_ref)) > 0.0


def relight_from_nfm(out_dir: Path = OUT_DIR) -> dict:
    """factory_lit.nfm again from factory.nfm alone (plain python3, no Blender): its glass and its frames."""
    verts, tris = _read_nfm(out_dir / "factory.nfm")
    tv = verts[tris]
    uvm = tv[:, :, 3:5].mean(axis=1)
    glass_m, frame_m = _in_tile(uvm, "FAC_WindowGlass"), _in_tile(uvm, "FAC_SteelFramesAndRail")
    glass = []
    for t in tv[glass_m]:
        pts = t[:, :3]
        n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        ln = np.linalg.norm(n)
        if ln > 0.01 and _outward_glass(pts, n / ln):
            glass.append(pts)
    lit_corners, lit_tris = [], []
    pieces = frame_cut_glow(glass, tv[frame_m][:, :, :3], lit_corners, lit_tris)
    add_stack_aviation_beacons(lit_corners, lit_tris)
    lit_nfm = out_dir / "factory_lit.nfm"
    write_model(lit_nfm, lit_corners, lit_tris, ("factory_lit.png",), land=2)
    res = {"glass": len(glass), "pieces": pieces, "lit_triangles": len(lit_tris), "lit_nfm": str(lit_nfm)}
    print(f"[FACTORY_NFM] night glow with frames: {res}", flush=True)
    return res


def _look_at(obj, target):
    from mathutils import Vector
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def render_nfm_verification(nfm_path: Path, png_path: Path, out_dir: Path = SCRATCH_DIR):
    import bpy

    raw = nfm_path.read_bytes()
    _, n_v, n_t, _ = struct.unpack_from("<4I", raw, 4)
    k_head = 128
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=k_head).reshape(-1, 6)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=k_head + n_v * 24).reshape(-1, 3)

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)

    v_bl = np.column_stack([verts[:, 0], -verts[:, 2], verts[:, 1]]).astype(np.float32)
    uv_bl = np.column_stack([verts[:, 3], 1.0 - verts[:, 4]]).astype(np.float32)
    sh = verts[:, 5].astype(np.float32)

    mesh = bpy.data.meshes.new("FAC_NFM2_Preview")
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

    mat = bpy.data.materials.new("Mat_FAC_NFM2_Preview")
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

    obj = bpy.data.objects.new("FAC_NFM2_Preview", mesh)
    bpy.context.scene.collection.objects.link(obj)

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
        cd.clip_end = 300.0
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        _look_at(co, target)
        scene.collection.objects.link(co)
        scene.camera = co

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, loc, target, lens, fn, rx, ry in (
        ("Cam_F3Q",    (24.0, -39.0, 14.5), (1.8, 0.0, 16.0), 36.0, "fac_nfm_front3q.png", 600, 820),
        ("Cam_R3Q",    (-28.0, 38.0, 16.5), (1.8, 0.0, 15.0), 36.0, "fac_nfm_rear3q.png",  560, 780),
        ("Cam_Roof",   (1.2, -16.5, 16.2),  (0.3, 0.5, 12.0), 34.0, "fac_nfm_rooftop.png", 700, 440),
        ("Cam_Arches", (14.5, -21.5, 7.6),  (0.0, -3.0, 7.6), 38.0, "fac_nfm_arches.png",  680, 440),
    ):
        set_cam(name, loc, target, lens)
        scene.render.resolution_x = rx
        scene.render.resolution_y = ry
        scene.render.filepath = str(out_dir / fn)
        bpy.ops.render.render(write_still=True)
    print(f"[FACTORY_NFM] rendered 4 binary NFM2 verification views to {out_dir}", flush=True)


def export_from_blender(out_dir: Path = OUT_DIR) -> dict:
    import bpy
    import bmesh

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas_path = out_dir / "factory.png"
    lit_path = out_dir / "factory_lit.png"
    if not atlas_path.exists() or not lit_path.exists():
        raise RuntimeError("Textures missing; run --textures-only with system python3 first")

    corners, tris = [], []
    lit_corners, lit_tris = [], []
    glass_tris, frame_tris = [], []
    obj_stats = {}

    # 1. Subdivided non-wrapping brick walls & cylindrical chimneys
    obj_stats["FAC_RedBrickWalls_Subdiv"] = emit_subdivided_brick_walls(corners, tris)
    obj_stats["FAC_ChimneyBrick_Main"] = emit_subdivided_chimney(
        corners, tris, STACK_CX, STACK_CY, STACK_R0, STACK_R1, STACK_Z0, STACK_Z1, 32, 11, 8
    )
    obj_stats["FAC_ChimneyBrick_Sec"] = emit_subdivided_chimney(
        corners, tris, C2_CX, C2_CY, C2_R0, C2_R1, C2_Z0, C2_Z1, 20, 2, 2
    )

    # 2. Export all remaining geometry from factory.blend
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

        tc = 0
        for f in bm.faces:
            if len(f.verts) != 3:
                continue
            pts_nfm = np.array([blender_to_nfm(v.co) for v in f.verts], dtype=np.float64)
            e1, e2 = pts_nfm[1] - pts_nfm[0], pts_nfm[2] - pts_nfm[0]
            n = np.cross(e1, e2)
            ln = np.linalg.norm(n)
            if ln < 1e-8:
                continue
            n /= ln

            # Skip large unsubdivided vertical walls/chimney shafts replaced above
            ys = pts_nfm[:, 1]
            span_y = float(ys.max() - ys.min())
            span_xz = float(max(pts_nfm[:, 0].max() - pts_nfm[:, 0].min(), pts_nfm[:, 2].max() - pts_nfm[:, 2].min()))
            if obj_name == "FAC_RedBrickWalls" and abs(n[1]) < 0.2:
                if span_y > 8.5 and span_xz > 9.0:
                    continue
                if 3.0 < span_y < 3.6 and span_xz > 5.2 and float(pts_nfm[:, 0].min()) >= 6.35:
                    continue
            if obj_name == "FAC_ChimneyBrick" and abs(n[1]) < 0.2 and span_y > 3.5:
                continue

            uvs = tangent_uv_in_tile(pts_nfm, n, tile_entry)
            center = pts_nfm.mean(axis=0)
            sh = lit_shade(n, obj_name, center)

            b = len(corners)
            for p, uv in zip(pts_nfm, uvs):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([b, b + 1, b + 2])
            tc += 1

            # Outward-facing window glass glows amber at night (left half of factory_lit.png), less its steel bars
            if obj_name == "FAC_WindowGlass" and ln > 0.01 and _outward_glass(pts_nfm, n):
                glass_tris.append(pts_nfm)
            elif obj_name == "FAC_SteelFramesAndRail":
                frame_tris.append(pts_nfm)

        obj_stats[obj_name] = tc
        bm.free()
        eval_obj.to_mesh_clear()

    # 3. Subterranean footing skirts, the windows' glow with their frames, 4 red aviation stack beacons
    add_foundation_skirt(corners, tris, skirt_depth=1.6)
    frame_cut_glow(glass_tris, frame_tris, lit_corners, lit_tris)
    add_stack_aviation_beacons(lit_corners, lit_tris)

    fac_nfm = out_dir / "factory.nfm"
    write_model(fac_nfm, corners, tris, ("factory.png",), land=False)

    lit_nfm = out_dir / "factory_lit.nfm"
    write_model(lit_nfm, lit_corners, lit_tris, ("factory_lit.png",), land=2)

    res = {
        "factory_nfm": str(fac_nfm),
        "bytes": fac_nfm.stat().st_size,
        "triangles": len(tris),
        "lit_nfm": str(lit_nfm),
        "lit_triangles": len(lit_tris),
        "objects": obj_stats,
    }
    print(f"[FACTORY_NFM] export complete: {res}", flush=True)
    render_nfm_verification(fac_nfm, atlas_path, SCRATCH_DIR)
    return res


def main():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    if "--textures-only" in argv:
        a, l = generate_textures(OUT_DIR)
        print(f"Generated {a} and {l}")
    elif "--relight" in argv:
        relight_from_nfm(Path(argv[argv.index("--relight") + 1]) if len(argv) > argv.index("--relight") + 1 else OUT_DIR)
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
