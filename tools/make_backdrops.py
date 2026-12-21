#!/usr/bin/env python3
"""Generate high-resolution 3-layer parallax horizon backdrops from NFS3 tracks.

Reads original 8 horizon tiles from gamedata/tracks/trk00N/trNN0.qfs (read-only)
and Mirror Flag from 3tr0N.hrz, then synthesizes 4096x512 RGBA8 color layers,
2048x256 RGB8 normal/AO maps, optional emissive night-light maps, and
assets/backdrops/backdrops.txt using CC0 2K photographic textures from
assets/textures/.

Usage:
    python3 tools/make_backdrops.py
"""
import glob
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.ndimage import gaussian_filter, gaussian_filter1d, maximum_filter1d, minimum_filter1d

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import export_textures as et  # noqa: E402

TEX_DIR = os.path.join(REPO, "assets", "textures")
OUT_DIR = os.path.join(REPO, "assets", "backdrops")
PREVIEW_DIR = "/tmp/backdrop_inspect"

W, H = 4096, 512
NW, NH = 2048, 256

# Per-track extra radii beyond track bounding radius (far, mid, near),
# base aerial-perspective haze weights, vertical offsets, and emissive mask.
TRACK_CONFIG = {
    0: dict(name="Hometown",       radii=(3200, 1550, 720), haze=(0.24, 0.13, 0.05), voff=(0.00, 0.00, 0.00), emask=0b010),
    1: dict(name="Redrock Ridge",  radii=(3400, 1650, 760), haze=(0.26, 0.12, 0.04), voff=(0.00, 0.00, 0.00), emask=0b000),
    3: dict(name="Rocky Pass",     radii=(3600, 1750, 820), haze=(0.30, 0.15, 0.06), voff=(0.00, 0.00, 0.00), emask=0b000),
    4: dict(name="Country Woods",  radii=(3200, 1550, 720), haze=(0.28, 0.15, 0.06), voff=(0.00, 0.00, 0.00), emask=0b010),
    5: dict(name="Lost Canyons",   radii=(3400, 1650, 760), haze=(0.25, 0.12, 0.04), voff=(0.00, 0.00, 0.00), emask=0b000),
    7: dict(name="The Summit",     radii=(3800, 1850, 860), haze=(0.32, 0.16, 0.06), voff=(0.00, 0.00, 0.00), emask=0b000),
    8: dict(name="Empire City",    radii=(3400, 1650, 820), haze=(0.26, 0.12, 0.04), voff=(0.00, 0.00, 0.00), emask=0b111),
}


