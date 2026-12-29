"""Export 'Cafe San Pedro / Coffee & Bakery' to NFS III Recompiled NFM2 (day + night glow).

Generates (NOT inserted into any track props.txt):
  assets/objects/cafe_san_pedro/cafe_san_pedro.png      (2048x2048 RGBA, alpha=250)
  assets/objects/cafe_san_pedro/cafe_san_pedro_lit.png  (256x256 RGBA additive windows + lantern bloom)
  assets/objects/cafe_san_pedro/cafe_san_pedro.nfm      (NFM2 land=0 solid, 12.00 m tall, Y-up)
  assets/objects/cafe_san_pedro/cafe_san_pedro_lit.nfm  (NFM2 land=2 night windows + 3 arcade lanterns)

Usage:
  python3 tools/export_cafe_san_pedro_nfm.py --textures-only
  /snap/blender/7928/blender --background /home/leo/.gemini/antigravity/scratch/cafe_san_pedro_3d/cafe_san_pedro.blend \\
    --python tools/export_cafe_san_pedro_nfm.py -- --export
  python3 /home/leo/.agents/skills/nfs3-nfm2-asset/scripts/validate_nfm2.py assets/objects/cafe_san_pedro
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "cafe_san_pedro"
SCRATCH_DIR = Path("/home/leo/.gemini/antigravity/brain/e0bea204-c99c-4287-80f1-a445f1096db8/scratch")
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from track_model import write_model  # noqa: E402

SUN_WORLD = np.array([0.46, 0.62, -0.64], dtype=np.float64)
SUN_WORLD /= np.linalg.norm(SUN_WORLD)

ATLAS_SIZE = 2048
TILE = 512
PAD_PX = 20

# Standard 512x512 tiles: (col, row, scale_u_m, scale_v_m)
TILE_MAP = {
    "CSP_RedBrick":        (0, 0, 1.85, 1.45),
    "CSP_LimestoneTrim":   (1, 0, 2.20, 2.20),
    "CSP_RoofTiles":       (2, 0, 1.60, 1.60),
    "CSP_WoodDoors":       (3, 0, 1.40, 1.80),
    "CSP_DarkIron":        (0, 1, 1.00, 1.00),
    "CSP_WindowGlass":     (1, 1, 1.50, 1.80),
    "CSP_Brass":           (2, 1, 0.80, 0.80),
    "CSP_InteriorDark":    (3, 1, 2.00, 2.00),
    "CSP_GableCrest":      (0, 3, 0.88, 0.88),
    "CSP_PilasterRelief":  (1, 3, 0.26, 1.98),
    "CSP_SpandrelDiamond": (2, 3, 0.36, 0.36),
    "CSP_WoodShutters":    (3, 3, 0.55, 1.60),
}

# Building dimensions matching build_cafe_san_pedro.py
HW, HD = 3.62, 3.70
FY, BY = -HD, HD
WALL_T = 0.28
Z_UPPER_BOT, Z_UPPER_TOP = 5.36, 9.62


def tile_uv_bounds(col: int, row: int, pad_px: int = PAD_PX):
    u0 = (col * TILE + pad_px) / ATLAS_SIZE
    u1 = ((col + 1) * TILE - pad_px) / ATLAS_SIZE
    v0 = (row * TILE + pad_px) / ATLAS_SIZE
    v1 = ((row + 1) * TILE - pad_px) / ATLAS_SIZE
    return u0, v0, u1, v1


# ==============================================================================
# Procedural Atlas Generator (2048x2048 RGBA, alpha=250) + Night Glow PNG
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


def _make_brick_tile(s: int) -> np.ndarray:
    rng = np.random.default_rng(601)
    n_mac = _fbm(s, s, (4, 8, 16), (0.5, 0.3, 0.2), seed=601)
    n_grn = _fbm(s, s, (24, 64, 128), (0.45, 0.35, 0.20), seed=602)
    n_rows, n_cols = 12, 6
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    ry = yy * n_rows
    ri, fy = np.floor(ry).astype(np.int32) % n_rows, ry - np.floor(ry)
    cx = (xx * n_cols + (ri % 2) * 0.5) % n_cols
    ci, fx = np.floor(cx).astype(np.int32) % n_cols, cx - np.floor(cx)
    palette = np.array([
        [146, 78, 52], [160, 88, 58], [130, 68, 46], [172, 98, 66],
        [120, 62, 42], [154, 84, 56], [138, 74, 48],
    ], dtype=np.float32)
    bc = np.zeros((n_rows, n_cols, 3), dtype=np.float32)
    for r in range(n_rows):
        for c in range(n_cols):
            bc[r, c] = np.clip(palette[rng.integers(0, len(palette))] + rng.uniform(-11, 11, 3), 55, 200)
    rgb = bc[ri, ci]
    ey, ex = np.minimum(fy, 1.0 - fy), np.minimum(fx, 1.0 - fx)
    mortar = np.maximum(
        np.clip(1.0 - (ey - 0.045) / 0.024, 0.0, 1.0),
        np.clip(1.0 - (ex - 0.022) / 0.015, 0.0, 1.0),
    )
    bevel = np.minimum(np.clip((ey - 0.047) / 0.07, 0.82, 1.0), np.clip((ex - 0.024) / 0.045, 0.84, 1.0))
    rgb = rgb * bevel[:, :, None] * (0.86 + 0.24 * n_mac[:, :, None]) + (n_grn[:, :, None] - 0.5) * 14.0
    mrgb = np.array([182.0, 170.0, 152.0], dtype=np.float32) + (n_grn[:, :, None] - 0.5) * 14.0
    return np.clip(rgb * (1.0 - mortar[:, :, None]) + mrgb * mortar[:, :, None], 35, 215).astype(np.uint8)


def _make_limestone_tile(s: int, with_ashlar: bool = True) -> np.ndarray:
    rng = np.random.default_rng(611)
    n_big = _fbm(s, s, (4, 8, 16), (0.50, 0.30, 0.20), seed=611)
    n_bed = _fbm(s, s, (8, 16, 32), (0.50, 0.30, 0.20), seed=612)
    n_pore = _fbm(s, s, (24, 48, 96), (0.45, 0.35, 0.20), seed=613)
    n_fine = _fbm(s, s, (64, 128, 256), (0.45, 0.35, 0.20), seed=614)
    bed = np.repeat(n_bed[::4, :], 4, axis=0)[:s, :s]
    r = 224.0 + (n_big - 0.5) * 26.0 + (bed - 0.5) * 16.0 + (n_fine - 0.5) * 20.0
    g = 214.0 + (n_big - 0.5) * 25.0 + (bed - 0.5) * 15.0 + (n_fine - 0.5) * 19.0
    b = 192.0 + (n_big - 0.5) * 24.0 + (bed - 0.5) * 14.0 + (n_fine - 0.5) * 18.0
    soft_pits = np.clip((0.36 - n_pore) / 0.24, 0.0, 1.0) ** 1.35
    pit_depth = np.zeros((s, s), dtype=np.float32)
    yy, xx = np.ogrid[:s, :s]
    for _ in range(1100):
        py, px = int(rng.integers(0, s)), int(rng.integers(0, s))
        rx, ry = float(rng.uniform(1.2, 4.2)), float(rng.uniform(1.0, 2.5))
        st = float(rng.uniform(0.35, 0.85))
        x0, x1 = max(0, int(px - rx - 1)), min(s, int(px + rx + 2))
        y0, y1 = max(0, int(py - ry - 1)), min(s, int(py + ry + 2))
        m = np.clip(1.0 - (((xx[0:1, x0:x1] - px) / rx) ** 2 + ((yy[y0:y1, 0:1] - py) / ry) ** 2), 0.0, 1.0) ** 0.7 * st
        pit_depth[y0:y1, x0:x1] = np.maximum(pit_depth[y0:y1, x0:x1], m)
    pits = np.clip(pit_depth + soft_pits * 0.55, 0.0, 1.0)
    r -= pits * 54.0
    g -= pits * 53.0
    b -= pits * 49.0
    if with_ashlar:
        # Very subtle coursed cream ashlar seams
        yy_f, xx_f = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
        ry = (yy_f * 4.0) % 1.0
        ri = np.floor(yy_f * 4.0).astype(np.int32)
        cx = (xx_f * 2.0 + (ri % 2) * 0.5) % 1.0
        seam = np.maximum(np.clip(1.0 - np.minimum(ry, 1.0 - ry) / 0.012, 0.0, 1.0),
                          np.clip(1.0 - np.minimum(cx, 1.0 - cx) / 0.008, 0.0, 1.0))
        r -= seam * 28.0
        g -= seam * 28.0
        b -= seam * 25.0
    return np.dstack([np.clip(r, 118, 245), np.clip(g, 112, 238), np.clip(b, 98, 224)]).astype(np.uint8)


def _make_roof_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (6, 18, 48), (0.5, 0.3, 0.2), seed=620)
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    ridge = 0.5 + 0.5 * np.cos(xx * 2.0 * math.pi * 6.0)
    base_r = 166.0 + 38.0 * ridge + (n - 0.5) * 28.0
    base_g = 86.0 + 22.0 * ridge + (n - 0.5) * 20.0
    base_b = 54.0 + 14.0 * ridge + (n - 0.5) * 14.0
    return np.dstack([np.clip(base_r, 95, 220), np.clip(base_g, 42, 130), np.clip(base_b, 26, 92)]).astype(np.uint8)


def _make_wood_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (4, 12, 32), (0.5, 0.3, 0.2), seed=624)
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    grain = 0.5 + 0.5 * np.sin((xx * 22.0 + n * 4.5) * math.pi)
    r = 96.0 + 28.0 * grain + (n - 0.5) * 18.0
    g = 52.0 + 18.0 * grain + (n - 0.5) * 12.0
    b = 26.0 + 10.0 * grain + (n - 0.5) * 8.0
    return np.dstack([np.clip(r, 52, 142), np.clip(g, 28, 86), np.clip(b, 14, 48)]).astype(np.uint8)


def _make_shutters_tile(s: int) -> np.ndarray:
    """Warm dark walnut louvered shutter slats with crisp horizontal slat shadows."""
    wood = _make_wood_tile(s).astype(np.float32) * 0.88
    yy = np.linspace(0, 1, s)[:, None]
    slats = (yy * 28.0) % 1.0
    shade = np.where(slats < 0.28, 0.42, 0.72 + 0.36 * (1.0 - slats))
    wood *= shade[:, :, None]
    # Center frame border & mid rail
    xx = np.linspace(0, 1, s)[None, :]
    frame = (xx < 0.14) | (xx > 0.86) | (yy < 0.06) | (yy > 0.94) | ((yy > 0.46) & (yy < 0.54))
    plain = _make_wood_tile(s).astype(np.float32) * 0.92
    out = np.where(frame[:, :, None], plain, wood)
    return np.clip(out, 18, 150).astype(np.uint8)


def _make_dark_iron_tile(s: int) -> np.ndarray:
    n_mac = _fbm(s, s, (6, 16, 32), (0.5, 0.3, 0.2), seed=630)
    n_fine = _fbm(s, s, (48, 96, 192), (0.45, 0.35, 0.20), seed=631)
    v = 24.0 + (n_mac - 0.5) * 16.0 + (n_fine - 0.5) * 10.0
    return np.dstack([np.clip(v - 1, 12, 44), np.clip(v + 0.5, 13, 46), np.clip(v + 3, 15, 52)]).astype(np.uint8)


def _make_glass_tile(s: int) -> np.ndarray:
    """Warm reflective storefront & apartment glass with faint cozy bakery hint."""
    n = _fbm(s, s, (3, 7, 15), (0.5, 0.3, 0.2), seed=634)
    yy, xx = np.meshgrid(np.linspace(0, 1, s), np.linspace(0, 1, s), indexing="ij")
    warm = np.exp(-(((xx - 0.5) / 0.42) ** 2 + ((yy - 0.65) / 0.38) ** 2))
    sky = (1.0 - yy) * 0.45 + 0.20 * np.exp(-(((xx + yy) - 0.72) / 0.14) ** 2)
    r = 46.0 + 36.0 * sky + 48.0 * warm + (n - 0.5) * 12.0
    g = 48.0 + 42.0 * sky + 36.0 * warm + (n - 0.5) * 12.0
    b = 52.0 + 52.0 * sky + 12.0 * warm + (n - 0.5) * 12.0
    return np.dstack([np.clip(r, 26, 148), np.clip(g, 28, 136), np.clip(b, 30, 124)]).astype(np.uint8)


def _make_brass_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (6, 20, 48), (0.5, 0.3, 0.2), seed=636)
    yy, xx = np.meshgrid(np.linspace(0, 1, s), np.linspace(0, 1, s), indexing="ij")
    sheen = np.exp(-((xx - 0.42) / 0.25) ** 2)
    return np.dstack([
        np.clip(174 + 46 * sheen + (n - 0.5) * 20, 130, 232),
        np.clip(136 + 38 * sheen + (n - 0.5) * 18, 98, 192),
        np.clip(62 + 24 * sheen + (n - 0.5) * 12, 42, 108),
    ]).astype(np.uint8)


def _make_interior_bakery_tile(s: int) -> np.ndarray:
    """Warm cozy dark cafe/bakery backing so storefront arches feel rich & deep."""
    n = _fbm(s, s, (4, 12, 24), (0.5, 0.3, 0.2), seed=638)
    yy, xx = np.meshgrid(np.linspace(0, 1, s), np.linspace(0, 1, s), indexing="ij")
    glow = np.exp(-(((xx - 0.5) / 0.45) ** 2 + ((yy - 0.35) / 0.38) ** 2))
    r = 44.0 + 48.0 * glow + (n - 0.5) * 14.0
    g = 32.0 + 34.0 * glow + (n - 0.5) * 10.0
    b = 20.0 + 18.0 * glow + (n - 0.5) * 8.0
    return np.dstack([np.clip(r, 18, 118), np.clip(g, 14, 86), np.clip(b, 10, 56)]).astype(np.uint8)


def _make_sign_frieze_banner(w: int = 2048, h: int = 512) -> np.ndarray:
    """Full-width 2048x512 cream limestone fascia banner: 'CAFÉ SAN PEDRO / COFFEE & BAKERY'."""
    from PIL import Image, ImageDraw, ImageFont

    bg_sq = _make_limestone_tile(512, with_ashlar=False)
    bg = np.tile(bg_sq, (1, 4, 1))[:, :w, :]
    im = Image.fromarray(bg, "RGB")
    draw = ImageDraw.Draw(im)

    # Subtle moulded top & bottom architectural border shadow lines
    draw.rectangle((0, 0, w, 24), fill=(172, 160, 140))
    draw.rectangle((0, h - 22, w, h), fill=(166, 154, 134))
    draw.rectangle((0, 24, w, 34), fill=(230, 220, 200))

    # Crisp dark espresso-bronze architectural capitals matching reference
    font_candidates = [
        "/usr/share/fonts/truetype/lato/Lato-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    font_path = font_candidates[-1]
    for fp in font_candidates:
        if Path(fp).exists():
            font_path = fp
            break

    # Pre-compensate for the 15.0:1 physical frieze quad vs 4.26:1 atlas slice (ratio = 3.52)
    # so the letters render tall, crisp, and 100% undistorted on the 3D building!
    text = "CAFÉ SAN PEDRO / COFFEE & BAKERY"
    virt_w = int(round(w * 3.52))
    txt_layer = Image.new("RGBA", (virt_w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(txt_layer)
    font = ImageFont.truetype(font_path, 300)
    bbox = td.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (virt_w - tw) // 2 - bbox[0]
    ty = (h - th) // 2 - bbox[1] + 18
    td.text((tx + 6, ty + 4), text, font=font, fill=(232, 222, 202, 180))
    td.text((tx, ty), text, font=font, fill=(44, 34, 24, 255))
    txt_fit = txt_layer.resize((w, h), Image.Resampling.LANCZOS)
    im = Image.alpha_composite(im.convert("RGBA"), txt_fit).convert("RGB")
    return np.asarray(im, dtype=np.uint8)


def _make_gable_crest_tile(s: int) -> np.ndarray:
    from PIL import Image, ImageDraw

    im = Image.fromarray(_make_limestone_tile(s, with_ashlar=False), "RGB")
    d = ImageDraw.Draw(im)
    cx, cy = s // 2, s // 2
    dk, md, hi = (96, 84, 68), (164, 150, 128), (242, 234, 218)
    d.ellipse((cx - 156, cy - 186, cx + 156, cy + 186), fill=md, outline=dk, width=14)
    d.ellipse((cx - 122, cy - 152, cx + 122, cy + 152), fill=hi, outline=dk, width=10)
    d.rounded_rectangle((cx - 84, cy - 94, cx + 84, cy + 106), radius=44, fill=(204, 190, 168), outline=dk, width=10)
    d.polygon([(cx, cy - 160), (cx - 48, cy - 104), (cx + 48, cy - 104)], fill=hi, outline=dk)
    # Crossbar & heraldic rosette inside shield
    d.line((cx, cy - 68, cx, cy + 78), fill=dk, width=8)
    d.line((cx - 56, cy + 4, cx + 56, cy + 4), fill=dk, width=8)
    d.ellipse((cx - 26, cy - 22, cx + 26, cy + 30), fill=hi, outline=dk, width=8)
    for sx in (-1, 1):
        d.ellipse((cx + sx * 144 - 34, cy - 58, cx + sx * 144 + 34, cy + 58), fill=md, outline=dk, width=8)
    return np.asarray(im, dtype=np.uint8)


def _make_pilaster_relief_tile(s: int) -> np.ndarray:
    from PIL import Image, ImageDraw

    im = Image.fromarray(_make_limestone_tile(s, with_ashlar=False), "RGB")
    d = ImageDraw.Draw(im)
    dk, md, hi = (94, 84, 68), (168, 156, 134), (240, 232, 216)
    d.rectangle((32, 16, s - 32, s - 16), outline=dk, width=18)
    d.rectangle((62, 42, s - 62, s - 42), fill=md, outline=hi, width=8)
    for yc in range(96, s - 60, 104):
        d.ellipse((s // 2 - 80, yc - 42, s // 2 + 80, yc + 42), outline=dk, width=12)
        d.ellipse((s // 2 - 30, yc - 26, s // 2 + 30, yc + 26), fill=hi, outline=dk, width=8)
    return np.asarray(im, dtype=np.uint8)


def _make_spandrel_diamond_tile(s: int) -> np.ndarray:
    from PIL import Image, ImageDraw

    im = Image.fromarray(_make_limestone_tile(s, with_ashlar=False), "RGB")
    d = ImageDraw.Draw(im)
    c = s // 2
    d.rectangle((22, 22, s - 22, s - 22), fill=(116, 120, 124), outline=(72, 74, 78), width=10)
    d.polygon([(c, 58), (s - 58, c), (c, s - 58), (58, c)], fill=(214, 204, 186), outline=(88, 92, 96))
    d.ellipse((c - 56, c - 56, c + 56, c + 56), fill=(154, 102, 78), outline=(72, 74, 78), width=6)
    return np.asarray(im, dtype=np.uint8)


def generate_textures(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    atlas[:, :, :3] = 180
    atlas[:, :, 3] = 250

    makers = {
        "CSP_RedBrick":        _make_brick_tile,
        "CSP_LimestoneTrim":   _make_limestone_tile,
        "CSP_RoofTiles":       _make_roof_tile,
        "CSP_WoodDoors":       _make_wood_tile,
        "CSP_DarkIron":        _make_dark_iron_tile,
        "CSP_WindowGlass":     _make_glass_tile,
        "CSP_Brass":           _make_brass_tile,
        "CSP_InteriorDark":    _make_interior_bakery_tile,
        "CSP_GableCrest":      _make_gable_crest_tile,
        "CSP_PilasterRelief":  _make_pilaster_relief_tile,
        "CSP_SpandrelDiamond": _make_spandrel_diamond_tile,
        "CSP_WoodShutters":    _make_shutters_tile,
    }
    for name, (col, row, _, _) in TILE_MAP.items():
        y0, y1 = row * TILE, (row + 1) * TILE
        x0, x1 = col * TILE, (col + 1) * TILE
        atlas[y0:y1, x0:x1, :3] = makers[name](TILE)
        atlas[y0:y1, x0:x1, 3] = 250

    # Row 2 (y=1024..1536): full-width 2048x512 hero banner for 'CAFE SAN PEDRO / COFFEE & BAKERY'
    atlas[1024:1536, 0:2048, :3] = _make_sign_frieze_banner(2048, 512)
    atlas[1024:1536, 0:2048, 3] = 250

    atlas_path = out_dir / "cafe_san_pedro.png"
    Image.fromarray(atlas, "RGBA").save(atlas_path, compress_level=6)

    # 256x256 additive night glow: left = warm bakery windows, right = soft radial lantern bloom
    S = 256
    glow = np.zeros((S, S, 3), dtype=np.float32)
    yy, xx = np.meshgrid(np.linspace(0, 1, S), np.linspace(0, 1, S), indexing="ij")
    n = _fbm(S, S, (3, 7, 15), (0.5, 0.3, 0.2), seed=650)

    # Left half: warm golden-amber bakery & apartment window glow
    in_l = (xx > 0.02) & (xx < 0.48) & (yy > 0.04) & (yy < 0.96)
    ex = np.clip(1.0 - (np.abs(xx - 0.25) - 0.16) / 0.08, 0.0, 1.0)
    ey = np.clip(1.0 - (np.abs(yy - 0.50) - 0.36) / 0.10, 0.0, 1.0)
    wm = np.where(in_l, np.clip((0.92 + 0.12 * (n - 0.5)) * ex * ey, 0.0, 1.0), 0.0)
    glow[:, :, 0] += wm * 1.00
    glow[:, :, 1] += wm * 0.78
    glow[:, :, 2] += wm * 0.40

    # Right half: soft golden lantern bloom halo
    in_r = (xx > 0.51) & (xx < 0.99) & (yy > 0.02) & (yy < 0.98)
    rr = np.hypot((xx - 0.75) / 0.21, (yy - 0.50) / 0.42)
    halo = np.exp(-(rr ** 1.55) * 2.8)
    core = np.exp(-(rr ** 2.0) * 13.0)
    ed = np.clip(1.0 - (rr - 0.65) / 0.35, 0.0, 1.0)
    glow[:, :, 0] += np.where(in_r, np.clip((halo * 0.85 + core * 0.50) * ed, 0.0, 1.0), 0.0)
    glow[:, :, 1] += np.where(in_r, np.clip((halo * 0.62 + core * 0.42) * ed, 0.0, 1.0), 0.0)
    glow[:, :, 2] += np.where(in_r, np.clip((halo * 0.30 + core * 0.26) * ed, 0.0, 1.0), 0.0)

    alpha = np.clip(glow.max(axis=2), 0.0, 1.0)
    tone = np.clip(glow / np.maximum(glow.max(axis=2, keepdims=True), 1e-4), 0.0, 1.0)
    lit_path = out_dir / "cafe_san_pedro_lit.png"
    Image.fromarray(np.clip(np.dstack([tone, alpha]) * 255.0, 0, 255).astype(np.uint8), "RGBA").save(lit_path, compress_level=6)
    return atlas_path, lit_path


# ==============================================================================
# Coordinate conversion, shading, UVs & subdivided masonry walls
# ==============================================================================
def blender_to_nfm(v):
    return np.array([v[0], v[2], -v[1]], dtype=np.float64)


def lit_shade(n: np.ndarray, obj_name: str, pos: np.ndarray) -> float:
    d = max(0.0, float(np.dot(n, SUN_WORLD)))
    s = 0.64 + 0.40 * d + 0.06 * float(n[1])
    if obj_name == "CSP_LimestoneTrim":
        # Subtle recess shadow under the 3 ground arches & canopy eaves
        if n[1] < -0.35:
            s = 0.40 + 0.16 * d
    elif obj_name == "CSP_DarkIron":
        s = max(0.45, min(0.95, 0.48 + 0.46 * d))
    elif obj_name == "CSP_WindowGlass":
        s = max(0.84, s)
    elif obj_name == "CSP_InteriorDark":
        s = 0.42
    elif obj_name == "CSP_SignFrieze":
        s = max(0.86, min(1.04, 0.88 + 0.16 * d))
    elif obj_name == "CSP_RoofTiles":
        s = 0.68 + 0.36 * d
    return float(max(0.28, min(1.08, s)))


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


def _emit_subdivided_quad(corners, tris, p00, p10, p11, p01, nx, nz, entry, obj_name):
    col, row, _, _ = entry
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


def emit_subdivided_exterior_walls(corners, tris):
    """Subdivide large side/rear AND front brick walls so non-wrapping masonry is crisp everywhere!"""
    b2n = blender_to_nfm
    lm = TILE_MAP["CSP_LimestoneTrim"]
    bk = TILE_MAP["CSP_RedBrick"]
    tc = 0
    # Lower limestone sides & rear (Z=0..5.36)
    tc += _emit_subdivided_quad(corners, tris, b2n((-HW, BY, 0.0)), b2n((-HW, FY + 0.56, 0.0)), b2n((-HW, FY + 0.56, Z_UPPER_BOT)), b2n((-HW, BY, Z_UPPER_BOT)), 4, 3, lm, "CSP_LimestoneTrim")
    tc += _emit_subdivided_quad(corners, tris, b2n((HW, FY + 0.56, 0.0)), b2n((HW, BY, 0.0)), b2n((HW, BY, Z_UPPER_BOT)), b2n((HW, FY + 0.56, Z_UPPER_BOT)), 4, 3, lm, "CSP_LimestoneTrim")
    tc += _emit_subdivided_quad(corners, tris, b2n((HW, BY, 0.0)), b2n((-HW, BY, 0.0)), b2n((-HW, BY, Z_UPPER_BOT)), b2n((HW, BY, Z_UPPER_BOT)), 4, 3, lm, "CSP_LimestoneTrim")
    # Upper brick sides & rear (Z=5.36..9.62)
    tc += _emit_subdivided_quad(corners, tris, b2n((-HW, BY, Z_UPPER_BOT)), b2n((-HW, FY, Z_UPPER_BOT)), b2n((-HW, FY, Z_UPPER_TOP)), b2n((-HW, BY, Z_UPPER_TOP)), 4, 3, bk, "CSP_RedBrick")
    tc += _emit_subdivided_quad(corners, tris, b2n((HW, FY, Z_UPPER_BOT)), b2n((HW, BY, Z_UPPER_BOT)), b2n((HW, BY, Z_UPPER_TOP)), b2n((HW, FY, Z_UPPER_TOP)), 4, 3, bk, "CSP_RedBrick")
    tc += _emit_subdivided_quad(corners, tris, b2n((HW, BY, Z_UPPER_BOT)), b2n((-HW, BY, Z_UPPER_BOT)), b2n((-HW, BY, Z_UPPER_TOP)), b2n((HW, BY, Z_UPPER_TOP)), 4, 3, bk, "CSP_RedBrick")
    # Front upper brick wall strips (exact proportional brick UVs — zero stretching on narrow piers!)
    u0, v0, u1, v1 = tile_uv_bounds(bk[0], bk[1])
    su, sv = u1 - u0, v1 - v0
    scale_u, scale_v = bk[2], bk[3]
    front_strips = [
        (-HW, -2.59, Z_UPPER_BOT, Z_UPPER_TOP, 1, 3),
        (-1.53, -0.66, Z_UPPER_BOT, Z_UPPER_TOP, 1, 3),
        (0.66, 1.53, Z_UPPER_BOT, Z_UPPER_TOP, 1, 3),
        (2.59, HW, Z_UPPER_BOT, Z_UPPER_TOP, 1, 3),
        (-2.59, -1.53, Z_UPPER_BOT, 5.88, 1, 1),
        (-2.59, -1.53, 8.05, Z_UPPER_TOP, 1, 1),
        (-0.66, 0.66, Z_UPPER_BOT, 6.26, 1, 1),
        (-0.66, 0.66, 8.15, Z_UPPER_TOP, 1, 1),
        (1.53, 2.59, Z_UPPER_BOT, 5.88, 1, 1),
    ]
    n_front = np.array([0.0, 0.0, 1.0])
    for x0, x1, z0, z1, nx, nz in front_strips:
        for iz in range(nz):
            za = z0 + (z1 - z0) * (iz / nz)
            zb = z0 + (z1 - z0) * ((iz + 1) / nz)
            dv = min(1.0, (zb - za) / scale_v)
            vv0 = v1 - dv * sv
            for ix in range(nx):
                xa = x0 + (x1 - x0) * (ix / nx)
                xb = x0 + (x1 - x0) * ((ix + 1) / nx)
                du = min(1.0, (xb - xa) / scale_u)
                uu1 = u0 + du * su
                a, b, c, d = b2n((xa, FY, za)), b2n((xb, FY, za)), b2n((xb, FY, zb)), b2n((xa, FY, zb))
                sh = lit_shade(n_front, "CSP_RedBrick", 0.25 * (a + b + c + d))
                base = len(corners)
                for p, uv in ((a, (u0, v1)), (b, (uu1, v1)), (c, (uu1, vv0)), (d, (u0, vv0))):
                    corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
                tris.append([base, base + 1, base + 2])
                tris.append([base, base + 2, base + 3])
                tc += 2
    return tc


def add_foundation_skirt(corners, tris, skirt_depth: float = 1.50):
    lm = TILE_MAP["CSP_LimestoneTrim"]
    y0, y1 = -skirt_depth, 0.06
    x0, x1, z0, z1 = -HW - 0.04, HW + 0.04, -BY - 0.04, -FY + 0.04
    for pts, n in (
        ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], np.array([0.0, 0.0, 1.0])),
        ([(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)], np.array([0.0, 0.0, -1.0])),
        ([(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)], np.array([1.0, 0.0, 0.0])),
        ([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], np.array([-1.0, 0.0, 0.0])),
    ):
        arr = np.array(pts, dtype=np.float64)
        uvs = tangent_uv_in_tile(arr, n, lm)
        sh = lit_shade(n, "CSP_LimestoneTrim", arr.mean(axis=0)) * 0.78
        base = len(corners)
        for p, uv in zip(arr, uvs):
            corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
        tris.append([base, base + 1, base + 2])
        tris.append([base, base + 2, base + 3])


def add_arcade_lantern_glows(lit_corners, lit_tris):
    """3 crossed soft golden lantern bloom halos suspended inside the 3 arcade arch crowns."""
    s = 0.44
    cy, cz = 3.22, 3.42  # NFM2 Y=3.22m, Z=-(-3.42)=+3.42m
    for cx in (-2.27, 0.00, 2.27):
        for ang_deg in (0.0, 60.0, 120.0):
            ar = math.radians(ang_deg)
            tx, tz = math.cos(ar), math.sin(ar)
            p0 = (cx - tx * s, cy - s, cz - tz * s)
            p1 = (cx + tx * s, cy - s, cz + tz * s)
            p2 = (cx + tx * s, cy + s, cz + tz * s)
            p3 = (cx - tx * s, cy + s, cz - tz * s)
            b = len(lit_corners)
            for p, uv in ((p0, (0.52, 0.96)), (p1, (0.98, 0.96)), (p2, (0.98, 0.04)), (p3, (0.52, 0.04))):
                lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], 0.95])
            lit_tris.append([b, b + 1, b + 2])
            lit_tris.append([b, b + 2, b + 3])


# ==============================================================================
# Binary .nfm Verification Renders (Day Sky-Backdrop + True Additive Night Glow)
# ==============================================================================
def _look_at(obj, target):
    from mathutils import Vector
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def _load_nfm_object(name: str, nfm_path: Path, png_path: Path, shade_scale: float = 1.0):
    import bpy
    raw = nfm_path.read_bytes()
    _, n_v, n_t, _ = struct.unpack_from("<4I", raw, 4)
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=128).reshape(-1, 6)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=128 + n_v * 24).reshape(-1, 3)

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

    day_obj = _load_nfm_object("CSP_NFM2_Day", nfm_path, png_path, shade_scale=1.0)

    def set_cam(name, loc, target, lens):
        cd = bpy.data.cameras.new(name)
        cd.lens = lens
        cd.clip_start = 0.2
        cd.clip_end = 200.0
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        _look_at(co, target)
        scene.collection.objects.link(co)
        scene.camera = co

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, loc, target, lens, fn, rx, ry in (
        ("Cam_Front",  (0.0, -23.0, 5.6),   (0.0, -1.5, 5.7),  48.0, "csp_nfm_front.png",  620, 960),
        ("Cam_34",     (12.0, -21.0, 5.8),  (0.0, 0.0, 5.4),   44.0, "csp_nfm_34.png",     680, 920),
        ("Cam_Rear34", (-13.0, 20.0, 6.2),  (0.0, 0.0, 5.2),   42.0, "csp_nfm_rear34.png", 640, 860),
        ("Cam_Arcade", (0.4, -12.6, 2.7),   (0.0, -3.5, 2.6),  44.0, "csp_nfm_arcade.png", 920, 620),
        ("Cam_Upper",  (0.4, -13.8, 8.2),   (0.0, -3.5, 8.1),  42.0, "csp_nfm_upper.png",  920, 620),
    ):
        set_cam(name, loc, target, lens)
        scene.render.resolution_x = rx
        scene.render.resolution_y = ry
        scene.render.filepath = str(out_dir / fn)
        bpy.ops.render.render(write_still=True)

    # Night render passes: darkened base + additive windows & 3 lantern bloom halos
    bpy.data.objects.remove(day_obj, do_unlink=True)
    night_base = _load_nfm_object("CSP_NFM2_NightBase", nfm_path, png_path, shade_scale=0.26)
    world = bpy.data.worlds.new("NightWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.004, 0.008, 0.018, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"

    rx, ry = 620, 960
    set_cam("Cam_Night", (2.6, -22.5, 5.6), (0.0, -1.5, 5.7), 48.0)
    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.filepath = str(out_dir / "csp_nfm_night_base.png")
    bpy.ops.render.render(write_still=True)

    # Parse lit binary into window glass quads (u<0.5) vs lantern halo quads (u>=0.5)
    raw_l = lit_nfm.read_bytes()
    _, l_nv, l_nt, _ = struct.unpack_from("<4I", raw_l, 4)
    l_verts = np.frombuffer(raw_l, dtype="<f4", count=l_nv * 6, offset=128).reshape(-1, 6)
    l_tris = np.frombuffer(raw_l, dtype="<u4", count=l_nt * 3, offset=128 + l_nv * 24).reshape(-1, 3)

    win_mask = l_verts[l_tris[:, 0], 3] < 0.5
    win_tris = l_tris[win_mask]
    halo_tris = l_tris[~win_mask]
    halo_groups = [halo_tris[i:i + 2] for i in range(0, len(halo_tris), 2)]

    def build_lit_part(pname, tris_arr, shade_scale=1.0):
        v_bl = np.column_stack([l_verts[:, 0], -l_verts[:, 2], l_verts[:, 1]]).astype(np.float32)
        uv_bl = np.column_stack([l_verts[:, 3], 1.0 - l_verts[:, 4]]).astype(np.float32)
        sh = l_verts[:, 5].astype(np.float32) * shade_scale
        m = bpy.data.meshes.new(pname + "_M")
        m.vertices.add(len(v_bl))
        m.vertices.foreach_set("co", v_bl.ravel())
        m.loops.add(len(tris_arr) * 3)
        m.loops.foreach_set("vertex_index", tris_arr.ravel())
        m.polygons.add(len(tris_arr))
        m.polygons.foreach_set("loop_start", np.arange(len(tris_arr), dtype=np.int32) * 3)
        m.polygons.foreach_set("loop_total", np.full(len(tris_arr), 3, dtype=np.int32))
        uv_l = m.uv_layers.new(name="UVMap")
        uv_l.data.foreach_set("uv", uv_bl[tris_arr.ravel()].ravel())
        ca = m.color_attributes.new(name="NFMShade", type="FLOAT_COLOR", domain="CORNER")
        sc = np.clip(sh[tris_arr.ravel()], 0.0, 1.5)
        ca.data.foreach_set("color", np.column_stack([sc, sc, sc, np.ones_like(sc)]).astype(np.float32).ravel())
        m.update(calc_edges=True)
        mat = bpy.data.materials.new(pname + "_Mat")
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(lit_png), check_existing=True)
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
        m.materials.append(mat)
        obj = bpy.data.objects.new(pname, m)
        scene.collection.objects.link(obj)
        return obj

    nb_nt = night_base.data.materials[0].node_tree
    nb_nt.nodes.clear()
    nb_out = nb_nt.nodes.new("ShaderNodeOutputMaterial")
    nb_em = nb_nt.nodes.new("ShaderNodeEmission")
    nb_em.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    nb_em.inputs["Strength"].default_value = 0.0
    nb_nt.links.new(nb_em.outputs["Emission"], nb_out.inputs["Surface"])
    bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)

    tmp_p = out_dir / "_csp_tmp_lit.png"
    acc = np.zeros((ry, rx, 3), dtype=np.float32)

    def read_tmp():
        im = bpy.data.images.load(str(tmp_p), check_existing=False)
        px = np.array(im.pixels[:], dtype=np.float32).reshape(ry, rx, 4)[::-1, :, :3]
        bpy.data.images.remove(im)
        return px

    o = build_lit_part("CSP_WinPass", win_tris, shade_scale=1.05)
    scene.render.filepath = str(tmp_p)
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(o, do_unlink=True)
    acc += read_tmp()

    night_base.hide_render = True
    for gi, hg in enumerate(halo_groups):
        o = build_lit_part(f"CSP_Halo_{gi}", hg, shade_scale=0.35)
        scene.render.filepath = str(tmp_p)
        bpy.ops.render.render(write_still=True)
        bpy.data.objects.remove(o, do_unlink=True)
        acc += read_tmp()

    base_im = bpy.data.images.load(str(out_dir / "csp_nfm_night_base.png"), check_existing=False)
    base_px = np.array(base_im.pixels[:], dtype=np.float32).reshape(ry, rx, 4)[::-1, :, :3]
    bpy.data.images.remove(base_im)
    summed = np.clip(base_px + acc, 0.0, 1.0)[::-1, :, :]
    rgba = np.concatenate([summed, np.ones((ry, rx, 1), dtype=np.float32)], axis=2)
    out_im = bpy.data.images.new("_csp_out", width=rx, height=ry, alpha=False)
    out_im.pixels.foreach_set(rgba.ravel())
    out_im.filepath_raw = str(out_dir / "csp_nfm_night_final.png")
    out_im.file_format = "PNG"
    out_im.save()
    bpy.data.images.remove(out_im)
    if tmp_p.exists():
        tmp_p.unlink()
    print(f"[CAFE_SAN_PEDRO_NFM] rendered 6 binary NFM2 verification views to {out_dir}", flush=True)


# ==============================================================================
# Export from Blender
# ==============================================================================
def export_from_blender(out_dir: Path = OUT_DIR) -> dict:
    import bpy
    import bmesh

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas_path = out_dir / "cafe_san_pedro.png"
    lit_path = out_dir / "cafe_san_pedro_lit.png"
    if not atlas_path.exists() or not lit_path.exists():
        raise RuntimeError("Textures missing; run --textures-only with system python3 first")

    corners, tris = [], []
    lit_corners, lit_tris = [], []
    obj_stats = {}

    obj_stats["EXT_SubdivWalls"] = emit_subdivided_exterior_walls(corners, tris)

    depsgraph = bpy.context.evaluated_depsgraph_get()
    all_objs = list(TILE_MAP.keys()) + ["CSP_SignFrieze"]
    for obj_name in all_objs:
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

            # Skip unsubdivided side/rear wall faces replaced by emit_subdivided_exterior_walls
            if obj_name == "CSP_LimestoneTrim" and float(pts_nfm[:, 1].max() - pts_nfm[:, 1].min()) > 4.8:
                if abs(float(pts_nfm[:, 0].mean())) > 3.55 or float(pts_nfm[:, 2].mean()) < -3.65:
                    continue
            if obj_name == "CSP_RedBrick":
                # Skip unsubdivided side/rear walls & front flat rectangular wall strips replaced above
                if float(pts_nfm[:, 1].max() - pts_nfm[:, 1].min()) > 3.8 and (
                    abs(float(pts_nfm[:, 0].mean())) > 3.55 or float(pts_nfm[:, 2].mean()) < -3.65
                ):
                    continue
                if n[2] > 0.90 and float(pts_nfm[:, 2].mean()) > 3.68 and float(pts_nfm[:, 1].max()) <= 9.63:
                    xm = float(pts_nfm[:, 0].mean())
                    if not (1.52 <= xm <= 2.60 and float(pts_nfm[:, 1].min()) >= 7.50):
                        continue

            if obj_name == "CSP_SignFrieze":
                # Map strictly across full-width Row 2 (y=1024..1536 -> v=0.50..0.75)
                fu = np.clip((pts_nfm[:, 0] + HW - 0.02) / (2.0 * (HW - 0.02)), 0.0, 1.0)
                fv = np.clip((pts_nfm[:, 1] - 4.13) / (4.61 - 4.13), 0.0, 1.0)
                uvs = np.column_stack([0.01 + fu * 0.98, 0.74 - fv * 0.23])
            elif obj_name in ("CSP_GableCrest", "CSP_PilasterRelief", "CSP_SpandrelDiamond"):
                # Exact full-tile fit for each dedicated plaque/relief
                col, row, _, _ = TILE_MAP[obj_name]
                u0, v0, u1, v1 = tile_uv_bounds(col, row, pad_px=16)
                if obj_name == "CSP_GableCrest":
                    fu = np.clip((pts_nfm[:, 0] + 0.44) / 0.88, 0.0, 1.0)
                    fv = np.clip((pts_nfm[:, 1] - 9.34) / 0.88, 0.0, 1.0)
                elif obj_name == "CSP_PilasterRelief":
                    px_min = float(pts_nfm[:, 0].min())
                    fu = np.clip((pts_nfm[:, 0] - px_min) / 0.26, 0.0, 1.0)
                    fv = np.clip((pts_nfm[:, 1] - 0.44) / (2.42 - 0.44), 0.0, 1.0)
                else:
                    px_c = float(pts_nfm[:, 0].mean())
                    nearest = min((-3.38, -1.14, 1.14, 3.38), key=lambda v: abs(v - px_c))
                    fu = np.clip((pts_nfm[:, 0] - (nearest - 0.18)) / 0.36, 0.0, 1.0)
                    fv = np.clip((pts_nfm[:, 1] - (3.68 - 0.18)) / 0.36, 0.0, 1.0)
                uvs = np.column_stack([u0 + fu * (u1 - u0), v1 - fv * (v1 - v0)])
            else:
                uvs = tangent_uv_in_tile(pts_nfm, n, TILE_MAP[obj_name])

            sh = lit_shade(n, obj_name, pts_nfm.mean(axis=0))
            b = len(corners)
            for p, uv in zip(pts_nfm, uvs):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([b, b + 1, b + 2])
            tc += 1

            # Collect all front-facing window glass for warm golden night glow
            if obj_name == "CSP_WindowGlass" and ln > 0.004:
                n_out = n if n[2] >= 0.0 else -n
                pts_off = pts_nfm + n_out * 0.015
                lb = len(lit_corners)
                g_sh = 0.96 if float(pts_nfm[:, 1].mean()) < 4.5 else 0.88
                for p, uv in zip(pts_off, ((0.12, 0.78), (0.38, 0.78), (0.25, 0.22))):
                    lit_corners.append([p[0], p[1], p[2], uv[0], uv[1], g_sh])
                lit_tris.append([lb, lb + 1, lb + 2])

        obj_stats[obj_name] = tc
        bm.free()
        eval_obj.to_mesh_clear()

    add_foundation_skirt(corners, tris, skirt_depth=1.50)
    add_arcade_lantern_glows(lit_corners, lit_tris)

    nfm_path = out_dir / "cafe_san_pedro.nfm"
    write_model(nfm_path, corners, tris, ("cafe_san_pedro.png",), land=False)

    lit_nfm = out_dir / "cafe_san_pedro_lit.nfm"
    write_model(lit_nfm, lit_corners, lit_tris, ("cafe_san_pedro_lit.png",), land=2)

    ys = [c[1] for c in corners]
    res = {
        "nfm": str(nfm_path),
        "bytes": nfm_path.stat().st_size,
        "corners": len(corners),
        "triangles": len(tris),
        "y_min": round(min(ys), 3),
        "y_max": round(max(ys), 3),
        "lit_nfm": str(lit_nfm),
        "lit_bytes": lit_nfm.stat().st_size,
        "lit_triangles": len(lit_tris),
        "objects": obj_stats,
    }
    print(f"[CAFE_SAN_PEDRO_NFM] export complete: {res}", flush=True)
    render_nfm_verification(nfm_path, atlas_path, lit_nfm, lit_path, SCRATCH_DIR)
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
