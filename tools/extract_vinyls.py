#!/usr/bin/env python3
"""Extract 40 vinyl decals from tmp_vinyls/*.jpeg into assets/vinyls/."""

from __future__ import annotations

import os
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "tmp_vinyls"
OUT_DIR = ROOT / "assets" / "vinyls"
DECAL_DIR = OUT_DIR / "decals"
ATLAS_PATH = OUT_DIR / "vinyl-atlas.png"
MANIFEST_PATH = OUT_DIR / "manifest.txt"
CONTACT_PATH = Path(
    "/home/leo/.gemini/antigravity/brain/66b13292-4e6d-4459-bf5c-22c011f11b5d/scratch/vinyl_contact_sheet.png"
)

SHEET_1 = "Gemini_Generated_Image_4ec15614515fede6.jpeg"
SHEET_2 = "Gemini_Generated_Image_b1529685cd9851ca.jpeg"
SHEET_3 = "Gemini_Generated_Image_fb9dd6df080b67a0.jpeg"

# (id, display_name, sheet, roi=(x0,y0,x1,y1), category, tintable, strip, extra_seed_points_in_roi_or_None, clip_poly_or_None)
# Note: clip_poly is in sheet pixel coordinates to cleanly separate diagonally neighboring decals.
VINYLS = [
    # --- Sheet 1 (12 vinyls) ---
    ("usa_flag", "USA Flag", SHEET_1, (55, 60, 1000, 470), "color", 0, 0, None,
     [(55, 60), (1000, 60), (1000, 415), (650, 415), (275, 420), (150, 470), (55, 470)]),
    ("rising_sun", "Rising Sun", SHEET_1, (970, 55, 1675, 470), "color", 0, 0, None, None),
    ("uk_flag", "UK Flag", SHEET_1, (65, 415, 720, 825), "color", 0, 0, None,
     [(65, 468), (290, 455), (560, 415), (720, 415), (720, 825), (65, 825)]),
    ("checkered_wave", "Checkered Wave", SHEET_1, (750, 465, 1665, 800), "color", 0, 0, None,
     [(750, 465), (1665, 465), (1665, 760), (1250, 760), (1200, 800), (750, 800)]),
    ("shark_mouth", "Shark Mouth", SHEET_1, (75, 825, 920, 1220), "color", 0, 0, None, None),
    ("eight_ball", "Flaming 8-Ball", SHEET_1, (975, 760, 1640, 1170), "color", 0, 0, None,
     [(975, 760), (1640, 760), (1640, 1035), (1480, 1035), (1375, 1095), (1325, 1170), (975, 1170)]),
    ("winged_pistons", "Winged Pistons", SHEET_1, (60, 1200, 735, 1600), "color", 0, 0, None, None),
    ("skull_bomb", "Skull Bomb", SHEET_1, (745, 1180, 1185, 1595), "color", 0, 0, None, None),
    ("scorpion", "Scorpion", SHEET_1, (1168, 1095, 1680, 1610), "color", 0, 0, None, None),
    ("barbed_wire", "Barbed Wire", SHEET_1, (70, 1620, 1660, 1780), "strip", 1, 1, None, None),
    ("checkered_fade", "Checkered Fade", SHEET_1, (70, 1805, 1625, 1982), "strip", 1, 1, None, None),
    ("tribal_wings", "Tribal Wings", SHEET_1, (68, 2020, 1660, 2252), "mono", 1, 0, None, None),

    # --- Sheet 2 (16 vinyls) ---
    ("ace_skull", "Ace Skull", SHEET_2, (95, 85, 595, 570), "color", 0, 0, None, None),
    ("flame_red", "Classic Flame", SHEET_2, (640, 110, 1270, 530), "color", 0, 0, None, None),
    ("biker_hand", "Biker Hand", SHEET_2, (1290, 85, 1625, 568), "color", 0, 0, None, None),
    ("winged_heart", "Winged Heart", SHEET_2, (80, 640, 620, 980), "color", 0, 0, None, None),
    ("samurai", "Samurai Oni", SHEET_2, (642, 575, 1088, 1042), "color", 0, 0, None, None),
    ("sakura", "Sakura Branch", SHEET_2, (1125, 598, 1650, 1005), "color", 0, 0, None, None),
    ("tech_hex", "Tech Hex", SHEET_2, (82, 1085, 1008, 1412), "color", 0, 0, None, None),
    ("dragon", "Tribal Dragon", SHEET_2, (1050, 1024, 1640, 1476), "mono", 1, 0, None, None),
    ("speed_slash_1", "Speed Slash 1", SHEET_2, (88, 1478, 835, 1622), "strip", 1, 1, None, None),
    ("twin_dash_strip", "Twin Dash Strip", SHEET_2, (895, 1478, 1645, 1622), "strip", 1, 1, None, None),
    ("chevron_strip", "Chevron Strip", SHEET_2, (88, 1660, 838, 1822), "strip", 1, 1, None, None),
    ("speed_slash_2", "Speed Slash 2", SHEET_2, (892, 1660, 1645, 1822), "strip", 1, 1, None, None),
    ("tribal_1", "Tribal 1", SHEET_2, (88, 1862, 830, 2038), "mono", 1, 0, None, None),
    ("tribal_2", "Tribal 2", SHEET_2, (890, 1860, 1645, 2038), "mono", 1, 0, None, None),
    ("tribal_3", "Tribal 3", SHEET_2, (88, 2062, 830, 2224), "mono", 1, 0, None, None),
    ("tribal_4", "Tribal 4", SHEET_2, (890, 2060, 1645, 2242), "mono", 1, 0, None, None),

    # --- Sheet 3 (12 vinyls) ---
    ("cobra", "Cobra", SHEET_3, (92, 98, 560, 608), "color", 0, 0, None, None),
    ("panther", "Black Panther", SHEET_3, (612, 110, 1118, 594), "color", 0, 0, None, None),
    ("crossed_flags", "Crossed Flags", SHEET_3, (1122, 150, 1660, 558), "color", 0, 0, None, None),
    ("lightning", "Lightning Bolt", SHEET_3, (132, 642, 540, 1140), "color", 0, 0, None, None),
    ("spiderweb", "Spiderweb", SHEET_3, (605, 622, 1125, 1145), "mono", 1, 0, None, None),
    ("blue_flame", "Blue Flame", SHEET_3, (1175, 620, 1612, 1126), "color", 0, 0, None, None),
    ("long_flame", "Long Flame", SHEET_3, (90, 1190, 945, 1536), "color", 0, 0, None, None),
    ("black_flame", "Black Flame", SHEET_3, (960, 1148, 1242, 1560), "mono", 1, 0, None, None),
    ("claw_marks", "Claw Marks", SHEET_3, (1274, 1158, 1635, 1568), "mono", 1, 0, None, None),
    ("stripe_twin", "Twin Stripe", SHEET_3, (88, 1612, 1640, 1796), "strip", 1, 1, None, None),
    ("stripe_triple", "Triple Stripe", SHEET_3, (88, 1856, 1640, 2056), "strip", 1, 1, None, None),
    ("stripe_taper", "Taper Stripe", SHEET_3, (88, 2116, 1640, 2210), "strip", 1, 1, None, None),
]


