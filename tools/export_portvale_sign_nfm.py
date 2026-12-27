"""Convert the Portvale Casino cyan neon sign image into a 3D shield-shaped NFS III NFM2 day/night prop.

Outputs (NOT inserted into any track props.txt):
  /home/leo/dev/nfs3_clean/assets/objects/portvale_sign/portvale_sign.png      (1024x1024 RGBA, alpha=250, day face + metal rim)
  /home/leo/dev/nfs3_clean/assets/objects/portvale_sign/portvale_sign_lit.png  (1024x1024 RGBA, additive night glow)
  /home/leo/dev/nfs3_clean/assets/objects/portvale_sign/portvale_sign.nfm      (NFM2 land=0 extruded beveled 3D shield, 6.40 m tall)
  /home/leo/dev/nfs3_clean/assets/objects/portvale_sign/portvale_sign_lit.nfm  (NFM2 land=2 double-sided night glow)
  /home/leo/.gemini/antigravity/scratch/portvale_sign_3d/source_neon.jpg       (backup copy of source artwork)

Usage:
  python3 tools/export_portvale_sign_nfm.py --build
  python3 tools/export_portvale_sign_nfm.py --validate
  /snap/blender/7928/blender --background --factory-startup --python tools/export_portvale_sign_nfm.py -- --render-verify
"""

from __future__ import annotations

import math
import shutil
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "portvale_sign"
BACKUP_DIR = Path("/home/leo/.gemini/antigravity/scratch/portvale_sign_3d")
SCRATCH_DIR = Path("/home/leo/.gemini/antigravity/brain/e0bea204-c99c-4287-80f1-a445f1096db8/scratch")
SOURCE_IMG = Path("/home/leo/.gemini/antigravity/brain/e0bea204-c99c-4287-80f1-a445f1096db8/portvale_casino_neon_smooth_1798345541836.jpg")
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from track_model import write_model  # noqa: E402

# Texture layout inside 1024x1024 square power-of-2 PNG
ATLAS_SIZE = 1024
# Source image is 756x1344; neon tube core bbox is x=[104,652] (cx=378.0), y=[71,1273]
SRC_CX = 378.0
SRC_Y_TOP = 72.0
SRC_Y_BOT = 1273.0
# Crop box in source pixels (uniform scale keeps circles crisp and zero distortion)
CROP_X0, CROP_X1 = 30.0, 726.0      # width = 696 px (generous halo margin left & right)
CROP_Y0, CROP_Y1 = 28.0, 1316.0     # height = 1288 px (generous halo margin top & bottom)
ATLAS_PAD_Y = 20.0
ATLAS_SCALE = (ATLAS_SIZE - 2.0 * ATLAS_PAD_Y) / (CROP_Y1 - CROP_Y0)  # ~0.7640 px_atlas / px_src
ATLAS_W = (CROP_X1 - CROP_X0) * ATLAS_SCALE                           # ~531.7 px
ATLAS_X0 = 120.0                                                      # left edge of shield crop inside atlas
ATLAS_Y0 = ATLAS_PAD_Y

# Physical sign dimensions (meters, Y-up, front=+Z)
SIGN_HEIGHT = 6.40
CABINET_HALF_DEPTH = 0.13
BEVEL_DEPTH = 0.032
BEVEL_INSET_PX = 9.0    # outer metal edge sits slightly outside front/back face bevel
CABINET_PAD_PX = 16.0   # clearance outside outer neon tube core
GLOW_PAD_PX = 34.0      # extra outward halo margin for additive night glow mesh
GLOW_Z_OFFSET = 0.165   # slightly proud of cabinet front/back face (+0.035 m)

# Raceway #5 world sun vector
SUN_WORLD = np.array([0.46, 0.62, -0.64], dtype=np.float64)
SUN_WORLD /= np.linalg.norm(SUN_WORLD)


