"""Procedural breakable cylindrical haystack (round bale) for Hometown
(assets/objects/haystack.mesh, haystack.png).

    blender -b -P tools/make_haystack.py
    blender -b -P tools/make_haystack.py -- --preview /path/to/dir

Geometry (in world metres before dividing by HALF=1.5, HEIGHT=1.6):
  - Upright cylindrical round bale, radius R = 1.20 m, height H = 1.75 m.
  - Built from interlocking low-poly chunks that sit flush with zero gaps at
    frame 0:
      * 4 lower outer wedge chunks (y = 0.00..0.90 m)
      * 4 upper outer wedge chunks (y = 0.90..1.75 m, beveled domed top)
      * 2 thin base mat halves (tucked at y = 0.00..0.14 m, slump & spread)
      * 6 loose interior burst clumps (hidden inside r < 0.55 m at frame 0)
  - 36-frame, 1.4 s one-shot directional break-apart animation along +X (the
    model's nose direction, aligned by the engine with the hitting car's
    velocity): ballistic launch, tumbling rotation, gravity, damped bounce,
    and ground clamping so no vertex ever goes below y = 0.

Texture (assets/objects/haystack.png, 512x512 opaque RGBA):
  - Pure NumPy procedural 3-region atlas with mip-safe padded borders:
      1. Barrel (top strip): dense horizontal straw fibres + two dark sisal
         twine bands around 28% and 72% height + gentle bottom darkening.
      2. Cap (bottom-left): concentric spiraled rolled round-bale end.
      3. Interior (bottom-right): loose torn golden straw for fracture faces
         and burst clumps.

Written for src/lib/thrashmodels.cpp (world objects, assets/objects/objects.txt):

    nfs3-model 1
    v x y z u v shade
    t a b c 0
    anim 36 1.400
    frame k
    p x y z
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() and __file__ else \
    "/home/leo/dev/nfs3recompiled-android/tools"
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "assets", "objects")

HALF = 1.5          # m: renderer's x/z scale at placement scale 1
HEIGHT = 1.6        # m: renderer's y scale at placement scale 1
RADIUS = 1.20       # m: haystack radius
BALE_H = 1.75       # m: haystack height
SPLIT_Y = 0.90      # m: seam between lower and upper ring
SHOULDER_Y = 1.56   # m: start of rounded top shoulder
BEVEL_Y = 1.70      # m: bevel ring before crown
CORE_R = 0.16       # m: inner seam offset so wedges meet tightly at center

FRAMES = 36
SECONDS = 1.4
SIDE = 512
GRAVITY = 9.81

# UV atlas rects in top-down PNG coordinates (u0, v0, u1, v1).
UV_BARREL = (0.02, 0.02, 0.98, 0.54)
UV_CAP = (0.02, 0.58, 0.48, 0.98)
UV_INNER = (0.52, 0.58, 0.98, 0.98)


def parse_args():
    argv = sys.argv
    preview_dir = None
    if "--" in argv:
        rest = argv[argv.index("--") + 1:]
        i = 0
        while i < len(rest):
            if rest[i] == "--preview" and i + 1 < len(rest):
                preview_dir = rest[i + 1]
                i += 2
            else:
                i += 1
    return preview_dir


# ---------------------------------------------------------------------------
# Texture generation (pure NumPy, no PIL required inside Blender)
# ---------------------------------------------------------------------------

def _hash_noise(h, w, gh, gw, rng):
    """Smooth bilinear value noise upsampled from a gh x gw tileable grid."""
    grid = rng.random((gh, gw), dtype=np.float32)
    yy = np.linspace(0, gh, h, endpoint=False, dtype=np.float32)
    xx = np.linspace(0, gw, w, endpoint=False, dtype=np.float32)
    yi = yy.astype(np.int32)
    xi = xx.astype(np.int32)
    yf = (yy - yi)[:, None]
    xf = (xx - xi)[None, :]
    yf = yf * yf * (3.0 - 2.0 * yf)
    xf = xf * xf * (3.0 - 2.0 * xf)
    y0 = yi % gh
    y1 = (yi + 1) % gh
    x0 = xi % gw
    x1 = (xi + 1) % gw
    v00 = grid[y0[:, None], x0[None, :]]
    v10 = grid[y0[:, None], x1[None, :]]
    v01 = grid[y1[:, None], x0[None, :]]
    v11 = grid[y1[:, None], x1[None, :]]
    top = v00 * (1.0 - xf) + v10 * xf
    bot = v01 * (1.0 - xf) + v11 * xf
    return top * (1.0 - yf) + bot * yf


def _draw_straws(canvas, mask_h, mask_w, count, rng, horizontal=True, radial=False,
                 cx=0.5, cy=0.5, len_range=(0.06, 0.22), thick_range=(1, 2),
                 palette=None, angle_spread=0.22):
    """Draw anti-aliased criss-cross straw stalks onto a float32 RGB canvas."""
    if palette is None:
        palette = np.array([
            [232, 199, 108],  # bright golden straw
            [216, 174, 82],   # warm hay gold
            [188, 142, 56],   # amber straw
            [142, 104, 38],   # deep dry hay
            [205, 166, 78],   # mid wheat
            [164, 126, 48],   # toasted stalk
        ], dtype=np.float32) / 255.0

    # Sample stalks in batches for fast vectorized rasterization.
    for _ in range(count):
        if radial:
            ang = rng.uniform(0.0, 2.0 * math.pi)
            rad = math.sqrt(rng.uniform(0.0, 1.0)) * 0.49
            x0 = (cx + math.cos(ang) * rad) * mask_w
            y0 = (cy + math.sin(ang) * rad) * mask_h
            # Tangent direction for rolled concentric bale coil
            dir_ang = ang + math.pi * 0.5 + rng.normal(0.0, 0.16)
        else:
            x0 = rng.uniform(0.0, mask_w)
            y0 = rng.uniform(0.0, mask_h)
            base_ang = 0.0 if horizontal else rng.uniform(0.0, math.pi)
            dir_ang = base_ang + rng.normal(0.0, angle_spread)

        length = rng.uniform(*len_range) * max(mask_w, mask_h)
        steps = max(4, int(length * 0.85))
        t = np.linspace(-0.5, 0.5, steps, dtype=np.float32)
        bend = rng.uniform(-0.18, 0.18) * length
        ca, sa = math.cos(dir_ang), math.sin(dir_ang)
        xs = x0 + t * length * ca - (1.0 - 4.0 * t * t) * bend * sa
        ys = y0 + t * length * sa + (1.0 - 4.0 * t * t) * bend * ca

        xi = np.round(xs).astype(np.int32)
        yi = np.round(ys).astype(np.int32)
        if horizontal and not radial:
            xi = xi % mask_w
            yi = np.clip(yi, 0, mask_h - 1)
        else:
            keep = (xi >= 0) & (xi < mask_w) & (yi >= 0) & (yi < mask_h)
            xi = xi[keep]
            yi = yi[keep]
            if xi.size == 0:
                continue

        col = palette[int(rng.integers(0, len(palette)))] * rng.uniform(0.84, 1.12)
        col = np.clip(col, 0.0, 1.0)
        thick = int(rng.integers(thick_range[0], thick_range[1] + 1))
        for dy in range(thick):
            yy = np.clip(yi + dy, 0, mask_h - 1)
            canvas[yy, xi] = canvas[yy, xi] * 0.25 + col * 0.75


def _pad_region(atlas, x0, y0, x1, y1, pad=8):
    """Extend region edge pixels outward into gutter margin for clean mipmaps."""
    top = max(0, y0 - pad)
    bot = min(atlas.shape[0], y1 + pad)
    left = max(0, x0 - pad)
    right = min(atlas.shape[1], x1 + pad)
    # Vertical pad
    if y0 > top:
        atlas[top:y0, x0:x1] = atlas[y0:y0 + 1, x0:x1]
    if bot > y1:
        atlas[y1:bot, x0:x1] = atlas[y1 - 1:y1, x0:x1]
    # Horizontal pad (covering vertical pad too)
    if x0 > left:
        atlas[top:bot, left:x0] = atlas[top:bot, x0:x0 + 1]
    if right > x1:
        atlas[top:bot, x1:right] = atlas[top:bot, x1 - 1:x1]


def generate_hay_texture(path):
    """Generate a 512x512 opaque RGBA hay atlas and save as PNG."""
    rng = np.random.default_rng(42)
    atlas = np.zeros((SIDE, SIDE, 3), dtype=np.float32)
    atlas[:] = np.array([0.66, 0.51, 0.22], dtype=np.float32)

    # 1. Outer cylinder barrel region
    bu0, bv0, bu1, bv1 = UV_BARREL
    bx0, by0 = int(round(bu0 * SIDE)), int(round(bv0 * SIDE))
    bx1, by1 = int(round(bu1 * SIDE)), int(round(bv1 * SIDE))
    bw, bh = bx1 - bx0, by1 - by0

    n_coarse = _hash_noise(bh, bw, 12, 24, rng)
    n_med = _hash_noise(bh, bw, 28, 64, rng)
    n_stripes = _hash_noise(bh, bw, 96, 8, rng)
    base_val = 0.55 * n_stripes + 0.30 * n_med + 0.15 * n_coarse

    c_dark = np.array([124, 90, 32], dtype=np.float32) / 255.0
    c_mid = np.array([196, 152, 62], dtype=np.float32) / 255.0
    c_light = np.array([232, 198, 102], dtype=np.float32) / 255.0
    barrel = np.where(
        (base_val < 0.5)[..., None],
        c_dark + (c_mid - c_dark) * (base_val * 2.0)[..., None],
        c_mid + (c_light - c_mid) * ((base_val - 0.5) * 2.0)[..., None],
    )

    # Layer horizontal + slightly diagonal golden straw fibres
    _draw_straws(barrel, bh, bw, 2600, rng, horizontal=True, len_range=(0.05, 0.19),
                 thick_range=(1, 2), angle_spread=0.14)
    _draw_straws(barrel, bh, bw, 900, rng, horizontal=True, len_range=(0.03, 0.10),
                 thick_range=(1, 1), angle_spread=0.55)

    # Subtle bottom rim darkening (ambient ground contact) and slight top sun bleach
    vy = np.linspace(0.0, 1.0, bh, dtype=np.float32)[:, None, None]  # 0=top, 1=bottom
    vert_shade = 1.06 - 0.22 * (vy ** 2.2)
    barrel = np.clip(barrel * vert_shade, 0.0, 1.0)

    # Two rustic dark sisal twine bands at ~28% and ~72% height (28% from top & bottom)
    twine_col = np.array([91, 66, 39], dtype=np.float32) / 255.0
    twine_hi = np.array([126, 94, 54], dtype=np.float32) / 255.0
    ux = np.linspace(0.0, 1.0, bw, dtype=np.float32)[None, :]
    for band_v in (0.28, 0.72):
        wobble = 0.005 * np.sin(ux * 2.0 * math.pi * 6.0 + band_v * 11.0)
        dist = np.abs(vy[:, :, 0] - (band_v + wobble))
        # Soft shadow groove right around the twine
        shadow = 1.0 - 0.30 * np.exp(-((dist / 0.016) ** 2))
        barrel *= shadow[..., None]
        twine_mask = np.clip(1.0 - (dist - 0.0055) / 0.004, 0.0, 1.0)
        twist = 0.5 + 0.5 * np.sin(ux * 2.0 * math.pi * 92.0 + vy[:, :, 0] * 180.0)
        t_rgb = twine_col + (twine_hi - twine_col) * (twist * 0.65)[..., None]
        barrel = barrel * (1.0 - twine_mask[..., None]) + t_rgb * twine_mask[..., None]

    atlas[by0:by1, bx0:bx1] = barrel
    _pad_region(atlas, bx0, by0, bx1, by1, pad=9)

    # 2. End-cap coiled spiral region
    cu0, cv0, cu1, cv1 = UV_CAP
    cx0, cy0 = int(round(cu0 * SIDE)), int(round(cv0 * SIDE))
    cx1, cy1 = int(round(cu1 * SIDE)), int(round(cv1 * SIDE))
    cw, ch = cx1 - cx0, cy1 - cy0

    yy = np.linspace(-1.0, 1.0, ch, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, cw, dtype=np.float32)[None, :]
    rr = np.sqrt(xx * xx + yy * yy)
    ang = np.arctan2(yy, xx)
    cap_noise = _hash_noise(ch, cw, 24, 24, rng)
    # Rolled hay spiral pattern
    spiral = 0.5 + 0.5 * np.sin(rr * 34.0 + ang * 2.0 + cap_noise * 4.5)
    rings = 0.5 + 0.5 * np.cos(rr * 60.0 + cap_noise * 3.0)
    cval = np.clip(0.55 * spiral + 0.25 * rings + 0.20 * cap_noise, 0.0, 1.0)
    cap = c_dark + (c_light - c_dark) * (0.20 + 0.72 * cval)[..., None]

    # Tangential/swirling straw stalks on the cap (including tight center swirl)
    _draw_straws(cap, ch, cw, 1600, rng, radial=True, len_range=(0.05, 0.16), thick_range=(1, 2))
    _draw_straws(cap, ch, cw, 260, rng, radial=False, len_range=(0.04, 0.11), thick_range=(1, 1),
                 angle_spread=1.6)
    # Subtle darker core swirl and outer bevel warmth
    center_dim = 0.86 + 0.14 * np.clip(rr / 0.22, 0.0, 1.0)
    cap = np.clip(cap * center_dim[..., None], 0.0, 1.0)

    atlas[cy0:cy1, cx0:cx1] = cap
    _pad_region(atlas, cx0, cy0, cx1, cy1, pad=9)

    # 3. Inner fracture faces & burst clumps
    iu0, iv0, iu1, iv1 = UV_INNER
    ix0, iy0 = int(round(iu0 * SIDE)), int(round(iv0 * SIDE))
    ix1, iy1 = int(round(iu1 * SIDE)), int(round(iv1 * SIDE))
    iw, ih = ix1 - ix0, iy1 - iy0

    in_coarse = _hash_noise(ih, iw, 16, 16, rng)
    in_fine = _hash_noise(ih, iw, 40, 40, rng)
    ival = np.clip(0.55 * in_coarse + 0.45 * in_fine, 0.0, 1.0)
    inner = (c_dark * 0.90) + (c_light * 0.98 - c_dark * 0.90) * (0.18 + 0.76 * ival)[..., None]
    _draw_straws(inner, ih, iw, 1800, rng, horizontal=False, len_range=(0.06, 0.20),
                 thick_range=(1, 2), angle_spread=1.5)
    inner = np.clip(inner, 0.0, 1.0)

    atlas[iy0:iy1, ix0:ix1] = inner
    _pad_region(atlas, ix0, iy0, ix1, iy1, pad=9)

    # Save PNG via Blender image datablock (bottom-to-top buffer in Blender!)
    rgba = np.ones((SIDE, SIDE, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(atlas, 0.0, 1.0)
    rgba = np.flipud(rgba)

    img = bpy.data.images.get("nfs_haystack_picture")
    if img:
        bpy.data.images.remove(img)
    img = bpy.data.images.new("nfs_haystack_picture", SIDE, SIDE, alpha=True)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    print(f"haystack.png: {SIDE}x{SIDE} opaque RGBA written to {path}")
    return img


# ---------------------------------------------------------------------------
# Procedural chunked haystack geometry (world metres: +X forward, +Y up, +Z right)
# ---------------------------------------------------------------------------

def _wobble_radius(theta, y):
    """Subtle organic cylinder profile shared by all adjacent chunks."""
    # Gentle barrel belly + slight rustic unevenness
    t = y / BALE_H
    belly = 0.025 * math.sin(t * math.pi)
    ripple = 0.022 * math.sin(3.0 * theta + 0.7) + 0.014 * math.cos(5.0 * theta - 2.1 * t)
    return RADIUS + belly + ripple


def _ring_radius(theta, y):
    """Outer radius including the beveled rounded top shoulder."""
    base_r = _wobble_radius(theta, y)
    if y <= SHOULDER_Y:
        return base_r
    if y <= BEVEL_Y:
        u = (y - SHOULDER_Y) / (BEVEL_Y - SHOULDER_Y)
        return base_r * (1.0 - 0.13 * u)
    return base_r * 0.87


def _crown_y(theta, r_frac):
    """Gently domed top surface height."""
    dome = 0.055 * (1.0 - r_frac * r_frac)
    bump = 0.014 * math.sin(2.0 * theta + 0.4) * r_frac
    return BEVEL_Y + dome + bump


def _uv_map(rect, s, t):
    u0, v0, u1, v1 = rect
    return (u0 + max(0.0, min(1.0, s)) * (u1 - u0),
            v0 + max(0.0, min(1.0, t)) * (v1 - v0))


def _v_shade(y, nx, ny, nz, inner=False):
    """Soft ambient/directional vertex shading in [0.64, 1.0]."""
    lx, ly, lz = 0.35, 0.78, 0.52
    ndotl = max(0.0, nx * lx + ny * ly + nz * lz)
    ao_bot = 0.84 + 0.16 * min(1.0, y / 0.65)
    base = 0.68 if inner else 0.74
    return max(0.62, min(1.0, (base + 0.30 * ndotl) * ao_bot))


def _add_quad(verts, tris, p0, p1, p2, p3, uv0, uv1, uv2, uv3, s0, s1, s2, s3):
    """Add an outward-wound quad (split into 2 triangles) with dedicated vertices."""
    i0 = len(verts)
    verts.append((p0, uv0, s0))
    verts.append((p1, uv1, s1))
    verts.append((p2, uv2, s2))
    verts.append((p3, uv3, s3))
    tris.append((i0, i0 + 1, i0 + 2))
    tris.append((i0, i0 + 2, i0 + 3))


def _add_tri(verts, tris, p0, p1, p2, uv0, uv1, uv2, s0, s1, s2):
    i0 = len(verts)
    verts.append((p0, uv0, s0))
    verts.append((p1, uv1, s1))
    verts.append((p2, uv2, s2))
    tris.append((i0, i0 + 1, i0 + 2))


def _face_normal(a, b, c):
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    nx = ab[1] * ac[2] - ab[2] * ac[1]
    ny = ab[2] * ac[0] - ab[0] * ac[2]
    nz = ab[0] * ac[1] - ab[1] * ac[0]
    ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return (nx / ln, ny / ln, nz / ln)


def _point(theta, r, y):
    return (math.cos(theta) * r, y, math.sin(theta) * r)


def _build_lower_wedge(wi, n_wedges=4, segs=4):
    """Build one lower outer wedge chunk spanning y = [0.0, SPLIT_Y]."""
    verts, tris = [], []
    a0 = (wi * 2.0 * math.pi) / n_wedges
    a1 = ((wi + 1) * 2.0 * math.pi) / n_wedges
    thetas = [a0 + (a1 - a0) * k / segs for k in range(segs + 1)]
    y0, y1 = 0.0, SPLIT_Y
    tv0 = 1.0 - y0 / BALE_H
    tv1 = 1.0 - y1 / BALE_H

    # Outer barrel faces (CCW from outside in right-handed +X, +Y up, +Z right)
    for k in range(segs):
        t0, t1 = thetas[k], thetas[k + 1]
        p00 = _point(t0, _ring_radius(t0, y0), y0)
        p10 = _point(t1, _ring_radius(t1, y0), y0)
        p11 = _point(t1, _ring_radius(t1, y1), y1)
        p01 = _point(t0, _ring_radius(t0, y1), y1)
        n = _face_normal(p00, p01, p11)
        s0 = t0 / (2.0 * math.pi)
        s1 = t1 / (2.0 * math.pi)
        _add_quad(
            verts, tris, p00, p01, p11, p10,
            _uv_map(UV_BARREL, s0, tv0), _uv_map(UV_BARREL, s0, tv1),
            _uv_map(UV_BARREL, s1, tv1), _uv_map(UV_BARREL, s1, tv0),
            _v_shade(y0, *n), _v_shade(y1, *n), _v_shade(y1, *n), _v_shade(y0, *n),
        )

    # Top and bottom inner slice faces (cap texture)
    c_bot = (0.0, y0, 0.0)
    c_top = (0.0, y1, 0.0)
    c_bot_i = _point(0.5 * (a0 + a1), CORE_R, y0)
    c_top_i = _point(0.5 * (a0 + a1), CORE_R, y1)
    for k in range(segs):
        t0, t1 = thetas[k], thetas[k + 1]
        b0 = _point(t0, _ring_radius(t0, y0), y0)
        b1 = _point(t1, _ring_radius(t1, y0), y0)
        u0 = (math.cos(t0) * 0.5 + 0.5, math.sin(t0) * 0.5 + 0.5)
        u1 = (math.cos(t1) * 0.5 + 0.5, math.sin(t1) * 0.5 + 0.5)
        # Bottom face (normal -Y)
        _add_tri(
            verts, tris, c_bot_i, b0, b1,
            _uv_map(UV_CAP, 0.5, 0.5), _uv_map(UV_CAP, *u0), _uv_map(UV_CAP, *u1),
            _v_shade(y0, 0, -1, 0, inner=True), _v_shade(y0, 0, -1, 0, inner=True),
            _v_shade(y0, 0, -1, 0, inner=True),
        )
        # Top fracture face (normal +Y)
        tp0 = _point(t0, _ring_radius(t0, y1), y1)
        tp1 = _point(t1, _ring_radius(t1, y1), y1)
        _add_tri(
            verts, tris, c_top_i, tp1, tp0,
            _uv_map(UV_INNER, 0.5, 0.5), _uv_map(UV_INNER, *u1), _uv_map(UV_INNER, *u0),
            _v_shade(y1, 0, 1, 0, inner=True), _v_shade(y1, 0, 1, 0, inner=True),
            _v_shade(y1, 0, 1, 0, inner=True),
        )

    # Radial fracture walls on start (a0) and end (a1)
    p0b = _point(a0, _ring_radius(a0, y0), y0)
    p0t = _point(a0, _ring_radius(a0, y1), y1)
    n0 = _face_normal(c_bot_i, p0t, p0b)
    _add_quad(
        verts, tris, c_bot_i, c_top_i, p0t, p0b,
        _uv_map(UV_INNER, 0.05, 0.95), _uv_map(UV_INNER, 0.05, 0.05),
        _uv_map(UV_INNER, 0.95, 0.05), _uv_map(UV_INNER, 0.95, 0.95),
        _v_shade(y0, *n0, inner=True), _v_shade(y1, *n0, inner=True),
        _v_shade(y1, *n0, inner=True), _v_shade(y0, *n0, inner=True),
    )
    p1b = _point(a1, _ring_radius(a1, y0), y0)
    p1t = _point(a1, _ring_radius(a1, y1), y1)
    n1 = _face_normal(c_bot_i, p1b, p1t)
    _add_quad(
        verts, tris, c_bot_i, p1b, p1t, c_top_i,
        _uv_map(UV_INNER, 0.05, 0.95), _uv_map(UV_INNER, 0.95, 0.95),
        _uv_map(UV_INNER, 0.95, 0.05), _uv_map(UV_INNER, 0.05, 0.05),
        _v_shade(y0, *n1, inner=True), _v_shade(y0, *n1, inner=True),
        _v_shade(y1, *n1, inner=True), _v_shade(y1, *n1, inner=True),
    )

    mid_a = 0.5 * (a0 + a1)
    pivot = (math.cos(mid_a) * 0.62 * RADIUS, 0.45 * SPLIT_Y, math.sin(mid_a) * 0.62 * RADIUS)
    return {"kind": "lower", "index": wi, "angle": mid_a, "pivot": pivot, "verts": verts, "tris": tris}


def _build_upper_wedge(wi, n_wedges=4, segs=4):
    """Build one upper outer wedge chunk spanning y = [SPLIT_Y, BALE_H] with beveled domed top."""
    verts, tris = [], []
    a0 = (wi * 2.0 * math.pi) / n_wedges
    a1 = ((wi + 1) * 2.0 * math.pi) / n_wedges
    thetas = [a0 + (a1 - a0) * k / segs for k in range(segs + 1)]
    y0, ys, yb = SPLIT_Y, SHOULDER_Y, BEVEL_Y
    tv0 = 1.0 - y0 / BALE_H
    tvs = 1.0 - ys / BALE_H
    tvb = 1.0 - yb / BALE_H

    # Lower wall of upper chunk (SPLIT_Y -> SHOULDER_Y)
    for k in range(segs):
        t0, t1 = thetas[k], thetas[k + 1]
        p00 = _point(t0, _ring_radius(t0, y0), y0)
        p10 = _point(t1, _ring_radius(t1, y0), y0)
        p11 = _point(t1, _ring_radius(t1, ys), ys)
        p01 = _point(t0, _ring_radius(t0, ys), ys)
        n = _face_normal(p00, p01, p11)
        s0 = t0 / (2.0 * math.pi)
        s1 = t1 / (2.0 * math.pi)
        _add_quad(
            verts, tris, p00, p01, p11, p10,
            _uv_map(UV_BARREL, s0, tv0), _uv_map(UV_BARREL, s0, tvs),
            _uv_map(UV_BARREL, s1, tvs), _uv_map(UV_BARREL, s1, tv0),
            _v_shade(y0, *n), _v_shade(ys, *n), _v_shade(ys, *n), _v_shade(y0, *n),
        )
        # Bevel shoulder (SHOULDER_Y -> BEVEL_Y)
        pb0 = _point(t0, _ring_radius(t0, yb), _crown_y(t0, 0.87))
        pb1 = _point(t1, _ring_radius(t1, yb), _crown_y(t1, 0.87))
        nb = _face_normal(p01, pb0, pb1)
        _add_quad(
            verts, tris, p01, pb0, pb1, p11,
            _uv_map(UV_BARREL, s0, tvs), _uv_map(UV_BARREL, s0, tvb),
            _uv_map(UV_BARREL, s1, tvb), _uv_map(UV_BARREL, s1, tvs),
            _v_shade(ys, *nb), _v_shade(yb, *nb), _v_shade(yb, *nb), _v_shade(ys, *nb),
        )

    # Domed top cap (coiled round-bale end texture)
    crown = (0.0, _crown_y(0.0, 0.0), 0.0)
    c_bot_i = _point(0.5 * (a0 + a1), CORE_R, y0)
    for k in range(segs):
        t0, t1 = thetas[k], thetas[k + 1]
        pb0 = _point(t0, _ring_radius(t0, yb), _crown_y(t0, 0.87))
        pb1 = _point(t1, _ring_radius(t1, yb), _crown_y(t1, 0.87))
        u0 = (math.cos(t0) * 0.45 + 0.5, math.sin(t0) * 0.45 + 0.5)
        u1 = (math.cos(t1) * 0.45 + 0.5, math.sin(t1) * 0.45 + 0.5)
        nt = _face_normal(crown, pb1, pb0)
        _add_tri(
            verts, tris, crown, pb1, pb0,
            _uv_map(UV_CAP, 0.5, 0.5), _uv_map(UV_CAP, *u1), _uv_map(UV_CAP, *u0),
            _v_shade(BALE_H, *nt), _v_shade(yb, *nt), _v_shade(yb, *nt),
        )
        # Underside fracture face (at SPLIT_Y, normal -Y)
        b0 = _point(t0, _ring_radius(t0, y0), y0)
        b1 = _point(t1, _ring_radius(t1, y0), y0)
        _add_tri(
            verts, tris, c_bot_i, b0, b1,
            _uv_map(UV_INNER, 0.5, 0.5), _uv_map(UV_INNER, *u0), _uv_map(UV_INNER, *u1),
            _v_shade(y0, 0, -1, 0, inner=True), _v_shade(y0, 0, -1, 0, inner=True),
            _v_shade(y0, 0, -1, 0, inner=True),
        )

    # Radial fracture walls on start (a0) and end (a1)
    for ang, flip in ((a0, False), (a1, True)):
        p_b = _point(ang, _ring_radius(ang, y0), y0)
        p_s = _point(ang, _ring_radius(ang, ys), ys)
        p_t = _point(ang, _ring_radius(ang, yb), _crown_y(ang, 0.87))
        if not flip:
            n = _face_normal(c_bot_i, crown, p_s)
            _add_quad(
                verts, tris, c_bot_i, crown, p_t, p_s,
                _uv_map(UV_INNER, 0.05, 0.95), _uv_map(UV_INNER, 0.05, 0.05),
                _uv_map(UV_INNER, 0.95, 0.08), _uv_map(UV_INNER, 0.95, 0.35),
                _v_shade(y0, *n, inner=True), _v_shade(BALE_H, *n, inner=True),
                _v_shade(yb, *n, inner=True), _v_shade(ys, *n, inner=True),
            )
            _add_tri(
                verts, tris, c_bot_i, p_s, p_b,
                _uv_map(UV_INNER, 0.05, 0.95), _uv_map(UV_INNER, 0.95, 0.35), _uv_map(UV_INNER, 0.95, 0.95),
                _v_shade(y0, *n, inner=True), _v_shade(ys, *n, inner=True), _v_shade(y0, *n, inner=True),
            )
        else:
            n = _face_normal(c_bot_i, p_s, crown)
            _add_quad(
                verts, tris, c_bot_i, p_s, p_t, crown,
                _uv_map(UV_INNER, 0.05, 0.95), _uv_map(UV_INNER, 0.95, 0.35),
                _uv_map(UV_INNER, 0.95, 0.08), _uv_map(UV_INNER, 0.05, 0.05),
                _v_shade(y0, *n, inner=True), _v_shade(ys, *n, inner=True),
                _v_shade(yb, *n, inner=True), _v_shade(BALE_H, *n, inner=True),
            )
            _add_tri(
                verts, tris, c_bot_i, p_b, p_s,
                _uv_map(UV_INNER, 0.05, 0.95), _uv_map(UV_INNER, 0.95, 0.95), _uv_map(UV_INNER, 0.95, 0.35),
                _v_shade(y0, *n, inner=True), _v_shade(y0, *n, inner=True), _v_shade(ys, *n, inner=True),
            )

    mid_a = 0.5 * (a0 + a1)
    pivot = (math.cos(mid_a) * 0.56 * RADIUS, 0.5 * (SPLIT_Y + BALE_H), math.sin(mid_a) * 0.56 * RADIUS)
    return {"kind": "upper", "index": wi, "angle": mid_a, "pivot": pivot, "verts": verts, "tris": tris}


def _build_base_half(hi, segs=6):
    """Low smashed-hay mat half sitting inside the bale footprint at frame 0."""
    verts, tris = [], []
    a0 = hi * math.pi
    a1 = (hi + 1) * math.pi
    thetas = [a0 + (a1 - a0) * k / segs for k in range(segs + 1)]
    r_mat = RADIUS * 0.94
    h_mat = 0.16
    center_top = (0.0, h_mat, 0.0)
    center_bot = (0.0, 0.0, 0.0)
    for k in range(segs):
        t0, t1 = thetas[k], thetas[k + 1]
        rr0 = r_mat * (0.94 + 0.06 * math.sin(3.0 * t0))
        rr1 = r_mat * (0.94 + 0.06 * math.sin(3.0 * t1))
        b0 = _point(t0, rr0, 0.0)
        b1 = _point(t1, rr1, 0.0)
        p0 = _point(t0, rr0 * 0.88, h_mat)
        p1 = _point(t1, rr1 * 0.88, h_mat)
        u0 = (math.cos(t0) * 0.45 + 0.5, math.sin(t0) * 0.45 + 0.5)
        u1 = (math.cos(t1) * 0.45 + 0.5, math.sin(t1) * 0.45 + 0.5)
        # Top cap (spiral/inner hay look)
        nt = _face_normal(center_top, p1, p0)
        _add_tri(
            verts, tris, center_top, p1, p0,
            _uv_map(UV_INNER, 0.5, 0.5), _uv_map(UV_INNER, *u1), _uv_map(UV_INNER, *u0),
            _v_shade(h_mat, *nt, inner=True), _v_shade(h_mat, *nt, inner=True),
            _v_shade(h_mat, *nt, inner=True),
        )
        # Bottom face
        _add_tri(
            verts, tris, center_bot, b0, b1,
            _uv_map(UV_INNER, 0.5, 0.5), _uv_map(UV_INNER, *u0), _uv_map(UV_INNER, *u1),
            _v_shade(0.0, 0, -1, 0, inner=True), _v_shade(0.0, 0, -1, 0, inner=True),
            _v_shade(0.0, 0, -1, 0, inner=True),
        )
        # Sloped outer edge
        ns = _face_normal(b0, p0, p1)
        _add_quad(
            verts, tris, b0, p0, p1, b1,
            _uv_map(UV_INNER, k / segs, 0.9), _uv_map(UV_INNER, k / segs, 0.4),
            _uv_map(UV_INNER, (k + 1) / segs, 0.4), _uv_map(UV_INNER, (k + 1) / segs, 0.9),
            _v_shade(0.0, *ns, inner=True), _v_shade(h_mat, *ns, inner=True),
            _v_shade(h_mat, *ns, inner=True), _v_shade(0.0, *ns, inner=True),
        )
    mid_a = 0.5 * (a0 + a1)
    pivot = (math.cos(mid_a) * 0.35, 0.08, math.sin(mid_a) * 0.35)
    return {"kind": "base", "index": hi, "angle": mid_a, "pivot": pivot, "verts": verts, "tris": tris}


def _build_burst_clump(ci, rng):
    """Irregular low-poly octahedral straw clump hidden inside the bale at frame 0."""
    verts, tris = [], []
    rx = rng.uniform(0.20, 0.34)
    ry = rng.uniform(0.14, 0.24)
    rz = rng.uniform(0.20, 0.34)
    ang = ci * (2.0 * math.pi / 6.0) + rng.uniform(-0.2, 0.2)
    dist = rng.uniform(0.18, 0.45)
    cy = rng.uniform(0.45, 1.20)
    cx = math.cos(ang) * dist
    cz = math.sin(ang) * dist

    # Octahedron corners perturbed slightly
    pts = [
        (0.0, ry * rng.uniform(0.85, 1.15), 0.0),
        (0.0, -ry * rng.uniform(0.85, 1.15), 0.0),
        (rx * rng.uniform(0.85, 1.15), 0.0, 0.0),
        (0.0, 0.0, rz * rng.uniform(0.85, 1.15)),
        (-rx * rng.uniform(0.85, 1.15), 0.0, 0.0),
        (0.0, 0.0, -rz * rng.uniform(0.85, 1.15)),
    ]
    pts = [(p[0] + cx, p[1] + cy, p[2] + cz) for p in pts]
    faces = [
        (0, 3, 2), (0, 4, 3), (0, 5, 4), (0, 2, 5),
        (1, 2, 3), (1, 3, 4), (1, 4, 5), (1, 5, 2),
    ]
    for f in faces:
        a, b, c = pts[f[0]], pts[f[1]], pts[f[2]]
        n = _face_normal(a, b, c)
        sh = _v_shade(cy, *n, inner=True)
        _add_tri(
            verts, tris, a, b, c,
            _uv_map(UV_INNER, 0.20, 0.20),
            _uv_map(UV_INNER, 0.80, 0.22),
            _uv_map(UV_INNER, 0.50, 0.82),
            sh, sh, sh,
        )
    return {"kind": "clump", "index": ci, "angle": ang, "pivot": (cx, cy, cz), "verts": verts, "tris": tris}


def build_chunks():
    """Assemble all chunks in world metres (+X nose, +Y up, +Z right)."""
    rng = np.random.default_rng(1998)
    chunks = []
    # Rotate wedges by pi/4 so split planes face cleanly relative to +X impact.
    for wi in range(4):
        chunks.append(_build_lower_wedge(wi))
    for wi in range(4):
        chunks.append(_build_upper_wedge(wi))
    for hi in range(2):
        chunks.append(_build_base_half(hi))
    for ci in range(6):
        chunks.append(_build_burst_clump(ci, rng))
    return chunks


# ---------------------------------------------------------------------------
# Deterministic directional break-apart animation
# ---------------------------------------------------------------------------

def _animate_chunk_positions(chunk, frame_idx):
    """Return list of world-metre (x, y, z) positions for chunk's vertices at frame_idx."""
    t = (frame_idx / float(FRAMES - 1)) * SECONDS
    base_pts = [v[0] for v in chunk["verts"]]
    if frame_idx == 0:
        return base_pts

    kind = chunk["kind"]
    idx = chunk["index"]
    ang = chunk["angle"]
    px, py, pz = chunk["pivot"]
    out_x, out_z = math.cos(ang), math.sin(ang)

    # Deterministic per-chunk launch params along +X impact direction
    rng = np.random.default_rng(100 + idx * 31 + {"lower": 1, "upper": 2, "base": 3, "clump": 4}[kind] * 7)

    if kind == "base":
        # Flattened hay mat slides forward slightly and spreads sideways
        ease = 1.0 - math.exp(-3.8 * t)
        shift_x = (0.35 + 0.25 * rng.random()) * ease
        shift_z = out_z * (0.28 + 0.16 * rng.random()) * ease
        sy = 1.0 - 0.56 * ease
        sx = 1.0 + 0.28 * ease
        res = []
        for x, y, z in base_pts:
            nx = (x - px) * sx + px + shift_x
            nz = (z - pz) * sx + pz + shift_z
            ny = max(0.0, y * sy)
            res.append((nx, ny, nz))
        return res

    # Ballistic pieces (lower, upper, clump)
    frontness = max(0.0, out_x)  # >0 for chunks facing +X
    if kind == "upper":
        vx = 3.2 + 2.8 * frontness + rng.uniform(-0.3, 0.5)
        vz = out_z * (2.6 + rng.uniform(0.4, 1.4)) + rng.uniform(-0.3, 0.3)
        vy = 2.0 + 1.0 * frontness + rng.uniform(-0.15, 0.45)
        wx = rng.uniform(-3.8, 3.8)
        wy = rng.uniform(-2.6, 2.6)
        wz = rng.uniform(-4.2, 4.2)
        restitution = 0.18
    elif kind == "lower":
        vx = 1.6 + 2.0 * frontness + rng.uniform(-0.2, 0.45)
        vz = out_z * (2.1 + rng.uniform(0.3, 1.2)) + rng.uniform(-0.25, 0.25)
        vy = 1.0 + 0.65 * frontness + rng.uniform(-0.15, 0.3)
        wx = rng.uniform(-2.4, 2.4)
        wy = rng.uniform(-1.8, 1.8)
        wz = rng.uniform(-2.6, 2.6)
        restitution = 0.15
    else:  # clump
        vx = 3.6 + rng.uniform(0.3, 3.0)
        vz = out_z * (2.6 + rng.uniform(0.5, 2.0))
        vy = 2.2 + rng.uniform(0.2, 1.4)
        wx = rng.uniform(-6.0, 6.0)
        wy = rng.uniform(-5.0, 5.0)
        wz = rng.uniform(-6.0, 6.0)
        restitution = 0.20

    # Integrate vertical motion with a single damped bounce around floor height
    min_local_y = min(p[1] - py for p in base_pts)
    floor_y = max(0.08, -min_local_y * 0.55)  # resting center height
    # Simulate in tiny substeps for smooth bounce & horizontal friction
    dt = 0.02
    cx, cy, cz = px, py, pz
    cvx, cvy, cvz = vx, vy, vz
    rx, ry, rz = 0.0, 0.0, 0.0
    cwx, cwy, cwz = wx, wy, wz
    bounced = 0
    elapsed = 0.0
    while elapsed < t:
        step = min(dt, t - elapsed)
        cvy -= GRAVITY * step
        cx += cvx * step
        cy += cvy * step
        cz += cvz * step
        rx += cwx * step
        ry += cwy * step
        rz += cwz * step
        # Gentle air drag
        drag = math.exp(-0.55 * step)
        cvx *= drag
        cvz *= drag
        if cy < floor_y:
            cy = floor_y
            if cvy < -0.45 and bounced < 2:
                cvy = -cvy * restitution
                cvx *= 0.58
                cvz *= 0.58
                cwx *= 0.48
                cwy *= 0.48
                cwz *= 0.48
                bounced += 1
            else:
                cvy = 0.0
                # Strong ground friction once sliding
                fric = math.exp(-6.5 * step)
                cvx *= fric
                cvz *= fric
                cwx *= fric
                cwy *= fric
                cwz *= fric
        elapsed += step

    rot = Euler((rx, ry, rz), "XYZ").to_matrix()
    transformed = []
    min_y = 1e9
    for x, y, z in base_pts:
        rel = Vector((x - px, y - py, z - pz))
        p = rot @ rel
        # Slightly squash settled outer wedges late in the animation so they sit naturally low
        transformed.append((p.x + cx, p.y + cy, p.z + cz))
        if p.y + cy < min_y:
            min_y = p.y + cy

    # Hard clamp against ground plane so zero vertices ever sink below y = 0.
    # Also gently settle bouncing pieces flat onto y = 0 by the end of the animation.
    if min_y < 0.0:
        lift = -min_y
        transformed = [(x, y + lift, z) for x, y, z in transformed]
    elif t > 0.72:
        settle = min(1.0, (t - 0.72) / 0.52)
        settle = settle * settle * (3.0 - 2.0 * settle)
        drop = min_y * settle
        transformed = [(x, max(0.0, y - drop), z) for x, y, z in transformed]
    if t > 0.65 and kind in ("lower", "upper"):
        squash_t = min(1.0, (t - 0.65) / 0.65)
        squash = 1.0 - 0.32 * (squash_t * squash_t * (3.0 - 2.0 * squash_t))
        min_after = min(p[1] for p in transformed)
        transformed = [(x, min_after + (y - min_after) * squash, z) for x, y, z in transformed]

    return transformed