def load_tex(filename, tw=1024, th=512):
    """Load a CC0 texture as float32 RGB [0,1] made horizontally seamless."""
    path = os.path.join(TEX_DIR, filename)
    im = Image.open(path).convert("RGB").resize((tw, th), Image.LANCZOS)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    # Cross-fade horizontal edges so tiling modulo tw is completely seamless.
    blend = max(16, tw // 10)
    t = np.linspace(0.0, 1.0, blend, dtype=np.float32)
    t = t * t * (3.0 - 2.0 * t)
    shifted = np.roll(arr, tw // 2, axis=1)
    out = arr.copy()
    mask = np.zeros(tw, dtype=np.float32)
    mask[:blend] = 1.0 - t
    mask[-blend:] = t
    # Actually better: mirror-free periodic blend at seam center using half-rolled copy.
    wgt = np.maximum(np.sin(np.linspace(0.0, np.pi, tw, dtype=np.float32)), 0.0) ** 0.5
    wgt = np.clip((wgt - 0.15) / 0.85, 0.0, 1.0)[None, :, None]
    out = arr * wgt + shifted * (1.0 - wgt)
    return out


def tile_tex(tex, out_w=W, out_h=H, scale_x=1.0, scale_y=1.0, shift_x=0, shift_y=0):
    """Tile texture seamlessly across (out_h, out_w)."""
    th, tw, _ = tex.shape
    xs = (np.arange(out_w, dtype=np.float32) * scale_x + shift_x) % tw
    ys = (np.arange(out_h, dtype=np.float32) * scale_y + shift_y) % th
    ix0 = np.floor(xs).astype(np.int32)
    iy0 = np.floor(ys).astype(np.int32)
    ix1 = (ix0 + 1) % tw
    iy1 = (iy0 + 1) % th
    fx = (xs - ix0)[None, :, None]
    fy = (ys - iy0)[:, None, None]
    top = tex[iy0][:, ix0] * (1.0 - fx) + tex[iy0][:, ix1] * fx
    bot = tex[iy1][:, ix0] * (1.0 - fx) + tex[iy1][:, ix1] * fx
    return top * (1.0 - fy) + bot * fy


def periodic_fbm1d(n, octaves, seed=0):
    """Seamless 1D fractal Brownian motion wrapped over [0, n)."""
    rng = np.random.default_rng(seed)
    acc = np.zeros(n, dtype=np.float32)
    amp_sum = 0.0
    for freq, amp in octaves:
        pts = rng.standard_normal(freq).astype(np.float32)
        xs = np.linspace(0.0, freq, n, endpoint=False, dtype=np.float32)
        i0 = np.floor(xs).astype(np.int32)
        i1 = (i0 + 1) % freq
        f = xs - i0
        f = f * f * (3.0 - 2.0 * f)
        acc += (pts[i0] * (1.0 - f) + pts[i1] * f) * amp
        amp_sum += amp
    return acc / max(amp_sum, 1e-6)


def periodic_fbm2d(h, w, octaves, seed=0):
    """Seamless horizontal (periodic X) 2D FBM."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    amp_sum = 0.0
    for fy, fx, amp in octaves:
        grid = rng.standard_normal((fy, fx)).astype(np.float32)
        xs = np.linspace(0.0, fx, w, endpoint=False, dtype=np.float32)
        ys = np.linspace(0.0, fy, h, endpoint=False, dtype=np.float32)
        ix0 = np.floor(xs).astype(np.int32)
        ix1 = (ix0 + 1) % fx
        iy0 = np.floor(ys).astype(np.int32)
        iy1 = np.minimum(iy0 + 1, fy - 1)
        tx = (xs - ix0)[None, :]
        tx = tx * tx * (3.0 - 2.0 * tx)
        ty = (ys - iy0)[:, None]
        ty = ty * ty * (3.0 - 2.0 * ty)
        top = grid[iy0][:, ix0] * (1.0 - tx) + grid[iy0][:, ix1] * tx
        bot = grid[iy1][:, ix0] * (1.0 - tx) + grid[iy1][:, ix1] * tx
        acc += (top * (1.0 - ty) + bot * ty) * amp
        amp_sum += amp
    return acc / max(amp_sum, 1e-6)


def read_mirror_flag(track_id):
    hrz_files = sorted(glob.glob(os.path.join(REPO, f"gamedata/tracks/trk00{track_id}/*0.hrz")))
    if not hrz_files:
        return 1
    lines = [l.strip() for l in open(hrz_files[0], "r", errors="ignore")]
    for idx, l in enumerate(lines):
        if "mirror flag" in l.lower() and idx + 1 < len(lines):
            return int(lines[idx + 1].split(",")[0].strip())
    return 1


def load_original_panorama(track_id, suffix="0.qfs"):
    """Return (16-segment RGBA uint8 array, mirror_flag)."""
    qfs_files = sorted(glob.glob(os.path.join(REPO, f"gamedata/tracks/trk00{track_id}/tr*{suffix}")))
    if not qfs_files:
        raise FileNotFoundError(f"Missing QFS for trk00{track_id}")
    data, recs = et.fsh(open(qfs_files[0], "rb").read())
    tiles = []
    for k in range(8):
        _, _, _, _, off = recs[k]
        nxt_end = recs[k + 1][4] if k + 1 < len(recs) else len(data)
        im = et.picture(data, off, nxt_end).convert("RGBA")
        tiles.append(im)
    mirror = read_mirror_flag(track_id)
    if mirror:
        seq = tiles + [t.transpose(Image.FLIP_LEFT_RIGHT) for t in reversed(tiles)]
    else:
        seq = tiles + tiles
    tw, th = tiles[0].size
    pano = Image.new("RGBA", (tw * 16, th), (0, 0, 0, 0))
    for i, im in enumerate(seq):
        pano.paste(im, (i * tw, 0))
    return np.asarray(pano, dtype=np.uint8), mirror


def extract_skyline(rgba, alpha_thresh=110):
    """Return normalized column-wise skyline y in [0, 1] (0=top, 1=bottom)."""
    h, w, _ = rgba.shape
    mask = rgba[:, :, 3] > alpha_thresh
    y = np.full(w, 1.0, dtype=np.float32)
    for x in range(w):
        idx = np.nonzero(mask[:, x])[0]
        if len(idx) > 0:
            y[x] = float(idx[0]) / float(h)
    return y


def inpaint_upsample_rgb(rgba, out_w=W, out_h=H):
    """Fill transparent sky pixels with nearest land color below, then smoothly upsample."""
    h, w, _ = rgba.shape
    rgb = rgba[:, :, :3].astype(np.float32) / 255.0
    alpha = (rgba[:, :, 3] > 110).astype(np.float32)
    # Fill vertically downward/upward from nearest valid land pixel per column
    filled = rgb.copy()
    for x in range(w):
        valid = np.nonzero(alpha[:, x] > 0.5)[0]
        if len(valid) == 0:
            filled[:, x] = np.array([0.35, 0.35, 0.35], dtype=np.float32)
            continue
        first_v = valid[0]
        last_v = valid[-1]
        if first_v > 0:
            filled[:first_v, x] = rgb[first_v, x]
        if last_v < h - 1:
            filled[last_v + 1:, x] = rgb[last_v, x]
        # Fill any small internal holes
        for y in range(first_v + 1, last_v):
            if alpha[y, x] < 0.5:
                filled[y, x] = filled[y - 1, x]
    # Periodic horizontal Gaussian blur slightly to remove pixel blocks before resize
    for c in range(3):
        filled[:, :, c] = gaussian_filter(filled[:, :, c], sigma=(0.8, 1.0), mode=("nearest", "wrap"))
    # Upsample smoothly with wrapping along X
    im = Image.fromarray(np.clip(filled * 255.0, 0, 255).astype(np.uint8), "RGB")
    big = im.resize((out_w, out_h), Image.BICUBIC)
    out = np.asarray(big, dtype=np.float32) / 255.0
    return out


def resample_skyline(y_small, out_w=W, smooth_sigma=14.0):
    """Upsample 1D skyline curve periodically to out_w with Gaussian smoothing."""
    n = len(y_small)
    xs = np.linspace(0.0, n, out_w, endpoint=False, dtype=np.float32)
    i0 = np.floor(xs).astype(np.int32)
    i1 = (i0 + 1) % n
    f = xs - i0
    up = y_small[i0] * (1.0 - f) + y_small[i1] * f
    if smooth_sigma > 0.0:
        up = gaussian_filter1d(up, sigma=smooth_sigma, mode="wrap")
    return up.astype(np.float32)


def make_alpha_from_skyline(y_curve, h=H, feather_px=1.8):
    """Create crisp anti-aliased layer alpha mask (1 below y_curve, 0 above)."""
    yy = (np.arange(h, dtype=np.float32) / float(h))[:, None]
    edge = (yy - y_curve[None, :]) * float(h)
    return np.clip(edge / feather_px + 0.5, 0.0, 1.0)


def conifer_profile(w, seed=0, crown_height_px=26.0):
    """Periodic jagged conifer/pine treeline displacement in normalized height."""
    rng = np.random.default_rng(seed)
    n_trees = w // 11
    pos = np.linspace(0.0, w, n_trees, endpoint=False) + rng.uniform(-3.0, 3.0, n_trees)
    heights = rng.uniform(0.45, 1.0, n_trees) * crown_height_px
    widths = rng.uniform(3.2, 6.8, n_trees)
    prof = np.zeros(w, dtype=np.float32)
    xs = np.arange(w, dtype=np.float32)
    for px, ph, pw in zip(pos, heights, widths):
        d = np.abs(xs - px)
        d = np.minimum(d, w - d)
        mask = d < pw * 1.4
        if np.any(mask):
            # Sharp triangular spruce crown with slight tier notches
            u = d[mask] / pw
            cone = np.clip(1.0 - u, 0.0, 1.0) ** 0.85
            bough = 1.0 - 0.14 * np.abs(np.sin(u * 9.0))
            prof[mask] = np.maximum(prof[mask], ph * cone * bough)
    # Add fine needle noise
    prof += (periodic_fbm1d(w, [(256, 1.0), (512, 0.6)], seed=seed + 99) * 0.5 + 0.5) * 3.0
    return prof / float(H)


def broadleaf_profile(w, seed=0, crown_height_px=20.0):
    """Periodic rounded deciduous leafy tree canopy displacement."""
    rng = np.random.default_rng(seed)
    n_trees = w // 18
    pos = np.linspace(0.0, w, n_trees, endpoint=False) + rng.uniform(-6.0, 6.0, n_trees)
    heights = rng.uniform(0.5, 1.0, n_trees) * crown_height_px
    widths = rng.uniform(8.0, 16.0, n_trees)
    prof = np.zeros(w, dtype=np.float32)
    xs = np.arange(w, dtype=np.float32)
    for px, ph, pw in zip(pos, heights, widths):
        d = np.abs(xs - px)
        d = np.minimum(d, w - d)
        mask = d < pw
        if np.any(mask):
            u = d[mask] / pw
            dome = np.sqrt(np.clip(1.0 - u * u, 0.0, 1.0))
            prof[mask] = np.maximum(prof[mask], ph * dome)
    prof += periodic_fbm1d(w, [(192, 1.0), (384, 0.7), (768, 0.45)], seed=seed + 77) * 4.5
    return np.maximum(prof, 0.0) / float(H)


def luma(rgb):
    return rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114


def detail_transfer(base_rgb, photo_rgb, strength=0.65, low_sigma=10.0):
    """Transfer photographic high/mid frequency texture detail onto base_rgb."""
    p_luma = luma(photo_rgb)
    p_low = gaussian_filter(p_luma, sigma=low_sigma, mode=("nearest", "wrap"))
    p_hi = (p_luma - p_low) / np.maximum(p_low, 0.22)
    # Also gentle color variation from photo around its local mean
    p_ratio = np.clip(1.0 + p_hi * strength, 0.38, 1.75)[:, :, None]
    out = base_rgb * p_ratio
    # Subtle micro-hue richness
    p_col_mean = gaussian_filter(photo_rgb, sigma=(low_sigma, low_sigma, 0.0), mode=("nearest", "wrap", "nearest"))
    p_chroma = photo_rgb - p_col_mean
    out += p_chroma * (strength * 0.28)
    return np.clip(out, 0.0, 1.0)


def compute_normal_ao(height_field, alpha, nx_scale=6.0, ny_scale=3.0, ao_strength=0.45, upward_bias=0.35):
    """Compute half-res (NH x NW) RGB8 normal/AO map from full-res height field."""
    hf = gaussian_filter(height_field.astype(np.float32), sigma=(1.2, 1.4), mode=("nearest", "wrap"))
    dx = (np.roll(hf, -1, axis=1) - np.roll(hf, 1, axis=1)) * 0.5
    dy = np.zeros_like(hf)
    dy[1:-1] = (hf[2:] - hf[:-2]) * 0.5
    # Cylinder tangent frame:
    # dx > 0 (height rises right) => surface normal tilts left (nx < 0)
    # dy > 0 (height rises downward) => surface normal tilts up (ny > 0)
    nx = np.clip(-dx * nx_scale, -0.92, 0.92)
    ny = np.clip(dy * ny_scale + upward_bias, 0.0, 0.92)
    # Ambient occlusion: compare local height against blurred neighbourhood
    macro = gaussian_filter(hf, sigma=(10.0, 14.0), mode=("nearest", "wrap"))
    cavity = np.clip((hf - macro) * 5.0, -1.0, 1.0)
    # Darken near base slightly
    yy = np.linspace(0.0, 1.0, hf.shape[0], dtype=np.float32)[:, None]
    ao = np.clip(0.84 + cavity * ao_strength * 0.45 - 0.22 * (yy ** 1.8), 0.32, 1.0)
    # Downsample cleanly to NW x NH
    packed = np.stack([nx * 0.5 + 0.5, ny, ao], axis=-1)
    im = Image.fromarray(np.clip(packed * 255.0, 0, 255).astype(np.uint8), "RGB")
    im = im.resize((NW, NH), Image.LANCZOS)
    return np.asarray(im, dtype=np.uint8)


def save_layer(track_id, layer_idx, rgb, alpha, nrm_u8):
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(rgb * 255.0, 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(rgba, "RGBA").save(os.path.join(OUT_DIR, f"trk00{track_id}_layer{layer_idx}.png"), optimize=False)
    Image.fromarray(nrm_u8, "RGB").save(os.path.join(OUT_DIR, f"trk00{track_id}_layer{layer_idx}_nrm.png"), optimize=False)


def draw_village_houses(rgb, emissive, base_rgb, y_sky, seed=0, winter=False):
    """Paint crisp subtle farmhouse/barn silhouettes & tiny night windows along mid valley."""
    rng = np.random.default_rng(seed)
    h, w, _ = rgb.shape
    # Detect bright neutral/white/roof pixels in the original upsampled panorama
    lum = luma(base_rgb)
    sat = np.max(base_rgb, axis=2) - np.min(base_rgb, axis=2)
    yy = (np.arange(h, dtype=np.float32) / h)[:, None]
    # Look for original village zone (bright low-sat clusters in lower half)
    if winter:
        # In Country Woods the snow itself is bright; place village at the known cluster
        # positions seen in tiles 5..6 (and mirrored 9..10) around x in [0.28..0.44] & [0.56..0.72]
        cand = np.zeros(w, dtype=np.float32)
        for cx in (0.31, 0.34, 0.37, 0.40, 0.60, 0.63, 0.66, 0.69):
            dist = np.abs(np.arange(w) / w - cx)
            dist = np.minimum(dist, 1.0 - dist)
            cand += np.exp(-(dist / 0.014) ** 2)
    else:
        mask = ((lum > 0.56) & (sat < 0.22) & (yy > 0.48) & (yy < 0.86)).astype(np.float32)
        cand = gaussian_filter1d(mask.sum(axis=0), sigma=10.0, mode="wrap")
    threshold = max(0.35 if winter else 1.2, cand.max() * 0.22)
    xs_valid = np.nonzero(cand > threshold)[0]
    if len(xs_valid) == 0:
        return
    im_rgb = Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), "RGB")
    dr = ImageDraw.Draw(im_rgb)
    im_em = Image.fromarray(np.clip(emissive * 255.0, 0, 255).astype(np.uint8), "RGB")
    de = ImageDraw.Draw(im_em)
    # Place ~24 small realistic farmhouses/barns across detected clusters
    placed = []
    for _ in range(90):
        x = int(rng.choice(xs_valid))
        if any(min(abs(x - px), w - abs(x - px)) < 26 for px in placed):
            continue
        placed.append(x)
        bw = int(rng.integers(14, 34))
        bh = int(rng.integers(8, 16))
        by = int(np.clip((y_sky[x] + rng.uniform(0.14, 0.24)) * h, h * 0.58, h * 0.80))
        wall = (212, 206, 194) if winter else (222, 214, 198)
        if rng.random() < 0.25:
            wall = (145, 78, 62)  # classic red barn
        roof = (232, 238, 245) if winter else (88, 72, 62)
        if winter and rng.random() < 0.35:
            roof = (110, 118, 128)
        # Body
        dr.rectangle([x - bw // 2, by - bh, x + bw // 2, by], fill=wall)
        # Pitched roof
        dr.polygon([
            (x - bw // 2 - 2, by - bh),
            (x, by - bh - max(5, bh // 2)),
            (x + bw // 2 + 2, by - bh),
        ], fill=roof)
        # Warm glowing windows (subtle pinpricks for night)
        for wx in range(x - bw // 2 + 3, x + bw // 2 - 2, 6):
            if rng.random() < 0.72:
                wy = by - bh // 2 - 1
                col = (255, int(rng.integers(185, 220)), int(rng.integers(95, 130)))
                de.rectangle([wx, wy, wx + 2, wy + 2], fill=col)
                dr.rectangle([wx, wy, wx + 2, wy + 2], fill=(64, 70, 78))
    rgb[:] = np.asarray(im_rgb, dtype=np.float32) / 255.0
    emissive[:] = np.asarray(im_em, dtype=np.float32) / 255.0


def build_hometown_or_country(track_id, tex, winter=False):
    """trk000 (Hometown autumn hills + village) or trk004 (Country Woods winter hills + village)."""
    pano, _ = load_original_panorama(track_id)
    y_orig = extract_skyline(pano)
    y0 = resample_skyline(y_orig, W, smooth_sigma=20.0)
    base = inpaint_upsample_rgb(pano, W, H)

    # Layer 0: Far rolling hills matching original skyline
    y0_jagged = y0 + periodic_fbm1d(W, [(48, 0.5), (128, 0.3), (256, 0.15)], seed=10 + track_id) * 0.008
    if winter:
        y0_jagged -= conifer_profile(W, seed=401, crown_height_px=7.0)
    else:
        y0_jagged -= broadleaf_profile(W, seed=101, crown_height_px=8.0)
    y0_jagged = np.clip(y0_jagged, 0.04, 0.90)
    a0 = make_alpha_from_skyline(y0_jagged, H, feather_px=1.8)

    if winter:
        t_snow = tile_tex(tex["snow"], scale_x=0.8, scale_y=0.9, shift_x=100)
        t_rock = tile_tex(tex["rock"], scale_x=1.2, scale_y=1.1, shift_x=310)
        t_grass = tile_tex(tex["grass"], scale_x=1.6, scale_y=1.4, shift_x=70)
        # Keep faithful bright snowy upper slopes with subtle blue-grey pine mottling
        mottle = np.clip(periodic_fbm2d(H, W, [(6, 24, 1.0), (14, 56, 0.6), (28, 112, 0.35)], seed=44) * 0.65 + 0.45, 0.0, 1.0)
        snow_col = np.array([0.84, 0.89, 0.94], dtype=np.float32) * (0.90 + 0.15 * luma(t_snow)[:, :, None])
        pine_col = np.array([0.19, 0.27, 0.33], dtype=np.float32) * (0.65 + 0.70 * luma(t_grass)[:, :, None])
        # Blend guided by original luminance so snow patches & dark woods stay exact
        orig_lum = np.clip((luma(base) - 0.18) / 0.52, 0.0, 1.0)[:, :, None]
        rgb0 = pine_col * (1.0 - orig_lum) + snow_col * orig_lum
        rgb0 = detail_transfer(rgb0, t_snow, strength=0.55, low_sigma=9.0)
        rgb0 = detail_transfer(rgb0, t_rock, strength=0.22, low_sigma=14.0)
        # Gently warm-neutralize overly cyan tint so ToD light colors it naturally
        rgb0 = rgb0 * 0.78 + np.array([0.78, 0.80, 0.83]) * (luma(rgb0)[:, :, None] * 0.22)
        h0 = (1.0 - (np.arange(H)[:, None] / H)) * 0.55 + luma(rgb0) * 0.28 + mottle * 0.22
        nrm0 = compute_normal_ao(h0, a0, nx_scale=7.0, ny_scale=3.2, ao_strength=0.45, upward_bias=0.38)
    else:
        t_leaves = tile_tex(tex["leaves"], scale_x=1.8, scale_y=1.8, shift_x=50)
        t_grass = tile_tex(tex["grass"], scale_x=1.5, scale_y=1.3, shift_x=290)
        t_sparse = tile_tex(tex["sparse"], scale_x=1.4, scale_y=1.3, shift_x=640)
        # Transfer original warm green/ochre/rust autumn hill palette
        forest = detail_transfer(base, t_grass, strength=0.58, low_sigma=10.0)
        autumn = detail_transfer(forest, t_leaves, strength=0.46, low_sigma=7.0)
        patch = np.clip(periodic_fbm2d(H, W, [(6, 20, 1.0), (14, 48, 0.65)], seed=17) * 0.5 + 0.5, 0.0, 1.0)[:, :, None]
        rgb0 = forest * (0.45 + 0.55 * (1.0 - patch)) + autumn * (0.55 * patch)
        rgb0 = detail_transfer(rgb0, t_sparse, strength=0.22, low_sigma=15.0)
        # Slightly richer earthy saturation so hills look lush in sun & deep at night
        lum0 = luma(rgb0)[:, :, None]
        rgb0 = np.clip(lum0 + (rgb0 - lum0) * 1.15, 0.0, 1.0)
        h0 = (1.0 - (np.arange(H)[:, None] / H)) * 0.45 + luma(t_grass) * 0.25 + periodic_fbm2d(H, W, [(8, 28, 1.0), (16, 64, 0.5)], seed=19) * 0.20
        nrm0 = compute_normal_ao(h0, a0, nx_scale=7.5, ny_scale=3.0, ao_strength=0.48, upward_bias=0.35)

    save_layer(track_id, 0, rgb0, a0, nrm0)

    # Layer 1: Mid rolling slope + distant village farmhouses + subtle emissive lights
    undul1 = periodic_fbm1d(W, [(12, 1.0), (28, 0.45), (64, 0.22)], seed=100 + track_id) * 0.065
    y1 = np.clip(0.56 + (y0 - y0.mean()) * 0.35 + undul1, 0.38, 0.74)
    if winter:
        y1 -= conifer_profile(W, seed=402, crown_height_px=13.0)
    else:
        y1 -= broadleaf_profile(W, seed=102, crown_height_px=12.0)
    a1 = make_alpha_from_skyline(y1, H, feather_px=1.6)
    if winter:
        rgb1 = detail_transfer(
            base * 0.72 + np.array([0.52, 0.58, 0.64]) * 0.28,
            tile_tex(tex["snow"], scale_x=1.4, scale_y=1.2, shift_x=730),
            strength=0.50, low_sigma=8.0,
        )
        # Keep darker frosted evergreen band along mid/lower ridge
        yy = (np.arange(H, dtype=np.float32) / H)[:, None]
        dark_band = np.clip((yy - (y1[None, :] + 0.03)) / 0.14, 0.0, 1.0)[:, :, None]
        pine1 = np.array([0.16, 0.22, 0.27], dtype=np.float32) * (0.6 + 0.8 * luma(tile_tex(tex["grass"], scale_x=2.2, scale_y=2.0, shift_x=410))[:, :, None])
        rgb1 = rgb1 * (1.0 - 0.55 * dark_band) + pine1 * (0.55 * dark_band)
        rgb1 = np.clip(rgb1, 0.0, 1.0)
    else:
        t_grass1 = tile_tex(tex["grass"], scale_x=2.1, scale_y=1.8, shift_x=1200)
        t_leaves1 = tile_tex(tex["leaves"], scale_x=2.4, scale_y=2.0, shift_x=880)
        # Open meadow/pasture strip with autumn hedgerows
        mid_base = np.clip(base * 0.88 + np.array([0.04, 0.03, -0.01]), 0.0, 1.0)
        rgb1 = detail_transfer(mid_base, t_grass1, strength=0.62, low_sigma=8.0)
        hedges = np.clip(periodic_fbm2d(H, W, [(10, 40, 1.0), (22, 88, 0.5)], seed=25) * 0.8 + 0.3, 0.0, 1.0)[:, :, None]
        rgb1 = rgb1 * (1.0 - 0.35 * hedges) + detail_transfer(mid_base * 0.82, t_leaves1, strength=0.65, low_sigma=6.0) * (0.35 * hedges)
    emissive = np.zeros((H, W, 3), dtype=np.float32)
    draw_village_houses(rgb1, emissive, base, y1, seed=200 + track_id, winter=winter)
    h1 = luma(rgb1) * 0.35 + periodic_fbm2d(H, W, [(10, 32, 1.0), (24, 72, 0.55)], seed=31 + track_id) * 0.22
    nrm1 = compute_normal_ao(h1, a1, nx_scale=6.5, ny_scale=2.8, ao_strength=0.45, upward_bias=0.35)
    save_layer(track_id, 1, rgb1, a1, nrm1)

    em_im = Image.fromarray(np.clip(emissive * 255.0, 0, 255).astype(np.uint8), "RGB")
    em_im = em_im.resize((NW, NH), Image.BILINEAR)
    # Boost slightly so tiny window dots survive bilinear filtering cleanly
    em_arr = np.clip(np.asarray(em_im, dtype=np.float32) * 1.4, 0, 255).astype(np.uint8)
    Image.fromarray(em_arr, "RGB").save(os.path.join(OUT_DIR, f"trk00{track_id}_emissive.png"))

    # Layer 2: Near treeline / woodland foreground
    undul2 = periodic_fbm1d(W, [(16, 1.0), (40, 0.5)], seed=300 + track_id) * 0.055
    y2 = np.clip(0.75 + undul2, 0.62, 0.87)
    if winter:
        y2 -= conifer_profile(W, seed=403, crown_height_px=28.0)
        t_near = tile_tex(tex["grass"], scale_x=3.0, scale_y=2.6, shift_x=1750)
        t_snow2 = tile_tex(tex["snow"], scale_x=2.0, scale_y=1.8, shift_x=1500)
        rgb2 = np.array([0.11, 0.16, 0.21], dtype=np.float32) * (0.55 + 0.90 * luma(t_near)[:, :, None])
        # Frost tips near canopy top
        yy = (np.arange(H, dtype=np.float32) / H)[:, None]
        frost = np.clip(1.0 - (yy - y2[None, :]) / 0.06, 0.0, 1.0)
        frost *= np.clip(periodic_fbm2d(H, W, [(16, 64, 1.0)], seed=408) * 0.7 + 0.4, 0.0, 1.0)
        rgb2 = rgb2 * (1.0 - frost[:, :, None] * 0.52) + t_snow2 * (frost[:, :, None] * 0.52)
    else:
        y2 -= broadleaf_profile(W, seed=103, crown_height_px=26.0)
        t_near = tile_tex(tex["leaves"], scale_x=1.45, scale_y=1.35, shift_x=1800)
        t_near2 = tile_tex(tex["leaves"], scale_x=0.85, scale_y=0.90, shift_x=430, shift_y=170)
        t_grass2 = tile_tex(tex["grass"], scale_x=1.35, scale_y=1.25, shift_x=2200)
        t_sparse2 = tile_tex(tex["sparse"], scale_x=0.95, scale_y=0.90, shift_x=910)
        # Rich autumn woodland canopy blended across two frequencies so zero tiling shows
        blend_n = np.clip(periodic_fbm2d(H, W, [(6, 22, 1.0), (14, 52, 0.6)], seed=111) * 0.5 + 0.5, 0.0, 1.0)[:, :, None]
        leaves_mix = t_near * blend_n + t_near2 * (1.0 - blend_n)
        autumn_mask = np.clip(periodic_fbm2d(H, W, [(8, 30, 1.0), (18, 70, 0.5)], seed=109) * 0.8 + 0.35, 0.0, 1.0)[:, :, None]
        dark_green = np.array([0.16, 0.23, 0.12], dtype=np.float32) * (0.55 + 0.9 * luma(t_grass2)[:, :, None])
        russet = np.array([0.38, 0.24, 0.12], dtype=np.float32) * (0.55 + 0.9 * luma(leaves_mix)[:, :, None])
        rgb2 = dark_green * (1.0 - autumn_mask * 0.52) + russet * (autumn_mask * 0.52)
        rgb2 = detail_transfer(rgb2, leaves_mix, strength=0.45, low_sigma=10.0)
        rgb2 = detail_transfer(rgb2, t_sparse2, strength=0.25, low_sigma=16.0)
    a2 = make_alpha_from_skyline(y2, H, feather_px=1.4)
    h2 = luma(rgb2) * 0.5 + periodic_fbm2d(H, W, [(16, 64, 1.0), (32, 128, 0.5)], seed=35 + track_id) * 0.25
    nrm2 = compute_normal_ao(h2, a2, nx_scale=8.0, ny_scale=2.5, ao_strength=0.55, upward_bias=0.28)
    save_layer(track_id, 2, rgb2, a2, nrm2)


def build_canyon(track_id, tex, lost=False):
    """trk001 (Redrock Ridge) and trk005 (Lost Canyons)."""
    pano, _ = load_original_panorama(track_id)
    y_orig = extract_skyline(pano)
    y0 = resample_skyline(y_orig, W, smooth_sigma=10.0)
    base = inpaint_upsample_rgb(pano, W, H)

    t_boulder = tile_tex(tex["rock_dry"], scale_x=1.5, scale_y=1.8, shift_x=120 + track_id * 170)
    t_rocks = tile_tex(tex["dry_ground"], scale_x=1.8, scale_y=1.6, shift_x=520 + track_id * 90)
    t_cliff = tile_tex(tex["rock"], scale_x=1.3, scale_y=1.7, shift_x=880)

    # Horizontal sedimentary rock strata
    yy = (np.arange(H, dtype=np.float32) / H)[:, None]
    warp = periodic_fbm2d(H, W, [(4, 18, 1.0), (10, 44, 0.45)], seed=500 + track_id) * 0.018
    strata = np.sin((yy + warp) * 78.0) * 0.5 + np.sin((yy + warp) * 165.0 + 1.3) * 0.3 + np.sin((yy + warp) * 32.0) * 0.2
    strata_mod = np.clip(1.0 + strata * 0.14, 0.72, 1.28)[:, :, None]

    # Vertical cliff erosion flutes
    flutes = periodic_fbm2d(H, W, [(3, 96, 1.0), (7, 192, 0.55)], seed=510 + track_id)
    flute_mod = np.clip(1.0 + flutes * 0.16, 0.68, 1.26)[:, :, None]

    # Layer 0: Far sunlit sandstone mesas peeking above canyon walls & through notch
    y0_far = y0 + periodic_fbm1d(W, [(64, 0.6), (192, 0.3)], seed=520 + track_id) * 0.008
    # Lift slightly in the valley center so a distant mesa ridge shows behind the canyon gap
    y0_far = np.clip(np.minimum(y0_far, 0.48 + periodic_fbm1d(W, [(24, 1.0), (64, 0.4)], seed=521 + track_id) * 0.05), 0.08, 0.85)
    a0 = make_alpha_from_skyline(y0_far, H, feather_px=1.6)
    mesa_col = np.array([0.82, 0.58, 0.38] if not lost else [0.80, 0.49, 0.28], dtype=np.float32)
    rgb0 = detail_transfer(base * 0.55 + mesa_col * 0.45, t_boulder, strength=0.58, low_sigma=9.0) * strata_mod
    rgb0 = np.clip(rgb0, 0.0, 1.0)
    h0 = (1.0 - yy) * 0.35 + strata * 0.12 + flutes * 0.26 + luma(t_boulder) * 0.18
    nrm0 = compute_normal_ao(h0, a0, nx_scale=9.5, ny_scale=3.4, ao_strength=0.52, upward_bias=0.22)
    save_layer(track_id, 0, rgb0, a0, nrm0)

    # Layer 1: Iconic sheer red-ochre canyon walls matching original skyline
    y1 = y0 + periodic_fbm1d(W, [(72, 0.55), (200, 0.35), (420, 0.18)], seed=530 + track_id) * 0.009
    y1 = np.clip(y1, 0.08, 0.90)
    a1 = make_alpha_from_skyline(y1, H, feather_px=1.4)
    rgb1 = detail_transfer(base, t_boulder, strength=0.68, low_sigma=8.0)
    rgb1 = detail_transfer(rgb1, t_cliff, strength=0.32, low_sigma=12.0) * strata_mod * flute_mod
    # Deepen slightly in crevices for rich sandstone contrast
    rgb1 = np.clip(rgb1 * 0.96, 0.0, 1.0)
    h1 = (1.0 - yy) * 0.32 + strata * 0.16 + flutes * 0.36 + luma(t_boulder) * 0.22
    nrm1 = compute_normal_ao(h1, a1, nx_scale=11.0, ny_scale=3.2, ao_strength=0.60, upward_bias=0.14)
    save_layer(track_id, 1, rgb1, a1, nrm1)

    # Layer 2: Lower rocky desert talus & scrub framing the canyon notch
    # Keep low where original canyon dips deep so parallax reveals the gap dynamically!
    dip = np.clip((y0 - 0.32) / 0.28, 0.0, 1.0)
    y2 = np.clip(0.66 + dip * 0.20 + periodic_fbm1d(W, [(20, 1.0), (56, 0.55), (140, 0.3)], seed=540 + track_id) * 0.045, 0.58, 0.92)
    a2 = make_alpha_from_skyline(y2, H, feather_px=1.4)
    talus_tone = np.array([0.46, 0.31, 0.21] if not lost else [0.36, 0.22, 0.14], dtype=np.float32)
    rgb2 = detail_transfer(base * 0.35 + talus_tone * 0.65, t_rocks, strength=0.72, low_sigma=7.0)
    rgb2 = detail_transfer(rgb2, t_boulder, strength=0.30, low_sigma=11.0)
    if lost:
        # Dark desert pine scrub tucked along the saddle/lower rim
        scrub = np.clip(periodic_fbm2d(H, W, [(14, 72, 1.0), (28, 144, 0.5)], seed=549) * 0.8 + 0.15, 0.0, 1.0)[:, :, None]
        pine_tint = np.array([0.14, 0.20, 0.13], dtype=np.float32)
        rgb2 = rgb2 * (1.0 - scrub * 0.42 * dip[None, :, None]) + pine_tint * (scrub * 0.42 * dip[None, :, None])
    h2 = luma(rgb2) * 0.38 + flutes * 0.22 + periodic_fbm2d(H, W, [(12, 48, 1.0)], seed=545) * 0.25
    nrm2 = compute_normal_ao(h2, a2, nx_scale=8.5, ny_scale=3.0, ao_strength=0.55, upward_bias=0.30)
    save_layer(track_id, 2, np.clip(rgb2, 0.0, 1.0), a2, nrm2)


def build_alpine(track_id, tex, summit=False):
    """trk003 (Rocky Pass) and trk007 (The Summit)."""
    pano, _ = load_original_panorama(track_id)
    y_orig = extract_skyline(pano)
    y0 = resample_skyline(y_orig, W, smooth_sigma=9.0)
    base = inpaint_upsample_rgb(pano, W, H)

    t_snow = tile_tex(tex["snow"], scale_x=1.2, scale_y=1.1, shift_x=200 + track_id * 110)
    t_rock = tile_tex(tex["rock"], scale_x=1.6, scale_y=1.5, shift_x=620 + track_id * 70)
    t_grass = tile_tex(tex["grass"], scale_x=2.2, scale_y=1.8, shift_x=1100)

    yy = (np.arange(H, dtype=np.float32) / H)[:, None]
    ridge_noise = periodic_fbm2d(H, W, [(6, 28, 1.0), (14, 64, 0.6), (28, 140, 0.32)], seed=700 + track_id)

    # Layer 0: High crisp snow-capped alpine peaks matching original skyline
    crag = np.abs(periodic_fbm1d(W, [(36, 1.0), (96, 0.5), (220, 0.28)], seed=710 + track_id)) * 0.022
    y0_far = np.clip(y0 - crag * (0.8 if summit else 0.6), 0.05, 0.85)
    a0 = make_alpha_from_skyline(y0_far, H, feather_px=1.5)

    # Snow caps driven by original luminance + elevation + upward ridge slope
    orig_lum = luma(base)
    dist_from_top = np.clip(yy - y0_far[None, :], 0.0, 1.0)
    if summit:
        snow_mask = np.clip((orig_lum - 0.30) / 0.34 + np.clip(0.18 - dist_from_top, 0.0, 0.18) * 2.2 + ridge_noise * 0.28, 0.0, 1.0)
    else:
        # Rocky Pass: high pale peaks are snow-dusted, lower slopes rocky/green
        snow_mask = np.clip((orig_lum - 0.42) / 0.28 + np.clip(0.14 - dist_from_top, 0.0, 0.14) * 3.0 + ridge_noise * 0.22, 0.0, 1.0)
    snow_mask = np.clip((snow_mask - 0.18) / 0.64, 0.0, 1.0)[:, :, None]

    # Calibrate snow albedo slightly below pure 1.0 (~0.84) so moonlight & sun never clip white!
    alpine_snow = np.array([0.82, 0.85, 0.88], dtype=np.float32) * (0.86 + 0.22 * luma(t_snow)[:, :, None])
    alpine_rock = np.array([0.28, 0.30, 0.33], dtype=np.float32) * (0.52 + 0.96 * luma(t_rock)[:, :, None])
    rgb0 = alpine_rock * (1.0 - snow_mask) + alpine_snow * snow_mask
    rgb0 = detail_transfer(rgb0, t_rock, strength=0.55, low_sigma=9.0)
    rgb0 = np.clip(rgb0, 0.0, 1.0)
    # Sharp arête heightfield so low sun carves dramatic lit/shadowed alpine faces
    h0 = (1.0 - yy) * 0.42 + np.abs(ridge_noise) * -0.28 + ridge_noise * 0.25 + luma(t_rock) * 0.18
    nrm0 = compute_normal_ao(h0, a0, nx_scale=12.0, ny_scale=4.2, ao_strength=0.60, upward_bias=0.32)
    save_layer(track_id, 0, rgb0, a0, nrm0)

    # Layer 1: Mid forested / snow-dusted mountain ridges (slightly lower so far peaks peek over!)
    undul1 = periodic_fbm1d(W, [(14, 1.0), (36, 0.55), (96, 0.3)], seed=720 + track_id) * 0.065
    y1 = np.clip(np.maximum(y0 + 0.08, 0.34 + (y0 - y0.mean()) * 0.55 + undul1), 0.22, 0.78)
    y1 -= conifer_profile(W, seed=725 + track_id, crown_height_px=9.0)
    a1 = make_alpha_from_skyline(y1, H, feather_px=1.5)
    if summit:
        mid_rock = np.array([0.24, 0.26, 0.30], dtype=np.float32) * (0.55 + 0.9 * luma(t_rock)[:, :, None])
        mid_snow = np.array([0.78, 0.82, 0.86], dtype=np.float32) * (0.85 + 0.25 * luma(t_snow)[:, :, None])
        s1 = np.clip((orig_lum - 0.32) / 0.36 + ridge_noise * 0.25, 0.0, 1.0)[:, :, None]
        rgb1 = mid_rock * (1.0 - s1 * 0.85) + mid_snow * (s1 * 0.85)
    else:
        # Rocky Pass iconic dark pine-green + slate rock + small snow patches
        rock_tone = detail_transfer(base, t_rock, strength=0.65, low_sigma=8.0)
        pine_tone = detail_transfer(base * np.array([0.75, 0.92, 0.72]), t_grass, strength=0.62, low_sigma=7.0)
        forest_mask = np.clip((base[:, :, 1] - base[:, :, 2]) * 3.5 + 0.25, 0.0, 1.0)[:, :, None]
        rgb1 = rock_tone * (1.0 - forest_mask * 0.65) + pine_tone * (forest_mask * 0.65)
        # Keep crisp subtle snow pockets from original
        s_patch = np.clip((orig_lum - 0.52) / 0.26, 0.0, 1.0)[:, :, None]
        rgb1 = rgb1 * (1.0 - s_patch * 0.55) + alpine_snow * (s_patch * 0.55)
    rgb1 = np.clip(rgb1, 0.0, 1.0)
    h1 = (1.0 - yy) * 0.34 + ridge_noise * 0.30 + luma(t_rock) * 0.22
    nrm1 = compute_normal_ao(h1, a1, nx_scale=10.5, ny_scale=3.4, ao_strength=0.58, upward_bias=0.28)
    save_layer(track_id, 1, rgb1, a1, nrm1)

    # Layer 2: Near dark evergreen conifer ridge / valley treeline
    undul2 = periodic_fbm1d(W, [(18, 1.0), (44, 0.5)], seed=730 + track_id) * 0.055
    y2 = np.clip(0.72 + undul2, 0.58, 0.86)
    y2 -= conifer_profile(W, seed=735 + track_id, crown_height_px=30.0)
    a2 = make_alpha_from_skyline(y2, H, feather_px=1.3)
    t_near = tile_tex(tex["grass"], scale_x=3.2, scale_y=2.6, shift_x=1900 + track_id * 130)
    if summit:
        rgb2 = np.array([0.11, 0.16, 0.19], dtype=np.float32) * (0.55 + 0.9 * luma(t_near)[:, :, None])
        frost = np.clip(1.0 - (yy - y2[None, :]) / 0.055, 0.0, 1.0)
        frost *= np.clip(ridge_noise * 0.6 + 0.35, 0.0, 1.0)
        rgb2 = rgb2 * (1.0 - frost[:, :, None] * 0.48) + alpine_snow * (frost[:, :, None] * 0.48)
    else:
        rgb2 = np.array([0.10, 0.17, 0.10], dtype=np.float32) * (0.55 + 0.9 * luma(t_near)[:, :, None])
    h2 = luma(rgb2) * 0.45 + periodic_fbm2d(H, W, [(16, 64, 1.0), (32, 128, 0.5)], seed=740 + track_id) * 0.25
    nrm2 = compute_normal_ao(h2, a2, nx_scale=8.5, ny_scale=2.5, ao_strength=0.58, upward_bias=0.26)
    save_layer(track_id, 2, np.clip(rgb2, 0.0, 1.0), a2, nrm2)


def build_empire_city(track_id, tex):
    """trk008 (Empire City): sharp architectural skyline, neutral facades, glowing night windows & water."""
    pano, _ = load_original_panorama(track_id)
    y_orig = extract_skyline(pano, alpha_thresh=100)
    # Sharp nearest/stepped upsample preserves authentic skyscraper silhouettes!
    xs = (np.arange(W, dtype=np.float32) * len(y_orig) / W).astype(np.int32) % len(y_orig)
    y_sharp = y_orig[xs]
    # Remove tiny 1px noise via small median/min/max smoothing in pixel blocks while keeping crisp corners
    y_sharp = gaussian_filter1d(y_sharp, sigma=1.1, mode="wrap")

    t_plaster = tile_tex(tex["plaster"], scale_x=2.0, scale_y=1.6, shift_x=120)
    t_stone = tile_tex(tex["stone"], scale_x=2.4, scale_y=1.8, shift_x=540)

    rng = np.random.default_rng(808)
    water_y = int(H * 0.875)

    # Create 3 architectural layers: 0=far tallest towers, 1=mid skyline, 2=near waterfront + harbor water
    layers_rgb = [np.zeros((H, W, 3), dtype=np.float32) for _ in range(3)]
    layers_a = [np.zeros((H, W), dtype=np.float32) for _ in range(3)]
    layers_nx = [np.zeros((H, W), dtype=np.float32) for _ in range(3)]
    layers_ao = [np.full((H, W), 0.78, dtype=np.float32) for _ in range(3)]
    layers_em = [np.zeros((H, W, 3), dtype=np.float32) for _ in range(3)]

    # Detect building intervals matching the original skyline silhouette tightly
    def draw_tower(layer_idx, x0, x1, top_y, style_palette):
        x0 = int(x0)
        x1 = int(x1)
        bw = x1 - x0
        if bw < 6:
            return
        top_y = int(np.clip(top_y, 12, water_y - 8))
        base_col = np.array(style_palette[int(rng.integers(0, len(style_palette)))], dtype=np.float32)
        # Subtle glass vs stone variation
        is_glass = rng.random() < 0.45
        tex_src = t_plaster if is_glass else t_stone
        # Wrap safely
        xs_idx = np.arange(x0, x1) % W
        ys_idx = np.arange(top_y, water_y)
        patch = tex_src[np.ix_(ys_idx, xs_idx)]
        lum_p = luma(patch)[:, :, None]
        facade = base_col * (0.76 + 0.44 * lum_p)

        # Crisp architectural window grid mullions & lit office windows
        win_w = int(rng.integers(4, 7))
        win_h = int(rng.integers(5, 8))
        pitch_x = win_w + int(rng.integers(2, 4))
        pitch_y = win_h + int(rng.integers(3, 5))
        yy_rel = (ys_idx - top_y)[:, None]
        xx_rel = np.arange(bw)[None, :]
        in_col = (xx_rel >= 2) & (xx_rel < bw - 2) & ((xx_rel - 2) % pitch_x < win_w)
        in_row = (yy_rel >= 4) & (yy_rel < (water_y - top_y) - 6) & ((yy_rel - 4) % pitch_y < win_h)
        win_mask = in_col & in_row
        # Dark glass windows on facade (visible in daylight!)
        glass_col = np.array([0.16, 0.21, 0.27], dtype=np.float32) if is_glass else np.array([0.12, 0.14, 0.18], dtype=np.float32)
        facade[win_mask] = facade[win_mask] * 0.35 + glass_col * 0.65

        # Subtle horizontal floor bands / cornice
        cornice = (yy_rel >= 0) & (yy_rel < 3)
        facade[np.broadcast_to(cornice, facade.shape[:2])] *= 1.15

        # Split building slightly into sunlit face + shaded side face for 3D depth!
        side_split = int(bw * rng.uniform(0.68, 0.84))
        nx_val = np.full((len(ys_idx), bw), 0.0, dtype=np.float32)
        ao_val = np.full((len(ys_idx), bw), 0.90, dtype=np.float32)
        if side_split < bw - 3:
            side_sign = 1.0 if rng.random() < 0.5 else -1.0
            if side_sign > 0:
                nx_val[:, side_split:] = 0.72
                facade[:, side_split:] *= 0.86
                ao_val[:, side_split:] = 0.72
            else:
                sw = bw - side_split
                nx_val[:, :sw] = -0.72
                facade[:, :sw] *= 0.86
                ao_val[:, :sw] = 0.72

        # Occasional rooftop penthouse or antenna spire
        if bw >= 22 and rng.random() < 0.52 and top_y > 32:
            pw = max(8, bw // 3)
            ph = int(rng.integers(6, 16))
            px0 = x0 + (bw - pw) // 2
            py0 = max(6, top_y - ph)
            for cx in range(px0, px0 + pw):
                xi = cx % W
                layers_rgb[layer_idx][py0:top_y, xi] = base_col * 0.82
                layers_a[layer_idx][py0:top_y, xi] = 1.0
                layers_nx[layer_idx][py0:top_y, xi] = 0.0
                layers_ao[layer_idx][py0:top_y, xi] = 0.82
            if rng.random() < 0.45 and py0 > 18:
                sx = (px0 + pw // 2) % W
                sy0 = max(4, py0 - int(rng.integers(14, 34)))
                layers_rgb[layer_idx][sy0:py0, sx:min(sx + 2, W)] = base_col * 0.65
                layers_a[layer_idx][sy0:py0, sx:min(sx + 2, W)] = 1.0
                # Aviation warning red beacon at spire tip
                layers_em[layer_idx][sy0:sy0 + 2, sx:min(sx + 2, W)] = [1.0, 0.16, 0.12]

        # Write facade into layer
        for c in range(3):
            layers_rgb[layer_idx][np.ix_(ys_idx, xs_idx, [c])] = facade[:, :, c:c + 1]
        layers_a[layer_idx][np.ix_(ys_idx, xs_idx)] = 1.0
        layers_nx[layer_idx][np.ix_(ys_idx, xs_idx)] = nx_val
        layers_ao[layer_idx][np.ix_(ys_idx, xs_idx)] = ao_val

        # Populate realistic, mostly dark skyscrapers with clustered lit office bands!
        n_rows = max(1, (water_y - top_y) // pitch_y)
        n_cols = max(1, bw // pitch_x)
        # Some buildings are mostly dark, a few hero towers have more lit floors.
        b_roll = rng.random()
        if b_roll < 0.28:
            base_lit_prob = 0.03
        elif b_roll < 0.78:
            base_lit_prob = rng.uniform(0.08, 0.16)
        else:
            base_lit_prob = rng.uniform(0.18, 0.28)
        for ry in range(n_rows):
            # Office lights turn on in contiguous horizontal floor bands, leaving dark gaps
            r_state = rng.random()
            if r_state < 0.58:
                continue  # completely dark floor
            floor_mult = 2.6 if r_state > 0.90 else 1.0
            wy0 = top_y + 4 + ry * pitch_y
            wy1 = min(water_y - 4, wy0 + win_h)
            if wy1 <= wy0:
                continue
            # Pick a consistent color temperature for the office floor
            t_roll = rng.random()
            if t_roll < 0.50:
                floor_col = np.array([1.0, 0.76, 0.40], dtype=np.float32)
            elif t_roll < 0.82:
                floor_col = np.array([0.98, 0.88, 0.66], dtype=np.float32)
            else:
                floor_col = np.array([0.74, 0.86, 1.0], dtype=np.float32)
            # Optional contiguous lit suite span
            in_suite = False
            suite_left = 0
            for rx in range(n_cols):
                if suite_left > 0:
                    suite_left -= 1
                    is_lit = True
                elif rng.random() < base_lit_prob * floor_mult:
                    is_lit = True
                    suite_left = int(rng.integers(1, 5)) if r_state > 0.82 else 0
                else:
                    is_lit = False
                if is_lit:
                    wx0 = x0 + 2 + rx * pitch_x
                    wx1 = wx0 + win_w
                    if wx1 - x0 >= bw - 1:
                        continue
                    col = floor_col * rng.uniform(0.45, 0.92)
                    for wx in range(wx0, wx1):
                        layers_em[layer_idx][wy0:wy1, wx % W] = col

    pal_far = [(0.52, 0.56, 0.62), (0.46, 0.51, 0.58), (0.58, 0.59, 0.62), (0.42, 0.47, 0.54)]
    pal_mid = [(0.44, 0.46, 0.50), (0.54, 0.50, 0.46), (0.38, 0.43, 0.48), (0.49, 0.48, 0.47), (0.34, 0.37, 0.42)]
    pal_near = [(0.34, 0.35, 0.38), (0.42, 0.39, 0.36), (0.30, 0.33, 0.37)]

    # Layer 0: Far tall towers matching original skyline envelope closely (keep open sky gaps!)
    x = 0
    while x < W:
        bw = int(rng.integers(36, 86))
        span = y_sharp[np.arange(x, x + bw) % W]
        top_y = float(np.median(span)) * H
        if top_y < H * 0.78:
            draw_tower(0, x, x + bw, top_y, pal_far)
        x += bw + int(rng.integers(2, 16))

    # Layer 1: Dense mid-tier skyscrapers (varied heights below far peaks)
    x = 0
    while x < W:
        bw = int(rng.integers(30, 74))
        span = y_sharp[np.arange(x, x + bw) % W]
        ref_y = float(np.percentile(span, 70)) * H
        top_y = ref_y + rng.uniform(28.0, 120.0)
        if top_y < water_y - 18:
            draw_tower(1, x, x + bw, top_y, pal_mid)
        x += bw + int(rng.integers(-2, 10))

    # Layer 2: Waterfront low-rises, piers, AND harbor water strip below water_y
    x = 0
    while x < W:
        bw = int(rng.integers(28, 72))
        top_y = rng.uniform(H * 0.68, H * 0.84)
        draw_tower(2, x, x + bw, top_y, pal_near)
        x += bw + int(rng.integers(0, 14))

    # Shoreline waterfront promenade lamp string + dark harbor water reflections
    water_col = np.array([0.09, 0.12, 0.17], dtype=np.float32)
    ripples = periodic_fbm2d(H - water_y, W, [(10, 64, 1.0), (22, 160, 0.5)], seed=899)
    water_rgb = water_col[None, None, :] * (0.75 + 0.45 * np.clip(ripples[:, :, None], -0.6, 0.8))
    layers_rgb[2][water_y:, :] = water_rgb
    layers_a[2][water_y:, :] = 1.0
    layers_nx[2][water_y:, :] = ripples * 0.18
    layers_ao[2][water_y:, :] = 0.72
    # Fill layers 0 & 1 below water_y cleanly with water_col so there's zero seam
    for li in (0, 1):
        layers_rgb[li][water_y:, :] = water_col
        layers_a[li][water_y:, :] = 1.0

    # Shimmering shoreline lamps & vertical city light reflections in water (locked to layer 2!)
    for wx in range(12, W, 28):
        if rng.random() < 0.78:
            lamp_col = np.array([1.0, 0.80, 0.46], dtype=np.float32) if rng.random() < 0.7 else np.array([0.85, 0.92, 1.0], dtype=np.float32)
            layers_em[2][water_y - 3:water_y, wx % W:(wx % W) + 2] = lamp_col
            for wy in range(water_y, H):
                fade = ((H - wy) / float(H - water_y)) ** 1.4
                shimmer = 0.5 + 0.5 * np.sin(wy * 1.9 + wx * 0.37)
                layers_em[2][wy, max(0, wx - 1):min(W, wx + 3)] += lamp_col * (fade * shimmer * 0.45)

    # Save all 3 layers + per-layer emissives (so windows never drift across parallax layers!)
    for li in range(3):
        ny = np.full((H, W), 0.18, dtype=np.float32)
        ny[water_y:, :] = 0.85  # harbor water faces up!
        packed = np.stack([layers_nx[li] * 0.5 + 0.5, ny, layers_ao[li]], axis=-1)
        nrm_u8 = np.asarray(Image.fromarray(np.clip(packed * 255.0, 0, 255).astype(np.uint8), "RGB").resize((NW, NH), Image.LANCZOS), dtype=np.uint8)
        save_layer(track_id, li, layers_rgb[li], layers_a[li], nrm_u8)
        em_im = Image.fromarray(np.clip(layers_em[li] * 255.0, 0, 255).astype(np.uint8), "RGB").resize((NW, NH), Image.BILINEAR)
        em_arr = np.clip(np.asarray(em_im, dtype=np.float32) * 1.35, 0, 255).astype(np.uint8)
        Image.fromarray(em_arr, "RGB").save(os.path.join(OUT_DIR, f"trk00{track_id}_layer{li}_em.png"))


def write_config():
    lines = [
        "# Generated by tools/make_backdrops.py",
        "# trackId  r0    r1    r2    haze0 haze1 haze2  voff0 voff1 voff2  emissiveMask",
    ]
    for tid in sorted(TRACK_CONFIG):
        c = TRACK_CONFIG[tid]
        r0, r1, r2 = c["radii"]
        h0, h1, h2 = c["haze"]
        v0, v1, v2 = c["voff"]
        lines.append(f"{tid}  {r0} {r1} {r2}  {h0:.2f} {h1:.2f} {h2:.2f}  {v0:.3f} {v1:.3f} {v2:.3f}  {c['emask']}")
    with open(os.path.join(OUT_DIR, "backdrops.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")


def render_preview():
    """Render a compact contact sheet previewing all 7 tracks at Noon, Sunset, and Midnight."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    pw, ph = 1024, 128
    scenarios = [
        ("Noon",   np.array([0.0, 0.94, 0.34]), np.array([0.82, 0.80, 0.76]), np.array([0.34, 0.40, 0.50]), np.array([0.74, 0.85, 0.94]), np.array([0.38, 0.66, 0.95]), 0.0),
        ("Sunset", np.array([0.75, 0.14, 0.64]), np.array([0.95, 0.56, 0.28]), np.array([0.24, 0.22, 0.34]), np.array([0.88, 0.46, 0.30]), np.array([0.17, 0.22, 0.45]), 0.35),
        ("Night",  np.array([0.0, 0.85, 0.52]), np.array([0.032, 0.042, 0.068]), np.array([0.014, 0.020, 0.038]), np.array([0.07, 0.09, 0.14]), np.array([0.024, 0.031, 0.07]), 1.0),
    ]
    rows = []
    for tid in sorted(TRACK_CONFIG):
        cfg = TRACK_CONFIG[tid]
        cols = [np.asarray(Image.open(os.path.join(OUT_DIR, f"trk00{tid}_layer{k}.png")).convert("RGBA").resize((pw, ph), Image.LANCZOS), dtype=np.float32) / 255.0 for k in range(3)]
        nrms = [np.asarray(Image.open(os.path.join(OUT_DIR, f"trk00{tid}_layer{k}_nrm.png")).convert("RGB").resize((pw, ph), Image.LANCZOS), dtype=np.float32) / 255.0 for k in range(3)]
        epath = os.path.join(OUT_DIR, f"trk00{tid}_emissive.png")
        em_shared = np.asarray(Image.open(epath).convert("RGB").resize((pw, ph), Image.LANCZOS), dtype=np.float32) / 255.0 if os.path.exists(epath) else None
        em_layers = []
        for k in range(3):
            lp = os.path.join(OUT_DIR, f"trk00{tid}_layer{k}_em.png")
            if os.path.exists(lp):
                em_layers.append(np.asarray(Image.open(lp).convert("RGB").resize((pw, ph), Image.LANCZOS), dtype=np.float32) / 255.0)
            else:
                em_layers.append(em_shared)
        for sname, ldir, scol, acol, horcol, skytop, estr in scenarios:
            ld = ldir / np.linalg.norm(ldir)
            yy = np.linspace(0.0, 1.0, ph, dtype=np.float32)[:, None]
            bg = skytop[None, None, :] * (1.0 - yy[:, :, None]) + horcol[None, None, :] * yy[:, :, None]
            out = bg.copy()
            for k in range(3):
                c = cols[k]
                a = c[:, :, 3:4]
                nrm = nrms[k]
                nx = nrm[:, :, 0] * 2.0 - 1.0
                ny = nrm[:, :, 1]
                nz = np.sqrt(np.clip(1.0 - nx * nx - ny * ny, 0.05, 1.0))
                ao = 0.45 + 0.55 * nrm[:, :, 2:3]
                # Simple cylinder front/tang direction across 360 degrees
                ang = np.linspace(0.0, 2.0 * np.pi, pw, endpoint=False, dtype=np.float32)[None, :]
                fx, fz = -np.sin(ang), -np.cos(ang)
                tx, tz = -fz, fx
                N_x = tx * nx + fx * nz
                N_y = ny
                N_z = tz * nx + fz * nz
                ndotl = np.clip((N_x * ld[0] + N_y * ld[1] + N_z * ld[2] + 0.25) / 1.25, 0.0, 1.0)[:, :, None]
                lit = c[:, :, :3] * (acol[None, None, :] * ao + scol[None, None, :] * ndotl)
                haze = cfg["haze"][k]
                rgb_k = lit * (1.0 - haze) + horcol[None, None, :] * haze
                if em_layers[k] is not None and (cfg["emask"] & (1 << k)) and estr > 0.0:
                    rgb_k = rgb_k + em_layers[k] * estr * (1.0 - haze * 0.55)
                out = out * (1.0 - a) + rgb_k * a
            rows.append((f"trk00{tid} {cfg['name']} — {sname}", np.clip(out * 255.0, 0, 255).astype(np.uint8)))

    pad = 8
    sheet = Image.new("RGB", (pw + 220, len(rows) * (ph + pad) + pad), (20, 20, 28))
    dr = ImageDraw.Draw(sheet)
    for idx, (label, img_arr) in enumerate(rows):
        y = pad + idx * (ph + pad)
        dr.text((8, y + ph // 2 - 6), label, fill=(235, 235, 240))
        sheet.paste(Image.fromarray(img_arr, "RGB"), (214, y))
    out_path = os.path.join(PREVIEW_DIR, "generated_preview.png")
    sheet.save(out_path)
    print("Saved preview:", out_path)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    tex = {
        "snow":       load_tex("snow_02_diff_2k.jpg"),
        "rock":       load_tex("rock_06_diff_2k.jpg"),
        "rock_dry":   load_tex("rock_boulder_dry_diff_2k.jpg"),
        "dry_ground": load_tex("dry_ground_rocks_diff_2k.jpg"),
        "grass":      load_tex("leafy_grass_diff_2k.jpg"),
        "sparse":     load_tex("sparse_grass_diff_2k.jpg"),
        "leaves":     load_tex("forest_leaves_03_diff_2k.jpg"),
        "stone":      load_tex("stone_wall_diff_2k.jpg"),
        "plaster":    load_tex("white_plaster_02_diff_2k.jpg"),
    }
    if len(sys.argv) > 1:
        targets = [int(a) for a in sys.argv[1:]]
    else:
        targets = sorted(TRACK_CONFIG)
    for tid in targets:
        if tid not in TRACK_CONFIG:
            continue
        print(f"Generating trk00{tid} ({TRACK_CONFIG[tid]['name']})...")
        if tid == 0:
            build_hometown_or_country(tid, tex, winter=False)
        elif tid == 4:
            build_hometown_or_country(tid, tex, winter=True)
        elif tid == 1:
            build_canyon(tid, tex, lost=False)
        elif tid == 5:
            build_canyon(tid, tex, lost=True)
        elif tid == 3:
            build_alpine(tid, tex, summit=False)
        elif tid == 7:
            build_alpine(tid, tex, summit=True)
        elif tid == 8:
            build_empire_city(tid, tex)
    write_config()
    render_preview()
    print("Done! Assets written to", OUT_DIR)


if __name__ == "__main__":
    main()