def _shield_right_half_core() -> list[tuple[float, float]]:
    """Measured symmetric right-half contour (dx from SRC_CX, y in source pixels) of the neon outer border."""
    top_arch = [
        (0.0, 72.0),
        (41.0, 92.5),
        (82.0, 112.0),
        (123.0, 126.5),
        (164.0, 137.0),
        (206.0, 144.0),
        (247.0, 149.0),
        (268.0, 152.0),
        (273.5, 162.0),
    ]
    straight_side = [
        (273.5, 250.0),
        (273.5, 420.0),
        (273.5, 600.0),
        (273.5, 780.0),
        (273.5, 890.0),
    ]
    lower_belly = [
        (271.5, 930.0),
        (265.0, 970.0),
        (256.0, 1010.0),
        (242.0, 1050.0),
        (222.0, 1090.0),
        (194.5, 1130.0),
        (161.5, 1170.0),
        (117.0, 1210.0),
        (71.5, 1240.0),
        (26.0, 1264.0),
        (0.0, 1273.0),
    ]
    return top_arch + straight_side + lower_belly


def build_shield_contour_src(offset_px: float = 0.0) -> np.ndarray:
    """Return symmetric CCW contour in source pixel coords (x, y_down), expanded outward by offset_px."""
    right = _shield_right_half_core()
    # Full closed loop: top peak -> down right side -> bottom tip -> up left side
    pts = [(SRC_CX + dx, y) for dx, y in right]
    for dx, y in reversed(right[1:-1]):
        pts.append((SRC_CX - dx, y))
    poly = np.asarray(pts, dtype=np.float64)
    if abs(offset_px) < 1e-6:
        return poly

    # Compute outward mitered normals per vertex (y points down in image coords)
    n = len(poly)
    out = np.zeros_like(poly)
    # In screen coords (x right, y down), walking clockwise (top->right->bot->left) has outward normal (dy, -dx)
    for i in range(n):
        p_prev = poly[(i - 1) % n]
        p_curr = poly[i]
        p_next = poly[(i + 1) % n]
        e1 = p_curr - p_prev
        e2 = p_next - p_curr
        l1, l2 = np.linalg.norm(e1), np.linalg.norm(e2)
        n1 = np.array([e1[1], -e1[0]]) / max(l1, 1e-6)
        n2 = np.array([e2[1], -e2[0]]) / max(l2, 1e-6)
        nm = n1 + n2
        nl = np.linalg.norm(nm)
        if nl < 1e-6:
            nm = n1
        else:
            nm /= nl
        # Clamp miter factor cleanly at the sharp top peak & bottom tip
        cos_half = max(0.55, float(np.dot(nm, n1)))
        miter = min(1.55, 1.0 / cos_half)
        out[i] = p_curr + nm * (offset_px * miter)
    return out


def src_to_atlas_px(pts_src: np.ndarray) -> np.ndarray:
    """Convert source pixel coords (x, y_down) -> atlas pixel coords (ax, ay_down)."""
    ax = ATLAS_X0 + (pts_src[:, 0] - CROP_X0) * ATLAS_SCALE
    ay = ATLAS_Y0 + (pts_src[:, 1] - CROP_Y0) * ATLAS_SCALE
    return np.column_stack([ax, ay])


def src_to_nfm_xy(pts_src: np.ndarray, scale_m: float, y_bot_src: float) -> np.ndarray:
    """Convert source pixel coords -> NFM2 (mx, my) meters, centered at X=0 with bottom tip at my=0."""
    mx = (pts_src[:, 0] - SRC_CX) * scale_m
    my = (y_bot_src - pts_src[:, 1]) * scale_m
    return np.column_stack([mx, my])


