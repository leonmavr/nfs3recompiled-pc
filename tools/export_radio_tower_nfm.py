"""Export the Portvale 30 m Restaurant + Radio Tower Blender model to NFS III Recompiled NFM2.

Generates (NOT inserted into any track props.txt):
  assets/objects/radio_tower/radio_tower.png      (2048x2048 RGBA, alpha=250, 4x4 grid of 512x512 tiles)
  assets/objects/radio_tower/radio_tower_lit.png  (256x256 RGBA additive amber windows + red peak beacon)
  assets/objects/radio_tower/radio_tower.nfm      (NFM2 land=0 solid tower mesh, 30.000 m tall, Y-up)
  assets/objects/radio_tower/radio_tower_lit.nfm  (NFM2 land=2 night window glow + red peak beacon)

Usage:
  1. Generate textures standalone (system python3 with PIL + numpy):
       python3 tools/export_radio_tower_nfm.py --textures-only
  2. Export NFM2s + render binary verification views (headless Blender 5.3):
       /snap/blender/7928/blender --background /home/leo/.gemini/antigravity/scratch/radio_tower_3d/radio_tower.blend \\
         --python tools/export_radio_tower_nfm.py -- --export
  3. Validate:
       python3 /home/leo/.agents/skills/nfs3-nfm2-asset/scripts/validate_nfm2.py assets/objects/radio_tower
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "radio_tower"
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
    "RT_RedBrick":          (0, 0, 1.85, 1.45),
    "RT_PorousLimestone":   (1, 0, 2.20, 2.20),
    "RT_ShinyMetalRoof":    (2, 0, 2.20, 2.20),
    "RT_RadioLatticeSteel": (3, 0, 1.60, 1.60),
    "RT_RadioEquipment":    (0, 1, 1.40, 1.40),
    "RT_WindowMullions":    (1, 1, 1.10, 1.10),
    "RT_WindowGlass":       (2, 1, 1.60, 1.60),
    "RT_InteriorDark":      (3, 1, 1.00, 1.00),
    "RT_BeaconRed":         (0, 2, 1.00, 1.00),
}

# Exact brick frustums matching build_radio_tower.py:
# (r_bot, r_top, z_bot, z_top, n_sides, n_bands)
BRICK_FRUSTUMS = [
    (2.95, 2.95, 0.80, 3.25, 8, 2),    # Base rotunda lobby
    (1.88, 1.88, 3.32, 4.65, 8, 1),    # Lower recessed collar
    (1.92, 1.54, 5.85, 8.85, 8, 2),    # Main tapered lower column (clean, no windows)
    (1.52, 1.52, 8.90, 9.38, 12, 1),   # Lower transition collar
    (1.50, 1.50, 11.80, 12.96, 12, 1), # Mid brick drum (clean, no medallions)
    (1.52, 1.52, 13.46, 14.02, 12, 1), # Upper neck under restaurant pod
]


def tile_uv_bounds(col: int, row: int, pad_px: int = PAD_PX):
    u0 = (col * TILE + pad_px) / ATLAS_SIZE
    u1 = ((col + 1) * TILE - pad_px) / ATLAS_SIZE
    v0 = (row * TILE + pad_px) / ATLAS_SIZE
    v1 = ((row + 1) * TILE - pad_px) / ATLAS_SIZE
    return u0, v0, u1, v1


# ==============================================================================
# Procedural tiles for radio_tower.png (2048x2048, alpha=250) + _lit.png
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


def _make_dark_brick_tile(s: int, seed_base: int = 401) -> np.ndarray:
    """Clean darker Portvale running-bond red-brown brick with balanced warm darker mortar."""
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
        [102, 42, 28], [118, 52, 34], [90, 38, 26], [130, 58, 38],
        [82, 36, 26],  [112, 48, 32], [98, 44, 30],
    ], dtype=np.float32)
    bc = np.zeros((n_rows, n_cols, 3), dtype=np.float32)
    for r in range(n_rows):
        for c in range(n_cols):
            bc[r, c] = np.clip(palette[rng.integers(0, len(palette))] + rng.uniform(-9, 9, 3), 38, 162)
    rgb = bc[ri, ci]
    ey, ex = np.minimum(fy, 1.0 - fy), np.minimum(fx, 1.0 - fx)
    # Balanced mortar thickness vertically and horizontally (approx 8-9 mm physical joints)
    mortar = np.maximum(
        np.clip(1.0 - (ey - 0.044) / 0.022, 0.0, 1.0),
        np.clip(1.0 - (ex - 0.020) / 0.014, 0.0, 1.0),
    )
    bevel = np.minimum(np.clip((ey - 0.046) / 0.075, 0.80, 1.0), np.clip((ex - 0.022) / 0.045, 0.82, 1.0))
    rgb = rgb * bevel[:, :, None] * (0.86 + 0.24 * n_mac[:, :, None]) + (n_grn[:, :, None] - 0.5) * 14.0
    mrgb = np.array([105.0, 94.0, 86.0], dtype=np.float32) + (n_grn[:, :, None] - 0.5) * 14.0
    return np.clip(rgb * (1.0 - mortar[:, :, None]) + mrgb * mortar[:, :, None], 24, 178).astype(np.uint8)


def _make_porous_limestone_tile(s: int) -> np.ndarray:
    """Porous cream-white travertine-like limestone with sedimentary strata & ~1,400 pitted pores."""
    rng = np.random.default_rng(422)
    n_big = _fbm(s, s, (4, 8, 16), (0.50, 0.30, 0.20), seed=422)
    n_bed = _fbm(s, s, (8, 16, 32), (0.50, 0.30, 0.20), seed=424)
    n_pore = _fbm(s, s, (24, 48, 96), (0.45, 0.35, 0.20), seed=425)
    n_fine = _fbm(s, s, (64, 128, 256), (0.45, 0.35, 0.20), seed=426)

    bed_stretch = np.repeat(n_bed[::4, :], 4, axis=0)[:s, :s]
    base_r = 224.0 + (n_big - 0.5) * 28.0 + (bed_stretch - 0.5) * 18.0 + (n_fine - 0.5) * 22.0
    base_g = 218.0 + (n_big - 0.5) * 27.0 + (bed_stretch - 0.5) * 17.0 + (n_fine - 0.5) * 21.0
    base_b = 205.0 + (n_big - 0.5) * 26.0 + (bed_stretch - 0.5) * 16.0 + (n_fine - 0.5) * 20.0

    soft_pits = np.clip((0.36 - n_pore) / 0.24, 0.0, 1.0) ** 1.35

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

    pits = np.clip(pit_depth + soft_pits * 0.62, 0.0, 1.0)
    lip = np.zeros_like(pits)
    lip[1:, :] = np.clip(pits[:-1, :] - pits[1:, :], 0.0, 1.0)

    r = base_r - pits * 68.0 + lip * 18.0
    g = base_g - pits * 68.0 + lip * 17.0
    b = base_b - pits * 65.0 + lip * 15.0
    return np.dstack([np.clip(r, 114, 246), np.clip(g, 110, 243), np.clip(b, 102, 236)]).astype(np.uint8)


def _make_shiny_roof_tile(s: int) -> np.ndarray:
    """Shiny brushed zinc-grey standing-seam metal roof with sky reflection sheen."""
    n = _fbm(s, s, (6, 18, 48), (0.5, 0.3, 0.2), seed=410)
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    frac = (xx * 8.0) % 1.0
    seam_hi = np.exp(-((frac - 0.04) / 0.028) ** 2)
    seam_lo = np.exp(-((frac - 0.96) / 0.028) ** 2)
    sheen = np.exp(-(((xx * 0.68 + yy * 0.48) - 0.50) / 0.24) ** 2)
    base = 160.0 + 50.0 * sheen + 24.0 * seam_hi - 32.0 * seam_lo + (n - 0.5) * 18.0
    r = np.clip(base - 6.0, 102, 242)
    g = np.clip(base + 2.0, 110, 248)
    b = np.clip(base + 14.0, 124, 255)
    return np.dstack([r, g, b]).astype(np.uint8)


def _make_lattice_steel_tile(s: int) -> np.ndarray:
    """Dark galvanized structural gunmetal steel for the radio lattice mast."""
    n = _fbm(s, s, (8, 24, 64), (0.5, 0.3, 0.2), seed=414)
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    streak = np.sin(xx * 60.0 + n * 4.0) * 4.0
    base = 98.0 + (n - 0.5) * 34.0 + streak
    r = np.clip(base - 4.0, 72, 126)
    g = np.clip(base + 1.0, 78, 132)
    b = np.clip(base + 8.0, 84, 140)
    return np.dstack([r, g, b]).astype(np.uint8)


def _make_radio_equip_tile(s: int) -> np.ndarray:
    """Painted off-white aluminum/radome panels & microwave dishes."""
    n = _fbm(s, s, (6, 18, 48), (0.5, 0.3, 0.2), seed=416)
    v = 222.0 + (n - 0.5) * 24.0
    return np.dstack([np.clip(v - 2, 206, 236), np.clip(v, 208, 238), np.clip(v + 4, 212, 242)]).astype(np.uint8)


def _make_dark_iron_tile(s: int) -> np.ndarray:
    """Almost-black forged/cast dark iron with hammered mottling and fine micro-pitted grain."""
    rng = np.random.default_rng(430)
    n_mac = _fbm(s, s, (6, 16, 32), (0.50, 0.30, 0.20), seed=430)
    n_fine = _fbm(s, s, (48, 96, 192), (0.45, 0.35, 0.20), seed=431)
    # Subtle hammered cast-iron micro-dimples + fine brushed metallic glint
    pits = np.clip((0.32 - n_fine) / 0.22, 0.0, 1.0)
    specks = rng.uniform(-3.0, 4.5, (s, s)).astype(np.float32)
    glint = np.clip((n_mac - 0.66) / 0.34, 0.0, 1.0) * 12.0
    base = 22.0 + (n_mac - 0.5) * 18.0 + (n_fine - 0.5) * 12.0 - pits * 8.0 + glint + specks
    r = np.clip(base - 1.0, 10, 44)
    g = np.clip(base + 0.5, 11, 46)
    b = np.clip(base + 3.0, 13, 52)
    return np.dstack([r, g, b]).astype(np.uint8)


def _make_glass_tile(s: int) -> np.ndarray:
    """Reflective dark slate-blue panoramic glass with baked sky-horizon reflection."""
    n = _fbm(s, s, (3, 7, 15), (0.5, 0.3, 0.2), seed=418)
    yy, xx = np.meshgrid(np.linspace(0, 1, s), np.linspace(0, 1, s), indexing="ij")
    sky = (1.0 - yy) * 0.56 + n * 0.28 + 0.28 * np.exp(-(((xx + yy) - 0.72) / 0.13) ** 2)
    return np.dstack([
        np.clip(32 + 44 * sky, 20, 122),
        np.clip(48 + 56 * sky, 32, 148),
        np.clip(68 + 68 * sky, 44, 178),
    ]).astype(np.uint8)


def _make_dark_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (8, 16), (0.6, 0.4), seed=420)
    v = 14.0 + (n - 0.5) * 8.0
    return np.dstack([np.clip(v, 8, 22), np.clip(v + 1, 9, 23), np.clip(v + 3, 10, 25)]).astype(np.uint8)


def _make_beacon_red_tile(s: int) -> np.ndarray:
    yy, xx = np.meshgrid(np.linspace(-1, 1, s), np.linspace(-1, 1, s), indexing="ij")
    d = np.hypot(xx, yy)
    spec = np.exp(-((xx + 0.25) ** 2 + (yy + 0.25) ** 2) / 0.18)
    r = np.clip(225.0 + 30.0 * spec - 28.0 * np.clip(d, 0.0, 1.0), 185, 255)
    g = np.clip(36.0 + 110.0 * spec - 12.0 * np.clip(d, 0.0, 1.0), 20, 165)
    b = np.clip(28.0 + 95.0 * spec - 10.0 * np.clip(d, 0.0, 1.0), 16, 140)
    return np.dstack([r, g, b]).astype(np.uint8)


def generate_textures(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    atlas[:, :, :3] = 140
    atlas[:, :, 3] = 250

    makers = {
        "RT_RedBrick":          lambda s: _make_dark_brick_tile(s, 401),
        "RT_PorousLimestone":   _make_porous_limestone_tile,
        "RT_ShinyMetalRoof":    _make_shiny_roof_tile,
        "RT_RadioLatticeSteel": _make_lattice_steel_tile,
        "RT_RadioEquipment":    _make_radio_equip_tile,
        "RT_WindowMullions":    _make_dark_iron_tile,
        "RT_WindowGlass":       _make_glass_tile,
        "RT_InteriorDark":      _make_dark_tile,
        "RT_BeaconRed":         _make_beacon_red_tile,
    }
    for name, (col, row, _, _) in TILE_MAP.items():
        y0, y1 = row * TILE, (row + 1) * TILE
        x0, x1 = col * TILE, (col + 1) * TILE
        atlas[y0:y1, x0:x1, :3] = makers[name](TILE)
        atlas[y0:y1, x0:x1, 3] = 250  # avoids NFS3 alpha > 0.99 rusty grain blotches

    atlas_path = out_dir / "radio_tower.png"
    Image.fromarray(atlas, "RGBA").save(atlas_path, compress_level=6)

    # 256x256 additive night glow:
    #   left half  (x in [0.0, 0.5]): warm golden-amber restaurant/pod/lobby window glow
    #   right half (x in [0.5, 1.0]): crimson-red aviation peak beacon glow
    S = 256
    glow = np.zeros((S, S, 3), dtype=np.float32)
    yy, xx = np.meshgrid(np.linspace(0, 1, S), np.linspace(0, 1, S), indexing="ij")
    n = _fbm(S, S, (3, 7, 15), (0.5, 0.3, 0.2), seed=440)

    # Left half: warm golden-amber glow with soft feathered edges
    dx_w = (xx - 0.25) / 0.20
    dy_w = (yy - 0.50) / 0.42
    edge_x = np.clip(1.0 - (np.abs(xx - 0.25) - 0.16) / 0.08, 0.0, 1.0)
    edge_y = np.clip(1.0 - (np.abs(yy - 0.50) - 0.34) / 0.12, 0.0, 1.0)
    w_mask = np.clip((0.92 - 0.20 * (dx_w * dx_w + dy_w * dy_w) + 0.12 * (n - 0.5)) * edge_x * edge_y, 0.0, 1.0)
    w_mask = np.where((xx > 0.01) & (xx < 0.49), w_mask, 0.0)
    glow[:, :, 0] += w_mask * 1.00
    glow[:, :, 1] += w_mask * 0.78
    glow[:, :, 2] += w_mask * 0.39

    # Right half: crisp crimson-red aviation beacon halo + bright core
    in_r = (xx > 0.51) & (xx < 0.99)
    rb = np.hypot((xx - 0.75) / 0.18, (yy - 0.50) / 0.36)
    b_halo = np.exp(-(rb ** 1.6) * 2.6)
    b_core = np.exp(-(rb ** 2.0) * 14.0)
    b_edge = np.clip(1.0 - (rb - 0.72) / 0.55, 0.0, 1.0)
    b_mask = np.where(in_r, np.clip((b_halo + 0.45 * b_core) * b_edge, 0.0, 1.0), 0.0)
    glow[:, :, 0] += b_mask * 1.00
    glow[:, :, 1] += np.where(in_r, (b_halo * 0.14 + b_core * 0.58) * b_edge, 0.0)
    glow[:, :, 2] += np.where(in_r, (b_halo * 0.10 + b_core * 0.50) * b_edge, 0.0)

    alpha = np.clip(glow.max(axis=2), 0.0, 1.0)
    tone = np.clip(glow / np.maximum(glow.max(axis=2, keepdims=True), 1e-4), 0.0, 1.0)
    lit_path = out_dir / "radio_tower_lit.png"
    Image.fromarray(np.clip(np.dstack([tone, alpha]) * 255.0, 0, 255).astype(np.uint8), "RGBA").save(lit_path, compress_level=6)
    return atlas_path, lit_path


# ==============================================================================
# Coordinate conversion, shading, UVs & subdivided brick frustums
# ==============================================================================
def blender_to_nfm(v):
    return np.array([v[0], v[2], -v[1]], dtype=np.float64)


def lit_shade(n: np.ndarray, obj_name: str, pos: np.ndarray) -> float:
    d = max(0.0, float(np.dot(n, SUN_WORLD)))
    s = 0.62 + 0.42 * d + 0.06 * float(n[1])
    if obj_name == "RT_PorousLimestone":
        # Strong underside shadow contrast on recessed pod soffits while keeping
        # protruding curved corbel arch side faces bright for crisp 3D relief!
        if n[1] < -0.35:
            s = 0.36 + 0.18 * d
        elif 9.10 <= pos[1] <= 14.80 and abs(n[1]) <= 0.35:
            r_xz = math.hypot(float(pos[0]), float(pos[2]))
            if r_xz > 1.56:
                s = 0.72 + 0.34 * d
    elif obj_name == "RT_ShinyMetalRoof":
        s = 0.76 + 0.30 * d + 0.08 * max(0.0, float(n[1]))
    elif obj_name == "RT_WindowMullions":
        # Almost-black dark iron: keep subtle directional highlight within [0.45, 0.96]
        s = max(0.45, min(0.96, 0.50 + 0.46 * d))
    elif obj_name == "RT_RadioLatticeSteel":
        s = max(0.55, min(1.02, 0.60 + 0.40 * d))
    elif obj_name == "RT_WindowGlass":
        s = max(0.84, s)
    elif obj_name == "RT_InteriorDark":
        s = 0.20
    elif obj_name == "RT_BeaconRed":
        s = 1.05
    return float(max(0.20, min(1.08, s)))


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
    # Clamp wide slabs proportionally inside the tile so non-wrapping UVs never smear
    eff_su = max(scale_u, du)
    eff_sv = max(scale_v, dv)

    if du <= eff_su and du <= scale_u:
        cu = math.floor(float(pu.min()) / eff_su) * eff_su
        if pu.max() - cu > eff_su:
            cu = float(pu.min())
    else:
        cu = float(pu.min())

    if dv <= eff_sv and dv <= scale_v:
        cv = math.floor(float(pv.min()) / eff_sv) * eff_sv
        if pv.max() - cv > eff_sv:
            cv = float(pv.min())
    else:
        cv = float(pv.min())

    fu = np.clip((pu - cu) / eff_su, 0.0, 1.0)
    fv = np.clip((pv - cv) / eff_sv, 0.0, 1.0)
    return np.column_stack([u0 + fu * su, v1 - fv * sv])


def emit_subdivided_brick_frustums(corners: list, tris: list) -> int:
    """Re-emit all 6 brick wall frustums with consistent proportional running-bond UVs."""
    col, row, scale_u, scale_v = TILE_MAP["RT_RedBrick"]
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    su, sv = u1 - u0, v1 - v0
    tc = 0

    for r_bot, r_top, z_bot, z_top, n_sides, n_bands in BRICK_FRUSTUMS:
        offset = math.pi / n_sides
        for bi in range(n_bands):
            t0, t1 = bi / n_bands, (bi + 1) / n_bands
            zb = z_bot + (z_top - z_bot) * t0
            zt = z_bot + (z_top - z_bot) * t1
            rb = r_bot + (r_top - r_bot) * t0
            rt = r_bot + (r_top - r_bot) * t1
            band_h = zt - zb
            v_span = min(1.0, band_h / scale_v)
            vv0 = v1 - v_span * sv  # anchor bottom at v1 (bottom of brick tile)

            for i in range(n_sides):
                ni = (i + 1) % n_sides
                a0 = offset + 2.0 * math.pi * i / n_sides
                a1 = offset + 2.0 * math.pi * ni / n_sides
                p00 = blender_to_nfm((rb * math.cos(a0), rb * math.sin(a0), zb))
                p10 = blender_to_nfm((rb * math.cos(a1), rb * math.sin(a1), zb))
                p11 = blender_to_nfm((rt * math.cos(a1), rt * math.sin(a1), zt))
                p01 = blender_to_nfm((rt * math.cos(a0), rt * math.sin(a0), zt))

                n = np.cross(p10 - p00, p01 - p00)
                n /= max(np.linalg.norm(n), 1e-8)
                c = 0.25 * (p00 + p10 + p11 + p01)
                horiz = np.array([c[0], 0.0, c[2]])
                if float(np.dot(n, horiz)) < 0.0:
                    p10, p01 = p01, p10
                    n = -n

                w_bot = float(np.linalg.norm(p10 - p00))
                w_top = float(np.linalg.norm(p11 - p01))
                u_span_b = min(1.0, w_bot / scale_u)
                u_span_t = min(1.0, w_top / scale_u)
                # Center tapered top UV horizontally so brick courses stay vertical
                ub0 = u0 + 0.5 * (1.0 - u_span_b) * su
                ub1 = u0 + (0.5 + 0.5 * u_span_b) * su
                ut0 = u0 + 0.5 * (1.0 - u_span_t) * su
                ut1 = u0 + (0.5 + 0.5 * u_span_t) * su

                sh = lit_shade(n, "RT_RedBrick", c)
                base = len(corners)
                for p, uv in ((p00, (ub0, v1)), (p10, (ub1, v1)), (p11, (ut1, vv0)), (p01, (ut0, vv0))):
                    corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
                tris.append([base, base + 1, base + 2])
                tris.append([base, base + 2, base + 3])
                tc += 2
    return tc


def add_foundation_skirt(corners: list, tris: list, skirt_depth: float = 1.60):
    """8-sided porous-limestone subterranean skirt + front staircase skirt (-1.60..+0.06 m)."""
    entry = TILE_MAP["RT_PorousLimestone"]
    y0, y1 = -skirt_depth, 0.06
    n_sides = 8
    r = 4.24
    offset = math.pi / n_sides

    # Octagonal terrace footing skirt
    for i in range(n_sides):
        ni = (i + 1) % n_sides
        a0 = offset + 2.0 * math.pi * i / n_sides
        a1 = offset + 2.0 * math.pi * ni / n_sides
        p00 = blender_to_nfm((r * math.cos(a0), r * math.sin(a0), y0))
        p10 = blender_to_nfm((r * math.cos(a1), r * math.sin(a1), y0))
        p11 = blender_to_nfm((r * math.cos(a1), r * math.sin(a1), y1))
        p01 = blender_to_nfm((r * math.cos(a0), r * math.sin(a0), y1))
        arr = np.array([p00, p10, p11, p01], dtype=np.float64)
        n = np.cross(p10 - p00, p01 - p00)
        n /= max(np.linalg.norm(n), 1e-8)
        mid = arr.mean(axis=0)
        if float(np.dot(n, np.array([mid[0], 0.0, mid[2]]))) < 0.0:
            arr = arr[[1, 0, 3, 2]]
            n = -n
        uvs = tangent_uv_in_tile(arr, n, entry)
        sh = lit_shade(n, "RT_PorousLimestone", mid) * 0.78
        base = len(corners)
        for p, uv in zip(arr, uvs):
            corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
        tris.append([base, base + 1, base + 2])
        tris.append([base, base + 2, base + 3])

    # Front staircase footing skirt (NFM2 space: front is +Z)
    x0, x1, z0, z1 = -1.42, 1.42, 3.75, 4.82
    for pts, n in (
        ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], np.array([0.0, 0.0, 1.0])),
        ([(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)], np.array([0.0, 0.0, -1.0])),
        ([(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)], np.array([1.0, 0.0, 0.0])),
        ([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], np.array([-1.0, 0.0, 0.0])),
    ):
        arr = np.array(pts, dtype=np.float64)
        uvs = tangent_uv_in_tile(arr, n, entry)
        sh = lit_shade(n, "RT_PorousLimestone", arr.mean(axis=0)) * 0.78
        base = len(corners)
        for p, uv in zip(arr, uvs):
            corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
        tris.append([base, base + 1, base + 2])
        tris.append([base, base + 2, base + 3])


def add_peak_aviation_beacon_glow(lit_corners: list, lit_tris: list):
    """4 crossed vertical crimson glowing quads around the peak orb at (0, 29.62, 0)."""
    cx, cy, cz = 0.0, 29.62, 0.0
    s = 0.28
    for ang_deg in (0.0, 45.0, 90.0, 135.0):
        ar = math.radians(ang_deg)
        tx, tz = math.cos(ar), math.sin(ar)
        p0 = (cx - tx * s, cy - s, cz - tz * s)
        p1 = (cx + tx * s, cy - s, cz + tz * s)
        p2 = (cx + tx * s, cy + s, cz + tz * s)
        p3 = (cx - tx * s, cy + s, cz - tz * s)
        b = len(lit_corners)
        for p, uv in ((p0, (0.56, 0.88)), (p1, (0.94, 0.88)), (p2, (0.94, 0.12)), (p3, (0.56, 0.12))):
            lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], 1.0])
        lit_tris.append([b, b + 1, b + 2])
        lit_tris.append([b, b + 2, b + 3])


# ==============================================================================
# Binary .nfm Verification Renders (Day Sky-Backdrop + Night Additive Glow)
# ==============================================================================
def _look_at(obj, target):
    from mathutils import Vector
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def _load_nfm_object(name: str, nfm_path: Path, png_path: Path, shade_scale: float = 1.0, alpha_mode: str = "SOLID"):
    import bpy

    raw = nfm_path.read_bytes()
    _, n_v, n_t, _ = struct.unpack_from("<4I", raw, 4)
    k_head = 128
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=k_head).reshape(-1, 6)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=k_head + n_v * 24).reshape(-1, 3)

    v_bl = np.column_stack([verts[:, 0], -verts[:, 2], verts[:, 1]]).astype(np.float32)
    uv_bl = np.column_stack([verts[:, 3], 1.0 - verts[:, 4]]).astype(np.float32)
    sh = verts[:, 5].astype(np.float32) * shade_scale

    mesh = bpy.data.meshes.new(name + "_Mesh")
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
    sc = np.clip(sh[tris.ravel()], 0.0, 1.5)
    ca.data.foreach_set("color", np.column_stack([sc, sc, sc, np.ones_like(sc)]).astype(np.float32).ravel())
    mesh.update(calc_edges=True)

    mat = bpy.data.materials.new(name + "_Mat")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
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

    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0
    nt.links.new(mix.outputs["Result"], emit.inputs["Color"])

    if alpha_mode == "ADD_GLOW":
        # Multiply emission strength by alpha so soft glow edges vanish smoothly
        mult_a = nt.nodes.new("ShaderNodeMath")
        mult_a.operation = "MULTIPLY"
        nt.links.new(tex.outputs["Alpha"], mult_a.inputs[0])
        nt.links.new(attr.outputs["Fac"], mult_a.inputs[1])
        nt.links.new(mult_a.outputs["Value"], emit.inputs["Strength"])
        trans = nt.nodes.new("ShaderNodeBsdfTransparent")
        add_s = nt.nodes.new("ShaderNodeAddShader")
        nt.links.new(trans.outputs["BSDF"], add_s.inputs[0])
        nt.links.new(emit.outputs["Emission"], add_s.inputs[1])
        nt.links.new(add_s.outputs["Shader"], out.inputs["Surface"])
    else:
        nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])

    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def render_nfm_verification(nfm_path: Path, png_path: Path, lit_nfm: Path, lit_png: Path, out_dir: Path = SCRATCH_DIR):
    import bpy

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0

    day_obj = _load_nfm_object("RT_NFM2_Day", nfm_path, png_path, shade_scale=1.0, alpha_mode="SOLID")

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
        ("Cam_F3Q",  (22.0, -38.0, 11.5), (0.0, 0.0, 14.5), 42.0, "rt_nfm_front3q.png", 680, 960),
        ("Cam_Pods", (6.2, -14.8, 11.2),  (0.0, 0.0, 13.2), 46.0, "rt_nfm_pods.png",    880, 620),
        ("Cam_Base", (3.2, -10.2, 2.2),   (0.0, -1.8, 1.8), 42.0, "rt_nfm_base.png",    880, 620),
        ("Cam_Mast", (8.2, -16.2, 22.8),  (0.0, 0.0, 22.6), 42.0, "rt_nfm_mast.png",    880, 620),
    ):
        set_cam(name, loc, target, lens)
        scene.render.resolution_x = rx
        scene.render.resolution_y = ry
        scene.render.filepath = str(out_dir / fn)
        bpy.ops.render.render(write_still=True)

    # Night render passes: darkened 0.24x day tower on deep night sky + pure additive lit glow pass
    # (composited additively with numpy/PIL to match NFS III glBlendFunc(GL_SRC_ALPHA, GL_ONE)!)
    bpy.data.objects.remove(day_obj, do_unlink=True)
    night_base = _load_nfm_object("RT_NFM2_NightBase", nfm_path, png_path, shade_scale=0.24, alpha_mode="SOLID")

    world = bpy.data.worlds.new("NightWorld")
    scene.world = world
    wnt = world.node_tree
    bg = wnt.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.004, 0.008, 0.018, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"

    set_cam("Cam_Night", (22.0, -38.0, 11.5), (0.0, 0.0, 14.5), 42.0)
    scene.render.resolution_x = 680
    scene.render.resolution_y = 960
    scene.render.filepath = str(out_dir / "rt_nfm_night_base.png")
    bpy.ops.render.render(write_still=True)

    # Render night glow pass alone with opaque pure black background + night base as depth occluder
    night_base.data.materials[0].node_tree.nodes.clear()
    nb_nt = night_base.data.materials[0].node_tree
    nb_out = nb_nt.nodes.new("ShaderNodeOutputMaterial")
    nb_em = nb_nt.nodes.new("ShaderNodeEmission")
    nb_em.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    nb_em.inputs["Strength"].default_value = 0.0
    nb_nt.links.new(nb_em.outputs["Emission"], nb_out.inputs["Surface"])
    bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)

    # Pure emissive glow scaled by texture alpha & NFMShade (matches SRC_ALPHA * ONE additive blend!)
    lit_obj = _load_nfm_object("RT_NFM2_NightGlow", lit_nfm, lit_png, shade_scale=1.15, alpha_mode="SOLID")
    l_nt = lit_obj.data.materials[0].node_tree
    l_tex = [n for n in l_nt.nodes if n.type == "TEX_IMAGE"][0]
    l_attr = [n for n in l_nt.nodes if n.type == "ATTRIBUTE"][0]
    l_emit = [n for n in l_nt.nodes if n.type == "EMISSION"][0]
    l_ma = l_nt.nodes.new("ShaderNodeMath")
    l_ma.operation = "MULTIPLY"
    l_nt.links.new(l_tex.outputs["Alpha"], l_ma.inputs[0])
    l_nt.links.new(l_attr.outputs["Fac"], l_ma.inputs[1])
    l_nt.links.new(l_ma.outputs["Value"], l_emit.inputs["Strength"])

    scene.render.filepath = str(out_dir / "rt_nfm_lit_only.png")
    bpy.ops.render.render(write_still=True)
    print(f"[RADIO_TOWER_NFM] rendered 5 binary NFM2 verification views + additive lit pass to {out_dir}", flush=True)


# ==============================================================================
# Export from Blender
# ==============================================================================
def export_from_blender(out_dir: Path = OUT_DIR) -> dict:
    import bpy
    import bmesh

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas_path = out_dir / "radio_tower.png"
    lit_path = out_dir / "radio_tower_lit.png"
    if not atlas_path.exists() or not lit_path.exists():
        raise RuntimeError("Textures missing; run --textures-only with system python3 first")

    corners, tris = [], []
    lit_corners, lit_tris = [], []
    obj_stats = {}

    # 1. Cleanly subdivided non-wrapping brick wall frustums
    obj_stats["RT_RedBrick_Subdiv"] = emit_subdivided_brick_frustums(corners, tris)

    # 2. Export all other objects from radio_tower.blend
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj_name, tile_entry in TILE_MAP.items():
        if obj_name == "RT_RedBrick":
            continue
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

            uvs = tangent_uv_in_tile(pts_nfm, n, tile_entry)
            center = pts_nfm.mean(axis=0)
            sh = lit_shade(n, obj_name, center)

            b = len(corners)
            for p, uv in zip(pts_nfm, uvs):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([b, b + 1, b + 2])
            tc += 1

            # Collect all vertical/tilted window/door/pod/lantern glass for warm amber night glow
            # Flip single-sided glass plate normal outward when recalc_face_normals pointed inward
            if obj_name == "RT_WindowGlass" and abs(n[1]) < 0.45 and ln > 0.005:
                rad = np.array([center[0], 0.0, center[2]])
                if np.linalg.norm(rad) > 1e-4:
                    n_out = n if float(np.dot(n, rad)) >= 0.0 else -n
                    pts_off = pts_nfm + n_out * 0.014
                    lb = len(lit_corners)
                    # Rich warm golden glow on upper panoramic pods & turret; softer warm glow at base lobby
                    g_sh = 0.98 if center[1] > 9.0 else 0.82
                    for p, uv in zip(pts_off, ((0.12, 0.78), (0.38, 0.78), (0.25, 0.22))):
                        lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], g_sh])
                    lit_tris.append([lb, lb + 1, lb + 2])

        obj_stats[obj_name] = tc
        bm.free()
        eval_obj.to_mesh_clear()

    # 3. Subterranean footing skirt + glowing red peak aviation beacon
    add_foundation_skirt(corners, tris, skirt_depth=1.60)
    add_peak_aviation_beacon_glow(lit_corners, lit_tris)

    rt_nfm = out_dir / "radio_tower.nfm"
    write_model(rt_nfm, corners, tris, ("radio_tower.png",), land=False)

    lit_nfm = out_dir / "radio_tower_lit.nfm"
    write_model(lit_nfm, lit_corners, lit_tris, ("radio_tower_lit.png",), land=2)

    ys = [c[1] for c in corners]
    res = {
        "radio_tower_nfm": str(rt_nfm),
        "bytes": rt_nfm.stat().st_size,
        "corners": len(corners),
        "triangles": len(tris),
        "y_min": round(min(ys), 3),
        "y_max": round(max(ys), 3),
        "lit_nfm": str(lit_nfm),
        "lit_bytes": lit_nfm.stat().st_size,
        "lit_triangles": len(lit_tris),
        "objects": obj_stats,
    }
    print(f"[RADIO_TOWER_NFM] export complete: {res}", flush=True)
    render_nfm_verification(rt_nfm, atlas_path, lit_nfm, lit_path, SCRATCH_DIR)
    return res


def main():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    if "--textures-only" in argv:
        a, l = generate_textures(OUT_DIR)
        print(f"Generated {a} and {l}")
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
