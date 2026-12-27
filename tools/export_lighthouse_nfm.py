"""Export the Blender octagonal masonry lighthouse to NFS III Recompiled NFM2 format + square atlas PNGs.

Generates (NOT inserted into any track props.txt):
  assets/objects/lighthouse/lighthouse.png      (2048x2048 RGBA, 4x4 grid of 512x512 material tiles, alpha=250)
  assets/objects/lighthouse/lighthouse_lit.png  (256x256 RGBA warm golden Fresnel lantern glow)
  assets/objects/lighthouse/lighthouse.nfm      (NFM2 solid lighthouse mesh, Y-up, stairs facing +Z)
  assets/objects/lighthouse/lighthouse_lit.nfm  (NFM2 land=2 night beacon glow mesh)

Usage:
  1. Generate textures standalone (system python3 with PIL + numpy):
       python3 tools/export_lighthouse_nfm.py --textures-only
  2. Export meshes + render verification views (headless Blender 5.3):
       /snap/blender/7928/blender --background /home/leo/.gemini/antigravity/scratch/lighthouse_3d/lighthouse.blend \\
         --python tools/export_lighthouse_nfm.py -- --export
  3. Validate binary NFM2 headers, byte sizes, UV bounds & PNG dimensions:
       python3 tools/export_lighthouse_nfm.py --validate
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "lighthouse"
SCRATCH_DIR = Path("/home/leo/.gemini/antigravity/brain/e0bea204-c99c-4287-80f1-a445f1096db8/scratch")
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from track_model import write_model  # noqa: E402

# Raceway #5 world sun vector
SUN_WORLD = np.array([0.46, 0.62, -0.64], dtype=np.float64)
SUN_WORLD /= np.linalg.norm(SUN_WORLD)

# Atlas layout: 4x4 grid of 512x512 tiles in a 2048x2048 square power-of-2 PNG
ATLAS_SIZE = 2048
COLS, ROWS = 4, 4
TILE = ATLAS_SIZE // COLS  # 512 px
PAD_PX = 20                # generous inset so clamped/mipmapped sampling never bleeds across tiles

# Map Blender object name -> (col, row, uv_scale_u_m, uv_scale_v_m)
# In PNG/NFM2, v=0 is top row (row=0) and v=1 is bottom row.
TILE_MAP = {
    "LH_SandstoneShaft": (0, 0, 2.6, 2.5),
    "LH_WhiteLimestone": (1, 0, 2.2, 2.2),
    "LH_WhiteStaircase": (2, 0, 2.0, 2.0),
    "LH_TanCollar":      (3, 0, 2.0, 2.0),
    "LH_CopperDome":     (0, 1, 2.0, 2.0),
    "LH_LanternGlass":   (1, 1, 1.6, 1.6),
    "LH_WindowGlass":    (2, 1, 1.2, 1.2),
    "LH_DarkMetal":      (3, 1, 1.0, 1.0),
    "LH_WoodDoor":       (0, 2, 1.4, 1.4),
    "LH_BronzePlaque":   (1, 2, 0.8, 0.8),
    "LH_InteriorDark":   (2, 2, 1.0, 1.0),
}

# Exact shaft frustum parameters matching build_lighthouse.py
SHAFT_R_BOT = 3.62
SHAFT_R_TOP = 2.46
SHAFT_Z_BOT = 2.15
SHAFT_Z_TOP = 19.65
BASE_R0 = 3.92
FINIAL_TOP = 24.35


def tile_uv_bounds(col: int, row: int, pad_px: int = PAD_PX):
    """Return (u0, v0, u1, v1) strictly inside tile (col, row)."""
    u0 = (col * TILE + pad_px) / ATLAS_SIZE
    u1 = ((col + 1) * TILE - pad_px) / ATLAS_SIZE
    v0 = (row * TILE + pad_px) / ATLAS_SIZE
    v1 = ((row + 1) * TILE - pad_px) / ATLAS_SIZE
    return u0, v0, u1, v1


# ==============================================================================
# Procedural noise & tile makers for the 2048x2048 atlas
# ==============================================================================
def _fbm(h: int, w: int, scales=(4, 8, 16, 32), weights=(0.45, 0.28, 0.17, 0.10), seed=0) -> np.ndarray:
    """Smooth tileable value noise in [0, 1]."""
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


def _make_sandstone_tile(s: int) -> np.ndarray:
    """Old Cape Henry coursed reddish-brown / warm ochre / muted plum-grey ashlar sandstone."""
    rng = np.random.default_rng(1792)
    n_macro = _fbm(s, s, (4, 8, 16), (0.5, 0.3, 0.2), seed=101)
    n_grain = _fbm(s, s, (24, 64, 128), (0.45, 0.35, 0.20), seed=102)

    n_rows = 8
    n_cols = 4
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    ry = yy * n_rows
    row_i = np.floor(ry).astype(np.int32) % n_rows
    fy = ry - np.floor(ry)

    # Stagger alternate courses by half a block
    stag = (row_i % 2) * 0.5
    cx = (xx * n_cols + stag) % n_cols
    col_i = np.floor(cx).astype(np.int32) % n_cols
    fx = cx - np.floor(cx)

    # Curated palette matching Old Cape Henry historic sandstone
    palette = np.array([
        [128, 76, 56],   # deep reddish-brown
        [146, 98, 72],   # warm brown sandstone
        [164, 122, 88],  # ochre-tan
        [118, 86, 76],   # muted plum-grey brown
        [152, 108, 80],  # russet tan
        [136, 92, 66],   # terracotta brown
        [172, 138, 104], # buff sandstone
        [108, 72, 58],   # dark iron-brown
    ], dtype=np.float32)

    block_col = np.zeros((n_rows, n_cols, 3), dtype=np.float32)
    for r in range(n_rows):
        for c in range(n_cols):
            base_c = palette[rng.integers(0, len(palette))]
            jitter = rng.uniform(-14.0, 14.0, size=3)
            block_col[r, c] = np.clip(base_c + jitter, 58, 200)

    rgb = block_col[row_i, col_i]

    # Subtle chiselled edge chamfer & pale weathered mortar joints
    mh = 0.068
    mv = 0.040
    edge_y = np.minimum(fy, 1.0 - fy)
    edge_x = np.minimum(fx, 1.0 - fx)
    # Slight wobble on mortar edges for historic hand-laid look
    wob = (n_grain - 0.5) * 0.012
    is_mortar_y = np.clip(1.0 - (edge_y + wob - mh * 0.7) / (mh * 0.45), 0.0, 1.0)
    is_mortar_x = np.clip(1.0 - (edge_x + wob - mv * 0.7) / (mv * 0.45), 0.0, 1.0)
    mortar = np.maximum(is_mortar_y, is_mortar_x)

    # Darken slightly right next to mortar seam for relief depth
    bevel_y = np.clip((edge_y - mh * 0.75) / 0.09, 0.78, 1.0)
    bevel_x = np.clip((edge_x - mv * 0.75) / 0.06, 0.80, 1.0)
    bevel = np.minimum(bevel_y, bevel_x)

    rgb = rgb * bevel[:, :, None]
    rgb = rgb * (0.82 + 0.34 * n_macro[:, :, None]) + (n_grain[:, :, None] - 0.5) * 26.0

    # Pale weathered lime mortar
    mortar_rgb = np.dstack([
        178.0 + (n_grain - 0.5) * 26.0 + (n_macro - 0.5) * 18.0,
        171.0 + (n_grain - 0.5) * 24.0 + (n_macro - 0.5) * 16.0,
        156.0 + (n_grain - 0.5) * 22.0 + (n_macro - 0.5) * 16.0,
    ])
    out = rgb * (1.0 - mortar[:, :, None]) + mortar_rgb * mortar[:, :, None]
    return np.clip(out, 28, 225).astype(np.uint8)


def _make_white_limestone_tile(s: int) -> np.ndarray:
    """Off-white / cream rusticated ornamental limestone ashlar base & quoins."""
    rng = np.random.default_rng(1795)
    n_macro = _fbm(s, s, (4, 8, 16), (0.5, 0.3, 0.2), seed=103)
    n_grain = _fbm(s, s, (24, 64, 128), (0.5, 0.3, 0.2), seed=104)

    n_rows = 6
    n_cols = 3
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    ry = yy * n_rows
    row_i = np.floor(ry).astype(np.int32) % n_rows
    fy = ry - np.floor(ry)
    cx = (xx * n_cols + (row_i % 2) * 0.5) % n_cols
    col_i = np.floor(cx).astype(np.int32) % n_cols
    fx = cx - np.floor(cx)

    tones = rng.uniform(-16.0, 14.0, size=(n_rows, n_cols, 1)).astype(np.float32)
    base = np.array([218.0, 214.0, 200.0], dtype=np.float32) + tones[row_i, col_i]

    edge_y = np.minimum(fy, 1.0 - fy)
    edge_x = np.minimum(fx, 1.0 - fx)
    wob = (n_grain - 0.5) * 0.010
    my = np.clip(1.0 - (edge_y + wob - 0.032) / 0.024, 0.0, 1.0)
    mx = np.clip(1.0 - (edge_x + wob - 0.020) / 0.018, 0.0, 1.0)
    mortar = np.maximum(my, mx)
    bevel = np.minimum(
        np.clip((edge_y - 0.035) / 0.075, 0.84, 1.0),
        np.clip((edge_x - 0.022) / 0.055, 0.86, 1.0),
    )

    rgb = base * bevel[:, :, None] + (n_macro[:, :, None] - 0.5) * 22.0 + (n_grain[:, :, None] - 0.5) * 16.0
    mortar_rgb = np.array([154.0, 149.0, 136.0], dtype=np.float32) + (n_grain[:, :, None] - 0.5) * 18.0
    out = rgb * (1.0 - mortar[:, :, None]) + mortar_rgb * mortar[:, :, None]
    return np.clip(out, 118, 246).astype(np.uint8)


def _make_white_staircase_tile(s: int) -> np.ndarray:
    """Clean bright carved white limestone staircase with subtle weathered grain."""
    n_big = _fbm(s, s, (4, 12, 24), (0.5, 0.3, 0.2), seed=105)
    n_fine = _fbm(s, s, (32, 96), (0.6, 0.4), seed=106)
    base = 224.0 + (n_big - 0.5) * 24.0 + (n_fine - 0.5) * 12.0
    return np.dstack([
        np.clip(base, 178, 246),
        np.clip(base - 1.0, 177, 245),
        np.clip(base - 5.0, 172, 241),
    ]).astype(np.uint8)


def _make_tan_collar_tile(s: int) -> np.ndarray:
    """Smooth warm buff-tan stone collar frieze under the overhanging gallery."""
    n = _fbm(s, s, (6, 18, 48), (0.5, 0.3, 0.2), seed=107)
    r = 166.0 + (n - 0.5) * 28.0
    g = 138.0 + (n - 0.5) * 24.0
    b = 110.0 + (n - 0.5) * 20.0
    return np.dstack([np.clip(r, 120, 200), np.clip(g, 98, 172), np.clip(b, 76, 144)]).astype(np.uint8)


def _make_copper_dome_tile(s: int) -> np.ndarray:
    """Oxidized verdigris copper-green dome patina with vertical rain streaks & pale seafoam highlights."""
    n_big = _fbm(s, s, (4, 8, 16, 32), (0.4, 0.3, 0.2, 0.1), seed=108)
    n_st = _fbm(s, s, (24, 64), (0.55, 0.45), seed=109)
    # Stretch weathering vertically along dome ribs
    streak = 0.55 * np.repeat(n_st[::4, :], 4, axis=0)[:s, :s] + 0.45 * n_big
    xs = np.linspace(0, 4, s, endpoint=False)
    frac = xs - np.floor(xs)
    seam_hi = np.exp(-((frac - 0.03) / 0.025) ** 2)
    seam_lo = np.exp(-((frac - 0.97) / 0.025) ** 2)
    t = np.clip(streak, 0.0, 1.0)
    r = 58.0 + 78.0 * t + 14.0 * seam_hi[None, :] - 14.0 * seam_lo[None, :]
    g = 122.0 + 80.0 * t + 18.0 * seam_hi[None, :] - 18.0 * seam_lo[None, :]
    b = 106.0 + 74.0 * t + 14.0 * seam_hi[None, :] - 14.0 * seam_lo[None, :]
    return np.dstack([np.clip(r, 34, 178), np.clip(g, 76, 220), np.clip(b, 64, 200)]).astype(np.uint8)


def _make_lantern_glass_tile(s: int) -> np.ndarray:
    """Reflective dark sky-blue watch-room glass with coastal horizon sheen."""
    n = _fbm(s, s, (3, 7, 15), (0.5, 0.3, 0.2), seed=110)
    ys = np.linspace(0.0, 1.0, s)[:, None]
    sky = (1.0 - ys) * 0.65 + n * 0.35
    r = 38.0 + 54.0 * sky
    g = 72.0 + 68.0 * sky
    b = 98.0 + 78.0 * sky
    return np.dstack([np.clip(r, 24, 118), np.clip(g, 48, 156), np.clip(b, 68, 192)]).astype(np.uint8)


def _make_window_glass_tile(s: int) -> np.ndarray:
    """Deep slate-navy recessed shaft window glass."""
    n = _fbm(s, s, (4, 12), (0.6, 0.4), seed=111)
    ys = np.linspace(0.0, 1.0, s)[:, None]
    sky = (1.0 - ys) * 0.45 + n * 0.55
    r = 22.0 + 26.0 * sky
    g = 30.0 + 30.0 * sky
    b = 38.0 + 36.0 * sky
    return np.dstack([np.clip(r, 14, 62), np.clip(g, 20, 72), np.clip(b, 26, 86)]).astype(np.uint8)


def _make_dark_metal_tile(s: int) -> np.ndarray:
    """Dark oxidized bronze/iron mullions, catwalk rail, window sash."""
    n = _fbm(s, s, (8, 24), (0.6, 0.4), seed=112)
    base = 44.0 + (n - 0.5) * 18.0
    return np.dstack([
        np.clip(base, 24, 68),
        np.clip(base + 5.0, 28, 74),
        np.clip(base + 4.0, 26, 72),
    ]).astype(np.uint8)


def _make_wood_door_tile(s: int) -> np.ndarray:
    """Rich dark weathered chestnut/mahogany vertical entrance door planks."""
    n_grain = _fbm(s, s, (16, 48, 96), (0.45, 0.35, 0.20), seed=113)
    n_plank = _fbm(s, s, (6, 12), (0.6, 0.4), seed=114)
    xs = np.linspace(0, 6, s, endpoint=False)
    frac = xs - np.floor(xs)
    ys = np.linspace(0, 1, s)[:, None]
    wave = np.sin((xs[None, :] * 5.0 + n_grain * 4.5 + ys * 1.1) * math.pi) * 0.5 + 0.5
    seam = np.exp(-((np.minimum(frac, 1.0 - frac)) / 0.03) ** 2)
    t = 0.55 * wave + 0.45 * n_plank
    r = 66.0 + 44.0 * t - 22.0 * seam[None, :]
    g = 34.0 + 24.0 * t - 12.0 * seam[None, :]
    b = 22.0 + 16.0 * t - 8.0 * seam[None, :]
    return np.dstack([np.clip(r, 24, 122), np.clip(g, 14, 68), np.clip(b, 10, 46)]).astype(np.uint8)


def _make_bronze_plaque_tile(s: int) -> np.ndarray:
    """Dark aged bronze historical wall plaque with subtle relief border."""
    n = _fbm(s, s, (8, 24), (0.6, 0.4), seed=115)
    yy, xx = np.meshgrid(np.linspace(0, 1, s), np.linspace(0, 1, s), indexing="ij")
    border = (xx < 0.08) | (xx > 0.92) | (yy < 0.08) | (yy > 0.92)
    # Subtle horizontal inscription bands
    lines = (yy > 0.22) & (yy < 0.80) & (xx > 0.16) & (xx < 0.84) & ((np.sin(yy * 72.0) > 0.45))
    base = 64.0 + (n - 0.5) * 18.0 + border.astype(np.float32) * 18.0 + lines.astype(np.float32) * 26.0
    return np.dstack([
        np.clip(base * 0.98, 36, 130),
        np.clip(base * 1.04, 38, 138),
        np.clip(base * 0.88, 30, 118),
    ]).astype(np.uint8)


def _make_interior_dark_tile(s: int) -> np.ndarray:
    """Deep interior doorway/window/lantern cavity shadow."""
    n = _fbm(s, s, (8, 16), (0.6, 0.4), seed=116)
    v = 14.0 + (n - 0.5) * 8.0
    return np.dstack([np.clip(v, 6, 24), np.clip(v + 1, 7, 25), np.clip(v + 3, 9, 28)]).astype(np.uint8)


def generate_textures(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    """Create lighthouse.png (2048x2048 RGBA, alpha=250) and lighthouse_lit.png (256x256 RGBA)."""
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    atlas[:, :, :3] = 160
    atlas[:, :, 3] = 250

    makers = {
        "LH_SandstoneShaft": _make_sandstone_tile,
        "LH_WhiteLimestone": _make_white_limestone_tile,
        "LH_WhiteStaircase": _make_white_staircase_tile,
        "LH_TanCollar":      _make_tan_collar_tile,
        "LH_CopperDome":     _make_copper_dome_tile,
        "LH_LanternGlass":   _make_lantern_glass_tile,
        "LH_WindowGlass":    _make_window_glass_tile,
        "LH_DarkMetal":      _make_dark_metal_tile,
        "LH_WoodDoor":       _make_wood_door_tile,
        "LH_BronzePlaque":   _make_bronze_plaque_tile,
        "LH_InteriorDark":   _make_interior_dark_tile,
    }
    for name, (col, row, _, _) in TILE_MAP.items():
        rgb = makers[name](TILE)
        y0, y1 = row * TILE, (row + 1) * TILE
        x0, x1 = col * TILE, (col + 1) * TILE
        atlas[y0:y1, x0:x1, :3] = rgb
        atlas[y0:y1, x0:x1, 3] = 250  # slightly < 255 avoids NFS3 solid-surface grain overlay

    atlas_path = out_dir / "lighthouse.png"
    Image.fromarray(atlas, "RGBA").save(atlas_path, compress_level=6)

    # 256x256 warm golden-amber Fresnel lantern beacon glow
    S = 256
    n = _fbm(S, S, (3, 7, 15), (0.5, 0.3, 0.2), seed=121)
    ys, xs = np.meshgrid(np.linspace(-1, 1, S), np.linspace(-1, 1, S), indexing="ij")
    band = np.exp(-((ys / 0.42) ** 2))
    radial = np.clip(1.0 - 0.18 * (xs * xs + ys * ys), 0.55, 1.0)
    glow = np.clip(0.58 * radial + 0.46 * band + 0.10 * (n - 0.5), 0.45, 1.0)
    lit = np.zeros((S, S, 4), dtype=np.uint8)
    lit[:, :, 0] = np.clip(255 * glow, 0, 255).astype(np.uint8)
    lit[:, :, 1] = np.clip(226 * glow + 24 * band, 0, 255).astype(np.uint8)
    lit[:, :, 2] = np.clip(135 * glow + 55 * band, 0, 255).astype(np.uint8)
    lit[:, :, 3] = 255
    lit_path = out_dir / "lighthouse_lit.png"
    Image.fromarray(lit, "RGBA").save(lit_path, compress_level=6)
    return atlas_path, lit_path


# ==============================================================================
# Coordinate conversion, UV mapping & baked shading
# ==============================================================================
def blender_to_nfm(v):
    """Blender (bx, by, bz) [Z-up, front=-Y] -> NFM2 (mx, my, mz) [Y-up, front=+Z], det=+1."""
    return np.array([v[0], v[2], -v[1]], dtype=np.float64)


def oct_ring_pts(inradius: float, z: float, sides: int = 8) -> list[tuple[float, float, float]]:
    """Return CCW ring vertices with face 0 perpendicular to -Y (matches build_lighthouse.py)."""
    circum = inradius / math.cos(math.pi / sides)
    a0 = -math.pi * 0.5 - math.pi / sides
    return [(circum * math.cos(a0 + 2.0 * math.pi * i / sides),
             circum * math.sin(a0 + 2.0 * math.pi * i / sides), z) for i in range(sides)]


def lit_shade(n: np.ndarray, obj_name: str, pos: np.ndarray) -> float:
    """Directional Raceway #5 sun lighting plus subtle architectural cavity AO."""
    d = max(0.0, float(np.dot(n, SUN_WORLD)))
    s = 0.64 + 0.42 * d + 0.06 * float(n[1])
    s = max(0.34, min(1.08, s))

    if obj_name == "LH_WhiteLimestone":
        # Ground-contact darkening near terrain
        if pos[1] < 0.7:
            s *= 0.84 + 0.16 * max(0.0, (pos[1] + 0.1) / 0.8)
    elif obj_name == "LH_SandstoneShaft":
        # Slight AO darkening right above limestone base drip cap and right under gallery collar
        if pos[1] < 3.0:
            s *= 0.90 + 0.10 * max(0.0, (pos[1] - 2.15) / 0.85)
        elif pos[1] > 18.8:
            s *= 0.90 + 0.10 * max(0.0, (19.65 - pos[1]) / 0.85)
    elif obj_name == "LH_WhiteStaircase":
        # Ground contact darkening
        s *= 0.88 + 0.12 * min(1.0, max(0.0, pos[1] / 0.9))
    elif obj_name == "LH_TanCollar":
        # Darkened slightly under overhanging gallery deck cornice
        s *= 0.86
    elif obj_name == "LH_WoodDoor":
        # Recessed inside stone doorway surround
        s *= 0.82
    elif obj_name == "LH_InteriorDark":
        s = 0.28
    elif obj_name == "LH_LanternGlass":
        s = max(0.86, s)
    elif obj_name == "LH_CopperDome":
        # Underside of overhanging gallery deck is shadowed
        if n[1] < -0.5:
            s *= 0.72

    return float(max(0.28, min(1.08, s)))


