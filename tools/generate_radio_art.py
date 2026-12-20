#!/usr/bin/env python3
"""Generate the game-ready 1998 Single-DIN car stereo radio popup art:

    assets/radio/deck-atlas.png   (528x308 RGBA: Tile 0 clean faceplate, Tile 1 glass reflection)
    assets/radio/vfd-font.png     (768x336 RGBA: 16x6 grid of glowing 5x7 dot-matrix ASCII glyphs)

    python3 tools/generate_radio_art.py

Adapted from Concept 1 (player_concept_1_din_deck_1797673959146.jpg):
  - Outer background cleanly removed with anti-aliased rounded-rect bezel mask + soft drop shadow.
  - Inner VFD screen completely cleared of baked text, EQ bars, TRACK 04 / STEREO, and amber smudge.
  - Diagonal glossy glass reflection saved as a separate translucent overlay tile (Tile 1) so the
    engine's live scrolling 2-row VFD text passes realistically underneath the glass reflection.
  - Prints exact atlas dimensions and normalized screen clip bounds for src/nfs3hp/native_now_playing.cpp.
"""
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets" / "radio"
SRC = Path("/home/leo/.gemini/antigravity/brain/f6443bdc-888a-44df-88b4-2bcfeecc8ece/player_concept_1_din_deck_1797673959146.jpg")

# Device bbox in 1344x756 source image
DEV_X0, DEV_Y0, DEV_X1, DEV_Y1 = 200, 252, 1144, 504  # 944 x 252
DEV_W, DEV_H = DEV_X1 - DEV_X0, DEV_Y1 - DEV_Y0
MARGIN = 10  # source-px margin for soft outer drop shadow

# Inner VFD screen bounds in device coords (0..943, 0..251)
SCR_X0, SCR_Y0, SCR_X1, SCR_Y1 = 180, 41, 758, 212
SCR_R = 9

# Output deck-atlas constants
TILE_W, TILE_H = 512, 144
GUTTER = 8

# VFD dot-matrix font constants (ASCII 0x20..0x7E in 16x6 grid)
CELL_W, CELL_H = 48, 56
GRID_COLS, GRID_ROWS = 16, 6
DOT_PITCH = 6
DOT_SIZE = 4