def export_mesh(chunks, out_path):
    """Write nfs3-model 1 file with 36-frame break-apart animation."""
    verts_meta = []  # (u, v, shade)
    tris = []
    chunk_vert_ranges = []
    offset = 0
    for ch in chunks:
        for _, uv, shade in ch["verts"]:
            verts_meta.append((uv[0], uv[1], shade))
        for a, b, c in ch["tris"]:
            tris.append((a + offset, b + offset, c + offset))
        chunk_vert_ranges.append((offset, offset + len(ch["verts"])))
        offset += len(ch["verts"])

    frames_world = []
    for k in range(FRAMES):
        pts = []
        for ch in chunks:
            pts.extend(_animate_chunk_positions(ch, k))
        frames_world.append(pts)

    # Convert world metres (+X nose, +Y up, +Z right) to mesh units (HALF=1.5, HEIGHT=1.6)
    def unit(p):
        return (p[0] / HALF, p[1] / HEIGHT, p[2] / HALF)

    lines = [
        "nfs3-model 1",
        "# Cylindrical haystack (R=1.20 m, H=1.75 m), 1.4 s break-apart: tools/make_haystack.py",
    ]
    for (u, v, shade), p in zip(verts_meta, frames_world[0]):
        ux, uy, uz = unit(p)
        lines.append("v %.4f %.4f %.4f %.4f %.4f %.3f" % (ux, uy, uz, u, v, shade))
    for a, b, c in tris:
        lines.append("t %d %d %d 0" % (a, b, c))
    lines.append("anim %d %.3f" % (FRAMES, SECONDS))
    for k, pts in enumerate(frames_world):
        lines.append("frame %d" % k)
        for p in pts:
            lines.append("p %.4f %.4f %.4f" % unit(p))

    with open(out_path, "w") as f:
        f.write("\n".join(lines) + "\n")

    print(f"haystack.mesh: {len(verts_meta)} corners, {len(tris)} triangles, "
          f"{FRAMES} frames over {SECONDS:.1f} s -> {out_path}")
    return verts_meta, tris, frames_world