def tangent_uv_in_tile(verts_nfm: np.ndarray, n: np.ndarray, tile_entry: tuple[int, int, float, float]) -> np.ndarray:
    """True face-tangent UV projection so 45-deg octagonal faces never stretch, clamped strictly inside tile."""
    col, row, scale_u, scale_v = tile_entry
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    span_u = u1 - u0
    span_v = v1 - v0

    if abs(n[1]) >= 0.85:
        # Horizontal surfaces (steps, deck cap, landings) -> XZ projection
        pu, pv = verts_nfm[:, 0], verts_nfm[:, 2]
    else:
        # Wall / battered / diagonal face -> orthonormal tangent basis with horizontal u_axis
        up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        u_axis = np.cross(up, n)
        ul = np.linalg.norm(u_axis)
        if ul < 1e-6:
            u_axis = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        else:
            u_axis /= ul
        v_axis = np.cross(n, u_axis)
        if v_axis[1] < 0.0:
            v_axis = -v_axis
        pu = verts_nfm @ u_axis
        pv = verts_nfm @ v_axis

    # Anchor cleanly so small faces never straddle a modulo wrap boundary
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
    tu = u0 + fu * span_u
    tv = v1 - fv * span_v  # PNG top is v=0
    return np.column_stack([tu, tv])