def generate_textures(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    """Build portvale_sign.png (daytime face + brushed gunmetal strip) and portvale_sign_lit.png (additive glow)."""
    from PIL import Image, ImageFilter

    out_dir.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE_IMG, BACKUP_DIR / "source_neon.jpg")

    src_im = Image.open(SOURCE_IMG).convert("RGB")
    # Crop with black padding where outside original image
    w_crop = int(round(CROP_X1 - CROP_X0))
    h_crop = int(round(CROP_Y1 - CROP_Y0))
    crop_im = Image.new("RGB", (w_crop, h_crop), (0, 0, 0))
    paste_x = int(round(-CROP_X0))
    paste_y = int(round(-CROP_Y0))
    crop_im.paste(src_im, (paste_x, paste_y))

    dst_w = int(round(ATLAS_W))
    dst_h = int(round(ATLAS_SIZE - 2.0 * ATLAS_PAD_Y))
    resized = crop_im.resize((dst_w, dst_h), Image.Resampling.LANCZOS)
    src_arr = np.asarray(resized, dtype=np.float32) / 255.0

    # --- 1. Daytime atlas: portvale_sign.png (1024x1024 RGBA, alpha=250) ---
    rng = np.random.default_rng(42)
    day_atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    # Fill background with dark navy-charcoal metal
    day_atlas[:, :, :3] = np.array([20, 25, 32], dtype=np.uint8)
    day_atlas[:, :, 3] = 250

    # Subtle painted navy-charcoal panel grain inside shield area
    grain = rng.normal(0.0, 2.2, (dst_h, dst_w, 1)).astype(np.float32)
    panel = np.clip(np.array([22.0, 28.0, 36.0], dtype=np.float32) + grain, 14.0, 44.0)

    # Extract neon tube mask & hot core from source luminance
    lum = np.max(src_arr, axis=2)
    tube_mask = np.clip((lum - 0.16) / 0.42, 0.0, 1.0)
    core_mask = np.clip((lum - 0.56) / 0.36, 0.0, 1.0)
    # Soft faint recessed shadow offset slightly down-right behind unlit glass tubes
    sh_im = Image.fromarray((tube_mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.0))
    sh_arr = np.asarray(sh_im, dtype=np.float32) / 255.0
    sh_shift = np.zeros_like(sh_arr)
    sh_shift[3:, 3:] = sh_arr[:-3, :-3]
    panel = panel * (1.0 - 0.42 * sh_shift[:, :, None])

    # Unlit pale icy-cyan glass neon tubes (matches Raceway #5 daytime neon readability)
    glass_col = np.array([138.0, 214.0, 232.0], dtype=np.float32)
    core_col = np.array([224.0, 249.0, 255.0], dtype=np.float32)
    # Slight cyan tint on panel directly around tubes (ambient tube bounce)
    panel = panel + np.array([10.0, 24.0, 30.0], dtype=np.float32) * (sh_arr[:, :, None] * 0.45)
    day_rgb = panel * (1.0 - tube_mask[:, :, None]) + glass_col * tube_mask[:, :, None]
    day_rgb = day_rgb * (1.0 - core_mask[:, :, None]) + core_col * core_mask[:, :, None]

    x0, y0 = int(round(ATLAS_X0)), int(round(ATLAS_Y0))
    day_atlas[y0:y0 + dst_h, x0:x0 + dst_w, :3] = np.clip(day_rgb, 0, 255).astype(np.uint8)
    day_atlas[y0:y0 + dst_h, x0:x0 + dst_w, 3] = 250

    # Dedicated brushed dark gunmetal casing + bevel rim texture strip (x in [760, 1008])
    sx0, sx1 = 760, 1008
    sw = sx1 - sx0
    yy = np.linspace(0.0, 1.0, ATLAS_SIZE)[:, None]
    xx = np.linspace(0.0, 1.0, sw)[None, :]
    brush = rng.normal(0.0, 3.0, (ATLAS_SIZE, 1)).astype(np.float32) + rng.normal(0.0, 1.8, (ATLAS_SIZE, sw)).astype(np.float32)
    # Subtle bevel sheen across strip width + thin muted cyan trim pinstripe at center
    sheen = 12.0 * np.exp(-((xx - 0.22) / 0.14) ** 2) - 8.0 * np.exp(-((xx - 0.85) / 0.12) ** 2)
    pinstripe = np.exp(-((xx - 0.50) / 0.022) ** 2)
    rim = np.dstack([
        40.0 + sheen + brush + 34.0 * pinstripe,
        46.0 + sheen + brush + 112.0 * pinstripe,
        55.0 + sheen + brush + 128.0 * pinstripe,
    ])
    day_atlas[:, sx0:sx1, :3] = np.clip(rim, 18, 220).astype(np.uint8)
    day_atlas[:, sx0:sx1, 3] = 250

    day_path = out_dir / "portvale_sign.png"
    Image.fromarray(day_atlas, "RGBA").save(day_path, compress_level=6)

    # --- 2. Night additive glow atlas: portvale_sign_lit.png (1024x1024 RGBA) ---
    # Exact Raceway #5 encoding: tone = glow / max(glow), alpha = max(glow)
    clean = np.clip((src_arr - 0.03) / 0.97, 0.0, 1.0)
    # Soft bloom around tubes while preserving razor-sharp tube cores
    base_u8 = np.clip(clean * 255.0, 0, 255).astype(np.uint8)
    b1 = np.asarray(Image.fromarray(base_u8).filter(ImageFilter.GaussianBlur(4.0)), dtype=np.float32) / 255.0
    b2 = np.asarray(Image.fromarray(base_u8).filter(ImageFilter.GaussianBlur(11.0)), dtype=np.float32) / 255.0
    glow_crop = clean * 1.15 + b1 * 0.42 + b2 * 0.26

    # Smooth fade to 0 at crop borders so additive quad edge is completely invisible
    ex = np.minimum(np.arange(dst_w), np.arange(dst_w)[::-1])[None, :]
    ey = np.minimum(np.arange(dst_h), np.arange(dst_h)[::-1])[:, None]
    fade = np.clip(np.minimum(ex, ey) / 24.0, 0.0, 1.0)
    glow_crop *= fade[:, :, None]

    glow_full = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 3), dtype=np.float32)
    glow_full[y0:y0 + dst_h, x0:x0 + dst_w, :] = glow_crop

    alpha = np.clip(glow_full.max(axis=2), 0.0, 1.0)
    tone = np.clip(glow_full / np.maximum(glow_full.max(axis=2, keepdims=True), 1e-4), 0.0, 1.0)
    lit_rgba = np.dstack([tone, alpha])
    lit_path = out_dir / "portvale_sign_lit.png"
    Image.fromarray(np.clip(lit_rgba * 255.0, 0, 255).astype(np.uint8), "RGBA").save(lit_path, compress_level=6)
    return day_path, lit_path


