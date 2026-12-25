#!/usr/bin/env python3
"""Bake the career's screens' font (Fira Sans, OFL) into assets/career/font.png and font.txt.

    python3 tools/make_career_font.py FOLDER     # with FiraSans-Medium.ttf and FiraSans-Bold.ttf

One picture with the same letters at several sizes: the screens are drawn on the
window itself (native_career_menu.cpp) and a letter made at about the size it is
shown at stays sharp.  Each `font CAP TOP` line begins a size (its capitals'
height and their distance from the line's top, texels); then
`glyph CODE X Y W H ADVANCE LEFT TOP`, as tools/make_velocity_font.py has them.
Only needed again for another font or other sizes.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "assets" / "career"
# (file, pixels the font is made at): the capitals are 0.69 of it.
SIZES = [("FiraSans-Medium.ttf", 17), ("FiraSans-Medium.ttf", 22), ("FiraSans-Medium.ttf", 30),
         ("FiraSans-Bold.ttf", 44), ("FiraSans-Bold.ttf", 80)]
WIDTH, GAP = 1024, 3


def main():
    folder = Path(sys.argv[1])
    lines, pictures, x, y, shelf = [], [], GAP, GAP, 0
    for name, size in SIZES:
        font = ImageFont.truetype(str(folder / name), size)
        _, top, _, bottom = font.getbbox("H")
        lines.append(f"font {bottom - top} {top}")
        for code in range(32, 127):
            c = chr(code)
            left, up, right, down = font.getbbox(c)
            w, h = right - left, down - up
            advance = font.getlength(c)
            if c == " " or w <= 0 or h <= 0:
                lines.append(f"glyph {code} 0 0 0 0 {round(advance)} 0 0")
                continue
            if x + w + GAP > WIDTH:
                x, y, shelf = GAP, y + shelf + GAP, 0
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).text((-left, -up), c, font=font, fill=255)
            pictures.append((mask, x, y))
            lines.append(f"glyph {code} {x} {y} {w} {h} {round(advance)} {left} {up}")
            x += w + GAP
            shelf = max(shelf, h)
    height = 1
    while height < y + shelf + GAP:
        height *= 2
    alpha = Image.new("L", (WIDTH, height), 0)
    for mask, px, py in pictures:
        alpha.paste(mask, (px, py))
    white = Image.new("L", alpha.size, 255)
    Image.merge("RGBA", (white, white, white, alpha)).save(OUT / "font.png")
    (OUT / "font.txt").write_text(f"size {WIDTH} {height}\n" + "\n".join(lines) + "\n")
    print(f"font.png {WIDTH}x{height}, {len(SIZES)} sizes")


if __name__ == "__main__":
    main()