def emit_subdivided_sandstone_shaft(corners: list, tris: list) -> int:
    """Emit LH_SandstoneShaft subdivided into 7 vertical bands x 2 horizontal strips per face.

    Because NFS III uses m_wrapS = m_wrapT = false, giving each ~2.5m x ~1.3m quad exact local UVs
    inside the padded sandstone tile yields crisp, seamless, zero-stretch horizontal courses.
    """
    col, row, _, _ = TILE_MAP["LH_SandstoneShaft"]
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    span_u = u1 - u0
    span_v = v1 - v0

    n_sides = 8
    n_bands = 7      # 17.5 m / 7 = 2.50 m per band (~8 courses per band = ~0.31 m ashlar course height!)
    n_strips = 2     # 2 horizontal strips per octagonal face -> half-tile U per strip
    tri_count = 0

    for bi in range(n_bands):
        t0 = bi / n_bands
        t1 = (bi + 1) / n_bands
        z0 = SHAFT_Z_BOT + (SHAFT_Z_TOP - SHAFT_Z_BOT) * t0
        z1 = SHAFT_Z_BOT + (SHAFT_Z_TOP - SHAFT_Z_BOT) * t1
        r0 = SHAFT_R_BOT + (SHAFT_R_TOP - SHAFT_R_BOT) * t0
        r1 = SHAFT_R_BOT + (SHAFT_R_TOP - SHAFT_R_BOT) * t1
        ring0 = [blender_to_nfm(p) for p in oct_ring_pts(r0, z0, n_sides)]
        ring1 = [blender_to_nfm(p) for p in oct_ring_pts(r1, z1, n_sides)]

        for fi in range(n_sides):
            fj = (fi + 1) % n_sides
            a0, b0 = ring0[fi], ring0[fj]
            a1, b1 = ring1[fi], ring1[fj]
            for si in range(n_strips):
                s0 = si / n_strips
                s1 = (si + 1) / n_strips
                p00 = a0 * (1.0 - s0) + b0 * s0
                p10 = a0 * (1.0 - s1) + b0 * s1
                p11 = a1 * (1.0 - s1) + b1 * s1
                p01 = a1 * (1.0 - s0) + b1 * s0

                # Ensure outward CCW winding in NFM2 space
                n = np.cross(p10 - p00, p01 - p00)
                ln = np.linalg.norm(n)
                if ln < 1e-8:
                    continue
                n /= ln
                center = 0.25 * (p00 + p10 + p11 + p01)
                horiz_out = np.array([center[0], 0.0, center[2]], dtype=np.float64)
                if float(np.dot(n, horiz_out)) < 0.0:
                    p10, p01 = p01, p10
                    n = -n

                # Exact non-wrapping UVs mapped into padded sandstone tile
                uu0 = u0 + s0 * span_u
                uu1 = u0 + s1 * span_u
                vv_bot = v1
                vv_top = v0

                sh = lit_shade(n, "LH_SandstoneShaft", center)
                base = len(corners)
                for p, uv in (
                    (p00, (uu0, vv_bot)),
                    (p10, (uu1, vv_bot)),
                    (p11, (uu1, vv_top)),
                    (p01, (uu0, vv_top)),
                ):
                    corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
                tris.append([base, base + 1, base + 2])
                tris.append([base, base + 2, base + 3])
                tri_count += 2

    # Cap top hidden under collar so mesh stays closed
    top_ring = [blender_to_nfm(p) for p in oct_ring_pts(SHAFT_R_TOP, SHAFT_Z_TOP, n_sides)]
    tc = np.mean(top_ring, axis=0)
    up_n = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    sh_t = lit_shade(up_n, "LH_SandstoneShaft", tc)
    u_mid = 0.5 * (u0 + u1)
    v_mid = 0.5 * (v0 + v1)
    for fi in range(n_sides):
        fj = (fi + 1) % n_sides
        base = len(corners)
        for p in (tc, top_ring[fj], top_ring[fi]):
            corners.append([p[0], p[1], p[2], u_mid, v_mid, sh_t])
        tris.append([base, base + 1, base + 2])
        tri_count += 1

    return tri_count