def _shade_normal(n: np.ndarray) -> float:
    d = max(0.0, float(np.dot(n, SUN_WORLD)))
    return float(max(0.38, min(1.06, 0.62 + 0.40 * d + 0.06 * float(n[1]))))


def build_models(out_dir: Path = OUT_DIR) -> tuple[dict, dict]:
    """Build 3D extruded beveled shield portvale_sign.nfm (land=0) and double-sided portvale_sign_lit.nfm (land=2)."""
    outer_src = build_shield_contour_src(CABINET_PAD_PX)
    face_src = build_shield_contour_src(CABINET_PAD_PX - BEVEL_INSET_PX)
    glow_src = build_shield_contour_src(GLOW_PAD_PX)

    y_bot_src = float(outer_src[:, 1].max())
    y_top_src = float(outer_src[:, 1].min())
    scale_m = SIGN_HEIGHT / (y_bot_src - y_top_src)

    outer_xy = src_to_nfm_xy(outer_src, scale_m, y_bot_src)
    face_xy = src_to_nfm_xy(face_src, scale_m, y_bot_src)
    glow_xy = src_to_nfm_xy(glow_src, scale_m, y_bot_src)

    # Shield UV center for horizontal mirroring on back face (so text reads left-to-right from BOTH sides!)
    u_cx = (ATLAS_X0 + (SRC_CX - CROP_X0) * ATLAS_SCALE) / ATLAS_SIZE

    face_uv = src_to_atlas_px(face_src) / ATLAS_SIZE
    glow_uv = src_to_atlas_px(glow_src) / ATLAS_SIZE

    # Interior fan centroid inside shield (strictly inside the convex-ish vertical + belly shape)
    c_src = np.array([[SRC_CX, 660.0]], dtype=np.float64)
    c_xy = src_to_nfm_xy(c_src, scale_m, y_bot_src)[0]
    c_uv = src_to_atlas_px(c_src)[0] / ATLAS_SIZE

    n_pts = len(outer_xy)
    z_f = CABINET_HALF_DEPTH
    z_fo = CABINET_HALF_DEPTH - BEVEL_DEPTH
    z_bo = -CABINET_HALF_DEPTH + BEVEL_DEPTH
    z_b = -CABINET_HALF_DEPTH

    corners = []
    tris = []

    def add_tri(p0, p1, p2, uv0, uv1, uv2, sh):
        b = len(corners)
        corners.append([p0[0], p0[1], p0[2], uv0[0], uv0[1], sh])
        corners.append([p1[0], p1[1], p1[2], uv1[0], uv1[1], sh])
        corners.append([p2[0], p2[1], p2[2], uv2[0], uv2[1], sh])
        tris.append([b, b + 1, b + 2])

    def add_quad_rim(p0, p1, p2, p3, u0=0.78, u1=0.95):
        n = np.cross(np.asarray(p1) - np.asarray(p0), np.asarray(p3) - np.asarray(p0))
        ln = np.linalg.norm(n)
        if ln < 1e-8:
            return
        n /= ln
        sh = _shade_normal(n)
        add_tri(p0, p1, p2, (u0, 0.15), (u0, 0.85), (u1, 0.85), sh)
        add_tri(p0, p2, p3, (u0, 0.15), (u1, 0.85), (u1, 0.15), sh)

    # 1. Front shield face (+Z) and back shield face (-Z, mirrored U)
    for i in range(n_pts):
        j = (i + 1) % n_pts
        # Front (+Z): ensure outward normal points +Z
        pf0 = (c_xy[0], c_xy[1], z_f)
        pf1 = (face_xy[j, 0], face_xy[j, 1], z_f)
        pf2 = (face_xy[i, 0], face_xy[i, 1], z_f)
        add_tri(pf0, pf1, pf2, c_uv, face_uv[j], face_uv[i], 0.92)

        # Back (-Z): mirrored U around u_cx so PORTVALE | CASINO reads left-to-right from behind!
        pb0 = (c_xy[0], c_xy[1], z_b)
        pb1 = (face_xy[i, 0], face_xy[i, 1], z_b)
        pb2 = (face_xy[j, 0], face_xy[j, 1], z_b)
        uvb0 = (2.0 * u_cx - c_uv[0], c_uv[1])
        uvb1 = (2.0 * u_cx - face_uv[i, 0], face_uv[i, 1])
        uvb2 = (2.0 * u_cx - face_uv[j, 0], face_uv[j, 1])
        add_tri(pb0, pb1, pb2, uvb0, uvb1, uvb2, 0.88)

        # 2. Front bevel, straight side edge, and back bevel (brushed dark gunmetal strip)
        f_i = (face_xy[i, 0], face_xy[i, 1], z_f)
        f_j = (face_xy[j, 0], face_xy[j, 1], z_f)
        fo_i = (outer_xy[i, 0], outer_xy[i, 1], z_fo)
        fo_j = (outer_xy[j, 0], outer_xy[j, 1], z_fo)
        bo_i = (outer_xy[i, 0], outer_xy[i, 1], z_bo)
        bo_j = (outer_xy[j, 0], outer_xy[j, 1], z_bo)
        b_i = (face_xy[i, 0], face_xy[i, 1], z_b)
        b_j = (face_xy[j, 0], face_xy[j, 1], z_b)

        add_quad_rim(f_i, f_j, fo_j, fo_i, 0.77, 0.84)   # front chamfer bevel
        add_quad_rim(fo_i, fo_j, bo_j, bo_i, 0.83, 0.90) # center side rim w/ faint cyan pinstripe
        add_quad_rim(bo_i, bo_j, b_j, b_i, 0.89, 0.96)   # back chamfer bevel

    day_nfm = out_dir / "portvale_sign.nfm"
    write_model(day_nfm, corners, tris, ("portvale_sign.png",), land=False)

    # 3. Double-sided additive night glow shield (portvale_sign_lit.nfm, land=2)
    l_corners = []
    l_tris = []

    def add_ltri(p0, p1, p2, uv0, uv1, uv2, sh=1.0):
        b = len(l_corners)
        l_corners.append([p0[0], p0[1], p0[2], uv0[0], uv0[1], sh])
        l_corners.append([p1[0], p1[1], p1[2], uv1[0], uv1[1], sh])
        l_corners.append([p2[0], p2[1], p2[2], uv2[0], uv2[1], sh])
        l_tris.append([b, b + 1, b + 2])

    for i in range(n_pts):
        j = (i + 1) % n_pts
        # Front glow (+Z)
        add_ltri(
            (c_xy[0], c_xy[1], GLOW_Z_OFFSET),
            (glow_xy[j, 0], glow_xy[j, 1], GLOW_Z_OFFSET),
            (glow_xy[i, 0], glow_xy[i, 1], GLOW_Z_OFFSET),
            c_uv, glow_uv[j], glow_uv[i], 1.0,
        )
        # Back glow (-Z, mirrored U)
        add_ltri(
            (c_xy[0], c_xy[1], -GLOW_Z_OFFSET),
            (glow_xy[i, 0], glow_xy[i, 1], -GLOW_Z_OFFSET),
            (glow_xy[j, 0], glow_xy[j, 1], -GLOW_Z_OFFSET),
            (2.0 * u_cx - c_uv[0], c_uv[1]),
            (2.0 * u_cx - glow_uv[i, 0], glow_uv[i, 1]),
            (2.0 * u_cx - glow_uv[j, 0], glow_uv[j, 1]),
            1.0,
        )

    lit_nfm = out_dir / "portvale_sign_lit.nfm"
    write_model(lit_nfm, l_corners, l_tris, ("portvale_sign_lit.png",), land=2)

    day_arr = np.asarray(corners, dtype=np.float64)
    return (
        {
            "file": str(day_nfm),
            "bytes": day_nfm.stat().st_size,
            "vertices": len(corners),
            "triangles": len(tris),
            "bounds_min": day_arr[:, :3].min(axis=0).round(3).tolist(),
            "bounds_max": day_arr[:, :3].max(axis=0).round(3).tolist(),
        },
        {
            "file": str(lit_nfm),
            "bytes": lit_nfm.stat().st_size,
            "vertices": len(l_corners),
            "triangles": len(l_tris),
        },
    )


