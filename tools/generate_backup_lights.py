#!/usr/bin/env python3
"""Generate the backup units' police light bars for the HUD.

The player-cop's backup gauge (src/nfs3hp/native_backup_gauge.cpp) shows two
light bars, one over the other: a rounded bar with a blue lamp on its left, a
dark middle and a red lamp on its right, glossy, on no background.  This draws
it as SVG in four states and packs them into one atlas, one row of tiles with a
clear gutter round each (the gauge's kTileW, kTileH, kGutter, kTiles must
match):

    0  off       both lamps dark (charging)
    1  blue      the blue lamp lit, the red dark
    2  red       the red lamp lit, the blue dark
    3  both      both lamps lit (ready)

    python3 tools/generate_backup_lights.py [--svg-only]

writes assets/backup/light-bar-<state>.svg and assets/backup/backup-atlas.png
(rendered with cairosvg).
"""

import argparse
import io
from pathlib import Path

TILE_W, TILE_H = 256, 80   # a tile, texels
GUTTER = 8                 # clear texels round each tile
STATES = ["off", "blue", "red", "both"]

# The bar, in a tile's texels.
BODY = dict(x=10, y=14, w=236, h=50, r=25)
INSET = 8                  # the lamps' window inside the body
SPLIT = (0.34, 0.66)       # where the middle starts and ends, a share of the window across

BLUE_LIT = ("#0636b8", "#1f74ff", "#6fb4ff")    # edge, body, hot centre
BLUE_OFF = ("#081634", "#132c66", "#1d3c80")
RED_LIT = ("#a00800", "#ff1a0a", "#ff7a5c")
RED_OFF = ("#2e0606", "#5e1010", "#742020")
MIDDLE = ("#24272c", "#4d5157", "#62666c")


def lamp(name, x, w, y, h, colours, lit):
    edge, body, hot = colours
    cx, cy = x + w / 2, y + h / 2
    glow = ""
    if lit:
        glow = f"""
  <ellipse cx="{cx}" cy="{cy}" rx="{w * 0.42}" ry="{h * 0.2}" fill="{hot}" opacity="0.6" filter="url(#soft)"/>"""
    return f"""
  <linearGradient id="{name}" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="{edge}"/>
    <stop offset="0.5" stop-color="{body}"/>
    <stop offset="1" stop-color="{edge}"/>
  </linearGradient>
  <rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#{name})"/>{glow}"""


def svg(state):
    b = BODY
    wx, wy = b["x"] + INSET, b["y"] + INSET
    ww, wh = b["w"] - 2 * INSET, b["h"] - 2 * INSET
    wr = wh / 2
    s0 = wx + ww * SPLIT[0]
    s1 = wx + ww * SPLIT[1]
    blue_lit = state in ("blue", "both")
    red_lit = state in ("red", "both")
    halo = ""
    if blue_lit:
        halo += f'<rect x="{wx}" y="{wy}" width="{s0 - wx}" height="{wh}" rx="{wr}" fill="#2a78ff" opacity="0.55" filter="url(#halo)"/>'
    if red_lit:
        halo += f'<rect x="{s1}" y="{wy}" width="{wx + ww - s1}" height="{wh}" rx="{wr}" fill="#ff2414" opacity="0.55" filter="url(#halo)"/>'
    lamps = (lamp("blueLamp", wx, s0 - wx, wy, wh, BLUE_LIT if blue_lit else BLUE_OFF, blue_lit)
             + lamp("middle", s0, s1 - s0, wy, wh, MIDDLE, False)
             + lamp("redLamp", s1, wx + ww - s1, wy, wh, RED_LIT if red_lit else RED_OFF, red_lit))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{TILE_W}" height="{TILE_H}" viewBox="0 0 {TILE_W} {TILE_H}">
 <defs>
  <filter id="shadow" x="-20%" y="-40%" width="140%" height="180%"><feGaussianBlur stdDeviation="3"/></filter>
  <filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="5"/></filter>
  <filter id="halo" x="-30%" y="-60%" width="160%" height="220%"><feGaussianBlur stdDeviation="4"/></filter>
  <linearGradient id="shell" x1="0" y1="0" x2="0" y2="1">
   <stop offset="0" stop-color="#6c7078"/>
   <stop offset="0.45" stop-color="#2c2f35"/>
   <stop offset="1" stop-color="#131417"/>
  </linearGradient>
  <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1">
   <stop offset="0" stop-color="#ffffff" stop-opacity="0.55"/>
   <stop offset="0.5" stop-color="#ffffff" stop-opacity="0.08"/>
   <stop offset="1" stop-color="#ffffff" stop-opacity="0"/>
  </linearGradient>
  <clipPath id="window"><rect x="{wx}" y="{wy}" width="{ww}" height="{wh}" rx="{wr}"/></clipPath>
 </defs>
 <rect x="{b['x'] + 1}" y="{b['y'] + 4}" width="{b['w'] - 2}" height="{b['h']}" rx="{b['r']}" fill="#000" opacity="0.45" filter="url(#shadow)"/>
 {halo}
 <rect x="{b['x']}" y="{b['y']}" width="{b['w']}" height="{b['h']}" rx="{b['r']}" fill="url(#shell)" stroke="#08090b" stroke-width="2.5"/>
 <rect x="{b['x'] + 2}" y="{b['y'] + 2}" width="{b['w'] - 4}" height="{b['h'] - 4}" rx="{b['r'] - 2}" fill="none" stroke="#ffffff" stroke-opacity="0.18" stroke-width="1.5"/>
 <g clip-path="url(#window)">{lamps}
  <rect x="{s0 - 1.5}" y="{wy}" width="3" height="{wh}" fill="#0b0c0e" opacity="0.85"/>
  <rect x="{s1 - 1.5}" y="{wy}" width="3" height="{wh}" fill="#0b0c0e" opacity="0.85"/>
  <rect x="{wx}" y="{wy}" width="{ww}" height="{wh * 0.5}" fill="url(#gloss)"/>
 </g>
 <rect x="{wx}" y="{wy}" width="{ww}" height="{wh}" rx="{wr}" fill="none" stroke="#050506" stroke-width="2"/>
</svg>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "assets/backup"))
    parser.add_argument("--svg-only", action="store_true", help="write the SVGs and stop")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    texts = {}
    for state in STATES:
        texts[state] = svg(state)
        (out / f"light-bar-{state}.svg").write_text(texts[state])
    if args.svg_only:
        return
    import cairosvg
    from PIL import Image
    width = GUTTER + len(STATES) * (TILE_W + GUTTER)
    height = TILE_H + 2 * GUTTER
    atlas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for k, state in enumerate(STATES):
        png = cairosvg.svg2png(bytestring=texts[state].encode())
        tile = Image.open(io.BytesIO(png)).convert("RGBA")
        atlas.paste(tile, (GUTTER + k * (TILE_W + GUTTER), GUTTER))
    atlas.save(out / "backup-atlas.png", optimize=True)
    print(f"{out / 'backup-atlas.png'}: {width}x{height}, {len(STATES)} tiles of {TILE_W}x{TILE_H}")


if __name__ == "__main__":
    main()
