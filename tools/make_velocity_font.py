#!/usr/bin/env python3
"""Bake the HUD's NFS Velocity font (assets/fonts/NFSVelocity.ttf) into a glyph
atlas the port draws text from at run time (native_velocity_font.cpp).

    python3 tools/make_velocity_font.py [--preview PATH]

Writes
  assets/fonts/velocity-atlas.png  white glyphs, straight RGBA:
      codes 32..126 (those the font has): the letter, white, over a soft dark
          edge (kOutline) so it reads on a bright sky by day;
      the same codes + 128: a blurred white copy (kGlowRadius), the glow drawn
          under the letter at night in green.
  assets/fonts/velocity-atlas.txt  the metrics, texels:
      size W H
      cap <height of 'H'> <its top below the line's top>
      glyph <code> <x> <y> <w> <h> <advance> <left> <top>
      (left and top: the glyph's picture from the pen and from the line's top.)

The atlas is committed, so this is only needed when the font or the look
changes.  The tint comes from the drawing: white by day, green by night.
"""
import argparse
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "assets" / "fonts" / "NFSVelocity.ttf"
ATLAS = ROOT / "assets" / "fonts" / "velocity-atlas.png"
METRICS = ROOT / "assets" / "fonts" / "velocity-atlas.txt"

SIZE = 64            # pixels the font is rendered at
OUTLINE = 2          # texels of the dark edge round a letter
OUTLINE_ALPHA = 0.55
GLOW_RADIUS = 6      # texels of the night glow's blur
GLOW_GROW = 2        # the glow's shape grown this much before the blur
GLOW_ALPHA = 0.9
PAD = GLOW_RADIUS * 2 + GLOW_GROW   # texels round every glyph's picture
ATLAS_WIDTH = 1024
GAP = 2              # texels between glyphs in the atlas
GLOW_OFFSET = 128    # a glow glyph's code: the letter's plus this


def has_glyph(font, ch):
    """The font's own glyph for ch, not its .notdef box."""
    try:
        from fontTools.ttLib import TTFont
        cmap = has_glyph.cmap = getattr(has_glyph, "cmap", None) or TTFont(str(FONT)).getBestCmap()
        return ord(ch) in cmap
    except ImportError:
        return ch == " " or bool(font.getmask(ch).getbbox())


def glyph_mask(font, ch):
    """The letter's coverage on a canvas padded by PAD, and where the pen and
    the line's top fall on it."""
    left, top, right, bottom = font.getbbox(ch)
    w, h = max(right - left, 0) + 2 * PAD, max(bottom - top, 0) + 2 * PAD
    mask = Image.new("L", (max(w, 1), max(h, 1)), 0)
    ImageDraw.Draw(mask).text((PAD - left, PAD - top), ch, font=font, fill=255)
    return mask, left - PAD, top - PAD


def letter(mask):
    """White letter over a soft dark edge, straight alpha."""
    edge = mask.filter(ImageFilter.MaxFilter(OUTLINE * 2 + 1)).filter(ImageFilter.GaussianBlur(OUTLINE * 0.5))
    edge = edge.point(lambda v: int(v * OUTLINE_ALPHA))
    # fill f over edge e: alpha f + e (1 - f), colour white weighted by f
    f, e = mask, edge
    alpha = ImageChops.add(f, ImageChops.multiply(e, ImageChops.invert(f)))
    grey = Image.new("L", mask.size, 0)
    px_f, px_a = f.load(), alpha.load()
    g = grey.load()
    for y in range(mask.size[1]):
        for x in range(mask.size[0]):
            a = px_a[x, y]
            g[x, y] = int(round(255 * px_f[x, y] / a)) if a else 0
    return Image.merge("RGBA", (grey, grey, grey, alpha))


def glow(mask):
    """A blurred white copy of the letter, straight alpha."""
    soft = mask.filter(ImageFilter.MaxFilter(GLOW_GROW * 2 + 1)).filter(ImageFilter.GaussianBlur(GLOW_RADIUS))
    soft = soft.point(lambda v: int(min(255, v * GLOW_ALPHA)))
    white = Image.new("L", mask.size, 255)
    return Image.merge("RGBA", (white, white, white, soft))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--preview", help="also write a sample of text, day and night, here")
    args = parser.parse_args()

    font = ImageFont.truetype(str(FONT), SIZE)
    pieces = []   # (code, picture, advance, left, top)
    for code in range(32, 127):
        ch = chr(code)
        if not has_glyph(font, ch):
            continue
        advance = int(round(font.getlength(ch)))
        if ch == " ":
            pieces.append((code, None, advance, 0, 0))
            continue
        mask, left, top = glyph_mask(font, ch)
        pieces.append((code, letter(mask), advance, left, top))
        pieces.append((code + GLOW_OFFSET, glow(mask), advance, left, top))

    # shelf packing, tallest first
    placed, x, y, shelf = {}, GAP, GAP, 0
    for code, pic, advance, left, top in sorted(pieces, key=lambda p: -(p[1].size[1] if p[1] else 0)):
        if pic is None:
            placed[code] = (0, 0, 0, 0, advance, 0, 0, None)
            continue
        w, h = pic.size
        if x + w + GAP > ATLAS_WIDTH:
            x, y, shelf = GAP, y + shelf + GAP, 0
        placed[code] = (x, y, w, h, advance, left, top, pic)
        x += w + GAP
        shelf = max(shelf, h)
    height = 1
    while height < y + shelf + GAP:
        height *= 2
    atlas = Image.new("RGBA", (ATLAS_WIDTH, height), (0, 0, 0, 0))
    for code, (gx, gy, w, h, advance, left, top, pic) in placed.items():
        if pic is not None:
            atlas.paste(pic, (gx, gy))
    atlas.save(ATLAS)

    cap_left, cap_top, cap_right, cap_bottom = font.getbbox("H")
    with open(METRICS, "w") as out:
        out.write(f"size {ATLAS_WIDTH} {height}\n")
        out.write(f"cap {cap_bottom - cap_top} {cap_top}\n")
        for code in sorted(placed):
            gx, gy, w, h, advance, left, top, _ = placed[code]
            out.write(f"glyph {code} {gx} {gy} {w} {h} {advance} {left} {top}\n")
    print(f"{ATLAS.relative_to(ROOT)}: {ATLAS_WIDTH}x{height}, {len(placed)} glyphs; "
          f"cap {cap_bottom - cap_top} texels at {cap_top}")

    if args.preview:
        sample = "2nd/8  Wild One - 124 m"
        scale = 0.5
        canvas = Image.new("RGBA", (900, 140), (30, 27, 70, 255))
        def draw(text, x0, y0, rgb, glow_on):
            for pass_glow in ([True, False] if glow_on else [False]):
                pen = x0
                for ch in text:
                    code = ord(ch) + (GLOW_OFFSET if pass_glow else 0)
                    g = placed.get(code) or placed.get(32)
                    gx, gy, w, h, advance, left, top, pic = g
                    if pic is not None and w and h:
                        piece = atlas.crop((gx, gy, gx + w, gy + h))
                        tint = Image.new("RGBA", piece.size, rgb + (255,))
                        piece = ImageChops.multiply(piece, tint)
                        piece = piece.resize((max(1, int(w * scale)), max(1, int(h * scale))))
                        canvas.alpha_composite(piece, (int(pen + left * scale), int(y0 + top * scale)))
                    pen += advance * scale
        draw(sample, 20, 10, (255, 255, 255), False)
        draw(sample, 20, 75, (90, 255, 120), True)
        canvas.save(args.preview)
        print(f"preview: {args.preview}")


if __name__ == "__main__":
    main()