def validate_nfm(nfm_path: Path, png_path: Path) -> dict:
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
    assert n_t > 0 and int(tris.max()) < n_v, f"Invalid triangle index in {nfm_path}"
    u_min, u_max = float(verts[:, 3].min()), float(verts[:, 3].max())
    v_min, v_max = float(verts[:, 4].min()), float(verts[:, 4].max())
    assert 0.0 <= u_min and u_max <= 1.0 and 0.0 <= v_min and v_max <= 1.0, f"UV out of [0,1]: {u_min},{u_max},{v_min},{v_max}"
    im = Image.open(png_path)
    w, h = im.size
    assert w == h and w <= 4096 and (w & (w - 1)) == 0, f"Bad PNG size: {im.size}"
    return {
        "file": nfm_path.name,
        "bytes": len(raw),
        "land": land,
        "vertices": n_v,
        "triangles": n_t,
        "tall_m": round(tall, 3),
        "width_m": round(float(verts[:, 0].max() - verts[:, 0].min()), 3),
        "depth_m": round(float(verts[:, 2].max() - verts[:, 2].min()), 3),
        "picture": pic0,
        "png_size": [w, h],
        "uv_range": [round(u_min, 4), round(u_max, 4), round(v_min, 4), round(v_max, 4)],
        "valid": True,
    }