def add_foundation_skirt(corners: list, tris: list, skirt_depth: float = 1.6):
    """Add subterranean white limestone octagonal footing skirt + stair footing (my = -1.6 .. 0.08)."""
    y0, y1 = -skirt_depth, 0.08
    lime_entry = TILE_MAP["LH_WhiteLimestone"]
    r = BASE_R0 + 0.05  # 3.97 m
    ring_b = [blender_to_nfm(p) for p in oct_ring_pts(r, y0, 8)]
    ring_t = [blender_to_nfm(p) for p in oct_ring_pts(r, y1, 8)]
    for fi in range(8):
        fj = (fi + 1) % 8
        arr = np.array([ring_b[fi], ring_b[fj], ring_t[fj], ring_t[fi]], dtype=np.float64)
        n = np.cross(arr[1] - arr[0], arr[3] - arr[0])
        ln = np.linalg.norm(n)
        if ln < 1e-8:
            continue
        n /= ln
        c = arr.mean(axis=0)
        if float(np.dot(n, np.array([c[0], 0.0, c[2]]))) < 0.0:
            arr = arr[[0, 3, 2, 1]]
            n = -n
        uvs = tangent_uv_in_tile(arr, n, lime_entry)
        sh = lit_shade(n, "LH_WhiteLimestone", c) * 0.78
        base = len(corners)
        for p, uv in zip(arr, uvs):
            corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
        tris.append([base, base + 1, base + 2])
        tris.append([base, base + 2, base + 3])

    # Solid staircase footing skirt: mx in [-0.96, 0.96], mz in [3.55, 7.65]
    x0, x1, z0, z1 = -0.96, 0.96, 3.55, 7.65
    quads = [
        ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], np.array([0.0, 0.0, 1.0])),
        ([(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)], np.array([0.0, 0.0, -1.0])),
        ([(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)], np.array([1.0, 0.0, 0.0])),
        ([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], np.array([-1.0, 0.0, 0.0])),
    ]
    for pts, n in quads:
        arr = np.array(pts, dtype=np.float64)
        uvs = tangent_uv_in_tile(arr, n, lime_entry)
        sh = lit_shade(n, "LH_WhiteLimestone", arr.mean(axis=0)) * 0.80
        base = len(corners)
        for p, uv in zip(arr, uvs):
            corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
        tris.append([base, base + 1, base + 2])
        tris.append([base, base + 2, base + 3])


