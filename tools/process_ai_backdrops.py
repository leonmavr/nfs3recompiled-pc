#!/usr/bin/env python3
"""Process raw AI-generated 21:9 backdrop paintings into seamless 360-degree
2-layer parallax assets (4096x512 RGBA8 color + 2048x256 RGB8 normal/AO +
optional 2048x256 RGB8 emissive) in assets/backdrops/.

Usage:
    python3 tools/process_ai_backdrops.py [track_id ...]
"""
import glob
import os
import sys
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import (
    binary_dilation,
    binary_erosion,
    distance_transform_edt,
    gaussian_filter,
    gaussian_filter1d,
    label,
)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import export_textures as et  # noqa: E402

RAW_DIR = os.path.join(REPO, "assets", "backdrops_ai_raw")
OUT_DIR = os.path.join(REPO, "assets", "backdrops")
PREVIEW_DIR = "/tmp/ai_bd_refs"

W, H = 4096, 512
HALF_W = W // 2
NW, NH = 2048, 256

# 2-layer parallax configuration:
#   layer0 = far vista (radius + r0), layer1 = near foreground (radius + r1)
#   layer2 radius/haze kept as dummy values in backdrops.txt for format compatibility.
TRACK_CONFIG = {
    0: dict(name="Hometown",       radii=(3200, 950, 500),  haze=(0.22, 0.05, 0.0), voff=(0.00, 0.00, 0.00), emask=0b001, near_mode="foliage_broad", near_frac=0.25, archetype="hills",         delight=0.14, nrm_scale=7.5,  ny_bias=0.26, ao_strength=0.72, valley_village=True),
    1: dict(name="Redrock Ridge",  radii=(3400, 1000, 500), haze=(0.24, 0.05, 0.0), voff=(0.00, 0.00, 0.00), emask=0b000, near_mode="talus",         near_frac=0.24, archetype="canyon",        delight=0.16, nrm_scale=10.5, ny_bias=0.14, ao_strength=0.82, valley_village=False),
    3: dict(name="Rocky Pass",     radii=(3600, 1050, 500), haze=(0.26, 0.06, 0.0), voff=(0.00, 0.00, 0.00), emask=0b000, near_mode="ai",            near_frac=0.42, archetype="alpine",        delight=0.16, nrm_scale=10.5, ny_bias=0.22, ao_strength=0.82, valley_village=False),
    4: dict(name="Country Woods",  radii=(3200, 950, 500),  haze=(0.24, 0.06, 0.0), voff=(0.00, 0.00, 0.00), emask=0b001, near_mode="foliage_pine",  near_frac=0.24, archetype="alpine_forest", delight=0.15, nrm_scale=8.2,  ny_bias=0.28, ao_strength=0.78, valley_village=True),
    5: dict(name="Lost Canyons",   radii=(3400, 1000, 500), haze=(0.24, 0.05, 0.0), voff=(0.00, 0.00, 0.00), emask=0b000, near_mode="talus",         near_frac=0.24, archetype="canyon",        delight=0.16, nrm_scale=10.5, ny_bias=0.14, ao_strength=0.82, valley_village=False),
    7: dict(name="The Summit",     radii=(3800, 1100, 500), haze=(0.28, 0.06, 0.0), voff=(0.00, 0.00, 0.00), emask=0b000, near_mode="foliage_pine",  near_frac=0.27, archetype="alpine",        delight=0.16, nrm_scale=11.0, ny_bias=0.22, ao_strength=0.84, valley_village=False),
    8: dict(name="Empire City",    radii=(3400, 1000, 500), haze=(0.18, 0.00, 0.0), voff=(0.00, 0.00, 0.00), emask=0b001, near_mode="none",          near_frac=0.00, archetype="city",          delight=0.10, nrm_scale=9.0,  ny_bias=0.06, ao_strength=0.78, valley_village=False),
}


def read_mirror_flag(track_id):
    hrz_files = sorted(glob.glob(os.path.join(REPO, f"gamedata/tracks/trk00{track_id}/*0.hrz")))
    if not hrz_files:
        return 1
    lines = [l.strip() for l in open(hrz_files[0], "r", errors="ignore")]
    for idx, l in enumerate(lines):
        if "mirror flag" in l.lower() and idx + 1 < len(lines):
            return int(lines[idx + 1].split(",")[0].strip())
    return 1


def load_original_skyline_bounds(track_id):
    """Return (top_frac, bot_frac) of original 8-tile horizon opaque region."""
    qfs = sorted(glob.glob(os.path.join(REPO, f"gamedata/tracks/trk00{track_id}/tr*0.qfs")))[0]
    data, recs = et.fsh(open(qfs, "rb").read())
    tiles = []
    for k in range(8):
        _, _, _, _, off = recs[k]
        nxt_end = recs[k + 1][4] if k + 1 < len(recs) else len(data)
        tiles.append(et.picture(data, off, nxt_end).convert("RGBA"))
    tw, th = tiles[0].size
    strip = Image.new("RGBA", (tw * 8, th), (0, 0, 0, 0))
    for i, t in enumerate(tiles):
        strip.paste(t, (i * tw, 0))
    alpha = np.asarray(strip, dtype=np.uint8)[:, :, 3] > 110
    ys = np.nonzero(alpha)[0]
    if len(ys) == 0:
        return 0.08, 1.0
    return float(ys.min()) / float(th), 1.0