# ---------------------------------------------------------------------------
# Blender preview rendering (EEVEE, optional --preview DIR)
# ---------------------------------------------------------------------------

def _to_blender(p):
    # Mesh/world (x nose, y up, z right) -> Blender (x forward, y=-z, z=y up)
    return (p[0], -p[2], p[1])


def _make_blender_object(name, verts_meta, tris, frame_pts, image):
    bm_verts = [_to_blender(p) for p in frame_pts]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(bm_verts, [], tris)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            vi = mesh.loops[li].vertex_index
            u, v, _ = verts_meta[vi]
            # Blender UV origin is bottom-left; our UVs are top-down PNG
            uv_layer.data[li].uv = (u, 1.0 - v)
    mesh.update()

    mat = bpy.data.materials.new(name + "_mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.92
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.12
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    mesh.materials.append(mat)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _setup_preview_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    world = bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.58, 0.72, 0.88, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    # Ground plane
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(2.0, 0.0, 0.0))
    ground = bpy.context.active_object
    gmat = bpy.data.materials.new("Ground")
    gmat.use_nodes = True
    gbsdf = gmat.node_tree.nodes.get("Principled BSDF")
    if gbsdf:
        gbsdf.inputs["Base Color"].default_value = (0.28, 0.34, 0.21, 1.0)
        gbsdf.inputs["Roughness"].default_value = 0.95
    ground.data.materials.append(gmat)

    # Daylight sun + soft fill
    sun_data = bpy.data.lights.new("Sun", type="SUN")
    sun_data.energy = 3.2
    sun = bpy.data.objects.new("Sun", sun_data)
    sun.rotation_euler = (math.radians(48), math.radians(18), math.radians(-38))
    scene.collection.objects.link(sun)

    fill_data = bpy.data.lights.new("Fill", type="AREA")
    fill_data.energy = 90.0
    fill_data.size = 6.0
    fill = bpy.data.objects.new("Fill", fill_data)
    fill.location = (-4.0, 4.0, 4.0)
    fill.rotation_euler = (math.radians(52), 0.0, math.radians(-135))
    scene.collection.objects.link(fill)

    cam_data = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return scene, cam