def _look_at(obj, target):
    from mathutils import Vector
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def render_nfm_verification(nfm_path: Path, png_path: Path, out_dir: Path = SCRATCH_DIR):
    """Load the actual exported NFM2 binary mesh back into Blender and render 3 textured verification views."""
    import bpy

    raw = nfm_path.read_bytes()
    land, n_v, n_t, n_f = struct.unpack_from("<4I", raw, 4)
    k_head = 128
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=k_head).reshape(-1, 6)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=k_head + n_v * 24).reshape(-1, 3)

    # Clear existing scene objects so only the exported NFM2 mesh renders
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)

    # Convert NFM2 (mx, my, mz) back to Blender (mx, -mz, my)
    v_bl = np.column_stack([verts[:, 0], -verts[:, 2], verts[:, 1]]).astype(np.float32)
    uv_bl = np.column_stack([verts[:, 3], 1.0 - verts[:, 4]]).astype(np.float32)
    shade = verts[:, 5].astype(np.float32)

    mesh = bpy.data.meshes.new("LH_NFM2_Preview")
    mesh.vertices.add(len(v_bl))
    mesh.vertices.foreach_set("co", v_bl.ravel())
    mesh.loops.add(len(tris) * 3)
    mesh.loops.foreach_set("vertex_index", tris.ravel())
    mesh.polygons.add(len(tris))
    mesh.polygons.foreach_set("loop_start", np.arange(len(tris), dtype=np.int32) * 3)
    mesh.polygons.foreach_set("loop_total", np.full(len(tris), 3, dtype=np.int32))
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv_bl[tris.ravel()].ravel())

    ca = mesh.color_attributes.new(name="NFMShade", type="FLOAT_COLOR", domain="CORNER")
    sh_c = np.clip(shade[tris.ravel()], 0.0, 1.0)
    rgba = np.column_stack([sh_c, sh_c, sh_c, np.ones_like(sh_c)]).astype(np.float32)
    ca.data.foreach_set("color", rgba.ravel())
    mesh.update(calc_edges=True)

    # Emissive 1:1 shader showing exact lighthouse.png * baked NFM2 vertex shade
    mat = bpy.data.materials.new("Mat_LH_NFM2_Preview")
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

    col = bpy.context.scene.collection
    obj = bpy.data.objects.new("LH_NFM2_Preview", mesh)
    col.objects.link(obj)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"

    # Bright sky-blue backdrop via transparent PNG composited later
    def make_cam(name, loc, target, lens):
        cd = bpy.data.cameras.new(name)
        cd.lens = lens
        cd.clip_start = 0.2
        cd.clip_end = 250.0
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        _look_at(co, target)
        col.objects.link(co)
        return co

    out_dir.mkdir(parents=True, exist_ok=True)
    views = [
        ("Cam_LH_Front", (13.0, -34.0, 12.2), (0.0, 0.0, 11.8), 38.0, "lh_nfm_front.png", 600, 820),
        ("Cam_LH_Base",  (6.8, -14.8, 3.2),   (0.0, -2.5, 2.5),  36.0, "lh_nfm_closeup_base.png", 680, 560),
        ("Cam_LH_Dome",  (8.8, -12.6, 21.8),  (0.0, 0.0, 21.8),  52.0, "lh_nfm_closeup_dome.png", 680, 560),
    ]
    for name, loc, target, lens, fn, rx, ry in views:
        scene.camera = make_cam(name, loc, target, lens)
        scene.render.resolution_x = rx
        scene.render.resolution_y = ry
        scene.render.filepath = str(out_dir / fn)
        bpy.ops.render.render(write_still=True)
    print(f"[LIGHTHOUSE] rendered {len(views)} NFM2 verification views to {out_dir}", flush=True)