def matte_flat_sky(rgb_u8, strict_city=False):
    """Flood-fill connected sky from the top edge and decontaminate edge RGB."""
    rgb = rgb_u8.astype(np.float32) / 255.0
    h, w, _ = rgb.shape
    # Sample reference sky color from the top 10 rows (median handles stray noise)
    top_patch = rgb[:10, :, :].reshape(-1, 3)
    sky_col = np.median(top_patch, axis=0)
    # Distance in RGB + blue dominance relative to sampled sky color
    diff = np.linalg.norm(rgb - sky_col[None, None, :], axis=2)
    # Also compute chromaticity distance so slight brightness shifts in AI flat sky still match
    sky_norm = sky_col / max(float(np.linalg.norm(sky_col)), 1e-4)
    pix_norm = rgb / np.maximum(np.linalg.norm(rgb, axis=2, keepdims=True), 1e-4)
    chr_diff = np.linalg.norm(pix_norm - sky_norm[None, None, :], axis=2)
    # Strict sky candidate: close to top sky color, strongly blue > red
    b_minus_r = rgb[:, :, 2] - rgb[:, :, 0]
    sky_b_r = float(sky_col[2] - sky_col[0])
    if strict_city:
        cand = (diff < 0.24) & (chr_diff < 0.14) & (b_minus_r > max(0.14, sky_b_r * 0.42))
    else:
        cand = (diff < 0.26) & (chr_diff < 0.16) & (b_minus_r > max(0.15, sky_b_r * 0.40))
    # Force top 3 rows matching broad sky check as seeds
    cand[:2, :] |= (diff[:2, :] < 0.35)
    lbl, _ = label(cand)
    top_labels = set(np.unique(lbl[0, :])) - {0}
    # For city skylines with enclosed gaps between spires, also include tiny blue sky patches in upper 48%
    is_sky = np.isin(lbl, list(top_labels))
    if strict_city:
        upper_mask = np.zeros((h, w), dtype=bool)
        upper_mask[:int(h * 0.52), :] = True
        tight_sky = (diff < 0.11) & (chr_diff < 0.06) & (b_minus_r > max(0.28, sky_b_r * 0.70)) & upper_mask
        is_sky |= tight_sky
    # Remove single-pixel islands inside sky
    fg = ~is_sky
    # Smooth 1.5px anti-aliased alpha edge
    alpha = gaussian_filter(fg.astype(np.float32), sigma=0.85)
    alpha = np.clip((alpha - 0.15) / 0.72, 0.0, 1.0)
    # Decontaminate edge RGB: replace pixels where alpha < 0.99 or sky-adjacent with nearest opaque interior pixel!
    solid = binary_erosion(fg, iterations=2)
    if np.any(solid):
        _, indices = distance_transform_edt(~solid, return_indices=True)
        decontam = rgb[indices[0], indices[1]]
        # Blend strongly near transparent silhouette to eliminate ALL blue halo fringe!
        replace_mask = (alpha < 0.98) | binary_dilation(is_sky, iterations=1)
        out_rgb = rgb.copy()
        wgt = np.clip((1.0 - alpha) * 1.4, 0.0, 1.0)
        wgt[replace_mask & (alpha < 0.85)] = 1.0
        # Also pull down any residual blue cast along the 2px rim
        rim = binary_dilation(is_sky, iterations=2) & fg
        wgt[rim] = np.maximum(wgt[rim], 0.85)
        out_rgb = out_rgb * (1.0 - wgt[:, :, None]) + decontam * wgt[:, :, None]
    else:
        out_rgb = rgb
    return np.clip(out_rgb, 0.0, 1.0), alpha


def fit_layer_canvas(rgb, alpha, target_top_frac, out_w=HALF_W, out_h=H, anchor_bottom=True):
    """Crop horizontally/vertically around the opaque artwork and place at target_top_frac."""
    h, w = alpha.shape
    rows = np.nonzero(alpha.max(axis=1) > 0.45)[0]
    if len(rows) == 0:
        return np.zeros((out_h, out_w, 3), dtype=np.float32), np.zeros((out_h, out_w), dtype=np.float32)
    y_top = int(rows[0])
    # Trim any tiny stray bottom border (< 2px) just in case
    y_bot = h
    # Keep crop strictly inside valid artwork vertically
    crop_h = max(16, y_bot - y_top)
    dst_top = int(round(np.clip(target_top_frac, 0.02, 0.80) * out_h))
    dst_h = out_h - dst_top
    # Resize RGB and alpha independently to avoid premultiplied darkening issues
    sub_rgb = rgb[y_top:y_bot, :, :]
    sub_a = alpha[y_top:y_bot, :]
    im_rgb = Image.fromarray(np.clip(sub_rgb * 255.0, 0, 255).astype(np.uint8), "RGB").resize((out_w, dst_h), Image.LANCZOS)
    im_a = Image.fromarray(np.clip(sub_a * 255.0, 0, 255).astype(np.uint8), "L").resize((out_w, dst_h), Image.LANCZOS)
    out_rgb = np.zeros((out_h, out_w, 3), dtype=np.float32)
    out_a = np.zeros((out_h, out_w), dtype=np.float32)
    # Fill sky region above dst_top with top row color so mipmaps never bleed black/blue
    top_arr = np.asarray(im_rgb, dtype=np.float32) / 255.0
    out_rgb[:dst_top, :, :] = top_arr[0:1, :, :]
    out_rgb[dst_top:, :, :] = top_arr
    out_a[dst_top:, :] = np.asarray(im_a, dtype=np.float32) / 255.0
    # Ensure bottom row is strictly opaque
    out_a[-2:, :] = 1.0
    return out_rgb, out_a, (y_top, y_bot, dst_top, dst_h)


def wrap_360(half_rgb, half_a, mirror_flag):
    """Assemble seamless 4096x512 360-degree strip with cosine edge blending."""
    if mirror_flag:
        full_rgb = np.concatenate([half_rgb, half_rgb[:, ::-1, :]], axis=1)
        full_a = np.concatenate([half_a, half_a[:, ::-1]], axis=1)
        # Gentle 12px seam polish at x=0 and x=HALF_W
        for seam in (0, HALF_W):
            b = 12
            for dx in range(-b, b + 1):
                t = (dx + b) / float(2 * b)
                t = t * t * (3.0 - 2.0 * t)
                left_col = (seam - b) % W
                right_col = (seam + b) % W
                idx = (seam + dx) % W
                full_rgb[:, idx, :] = full_rgb[:, idx, :] * 0.6 + (full_rgb[:, left_col, :] * (1.0 - t) + full_rgb[:, right_col, :] * t) * 0.4
    else:
        # Periodic cosine crossfade: blend tail into head so x=0 meets x=HALF_W seamlessly
        s_rgb = half_rgb.copy()
        s_a = half_a.copy()
        blend = 96
        w_l = np.linspace(0.0, 1.0, blend, dtype=np.float32)
        w_l = (w_l * w_l * (3.0 - 2.0 * w_l))[None, :, None]
        w_la = w_l[:, :, 0]
        s_rgb[:, :blend, :] = half_rgb[:, -blend:, :] * (1.0 - w_l) + half_rgb[:, :blend, :] * w_l
        s_a[:, :blend] = half_a[:, -blend:] * (1.0 - w_la) + half_a[:, :blend] * w_la
        full_rgb = np.concatenate([s_rgb, s_rgb], axis=1)
        full_a = np.concatenate([s_a, s_a], axis=1)
    return full_rgb, full_a


def wrap_360_em(half_em, mirror_flag):
    if mirror_flag:
        return np.concatenate([half_em, half_em[:, ::-1, :]], axis=1)
    s = half_em.copy()
    blend = 96
    w_l = np.linspace(0.0, 1.0, blend, dtype=np.float32)
    w_l = (w_l * w_l * (3.0 - 2.0 * w_l))[None, :, None]
    s[:, :blend, :] = half_em[:, -blend:, :] * (1.0 - w_l) + half_em[:, :blend, :] * w_l
    return np.concatenate([s, s], axis=1)


def luma(rgb):
    return rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114