# 5x7 dot-matrix glyphs (uppercase VFD style; lowercase maps to uppercase)
GLYPHS_5X7 = {
    " ": ["     ", "     ", "     ", "     ", "     ", "     ", "     "],
    "!": ["  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "     ", "  #  "],
    "\"": [" # # ", " # # ", " # # ", "     ", "     ", "     ", "     "],
    "#": [" # # ", " # # ", "#####", " # # ", "#####", " # # ", " # # "],
    "$": ["  #  ", " ####", "# #  ", " ### ", "  # #", "#### ", "  #  "],
    "%": ["##  #", "## # ", "  #  ", "  #  ", " #   ", " # ##", "#  ##"],
    "&": [" ##  ", "#  # ", "# #  ", " #   ", "# # #", "#  # ", " ## #"],
    "'": ["  #  ", "  #  ", " #   ", "     ", "     ", "     ", "     "],
    "(": ["   # ", "  #  ", " #   ", " #   ", " #   ", "  #  ", "   # "],
    ")": [" #   ", "  #  ", "   # ", "   # ", "   # ", "  #  ", " #   "],
    "*": ["     ", " # # ", "  #  ", "#####", "  #  ", " # # ", "     "],
    "+": ["     ", "  #  ", "  #  ", "#####", "  #  ", "  #  ", "     "],
    ",": ["     ", "     ", "     ", "     ", "  ## ", "  #  ", " #   "],
    "-": ["     ", "     ", "     ", "#####", "     ", "     ", "     "],
    ".": ["     ", "     ", "     ", "     ", "     ", " ##  ", " ##  "],
    "/": ["    #", "   # ", "   # ", "  #  ", " #   ", " #   ", "#    "],
    # Slashed zero matching Concept 1 ("AQUILLA 303")
    "0": [" ### ", "#   #", "#  ##", "# # #", "##  #", "#   #", " ### "],
    "1": ["  #  ", " ##  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],
    "2": [" ### ", "#   #", "    #", "  ## ", " #   ", "#    ", "#####"],
    "3": [" ### ", "#   #", "    #", "  ## ", "    #", "#   #", " ### "],
    "4": ["   # ", "  ## ", " # # ", "#  # ", "#####", "   # ", "   # "],
    "5": ["#####", "#    ", "#### ", "    #", "    #", "#   #", " ### "],
    "6": ["  ## ", " #   ", "#    ", "#### ", "#   #", "#   #", " ### "],
    "7": ["#####", "    #", "   # ", "  #  ", " #   ", " #   ", " #   "],
    "8": [" ### ", "#   #", "#   #", " ### ", "#   #", "#   #", " ### "],
    "9": [" ### ", "#   #", "#   #", " ####", "    #", "   # ", " ##  "],
    ":": ["     ", "  #  ", "  #  ", "     ", "  #  ", "  #  ", "     "],
    ";": ["     ", "  #  ", "  #  ", "     ", "  #  ", "  #  ", " #   "],
    "<": ["   # ", "  #  ", " #   ", "#    ", " #   ", "  #  ", "   # "],
    "=": ["     ", "     ", "#####", "     ", "#####", "     ", "     "],
    ">": [" #   ", "  #  ", "   # ", "    #", "   # ", "  #  ", " #   "],
    "?": [" ### ", "#   #", "    #", "   # ", "  #  ", "     ", "  #  "],
    "@": [" ### ", "#   #", "# ###", "# # #", "# ###", "#    ", " ### "],
    "A": [" ### ", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"],
    "B": ["#### ", "#   #", "#   #", "#### ", "#   #", "#   #", "#### "],
    "C": [" ### ", "#   #", "#    ", "#    ", "#    ", "#   #", " ### "],
    "D": ["#### ", "#   #", "#   #", "#   #", "#   #", "#   #", "#### "],
    "E": ["#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#####"],
    "F": ["#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#    "],
    "G": [" ### ", "#   #", "#    ", "# ###", "#   #", "#   #", " ### "],
    "H": ["#   #", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"],
    "I": [" ### ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],
    "J": ["  ###", "   # ", "   # ", "   # ", "#  # ", "#  # ", " ##  "],
    "K": ["#   #", "#  # ", "# #  ", "##   ", "# #  ", "#  # ", "#   #"],
    "L": ["#    ", "#    ", "#    ", "#    ", "#    ", "#    ", "#####"],
    "M": ["#   #", "## ##", "# # #", "#   #", "#   #", "#   #", "#   #"],
    "N": ["#   #", "##  #", "# # #", "#  ##", "#   #", "#   #", "#   #"],
    "O": [" ### ", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "],
    "P": ["#### ", "#   #", "#   #", "#### ", "#    ", "#    ", "#    "],
    "Q": [" ### ", "#   #", "#   #", "#   #", "# # #", "#  # ", " ## #"],
    "R": ["#### ", "#   #", "#   #", "#### ", "# #  ", "#  # ", "#   #"],
    "S": [" ### ", "#   #", "#    ", " ### ", "    #", "#   #", " ### "],
    "T": ["#####", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  "],
    "U": ["#   #", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "],
    "V": ["#   #", "#   #", "#   #", "#   #", "#   #", " # # ", "  #  "],
    "W": ["#   #", "#   #", "#   #", "#   #", "# # #", "## ##", "#   #"],
    "X": ["#   #", "#   #", " # # ", "  #  ", " # # ", "#   #", "#   #"],
    "Y": ["#   #", "#   #", " # # ", "  #  ", "  #  ", "  #  ", "  #  "],
    "Z": ["#####", "    #", "   # ", "  #  ", " #   ", "#    ", "#####"],
    "[": [" ### ", " #   ", " #   ", " #   ", " #   ", " #   ", " ### "],
    "\\": ["#    ", " #   ", " #   ", "  #  ", "   # ", "   # ", "    #"],
    "]": [" ### ", "   # ", "   # ", "   # ", "   # ", "   # ", " ### "],
    "^": ["  #  ", " # # ", "#   #", "     ", "     ", "     ", "     "],
    "_": ["     ", "     ", "     ", "     ", "     ", "     ", "#####"],
    "`": [" #   ", "  #  ", "   # ", "     ", "     ", "     ", "     "],
    "{": ["  ## ", " #   ", " #   ", "#    ", " #   ", " #   ", "  ## "],
    "|": ["  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  "],
    "}": [" ##  ", "   # ", "   # ", "    #", "   # ", "   # ", " ##  "],
    "~": ["     ", " #   ", "# # #", "   # ", "     ", "     ", "     "],
}


def rounded_rect_sdf(w, h, x0, y0, x1, y1, r):
    """Signed distance (negative inside) for an axis-aligned rounded rectangle."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32) + 0.5
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    hx, hy = 0.5 * (x1 - x0) - r, 0.5 * (y1 - y0) - r
    qx = np.abs(xx - cx) - hx
    qy = np.abs(yy - cy) - hy
    outside = np.hypot(np.maximum(qx, 0.0), np.maximum(qy, 0.0))
    inside = np.minimum(np.maximum(qx, qy), 0.0)
    return outside + inside - r


def make_deck_atlas():
    src = Image.open(SRC).convert("RGB")
    crop = np.array(
        src.crop((DEV_X0 - MARGIN, DEV_Y0 - MARGIN, DEV_X1 + MARGIN, DEV_Y1 + MARGIN)),
        dtype=np.float32,
    )
    H, W = crop.shape[:2]  # 272 x 964

    # Outer bezel alpha mask (anti-aliased rounded rectangle)
    outer_sdf = rounded_rect_sdf(W, H, MARGIN + 0.5, MARGIN + 0.5, MARGIN + DEV_W - 0.5, MARGIN + DEV_H - 0.5, 13.5)
    outer_alpha = np.clip(0.5 - outer_sdf, 0.0, 1.0)

    # Soft outer drop shadow beneath the bezel
    shadow_alpha = np.clip(np.exp(-np.maximum(outer_sdf - 0.5, 0.0) ** 2 / (2.0 * 4.2 ** 2)), 0.0, 1.0)
    shadow_alpha = np.where(outer_sdf > 0.0, shadow_alpha * 0.42, 0.0)
    # Slight downward shift for natural cockpit light
    sh_img = Image.fromarray((shadow_alpha * 255).astype(np.uint8), "L")
    sh_shifted = Image.new("L", (W, H), 0)
    sh_shifted.paste(sh_img, (0, 2))
    sh_a = np.asarray(sh_shifted, dtype=np.float32) / 255.0

    # Replace inner VFD screen cleanly with blank deep-black recessed glass
    sx0, sy0 = MARGIN + SCR_X0, MARGIN + SCR_Y0
    sx1, sy1 = MARGIN + SCR_X1, MARGIN + SCR_Y1
    scr_sdf = rounded_rect_sdf(W, H, sx0, sy0, sx1, sy1, SCR_R)
    scr_mask = np.clip(0.5 - scr_sdf, 0.0, 1.0)

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    t_y = np.clip((yy - sy0) / max(1.0, sy1 - sy0), 0.0, 1.0)
    # Subtle deep glossy VFD glass gradient
    scr_r = 11.0 * (1.0 - t_y) + 7.0 * t_y
    scr_g = 16.0 * (1.0 - t_y) + 10.0 * t_y
    scr_b = 21.0 * (1.0 - t_y) + 14.0 * t_y
    # Subtle inner recessed bezel shadow (darkens edges within 6 px)
    edge_dist = np.maximum(-scr_sdf, 0.0)
    recess = 0.55 + 0.45 * np.clip(edge_dist / 6.0, 0.0, 1.0)
    # Very faint horizontal VFD matrix backing lines (not text or smudges)
    scan = 1.0 + 0.03 * np.sin(yy * np.pi)
    scr_rgb = np.stack([scr_r * recess * scan, scr_g * recess * scan, scr_b * recess * scan], axis=2)

    # Blend clean blank glass into the device faceplate
    face_rgb = crop * (1.0 - scr_mask[..., None]) + scr_rgb * scr_mask[..., None]

    # Composite bezel over subtle drop shadow
    base = np.zeros((H, W, 4), dtype=np.float32)
    # Premultiply drop shadow (black) under bezel
    out_a = outer_alpha + sh_a * (1.0 - outer_alpha)
    for c in range(3):
        base[..., c] = np.where(out_a > 1e-5, (face_rgb[..., c] * outer_alpha) / np.maximum(out_a, 1e-5), 0.0)
    base[..., 3] = out_a * 255.0
    tile0_hi = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGBA")

    # Tile 1: separate diagonal glossy glass reflection overlay strictly inside the VFD screen
    # Matches Concept 1's angle (crosses top edge at x=447, bottom edge at x=344 in device coords)
    x_top = MARGIN + 447.0
    x_bot = MARGIN + 344.0
    x_diag = x_top + (x_bot - x_top) * t_y
    # Clean 1.8 px anti-aliased diagonal cut
    diag_mask = np.clip((x_diag - xx) / 1.8 + 0.5, 0.0, 1.0)
    # Softly fade reflection from top edge down to bottom edge
    refl_a = diag_mask * (48.0 * (1.0 - t_y) + 14.0 * t_y)
    # Thin subtle top inner glass glint
    top_glint = np.clip(1.0 - np.abs(yy - (sy0 + 2.5)) / 2.2, 0.0, 1.0) * 28.0
    # Slight faint diagonal secondary band right next to main reflection
    sec_band = np.clip(1.0 - np.abs((x_diag + 24.0) - xx) / 9.0, 0.0, 1.0) * 8.0 * (1.0 - 0.5 * t_y)
    refl_total = np.clip(refl_a + top_glint + sec_band, 0.0, 58.0) * scr_mask

    tile1_arr = np.zeros((H, W, 4), dtype=np.float32)
    tile1_arr[..., 0] = 212.0
    tile1_arr[..., 1] = 232.0
    tile1_arr[..., 2] = 250.0
    tile1_arr[..., 3] = refl_total
    tile1_hi = Image.fromarray(np.clip(tile1_arr, 0, 255).astype(np.uint8), "RGBA")

    # Downsample cleanly to TILE_W x TILE_H and pack vertically with GUTTER
    tile0 = tile0_hi.resize((TILE_W, TILE_H), Image.LANCZOS)
    tile1 = tile1_hi.resize((TILE_W, TILE_H), Image.LANCZOS)
    aw = TILE_W + 2 * GUTTER
    ah = 2 * TILE_H + 3 * GUTTER
    atlas = Image.new("RGBA", (aw, ah), (0, 0, 0, 0))
    atlas.paste(tile0, (GUTTER, GUTTER))
    atlas.paste(tile1, (GUTTER, 2 * GUTTER + TILE_H))
    out_path = OUT_DIR / "deck-atlas.png"
    atlas.save(out_path, optimize=True)

    # Compute normalized screen bounds inside a tile (with tiny inner text padding)
    nx0, nx1 = (sx0 + 12) / W, (sx1 - 12) / W
    ny0, ny1 = (sy0 + 10) / H, (sy1 - 10) / H
    print(f"deck-atlas.png {aw}x{ah}: tiles {TILE_W}x{TILE_H}, gutter {GUTTER}")
    print(f"  Screen glass: x={sx0/W:.4f}..{sx1/W:.4f}, y={sy0/H:.4f}..{sy1/H:.4f}")
    print(f"  Text clip   : kScreenX0={nx0:.4f}f, kScreenX1={nx1:.4f}f, kScreenY0={ny0:.4f}f, kScreenY1={ny1:.4f}f")


def make_vfd_font():
    w, h = GRID_COLS * CELL_W, GRID_ROWS * CELL_H
    core = Image.new("L", (w, h), 0)
    dc = ImageDraw.Draw(core)

    gx_off = (CELL_W - (5 * DOT_PITCH - (DOT_PITCH - DOT_SIZE))) // 2
    gy_off = (CELL_H - (7 * DOT_PITCH - (DOT_PITCH - DOT_SIZE))) // 2

    for code in range(0x20, 0x7F):
        idx = code - 0x20
        col = idx % GRID_COLS
        row = idx // GRID_COLS
        ch = chr(code).upper()
        bmp = GLYPHS_5X7.get(ch, GLYPHS_5X7[" "])
        ox = col * CELL_W + gx_off
        oy = row * CELL_H + gy_off
        for r, line in enumerate(bmp):
            for c, px in enumerate(line):
                if px == "#":
                    x0 = ox + c * DOT_PITCH
                    y0 = oy + r * DOT_PITCH
                    dc.rounded_rectangle((x0, y0, x0 + DOT_SIZE - 1, y0 + DOT_SIZE - 1), radius=1, fill=255)

    # Two-stage white phosphor glow behind sharp crisp square-dot cores
    core_a = np.asarray(core, dtype=np.float32)
    tight = np.asarray(core.filter(ImageFilter.GaussianBlur(radius=1.5)), dtype=np.float32) * 0.65
    wide = np.asarray(core.filter(ImageFilter.GaussianBlur(radius=3.6)), dtype=np.float32) * 0.36
    total_a = np.clip(np.maximum(core_a, np.clip(tight + wide, 0.0, 255.0)), 0.0, 255.0)

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[..., 0] = 255
    rgba[..., 1] = 255
    rgba[..., 2] = 255
    rgba[..., 3] = total_a.astype(np.uint8)

    out_path = OUT_DIR / "vfd-font.png"
    Image.fromarray(rgba, "RGBA").save(out_path, optimize=True)
    print(f"vfd-font.png {w}x{h}: {GRID_COLS}x{GRID_ROWS} cells of {CELL_W}x{CELL_H} (pitch={DOT_PITCH}, dot={DOT_SIZE})")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    make_deck_atlas()
    make_vfd_font()


if __name__ == "__main__":
    main()