def export_from_blender(out_dir: Path = OUT_DIR, render_preview: bool = True) -> dict:
    """Export all 11 lighthouse meshes from lighthouse.blend to NFM2 + render NFM2 verification views."""
    import bpy
    import bmesh

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas_path = out_dir / "lighthouse.png"
    lit_path = out_dir / "lighthouse_lit.png"
    if not atlas_path.exists() or not lit_path.exists():
        raise RuntimeError(f"Textures missing in {out_dir}; run --textures-only with system python3 first")

    corners = []
    tris = []
    lit_corners = []
    lit_tris = []
    obj_stats = {}

    # 1. Subdivided zero-stretch sandstone shaft
    obj_stats["LH_SandstoneShaft"] = emit_subdivided_sandstone_shaft(corners, tris)

    # 2. Remaining 10 Blender mesh objects
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj_name, tile_entry in TILE_MAP.items():
        if obj_name == "LH_SandstoneShaft":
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

        tri_count = 0
        for f in bm.faces:
            if len(f.verts) != 3:
                continue
            pts_nfm = np.array([blender_to_nfm(v.co) for v in f.verts], dtype=np.float64)
            e1 = pts_nfm[1] - pts_nfm[0]
            e2 = pts_nfm[2] - pts_nfm[0]
            n = np.cross(e1, e2)
            ln = np.linalg.norm(n)
            if ln < 1e-8:
                continue
            n /= ln

            uvs = tangent_uv_in_tile(pts_nfm, n, tile_entry)
            center = pts_nfm.mean(axis=0)
            sh = lit_shade(n, obj_name, center)

            base = len(corners)
            for p, uv in zip(pts_nfm, uvs):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([base, base + 1, base + 2])
            tri_count += 1

            # Collect outward-facing lantern room glass for night beacon glow (land = 2)
            if obj_name == "LH_LanternGlass":
                if abs(n[1]) < 0.30 and ln > 0.005 and (center[0] * n[0] + center[2] * n[2]) > 0.01:
                    pts_off = pts_nfm + n * 0.015
                    lbase = len(lit_corners)
                    luvs = np.array([[0.15, 0.15], [0.85, 0.15], [0.50, 0.85]], dtype=np.float64)
                    for p, uv in zip(pts_off, luvs):
                        lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], 0.96])
                    lit_tris.append([lbase, lbase + 1, lbase + 2])

        obj_stats[obj_name] = tri_count
        bm.free()
        eval_obj.to_mesh_clear()

    # 3. Subterranean white limestone octagonal + staircase footing skirt
    add_foundation_skirt(corners, tris, skirt_depth=1.6)

    lh_nfm = out_dir / "lighthouse.nfm"
    write_model(lh_nfm, corners, tris, ("lighthouse.png",), land=False)

    lit_nfm = out_dir / "lighthouse_lit.nfm"
    write_model(lit_nfm, lit_corners, lit_tris, ("lighthouse_lit.png",), land=2)

    arr = np.asarray(corners, dtype=np.float64)
    res = {
        "lighthouse_nfm": str(lh_nfm),
        "lighthouse_png": str(atlas_path),
        "lighthouse_lit_nfm": str(lit_nfm),
        "lighthouse_lit_png": str(lit_path),
        "vertices": len(corners),
        "triangles": len(tris),
        "lit_vertices": len(lit_corners),
        "lit_triangles": len(lit_tris),
        "objects": obj_stats,
        "bounds_min": arr[:, :3].min(axis=0).round(3).tolist(),
        "bounds_max": arr[:, :3].max(axis=0).round(3).tolist(),
        "uv_min": arr[:, 3:5].min(axis=0).round(4).tolist(),
        "uv_max": arr[:, 3:5].max(axis=0).round(4).tolist(),
    }
    print(f"[LIGHTHOUSE] exported NFM2: {res}", flush=True)

    if render_preview:
        render_nfm_verification(lh_nfm, atlas_path, SCRATCH_DIR)

    return res