def cap_snow_brightness(rgb, max_lum=0.84):
    """Gently compress highlights so snow peaks never clip white in noon sun or moonlight."""
    lum = luma(rgb)
    over = np.maximum(lum - 0.65, 0.0)
    target = np.where(lum > 0.65, 0.65 + (max_lum - 0.65) * np.tanh(over / 0.35), lum)
    scale = target / np.maximum(lum, 1e-4)
    return np.clip(rgb * scale[:, :, None], 0.0, 1.0)


def norm_gauss(arr, mask, sigma):
    """Sky-masked normalized Gaussian blur (wraps horizontally, clamps vertically)."""
    num = gaussian_filter(arr * mask, sigma=sigma, mode=("nearest", "wrap"))
    den = gaussian_filter(mask, sigma=sigma, mode=("nearest", "wrap"))
    return num / np.maximum(den, 1e-4)


def delight_albedo(rgb, alpha, strength=0.14):
    """Gently flatten broad baked illumination gradients while preserving color richness.
    Ported from tile-generator/src/engine/pbrGenerator.js delighting stage.
    """
    if strength <= 0.005:
        return rgb
    mask = (alpha > 0.5).astype(np.float32)
    if float(mask.sum()) < 16.0:
        return rgb
    lum = luma(rgb)
    mean_luma = float((lum * mask).sum() / mask.sum())
    low_freq = norm_gauss(lum, mask, sigma=(28.0, 48.0))
    shift = (mean_luma - low_freq) * strength * 0.85
    weight = np.clip((alpha - 0.2) / 0.3, 0.0, 1.0)
    return np.clip(rgb + (shift * weight)[:, :, None], 0.0, 1.0)


def scharr_grad(arr):
    """3x3 Scharr gradient with seamless horizontal wrap and clamped vertical edges."""
    p = np.pad(arr, ((1, 1), (0, 0)), mode="edge")
    tl = np.roll(p[:-2, :], 1, axis=1)
    tc = p[:-2, :]
    tr = np.roll(p[:-2, :], -1, axis=1)
    ml = np.roll(p[1:-1, :], 1, axis=1)
    mr = np.roll(p[1:-1, :], -1, axis=1)
    bl = np.roll(p[2:, :], 1, axis=1)
    bc = p[2:, :]
    br = np.roll(p[2:, :], -1, axis=1)
    gx = ((3.0 * tr + 10.0 * mr + 3.0 * br) - (3.0 * tl + 10.0 * ml + 3.0 * bl)) / 32.0
    gy = ((3.0 * bl + 10.0 * bc + 3.0 * br) - (3.0 * tl + 10.0 * tc + 3.0 * tr)) / 32.0
    return gx, gy


def compute_depth_normal_ao(rgb, alpha, archetype="alpine", nrm_scale=10.5, ny_bias=0.22, ao_strength=0.82):
    """Derive seamless half-res (NH x NW) RGBA8 map:
      R = nx * 0.5 + 0.5  (multi-scale 3x3 Scharr normal X)
      G = ny * 0.5 + 0.5  (multi-scale 3x3 Scharr normal Y)
      B = ao              (multi-radius cavity ambient occlusion)
      A = H               (panoramic relief/depth map; 0 in sky so sky never casts shadows)
    """
    h, w, _ = rgb.shape
    lum = luma(rgb)
    mask = (alpha > 0.35).astype(np.float32)
    yy_px = np.arange(h, dtype=np.float32)[:, None]

    # --- Step A: Panoramic Relief / Depth Field H ---
    has_opaque = alpha > 0.45
    y_top = np.where(has_opaque.any(axis=0), np.argmax(has_opaque, axis=0).astype(np.float32), float(h))
    if archetype in ("near_foliage", "near_talus"):
        y_broad = gaussian_filter1d(y_top, sigma=48.0, mode="wrap")
        y_med = gaussian_filter1d(y_top, sigma=10.0, mode="wrap")
    else:
        y_broad = gaussian_filter1d(y_top, sigma=96.0, mode="wrap")
        y_med = gaussian_filter1d(y_top, sigma=18.0, mode="wrap")
    prom = np.clip((y_broad - y_med) / (float(h) * 0.14), -1.0, 1.0)
    decay = np.exp(-np.maximum(0.0, yy_px - y_top[None, :]) / (float(h) * 0.48))

    blur_med = norm_gauss(lum, mask, sigma=(6.5, 9.5))
    blur_large = norm_gauss(lum, mask, sigma=(22.0, 34.0))
    micro = lum - blur_med
    macro_lum = blur_med * 0.62 + blur_large * 0.38
    local_contrast = np.sqrt(np.maximum(norm_gauss((lum - blur_med) ** 2, mask, sigma=(10.0, 16.0)), 0.0))
    blue_haze = np.clip((rgb[:, :, 2] - rgb[:, :, 0]) * 2.2, 0.0, 1.0) * np.clip(1.0 - local_contrast * 7.0, 0.0, 1.0)

    if archetype == "canyon":
        blur_strata = norm_gauss(lum, mask, sigma=(2.5, 16.0))
        raw_h = (
            (blur_large * 0.45 + blur_strata * 0.55) * 0.48
            + (0.5 + prom * 0.48 * decay) * 0.34
            + (0.5 + micro * 2.4) * 0.18
        )
    elif archetype == "hills":
        raw_h = (
            macro_lum * 0.42
            + (0.5 + prom * 0.42 * decay) * 0.32
            + np.clip(local_contrast * 3.8, 0.0, 1.0) * 0.14
            + (0.5 + micro * 1.8) * 0.12
            - blue_haze * 0.16
        )
    elif archetype == "city":
        tower_lum = norm_gauss(lum, mask, sigma=(34.0, 2.5))
        prom_city = gaussian_filter1d(prom, sigma=2.5, mode="wrap")
        raw_h = (
            tower_lum * 0.54
            + (0.5 + prom_city * 0.48 * decay) * 0.38
            + (0.5 + micro * 0.8) * 0.08
        )
    elif archetype in ("near_foliage", "near_talus"):
        raw_h = (
            macro_lum * 0.40
            + (0.5 + prom * 0.46 * decay) * 0.38
            + np.clip(local_contrast * 4.2, 0.0, 1.0) * 0.08
            + (0.5 + micro * 2.2) * 0.14
        )
    else:  # "alpine" / "alpine_forest"
        raw_h = (
            macro_lum * 0.44
            + (0.5 + prom * 0.45 * decay) * 0.34
            + np.clip(local_contrast * 4.5, 0.0, 1.0) * 0.14
            + (0.5 + micro * 2.2) * 0.16
            - blue_haze * 0.22
        )

    # Normalize H over opaque pixels using robust percentiles [p2..p98] -> [0.06..0.98]
    opaque_vals = raw_h[alpha > 0.5]
    if len(opaque_vals) > 64:
        p2, p98 = np.percentile(opaque_vals, [2.0, 98.0])
    else:
        p2, p98 = float(raw_h.min()), float(raw_h.max())
    span = max(float(p98 - p2), 1e-4)
    H_map = np.clip((raw_h - float(p2)) / span, 0.0, 1.0)
    H_map = 0.06 + H_map * 0.92
    H_map = np.clip((H_map - 0.5) * 1.18 + 0.5, 0.04, 1.0)

    # For Empire City, flatten harbor water plane below shoreline so towers rise above water.
    water_blend = None
    if archetype == "city":
        water_y = float(h) * 0.885
        water_blend = np.clip((yy_px - (water_y - 4.0)) / 10.0, 0.0, 1.0)
        H_map = H_map * (1.0 - water_blend) + 0.06 * water_blend

    # Zero out height smoothly in transparent sky so sky never casts shadows onto peaks.
    sky_mask = np.clip((alpha - 0.15) / 0.55, 0.0, 1.0)
    H_map = H_map * sky_mask

    # --- Step B: Multi-Scale 3x3 Scharr Normal Map ---
    h_fine = norm_gauss(H_map, mask, sigma=(0.9, 1.1))
    h_med = norm_gauss(H_map, mask, sigma=(3.5, 5.0))
    h_broad = norm_gauss(H_map, mask, sigma=(12.0, 18.0))

    gx1, gy1 = scharr_grad(h_fine)
    gx2, gy2 = scharr_grad(h_med)
    gx3, gy3 = scharr_grad(h_broad)
    dx = (0.45 * gx1 + 0.85 * gx2 + 1.35 * gx3) / 2.65
    dy = (0.45 * gy1 + 0.85 * gy2 + 1.35 * gy3) / 2.65

    nx = -dx * nrm_scale * 5.2
    ny = dy * nrm_scale * 2.6 + ny_bias
    nz = np.ones_like(nx)
    nlen = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx = nx / np.maximum(nlen, 1e-4)
    ny = ny / np.maximum(nlen, 1e-4)

    if water_blend is not None:
        nx = nx * (1.0 - water_blend) + 0.0 * water_blend
        ny = ny * (1.0 - water_blend) + 0.82 * water_blend

    nx = np.clip(nx, -0.90, 0.90)
    ny = np.clip(ny, -0.65, 0.90)

    # --- Step C: Multi-Radius Cavity Ambient Occlusion ---
    ao_blur1 = norm_gauss(H_map, mask, sigma=(4.5, 7.0))
    ao_blur2 = norm_gauss(H_map, mask, sigma=(16.0, 26.0))
    cav1 = np.maximum(0.0, ao_blur1 - H_map)
    cav2 = np.maximum(0.0, ao_blur2 - H_map)
    depth_term = (1.0 - H_map) * 0.26
    occ = np.clip((cav1 * 2.9 + cav2 * 2.3 + depth_term) * ao_strength * 1.45, 0.0, 0.82)
    ao = np.clip(1.0 - occ, 0.18, 1.0)
    ao = ao * sky_mask + 1.0 * (1.0 - sky_mask)

    # --- Step D: Pack & Resize RGB and H Separately (NO Pillow alpha premultiplication!) ---
    rgb_packed = np.stack([nx * 0.5 + 0.5, ny * 0.5 + 0.5, ao], axis=-1)
    im_rgb = Image.fromarray(np.clip(rgb_packed * 255.0, 0, 255).astype(np.uint8), "RGB").resize((NW, NH), Image.LANCZOS)
    im_h = Image.fromarray(np.clip(H_map * 255.0, 0, 255).astype(np.uint8), "L").resize((NW, NH), Image.LANCZOS)
    im_rgba = Image.merge("RGBA", (*im_rgb.split(), im_h))
    return np.asarray(im_rgba, dtype=np.uint8)


