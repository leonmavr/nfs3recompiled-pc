"""Export the Victorian double-globe cast-iron street lamp to NFS III Recompiled NFM2 format.

Generates (NOT inserted into any track props.txt):
  assets/objects/street_lamp/street_lamp.png      (1024x1024 RGBA, alpha=250, 2x2 grid of 512x512 tiles)
  assets/objects/street_lamp/street_lamp_lit.png  (256x256 RGBA additive golden bloom halo + frosted globe glow)
  assets/objects/street_lamp/street_lamp.nfm      (NFM2 land=0 solid lamp mesh, 4.500 m tall, Y-up)
  assets/objects/street_lamp/street_lamp_lit.nfm  (NFM2 land=2 night globe glow + warm streetlight bloom quads)

Usage:
  1. Generate textures standalone (system python3 with PIL + numpy):
       python3 tools/export_street_lamp_nfm.py --textures-only
  2. Export NFM2s + render binary verification views (headless Blender 5.3):
       /snap/blender/7928/blender --background /home/leo/.gemini/antigravity/scratch/street_lamp_3d/street_lamp.blend \\
         --python tools/export_street_lamp_nfm.py -- --export
  3. Validate:
       python3 /home/leo/.agents/skills/nfs3-nfm2-asset/scripts/validate_nfm2.py assets/objects/street_lamp
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "street_lamp"
SCRATCH_DIR = Path("/home/leo/.gemini/antigravity/brain/e0bea204-c99c-4287-80f1-a445f1096db8/scratch")
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from track_model import write_model  # noqa: E402

SUN_WORLD = np.array([0.46, 0.62, -0.64], dtype=np.float64)
SUN_WORLD /= np.linalg.norm(SUN_WORLD)

ATLAS_SIZE = 1024
COLS, ROWS = 2, 2
TILE = ATLAS_SIZE // COLS  # 512 px
PAD_PX = 20

SCALE = 3.00 / 4.50  # Exact 3.000 m native height matching street_lamp.blend

# Object name -> (col, row, uv_scale_u_m, uv_scale_v_m)
TILE_MAP = {
    "LAMP_CastIron":   (0, 0, 0.90 * SCALE, 0.90 * SCALE),
    "LAMP_GlobeGlass": (1, 0, 0.48 * SCALE, 0.48 * SCALE),
    "LAMP_GoldCrest":  (0, 1, 0.20 * SCALE, 0.24 * SCALE),
    "LAMP_Bulb":       (1, 1, 0.20 * SCALE, 0.20 * SCALE),
}

GLOBE_CENTERS_NFM = [
    (-0.54 * SCALE, 3.960 * SCALE, 0.0),
    (0.54 * SCALE, 3.960 * SCALE, 0.0),
]


def tile_uv_bounds(col: int, row: int, pad_px: int = PAD_PX):
    u0 = (col * TILE + pad_px) / ATLAS_SIZE
    u1 = ((col + 1) * TILE - pad_px) / ATLAS_SIZE
    v0 = (row * TILE + pad_px) / ATLAS_SIZE
    v1 = ((row + 1) * TILE - pad_px) / ATLAS_SIZE
    return u0, v0, u1, v1


# ==============================================================================
# Procedural tiles for street_lamp.png (1024x1024, alpha=250) + _lit.png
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


def _make_cast_iron_tile(s: int) -> np.ndarray:
    """Almost-black forged/cast iron with hammered mottling & subtle metallic rim glint."""
    rng = np.random.default_rng(501)
    n_mac = _fbm(s, s, (6, 16, 32), (0.50, 0.30, 0.20), seed=501)
    n_fine = _fbm(s, s, (48, 96, 192), (0.45, 0.35, 0.20), seed=502)
    pits = np.clip((0.32 - n_fine) / 0.22, 0.0, 1.0)
    specks = rng.uniform(-2.5, 4.0, (s, s)).astype(np.float32)
    glint = np.clip((n_mac - 0.65) / 0.35, 0.0, 1.0) * 12.0
    base = 22.0 + (n_mac - 0.5) * 16.0 + (n_fine - 0.5) * 10.0 - pits * 7.0 + glint + specks
    return np.dstack([
        np.clip(base - 1.0, 12, 42),
        np.clip(base + 0.5, 13, 44),
        np.clip(base + 3.0, 15, 50),
    ]).astype(np.uint8)


def _make_victorian_glass_tile(s: int) -> np.ndarray:
    """Luminous ribbed Victorian clear glass with soft sky reflection & subtle warm bulb center."""
    n = _fbm(s, s, (4, 12, 24), (0.5, 0.3, 0.2), seed=510)
    yy, xx = np.meshgrid(np.linspace(0, 1, s), np.linspace(0, 1, s), indexing="ij")
    flutes = 0.5 + 0.5 * np.cos(xx * 2.0 * math.pi * 10.0)
    sky = 0.68 + 0.32 * (1.0 - yy)
    warm = np.exp(-(((xx - 0.5) / 0.26) ** 2 + ((yy - 0.52) / 0.26) ** 2))
    spec = np.exp(-(((xx - 0.34) / 0.14) ** 2 + ((yy - 0.28) / 0.18) ** 2))
    r = 178.0 * sky + 22.0 * flutes + 46.0 * warm + 36.0 * spec + (n - 0.5) * 14.0
    g = 186.0 * sky + 22.0 * flutes + 38.0 * warm + 36.0 * spec + (n - 0.5) * 14.0
    b = 198.0 * sky + 22.0 * flutes + 12.0 * warm + 38.0 * spec + (n - 0.5) * 14.0
    return np.dstack([np.clip(r, 155, 250), np.clip(g, 162, 250), np.clip(b, 170, 252)]).astype(np.uint8)


def _make_gold_crest_tile(s: int) -> np.ndarray:
    """Antique gold Victorian ornamental scrollwork/monogram crest on matching cast-iron bg."""
    from PIL import Image, ImageDraw

    bg = _make_cast_iron_tile(s)
    im = Image.fromarray(bg, "RGB")
    draw = ImageDraw.Draw(im)

    cx, cy = s // 2, s // 2
    gold_hi = (232, 186, 82)
    gold_mid = (198, 146, 52)
    gold_dk = (128, 90, 28)

    # Outer ornate crown & shield scroll strokes
    draw.ellipse((cx - 88, cy - 110, cx + 88, cy + 120), outline=gold_dk, width=14)
    draw.ellipse((cx - 82, cy - 104, cx + 82, cy + 114), outline=gold_mid, width=9)

    # Crown fleur-de-lis crest atop monogram
    draw.polygon([
        (cx, cy - 182), (cx - 18, cy - 122), (cx - 56, cy - 150),
        (cx - 34, cy - 98), (cx + 34, cy - 98), (cx + 56, cy - 150),
        (cx + 18, cy - 122),
    ], fill=gold_mid, outline=gold_hi)
    draw.ellipse((cx - 12, cy - 196, cx + 12, cy - 172), fill=gold_hi)

    # Symmetric side filigree curls
    for sgn in (-1, 1):
        pts_a = [
            (cx + sgn * 22, cy - 55), (cx + sgn * 116, cy - 72),
            (cx + sgn * 126, cy + 10), (cx + sgn * 62, cy + 52),
        ]
        draw.line(pts_a, fill=gold_hi, width=12, joint="curve")
        draw.ellipse((cx + sgn * 90 - 26, cy + 32, cx + sgn * 90 + 26, cy + 84), outline=gold_mid, width=10)
        draw.ellipse((cx + sgn * 72 - 30, cy - 42, cx + sgn * 72 + 30, cy + 18), outline=gold_hi, width=9)
        draw.line([
            (cx, cy + 115), (cx + sgn * 68, cy + 138), (cx + sgn * 102, cy + 95),
        ], fill=gold_mid, width=10, joint="curve")

    # Central intertwined Victorian monogram ("P" / ornate crest flourish)
    draw.line([(cx - 14, cy - 82), (cx - 14, cy + 96)], fill=gold_hi, width=18)
    draw.arc((cx - 42, cy - 84, cx + 56, cy + 8), start=-90, end=105, fill=gold_hi, width=16)
    draw.arc((cx - 56, cy - 22, cx + 56, cy + 92), start=-120, end=160, fill=gold_mid, width=13)
    draw.ellipse((cx - 18, cy + 116, cx + 18, cy + 148), fill=gold_hi, outline=gold_dk)

    # Subtle metallic brushed grain modulation over gold pixels
    arr = np.asarray(im, dtype=np.float32)
    n = _fbm(s, s, (16, 48, 96), (0.5, 0.3, 0.2), seed=520)
    is_gold = (arr[:, :, 0] - arr[:, :, 2]) > 35.0
    arr[is_gold] *= (0.86 + 0.28 * n[is_gold, None])
    return np.clip(arr, 0, 255).astype(np.uint8)


def _make_bulb_tile(s: int) -> np.ndarray:
    yy, xx = np.meshgrid(np.linspace(-1, 1, s), np.linspace(-1, 1, s), indexing="ij")
    d = np.hypot(xx, yy)
    core = np.exp(-(d ** 2) * 3.0)
    r = np.clip(245.0 + 10.0 * core, 232, 255)
    g = np.clip(212.0 + 38.0 * core, 198, 250)
    b = np.clip(145.0 + 78.0 * core, 128, 230)
    return np.dstack([r, g, b]).astype(np.uint8)


def generate_textures(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    atlas[:, :, :3] = 24
    atlas[:, :, 3] = 250

    makers = {
        "LAMP_CastIron":   _make_cast_iron_tile,
        "LAMP_GlobeGlass": _make_victorian_glass_tile,
        "LAMP_GoldCrest":  _make_gold_crest_tile,
        "LAMP_Bulb":       _make_bulb_tile,
    }
    for name, (col, row, _, _) in TILE_MAP.items():
        y0, y1 = row * TILE, (row + 1) * TILE
        x0, x1 = col * TILE, (col + 1) * TILE
        atlas[y0:y1, x0:x1, :3] = makers[name](TILE)
        atlas[y0:y1, x0:x1, 3] = 250  # avoids NFS3 alpha > 0.99 solid-surface grain blotches

    atlas_path = out_dir / "street_lamp.png"
    Image.fromarray(atlas, "RGBA").save(atlas_path, compress_level=6)

    # 256x256 additive night glow:
    #   left half  (x in [0.0, 0.5]): soft radial golden-white streetlight bloom halo
    #   right half (x in [0.5, 1.0]): warm-amber frosted globe surface glow
    S = 256
    glow = np.zeros((S, S, 3), dtype=np.float32)
    yy, xx = np.meshgrid(np.linspace(0, 1, S), np.linspace(0, 1, S), indexing="ij")

    # Left half: smooth radial bloom fading cleanly to 0 well inside borders (no quad edges!)
    in_l = (xx > 0.01) & (xx < 0.49) & (yy > 0.02) & (yy < 0.98)
    rl = np.hypot((xx - 0.25) / 0.21, (yy - 0.50) / 0.42)
    halo = np.exp(-(rl ** 1.55) * 3.1)
    core = np.exp(-(rl ** 2.0) * 14.0)
    edge_l = np.clip(1.0 - (rl - 0.65) / 0.35, 0.0, 1.0)
    l_rgb_r = np.clip((halo * 0.78 + core * 0.52) * edge_l, 0.0, 1.0)
    l_rgb_g = np.clip((halo * 0.58 + core * 0.44) * edge_l, 0.0, 1.0)
    l_rgb_b = np.clip((halo * 0.28 + core * 0.30) * edge_l, 0.0, 1.0)
    glow[:, :, 0] += np.where(in_l, l_rgb_r, 0.0)
    glow[:, :, 1] += np.where(in_l, l_rgb_g, 0.0)
    glow[:, :, 2] += np.where(in_l, l_rgb_b, 0.0)

    # Right half: rich warm-amber frosted globe glow (brightest near bulb center)
    in_r = (xx > 0.52) & (xx < 0.98) & (yy > 0.04) & (yy < 0.96)
    n = _fbm(S, S, (3, 7, 15), (0.5, 0.3, 0.2), seed=540)
    dy_g = (yy - 0.46) / 0.46
    g_val = np.clip((0.94 - 0.24 * (dy_g ** 2) + 0.08 * (n - 0.5)), 0.0, 1.0)
    glow[:, :, 0] += np.where(in_r, g_val * 1.00, 0.0)
    glow[:, :, 1] += np.where(in_r, g_val * 0.80, 0.0)
    glow[:, :, 2] += np.where(in_r, g_val * 0.42, 0.0)

    alpha = np.clip(glow.max(axis=2), 0.0, 1.0)
    tone = np.clip(glow / np.maximum(glow.max(axis=2, keepdims=True), 1e-4), 0.0, 1.0)
    lit_path = out_dir / "street_lamp_lit.png"
    Image.fromarray(np.clip(np.dstack([tone, alpha]) * 255.0, 0, 255).astype(np.uint8), "RGBA").save(lit_path, compress_level=6)
    return atlas_path, lit_path


# ==============================================================================
# Coordinate conversion, shading, UVs & footing skirt
# ==============================================================================
def blender_to_nfm(v):
    return np.array([v[0], v[2], -v[1]], dtype=np.float64)


def lit_shade(n: np.ndarray, obj_name: str) -> float:
    d = max(0.0, float(np.dot(n, SUN_WORLD)))
    if obj_name == "LAMP_CastIron":
        return float(max(0.42, min(0.96, 0.46 + 0.50 * d)))
    if obj_name == "LAMP_GlobeGlass":
        return float(max(0.82, min(1.06, 0.84 + 0.22 * d)))
    if obj_name == "LAMP_GoldCrest":
        return float(max(0.78, min(1.05, 0.80 + 0.25 * d)))
    if obj_name == "LAMP_Bulb":
        return 1.05
    return float(max(0.40, min(1.05, 0.62 + 0.42 * d)))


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
    eff_su = max(scale_u, du)
    eff_sv = max(scale_v, dv)

    cu = math.floor(float(pu.min()) / eff_su) * eff_su if du <= scale_u else float(pu.min())
    if pu.max() - cu > eff_su:
        cu = float(pu.min())
    cv = math.floor(float(pv.min()) / eff_sv) * eff_sv if dv <= scale_v else float(pv.min())
    if pv.max() - cv > eff_sv:
        cv = float(pv.min())

    fu = np.clip((pu - cu) / eff_su, 0.0, 1.0)
    fv = np.clip((pv - cv) / eff_sv, 0.0, 1.0)
    return np.column_stack([u0 + fu * su, v1 - fv * sv])


def gold_crest_uv(pts_nfm: np.ndarray) -> np.ndarray:
    """Cylindrical UV mapping each front/back crest plate upright & centered inside (0, 1) tile."""
    col, row, _, _ = TILE_MAP["LAMP_GoldCrest"]
    u0, v0, u1, v1 = tile_uv_bounds(col, row)
    su, sv = u1 - u0, v1 - v0
    # In NFM2 space: front (-Y in Blender) is +Z, back (+Y in Blender) is -Z
    is_front = float(pts_nfm[:, 2].mean()) > 0.0
    ang_deg = np.degrees(np.arctan2(pts_nfm[:, 0], pts_nfm[:, 2] if is_front else -pts_nfm[:, 2]))
    # Span [-24, +24] deg mapped left-to-right [0, 1] facing viewer
    fu = np.clip((ang_deg + 24.0) / 48.0, 0.0, 1.0)
    if is_front:
        fu = fu  # viewed from +Z looking toward -Z: +X is left in right-handed? No, looking at +Z from outside +Z, +X is RIGHT -> left-to-right increases with +X
    fv = np.clip((pts_nfm[:, 1] - 0.72 * SCALE) / ((0.96 - 0.72) * SCALE), 0.0, 1.0)
    return np.column_stack([u0 + fu * su, v1 - fv * sv])


def add_foundation_skirt(corners: list, tris: list, skirt_depth: float = 0.35):
    """12-sided cast-iron base footing skirt (-0.35 .. +0.03 m) for sloped curbs."""
    entry = TILE_MAP["LAMP_CastIron"]
    n_sides = 12
    r = 0.175 * SCALE
    y0, y1 = -skirt_depth, 0.03
    for i in range(n_sides):
        ni = (i + 1) % n_sides
        a0 = 2.0 * math.pi * i / n_sides
        a1 = 2.0 * math.pi * ni / n_sides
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
        sh = lit_shade(n, "LAMP_CastIron") * 0.85
        base = len(corners)
        for p, uv in zip(arr, uvs):
            corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
        tris.append([base, base + 1, base + 2])
        tris.append([base, base + 2, base + 3])


def add_globe_night_glow(lit_corners: list, lit_tris: list):
    """For both globes: warm-amber shell (strictly inside iron cage!) + soft bloom quads."""
    r_shell = 0.236 * SCALE
    u_segs, v_segs = 12, 8

    for cx, cy, cz in GLOBE_CENTERS_NFM:
        # 1. Warm amber frosted globe surface shell (strictly outside 0.232 m glass, inside 0.244 m cage!)
        rings = []
        for vi in range(v_segs + 1):
            t_v = vi / v_segs
            lat = -math.pi * 0.5 + math.pi * t_v
            rr = r_shell * math.cos(lat)
            yy = cy + r_shell * math.sin(lat)
            v_uv = 0.92 - 0.84 * t_v
            ring = []
            for ui in range(u_segs):
                a = 2.0 * math.pi * ui / u_segs
                u_uv = 0.56 + 0.38 * (ui / u_segs)
                idx = len(lit_corners)
                lit_corners.append([cx + rr * math.cos(a), yy, cz + rr * math.sin(a), u_uv, v_uv, 0.96])
                ring.append(idx)
            rings.append(ring)
        for vi in range(v_segs):
            r0, r1 = rings[vi], rings[vi + 1]
            for ui in range(u_segs):
                nu = (ui + 1) % u_segs
                lit_tris.append([r0[ui], r0[nu], r1[nu]])
                lit_tris.append([r0[ui], r1[nu], r1[ui]])

        # 2. 3 crossed vertical soft golden bloom halo quads + 1 horizontal halo quad
        s = 0.62 * SCALE
        for ang_deg in (0.0, 60.0, 120.0):
            ar = math.radians(ang_deg)
            tx, tz = math.cos(ar), math.sin(ar)
            p0 = (cx - tx * s, cy - s, cz - tz * s)
            p1 = (cx + tx * s, cy - s, cz + tz * s)
            p2 = (cx + tx * s, cy + s, cz + tz * s)
            p3 = (cx - tx * s, cy + s, cz - tz * s)
            b = len(lit_corners)
            for p, uv in ((p0, (0.02, 0.96)), (p1, (0.48, 0.96)), (p2, (0.48, 0.04)), (p3, (0.02, 0.04))):
                lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], 0.85])
            lit_tris.append([b, b + 1, b + 2])
            lit_tris.append([b, b + 2, b + 3])

        # Horizontal bloom quad
        b = len(lit_corners)
        for p, uv in (
            ((cx - s, cy, cz - s), (0.02, 0.96)),
            ((cx + s, cy, cz - s), (0.48, 0.96)),
            ((cx + s, cy, cz + s), (0.48, 0.04)),
            ((cx - s, cy, cz + s), (0.02, 0.04)),
        ):
            lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], 0.72])
        lit_tris.append([b, b + 1, b + 2])
        lit_tris.append([b, b + 2, b + 3])


# ==============================================================================
# Binary .nfm Verification Renders (Day Sky-Backdrop + Additive Night Glow)
# ==============================================================================
def _look_at(obj, target):
    from mathutils import Vector
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def _load_nfm_object(name: str, nfm_path: Path, png_path: Path, shade_scale: float = 1.0):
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

    day_obj = _load_nfm_object("SL_NFM2_Day", nfm_path, png_path, shade_scale=1.0)

    def set_cam(name, loc, target, lens):
        cd = bpy.data.cameras.new(name)
        cd.lens = lens
        cd.clip_start = 0.05
        cd.clip_end = 100.0
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        _look_at(co, target)
        scene.collection.objects.link(co)
        scene.camera = co

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, loc, target, lens, fn, rx, ry in (
        ("Cam_Front", (0.0, -4.80, 1.50),  (0.0, 0.0, 1.48), 48.0, "sl_nfm_front.png", 560, 960),
        ("Cam_Top",   (0.40, -1.70, 2.57), (0.0, 0.0, 2.55), 48.0, "sl_nfm_top.png",   880, 620),
        ("Cam_Base",  (0.22, -1.18, 0.48), (0.0, 0.0, 0.42), 50.0, "sl_nfm_base.png",  880, 620),
    ):
        set_cam(name, loc, target, lens)
        scene.render.resolution_x = rx
        scene.render.resolution_y = ry
        scene.render.filepath = str(out_dir / fn)
        bpy.ops.render.render(write_still=True)

    # Night render passes: darkened day lamp on deep night sky + pure additive lit glow pass
    bpy.data.objects.remove(day_obj, do_unlink=True)
    night_base = _load_nfm_object("SL_NFM2_NightBase", nfm_path, png_path, shade_scale=0.28)

    world = bpy.data.worlds.new("NightWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.004, 0.008, 0.018, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"

    set_cam("Cam_Night", (0.80, -4.75, 1.50), (0.0, 0.0, 1.48), 48.0)
    scene.render.resolution_x = 560
    scene.render.resolution_y = 960
    scene.render.filepath = str(out_dir / "sl_nfm_night_base.png")
    bpy.ops.render.render(write_still=True)

    # Pure additive preview matching NFS III land=2 (glDepthMask(FALSE), GL_SRC_ALPHA + GL_ONE):
    # Render each connected glow component (globe shells vs each halo quad) onto pure black
    # with the dark lamp as depth occluder, then sum them cleanly in Python PIL!
    nb_nt = night_base.data.materials[0].node_tree
    nb_nt.nodes.clear()
    nb_out = nb_nt.nodes.new("ShaderNodeOutputMaterial")
    nb_em = nb_nt.nodes.new("ShaderNodeEmission")
    nb_em.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    nb_em.inputs["Strength"].default_value = 0.0
    nb_nt.links.new(nb_em.outputs["Emission"], nb_out.inputs["Surface"])
    bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)

    def build_lit_part(part_name, verts_arr, tris_arr, shade_scale=1.10):
        v_bl = np.column_stack([verts_arr[:, 0], -verts_arr[:, 2], verts_arr[:, 1]]).astype(np.float32)
        uv_bl = np.column_stack([verts_arr[:, 3], 1.0 - verts_arr[:, 4]]).astype(np.float32)
        sh = verts_arr[:, 5].astype(np.float32) * shade_scale
        mesh = bpy.data.meshes.new(part_name + "_M")
        mesh.vertices.add(len(v_bl))
        mesh.vertices.foreach_set("co", v_bl.ravel())
        mesh.loops.add(len(tris_arr) * 3)
        mesh.loops.foreach_set("vertex_index", tris_arr.ravel())
        mesh.polygons.add(len(tris_arr))
        mesh.polygons.foreach_set("loop_start", np.arange(len(tris_arr), dtype=np.int32) * 3)
        mesh.polygons.foreach_set("loop_total", np.full(len(tris_arr), 3, dtype=np.int32))
        uv_l = mesh.uv_layers.new(name="UVMap")
        uv_l.data.foreach_set("uv", uv_bl[tris_arr.ravel()].ravel())
        ca = mesh.color_attributes.new(name="NFMShade", type="FLOAT_COLOR", domain="CORNER")
        sc = np.clip(sh[tris_arr.ravel()], 0.0, 1.5)
        ca.data.foreach_set("color", np.column_stack([sc, sc, sc, np.ones_like(sc)]).astype(np.float32).ravel())
        mesh.update(calc_edges=True)

        mat = bpy.data.materials.new(part_name + "_Mat")
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(str(lit_png), check_existing=True)
        tex.image = img
        tex.extension = "EXTEND"
        attr = nt.nodes.new("ShaderNodeAttribute")
        attr.attribute_name = "NFMShade"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        ma = nt.nodes.new("ShaderNodeMath")
        ma.operation = "MULTIPLY"
        emit = nt.nodes.new("ShaderNodeEmission")
        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(attr.outputs["Color"], mix.inputs["B"])
        nt.links.new(tex.outputs["Alpha"], ma.inputs[0])
        nt.links.new(attr.outputs["Fac"], ma.inputs[1])
        nt.links.new(mix.outputs["Result"], emit.inputs["Color"])
        nt.links.new(ma.outputs["Value"], emit.inputs["Strength"])
        nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(part_name, mesh)
        scene.collection.objects.link(obj)
        return obj

    # Parse actual street_lamp_lit.nfm binary and split globe shells (u>=0.5) vs halo quads (u<0.5)
    raw_l = lit_nfm.read_bytes()
    _, l_nv, l_nt, _ = struct.unpack_from("<4I", raw_l, 4)
    l_verts = np.frombuffer(raw_l, dtype="<f4", count=l_nv * 6, offset=128).reshape(-1, 6)
    l_tris = np.frombuffer(raw_l, dtype="<u4", count=l_nt * 3, offset=128 + l_nv * 24).reshape(-1, 3)

    shell_mask = l_verts[l_tris[:, 0], 3] >= 0.5
    shell_tris = l_tris[shell_mask]
    halo_tris = l_tris[~shell_mask]
    # Group halo quads (2 tris per quad = 8 quads: 4 per globe)
    halo_groups = [halo_tris[i:i + 2] for i in range(0, len(halo_tris), 2)]

    # Helper to render & sum additive passes to a single RGB PNG via numpy/PIL
    def render_additive_stack(cam_name, rx, ry, out_png, base_png_name, bloom_scale=0.35):
        set_cam(cam_name, scene.camera.location, (0.0, 0.0, 1.48 if "Full" in cam_name else 2.55), 48.0)
        scene.render.resolution_x = rx
        scene.render.resolution_y = ry
        tmp_p = out_dir / "_tmp_lit_pass.png"
        # Pass 1: globe shells occluded by iron cage
        o = build_lit_part("SL_ShellPass", l_verts, shell_tris, shade_scale=1.05)
        scene.render.filepath = str(tmp_p)
        bpy.ops.render.render(write_still=True)
        bpy.data.objects.remove(o, do_unlink=True)
        acc = np.zeros((ry, rx, 3), dtype=np.float32)

        def read_tmp():
            im = bpy.data.images.load(str(tmp_p), check_existing=False)
            px = np.array(im.pixels[:], dtype=np.float32).reshape(ry, rx, 4)[::-1, :, :3]
            bpy.data.images.remove(im)
            return px

        acc += read_tmp()
        # Pass 2+: each bloom quad independently (no depth cross-cutting between quads!)
        # Disable depth occlusion for soft bloom quads by hiding the dark lamp occluder
        night_base.hide_render = True
        for gi, hg in enumerate(halo_groups):
            o = build_lit_part(f"SL_Halo_{gi}", l_verts, hg, shade_scale=bloom_scale)
            scene.render.filepath = str(tmp_p)
            bpy.ops.render.render(write_still=True)
            bpy.data.objects.remove(o, do_unlink=True)
            acc += read_tmp()
        night_base.hide_render = False
        # Convert linear pixels read back from PNG (which are sRGB-encoded bytes in Blender -> linear!)
        # Write exact summed PNG using Blender image API
        base_im = bpy.data.images.load(str(out_dir / base_png_name), check_existing=False)
        base_px = np.array(base_im.pixels[:], dtype=np.float32).reshape(ry, rx, 4)[::-1, :, :3]
        bpy.data.images.remove(base_im)
        summed = np.clip(base_px + acc, 0.0, 1.0)[::-1, :, :]
        rgba = np.concatenate([summed, np.ones((ry, rx, 1), dtype=np.float32)], axis=2)
        out_im = bpy.data.images.new("_out_sum", width=rx, height=ry, alpha=False)
        out_im.pixels.foreach_set(rgba.ravel())
        out_im.filepath_raw = str(out_dir / out_png)
        out_im.file_format = "PNG"
        out_im.save()
        bpy.data.images.remove(out_im)
        if tmp_p.exists():
            tmp_p.unlink()

    set_cam("Cam_NightFull", (0.80, -4.75, 1.50), (0.0, 0.0, 1.48), 48.0)
    render_additive_stack("Cam_NightFull", 560, 960, "sl_nfm_night_final.png", "sl_nfm_night_base.png", bloom_scale=0.38)

    # Also render dark base at close-up top angle then additive bloom stack
    night_base.data.materials[0].node_tree.nodes.clear()
    bpy.data.objects.remove(night_base, do_unlink=True)
    night_base = _load_nfm_object("SL_NFM2_NightTopBase", nfm_path, png_path, shade_scale=0.28)
    bg.inputs["Color"].default_value = (0.004, 0.008, 0.018, 1.0)
    set_cam("Cam_NightTop", (0.40, -1.70, 2.57), (0.0, 0.0, 2.55), 48.0)
    scene.render.resolution_x = 880
    scene.render.resolution_y = 620
    scene.render.filepath = str(out_dir / "sl_nfm_night_top_base.png")
    bpy.ops.render.render(write_still=True)

    nb_nt = night_base.data.materials[0].node_tree
    nb_nt.nodes.clear()
    nb_out = nb_nt.nodes.new("ShaderNodeOutputMaterial")
    nb_em = nb_nt.nodes.new("ShaderNodeEmission")
    nb_em.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    nb_em.inputs["Strength"].default_value = 0.0
    nb_nt.links.new(nb_em.outputs["Emission"], nb_out.inputs["Surface"])
    bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    render_additive_stack("Cam_NightTop", 880, 620, "sl_nfm_night_top_final.png", "sl_nfm_night_top_base.png", bloom_scale=0.34)

    print(f"[STREET_LAMP_NFM] rendered true additive binary NFM2 verification views to {out_dir}", flush=True)


# ==============================================================================
# Export from Blender
# ==============================================================================
def export_from_blender(out_dir: Path = OUT_DIR) -> dict:
    import bpy
    import bmesh

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas_path = out_dir / "street_lamp.png"
    lit_path = out_dir / "street_lamp_lit.png"
    if not atlas_path.exists() or not lit_path.exists():
        raise RuntimeError("Textures missing; run --textures-only with system python3 first")

    corners, tris = [], []
    lit_corners, lit_tris = [], []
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

            if obj_name == "LAMP_GoldCrest":
                uvs = gold_crest_uv(pts_nfm)
            else:
                uvs = tangent_uv_in_tile(pts_nfm, n, tile_entry)

            sh = lit_shade(n, obj_name)
            b = len(corners)
            for p, uv in zip(pts_nfm, uvs):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([b, b + 1, b + 2])
            tc += 1

        obj_stats[obj_name] = tc
        bm.free()
        eval_obj.to_mesh_clear()

    add_foundation_skirt(corners, tris, skirt_depth=0.35)
    add_globe_night_glow(lit_corners, lit_tris)

    sl_nfm = out_dir / "street_lamp.nfm"
    write_model(sl_nfm, corners, tris, ("street_lamp.png",), land=False)

    lit_nfm = out_dir / "street_lamp_lit.nfm"
    write_model(lit_nfm, lit_corners, lit_tris, ("street_lamp_lit.png",), land=2)

    ys = [c[1] for c in corners]
    res = {
        "street_lamp_nfm": str(sl_nfm),
        "bytes": sl_nfm.stat().st_size,
        "corners": len(corners),
        "triangles": len(tris),
        "y_min": round(min(ys), 3),
        "y_max": round(max(ys), 3),
        "lit_nfm": str(lit_nfm),
        "lit_bytes": lit_nfm.stat().st_size,
        "lit_triangles": len(lit_tris),
        "objects": obj_stats,
    }
    print(f"[STREET_LAMP_NFM] export complete: {res}", flush=True)
    render_nfm_verification(sl_nfm, atlas_path, lit_nfm, lit_path, SCRATCH_DIR)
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