def validate_nfm(nfm_path: Path, png_path: Path) -> dict:
    """Verify binary NFM2 header, byte size, triangle indices, UV bounds, and square power-of-2 PNG."""
    from PIL import Image

    raw = nfm_path.read_bytes()
    assert raw[:4] == b"NFM2", f"Bad magic in {nfm_path}"
    land, n_v, n_t, n_f = struct.unpack_from("<4I", raw, 4)
    sec, far, tall = struct.unpack_from("<3f", raw, 20)
    pic0 = raw[32:80].split(b"\0", 1)[0].decode("ascii")
    k_head = 128
    expected = k_head + n_v * 24 + n_t * 13 + n_f * n_v * 12
    assert len(raw) == expected, f"Size mismatch in {nfm_path}: {len(raw)} != {expected}"
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=k_head).reshape(-1, 6)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=k_head + n_v * 24).reshape(-1, 3)
    assert n_t > 0 and int(tris.max()) < n_v, f"Invalid triangle indices in {nfm_path}"
    u_min, u_max = float(verts[:, 3].min()), float(verts[:, 3].max())
    v_min, v_max = float(verts[:, 4].min()), float(verts[:, 4].max())
    assert 0.0 <= u_min and u_max <= 1.0 and 0.0 <= v_min and v_max <= 1.0, f"UV out of [0,1]: {u_min},{u_max},{v_min},{v_max}"
    im = Image.open(png_path)
    w, h = im.size
    assert w == h and w <= 4096 and (w & (w - 1)) == 0, f"Bad PNG size: {im.size}"
    return {
        "file": nfm_path.name,
        "bytes": len(raw),
        "magic": "NFM2",
        "land": land,
        "vertices": n_v,
        "triangles": n_t,
        "tall_m": round(tall, 3),
        "radius_m": round(far, 3),
        "picture": pic0,
        "png_size": [w, h],
        "uv_range": [round(u_min, 4), round(u_max, 4), round(v_min, 4), round(v_max, 4)],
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
        print(validate_nfm(OUT_DIR / "lighthouse.nfm", OUT_DIR / "lighthouse.png"))
        print(validate_nfm(OUT_DIR / "lighthouse_lit.nfm", OUT_DIR / "lighthouse_lit.png"))
    elif "--export" in argv:
        export_from_blender(OUT_DIR, render_preview=True)
    else:
        a, l = generate_textures(OUT_DIR)
        print(f"Generated {a} and {l}")
        try:
            import bpy  # noqa: F401
        except ImportError:
            return
        export_from_blender(OUT_DIR, render_preview=True)


if __name__ == "__main__":
    main()