def extract_mono(rgb: np.ndarray, roi_mask: np.ndarray) -> np.ndarray:
    """Convert black-on-white artwork to tintable white RGBA with smooth AA alpha."""
    f = rgb.astype(np.float32)
    luma = 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]
    # Also consider chroma just in case of slight JPEG tinting
    alpha = np.clip((242.0 - luma) / 170.0, 0.0, 1.0)
    alpha[~roi_mask] = 0.0
    # Denoise faint JPEG ringing
    alpha[alpha < 0.06] = 0.0
    alpha[alpha > 0.94] = 1.0
    # Remove isolated 1-2px specks
    solid = alpha > 0.15
    lbl, n = ndimage.label(solid)
    if n > 0:
        sizes = ndimage.sum(solid, lbl, range(1, n + 1))
        small = np.isin(lbl, [i + 1 for i, s in enumerate(sizes) if s < 12])
        alpha[small] = 0.0
    out = np.zeros((rgb.shape[0], rgb.shape[1], 4), dtype=np.uint8)
    out[..., :3] = 255
    out[..., 3] = np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8)
    return out


def extract_color(rgb: np.ndarray, roi_mask: np.ndarray, extra_seeds=None) -> np.ndarray:
    """Remove exterior white background via flood-fill, preserving interior whites."""
    h, w, _ = rgb.shape
    mx = rgb.max(axis=2).astype(np.int16)
    mn = rgb.min(axis=2).astype(np.int16)
    sat = mx - mn

    # Pixels eligible as background: bright and nearly neutral white
    bg_cand = (mn >= 224) & (sat <= 30)
    bg_cand |= ~roi_mask

    # Flood-fill from all border pixels (4-connected)
    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    def push(x: int, y: int) -> None:
        if 0 <= x < w and 0 <= y < h and not visited[y, x] and bg_cand[y, x]:
            visited[y, x] = True
            q.append((x, y))

    for x in range(w):
        push(x, 0)
        push(x, h - 1)
    for y in range(h):
        push(0, y)
        push(w - 1, y)
    if extra_seeds:
        for sx, sy in extra_seeds:
            push(sx, sy)

    while q:
        x, y = q.popleft()
        if x > 0 and not visited[y, x - 1] and bg_cand[y, x - 1]:
            visited[y, x - 1] = True
            q.append((x - 1, y))
        if x + 1 < w and not visited[y, x + 1] and bg_cand[y, x + 1]:
            visited[y, x + 1] = True
            q.append((x + 1, y))
        if y > 0 and not visited[y - 1, x] and bg_cand[y - 1, x]:
            visited[y - 1, x] = True
            q.append((x, y - 1))
        if y + 1 < h and not visited[y + 1, x] and bg_cand[y + 1, x]:
            visited[y + 1, x] = True
            q.append((x, y + 1))

    # Build initial foreground alpha
    fg = (~visited) & roi_mask

    # Remove tiny stray JPEG speckles detached from art
    lbl, n = ndimage.label(fg)
    if n > 0:
        sizes = ndimage.sum(fg, lbl, range(1, n + 1))
        keep = np.isin(lbl, [i + 1 for i, s in enumerate(sizes) if s >= 20])
        visited |= fg & (~keep)
        fg = keep

    # Soft AA feathering ONLY along the exterior boundary band (within 2px of visited background)
    bg_adj1 = ndimage.binary_dilation(visited, iterations=1) & fg
    bg_adj2 = ndimage.binary_dilation(visited, iterations=2) & fg

    f = rgb.astype(np.float32)
    luma = 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]
    sat_f = (f.max(axis=2) - f.min(axis=2))

    alpha = fg.astype(np.float32)
    # In the 2px exterior fringe, bright neutral pixels get smooth alpha fade (removes white halos)
    fringe = bg_adj2 & (sat_f < 48.0) & (luma > 180.0)
    fringe_alpha = np.clip((244.0 - luma) / 64.0, 0.0, 1.0)
    alpha[fringe] = np.minimum(alpha[fringe], fringe_alpha[fringe])

    # In the 1px outermost pixel ring, also suppress pale whitish bleed slightly more
    outer_fringe = bg_adj1 & (sat_f < 36.0) & (luma > 155.0)
    outer_alpha = np.clip((238.0 - luma) / 83.0, 0.0, 1.0)
    alpha[outer_fringe] = np.minimum(alpha[outer_fringe], outer_alpha[outer_fringe])

    # Edge color decontamination against pure white background (255,255,255)
    rgb_out = f.copy()
    decontam = bg_adj2 & (alpha > 0.05) & (alpha < 0.98)
    if np.any(decontam):
        a = alpha[decontam, None]
        rgb_out[decontam] = np.clip((rgb_out[decontam] - 255.0 * (1.0 - a)) / np.maximum(a, 0.15), 0.0, 255.0)

    # Zero RGB on fully transparent pixels for cleaner mip filtering
    rgb_out[alpha < 0.02] = 0.0
    alpha[alpha < 0.02] = 0.0

    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., :3] = np.clip(np.round(rgb_out), 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8)
    return out