def extract_village_emissive(rgb, alpha, seed=0):
    """Detect small bright farmhouse/barn clusters in lower valley and add subtle warm window dots."""
    rng = np.random.default_rng(seed)
    h, w, _ = rgb.shape
    lum = luma(rgb)
    sat = np.max(rgb, axis=2) - np.min(rgb, axis=2)
    yy = (np.arange(h, dtype=np.float32) / h)[:, None]
    # Small bright low-saturation building walls inside opaque mid-lower valley
    cand = (lum > 0.62) & (sat < 0.18) & (alpha > 0.95) & (yy > 0.52) & (yy < 0.84)
    lbl, n = label(cand)
    em = np.zeros((h, w, 3), dtype=np.float32)
    for i in range(1, n + 1):
        ys, xs = np.nonzero(lbl == i)
        area = len(ys)
        if area < 12 or area > 700:
            continue
        bw = int(xs.max() - xs.min()) + 1
        bh = int(ys.max() - ys.min()) + 1
        if bw > 45 or bh > 28:
            continue
        cx, cy = int(xs.mean()), int(ys.mean())
        n_win = int(rng.integers(1, 3))
        for _ in range(n_win):
            wx = int(np.clip(cx + rng.integers(-max(1, bw // 3), max(2, bw // 3)), 0, w - 3))
            wy = int(np.clip(cy + rng.integers(-max(1, bh // 4), max(2, bh // 4)), 0, h - 3))
            col = np.array([1.0, rng.uniform(0.72, 0.86), rng.uniform(0.35, 0.52)], dtype=np.float32)
            em[wy:wy + 2, wx:wx + 2] = col
    im = Image.fromarray(np.clip(em * 255.0, 0, 255).astype(np.uint8), "RGB").resize((NW, NH), Image.BILINEAR)
    return np.clip(np.asarray(im, dtype=np.float32) * 1.45, 0, 255).astype(np.uint8)


def extract_city_emissive(night_path, crop_info, alpha_full, mirror_flag):
    """Extract pixel-aligned glowing windows from the AI midnight city edit."""
    y_top, y_bot, dst_top, dst_h = crop_info
    n_rgb = np.asarray(Image.open(night_path).convert("RGB"), dtype=np.float32) / 255.0
    sub = n_rgb[y_top:y_bot, :, :]
    im = Image.fromarray(np.clip(sub * 255.0, 0, 255).astype(np.uint8), "RGB").resize((HALF_W, dst_h), Image.LANCZOS)
    half_em = np.zeros((H, HALF_W, 3), dtype=np.float32)
    half_em[dst_top:, :, :] = np.asarray(im, dtype=np.float32) / 255.0
    full_em = wrap_360_em(half_em, mirror_flag)
    # Threshold out dark silhouettes & sky; keep crisp warm/cool lit windows & harbor reflections
    peak = np.max(full_em, axis=2)
    keep = np.clip((peak - 0.16) / 0.22, 0.0, 1.0)
    full_em = full_em * keep[:, :, None] * (alpha_full[:, :, None] > 0.75)
    im_out = Image.fromarray(np.clip(full_em * 255.0, 0, 255).astype(np.uint8), "RGB").resize((NW, NH), Image.LANCZOS)
    return np.asarray(im_out, dtype=np.uint8)


def periodic_fbm1d(n, octaves, seed=0):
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


def derive_near_from_far(full0_rgb, full0_a, mode, near_frac, seed=0):
    """Build a style-matched Layer 1 foreground parallax strip from the AI far painting's own lower band."""
    h, w, _ = full0_rgb.shape
    # Sample bottom ~26% strip from full0_rgb (where trees/talus/timberline live)
    src_h = int(round(h * 0.25))
    strip = full0_rgb[h - src_h:h, :, :].copy()
    # Roll horizontally by ~38% so near features never sit directly on top of identical far ones!
    shift = int(round(w * (0.37 if mode != "talus" else 0.35)))
    strip = np.roll(strip, shift, axis=1)
    # Slightly darken & enrich contrast so near ridge pops cleanly ahead of hazy far vista
    strip = np.clip(strip * (0.76 if mode == "talus" else 0.80), 0.0, 1.0)
    # Tile/stretch vertically into the target lower height (with slight extra margin for peaks)
    band_h = int(round(h * min(0.42, near_frac + 0.09)))
    strip_im = Image.fromarray(np.clip(strip * 255.0, 0, 255).astype(np.uint8), "RGB").resize((w, band_h), Image.LANCZOS)
    out_rgb = np.zeros((h, w, 3), dtype=np.float32)
    out_rgb[:h - band_h, :, :] = np.asarray(strip_im, dtype=np.float32)[0:1, :, :] / 255.0
    out_rgb[h - band_h:, :, :] = np.asarray(strip_im, dtype=np.float32) / 255.0

    # Sculpt a natural periodic silhouette curve!
    base_y = 1.0 - near_frac
    if mode == "talus":
        # Dip low through canyon notch (where far skyline dips lowest) so canyon opens with parallax!
        far_top = np.array([np.nonzero(full0_a[:, x] > 0.5)[0][0] / float(h) if np.any(full0_a[:, x] > 0.5) else 0.5 for x in range(w)], dtype=np.float32)
        notch = np.clip((far_top - 0.30) / 0.25, 0.0, 1.0)
        notch = gaussian_filter1d(notch, sigma=60.0, mode="wrap")
        undul = periodic_fbm1d(w, [(16, 1.0), (48, 0.5), (128, 0.25)], seed=seed) * 0.032
        y_curve = np.clip(base_y + notch * 0.14 + undul, 1.0 - near_frac - 0.06, 0.96)
    elif mode == "foliage_pine":
        undul = periodic_fbm1d(w, [(14, 1.0), (36, 0.45)], seed=seed) * 0.028
        rng = np.random.default_rng(seed + 13)
        n_trees = w // 12
        pos = np.linspace(0.0, w, n_trees, endpoint=False) + rng.uniform(-3.0, 3.0, n_trees)
        heights = rng.uniform(0.45, 1.0, n_trees) * 24.0
        widths = rng.uniform(3.5, 6.5, n_trees)
        xs = np.arange(w, dtype=np.float32)
        prof = np.zeros(w, dtype=np.float32)
        for px, ph, pw in zip(pos, heights, widths):
            d = np.minimum(np.abs(xs - px), w - np.abs(xs - px))
            m = d < pw
            if np.any(m):
                prof[m] = np.maximum(prof[m], ph * (1.0 - d[m] / pw) ** 0.85)
        y_curve = np.clip(base_y + undul - prof / float(h), 1.0 - near_frac - 0.08, 0.95)
    else:  # foliage_broad
        undul = periodic_fbm1d(w, [(12, 1.0), (32, 0.45)], seed=seed) * 0.025
        rng = np.random.default_rng(seed + 29)
        n_trees = w // 18
        pos = np.linspace(0.0, w, n_trees, endpoint=False) + rng.uniform(-5.0, 5.0, n_trees)
        heights = rng.uniform(0.5, 1.0, n_trees) * 18.0
        widths = rng.uniform(8.0, 15.0, n_trees)
        xs = np.arange(w, dtype=np.float32)
        prof = np.zeros(w, dtype=np.float32)
        for px, ph, pw in zip(pos, heights, widths):
            d = np.minimum(np.abs(xs - px), w - np.abs(xs - px))
            m = d < pw
            if np.any(m):
                u = d[m] / pw
                prof[m] = np.maximum(prof[m], ph * np.sqrt(np.clip(1.0 - u * u, 0.0, 1.0)))
        y_curve = np.clip(base_y + undul - prof / float(h), 1.0 - near_frac - 0.07, 0.95)

    yy = (np.arange(h, dtype=np.float32) / float(h))[:, None]
    out_a = np.clip((yy - y_curve[None, :]) * float(h) / 1.8 + 0.5, 0.0, 1.0)
    out_a[-2:, :] = 1.0
    return out_rgb, out_a


def extract_city_facade_emissive(full_rgb, full_a, seed=808):
    """Derive pixel-locked skyscraper window lights directly from the AI Empire City image."""
    rng = np.random.default_rng(seed)
    h, w, _ = full_rgb.shape
    lum = luma(full_rgb)
    # Identify the harbor shoreline (Empire City waterfront starts around y ~ 0.89..0.90)
    water_y = int(h * 0.885)
    # Strictly stay inside building silhouettes (eroded 5px so ZERO light ever spills into sky!)
    above_water = np.zeros((h, w), dtype=bool)
    above_water[:water_y - 4, :] = True
    inside = binary_erosion(full_a > 0.92, iterations=5) & above_water

    # Find distinct building columns separated by vertical sky gaps or sharp vertical edges
    gx = np.abs(np.roll(lum, -1, axis=1) - np.roll(lum, 1, axis=1))
    gx_blur = gaussian_filter(gx, sigma=(10.0, 1.2), mode=("nearest", "wrap"))
    # Segment skyline into realistic tower columns (approx 34..78 px wide each)
    em = np.zeros((h, w, 3), dtype=np.float32)
    x = 0
    while x < w:
        bw = int(rng.integers(32, 76))
        x1 = min(w, x + bw)
        if x1 - x < 16:
            break
        # Find top of tower in this column
        col_in = inside[:, x:x1]
        rows = np.nonzero(col_in.any(axis=1))[0]
        if len(rows) < 20:
            x = x1
            continue
        top_y = int(rows[0])
        bot_y = min(water_y - 8, int(rows[-1]))
        # Decide how lit this building is (~28% mostly dark, ~52% sparse, ~20% active office tower)
        roll = rng.random()
        if roll < 0.28:
            base_prob = 0.03
        elif roll < 0.80:
            base_prob = rng.uniform(0.08, 0.16)
        else:
            base_prob = rng.uniform(0.18, 0.28)
        pitch_y = int(rng.integers(6, 10))
        win_h = max(2, pitch_y - int(rng.integers(3, 5)))
        pitch_x = int(rng.integers(5, 9))
        win_w = max(2, pitch_x - int(rng.integers(2, 4)))
        # Detect darker glass panes locally so windows naturally align with the AI facade!
        local_lum = gaussian_filter(lum[:, x:x1], sigma=(4.0, 4.0), mode="nearest")
        is_dark_pane = lum[:, x:x1] < (local_lum * 1.04)

        for wy in range(top_y + 4, bot_y, pitch_y):
            r_state = rng.random()
            if r_state < 0.56:
                continue  # dark unlit floor
            t_roll = rng.random()
            if t_roll < 0.52:
                fcol = np.array([1.0, 0.77, 0.42], dtype=np.float32)
            elif t_roll < 0.84:
                fcol = np.array([0.98, 0.88, 0.68], dtype=np.float32)
            else:
                fcol = np.array([0.74, 0.86, 1.0], dtype=np.float32)
            f_mult = 2.4 if r_state > 0.89 else 1.0
            suite_left = 0
            for wx in range(x + 3, x1 - 3 - win_w, pitch_x):
                if suite_left > 0:
                    suite_left -= 1
                    lit = True
                elif rng.random() < base_prob * f_mult:
                    lit = True
                    suite_left = int(rng.integers(1, 4)) if r_state > 0.82 else 0
                else:
                    lit = False
                if not lit:
                    continue
                wy_end = min(bot_y, wy + win_h)
                wx_end = min(x1 - 3, wx + win_w)
                if np.all(col_in[wy:wy_end, wx - x:wx_end - x]):
                    # Bias brightness slightly higher where the AI facade already has glass
                    pane_hit = 1.0 if is_dark_pane[wy:wy_end, wx - x:wx_end - x].mean() > 0.35 else 0.72
                    em[wy:wy_end, wx:wx_end] = fcol * (rng.uniform(0.42, 0.88) * pane_hit)

        # Tiny red aviation beacon on occasional tall spires
        if top_y < int(h * 0.36) and rng.random() < 0.35:
            cx = (x + x1) // 2
            by = max(2, top_y + 1)
            if inside[by, cx]:
                em[by:by + 2, cx:cx + 2] = [1.0, 0.16, 0.12]
        x = x1

    # Add subtle harbor promenade lamp pinpricks along the shoreline
    for wx in range(12, w, 34):
        if rng.random() < 0.75:
            lamp_col = np.array([1.0, 0.80, 0.48], dtype=np.float32) if rng.random() < 0.72 else np.array([0.82, 0.90, 1.0], dtype=np.float32)
            em[water_y - 2:water_y, wx:min(w, wx + 2)] = lamp_col

    # Add subtle vertically-blurred shimmering reflections on the calm harbor water below water_y!
    src_band = em[water_y - 160:water_y, :, :]
    col_energy = src_band.mean(axis=0)  # (w, 3)
    col_energy = gaussian_filter1d(col_energy, sigma=3.0, axis=0, mode="wrap")
    col_energy = np.clip(col_energy * 2.2, 0.0, 0.55)
    for wy in range(water_y, h):
        t = (wy - water_y) / float(max(1, h - water_y))
        fade = (1.0 - t) ** 1.6
        shimmer = 0.55 + 0.45 * np.sin(wy * 1.7 + np.arange(w) * 0.19)
        em[wy, :, :] += col_energy * (fade * shimmer[:, None])

    im_out = Image.fromarray(np.clip(em * 255.0, 0, 255).astype(np.uint8), "RGB").resize((NW, NH), Image.LANCZOS)
    return np.asarray(im_out, dtype=np.uint8)


def process_track(tid):
    cfg = TRACK_CONFIG[tid]
    mirror = read_mirror_flag(tid)
    orig_top, _ = load_original_skyline_bounds(tid)
    print(f"Processing trk00{tid} ({cfg['name']}), mirror={mirror}, orig_top={orig_top:.3f}, near_mode={cfg['near_mode']}")

    # Clean stale files for this track first (e.g. old layer2 / shared emissive)
    for old in glob.glob(os.path.join(OUT_DIR, f"trk00{tid}_*")):
        os.remove(old)

    # Layer 0: Far vista (AI painting!)
    far_path = os.path.join(RAW_DIR, f"trk00{tid}_far.png")
    far_raw = np.asarray(Image.open(far_path).convert("RGB"), dtype=np.uint8)
    far_rgb, far_a = matte_flat_sky(far_raw, strict_city=(tid == 8))
    if tid == 0:
        # Smooth tiny stair-steps inherited along the hilltop ridge from the 64x64 reference.
        h_f, w_f = far_a.shape
        y_top_col = np.array([np.nonzero(far_a[:, x] > 0.5)[0][0] if np.any(far_a[:, x] > 0.5) else h_f for x in range(w_f)], dtype=np.float32)
        y_smooth = gaussian_filter1d(y_top_col, sigma=18.0, mode="nearest")
        yy_f = np.arange(h_f, dtype=np.float32)[:, None]
        smooth_mask = np.clip((yy_f - (y_smooth[None, :] + 1.5)) / 2.0 + 0.5, 0.0, 1.0)
        far_a = np.minimum(far_a, smooth_mask)
    far_rgb = delight_albedo(far_rgb, far_a, strength=cfg["delight"])
    far_rgb = cap_snow_brightness(far_rgb, max_lum=0.84)
    half0_rgb, half0_a, _ = fit_layer_canvas(far_rgb, far_a, orig_top)
    full0_rgb, full0_a = wrap_360(half0_rgb, half0_a, mirror)
    nrm0 = compute_depth_normal_ao(
        full0_rgb, full0_a,
        archetype=cfg["archetype"],
        nrm_scale=cfg["nrm_scale"],
        ny_bias=cfg["ny_bias"],
        ao_strength=cfg["ao_strength"],
    )
    rgba0 = np.dstack([np.clip(full0_rgb * 255.0, 0, 255).astype(np.uint8), np.clip(full0_a * 255.0, 0, 255).astype(np.uint8)])
    Image.fromarray(rgba0, "RGBA").save(os.path.join(OUT_DIR, f"trk00{tid}_layer0.png"))
    Image.fromarray(nrm0, "RGBA").save(os.path.join(OUT_DIR, f"trk00{tid}_layer0_nrm.png"))

    # Layer 1: Near foreground parallax strip
    near_mode = cfg["near_mode"]
    if near_mode == "ai":
        near_path = os.path.join(RAW_DIR, f"trk00{tid}_near.png")
        near_raw = np.asarray(Image.open(near_path).convert("RGB"), dtype=np.uint8)
        near_rgb, near_a = matte_flat_sky(near_raw, strict_city=False)
        near_rgb = delight_albedo(near_rgb, near_a, strength=cfg["delight"] * 0.7)
        near_rgb = cap_snow_brightness(near_rgb, max_lum=0.82)
        near_top = 1.0 - cfg["near_frac"]
        half1_rgb, half1_a, _ = fit_layer_canvas(near_rgb, near_a, near_top)
        full1_rgb, full1_a = wrap_360(half1_rgb, half1_a, mirror)
        nrm1 = compute_depth_normal_ao(
            full1_rgb, full1_a,
            archetype="near_talus" if cfg["archetype"] == "canyon" else cfg["archetype"],
            nrm_scale=cfg["nrm_scale"] * 0.9,
            ny_bias=cfg["ny_bias"] * 0.9,
            ao_strength=cfg["ao_strength"] * 0.95,
        )
        rgba1 = np.dstack([np.clip(full1_rgb * 255.0, 0, 255).astype(np.uint8), np.clip(full1_a * 255.0, 0, 255).astype(np.uint8)])
        Image.fromarray(rgba1, "RGBA").save(os.path.join(OUT_DIR, f"trk00{tid}_layer1.png"))
        Image.fromarray(nrm1, "RGBA").save(os.path.join(OUT_DIR, f"trk00{tid}_layer1_nrm.png"))
    elif near_mode != "none":
        full1_rgb, full1_a = derive_near_from_far(full0_rgb, full0_a, near_mode, cfg["near_frac"], seed=200 + tid)
        full1_rgb = delight_albedo(full1_rgb, full1_a, strength=cfg["delight"] * 0.7)
        nrm1 = compute_depth_normal_ao(
            full1_rgb, full1_a,
            archetype="near_talus" if near_mode == "talus" else "near_foliage",
            nrm_scale=cfg["nrm_scale"] * 0.85,
            ny_bias=cfg["ny_bias"] * 0.9,
            ao_strength=cfg["ao_strength"] * 0.95,
        )
        rgba1 = np.dstack([np.clip(full1_rgb * 255.0, 0, 255).astype(np.uint8), np.clip(full1_a * 255.0, 0, 255).astype(np.uint8)])
        Image.fromarray(rgba1, "RGBA").save(os.path.join(OUT_DIR, f"trk00{tid}_layer1.png"))
        Image.fromarray(nrm1, "RGBA").save(os.path.join(OUT_DIR, f"trk00{tid}_layer1_nrm.png"))

    # Emissive maps
    if tid == 8:
        em0 = extract_city_facade_emissive(full0_rgb, full0_a, seed=808)
        Image.fromarray(em0, "RGB").save(os.path.join(OUT_DIR, "trk008_layer0_em.png"))
    elif cfg["valley_village"]:
        em0 = extract_village_emissive(full0_rgb, full0_a, seed=100 + tid)
        Image.fromarray(em0, "RGB").save(os.path.join(OUT_DIR, f"trk00{tid}_layer0_em.png"))


def write_config():
    lines = [
        "# Generated by tools/process_ai_backdrops.py (2-layer AI parallax backdrops)",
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


def _load_rgba_separate_resize(path, size):
    """Resize RGB and A channels independently to avoid Pillow alpha premultiplication."""
    im = Image.open(path).convert("RGBA")
    r, g, b, a = im.split()
    rgb_im = Image.merge("RGB", (r, g, b)).resize(size, Image.LANCZOS)
    a_im = a.resize(size, Image.LANCZOS)
    rgb_arr = np.asarray(rgb_im, dtype=np.float32) / 255.0
    a_arr = np.asarray(a_im, dtype=np.float32) / 255.0
    return np.dstack([rgb_arr, a_arr])


def render_preview():
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    pw, ph = 1024, 128
    # 1) Diagnostic Depth (A) / Normal (RG) / AO (B) sheet for layer0 of every track
    diag_rows = []
    dw, dh = 512, 64
    for tid in sorted(TRACK_CONFIG):
        cfg = TRACK_CONFIG[tid]
        nrm_rgba = _load_rgba_separate_resize(os.path.join(OUT_DIR, f"trk00{tid}_layer0_nrm.png"), (dw, dh))
        h_vis = np.repeat(nrm_rgba[:, :, 3:4], 3, axis=2)
        n_vis = np.dstack([nrm_rgba[:, :, 0], nrm_rgba[:, :, 1], np.full((dh, dw), 0.85, dtype=np.float32)])
        ao_vis = np.repeat(nrm_rgba[:, :, 2:3], 3, axis=2)
        diag_rows.append((f"trk00{tid} {cfg['name']}", np.clip(np.concatenate([h_vis, n_vis, ao_vis], axis=1) * 255.0, 0, 255).astype(np.uint8)))
    pad = 8
    diag_sheet = Image.new("RGB", (dw * 3 + 220, len(diag_rows) * (dh + pad) + pad + 24), (20, 20, 28))
    ddr = ImageDraw.Draw(diag_sheet)
    ddr.text((214, 6), "HEIGHT / DEPTH (Alpha)", fill=(235, 235, 240))
    ddr.text((214 + dw, 6), "NORMALS (R=nx, G=ny)", fill=(235, 235, 240))
    ddr.text((214 + dw * 2, 6), "AMBIENT OCCLUSION (B)", fill=(235, 235, 240))
    for idx, (label_s, img_arr) in enumerate(diag_rows):
        y = 24 + pad + idx * (dh + pad)
        ddr.text((8, y + dh // 2 - 6), label_s, fill=(235, 235, 240))
        diag_sheet.paste(Image.fromarray(img_arr, "RGB"), (214, y))
    diag_path = os.path.join(PREVIEW_DIR, "depth_nrm_ao_preview.png")
    diag_sheet.save(diag_path)
    print("Saved depth/normal/AO diagnostic:", diag_path)

    # 2) Lit + 6-tap shadow-marched preview across 06:00, 12:00, 18:00, 00:00
    scenarios = [
        ("06:00 Sunrise E", np.array([-0.82, 0.22, 0.53]), np.array([1.10, 0.62, 0.30]), np.array([0.19, 0.20, 0.33]), np.array([0.90, 0.56, 0.36]), np.array([0.24, 0.32, 0.54]), 0.22),
        ("12:00 Noon",      np.array([0.0, 0.90, 0.44]),   np.array([0.98, 0.95, 0.88]), np.array([0.26, 0.33, 0.45]), np.array([0.74, 0.85, 0.94]), np.array([0.38, 0.66, 0.95]), 0.0),
        ("18:00 Sunset W",  np.array([0.82, 0.22, 0.53]),  np.array([1.10, 0.62, 0.30]), np.array([0.19, 0.20, 0.33]), np.array([0.88, 0.46, 0.30]), np.array([0.17, 0.22, 0.45]), 0.22),
        ("00:00 Night",     np.array([0.0, 0.85, 0.52]),   np.array([0.032, 0.044, 0.072]), np.array([0.012, 0.018, 0.034]), np.array([0.07, 0.09, 0.14]), np.array([0.024, 0.031, 0.07]), 0.48),
    ]
    steps = [1.0, 2.1, 3.6, 5.5, 8.0, 11.0]
    rows = []
    for tid in sorted(TRACK_CONFIG):
        cfg = TRACK_CONFIG[tid]
        n_layers = 1 if cfg["near_mode"] == "none" else 2
        cols = [_load_rgba_separate_resize(os.path.join(OUT_DIR, f"trk00{tid}_layer{k}.png"), (pw, ph)) for k in range(n_layers)]
        nrms = [_load_rgba_separate_resize(os.path.join(OUT_DIR, f"trk00{tid}_layer{k}_nrm.png"), (pw, ph)) for k in range(n_layers)]
        ems = []
        for k in range(n_layers):
            lp = os.path.join(OUT_DIR, f"trk00{tid}_layer{k}_em.png")
            ems.append(np.asarray(Image.open(lp).convert("RGB").resize((pw, ph), Image.LANCZOS), dtype=np.float32) / 255.0 if os.path.exists(lp) else None)
        ang = np.linspace(0.0, 2.0 * np.pi, pw, endpoint=False, dtype=np.float32)[None, :]
        fx, fz = -np.sin(ang), -np.cos(ang)
        tx, tz = -fz, fx
        yy_grid = np.linspace(0.0, 1.0, ph, dtype=np.float32)[:, None]
        xx_idx = np.arange(pw, dtype=np.float32)[None, :]
        yy_idx = np.arange(ph, dtype=np.float32)[:, None]
        for sname, ldir, scol, acol, horcol, skytop, estr in scenarios:
            ld = ldir / np.linalg.norm(ldir)
            out = skytop[None, None, :] * (1.0 - yy_grid[:, :, None]) + horcol[None, None, :] * yy_grid[:, :, None]
            sun_lum = float(np.dot(scol, [0.299, 0.587, 0.114]))
            amb_lum = float(np.dot(acol, [0.299, 0.587, 0.114]))
            shadow_enable = float(np.clip((sun_lum / max(sun_lum + amb_lum, 1e-4) - 0.36) * 2.4, 0.0, 1.0))
            for k in range(n_layers):
                c = cols[k]
                a = c[:, :, 3:4]
                nrm = nrms[k]
                nx = nrm[:, :, 0] * 2.0 - 1.0
                ny = nrm[:, :, 1] * 2.0 - 1.0
                nz = np.sqrt(np.clip(1.0 - nx * nx - ny * ny, 0.08, 1.0))
                ao = (0.28 + 0.72 * nrm[:, :, 2])[:, :, None]
                h0 = nrm[:, :, 3]
                N_x = tx * nx + fx * nz
                N_y = ny
                N_z = tz * nx + fz * nz
                raw_ndotl = N_x * ld[0] + N_y * ld[1] + N_z * ld[2]
                diff = np.clip((raw_ndotl + 0.08) / 1.08, 0.0, 1.0)
                shadow = np.ones((ph, pw), dtype=np.float32)
                if shadow_enable > 0.02:
                    sun_u = ld[0] * tx + ld[2] * tz
                    sun_y = float(ld[1])
                    sun_z = ld[0] * fx + ld[2] * fz
                    du_px = sun_u * 0.0042 * pw
                    dv_px = -sun_y * 0.024 * ph
                    ray_slope = 0.018 + (0.095 - 0.018) * np.clip(np.maximum(sun_z, 0.0) * 0.70 + sun_y * 0.50, 0.0, 1.0)
                    occ = np.zeros((ph, pw), dtype=np.float32)
                    for st in steps:
                        sx = np.rint(xx_idx + du_px * st).astype(np.int32) % pw
                        sy_f = yy_idx + dv_px * st
                        valid = sy_f >= 0.0
                        sy = np.clip(np.rint(sy_f).astype(np.int32), 0, ph - 1)
                        h_s = h0[sy, sx]
                        delta = h_s - (h0 + ray_slope * st)
                        pen = np.where(valid & (delta > 0.0), np.clip(delta * (5.2 / (1.0 + st * 0.22)), 0.0, 1.0), 0.0)
                        occ = np.maximum(occ, pen)
                    shadow = 1.0 - occ * (0.82 * shadow_enable)
                lit = c[:, :, :3] * (acol[None, None, :] * ao + scol[None, None, :] * (diff * shadow)[:, :, None])
                base_haze = cfg["haze"][k]
                depth_haze = (1.0 - h0) * (0.14 * (1.0 - float(k) * 0.35))
                haze_amt = np.clip(base_haze + depth_haze * (1.0 - base_haze), 0.0, 0.92)[:, :, None]
                rgb_k = lit * (1.0 - haze_amt) + horcol[None, None, :] * haze_amt
                if ems[k] is not None and (cfg["emask"] & (1 << k)) and estr > 0.0:
                    rgb_k = rgb_k + ems[k] * estr * (1.0 - haze_amt * 0.55)
                out = out * (1.0 - a) + rgb_k * a
            rows.append((f"trk00{tid} {cfg['name']} — {sname}", np.clip(out * 255.0, 0, 255).astype(np.uint8)))
    sheet = Image.new("RGB", (pw + 220, len(rows) * (ph + pad) + pad), (20, 20, 28))
    dr = ImageDraw.Draw(sheet)
    for idx, (label_s, img_arr) in enumerate(rows):
        y = pad + idx * (ph + pad)
        dr.text((8, y + ph // 2 - 6), label_s, fill=(235, 235, 240))
        sheet.paste(Image.fromarray(img_arr, "RGB"), (214, y))
    out_path = os.path.join(PREVIEW_DIR, "ai_preview.png")
    sheet.save(out_path)
    print("Saved AI preview:", out_path)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    targets = [int(a) for a in sys.argv[1:]] if len(sys.argv) > 1 else sorted(TRACK_CONFIG)
    for tid in targets:
        if tid in TRACK_CONFIG:
            process_track(tid)
    write_config()
    render_preview()
    print("Done! Final AI parallax backdrops written to", OUT_DIR)


if __name__ == "__main__":
    main()