def _read_nfm_binary(nfm_path: Path):
    raw = nfm_path.read_bytes()
    _, n_v, n_t, _ = struct.unpack_from("<4I", raw, 4)
    k_head = 128
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=k_head).reshape(-1, 6)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=k_head + n_v * 24).reshape(-1, 3)
    return verts, tris


def _look_at(obj, target):
    from mathutils import Vector
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def render_verify_in_blender():
    """Render actual exported NFM2 day & night binaries from front & 3/4 oblique views."""
    import bpy

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    def make_nfm_obj(name, nfm_p, png_p, additive=False):
        verts, tris = _read_nfm_binary(nfm_p)
        v_bl = np.column_stack([verts[:, 0], -verts[:, 2], verts[:, 1]]).astype(np.float32)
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
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(str(png_p), check_existing=True)
        img.reload()
        tex.image = img
        tex.extension = "CLIP"

        if additive:
            # Emulate NFS III land=2 additive blend: Transparent + Emission weighted by alpha
            trans = nt.nodes.new("ShaderNodeBsdfTransparent")
            emit = nt.nodes.new("ShaderNodeEmission")
            emit.inputs["Strength"].default_value = 1.65
            add_s = nt.nodes.new("ShaderNodeAddShader")
            mix_rgb = nt.nodes.new("ShaderNodeMix")
            mix_rgb.data_type = "RGBA"
            mix_rgb.blend_type = "MULTIPLY"
            mix_rgb.inputs["Factor"].default_value = 1.0
            nt.links.new(tex.outputs["Color"], mix_rgb.inputs["A"])
            nt.links.new(tex.outputs["Alpha"], mix_rgb.inputs["B"])
            nt.links.new(mix_rgb.outputs["Result"], emit.inputs["Color"])
            nt.links.new(trans.outputs["BSDF"], add_s.inputs[0])
            nt.links.new(emit.outputs["Emission"], add_s.inputs[1])
            nt.links.new(add_s.outputs["Shader"], out.inputs["Surface"])
        else:
            emit = nt.nodes.new("ShaderNodeEmission")
            emit.inputs["Strength"].default_value = 1.0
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

    day_obj = make_nfm_obj("PV_Sign_Day", OUT_DIR / "portvale_sign.nfm", OUT_DIR / "portvale_sign.png", additive=False)
    lit_obj = make_nfm_obj("PV_Sign_Lit", OUT_DIR / "portvale_sign_lit.nfm", OUT_DIR / "portvale_sign_lit.png", additive=True)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.resolution_x = 560
    scene.render.resolution_y = 760
    scene.view_settings.view_transform = "Standard"

    world = scene.world
    if world is None:
        world = bpy.data.worlds.new("World")
        scene.world = world
    wnt = world.node_tree
    wnt.nodes.clear()
    wout = wnt.nodes.new("ShaderNodeOutputWorld")
    wbg = wnt.nodes.new("ShaderNodeBackground")
    wnt.links.new(wbg.outputs["Background"], wout.inputs["Surface"])

    def set_cam(name, loc, target, lens):
        cd = bpy.data.cameras.new(name)
        cd.lens = lens
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        _look_at(co, target)
        scene.collection.objects.link(co)
        scene.camera = co

    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    # 1. Daytime front (sky-blue backdrop)
    scene.render.film_transparent = False
    wbg.inputs["Color"].default_value = (0.30, 0.62, 0.90, 1.0)
    wbg.inputs["Strength"].default_value = 1.0
    lit_obj.hide_render = True
    set_cam("Cam_DayFront", (0.0, -10.8, 3.2), (0.0, 0.0, 3.2), 42.0)
    scene.render.filepath = str(SCRATCH_DIR / "pv_sign_day_front.png")
    bpy.ops.render.render(write_still=True)

    # 2. Daytime 3/4 oblique (shows 3D beveled shield cabinet & rim depth)
    set_cam("Cam_Day3Q", (5.8, -8.8, 3.7), (0.0, 0.0, 3.2), 44.0)
    scene.render.filepath = str(SCRATCH_DIR / "pv_sign_day_3q.png")
    bpy.ops.render.render(write_still=True)

    # 3. Nighttime front (dark night sky + additive cyan neon glow)
    wbg.inputs["Color"].default_value = (0.012, 0.016, 0.028, 1.0)
    lit_obj.hide_render = False
    # Darken day backing slightly as under night sky
    day_obj.data.materials[0].node_tree.nodes["Emission"].inputs["Strength"].default_value = 0.25
    set_cam("Cam_NightFront", (0.0, -10.8, 3.2), (0.0, 0.0, 3.2), 42.0)
    scene.render.filepath = str(SCRATCH_DIR / "pv_sign_night_front.png")
    bpy.ops.render.render(write_still=True)

    # 4. Nighttime 3/4 oblique (shows glowing shield + 3D cabinet)
    set_cam("Cam_Night3Q", (-5.8, 8.8, 3.7), (0.0, 0.0, 3.2), 44.0)  # rear 3/4 verifies mirrored back text too!
    scene.render.filepath = str(SCRATCH_DIR / "pv_sign_night_3q.png")
    bpy.ops.render.render(write_still=True)
    print("[PORTVALE_SIGN] rendered all 4 day/night NFM2 verification views", flush=True)


def main():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    if "--build" in argv:
        d, l = generate_textures(OUT_DIR)
        print(f"Generated {d} and {l}")
        m_day, m_lit = build_models(OUT_DIR)
        print("DAY:", m_day)
        print("LIT:", m_lit)
    elif "--validate" in argv:
        print(validate_nfm(OUT_DIR / "portvale_sign.nfm", OUT_DIR / "portvale_sign.png"))
        print(validate_nfm(OUT_DIR / "portvale_sign_lit.nfm", OUT_DIR / "portvale_sign_lit.png"))
    elif "--render-verify" in argv:
        render_verify_in_blender()
    else:
        d, l = generate_textures(OUT_DIR)
        print(f"Generated {d} and {l}")
        m_day, m_lit = build_models(OUT_DIR)
        print("DAY:", m_day)
        print("LIT:", m_lit)


if __name__ == "__main__":
    main()