def tight_crop(rgba: np.ndarray, pad: int = 4) -> np.ndarray:
    alpha = rgba[..., 3]
    ys, xs = np.where(alpha > 12)
    if len(ys) == 0:
        raise ValueError("Extracted decal is empty!")
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(rgba.shape[1], int(xs.max()) + 1 + pad)
    y1 = min(rgba.shape[0], int(ys.max()) + 1 + pad)
    return rgba[y0:y1, x0:x1]


def main() -> None:
    DECAL_DIR.mkdir(parents=True, exist_ok=True)
    for old in DECAL_DIR.glob("*.png"):
        old.unlink()

    sheets: dict[str, np.ndarray] = {}
    for _, _, sname, *_ in VINYLS:
        if sname not in sheets:
            sheets[sname] = np.array(Image.open(SRC_DIR / sname).convert("RGB"))

    extracted: list[dict] = []
    for vid, name, sname, (x0, y0, x1, y1), cat, tintable, strip, seeds, clip_poly in VINYLS:
        sheet = sheets[sname]
        rgb = sheet[y0:y1, x0:x1]
        h, w, _ = rgb.shape
        if clip_poly is not None:
            mask_img = Image.new("L", (w, h), 0)
            draw = ImageDraw.Draw(mask_img)
            shifted = [(px - x0, py - y0) for (px, py) in clip_poly]
            draw.polygon(shifted, fill=255)
            roi_mask = np.array(mask_img) > 127
        else:
            roi_mask = np.ones((h, w), dtype=bool)

        if tintable:
            rgba = extract_mono(rgb, roi_mask)
        else:
            rgba = extract_color(rgb, roi_mask, extra_seeds=seeds)

        pad = 0 if strip else 4
        cropped = tight_crop(rgba, pad=pad)
        # For strips, keep 2px vertical transparent breathing room inside the individual PNG only if not tight
        out_path = DECAL_DIR / f"{vid}.png"
        Image.fromarray(cropped, mode="RGBA").save(out_path)
        ch, cw = cropped.shape[:2]
        extracted.append({
            "id": vid,
            "name": name,
            "category": cat,
            "tintable": tintable,
            "strip": strip,
            "rgba": cropped,
            "aspect": cw / max(1.0, float(ch)),
        })
        print(f"  [{cat:5s}] {vid:18s} {cw:4d}x{ch:<4d} aspect={cw/ch:.2f}")

    # Pack into 2048x2048 RGBA8 atlas
    atlas_w, atlas_h = 2048, 2048
    atlas = np.zeros((atlas_h, atlas_w, 4), dtype=np.uint8)

    strips = [e for e in extracted if e["strip"] == 1]
    decals = [e for e in extracted if e["strip"] == 0]
    assert len(strips) == 9, f"Expected 9 strips, got {len(strips)}"
    assert len(decals) == 31, f"Expected 31 decals, got {len(decals)}"

    manifest_lines: list[str] = []

    # Strips: 3 columns x 3 rows at top, cell 680x160 (total 2040x480)
    sc_w, sc_h = 680, 160
    s_pad_x, s_pad_y = 8, 10
    for idx, e in enumerate(strips):
        col = idx % 3
        row = idx // 3
        cx = 4 + col * sc_w
        cy = row * sc_h
        inner_w = sc_w - 2 * s_pad_x
        inner_h = sc_h - 2 * s_pad_y

        im = Image.fromarray(e["rgba"], mode="RGBA")
        # Fit preserving height for strips, stretch/fit to fill cell width
        rw = inner_w
        rh = int(round(min(inner_h, max(48, e["rgba"].shape[0] * (inner_w / e["rgba"].shape[1])))))
        # Wait: ensure thin stripes stay sharp vertically by filling proportionally up to inner_h
        rh = max(24, min(inner_h, int(round(im.height * (inner_w / im.width)))))
        # If the strip is very tall-ish (like speed_slash) cap to inner_h and keep full width
        resized = np.array(im.resize((rw, rh), Image.Resampling.LANCZOS))
        px = cx + s_pad_x
        py = cy + (sc_h - rh) // 2
        atlas[py:py + rh, px:px + rw] = resized
        # Edge-extrude horizontally into gutter to eliminate seam artifacts with mipmaps
        for g in range(1, s_pad_x):
            atlas[py:py + rh, px - g] = resized[:, 0]
            atlas[py:py + rh, px + rw - 1 + g] = resized[:, -1]

        u0 = px / atlas_w
        v0 = py / atlas_h
        u1 = (px + rw) / atlas_w
        v1 = (py + rh) / atlas_h
        manifest_lines.append(
            f"{e['id']}|{e['name']}|{e['category']}|{e['tintable']}|{e['strip']}|"
            f"{u0:.6f}|{v0:.6f}|{u1:.6f}|{v1:.6f}|{e['aspect']:.4f}"
        )

    # Decals (mono + color): 7 columns x 5 rows starting at y=488, cell 288x288 (total 2016x1440)
    dc_w, dc_h = 288, 288
    d_pad = 10
    d_top = 488
    for idx, e in enumerate(decals):
        col = idx % 7
        row = idx // 7
        cx = 16 + col * dc_w
        cy = d_top + row * dc_h
        inner = dc_w - 2 * d_pad

        im = Image.fromarray(e["rgba"], mode="RGBA")
        scale = min(inner / im.width, inner / im.height)
        rw = max(1, int(round(im.width * scale)))
        rh = max(1, int(round(im.height * scale)))
        resized = np.array(im.resize((rw, rh), Image.Resampling.LANCZOS))
        px = cx + (dc_w - rw) // 2
        py = cy + (dc_h - rh) // 2
        atlas[py:py + rh, px:px + rw] = resized

        u0 = px / atlas_w
        v0 = py / atlas_h
        u1 = (px + rw) / atlas_w
        v1 = (py + rh) / atlas_h
        manifest_lines.append(
            f"{e['id']}|{e['name']}|{e['category']}|{e['tintable']}|{e['strip']}|"
            f"{u0:.6f}|{v0:.6f}|{u1:.6f}|{v1:.6f}|{e['aspect']:.4f}"
        )

    Image.fromarray(atlas, mode="RGBA").save(ATLAS_PATH)
    MANIFEST_PATH.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    print(f"Saved atlas {ATLAS_PATH} ({atlas_w}x{atlas_h}) and manifest {MANIFEST_PATH} ({len(manifest_lines)} entries)")

    # Build visual contact sheet on a dark navy/checkerboard background so halos & trapped white pop out!
    cols = 5
    rows = (len(extracted) + cols - 1) // cols
    tw, th = 260, 175
    cw_img = cols * tw
    ch_img = rows * th
    bg = np.zeros((ch_img, cw_img, 3), dtype=np.uint8)
    yy, xx = np.indices((ch_img, cw_img))
    checker = ((xx // 16) + (yy // 16)) % 2
    bg[checker == 0] = (24, 38, 66)
    bg[checker == 1] = (40, 58, 92)
    sheet_im = Image.fromarray(bg, mode="RGB")
    draw = ImageDraw.Draw(sheet_im)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
    except OSError:
        font = ImageFont.load_default()

    for idx, e in enumerate(extracted):
        c = idx % cols
        r = idx // cols
        x0 = c * tw
        y0 = r * th
        draw.rectangle([x0 + 2, y0 + 2, x0 + tw - 3, y0 + th - 3], outline=(90, 120, 165), width=1)
        rgba = e["rgba"].copy()
        if e["tintable"]:
            # Tint mono/strips bright cyan-gold on the contact sheet so we see alpha cleanly!
            rgba[..., 0] = 255
            rgba[..., 1] = 210
            rgba[..., 2] = 60
        im = Image.fromarray(rgba, mode="RGBA")
        max_w, max_h = tw - 18, th - 34
        sc = min(max_w / im.width, max_h / im.height)
        rw = max(1, int(round(im.width * sc)))
        rh = max(1, int(round(im.height * sc)))
        im_s = im.resize((rw, rh), Image.Resampling.LANCZOS)
        px = x0 + (tw - rw) // 2
        py = y0 + 8 + (max_h - rh) // 2
        sheet_im.paste(im_s, (px, py), im_s)
        tag = f"{e['id']} ({e['category'][0].upper()})"
        draw.text((x0 + 8, y0 + th - 22), tag, fill=(235, 240, 250), font=font)

    CONTACT_PATH.parent.mkdir(parents=True, exist_ok=True)
    sheet_im.save(CONTACT_PATH)
    print(f"Saved contact sheet {CONTACT_PATH}")


if __name__ == "__main__":
    main()
