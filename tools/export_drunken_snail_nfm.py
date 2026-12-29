"""Export 'The Drunken Snail' pub/bistro townhouse to NFS III Recompiled NFM2 (day + night glow).

Shares the EXACT pixel-identical brick (0,0) & porous limestone (1,0) tiles from
assets/objects/cafe_san_pedro/cafe_san_pedro.png so both buildings match seamlessly side-by-side!

Generates (NOT inserted into any track props.txt):
  assets/objects/drunken_snail/drunken_snail.png      (2048x2048 RGBA, alpha=250)
  assets/objects/drunken_snail/drunken_snail_lit.png  (256x256 RGBA additive windows + sconce halos)
  assets/objects/drunken_snail/drunken_snail.nfm      (NFM2 land=0 solid, 10.40 m tall, Y-up)
  assets/objects/drunken_snail/drunken_snail_lit.nfm  (NFM2 land=2 night windows + 2 pier sconces)

Usage:
  python3 tools/export_drunken_snail_nfm.py --textures-only
  /snap/blender/7928/blender --background /home/leo/.gemini/antigravity/scratch/drunken_snail_3d/drunken_snail.blend \\
    --python tools/export_drunken_snail_nfm.py -- --export
  python3 /home/leo/.agents/skills/nfs3-nfm2-asset/scripts/validate_nfm2.py assets/objects/drunken_snail
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "drunken_snail"
SHARED_CSP_PNG = REPO_ROOT / "assets" / "objects" / "cafe_san_pedro" / "cafe_san_pedro.png"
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

TILE_MAP = {
    "DS_RedBrick":       (0, 0, 1.85, 1.45),  # SHARED pixel-identical from cafe_san_pedro.png
    "DS_LimestoneTrim":  (1, 0, 2.20, 2.20),  # SHARED pixel-identical from cafe_san_pedro.png
    "DS_GreenWood":      (2, 0, 1.40, 1.40),
    "DS_GreenAwning":    (3, 0, 1.60, 1.60),
    "DS_GreenShutters":  (0, 1, 0.44, 2.14),
    "DS_WindowGlass":    (1, 1, 1.50, 1.80),
    "DS_Brass":          (2, 1, 0.85, 0.55),
    "DS_PubInterior":    (3, 1, 2.00, 2.00),
    "DS_DarkIron":       (0, 3, 1.00, 1.00),
    "DS_CreamSash":      (1, 3, 1.00, 1.00),
    "DS_CarvedKeystone": (2, 3, 0.34, 0.48),
}

HW, HD = 3.88, 3.70
FY, BY = -HD, HD
Z_BELT_TOP, Z_CORN_BOT = 4.86, 8.64
Z_CORN_TOP, Z_PAR_TOP = 9.64, 10.22


def tile_uv_bounds(col: int, row: int, pad_px: int = PAD_PX):
    u0 = (col * TILE + pad_px) / ATLAS_SIZE
    u1 = ((col + 1) * TILE - pad_px) / ATLAS_SIZE
    v0 = (row * TILE + pad_px) / ATLAS_SIZE
    v1 = ((row + 1) * TILE - pad_px) / ATLAS_SIZE
    return u0, v0, u1, v1


# ==============================================================================
# Procedural Atlas Generator (shares brick & limestone from Café San Pedro!)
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


def _make_green_wood_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (4, 14, 36), (0.5, 0.3, 0.2), seed=701)
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    grain = 0.5 + 0.5 * np.sin((xx * 18.0 + n * 3.5) * math.pi)
    r = 26.0 + 10.0 * grain + (n - 0.5) * 12.0
    g = 62.0 + 16.0 * grain + (n - 0.5) * 16.0
    b = 46.0 + 12.0 * grain + (n - 0.5) * 12.0
    return np.dstack([np.clip(r, 18, 52), np.clip(g, 42, 92), np.clip(b, 32, 70)]).astype(np.uint8)


def _make_green_awning_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (6, 20, 64), (0.5, 0.3, 0.2), seed=704)
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    weave = 0.5 * np.sin(xx * s * 0.55) + 0.5 * np.sin(yy * s * 0.55)
    r = 26.0 + (n - 0.5) * 14.0 + weave * 3.5
    g = 68.0 + (n - 0.5) * 20.0 + weave * 5.0
    b = 52.0 + (n - 0.5) * 16.0 + weave * 4.0
    return np.dstack([np.clip(r, 18, 50), np.clip(g, 48, 96), np.clip(b, 36, 76)]).astype(np.uint8)


def _make_green_shutters_tile(s: int) -> np.ndarray:
    wood = _make_green_wood_tile(s).astype(np.float32)
    yy = np.linspace(0, 1, s)[:, None]
    slats = (yy * 30.0) % 1.0
    shade = np.where(slats < 0.28, 0.42, 0.78 + 0.32 * (1.0 - slats))
    out = wood * shade[:, :, None]
    xx = np.linspace(0, 1, s)[None, :]
    frame = (xx < 0.14) | (xx > 0.86) | (yy < 0.05) | (yy > 0.95) | ((yy > 0.47) & (yy < 0.53))
    out = np.where(frame[:, :, None], wood * 1.08, out)
    return np.clip(out, 12, 108).astype(np.uint8)


def _make_glass_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (3, 7, 15), (0.5, 0.3, 0.2), seed=710)
    yy, xx = np.meshgrid(np.linspace(0, 1, s), np.linspace(0, 1, s), indexing="ij")
    warm = np.exp(-(((xx - 0.5) / 0.42) ** 2 + ((yy - 0.62) / 0.36) ** 2))
    sky = (1.0 - yy) * 0.46 + 0.22 * np.exp(-(((xx + yy) - 0.72) / 0.14) ** 2)
    # Faint soft cream side curtain drape hint on outer edges
    drape = np.clip((0.16 - np.minimum(xx, 1.0 - xx)) / 0.16, 0.0, 1.0) * 0.45
    r = 42.0 + 38.0 * sky + 48.0 * warm + 135.0 * drape + (n - 0.5) * 10.0
    g = 46.0 + 42.0 * sky + 36.0 * warm + 125.0 * drape + (n - 0.5) * 10.0
    b = 50.0 + 50.0 * sky + 12.0 * warm + 100.0 * drape + (n - 0.5) * 10.0
    return np.dstack([np.clip(r, 24, 198), np.clip(g, 26, 188), np.clip(b, 28, 168)]).astype(np.uint8)


def _make_brass_panel_tile(s: int) -> np.ndarray:
    """Antique brushed brass wainscot panel with crisp recessed rectangular molding border."""
    from PIL import Image, ImageDraw
    n = _fbm(s, s, (6, 20, 48), (0.5, 0.3, 0.2), seed=714)
    yy, xx = np.meshgrid(np.linspace(0, 1, s, endpoint=False), np.linspace(0, 1, s, endpoint=False), indexing="ij")
    sheen = np.exp(-((xx - 0.40) / 0.28) ** 2)
    arr = np.dstack([
        np.clip(164 + 46 * sheen + (n - 0.5) * 20, 120, 224),
        np.clip(130 + 38 * sheen + (n - 0.5) * 18, 92, 186),
        np.clip(62 + 22 * sheen + (n - 0.5) * 12, 42, 104),
    ]).astype(np.uint8)
    im = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(im)
    d.rectangle((26, 26, s - 26, s - 26), outline=(74, 54, 24), width=16)
    d.rectangle((56, 56, s - 56, s - 56), outline=(228, 192, 104), width=10)
    return np.asarray(im, dtype=np.uint8)


def _make_pub_interior_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (4, 12, 24), (0.5, 0.3, 0.2), seed=718)
    yy, xx = np.meshgrid(np.linspace(0, 1, s), np.linspace(0, 1, s), indexing="ij")
    glow = np.exp(-(((xx - 0.5) / 0.45) ** 2 + ((yy - 0.35) / 0.38) ** 2))
    r = 38.0 + 46.0 * glow + (n - 0.5) * 14.0
    g = 28.0 + 34.0 * glow + (n - 0.5) * 10.0
    b = 18.0 + 18.0 * glow + (n - 0.5) * 8.0
    return np.dstack([np.clip(r, 16, 112), np.clip(g, 12, 82), np.clip(b, 9, 54)]).astype(np.uint8)


def _make_dark_iron_tile(s: int) -> np.ndarray:
    n_mac = _fbm(s, s, (6, 16, 32), (0.5, 0.3, 0.2), seed=720)
    n_fine = _fbm(s, s, (48, 96, 192), (0.45, 0.35, 0.20), seed=721)
    v = 24.0 + (n_mac - 0.5) * 16.0 + (n_fine - 0.5) * 10.0
    return np.dstack([np.clip(v - 1, 12, 44), np.clip(v + 0.5, 13, 46), np.clip(v + 3, 15, 52)]).astype(np.uint8)


def _make_cream_sash_tile(s: int) -> np.ndarray:
    n = _fbm(s, s, (6, 18, 48), (0.5, 0.3, 0.2), seed=724)
    v = 232.0 + (n - 0.5) * 14.0
    return np.dstack([np.clip(v + 2, 214, 246), np.clip(v - 2, 210, 242), np.clip(v - 12, 198, 232)]).astype(np.uint8)


def _make_carved_keystone_tile(s: int, limestone_sq: np.ndarray) -> np.ndarray:
    from PIL import Image, ImageDraw
    im = Image.fromarray(limestone_sq.copy(), "RGB")
    d = ImageDraw.Draw(im)
    dk, hi = (104, 94, 78), (242, 234, 218)
    d.rectangle((28, 20, s - 28, s - 20), outline=dk, width=16)
    for x in (136, 256, 376):
        d.line((x, 76, x, s - 76), fill=dk, width=18)
        d.line((x + 14, 76, x + 14, s - 76), fill=hi, width=8)
    d.ellipse((s // 2 - 58, s // 2 - 68, s // 2 + 58, s // 2 + 68), outline=dk, width=12)
    return np.asarray(im, dtype=np.uint8)


def _make_awning_valance_banner(w: int = 2048, h: int = 512) -> np.ndarray:
    """Full-width 2048x512 forest-green valance banner: 'THE DRUNKEN SNAIL' + gold scrolls.
    Pre-compensated horizontally by 4.20x for the 17.89:1 physical valance quad vs 4.26:1 atlas slice!
    """
    from PIL import Image, ImageDraw, ImageFont

    bg_sq = _make_green_awning_tile(512)
    bg = np.tile(bg_sq, (1, 4, 1))[:, :w, :]
    im = Image.fromarray(bg, "RGB").convert("RGBA")

    # Gold scalloped piping along very bottom edge
    d_bg = ImageDraw.Draw(im)
    d_bg.rectangle((0, 0, w, 24), fill=(18, 48, 36, 255))
    d_bg.rectangle((0, h - 38, w, h), fill=(198, 174, 112, 255))

    font_candidates = [
        "/usr/share/fonts/truetype/ebgaramond/EBGaramond12-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    ]
    font_path = font_candidates[-1]
    for fp in font_candidates:
        if Path(fp).exists():
            font_path = fp
            break

    aspect_comp = 4.20
    virt_w = int(round(w * aspect_comp))
    txt_layer = Image.new("RGBA", (virt_w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(txt_layer)

    gold = (232, 212, 152, 255)
    gold_sh = (16, 36, 26, 180)
    text = "THE DRUNKEN SNAIL"
    font = ImageFont.truetype(font_path, 330)
    bbox = td.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (virt_w - tw) // 2 - bbox[0]
    ty = (h - th) // 2 - bbox[1] - 10
    td.text((tx + 8, ty + 6), text, font=font, fill=gold_sh)
    td.text((tx, ty), text, font=font, fill=gold)

    # Symmetrical delicate Victorian scroll flourishes flanking left & right
    yc = h // 2 - 12
    for sgn, x_anchor in ((-1, tx - 120), (1, tx + tw + 120)):
        pts = [
            (x_anchor, yc),
            (x_anchor + sgn * 180, yc - 55),
            (x_anchor + sgn * 360, yc + 48),
            (x_anchor + sgn * 520, yc - 18),
        ]
        td.line(pts, fill=gold, width=22, joint="curve")
        td.ellipse((x_anchor + sgn * 520 - 26, yc - 44, x_anchor + sgn * 520 + 26, yc + 8), outline=gold, width=14)
        td.line([(x_anchor + sgn * 40, yc + 42), (x_anchor + sgn * 240, yc - 10)], fill=gold, width=14)

    txt_fit = txt_layer.resize((w, h), Image.Resampling.LANCZOS)
    out = Image.alpha_composite(im, txt_fit).convert("RGB")
    return np.asarray(out, dtype=np.uint8)


def generate_textures(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    atlas[:, :, :3] = 120
    atlas[:, :, 3] = 250

    # SHARE exact pixel-identical brick (0,0) & porous limestone (1,0) from Café San Pedro!
    if SHARED_CSP_PNG.exists():
        csp = np.asarray(Image.open(SHARED_CSP_PNG).convert("RGBA"))
        brick_sq = csp[0:512, 0:512, :3].copy()
        limestone_sq = csp[0:512, 512:1024, :3].copy()
        print(f"Shared pixel-identical brick & limestone tiles from {SHARED_CSP_PNG}")
    else:
        raise RuntimeError(f"Missing shared atlas: {SHARED_CSP_PNG}")

    makers = {
        "DS_RedBrick":       lambda s: brick_sq,
        "DS_LimestoneTrim":  lambda s: limestone_sq,
        "DS_GreenWood":      _make_green_wood_tile,
        "DS_GreenAwning":    _make_green_awning_tile,
        "DS_GreenShutters":  _make_green_shutters_tile,
        "DS_WindowGlass":    _make_glass_tile,
        "DS_Brass":          _make_brass_panel_tile,
        "DS_PubInterior":    _make_pub_interior_tile,
        "DS_DarkIron":       _make_dark_iron_tile,
        "DS_CreamSash":      _make_cream_sash_tile,
        "DS_CarvedKeystone": lambda s: _make_carved_keystone_tile(s, limestone_sq),
    }
    for name, (col, row, _, _) in TILE_MAP.items():
        y0, y1 = row * TILE, (row + 1) * TILE
        x0, x1 = col * TILE, (col + 1) * TILE
        atlas[y0:y1, x0:x1, :3] = makers[name](TILE)
        atlas[y0:y1, x0:x1, 3] = 250

    # Row 2 (y=1024..1536): full-width 2048x512 valance banner for 'THE DRUNKEN SNAIL'
    atlas[1024:1536, 0:2048, :3] = _make_awning_valance_banner(2048, 512)
    atlas[1024:1536, 0:2048, 3] = 250

    atlas_path = out_dir / "drunken_snail.png"
    Image.fromarray(atlas, "RGBA").save(atlas_path, compress_level=6)

    # 256x256 additive night glow: left = warm pub/apartment windows, right = pier sconce bloom
    S = 256
    glow = np.zeros((S, S, 3), dtype=np.float32)
    yy, xx = np.meshgrid(np.linspace(0, 1, S), np.linspace(0, 1, S), indexing="ij")
    n = _fbm(S, S, (3, 7, 15), (0.5, 0.3, 0.2), seed=750)

    in_l = (xx > 0.02) & (xx < 0.48) & (yy > 0.04) & (yy < 0.96)
    ex = np.clip(1.0 - (np.abs(xx - 0.25) - 0.16) / 0.08, 0.0, 1.0)
    ey = np.clip(1.0 - (np.abs(yy - 0.50) - 0.36) / 0.10, 0.0, 1.0)
    wm = np.where(in_l, np.clip((0.92 + 0.12 * (n - 0.5)) * ex * ey, 0.0, 1.0), 0.0)
    glow[:, :, 0] += wm * 1.00
    glow[:, :, 1] += wm * 0.78
    glow[:, :, 2] += wm * 0.40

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
    lit_path = out_dir / "drunken_snail_lit.png"
    Image.fromarray(np.clip(np.dstack([tone, alpha]) * 255.0, 0, 255).astype(np.uint8), "RGBA").save(lit_path, compress_level=6)
    return atlas_path, lit_path


# ==============================================================================
# Coordinate conversion, shading, UVs & proportional brick wall subdivision
# ==============================================================================
def blender_to_nfm(v):
    return np.array([v[0], v[2], -v[1]], dtype=np.float64)


def lit_shade(n: np.ndarray, obj_name: str, pos: np.ndarray) -> float:
    d = max(0.0, float(np.dot(n, SUN_WORLD)))
    s = 0.64 + 0.40 * d + 0.06 * float(n[1])
    if obj_name == "DS_LimestoneTrim" and n[1] < -0.35:
        s = 0.40 + 0.16 * d
    elif obj_name == "DS_DarkIron":
        s = max(0.45, min(0.95, 0.48 + 0.46 * d))
    elif obj_name == "DS_GreenAwning" and n[1] < -0.25:
        s = 0.38 + 0.16 * d
    elif obj_name == "DS_AwningValance":
        s = max(0.86, min(1.04, 0.88 + 0.16 * d))
    elif obj_name == "DS_WindowGlass":
        s = max(0.84, s)
    elif obj_name == "DS_PubInterior":
        s = 0.40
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


def emit_proportional_brick_quads(corners, tris):
    """Subdivide all side, rear, ground-pier, upper-front & parapet brick walls identically to Café San Pedro."""
    b2n = blender_to_nfm
    bk = TILE_MAP["DS_RedBrick"]
    u0, v0, u1, v1 = tile_uv_bounds(bk[0], bk[1])
    su, sv = u1 - u0, v1 - v0
    scale_u, scale_v = bk[2], bk[3]
    tc = 0

    def emit_wall(p_bl, p_br, p_tr, p_tl, n_out, nx, nz):
        nonlocal tc
        p_bl, p_br, p_tr, p_tl = [np.asarray(p, dtype=np.float64) for p in (p_bl, p_br, p_tr, p_tl)]
        for iz in range(nz):
            t0, t1 = iz / nz, (iz + 1) / nz
            a0 = p_bl * (1 - t0) + p_tl * t0
            b0 = p_br * (1 - t0) + p_tr * t0
            a1 = p_bl * (1 - t1) + p_tl * t1
            b1 = p_br * (1 - t1) + p_tr * t1
            bh = float(np.linalg.norm(a1 - a0))
            dv = min(1.0, bh / scale_v)
            vv0 = v1 - dv * sv
            for ix in range(nx):
                s0, s1 = ix / nx, (ix + 1) / nx
                q0 = a0 * (1 - s0) + b0 * s0
                q1 = a0 * (1 - s1) + b0 * s1
                q2 = a1 * (1 - s1) + b1 * s1
                q3 = a1 * (1 - s0) + b1 * s0
                bw = float(np.linalg.norm(q1 - q0))
                du = min(1.0, bw / scale_u)
                uu1 = u0 + du * su
                sh = lit_shade(n_out, "DS_RedBrick", 0.25 * (q0 + q1 + q2 + q3))
                base = len(corners)
                for p, uv in ((q0, (u0, v1)), (q1, (uu1, v1)), (q2, (uu1, vv0)), (q3, (u0, vv0))):
                    corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
                tris.append([base, base + 1, base + 2])
                tris.append([base, base + 2, base + 3])
                tc += 2

    # Full side & rear walls (Z = 0..10.22 m)
    emit_wall(b2n((-HW, BY, 0.0)), b2n((-HW, FY, 0.0)), b2n((-HW, FY, Z_PAR_TOP)), b2n((-HW, BY, Z_PAR_TOP)), np.array([-1.0, 0.0, 0.0]), 4, 7)
    emit_wall(b2n((HW, FY, 0.0)), b2n((HW, BY, 0.0)), b2n((HW, BY, Z_PAR_TOP)), b2n((HW, FY, Z_PAR_TOP)), np.array([1.0, 0.0, 0.0]), 4, 7)
    emit_wall(b2n((HW, BY, 0.0)), b2n((-HW, BY, 0.0)), b2n((-HW, BY, Z_PAR_TOP)), b2n((HW, BY, Z_PAR_TOP)), np.array([0.0, 0.0, -1.0]), 4, 7)

    # Front brick strips (ground piers + upper wall around 3 windows + parapet)
    n_f = np.array([0.0, 0.0, 1.0])
    front_strips = [
        (-HW, -3.14, 0.72, 4.00, 1, 2),
        (3.14, HW, 0.72, 4.00, 1, 2),
        (-HW, -2.67, Z_BELT_TOP, Z_CORN_BOT, 1, 3),
        (-1.61, -0.53, Z_BELT_TOP, Z_CORN_BOT, 1, 3),
        (0.53, 1.61, Z_BELT_TOP, Z_CORN_BOT, 1, 3),
        (2.67, HW, Z_BELT_TOP, Z_CORN_BOT, 1, 3),
        (-2.67, -1.61, Z_BELT_TOP, 5.42, 1, 1),
        (-2.67, -1.61, 7.56, Z_CORN_BOT, 1, 1),
        (-0.53, 0.53, Z_BELT_TOP, 5.42, 1, 1),
        (-0.53, 0.53, 7.56, Z_CORN_BOT, 1, 1),
        (1.61, 2.67, Z_BELT_TOP, 5.42, 1, 1),
        (1.61, 2.67, 7.56, Z_CORN_BOT, 1, 1),
        (-HW, HW, Z_CORN_TOP, Z_PAR_TOP, 4, 1),
    ]
    for x0, x1, z0, z1, nx, nz in front_strips:
        emit_wall(b2n((x0, FY, z0)), b2n((x1, FY, z0)), b2n((x1, FY, z1)), b2n((x0, FY, z1)), n_f, nx, nz)
    return tc


def add_foundation_skirt(corners, tris, skirt_depth: float = 1.50):
    lm = TILE_MAP["DS_LimestoneTrim"]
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
        sh = lit_shade(n, "DS_LimestoneTrim", arr.mean(axis=0)) * 0.78
        base = len(corners)
        for p, uv in zip(arr, uvs):
            corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
        tris.append([base, base + 1, base + 2])
        tris.append([base, base + 2, base + 3])


def add_pier_sconce_glows(lit_corners, lit_tris):
    s = 0.42
    cy, cz = 2.38, 3.86  # NFM2: front brick pier sconces at X=+-3.51, Y=2.38, Z=-(-3.86)
    for cx in (-3.51, 3.51):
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

    day_obj = _load_nfm_object("DS_NFM2_Day", nfm_path, png_path, shade_scale=1.0)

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
        ("Cam_Front",  (0.0, -21.5, 4.9),   (0.0, -1.5, 4.9), 48.0, "ds_nfm_front.png",  640, 920),
        ("Cam_34",     (12.2, -20.0, 5.2),  (0.0, 0.0, 4.8),  44.0, "ds_nfm_34.png",     680, 920),
        ("Cam_Rear34", (-13.0, 20.0, 5.8),  (0.0, 0.0, 4.6),  42.0, "ds_nfm_rear34.png", 640, 860),
        ("Cam_Store",  (0.2, -12.6, 2.2),   (0.0, -3.5, 2.1), 44.0, "ds_nfm_store.png",  920, 620),
        ("Cam_Upper",  (0.3, -13.6, 7.2),   (0.0, -3.5, 7.1), 42.0, "ds_nfm_upper.png",  920, 620),
    ):
        set_cam(name, loc, target, lens)
        scene.render.resolution_x = rx
        scene.render.resolution_y = ry
        scene.render.filepath = str(out_dir / fn)
        bpy.ops.render.render(write_still=True)

    # Night render passes: darkened base + additive windows & 2 sconce bloom halos
    bpy.data.objects.remove(day_obj, do_unlink=True)
    night_base = _load_nfm_object("DS_NFM2_NightBase", nfm_path, png_path, shade_scale=0.26)
    world = bpy.data.worlds.new("NightWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.004, 0.008, 0.018, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"

    rx, ry = 640, 920
    set_cam("Cam_Night", (2.4, -21.0, 4.9), (0.0, -1.5, 4.9), 48.0)
    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.filepath = str(out_dir / "ds_nfm_night_base.png")
    bpy.ops.render.render(write_still=True)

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

    tmp_p = out_dir / "_ds_tmp_lit.png"
    acc = np.zeros((ry, rx, 3), dtype=np.float32)

    def read_tmp():
        im = bpy.data.images.load(str(tmp_p), check_existing=False)
        px = np.array(im.pixels[:], dtype=np.float32).reshape(ry, rx, 4)[::-1, :, :3]
        bpy.data.images.remove(im)
        return px

    o = build_lit_part("DS_WinPass", win_tris, shade_scale=1.05)
    scene.render.filepath = str(tmp_p)
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(o, do_unlink=True)
    acc += read_tmp()

    night_base.hide_render = True
    for gi, hg in enumerate(halo_groups):
        o = build_lit_part(f"DS_Halo_{gi}", hg, shade_scale=0.35)
        scene.render.filepath = str(tmp_p)
        bpy.ops.render.render(write_still=True)
        bpy.data.objects.remove(o, do_unlink=True)
        acc += read_tmp()

    base_im = bpy.data.images.load(str(out_dir / "ds_nfm_night_base.png"), check_existing=False)
    base_px = np.array(base_im.pixels[:], dtype=np.float32).reshape(ry, rx, 4)[::-1, :, :3]
    bpy.data.images.remove(base_im)
    summed = np.clip(base_px + acc, 0.0, 1.0)[::-1, :, :]
    rgba = np.concatenate([summed, np.ones((ry, rx, 1), dtype=np.float32)], axis=2)
    out_im = bpy.data.images.new("_ds_out", width=rx, height=ry, alpha=False)
    out_im.pixels.foreach_set(rgba.ravel())
    out_im.filepath_raw = str(out_dir / "ds_nfm_night_final.png")
    out_im.file_format = "PNG"
    out_im.save()
    bpy.data.images.remove(out_im)
    if tmp_p.exists():
        tmp_p.unlink()
    print(f"[DRUNKEN_SNAIL_NFM] rendered 6 binary NFM2 verification views to {out_dir}", flush=True)


# ==============================================================================
# Export from Blender
# ==============================================================================
def export_from_blender(out_dir: Path = OUT_DIR) -> dict:
    import bpy
    import bmesh

    out_dir.mkdir(parents=True, exist_ok=True)
    atlas_path = out_dir / "drunken_snail.png"
    lit_path = out_dir / "drunken_snail_lit.png"
    if not atlas_path.exists() or not lit_path.exists():
        raise RuntimeError("Textures missing; run --textures-only with system python3 first")

    corners, tris = [], []
    lit_corners, lit_tris = [], []
    obj_stats = {}

    obj_stats["DS_RedBrick_Subdiv"] = emit_proportional_brick_quads(corners, tris)

    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj_name in list(TILE_MAP.keys()) + ["DS_AwningValance"]:
        if obj_name == "DS_RedBrick":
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

            if obj_name == "DS_AwningValance":
                fu = np.clip((pts_nfm[:, 0] + 3.22) / 6.44, 0.0, 1.0)
                fv = np.clip((pts_nfm[:, 1] - 2.78) / (3.14 - 2.78), 0.0, 1.0)
                uvs = np.column_stack([0.01 + fu * 0.98, 0.74 - fv * 0.23])
            elif obj_name == "DS_GreenShutters":
                col, row, su_m, sv_m = TILE_MAP[obj_name]
                u0, v0, u1, v1 = tile_uv_bounds(col, row)
                px_min = float(pts_nfm[:, 0].min())
                fu = np.clip((pts_nfm[:, 0] - px_min) / su_m, 0.0, 1.0)
                fv = np.clip((pts_nfm[:, 1] - 5.42) / sv_m, 0.0, 1.0)
                uvs = np.column_stack([u0 + fu * (u1 - u0), v1 - fv * (v1 - v0)])
            elif obj_name == "DS_CarvedKeystone":
                col, row, _, _ = TILE_MAP[obj_name]
                u0, v0, u1, v1 = tile_uv_bounds(col, row)
                xm = float(pts_nfm[:, 0].mean())
                nearest = min((-2.14, 0.00, 2.14), key=lambda v: abs(v - xm))
                fu = np.clip((pts_nfm[:, 0] - (nearest - 0.17)) / 0.34, 0.0, 1.0)
                fv = np.clip((pts_nfm[:, 1] - 7.52) / 0.48, 0.0, 1.0)
                uvs = np.column_stack([u0 + fu * (u1 - u0), v1 - fv * (v1 - v0)])
            else:
                uvs = tangent_uv_in_tile(pts_nfm, n, TILE_MAP[obj_name])

            sh = lit_shade(n, obj_name, pts_nfm.mean(axis=0))
            b = len(corners)
            for p, uv in zip(pts_nfm, uvs):
                corners.append([p[0], p[1], p[2], uv[0], uv[1], sh])
            tris.append([b, b + 1, b + 2])
            tc += 1

            # Collect all front/splayed window glass for warm golden night glow
            if obj_name == "DS_WindowGlass" and ln > 0.004:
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
    add_pier_sconce_glows(lit_corners, lit_tris)

    nfm_path = out_dir / "drunken_snail.nfm"
    write_model(nfm_path, corners, tris, ("drunken_snail.png",), land=False)

    lit_nfm = out_dir / "drunken_snail_lit.nfm"
    write_model(lit_nfm, lit_corners, lit_tris, ("drunken_snail_lit.png",), land=2)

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
    print(f"[DRUNKEN_SNAIL_NFM] export complete: {res}", flush=True)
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