def _aim_camera(cam, loc, target, lens=38.0):
    cam.location = Vector(loc)
    direction = Vector(target) - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens


def _render_to_array(scene, path, w, h):
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.resolution_percentage = 100
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(path, check_existing=False)
    arr = np.empty(w * h * 4, dtype=np.float32)
    im.pixels.foreach_get(arr)
    bpy.data.images.remove(im)
    return arr.reshape((h, w, 4))


def _save_array_png(arr, path):
    h, w, _ = arr.shape
    im = bpy.data.images.new("_tmp_sheet", w, h, alpha=True)
    im.pixels.foreach_set(arr.ravel())
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)


def render_previews(preview_dir, png_path, verts_meta, tris, frames_world):
    os.makedirs(preview_dir, exist_ok=True)
    scene, cam = _setup_preview_scene()
    img = bpy.data.images.load(png_path, check_existing=False)

    # 1. Intact side-by-side: 3/4 view + high top-angle view
    obj = _make_blender_object("HaystackPreview", verts_meta, tris, frames_world[0], img)
    w, h = 512, 384
    _aim_camera(cam, (3.4, -3.6, 2.2), (0.0, 0.0, 0.88), lens=42.0)
    a34 = _render_to_array(scene, os.path.join(preview_dir, "_tmp_34.png"), w, h)
    _aim_camera(cam, (2.2, -2.2, 4.1), (0.0, 0.0, 0.72), lens=40.0)
    atop = _render_to_array(scene, os.path.join(preview_dir, "_tmp_top.png"), w, h)

    sep = np.ones((h, 6, 4), dtype=np.float32) * np.array([0.12, 0.13, 0.15, 1.0], dtype=np.float32)
    intact_sheet = np.concatenate([a34, sep, atop], axis=1)
    intact_path = os.path.join(preview_dir, "haystack_intact.png")
    _save_array_png(intact_sheet, intact_path)

    # 2. Break-apart storyboard strip: t = 0.0, 0.16, 0.40, 0.84, 1.40 s
    sample_frames = [0, 4, 10, 21, FRAMES - 1]
    sw, sh = 384, 288
    _aim_camera(cam, (2.6, -7.8, 3.0), (2.2, 0.0, 0.85), lens=32.0)
    panels = []
    for k in sample_frames:
        # Update mesh vertices in place for frame k
        for vi, p in enumerate(frames_world[k]):
            obj.data.vertices[vi].co = _to_blender(p)
        obj.data.update()
        panels.append(_render_to_array(scene, os.path.join(preview_dir, f"_tmp_f{k}.png"), sw, sh))

    psep = np.ones((sh, 4, 4), dtype=np.float32) * np.array([0.12, 0.13, 0.15, 1.0], dtype=np.float32)
    row = []
    for idx, p in enumerate(panels):
        if idx:
            row.append(psep)
        row.append(p)
    strip_sheet = np.concatenate(row, axis=1)
    strip_path = os.path.join(preview_dir, "haystack_break_strip.png")
    _save_array_png(strip_sheet, strip_path)

    # Clean up temporary per-panel files
    for name in ["_tmp_34.png", "_tmp_top.png"] + [f"_tmp_f{k}.png" for k in sample_frames]:
        p = os.path.join(preview_dir, name)
        if os.path.exists(p):
            os.remove(p)

    print(f"previews saved: {intact_path}, {strip_path}")


def main():
    preview_dir = parse_args()
    os.makedirs(OUT, exist_ok=True)
    png_path = os.path.join(OUT, "haystack.png")
    mesh_path = os.path.join(OUT, "haystack.mesh")

    generate_hay_texture(png_path)
    chunks = build_chunks()
    verts_meta, tris, frames_world = export_mesh(chunks, mesh_path)

    if preview_dir:
        render_previews(preview_dir, png_path, verts_meta, tris, frames_world)


if __name__ == "__main__":
    main()
